from __future__ import annotations

import argparse
import json
import socket
import sys
from datetime import datetime

import serial

from APR03 import (
    APR03VerificationError,
    AtosAPR03,
    AtosAPR03TCP,
    parse_serial_format,
)


DEFAULT_ADDRESS = 0x0400
DEFAULT_BAUD_RATE = 9600
DEFAULT_SERIAL_FORMAT = "8N1"
DEFAULT_TIMEOUT = 1.0


def default_serial_port() -> str:
    # O padrão solicitado é COM3, inclusive em sistemas que não sejam Windows.
    return "COM3"


def parse_positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Informe um número inteiro") from error

    if parsed <= 0:
        raise argparse.ArgumentTypeError("O valor deve ser maior que zero")
    return parsed


def parse_word_value(value: str) -> int:
    try:
        if value.lower().startswith("0x"):
            parsed = int(value, 16)
        else:
            parsed = int(value, 10)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Informe um valor decimal ou hexadecimal, por exemplo 500 ou 0x01F4"
        ) from error

    if parsed < 0 or parsed > 0xFFFF:
        raise argparse.ArgumentTypeError(
            "O valor deve estar entre 0 e 65535"
        )
    return parsed


def parse_word_values(value: str) -> tuple[int, ...]:
    try:
        values = tuple(parse_word_value(item.strip()) for item in value.split(","))
    except argparse.ArgumentTypeError as error:
        raise argparse.ArgumentTypeError(
            "Use valores separados por vírgulas, por exemplo 10,0x01F4"
        ) from error

    if not values:
        raise argparse.ArgumentTypeError("Informe pelo menos um valor")
    return values


def parse_address(value: str) -> int:
    try:
        if value.lower().startswith("0x"):
            address = int(value, 16)
        else:
            address = int(value, 10)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Informe um endereço decimal ou hexadecimal, por exemplo 1024 ou 0x0400"
        ) from error

    if address < 0 or address > 0xFFFF:
        raise argparse.ArgumentTypeError(
            "O endereço deve estar entre 0 e 65535"
        )
    return address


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
            "Use números ou intervalos separados por vírgulas, por exemplo 1,3-5"
        ) from error

    if not slave_ids or any(slave_id < 1 or slave_id > 31 for slave_id in slave_ids):
        raise argparse.ArgumentTypeError(
            "Os escravos devem estar entre 1 e 31 (0 é reservado ao mestre)"
        )
    return tuple(sorted(slave_ids))


def parse_serial_format_argument(value: str) -> str:
    try:
        parse_serial_format(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    return value.upper().replace(" ", "")


def timestamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


def verbose_log(message: str) -> None:
    print(f"[{timestamp()}] {message}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lê ou escreve registradores APR03 via serial/RS-485 ou TCP."
    )
    parser.add_argument(
        "--operation",
        choices=("read", "write"),
        default="read",
        help="Operação a executar (padrão: read)",
    )
    parser.add_argument(
        "--transport",
        choices=("serial", "tcp"),
        default="serial",
        help="Tipo de transporte (padrão: serial)",
    )
    parser.add_argument(
        "--port",
        default=default_serial_port(),
        help="Porta serial (padrão: COM3)",
    )
    parser.add_argument(
        "--ip",
        help="IP do conversor Ethernet-Serial; obrigatório com --transport tcp",
    )
    parser.add_argument(
        "--tcp-port",
        type=parse_positive_int,
        default=1001,
        help="Porta TCP do conversor (padrão: 1001)",
    )
    parser.add_argument(
        "--baud",
        "--baudrate",
        dest="baud_rate",
        type=parse_positive_int,
        default=DEFAULT_BAUD_RATE,
        help="Taxa serial em bps (padrão: 9600)",
    )
    parser.add_argument(
        "--format",
        dest="serial_format",
        type=parse_serial_format_argument,
        default=DEFAULT_SERIAL_FORMAT,
        help="Formato serial, por exemplo 8N1, 8N2, 7N1 ou 8E1 (padrão: 8N1)",
    )
    parser.add_argument(
        "--slaves",
        "--slave",
        dest="slave_ids",
        type=parse_slave_ids,
        default=(1,),
        help="Escravos separados por vírgulas ou intervalos (padrão: 1)",
    )
    parser.add_argument(
        "--address",
        type=parse_address,
        default=DEFAULT_ADDRESS,
        help="Endereço inicial decimal ou hexadecimal (padrão: 0x0400)",
    )
    parser.add_argument(
        "--count",
        type=parse_positive_int,
        default=None,
        help="Quantidade de registradores consecutivos (padrão: 1)",
    )
    parser.add_argument(
        "--values",
        "--value",
        dest="values",
        type=parse_word_values,
        default=None,
        help=(
            "Valores WORD separados por vírgulas para escrita; "
            "exemplo: 10,0x01F4"
        ),
    )
    parser.add_argument(
        "--repeat",
        "--repetitions",
        dest="repeat",
        type=parse_positive_int,
        default=1,
        help="Quantidade de repetições da leitura (padrão: 1)",
    )
    parser.add_argument(
        "--no-verify",
        dest="no_verify",
        action="store_true",
        help=(
            "Não relê o registrador após a escrita "
            "(padrão: verifica a gravação com uma leitura)"
        ),
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="Timeout de cada leitura em segundos (padrão: 1)",
    )
    parser.add_argument(
        "--output",
        choices=("table", "json"),
        default="table",
        help="Formato de saída (padrão: table)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Mostra etapas e erros detalhados em stderr",
    )
    return parser


def create_client(args: argparse.Namespace):
    if args.transport == "serial":
        return AtosAPR03(
            port=args.port,
            baudrate=args.baud_rate,
            timeout=args.timeout,
            serial_format=args.serial_format,
        )

    client = AtosAPR03TCP(
        ip=args.ip,
        port=args.tcp_port,
        timeout=args.timeout,
    )
    try:
        client.connect()
    except Exception:
        client.close()
        raise
    return client


def read_records(
    client,
    slave_ids: tuple[int, ...],
    address: int,
    count: int,
    repeat: int,
    verbose: bool = False,
) -> list[dict]:
    records = []

    for repetition in range(1, repeat + 1):
        for slave_id in slave_ids:
            for offset in range(count):
                register_address = address + offset
                record = {
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "repetition": repetition,
                    "slave": slave_id,
                    "address": register_address,
                    "address_hex": f"0x{register_address:04X}",
                    "register_type": "word16",
                    "operation": "read",
                    "value": None,
                    "hex": None,
                    "status": "error",
                    "error": None,
                }

                if verbose:
                    verbose_log(
                        f"Leitura repetição={repetition} escravo={slave_id} "
                        f"endereço=0x{register_address:04X}"
                    )

                try:
                    value = client.read_register(slave_id, register_address)
                    record["value"] = value
                    record["hex"] = f"0x{value:04X}"
                    record["status"] = "ok"
                except TimeoutError as error:
                    record["error"] = f"Timeout: {error}"
                except (ConnectionError, socket.timeout) as error:
                    record["error"] = f"Erro de conexão: {error}"
                except serial.SerialException as error:
                    record["error"] = f"Erro serial: {error}"
                except ValueError as error:
                    record["error"] = f"Resposta inválida: {error}"
                except OSError as error:
                    record["error"] = f"Erro de E/S: {error}"

                if verbose and record["error"]:
                    verbose_log(record["error"])
                records.append(record)

    return records


def write_records(
    client,
    slave_ids: tuple[int, ...],
    address: int,
    values: tuple[int, ...],
    repeat: int,
    verbose: bool = False,
    verify: bool = True,
) -> list[dict]:
    records = []

    for repetition in range(1, repeat + 1):
        for slave_id in slave_ids:
            for offset, value in enumerate(values):
                register_address = address + offset
                record = {
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "repetition": repetition,
                    "slave": slave_id,
                    "address": register_address,
                    "address_hex": f"0x{register_address:04X}",
                    "register_type": "word16",
                    "operation": "write",
                    "value": value,
                    "hex": f"0x{value:04X}",
                    "status": "error",
                    "error": None,
                }

                if verbose:
                    verbose_log(
                        f"Escrita repetição={repetition} escravo={slave_id} "
                        f"endereço=0x{register_address:04X} valor={value}"
                    )

                try:
                    confirmed = client.write_register(
                        slave_id,
                        register_address,
                        value,
                        verify=verify,
                    )
                    if confirmed:
                        record["status"] = "ok"
                    else:
                        record["error"] = "CLP não confirmou a escrita"
                except APR03VerificationError as error:
                    record["error"] = f"Verificação falhou: {error}"
                except TimeoutError as error:
                    record["error"] = f"Timeout: {error}"
                except (ConnectionError, socket.timeout) as error:
                    record["error"] = f"Erro de conexão: {error}"
                except serial.SerialException as error:
                    record["error"] = f"Erro serial: {error}"
                except ValueError as error:
                    record["error"] = f"Resposta inválida: {error}"
                except OSError as error:
                    record["error"] = f"Erro de E/S: {error}"

                if verbose and record["error"]:
                    verbose_log(record["error"])
                records.append(record)

    return records


def print_table(records: list[dict]) -> None:
    columns = (
        ("time", "Hora"),
        ("repetition", "Rep"),
        ("slave", "Escravo"),
        ("address_hex", "Endereço"),
        ("operation", "Operação"),
        ("value", "Decimal"),
        ("hex", "Hex"),
        ("status", "Status"),
        ("error", "Erro"),
    )
    rows = []

    for record in records:
        row = []
        for key, _ in columns:
            if key == "time":
                value = record["timestamp"][11:19]
            elif key == "value":
                value = "" if record["value"] is None else str(record["value"])
            elif key == "hex":
                value = "" if record["hex"] is None else record["hex"]
            elif key == "error":
                value = "" if record["error"] is None else record["error"]
            else:
                value = str(record[key])
            row.append(value)
        rows.append(row)

    widths = [
        max(len(title), *(len(row[index]) for row in rows))
        for index, (_, title) in enumerate(columns)
    ]
    header = " | ".join(
        title.ljust(widths[index])
        for index, (_, title) in enumerate(columns)
    )
    separator = "-+-".join("-" * width for width in widths)

    print(header)
    print(separator)
    for row in rows:
        print(
            " | ".join(
                value.ljust(widths[index])
                for index, value in enumerate(row)
            )
        )


def print_json(records: list[dict], args: argparse.Namespace) -> None:
    payload = {
        "configuration": {
            "transport": args.transport,
            "operation": args.operation,
            "serial_port": args.port if args.transport == "serial" else None,
            "ip": args.ip if args.transport == "tcp" else None,
            "tcp_port": args.tcp_port if args.transport == "tcp" else None,
            "baud_rate": (
                args.baud_rate if args.transport == "serial" else None
            ),
            "serial_format": (
                args.serial_format if args.transport == "serial" else None
            ),
            "slave_ids": list(args.slave_ids),
            "start_address": args.address,
            "start_address_hex": f"0x{args.address:04X}",
            "count": args.count,
            "repeat": args.repeat,
            "timeout": args.timeout,
            "register_type": "word16",
            "values": list(args.values) if args.values else None,
            "verify": (not args.no_verify) if args.operation == "write" else None,
        },
        "results": records,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.timeout <= 0:
        parser.error("O timeout deve ser maior que zero")

    if args.transport == "tcp" and not args.ip:
        parser.error("--ip é obrigatório com --transport tcp")

    if args.operation == "write":
        if args.values is None:
            parser.error("--values é obrigatório com --operation write")
        if args.count is None:
            args.count = len(args.values)
        if args.count != len(args.values):
            parser.error(
                "--count deve ser igual à quantidade de valores informados"
            )
    else:
        if args.values is not None:
            parser.error("--values só pode ser usado com --operation write")
        if args.count is None:
            args.count = 1

    if args.address + args.count - 1 > 0xFFFF:
        parser.error(
            "O intervalo de endereços ultrapassa o limite de 0xFFFF"
        )

    if args.tcp_port > 65535:
        parser.error("A porta TCP deve estar entre 1 e 65535")


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    validate_args(parser, args)

    if args.output == "table":
        print(f"Transporte: {args.transport}")
        if args.transport == "serial":
            print(
                f"Serial: {args.port} | {args.baud_rate} bps | "
                f"{args.serial_format}"
            )
        else:
            print(f"TCP: {args.ip}:{args.tcp_port}")
        print(
            f"Escravos: {', '.join(str(slave_id) for slave_id in args.slave_ids)}"
        )
        print(
            f"Endereço inicial: 0x{args.address:04X} | "
            f"Operação: {args.operation} | Quantidade: {args.count} | "
            f"Repetições: {args.repeat}"
        )

    client = None
    try:
        client = create_client(args)
        if args.operation == "read":
            records = read_records(
                client=client,
                slave_ids=args.slave_ids,
                address=args.address,
                count=args.count,
                repeat=args.repeat,
                verbose=args.verbose,
            )
        else:
            records = write_records(
                client=client,
                slave_ids=args.slave_ids,
                address=args.address,
                values=args.values,
                repeat=args.repeat,
                verbose=args.verbose,
                verify=not args.no_verify,
            )
    except (TimeoutError, ConnectionError, socket.timeout, serial.SerialException,
            ValueError, OSError) as error:
        if args.output == "json":
            payload = {
                "configuration": {
                    "transport": args.transport,
                    "error": str(error),
                },
                "results": [],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Erro ao abrir comunicação: {error}", file=sys.stderr)
        return 1
    finally:
        if client:
            client.close()

    if args.output == "json":
        print_json(records, args)
    else:
        print_table(records)

    failures = [
        record for record in records if record["status"] != "ok"
    ]
    return 0 if records and not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
