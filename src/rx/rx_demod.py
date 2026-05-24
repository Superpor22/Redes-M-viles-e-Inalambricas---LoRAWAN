#!/usr/bin/env python3
"""
Demodulador LoRa RX para bladeRF 2.0 micro.

Usa la API Python nativa de bladeRF para streaming continuo (sin bladeRF-cli).
Arquitectura: bladeRF sync_rx → cola → GR lora_sdr_lora_rx

Uso:
  python rx_demod.py --freq 868e6 --sf 7 --gain 60
  python rx_demod.py --freq 868.1e6 --sf 7 --gain 50 --timeout 30

Parámetros LoRa: BW=125 kHz, CR=4/5, sync=0x12, CRC=on
"""

import os, sys, time, signal, argparse, threading
import queue
import numpy as np
from datetime import datetime

from gnuradio import gr, blocks
import gnuradio.lora_sdr as lora_sdr
import pmt

try:
    from bladerf import BladeRF
    from bladerf._bladerf import ChannelLayout, Format
    HAS_BLADERF = True
except ImportError:
    HAS_BLADERF = False

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
SAMP_RATE = 1_000_000               # Sample rate
BW = 125_000                        # LoRa bandwidth
DEFAULT_FREQ = 868_000_000          # 868.0 MHz
DEFAULT_SF = 7
DEFAULT_GAIN = 60                   # dB
BUF_SIZE = 32768                     # muestras por chunk

# Cola entre hilo bladeRF y bloque GR (chunks de complex64)
samples_queue = queue.Queue(maxsize=100)


# ---------------------------------------------------------------------------
# Hilo: captura continua con bladeRF Python API
# ---------------------------------------------------------------------------
def bladerf_rx_thread(freq_hz, gain_db, q, stop_event):
    """Streaming continuo: sync_rx en bucle, mete chunks en la cola."""
    try:
        dev = BladeRF()
        print(f"[bladerf] Dispositivo abierto: {dev.get_serial()}", flush=True)

        # Configurar RX channel
        ch = dev.Channel(0)  # RX1
        ch.frequency = int(freq_hz)
        ch.sample_rate = SAMP_RATE
        ch.bandwidth = 1_500_000

        # Configurar sync RX
        dev.sync_config(
            layout=ChannelLayout.RX_X1,
            fmt=Format.SC16_Q11,
            num_buffers=16,
            buffer_size=BUF_SIZE,
            num_transfers=8,
            stream_timeout=1000,
        )

        # Habilitar módulo RX (necesario antes de setear gain)
        dev.enable_module(0, True)  # RX1 = channel 0

        # Ahora el gain sí hace efecto
        ch.gain_mode = 1            # manual
        ch.gain = gain_db
        print(f"[bladerf] RX configurado: {ch.frequency/1e6:.3f} MHz, "
              f"{ch.sample_rate/1e6} Msps, bw={ch.bandwidth/1e6:.1f} MHz, "
              f"gain={ch.gain} dB", flush=True)

        # Bucle de captura
        total = 0
        last_print = 0
        buf = bytearray(BUF_SIZE * 4)  # 2 × int16 por muestra

        while not stop_event.is_set():
            try:
                dev.sync_rx(buf, BUF_SIZE)
            except Exception as e:
                print(f"[bladerf] Error sync_rx: {e}", file=sys.stderr, flush=True)
                break

            interleaved = np.frombuffer(buf, dtype=np.int16)
            I = interleaved[0::2].astype(np.float32) * (1.0 / 2048.0)
            Q = interleaved[1::2].astype(np.float32) * (1.0 / 2048.0)
            chunk = (I + 1j * Q).astype(np.complex64)

            try:
                q.put(chunk, timeout=2.0)
            except queue.Full:
                print("[bladerf] WARNING: cola llena, descartando chunk", flush=True)
                continue

            total += len(chunk)
            now = time.monotonic()
            if now - last_print > 2.0:
                print(f"[bladerf] {total // 1_000_000}M muestras capturadas | cola={q.qsize()}", flush=True)
                last_print = now

        print("[bladerf] Hilo RX terminado.", flush=True)
    except Exception as e:
        if not stop_event.is_set():
            print(f"[bladerf] Error fatal: {e}", file=sys.stderr, flush=True)
            import traceback
            traceback.print_exc()


# ---------------------------------------------------------------------------
# Bloque GNU Radio: fuente desde cola
# ---------------------------------------------------------------------------
class queue_complex_source(gr.sync_block):
    """Lee muestras complex64 de una queue.Queue."""

    def __init__(self, q):
        gr.sync_block.__init__(
            self, name="queue_complex_source",
            in_sig=None, out_sig=[np.complex64])
        self._q = q
        self._samples_total = 0
        self._last_report = 0
        self._remainder = np.array([], dtype=np.complex64)

    def work(self, input_items, output_items):
        out = output_items[0]

        # Servir resto de la llamada anterior primero
        if len(self._remainder) > 0:
            n = min(len(out), len(self._remainder))
            out[:n] = self._remainder[:n]
            self._remainder = self._remainder[n:]
            self._samples_total += n
            return n

        # Obtener nuevo chunk de la cola
        try:
            chunk = self._q.get(timeout=2.0)
        except queue.Empty:
            return 0

        n = min(len(out), len(chunk))
        out[:n] = chunk[:n]
        self._remainder = chunk[n:]  # guardar sobrante para la siguiente llamada

        self._samples_total += n
        now = time.monotonic()
        if now - self._last_report > 1.0:
            pwr = np.mean(np.abs(out[:n]) ** 2) if n > 0 else 0
            pwr_db = 10 * np.log10(pwr + 1e-12)
            print(f"[queue_src] {self._samples_total // 1_000_000}M muestras | "
                  f"potencia ~{pwr_db:.1f} dBFS | cola={self._q.qsize()}", flush=True)
            self._last_report = now
        return n


# ---------------------------------------------------------------------------
# Handler de mensajes del demodulador
# ---------------------------------------------------------------------------
class frame_msg_handler(gr.basic_block):
    """Cuenta tramas decodificadas (el payload lo imprime el C++ via print_rx)."""

    def __init__(self, freq_hz, sf):
        gr.basic_block.__init__(
            self, name="frame_msg_handler", in_sig=None, out_sig=None)
        self.freq_hz = freq_hz
        self.sf = sf
        self.frame_count = 0
        self.message_port_register_in(pmt.intern('in'))
        self.set_msg_handler(pmt.intern('in'), self._handle)

    def _handle(self, msg):
        self.frame_count += 1
        ts = datetime.now().strftime('%H:%M:%S.%f')[:-3]
        print(f"[RX] frame #{self.frame_count:03d}  ts={ts}  "
              f"sf={self.sf}  freq={self.freq_hz/1e6:.1f}M", flush=True)


# ---------------------------------------------------------------------------
# Flowgraph GNU Radio
# ---------------------------------------------------------------------------
class rx_demod_flowgraph(gr.top_block):
    """Flowgraph: queue_source → lora_sdr_lora_rx → null_sink"""

    def __init__(self, freq_hz, sf, q):
        gr.top_block.__init__(self, "rx_demod_flowgraph")

        self.freq_hz = freq_hz
        self.sf = sf

        self.queue_src = queue_complex_source(q)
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
            print_rx=[1, 1],          # el bloque C++ imprime payload + CRC a consola
        )
        self.sink = blocks.null_sink(gr.sizeof_char)
        self.msg_handler = frame_msg_handler(freq_hz, sf)

        self.connect(self.queue_src, self.lora_rx)
        self.connect(self.lora_rx, self.sink)
        self.msg_connect((self.lora_rx, 'out'), (self.msg_handler, 'in'))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description='LoRa RX demodulator for bladeRF 2.0 micro')
    ap.add_argument('--freq', type=float, default=DEFAULT_FREQ,
                    help=f'Frecuencia en Hz (default: {DEFAULT_FREQ})')
    ap.add_argument('--sf', type=int, default=DEFAULT_SF,
                    help=f'Spreading Factor (default: {DEFAULT_SF})')
    ap.add_argument('--gain', type=int, default=DEFAULT_GAIN,
                    help=f'Ganancia RX en dB (default: {DEFAULT_GAIN})')
    ap.add_argument('--device', type=int, default=0,
                    help='Índice del dispositivo bladeRF (default: 0)')
    ap.add_argument('--timeout', type=int, default=0,
                    help='Segundos de escucha (0 = indefinido)')
    ap.add_argument('--file-source', type=str, default=None,
                    help='Usar fichero IQ offline en vez de bladeRF')
    ap.add_argument('--self-test', action='store_true',
                    help='Generar señal de prueba y demodular (TX→RX interno)')
    args = ap.parse_args()

    if not HAS_BLADERF and not args.file_source:
        print("ERROR: bladerf Python module no encontrado. Instala con: "
              "conda install -c conda-forge bladerf", file=sys.stderr)
        sys.exit(1)

    print(f"[rx_demod] freq={args.freq/1e6:.3f} MHz  sf={args.sf}  gain={args.gain} dB  "
          f"timeout={'∞' if args.timeout == 0 else f'{args.timeout}s'}")

    stop_event = threading.Event()

    if args.self_test:
        print("[rx_demod] === SELF-TEST: generando señal de prueba y demodulando ===")
        payload = b'\xff\xff\x00\x00TEST M1 SELF'
        from gnuradio import gr as _gr, blocks as _blocks
        import gnuradio.lora_sdr as _ls

        class _gen_tx(_gr.top_block):
            def __init__(self, data):
                _gr.top_block.__init__(self, 'gen_tx')
                self.src = _blocks.vector_source_b(list(data), repeat=False)
                self.s2t = _blocks.stream_to_tagged_stream(_gr.sizeof_char, 1, len(data), 'packet_len')
                self.whitening = _ls.whitening(False, True, ',', 'packet_len')
                self.header = _ls.header(False, True, 1)
                self.add_crc = _ls.add_crc(True)
                self.hamming_enc = _ls.hamming_enc(1, args.sf)
                self.interleaver = _ls.interleaver(1, args.sf, 2, BW)
                self.gray_demap = _ls.gray_demap(args.sf)
                self.modulate = _ls.modulate(args.sf, SAMP_RATE, BW, [0x12], 2**args.sf, 8)
                self.vsink = _blocks.vector_sink_c()
                self.connect(self.src, self.s2t, self.whitening, self.header, self.add_crc,
                             self.hamming_enc, self.interleaver, self.gray_demap, self.modulate, self.vsink)

        tb_tx = _gen_tx(payload)
        tb_tx.start()
        time.sleep(1)
        tb_tx.stop()
        tb_tx.wait()
        iq = np.array(tb_tx.vsink.data(), dtype=np.complex64)
        # Normalizar a 0.7 (misma escala que usa el pipeline TX)
        m = np.max(np.abs(iq))
        if m > 0:
            iq = iq / m * 0.7
        print(f"[self-test] {len(iq)} muestras IQ generadas (max ampl={iq.max():.3f})")
        for start in range(0, len(iq), BUF_SIZE):
            chunk = iq[start:start + BUF_SIZE]
            samples_queue.put(chunk)
        print(f"[self-test] {len(iq) // BUF_SIZE + 1} chunks en cola")

    elif args.file_source:
        # Modo offline: cargar fichero IQ SC16Q11
        raw = np.fromfile(args.file_source, dtype=np.int16)
        I = raw[0::2].astype(np.float32) * (1.0 / 2048.0)
        Q = raw[1::2].astype(np.float32) * (1.0 / 2048.0)
        iq = (I + 1j * Q).astype(np.complex64)
        print(f"[rx_demod] Modo offline: {len(iq)} samples desde {args.file_source}")
        for start in range(0, len(iq), BUF_SIZE):
            chunk = iq[start:start + BUF_SIZE]
            samples_queue.put(chunk)

    else:
        # Modo live: hilo bladeRF
        rx_thread = threading.Thread(
            target=bladerf_rx_thread,
            args=(args.freq, args.gain, samples_queue, stop_event),
            daemon=True
        )
        rx_thread.start()
        time.sleep(0.5)

    # Flowgraph
    print("[rx_demod] Iniciando flowgraph GNU Radio...", flush=True)
    tb = rx_demod_flowgraph(args.freq, args.sf, samples_queue)
    tb.start()

    def cleanup():
        stop_event.set()
        tb.stop()
        tb.wait()
        print(f"\n[rx_demod] {tb.msg_handler.frame_count} tramas decodificadas.", flush=True)

    def signal_handler(sig, frame):
        print("\n[rx_demod] Señal recibida, parando...", flush=True)
        cleanup()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        if args.timeout > 0:
            time.sleep(args.timeout)
            print(f"\n[rx_demod] Timeout ({args.timeout}s) alcanzado, parando...", flush=True)
            cleanup()
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        cleanup()
    except Exception as e:
        print(f"[rx_demod] Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        cleanup()


if __name__ == '__main__':
    main()
