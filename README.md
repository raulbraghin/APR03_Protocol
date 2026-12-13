# Biblioteca Python para o protocolo APR03

Biblioteca Python para comunicação com CLPs da ATOS pelo protocolo APR03.

O projeto oferece duas formas de transporte em um único arquivo:

- `AtosAPR03`: comunicação serial/RS-485.
- `AtosAPR03TCP`: comunicação TCP com um conversor Ethernet-Serial.

O protocolo APR03 é encapsulado pelos mesmos delimitadores, escapes e checksum nas duas formas de transporte.

## Requisitos

- Python 3.8 ou superior.
- `pyserial` para comunicação serial.

O módulo `socket` utilizado pela comunicação Ethernet é parte da biblioteca padrão do Python e não precisa ser instalado.

Instale o `pyserial`:

Execute o comando `pip install pyserial`.

Em ambientes com várias versões do Python, utilize:

Execute `python -m pip install pyserial`.

## Arquivos

Todo o código da biblioteca fica em `APR03.py`.

O arquivo `test_scan.py` é um utilitário de varredura para descobrir a taxa
de transmissão e o endereço do escravo.

O arquivo `read_registers.py` lê ou escreve registradores APR03 e permite
saída em tabela ou JSON.

## Importação

A biblioteca é importada pelos nomes `AtosAPR03` e `AtosAPR03TCP`.

## Comunicação serial/RS-485

A classe `AtosAPR03` abre uma porta serial usando:

- 9600 bps por padrão.
- 8 bits de dados.
- Sem paridade.
- 1 bit de parada.
- Timeout de 0,5 segundo por padrão.

### Parâmetros do construtor

`AtosAPR03(port, baudrate=9600, timeout=0.5, serial_format="8N1")`

- `port`: porta serial, por exemplo `COM3` no Windows ou `/dev/ttyUSB0` no Linux.
- `baudrate`: taxa de transmissão. O padrão é 9600 bps.
- `timeout`: tempo máximo de espera pela resposta, em segundos.
- `serial_format`: formato serial. O padrão é `8N1`.

Formatos suportados:

- `7N1`, `7N2`, `7E1`, `7O1`.
- `8N1`, `8N2`, `8E1`, `8O1`.

## Comunicação Ethernet

A classe `AtosAPR03TCP` se conecta ao conversor Ethernet-Serial por TCP. Ela envia o protocolo APR03 pelo canal TCP, que repassa os dados ao CLP pela interface serial.

O método `connect()` pode ser chamado explicitamente, mas também é executado automaticamente na primeira operação quando a conexão ainda não foi aberta.

### Parâmetros do construtor

`AtosAPR03TCP(ip, port=1001, timeout=1.0)`

- `ip`: endereço IP do conversor Ethernet-Serial.
- `port`: porta TCP configurada no conversor. O padrão é 1001.
- `timeout`: tempo máximo de espera pela resposta, em segundos.

## Métodos disponíveis

### `ping(slave_id, address=0x0400)`

Testa o enlace com uma leitura `PVAR` do endereço informado e retorna `True`
quando o escravo responde com o frame esperado.

O teste não usa o comando `ACK` porque a resposta de `ACK` é idêntica ao
pedido: em adaptadores RS-485 com echo local, o próprio frame transmitido
seria aceito como resposta. Como a resposta de `PVAR` tem comando e tamanho
diferentes, o eco é rejeitado.

### `read_register(slave_id, address)`

Lê um registrador de 16 bits usando o comando `PVAR`.

O valor é retornado como inteiro Python. Os dois bytes recebidos são interpretados em formato Big-Endian.

### `write_register(slave_id, address, value, verify=True)`

Escreve um registrador de 16 bits usando o comando `VAR`.

Retorna `True` somente quando o escravo responde com o `ACK` esperado. Com
`verify=True` (padrão), o valor é relido após o `ACK`; se a releitura não
conferir, é levantada `APR03VerificationError`. Isso evita que um `ACK`
atrasado de uma escrita anterior seja aceito como confirmação.

### `close()`

Fecha a porta serial ou a conexão TCP.

## Formato do protocolo

Cada payload APR03 recebe um byte XOR ao final. A mensagem completa é
delimitada e transportada como `5A | payload | XOR | 5B`.

Os bytes especiais são substituídos por sequências de escape:

| Byte original | Sequência transmitida |
|---|---|
| `5A` | `50 0A` |
| `5B` | `50 0B` |
| `50` | `50 00` |

A biblioteca:

- adiciona o checksum XOR;
- aplica os escapes;
- valida os delimitadores;
- desfaz os escapes;
- valida o checksum recebido;
- valida o escravo e o endereço em respostas de leitura.

## Códigos de comando

Os três bits mais significativos do primeiro byte identificam o comando:

| Código | Valor | Uso |
|---|---:|---|
| `CMD_VAR` | `0x00` | Escrita de 2 bytes ou resposta de `PVAR` |
| `CMD_PVAR` | `0x20` | Solicitação de 2 bytes |
| `CMD_BBROAD` | `0x40` | Broadcast |
| `CMD_BYT` | `0x60` | Escrita de 1 byte ou resposta de `PBYT` |
| `CMD_BLOC` | `0x80` | Escrita de bloco ou resposta de `PBLOC` |
| `CMD_PBYT` | `0xA0` | Solicitação de 1 byte |
| `CMD_ACK` | `0xC0` | Teste ou confirmação de escrita |
| `CMD_PBLOC` | `0xE0` | Solicitação de bloco |

Os cinco bits menos significativos do primeiro byte identificam o escravo.

## Validação de respostas

Ao ler um registrador, a biblioteca aceita somente uma resposta que contenha:

- o comando `CMD_VAR`;
- o mesmo identificador de escravo solicitado;
- o mesmo endereço solicitado;
- cinco bytes no payload;
- checksum XOR válido.

Uma resposta de outro escravo ou endereço gera `ValueError`.

## Tratamento de erros

Exemplos de exceções:

- `TimeoutError`: o CLP não respondeu na comunicação serial.
- `socket.timeout`: o conversor TCP não respondeu dentro do timeout.
- `ConnectionError`: a conexão TCP foi encerrada pelo conversor.
- `ValueError`: frame inválido, escape inválido, checksum incorreto ou resposta inesperada.
- `APR03VerificationError`: a escrita recebeu `ACK`, mas a releitura não conferiu com o valor gravado.
- `serial.SerialException`: falha na abertura ou operação da porta serial.

## Considerações de uso

- Confirme a porta serial, a taxa de transmissão e o endereço do escravo no CLP.
- Em RS-485, configure o conversor ou adaptador para o modo adequado de transmissão e recepção.
- Confirme a porta TCP configurada no conversor Ethernet-Serial.
- O endereço do escravo deve estar no intervalo de 1 a 31; `0x00` é reservado ao mestre.
- Endereços e valores devem estar no intervalo de 0 a 65535.
- Não execute operações simultâneas sobre a mesma instância da biblioteca. Uma operação deve terminar antes da próxima.
- Teste primeiro com `ping()` antes de ler ou escrever registros.
- Faça backups da configuração do CLP antes de executar escritas.

## Varredura automática

O arquivo `test_scan.py` testa todas as taxas configuradas no script e todos
os escravos de 0 a 31.

Sem parâmetros, ele usa:

- porta `COM3` no Windows (`os.name == "nt"`);
- porta `/dev/ttyUSB0` em qualquer outro sistema operacional;
- taxas `1200`, `2400`, `4800`, `9600`, `19200`, `38400`, `57600` e
  `115200` bps;
- escravos de 1 a 31;
- timeout de 0,2 segundo por tentativa.

Essa escolha não procura portas disponíveis: o script usa diretamente a porta
padrão correspondente ao sistema operacional. Para utilizar outra porta,
informe `--port`.

Execute:

```bash
python test_scan.py
```

Também é possível escolher a porta, as taxas e os escravos:

```bash
python test_scan.py --port COM5 --baudrates 9600,19200 --slaves 1-5
```

Para usar outro formato serial, informe `--format`. O padrão é `8N1`:

```bash
python test_scan.py --port COM5 --format 8N2
```

Para acompanhar cada etapa da varredura, inclua `--verbose`:

```bash
python test_scan.py --verbose
```

O modo verbose mostra timestamp no formato `HH:mm:ss`, porta, taxa de
transmissão, escravo, número da tentativa e timeout. Cada escravo é tentado
até três vezes nesse modo.

Sem `--verbose`, o programa mantém a saída básica, sem timestamps, e faz uma
tentativa por escravo.

Opções disponíveis:

```text
--port PORTA          Porta serial
--baudrates 9600,19200
                      Taxas separadas por vírgulas
--slaves 1-5,10       Escravos separados por vírgulas ou intervalos
--address 0x0400      Endereço lido para testar o enlace (padrão: 0x0400)
--timeout 0.5         Timeout de cada tentativa em segundos
--format 8N2          Formato serial (padrão: 8N1)
--verbose             Mostra detalhes com timestamp e três tentativas
```

## Limitações atuais

A biblioteca implementa:

- teste de comunicação com `ACK`;
- leitura de registrador de 16 bits com `PVAR`;
- escrita de registrador de 16 bits com `VAR`.

Os comandos `BYT`, `BLOC`, `PBYT` e `PBLOC` estão definidos como constantes, mas ainda não possuem métodos públicos específicos.

## Leitura e escrita de registradores

O arquivo `read_registers.py` lê ou escreve registradores WORD de 16 bits.

Sem parâmetros, ele usa:

- transporte serial;
- operação de leitura;
- porta `COM3`;
- baud 9600;
- formato `8N1`;
- escravo 1;
- endereço inicial `0x0400`;
- um registrador;
- uma repetição;
- timeout de 1 segundo;
- saída em tabela.

Execute:

```bash
python read_registers.py
```

Para escrever um registrador:

```bash
python read_registers.py --operation write --address 0x0402 --values 500
```

Para escrever vários registradores consecutivos:

```bash
python read_registers.py --operation write --address 0x0400 --values 10,20,0x0064
```

Quando `--count` não é informado, a quantidade é definida automaticamente:

- leitura: 1 registrador;
- escrita: quantidade de valores informados em `--values`.

Também é possível informar `--count` explicitamente. Na escrita, ele deve ser
igual à quantidade de valores.

Exemplo para ler cinco registradores, três vezes, de dois escravos:

```bash
python read_registers.py --slaves 1,3-4 --address 0x0400 --count 5 --repeat 3
```

Exemplo completo de leitura, escrita em lote e nova leitura:

```bash
# 1. Ler 10 registradores a partir de 0x0400
python read_registers.py --address 0x0400 --count 10

# 2. Escrever 4 registradores consecutivos a partir de 0x0402
python read_registers.py --operation write --address 0x0402 --values 500,600,700,800

# 3. Ler novamente os 10 registradores
python read_registers.py --address 0x0400 --count 10
```

As mesmas operações podem retornar JSON adicionando `--output json`:

```bash
python read_registers.py --address 0x0400 --count 10 --output json
python read_registers.py --operation write --address 0x0402 --values 500,600,700,800 --output json
python read_registers.py --address 0x0400 --count 10 --output json
```

Exemplo via TCP:

```bash
python read_registers.py --transport tcp --ip 192.168.1.100 --tcp-port 1001
```

Exemplo em JSON:

```bash
python read_registers.py --output json
```

Opções principais:

```text
--transport serial|tcp
--operation read|write
--port COM3
--ip 192.168.1.100
--tcp-port 1001
--baud 9600
--format 8N1
--slaves 1,3-4
--address 0x0400
--count 5
--values 10,20,0x0064
--repeat 3
--no-verify
--timeout 1
--output table|json
--verbose
```

`--values` é obrigatório na operação de escrita e não pode ser usado na
operação de leitura. Os valores podem ser decimais ou hexadecimais e devem
estar entre 0 e 65535.

Para TCP, a taxa e o formato serial são configurados no conversor
Ethernet-Serial. Os argumentos `--baud` e `--format` são usados somente no
transporte serial.
