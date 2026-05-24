#!/bin/bash
# Transmite un mensaje LoRa desde el bladeRF 2.0 micro hacia un receptor SX1276.
#
# Pipeline: gr-lora_sdr upstream genera IQ -> conversion SC16Q11 -> bladeRF-cli -> aire
#
# Parametros LoRa (compatibles con sketch RadioLib de la TTGO/LILYGO):
#   SF=7, BW=125 kHz, CR=4/5, sync=0x12, CRC=on, preamble=8, freq=868.0 MHz
#
# Uso:
#   ./lora_send.sh                          envia "HELLO" 10 veces, gain 40dB
#   ./lora_send.sh "Hola Mundo"             texto personalizado
#   ./lora_send.sh "Hola" 20                20 repeticiones
#   ./lora_send.sh "Hola" 20 50             20 repeticiones, gain 50dB
#
# Nota: la TTGO descarta los 4 primeros bytes del payload (cabecera fija de
# RadioLib \xff\xff\x00\x00). gen_iq.py los anade automaticamente.

set -e

TEXT=${1:-HELLO}
REPEATS=${2:-10}
GAIN=${3:-40}
FREQ=${4:-868M}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

source "$REPO_DIR/scripts/env.sh"

# Ficheros intermedios
IQ_RAW="$REPO_DIR/iq/_send_raw.iq"
IQ_SC16="$REPO_DIR/iq/_send_sc16q11.bin"
mkdir -p "$REPO_DIR/iq"

echo "=== [1/3] Generando IQ con upstream gr-lora_sdr ==="
echo "    texto='$TEXT'  (TTGO descartara los 4 bytes RadioLib y mostrara esto)"
$PY "$REPO_DIR/src/tx/gen_iq.py" --text "$TEXT" --out "$IQ_RAW" --freq "$FREQ" --repeats 1

echo
echo "=== [2/3] Convirtiendo a SC16Q11 (formato nativo bladeRF) ==="
$PY "$REPO_DIR/src/tx/iq_to_sc16q11.py" "$IQ_RAW" "$IQ_SC16"

echo
echo "=== [3/3] Transmitiendo via bladeRF-cli ==="
echo "    $FREQ | 1 Msps | bw 1.5 MHz | gain ${GAIN}dB | ${REPEATS} repeticiones"
$BLADERF \
  -e "set frequency tx $FREQ" \
  -e "set samplerate tx 1M" \
  -e "set bandwidth tx 1.5M" \
  -e "set gain tx ${GAIN}" \
  -e "tx config file=${IQ_SC16} format=bin repeat=${REPEATS} delay=1000000" \
  -e "tx start" \
  -e "tx wait" \
  -e "quit"

echo
echo "=== Listo ==="
