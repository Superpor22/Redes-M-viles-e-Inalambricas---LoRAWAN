#!/bin/bash
# Arranca bladeRF-cli rx en modo continuo, volcando SC16Q11 a una FIFO.
# Se ejecuta en background por rx_demod.py; también se puede lanzar solo.
#
# Uso:
#   ./run_bladerf_rx.sh [freq_hz] [gain]
#   ./run_bladerf_rx.sh 868e6 50

set -e

FREQ=${1:-868M}
GAIN=${2:-50}
FIFO=/tmp/rx_sc16q11_fifo

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
source "$REPO_DIR/scripts/env.sh"

echo "[bladeRF-rx] Iniciando RX continuo: freq=$FREQ gain=${GAIN}dB → $FIFO"
$BLADERF \
  -e "set frequency rx $FREQ" \
  -e "set samplerate rx 1M" \
  -e "set bandwidth rx 1.5M" \
  -e "set agc off" \
  -e "set gain rx ${GAIN}" \
  -e "rx config file=${FIFO} format=bin samples=4096" \
  -e "rx start" \
  -e "rx wait 0"
