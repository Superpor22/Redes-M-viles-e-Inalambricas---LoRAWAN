"""
Protocolo Semtech UDP Packet Forwarder (compatible con ChirpStack v4).

Implementa codificación/decodificación de los 6 tipos de mensaje.
Diferencias clave con el spec original de Semtech:
  - Token en LITTLE ENDIAN (uint16)
  - PULL_DATA son exactamente 12 bytes (sin JSON body)
  - PUSH_DATA: data en bytes raw (Go auto-base64)

Referencia: chirpstack-gateway-bridge/internal/backend/semtechudp/packets/
"""

import struct
import json
import base64
import random

PROTOCOL_VERSION = 2

# Identificadores de mensaje
PUSH_DATA = 0x00
PUSH_ACK  = 0x01
PULL_DATA = 0x02
PULL_ACK  = 0x03
PULL_RESP = 0x04
TX_ACK    = 0x05

IDENTIFIER_NAMES = {
    PUSH_DATA: 'PUSH_DATA', PUSH_ACK: 'PUSH_ACK',
    PULL_DATA: 'PULL_DATA', PULL_ACK: 'PULL_ACK',
    PULL_RESP: 'PULL_RESP', TX_ACK: 'TX_ACK',
}


def _random_token():
    return random.randint(0, 0xFFFF)


def _eui_to_bytes(eui_str: str) -> bytes:
    return bytes.fromhex(eui_str.replace(':', '').replace('-', ''))


def _eui_from_bytes(data: bytes) -> str:
    return ':'.join(f'{b:02x}' for b in data)


# ---------------------------------------------------------------------------
# Header (Little Endian token, según ChirpStack v4)
# ---------------------------------------------------------------------------

def _header(identifier, token=None, gateway_eui=None):
    """Construye header binario: token en little-endian (uint16)."""
    if token is None:
        token = _random_token()
    header = struct.pack('<BHB', PROTOCOL_VERSION, token, identifier)
    if gateway_eui is not None:
        header += _eui_to_bytes(gateway_eui)
    return header, token


# ---------------------------------------------------------------------------
# Codificación
# ---------------------------------------------------------------------------

def encode_push_data(rxpk_list: list, gateway_eui: str,
                     token: int = None) -> bytes:
    """Codifica PUSH_DATA. rxpk_list usa frame_to_rxpk()."""
    header, token = _header(PUSH_DATA, token, gateway_eui)
    # data debe ser bytes raw (Go json.Unmarshal a []byte auto-base64)
    payload = json.dumps({'rxpk': rxpk_list}, separators=(',', ':'))
    return header + payload.encode('ascii')


def encode_push_ack(token: int) -> bytes:
    """Codifica PUSH_ACK (4 bytes, sin body)."""
    h, _ = _header(PUSH_ACK, token)
    return h


def encode_pull_data(gateway_eui: str, token: int = None) -> bytes:
    """Codifica PULL_DATA: exactamente 12 bytes (sin JSON body)."""
    header, token = _header(PULL_DATA, token, gateway_eui)
    return header  # solo 12 bytes, sin body


def encode_pull_ack(token: int) -> bytes:
    """Codifica PULL_ACK (4 bytes)."""
    h, _ = _header(PULL_ACK, token)
    return h


def encode_pull_resp(txpk: dict, token: int = None) -> bytes:
    """Codifica PULL_RESP (4 bytes header + JSON body)."""
    header, token = _header(PULL_RESP, token)
    payload = json.dumps({'txpk': txpk}, separators=(',', ':'))
    return header + payload.encode('ascii')


def encode_tx_ack(gateway_eui: str, token: int,
                  error: str = "NONE") -> bytes:
    """Codifica TX_ACK (12 bytes header + JSON body)."""
    header, token = _header(TX_ACK, token, gateway_eui)
    body = json.dumps({'txpk_ack': {'error': error}}, separators=(',', ':'))
    return header + body.encode('ascii')


# ---------------------------------------------------------------------------
# Decodificación
# ---------------------------------------------------------------------------

def decode_message(data: bytes) -> dict:
    """
    Decodifica mensaje Semtech UDP.
    Retorna: {version, token, identifier, identifier_name,
              gateway_eui?, json/json_raw?}
    """
    if len(data) < 4:
        raise ValueError(f'Mensaje demasiado corto: {len(data)} bytes')

    version, token, identifier = struct.unpack('<BHB', data[:4])

    result = {
        'version': version,
        'token': token,
        'identifier': identifier,
        'identifier_name': IDENTIFIER_NAMES.get(identifier,
                                                f'UNKNOWN(0x{identifier:02x})'),
    }

    # Mensajes con gateway EUI (12 bytes de header)
    if identifier in (PUSH_DATA, PULL_DATA, TX_ACK):
        if len(data) < 12:
            raise ValueError(f'{IDENTIFIER_NAMES[identifier]} sin EUI')
        result['gateway_eui'] = _eui_from_bytes(data[4:12])
        offset = 12
    else:
        offset = 4  # PUSH_ACK, PULL_ACK, PULL_RESP

    # Cuerpo JSON
    if offset < len(data):
        try:
            result['json'] = json.loads(data[offset:].decode('ascii'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            result['json_raw'] = data[offset:]

    return result


# ---------------------------------------------------------------------------
# Conversión frame M1 → rxpk
# ---------------------------------------------------------------------------

def frame_to_rxpk(frame: dict) -> dict:
    """
    Convierte un frame del demodulador al formato rxpk de Semtech.
    
    frame: {payload, freq, sf, bw, cr, ts, rssi, lsnr, chan, rfch}
    
    Nota: 'data' contiene los bytes RAW del payload.
          El Go []byte se codifica/decodifica como base64 automáticamente.
    """
    sf = frame.get('sf', 7)
    bw = frame.get('bw', 125)
    cr = frame.get('cr', 1)
    cr_map = {1: '4/5', 2: '4/6', 3: '4/7', 4: '4/8'}

    payload = frame['payload']
    if isinstance(payload, str):
        payload = payload.encode('latin-1')

    return {
        'tmst': frame.get('ts', 0),
        'freq': frame.get('freq', 868.1),
        'chan': frame.get('chan', 0),
        'rfch': frame.get('rfch', 0),
        'stat': 1,  # CRC OK
        'modu': 'LORA',
        'datr': f'SF{sf}BW{bw}',
        'codr': cr_map.get(cr, '4/5'),
        'rssi': frame.get('rssi', -60),
        'lsnr': frame.get('lsnr', 8.0),
        'size': len(payload),
        'data': base64.b64encode(payload).decode('ascii'),
    }
