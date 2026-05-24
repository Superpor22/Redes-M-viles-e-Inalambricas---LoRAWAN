#!/bin/bash
# Test del Packet Forwarder Semtech UDP (M2).
#
# Modo 1 — Test de protocolo (sin red):
#   ./test_pf_local.sh --protocol
#
# Modo 2 — Test con nc simulando Network Server:
#   ./test_pf_local.sh --nc-test
#
# Modo 3 — Test integrado M1+M2 con LILYGO:
#   ./test_pf_local.sh --live

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$REPO_DIR/scripts/env.sh"
export PYTHONPATH="$REPO_DIR/src:$PYTHONPATH"

case "${1:-}" in
    --protocol)
        echo "=== M2 Test: Codificación/Decodificación del protocolo ==="
        $PY -c "
from packet_forwarder.protocol import *
import base64

eui = '11:22:33:44:55:66:77:88'
errors = 0

# PUSH_DATA roundtrip
f = {'payload': b'TEST', 'freq': 868.1, 'sf': 7, 'bw': 125, 'cr': 1, 'ts': 1000, 'rssi': -60, 'lsnr': 8.0, 'chan': 0, 'rfch': 0}
rxpk = [frame_to_rxpk(f)]
enc = encode_push_data(rxpk, eui)
dec = decode_message(enc)
if dec['identifier'] != PUSH_DATA or dec.get('gateway_eui') != eui:
    print('FAIL: PUSH_DATA roundtrip'); errors += 1
else: print('OK: PUSH_DATA roundtrip')

# PULL_DATA roundtrip
enc = encode_pull_data(eui)
dec = decode_message(enc)
if dec['identifier'] != PULL_DATA: print('FAIL: PULL_DATA'); errors += 1
else: print('OK: PULL_DATA roundtrip')

# PULL_RESP roundtrip
txpk = {'imme': False, 'freq': 868.1, 'rfch': 0, 'powe': 14, 'modu': 'LORA', 'datr': 'SF7BW125', 'codr': '4/5', 'ipol': True, 'size': 5, 'data': base64.b64encode(b'HELLO').decode()}
enc = encode_pull_resp(txpk)
dec = decode_message(enc)
if dec['identifier'] != PULL_RESP or 'json' not in dec: print('FAIL: PULL_RESP'); errors += 1
else: print('OK: PULL_RESP roundtrip')

# TX_ACK roundtrip
enc = encode_tx_ack(eui, 42)
dec = decode_message(enc)
if dec['identifier'] != TX_ACK or dec.get('gateway_eui') != eui: print('FAIL: TX_ACK'); errors += 1
else: print('OK: TX_ACK roundtrip')

print(f'\nErrores: {errors}')
exit(errors)
"
        ;;

    --nc-test)
        echo "=== M2 Test: Forwarder → nc (simulando Network Server) ==="
        echo "Asegúrate de ejecutar en OTRA terminal: nc -ul 1700"
        echo ""
        $PY "$REPO_DIR/src/packet_forwarder/forwarder.py" --dry-run \
            --host 127.0.0.1 --port 1700
        ;;

    --live)
        FREQ="${2:-868e6}"
        SF="${3:-7}"
        GAIN="${4:-0}"
        echo "=== M2 Test: Gateway integrado con LILYGO ==="
        echo "LILYGO debe estar transmitiendo."
        echo "En otra terminal: nc -ul 1700"
        echo ""
        $PY "$REPO_DIR/src/packet_forwarder/run_gateway.py" \
            --freq "$FREQ" --sf "$SF" --gain "$GAIN" \
            --ns-host 127.0.0.1 --ns-port 1700 \
            --timeout 30
        ;;

    *)
        echo "Uso: $0 [--protocol | --nc-test | --live [freq] [sf] [gain]]"
        echo ""
        echo "  --protocol        Test de codificación/decodificación (sin red)"
        echo "  --nc-test         Envía PUSH_DATA de prueba a nc -ul 1700"
        echo "  --live [freq]     Gateway completo con bladeRF + LILYGO + UDP"
        exit 1
        ;;
esac
