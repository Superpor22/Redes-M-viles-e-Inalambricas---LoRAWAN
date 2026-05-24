#!/usr/bin/env python3
"""
Deriva un EUI64 estable a partir del número de serie del bladeRF.

El bladeRF 2.0 micro tiene un serial de 32 caracteres hex (16 bytes).
Usamos los últimos 8 bytes como EUI64 (formato xx:xx:xx:xx:xx:xx:xx:xx).

Uso standalone:
  python gateway_eui.py                    # detecta bladeRF y muestra EUI
  python gateway_eui.py --serial <serial>  # calcula EUI desde serial dado
"""

import sys
import hashlib

try:
    from bladerf import BladeRF
    HAS_BLADERF = True
except ImportError:
    HAS_BLADERF = False


def serial_to_eui64(serial_hex: str) -> str:
    """
    Convierte un serial hex del bladeRF (32 chars) en EUI64.
    Usa los bytes 8-15 del serial (segunda mitad).
    """
    serial_hex = serial_hex.lower().strip()
    if len(serial_hex) < 16:
        raise ValueError(f'Serial demasiado corto: {serial_hex}')
    # Tomar los últimos 16 caracteres hex = 8 bytes
    eui_bytes = bytes.fromhex(serial_hex[-16:])
    return ':'.join(f'{b:02x}' for b in eui_bytes)


def detect_eui64():
    """Detecta el bladeRF y devuelve su EUI64."""
    if not HAS_BLADERF:
        raise RuntimeError('Módulo bladerf no disponible')
    dev = BladeRF()
    serial = dev.get_serial()
    dev.close()
    return serial_to_eui64(serial)


def main():
    if '--serial' in sys.argv:
        idx = sys.argv.index('--serial')
        serial = sys.argv[idx + 1]
        eui = serial_to_eui64(serial)
    elif HAS_BLADERF:
        try:
            eui = detect_eui64()
        except Exception as e:
            print(f'Error detectando bladeRF: {e}', file=sys.stderr)
            sys.exit(1)
    else:
        print('ERROR: sin bladerf y sin --serial', file=sys.stderr)
        sys.exit(1)

    print(f'Gateway EUI64: {eui}')
    return eui


if __name__ == '__main__':
    main()
