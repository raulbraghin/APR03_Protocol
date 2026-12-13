# Protocolo APR03 — Resumo Técnico

Especificação de comunicação serial para controladores programáveis Atos (linhas MPC1600 e MPC4004).

## 1. Camada Física e Enlace

* **Interface:** Barramento RS485 assíncrono em modo half-duplex.
* **Arquitetura:** Rede mestre-escravo (endereço `0x00` reservado ao mestre; até 31 escravos de `0x01` a `0x1F`).
* **Parâmetros de porta:** Taxa de 1200 a 57600 bps, 8 bits de dados, 1 stop bit e sem paridade.
* **Verificação de integridade:** Checagem longitudinal obtida pelo XOR de todos os bytes úteis do quadro.

## 2. Estrutura do Quadro e Transporte

* **Delimitadores:** Todo pacote inicia com o byte `0x5A` e encerra com `0x5B`.
* **Transparência (byte stuffing):** Para não confundir dados com delimitadores, valores especiais no corpo da mensagem são substituídos antes do envio:
  * `0x5A` -> `0x50 0x0A`
  * `0x5B` -> `0x50 0x0B`
  * `0x50` -> `0x50 0x00`
* **Byte de controle (`f/e`):** Os 3 bits mais significativos (`bits 7..5`) definem o código da função e os 5 bits inferiores (`bits 4..0`) indicam o endereço da estação.

## 3. Principais Operações

O protocolo define oito códigos de função para leitura, escrita e controle no barramento:

1. **PBYT / BYT (`101` / `011`):** Leitura e escrita de 1 byte único usando endereço de 16 bits (MSB/LSB).
2. **PVAR / VAR (`001` / `000`):** Leitura e escrita de uma variável de 2 bytes (word).
3. **PBLOC / BLOC (`111` / `100`):** Transferência em bloco de até 8 bytes consecutivos a partir de um endereço inicial.
4. **Demais comandos:** Inclui `ACK` (`110`) para confirmação/teste de enlace e `BBROAD` (`010`) para envio em difusão sem resposta dos escravos.

## 4. Mapa de Memória (MPC1600 / MPC4004)

* **Flags internos (`0x0000` a `0x03FF`):** Representam estados lógicos (bit 0 indica ligado/desligado; bits 6 e 7 são reservados).
* **Registros (`0x0400` em diante):** Palavras de 16 bits (byte par = MSB, byte ímpar = LSB) usadas para valores decimais, hexadecimais, ASCII ou temporizadores em formato BCD.
* **Tratamento de falhas:** Não há resposta negativa (NACK); erros de paridade, enquadramento ou endereço resultam em silêncio no barramento.
