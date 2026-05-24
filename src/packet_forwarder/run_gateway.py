#!/usr/bin/env python3
"""
Integración M1 + M2: RX demodulador → Packet Forwarder Semtech UDP.

Ejecuta el demodulador LoRa y envía cada frame decodificado al forwarder,
que lo encapsula en PUSH_DATA y lo envía por UDP al Network Server.

Uso:
  python run_gateway.py --freq 868e6 --sf 7 --gain 0 --ns-host 127.0.0.1 --ns-port 1700
"""

import os, sys, time, signal, argparse, threading, queue

# Auto-añadir src/ al sys.path para que los imports relativos al repo funcionen
# sin necesidad de PYTHONPATH externo.
_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.dirname(_HERE)
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import numpy as np
from datetime import datetime

from gnuradio import gr, blocks
import gnuradio.lora_sdr as lora_sdr
import pmt

from packet_forwarder.forwarder import SemtechForwarder
from packet_forwarder.gateway_eui import detect_eui64
from rx.rx_demod import (
    SAMP_RATE, BW, DEFAULT_FREQ, DEFAULT_SF, DEFAULT_GAIN, BUF_SIZE,
    queue_complex_source, bladerf_rx_thread,
)

# Cola compartida: demodulador → forwarder
_frame_queue = queue.Queue(maxsize=200)


class frame_handler_block(gr.basic_block):
    """Recibe mensajes PMT del demodulador y los mete en la cola."""

    def __init__(self, freq_hz, sf, q):
        gr.basic_block.__init__(
            self, name="frame_handler", in_sig=None, out_sig=None)
        self.freq_hz = freq_hz
        self.sf = sf
        self._q = q
        self.frame_count = 0
        self.message_port_register_in(pmt.intern('in'))
        self.set_msg_handler(pmt.intern('in'), self._handle)

    def _handle(self, msg):
        self.frame_count += 1
        ts = datetime.now().strftime('%H:%M:%S.%f')[:-3]

        # Decodificar payload desde el PMT del bloque lora_sdr_lora_rx.
        # El bloque crc_verif en gr-lora_sdr emite el payload via pmt::intern(string)
        # donde el string es std::string con bytes raw (NO UTF-8). Python no puede
        # llamar a pmt.symbol_to_string() porque intenta decodificar UTF-8 y falla.
        # Solucion: usar pmt.serialize_str() que devuelve la serializacion binaria
        # con los bytes raw, y parsear el formato PST_SYMBOL manualmente:
        #   [0x02 PST_SYMBOL] [length BE 16-bit] [bytes raw]
        payload = b''
        try:
            blob = msg
            if pmt.is_pair(msg):
                blob = pmt.cdr(msg)
            if pmt.is_u8vector(blob):
                payload = bytes(pmt.u8vector_elements(blob))
            elif pmt.is_symbol(blob):
                ser = pmt.serialize_str(blob)
                if len(ser) >= 3 and ser[0] == 0x02:
                    length = (ser[1] << 8) | ser[2]
                    payload = bytes(ser[3:3 + length])
                else:
                    print(f"[gateway] WARNING: serialized format inesperado: {ser[:10].hex()}",
                          flush=True)
            else:
                print(f"[gateway] WARNING: PMT tipo inesperado: {pmt.write_string(blob)}",
                      flush=True)
        except Exception as e:
            payload = b''
            print(f"[gateway] WARNING: no se pudo decodificar payload PMT: {e}",
                  flush=True)

        print(f"[gateway] frame #{self.frame_count:03d}  ts={ts}  "
              f"sf={self.sf}  freq={self.freq_hz/1e6:.1f}M  len={len(payload)}",
              flush=True)

        # Meter en cola para el forwarder
        frame = {
            'payload': payload,
            'freq': self.freq_hz / 1e6,
            'sf': self.sf,
            'bw': int(BW / 1000),
            'cr': 1,
            'ts': int(time.time() * 1e6) % 0xFFFFFFFF,
            'rssi': -60,       # placeholder (no disponible del demodulador)
            'lsnr': 8.0,       # placeholder
            'chan': 0,
            'rfch': 0,
        }
        try:
            self._q.put_nowait(frame)
        except queue.Full:
            print("[gateway] WARNING: cola llena, frame descartado", flush=True)


class gateway_flowgraph(gr.top_block):
    """Flowgraph: queue_source → lora_sdr_lora_rx → null_sink"""

    def __init__(self, freq_hz, sf, iq_queue, frame_queue):
        gr.top_block.__init__(self, "gateway_flowgraph")

        self.queue_src = queue_complex_source(iq_queue)
        self.lora_rx = lora_sdr.lora_sdr_lora_rx(
            center_freq=int(freq_hz),
            bw=BW,
            sf=sf,
            samp_rate=SAMP_RATE,
            cr=1,             # 4/5 (el SX1276 usa 4/5 para header LoRaWAN también)
            has_crc=True,
            impl_head=False,
            sync_word=[0x34],
            ldro_mode=2,
            pay_len=255,
            soft_decoding=False,
            print_rx=[0, 0],
        )
        self.sink = blocks.null_sink(gr.sizeof_char)
        self.frame_handler = frame_handler_block(freq_hz, sf, frame_queue)

        self.connect(self.queue_src, self.lora_rx, self.sink)
        self.msg_connect((self.lora_rx, 'out'), (self.frame_handler, 'in'))


def main():
    ap = argparse.ArgumentParser(description='LoRaWAN Gateway: bladeRF RX + Packet Forwarder')
    ap.add_argument('--freq', type=float, default=DEFAULT_FREQ)
    ap.add_argument('--sf', type=int, default=DEFAULT_SF)
    ap.add_argument('--gain', type=int, default=DEFAULT_GAIN)
    ap.add_argument('--ns-host', default='127.0.0.1', help='Network Server host')
    ap.add_argument('--ns-port', type=int, default=1700, help='Network Server port')
    ap.add_argument('--gateway-eui', default=None, help='Gateway EUI64')
    ap.add_argument('--timeout', type=int, default=0,
                    help='Segundos de escucha (0 = indefinido)')
    args = ap.parse_args()

    # EUI del gateway
    gateway_eui = args.gateway_eui
    if gateway_eui is None:
        try:
            gateway_eui = detect_eui64()
            print(f"[gateway] EUI autodetectado: {gateway_eui}")
        except Exception:
            print("ERROR: No se pudo detectar gateway EUI. Usa --gateway-eui", file=sys.stderr)
            sys.exit(1)

    print(f"[gateway] freq={args.freq/1e6:.3f} MHz  sf={args.sf}  gain={args.gain} dB")
    print(f"[gateway] NS → {args.ns_host}:{args.ns_port}")

    stop_event = threading.Event()

    # Cola de muestras IQ (bladeRF → GR)
    iq_queue = queue.Queue(maxsize=100)

    # Forwarder
    fwd = SemtechForwarder(
        gateway_eui=gateway_eui,
        ns_host=args.ns_host,
        ns_port=args.ns_port,
        pull_interval=10.0,
    )
    fwd.rx_queue = _frame_queue  # compartir cola

    # Hilo bladeRF
    rx_thread = threading.Thread(
        target=bladerf_rx_thread,
        args=(args.freq, args.gain, iq_queue, stop_event),
        daemon=True,
    )
    rx_thread.start()
    time.sleep(0.5)

    # Flowgraph
    print("[gateway] Iniciando flowgraph GNU Radio...", flush=True)
    tb = gateway_flowgraph(args.freq, args.sf, iq_queue, _frame_queue)
    tb.start()

    # Forwarder (en hilos)
    fwd._running = True
    threading.Thread(target=fwd._push_loop, daemon=True).start()
    threading.Thread(target=fwd._pull_loop, daemon=True).start()
    threading.Thread(target=fwd.recv_loop, daemon=True).start()
    print("[gateway] Forwarder iniciado.", flush=True)

    def cleanup():
        stop_event.set()
        fwd._running = False
        tb.stop()
        tb.wait()
        fwd._sock.close()
        print(f"\n[gateway] {tb.frame_handler.frame_count} frames → "
              f"{fwd._push_count} PUSH_DATA", flush=True)

    signal.signal(signal.SIGINT, lambda s, f: (cleanup(), sys.exit(0)))
    signal.signal(signal.SIGTERM, lambda s, f: (cleanup(), sys.exit(0)))

    try:
        if args.timeout > 0:
            time.sleep(args.timeout)
            cleanup()
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        cleanup()


if __name__ == '__main__':
    main()
