from __future__ import annotations

import socket
import time

import serial


SERIAL_FORMATS = {
    "7N1": (serial.SEVENBITS, serial.PARITY_NONE, serial.STOPBITS_ONE),
    "7N2": (serial.SEVENBITS, serial.PARITY_NONE, serial.STOPBITS_TWO),
    "7E1": (serial.SEVENBITS, serial.PARITY_EVEN, serial.STOPBITS_ONE),
    "7O1": (serial.SEVENBITS, serial.PARITY_ODD, serial.STOPBITS_ONE),
    "8N1": (serial.EIGHTBITS, serial.PARITY_NONE, serial.STOPBITS_ONE),
    "8N2": (serial.EIGHTBITS, serial.PARITY_NONE, serial.STOPBITS_TWO),
    "8E1": (serial.EIGHTBITS, serial.PARITY_EVEN, serial.STOPBITS_ONE),
    "8O1": (serial.EIGHTBITS, serial.PARITY_ODD, serial.STOPBITS_ONE),
}


def parse_serial_format(serial_format: str):
    """Converte um formato como 8N1 em valores aceitos pelo pyserial."""
    normalized = serial_format.upper().replace(" ", "")
    try:
        return SERIAL_FORMATS[normalized]
    except KeyError as error:
        supported = ", ".join(SERIAL_FORMATS)
        raise ValueError(
            f"Formato serial inválido: {serial_format}. "
            f"Use um destes: {supported}"
        ) from error


class APR03Error(Exception):
    """Erro base do protocolo APR03."""


class APR03VerificationError(APR03Error, ValueError):
    """A escrita recebeu ACK, mas o valor relido não confere."""


class _AtosAPR03Protocol:
    CMD_VAR = 0b000 << 5
    CMD_PVAR = 0b001 << 5
    CMD_BBROAD = 0b010 << 5
    CMD_BYT = 0b011 << 5
    CMD_BLOC = 0b100 << 5
    CMD_PBYT = 0b101 << 5
    CMD_ACK = 0b110 << 5
    CMD_PBLOC = 0b111 << 5

    MIN_SLAVE_ID = 1
    MAX_SLAVE_ID = 31
    MAX_WORD = 0xFFFF

    def _calc_xor(self, data: bytearray) -> int:
        xor_value = 0
        for byte in data:
            xor_value ^= byte
        return xor_value

    def _stuff_bytes(self, raw_payload: bytearray) -> bytearray:
        """Aplica transparência: 0x5A->50 0A, 0x5B->50 0B, 0x50->50 00."""
        stuffed = bytearray([0x5A])
        for byte in raw_payload:
            if byte == 0x5A:
                stuffed.extend([0x50, 0x0A])
            elif byte == 0x5B:
                stuffed.extend([0x50, 0x0B])
            elif byte == 0x50:
                stuffed.extend([0x50, 0x00])
            else:
                stuffed.append(byte)
        stuffed.append(0x5B)
        return stuffed

    def _unstuff_and_validate(self, frame: bytearray) -> bytearray:
        """Remove delimitadores, desfaz o byte stuffing e valida o XOR."""
        if len(frame) < 4 or frame[0] != 0x5A or frame[-1] != 0x5B:
            raise ValueError(f"Frame inválido ou incompleto: {frame.hex(' ')}")

        inner = frame[1:-1]
        # Com stuffing correto os delimitadores nunca aparecem crus no corpo.
        if 0x5A in inner:
            raise ValueError("Delimitador 0x5A sem escape no corpo do frame")
        if 0x5B in inner:
            raise ValueError("Delimitador 0x5B sem escape no corpo do frame")

        unstuffed = bytearray()
        index = 0
        while index < len(inner):
            if inner[index] != 0x50:
                unstuffed.append(inner[index])
                index += 1
                continue

            if index + 1 >= len(inner):
                raise ValueError("Erro de escape 0x50 no final do frame")

            escaped = inner[index + 1]
            if escaped == 0x0A:
                unstuffed.append(0x5A)
            elif escaped == 0x0B:
                unstuffed.append(0x5B)
            elif escaped == 0x00:
                unstuffed.append(0x50)
            else:
                raise ValueError(
                    f"Sequência de escape desconhecida: 0x50 0x{escaped:02X}"
                )
            index += 2

        if len(unstuffed) < 2:
            raise ValueError("Frame sem payload e sem checksum")

        payload = unstuffed[:-1]
        received_xor = unstuffed[-1]
        if self._calc_xor(payload) != received_xor:
            raise ValueError("Erro de Checksum XOR na resposta do CLP")

        return payload

    def _send_and_receive(self, payload: bytearray) -> bytearray:
        raise NotImplementedError

    @classmethod
    def _validate_target(
        cls,
        slave_id: int,
        address: int = 0,
        value: int | None = None,
    ) -> None:
        """Valida a faixa de escravo/endereço/valor antes de qualquer envio.

        Evita que o mascaramento silencioso (``& 0x1F``) envie comandos ao
        escravo errado, ao mestre ou a um endereço truncado.
        """
        if isinstance(slave_id, bool) or not isinstance(slave_id, int):
            raise ValueError(f"Escravo inválido: {slave_id!r}")
        if not cls.MIN_SLAVE_ID <= slave_id <= cls.MAX_SLAVE_ID:
            raise ValueError(
                f"Escravo inválido: {slave_id} "
                f"(use {cls.MIN_SLAVE_ID}..{cls.MAX_SLAVE_ID}; "
                "0 é reservado ao mestre)"
            )

        if isinstance(address, bool) or not isinstance(address, int):
            raise ValueError(f"Endereço inválido: {address!r}")
        if not 0 <= address <= cls.MAX_WORD:
            raise ValueError(
                f"Endereço inválido: {address} (use 0..{cls.MAX_WORD})"
            )

        if value is None:
            return
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"Valor inválido: {value!r}")
        if not 0 <= value <= cls.MAX_WORD:
            raise ValueError(
                f"Valor inválido: {value} (use 0..{cls.MAX_WORD})"
            )

    def _build_read_request(self, slave_id: int, address: int) -> bytearray:
        return bytearray(
            [
                self.CMD_PVAR | slave_id,
                (address >> 8) & 0xFF,
                address & 0xFF,
            ]
        )

    def _decode_read_response(
        self,
        slave_id: int,
        address: int,
        response: bytearray,
    ) -> int:
        address_bytes = bytes([(address >> 8) & 0xFF, address & 0xFF])
        expected_response = self.CMD_VAR | slave_id

        if (
            len(response) != 5
            or response[0] != expected_response
            or response[1:3] != address_bytes
        ):
            raise ValueError(
                "Resposta inesperada ao ler registrador: "
                f"{response.hex(' ')}"
            )

        return (response[3] << 8) | response[4]

    def ping(self, slave_id: int, address: int = 0x0400) -> bool:
        """Testa o enlace com uma leitura PVAR.

        O teste usa leitura (e não o comando ACK) porque o ACK de resposta é
        idêntico ao pedido: em adaptadores RS-485 com echo local, um ACK
        transmitido seria aceito como se fosse resposta do escravo. A resposta
        de PVAR tem comando diferente e 5 bytes, então o eco é rejeitado.
        """
        self._validate_target(slave_id, address)
        try:
            self.read_register(slave_id, address)
            return True
        except ValueError:
            return False

    def read_register(self, slave_id: int, address: int) -> int:
        """Lê um registrador de 16 bits (PVAR) em formato Big-Endian."""
        self._validate_target(slave_id, address)
        response = self._send_and_receive(
            self._build_read_request(slave_id, address)
        )
        return self._decode_read_response(slave_id, address, response)

    def write_register(
        self,
        slave_id: int,
        address: int,
        value: int,
        verify: bool = True,
    ) -> bool:
        """Escreve um registrador de 16 bits (VAR) em formato Big-Endian.

        Quando ``verify`` é verdadeiro (padrão), o valor é relido após o ACK.
        Como o ACK não carrega endereço nem valor, um ACK atrasado de uma
        escrita anterior poderia confirmar a escrita errada; a releitura
        elimina esse falso positivo.
        """
        self._validate_target(slave_id, address, value)
        request = bytearray(
            [
                self.CMD_VAR | slave_id,
                (address >> 8) & 0xFF,
                address & 0xFF,
                (value >> 8) & 0xFF,
                value & 0xFF,
            ]
        )

        response = self._send_and_receive(request)
        expected_ack = self.CMD_ACK | slave_id
        if len(response) != 1 or response[0] != expected_ack:
            return False

        if not verify:
            return True

        readback = self.read_register(slave_id, address)
        if readback != value:
            raise APR03VerificationError(
                "Escrita confirmada por ACK, mas a releitura de "
                f"0x{address:04X} retornou 0x{readback:04X} "
                f"(esperado 0x{value:04X})"
            )
        return True


class AtosAPR03(_AtosAPR03Protocol):
    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        timeout: float = 0.5,
        serial_format: str = "8N1",
        idle_time: float | None = None,
    ):
        if timeout is None or timeout <= 0:
            raise ValueError(
                "O timeout deve ser maior que zero e finito (não use None)"
            )
        if baudrate <= 0:
            raise ValueError("A taxa de transmissão deve ser maior que zero")

        self.timeout = timeout
        if idle_time is None:
            # Janela curta para descartar bytes ainda "em voo" antes do TX.
            idle_time = min(0.01, max(0.002, timeout / 20))
        if idle_time < 0:
            raise ValueError("O idle_time não pode ser negativo")
        self.idle_time = idle_time

        bytesize, parity, stopbits = parse_serial_format(serial_format)
        self.ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            timeout=timeout,
            write_timeout=timeout,
        )

    def _discard_pending_input(self) -> None:
        """Descarta bytes pendentes e espera o barramento ficar ocioso.

        ``reset_input_buffer`` sozinho não remove bytes que ainda estão em
        trânsito; a leitura com ``idle_time`` curto reduz a janela de dados
        soltos entre requisições. O laço é limitado por tempo e por quantidade
        de bytes para nunca travar em uma porta que transmita continuamente.
        """
        self.ser.reset_input_buffer()
        previous_timeout = self.ser.timeout
        deadline = time.monotonic() + self.idle_time
        discarded = 0
        try:
            self.ser.timeout = 0
            while discarded < 256 and time.monotonic() < deadline:
                chunk = self.ser.read(256)
                if not chunk:
                    time.sleep(0.001)
                    continue
                discarded += len(chunk)
        finally:
            self.ser.timeout = previous_timeout

    def _read_until(self, terminator: bytes, deadline: float) -> bytearray:
        """Lê até o terminador com deadline rígido.

        Não depende do timeout do driver: algumas portas virtuais (por
        exemplo "HMI Pass Through Port") ignoram o timeout do pyserial e
        bloqueiam em ``read()``. Por isso a leitura é feita em modo
        não-bloqueante (``timeout=0``) com polling curto, sempre limitada por
        ``deadline``.
        """
        buffer = bytearray()
        previous_timeout = self.ser.timeout
        try:
            self.ser.timeout = 0
            while time.monotonic() < deadline:
                chunk = self.ser.read(1024)
                if not chunk:
                    time.sleep(0.001)
                    continue
                buffer.extend(chunk)
                index = buffer.find(terminator)
                if index >= 0:
                    return buffer[: index + len(terminator)]
        finally:
            self.ser.timeout = previous_timeout
        return buffer

    def _send_and_receive(self, payload: bytearray) -> bytearray:
        payload.append(self._calc_xor(payload))
        tx_frame = self._stuff_bytes(payload)

        self._discard_pending_input()
        self.ser.write(tx_frame)

        deadline = time.monotonic() + self.timeout
        rx_frame = self._read_until(b"\x5B", deadline)
        if not rx_frame:
            raise TimeoutError("CLP não respondeu (Timeout)")

        # Ancora no delimitador inicial: lixo antes do 0x5A é descartado.
        start = rx_frame.find(b"\x5A")
        if start < 0:
            raise ValueError(
                f"Frame sem delimitador inicial: {rx_frame.hex(' ')}"
            )

        return self._unstuff_and_validate(rx_frame[start:])

    def close(self):
        self.ser.close()


class AtosAPR03TCP(_AtosAPR03Protocol):
    MAX_DRAIN_BYTES = 4096

    def __init__(
        self,
        ip: str,
        port: int = 1001,
        timeout: float = 1.0,
        idle_time: float = 0.01,
    ):
        if timeout is None or timeout <= 0:
            raise ValueError(
                "O timeout deve ser maior que zero e finito (não use None)"
            )
        if not 0 < port <= 65535:
            raise ValueError("A porta TCP deve estar entre 1 e 65535")

        self.ip = ip
        self.port = port
        self.timeout = timeout
        self.idle_time = max(0.0, idle_time)
        self.sock = None

    def connect(self):
        """Abre a conexão TCP com o conversor Ethernet-Serial da Atos."""
        self.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect((self.ip, self.port))
        except Exception:
            sock.close()
            raise
        self.sock = sock

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def _recv_until_end(self, deadline: float) -> bytearray:
        """Lê um frame com deadline global, não por byte.

        O deadline evita que um conversor lento (1 byte por vez, cada um
        dentro do timeout individual) mantenha a chamada pendurada.
        """
        rx_buffer = bytearray()
        started = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    "Timeout aguardando resposta do conversor Ethernet-Serial"
                )

            self.sock.settimeout(remaining)
            chunk = self.sock.recv(1)
            if not chunk:
                raise ConnectionError(
                    "Conexão fechada pelo conversor Ethernet-Serial"
                )

            if not started:
                if chunk[0] != 0x5A:
                    continue
                started = True

            rx_buffer.extend(chunk)
            if chunk[0] == 0x5B:
                return rx_buffer

    def _drain(self, deadline: float) -> None:
        """Esvazia o socket de forma limitada antes de transmitir."""
        total = 0
        while total < self.MAX_DRAIN_BYTES:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            self.sock.settimeout(min(self.idle_time or 0.01, remaining))
            try:
                chunk = self.sock.recv(1024)
            except (socket.timeout, BlockingIOError):
                return
            if not chunk:
                return
            total += len(chunk)

    def _send_and_receive(self, payload: bytearray) -> bytearray:
        if not self.sock:
            self.connect()

        payload.append(self._calc_xor(payload))
        tx_frame = self._stuff_bytes(payload)
        deadline = time.monotonic() + self.timeout

        try:
            self._drain(deadline)
            self.sock.settimeout(max(0.001, deadline - time.monotonic()))
            self.sock.sendall(tx_frame)
            return self._unstuff_and_validate(self._recv_until_end(deadline))
        except (ConnectionError, TimeoutError, socket.timeout, OSError):
            # Fecha para permitir reconexão na próxima operação.
            self.close()
            raise


__all__ = [
    "APR03Error",
    "APR03VerificationError",
    "AtosAPR03",
    "AtosAPR03TCP",
    "parse_serial_format",
]
