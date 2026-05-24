#!/usr/bin/env python3
"""
Packet Forwarder Semtech UDP — versión standalone (no relative imports).

Uso:
  python forwarder.py --gateway-eui xx:xx:xx:xx:xx:xx:xx:xx --host 127.0.0.1 --port 1700
  python forwarder.py --dry-run  # simula con un frame de prueba
"""

import sys
import os
import time
import socket
import signal
import argparse
import threading
import queue as _queue

from packet_forwarder.protocol import (
    PUSH_DATA, PUSH_ACK, PULL_DATA, PULL_ACK, PULL_RESP, TX_ACK,
    encode_push_data, encode_push_ack, encode_pull_data,
    encode_pull_ack, encode_tx_ack, decode_message, frame_to_rxpk,
)
from packet_forwarder.gateway_eui import serial_to_eui64, detect_eui64


class SemtechForwarder:
    """Forwarder que habla el protocolo Semtech UDP."""

    def __init__(self, gateway_eui: str, ns_host: str = '127.0.0.1',
                 ns_port: int = 1700, pull_interval: float = 10.0):
        self.gateway_eui = gateway_eui
        self.ns_host = ns_host
        self.ns_port = ns_port
        self.pull_interval = pull_interval

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.settimeout(1.0)

        self._running = False
        self._last_pull = 0.0
        self._push_count = 0
        self._pull_count = 0

        # Cola de frames RX (provista por M1)
        self.rx_queue = _queue.Queue(maxsize=200)

        # Cola de TXPK pendientes (para M5)
        self.tx_queue = _queue.Queue(maxsize=50)

    def send_push_data(self, frames: list):
        """Envía PUSH_DATA. Convierte frames raw a rxpk automáticamente."""
        rxpk_list = []
        for f in frames:
            if 'tmst' in f and 'datr' in f:
                # Ya está en formato rxpk
                rxpk_list.append(f)
            else:
                rxpk_list.append(frame_to_rxpk(f))
        data = encode_push_data(rxpk_list, self.gateway_eui)
        self._sock.sendto(data, (self.ns_host, self.ns_port))
        self._push_count += 1

    def send_pull_data(self):
        data = encode_pull_data(self.gateway_eui)
        self._sock.sendto(data, (self.ns_host, self.ns_port))
        self._pull_count += 1

    def send_tx_ack(self, token: int):
        data = encode_tx_ack(self.gateway_eui, token)
        self._sock.sendto(data, (self.ns_host, self.ns_port))

    def recv_loop(self):
        while self._running:
            try:
                raw, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not raw:
                continue
            try:
                msg = decode_message(raw)
            except ValueError:
                continue

            ident = msg['identifier']
            if ident == PUSH_ACK:
                print(f"[forwarder] PUSH_ACK token={msg['token']:04x}", flush=True)
            elif ident == PULL_ACK:
                print(f"[forwarder] PULL_ACK token={msg['token']:04x}", flush=True)
            elif ident == PULL_RESP:
                print(f"[forwarder] PULL_RESP token={msg['token']:04x}", flush=True)
                if msg.get('json') and 'txpk' in msg['json']:
                    txpk = msg['json']['txpk']
                    print(f"[forwarder]   TXPK: freq={txpk.get('freq')} "
                          f"datr={txpk.get('datr')} size={txpk.get('size')}",
                          flush=True)
                    try:
                        self.tx_queue.put_nowait({
                            'token': msg['token'],
                            'txpk': txpk,
                            'received_at': time.time(),
                        })
                    except _queue.Full:
                        pass
            else:
                print(f"[forwarder] {msg['identifier_name']} "
                      f"token={msg['token']:04x}", flush=True)

    def _pull_loop(self):
        while self._running:
            now = time.time()
            if now - self._last_pull >= self.pull_interval:
                self.send_pull_data()
                self._last_pull = now
            time.sleep(0.5)

    def _push_loop(self):
        while self._running:
            frames = []
            try:
                frame = self.rx_queue.get(timeout=0.1)
                frames.append(frame)
            except _queue.Empty:
                pass
            while True:
                try:
                    frame = self.rx_queue.get_nowait()
                    frames.append(frame)
                except _queue.Empty:
                    break
            if frames:
                self.send_push_data(frames)
                print(f"[forwarder] PUSH_DATA ×{len(frames)} "
                      f"(total={self._push_count})", flush=True)

    def run(self):
        self._running = True
        print(f"[forwarder] → {self.ns_host}:{self.ns_port}  EUI={self.gateway_eui}")

        threads = [
            threading.Thread(target=self._push_loop, daemon=True),
            threading.Thread(target=self._pull_loop, daemon=True),
            threading.Thread(target=self.recv_loop, daemon=True),
        ]
        for t in threads:
            t.start()

        try:
            while self._running:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self._running = False
            self._sock.close()
            print(f"[forwarder] {self._push_count} PUSH_DATA, "
                  f"{self._pull_count} PULL_DATA enviados.")


def main():
    ap = argparse.ArgumentParser(description='Semtech UDP Packet Forwarder')
    ap.add_argument('--gateway-eui', '-e', default=None,
                    help='Gateway EUI64 (xx:xx:xx:xx:xx:xx:xx:xx)')
    ap.add_argument('--host', '-H', default='127.0.0.1',
                    help='Network Server host (default: 127.0.0.1)')
    ap.add_argument('--port', '-p', type=int, default=1700,
                    help='Network Server port (default: 1700)')
    ap.add_argument('--pull-interval', type=float, default=10.0,
                    help='Intervalo PULL_DATA (default: 10s)')
    ap.add_argument('--dry-run', action='store_true',
                    help='Simular con un frame de prueba')
    args = ap.parse_args()

    gateway_eui = args.gateway_eui
    if gateway_eui is None:
        try:
            gateway_eui = detect_eui64()
        except Exception:
            print('ERROR: No se pudo obtener gateway_eui. Usa --gateway-eui',
                  file=sys.stderr)
            sys.exit(1)

    fwd = SemtechForwarder(
        gateway_eui=gateway_eui,
        ns_host=args.host,
        ns_port=args.port,
        pull_interval=args.pull_interval,
    )

    if args.dry_run:
        print(f'[forwarder] DRY RUN → {args.host}:{args.port}  EUI={gateway_eui}')
        test_frame = {
            'payload': b'\xff\xff\x00\x00Paquete TEST desde M2',
            'freq': 868.1, 'sf': 7, 'bw': 125, 'cr': 1,
            'ts': int(time.time() * 1e6) % 0xFFFFFFFF,
            'rssi': -65, 'lsnr': 8.0, 'chan': 0, 'rfch': 0,
        }
        fwd.rx_queue.put(test_frame)
        fwd.run()
    else:
        fwd.run()


if __name__ == '__main__':
    main()
