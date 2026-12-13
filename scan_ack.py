from __future__ import annotations

import argparse
import os
from datetime import datetime

import serial

from APR03 import AtosAPR03, parse_serial_format


DEFAULT_BAUD_RATES = (
    1200,
    2400,
    4800,
    9600,
    19200,
    38400,
    57600,
    115200,
)
DEFAULT_SLAVE_IDS = tuple(range(1, 32))
# No modo verbose, cada escravo recebe até três tentativas.
# Sem --verbose, a varredura mantém uma tentativa e a saída básica.
VERBOSE_ATTEMPTS = 3


def default_port() -> str:
    # Sem --port, usa COM3 no Windows ou /dev/ttyUSB0 nos demais sistemas.
    # Não há detecção automática de portas disponíveis.
    if os.name == "nt":
        return "COM3"
    return "/dev/ttyUSB0"


def parse_baud_rates(value: str) -> tuple[int, ...]:
    try:
        baud_rates = tuple(int(item.strip()) for item in value.split(","))
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "As taxas devem ser números separados por vírgulas"
        ) from error

    if not baud_rates or any(rate <= 0 for rate in baud_rates):
        raise argparse.ArgumentTypeError(
            "Informe uma ou mais taxas de transmissão positivas"
        )

    return baud_rates


def parse_slave_ids(value: str) -> tuple[int, ...]:
    slave_ids = set()

    try:
        for item in value.split(","):
            item = item.strip()
            if "-" in item:
                start, end = (int(part) for part in item.split("-", 1))
                if start > end:
                    raise ValueError
                slave_ids.update(range(start, end + 1))
            else:
                slave_ids.add(int(item))
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Os escravos devem ser números ou intervalos separados por vírgulas"
        ) from error

    if not slave_ids or any(slave_id < 1 or slave_id > 31 for slave_id in slave_ids):
        raise argparse.ArgumentTypeError(
            "Os identificadores de escravo devem estar entre 1 e 31 "
            "(0 é reservado ao mestre)"
        )

    return tuple(sorted(slave_ids))


def parse_serial_format_argument(value: str) -> str:
    try:
        parse_serial_format(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    return value.upper().replace(" ", "")


def parse_address(value: str) -> int:
    try:
        if value.lower().startswith("0x"):
            address = int(value, 16)
        else:
            address = int(value, 10)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Informe um endereço decimal ou hexadecimal, por exemplo 0x0400"
        ) from error

    if address < 0 or address > 0xFFFF:
        raise argparse.ArgumentTypeError(
            "O endereço deve estar entre 0 e 65535"
        )
    return address


def timestamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


def verbose_log(message: str) -> None:
    print(f"[{timestamp()}] {message}")


def scan(
    port: str,
    baud_rates: tuple[int, ...],
    slave_ids: tuple[int, ...],
    timeout: float,
    serial_format: str = "8N1",
    verbose: bool = False,
    ping_address: int = 0x0400,
) -> list[tuple[int, int]]:
    found = []

    for baud_rate in baud_rates:
        if verbose:
            verbose_log(f"Tentando comunicação na porta {port} a {baud_rate} bps")
        else:
            print(f"\nTestando {baud_rate} bps...")

        try:
            clp = AtosAPR03(
                port=port,
                baudrate=baud_rate,
                timeout=timeout,
                serial_format=serial_format,
            )
        except serial.SerialException as error:
            if verbose:
                verbose_log(
                    f"Não foi possível abrir {port} a {baud_rate} bps: {error}"
                )
            else:
                print(f"  Não foi possível abrir {port}: {error}")
            continue

        try:
            for slave_id in slave_ids:
                attempts = VERBOSE_ATTEMPTS if verbose else 1

                for attempt in range(1, attempts + 1):
                    if verbose:
                        verbose_log(
                            f"Escravo {slave_id}: tentativa {attempt}/{attempts}"
                        )

                    try:
                        if clp.ping(slave_id, ping_address):
                            if verbose:
                                verbose_log(
                                    f"Escravo {slave_id}: respondeu "
                                    f"a {baud_rate} bps"
                                )
                            else:
                                print(f"  Escravo {slave_id}: respondeu")
                            found.append((baud_rate, slave_id))
                            break

                        if verbose:
                            verbose_log(
                                f"Escravo {slave_id}: sem resposta "
                                f"na tentativa {attempt}/{attempts}"
                            )
                    except TimeoutError:
                        if verbose:
                            verbose_log(
                                f"Escravo {slave_id}: timeout na tentativa "
                                f"{attempt}/{attempts}"
                            )
                    except ValueError as error:
                        if verbose:
                            verbose_log(
                                f"Escravo {slave_id}: resposta inválida "
                                f"na tentativa {attempt}/{attempts}: {error}"
                            )
                        else:
                            print(
                                f"  Escravo {slave_id}: resposta inválida "
                                f"({error})"
                            )
                    except serial.SerialException as error:
                        if verbose:
                            verbose_log(
                                f"Erro serial no escravo {slave_id}, tentativa "
                                f"{attempt}/{attempts}: {error}"
                            )
                        else:
                            print(
                                f"  Escravo {slave_id}: erro serial ({error})"
                            )
                    except OSError as error:
                        if verbose:
                            verbose_log(
                                f"Erro de E/S no escravo {slave_id}, tentativa "
                                f"{attempt}/{attempts}: {error}"
                            )
                        else:
                            print(
                                f"  Escravo {slave_id}: erro de E/S ({error})"
                            )
        finally:
            clp.close()

    return found


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Varre taxas de transmissão e escravos APR03 pela porta serial."
        )
    )
    parser.add_argument(
        "--port",
        default=default_port(),
        help="Porta serial (padrão: COM3 no Windows ou /dev/ttyUSB0)",
    )
    parser.add_argument(
        "--baudrates",
        type=parse_baud_rates,
        default=DEFAULT_BAUD_RATES,
        help=(
            "Taxas separadas por vírgulas "
            "(padrão: todas as taxas configuradas no arquivo)"
        ),
    )
    parser.add_argument(
        "--slaves",
        type=parse_slave_ids,
        default=DEFAULT_SLAVE_IDS,
        help="Escravos separados por vírgulas ou intervalos (padrão: 1-31)",
    )
    parser.add_argument(
        "--address",
        type=parse_address,
        default=0x0400,
        help=(
            "Endereço lido para testar o enlace (padrão: 0x0400); "
            "o teste usa PVAR em vez de ACK para ignorar eco local"
        ),
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.2,
        help="Timeout de cada tentativa em segundos (padrão: 0.2)",
    )
    parser.add_argument(
        "--format",
        dest="serial_format",
        type=parse_serial_format_argument,
        default="8N1",
        help="Formato serial, por exemplo 8N1, 8N2, 7N1 ou 8E1 (padrão: 8N1)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help=(
            "Mostra timestamp, porta, taxa, escravo e tentativas "
            "(padrão: saída básica)"
        ),
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.timeout <= 0:
        parser.error("O timeout deve ser maior que zero")

    print(f"Porta: {args.port}")
    print(f"Taxas: {', '.join(str(rate) for rate in args.baudrates)}")
    print(f"Formato serial: {args.serial_format}")
    if len(args.slaves) == 31:
        slave_description = f"{args.slaves[0]}-{args.slaves[-1]}"
    else:
        slave_description = ", ".join(str(slave_id) for slave_id in args.slaves)
    print(f"Escravos: {slave_description}")
    print(f"Endereço de teste: 0x{args.address:04X}")

    found = scan(
        port=args.port,
        baud_rates=args.baudrates,
        slave_ids=args.slaves,
        timeout=args.timeout,
        serial_format=args.serial_format,
        verbose=args.verbose,
        ping_address=args.address,
    )

    print("\nResultado:")
    if not found:
        print("Nenhum escravo respondeu.")
        return 1

    for baud_rate, slave_id in found:
        print(f"  {baud_rate} bps - escravo {slave_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
