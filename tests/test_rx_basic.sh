#!/bin/bash
# Test básico del módulo RX (M1).
#
# Modo 1 — Self-test (sin hardware):
#   ./test_rx_basic.sh --self-test
#
# Modo 2 — RX con bladeRF + LILYGO transmitiendo:
#   ./test_rx_basic.sh --live
#
# Modo 3 — RX con fichero IQ offline:
#   ./test_rx_basic.sh --file <captura_sc16q11.bin>

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$REPO_DIR/scripts/env.sh"

case "${1:-}" in
    --self-test)
        echo "=== M1 Self-Test: generando y demodulando señal de prueba ==="
        $PY "$REPO_DIR/src/rx/rx_demod.py" --sf 7 --self-test --timeout 5
        echo
        echo "Verifica que aparezca 'CRC valid!' y '1 tramas decodificadas'."
        ;;

    --live)
        FREQ="${2:-868e6}"
        SF="${3:-7}"
        GAIN="${4:-60}"
        TIMEOUT="${5:-30}"
        echo "=== M1 RX Live: freq=$FREQ sf=$SF gain=$GAIN timeout=${TIMEOUT}s ==="
        echo "Asegúrate de que el LILYGO esté transmitiendo (sketch RadioLib)."
        $PY "$REPO_DIR/src/rx/rx_demod.py" --freq "$FREQ" --sf "$SF" --gain "$GAIN" --timeout "$TIMEOUT"
        ;;

    --file)
        FILE="$2"
        if [ -z "$FILE" ]; then
            echo "Uso: $0 --file <captura_sc16q11.bin>"
            exit 1
        fi
        echo "=== M1 RX Offline: $FILE ==="
        $PY "$REPO_DIR/src/rx/rx_demod.py" --sf 7 --file-source "$FILE" --timeout 10
        ;;

    *)
        echo "Uso: $0 [--self-test | --live [freq] [sf] [gain] [timeout] | --file <iq_file>]"
        echo ""
        echo "  --self-test       Demodula una señal generada internamente (sin hardware)"
        echo "  --live [freq]     RX continuo con bladeRF (default: 868e6, sf=7, gain=60, timeout=30s)"
        echo "  --file <path>     Demodula un fichero IQ SC16Q11 offline"
        exit 1
        ;;
esac
