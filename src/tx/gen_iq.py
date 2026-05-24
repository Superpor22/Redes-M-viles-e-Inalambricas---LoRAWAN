#!/usr/bin/env python3
"""
Genera fichero IQ complex64 a 1 Msps con TX upstream gr-lora_sdr.
Payload: \\xff\\xff\\x00\\x00HELLO (9B) para que la TTGO descarte los 4 dummy.
"""
import os
import sys
import time
import argparse

import numpy as np
from gnuradio import gr, blocks
import gnuradio.lora_sdr as lora_sdr


SF = 7
BW = 125_000
SAMP_RATE = 1_000_000
CR = 1
HAS_CRC = True
IMPL_HEAD = False
LDRO_MODE = 2
SYNC_WORD = [0x12]


class tx_to_file(gr.top_block):
    def __init__(self, payload, out_path, repeats):
        gr.top_block.__init__(self, "tx_to_file")
        data = list(payload) * repeats
        self.src = blocks.vector_source_b(data, repeat=False)
        self.s2t = blocks.stream_to_tagged_stream(
            gr.sizeof_char, 1, len(payload), "packet_len"
        )
        self.whitening = lora_sdr.whitening(False, True, ',', 'packet_len')
        self.header = lora_sdr.header(IMPL_HEAD, HAS_CRC, CR)
        self.add_crc = lora_sdr.add_crc(HAS_CRC)
        self.hamming_enc = lora_sdr.hamming_enc(CR, SF)
        self.interleaver = lora_sdr.interleaver(CR, SF, LDRO_MODE, BW)
        self.gray_demap = lora_sdr.gray_demap(SF)
        self.modulate = lora_sdr.modulate(SF, SAMP_RATE, BW, SYNC_WORD, 2 ** SF, 8)
        self.sink = blocks.file_sink(gr.sizeof_gr_complex, out_path, False)
        self.connect((self.src, 0), (self.s2t, 0))
        self.connect((self.s2t, 0), (self.whitening, 0))
        self.connect((self.whitening, 0), (self.header, 0))
        self.connect((self.header, 0), (self.add_crc, 0))
        self.connect((self.add_crc, 0), (self.hamming_enc, 0))
        self.connect((self.hamming_enc, 0), (self.interleaver, 0))
        self.connect((self.interleaver, 0), (self.gray_demap, 0))
        self.connect((self.gray_demap, 0), (self.modulate, 0))
        self.connect((self.modulate, 0), (self.sink, 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", default="HELLO")
    ap.add_argument("--out", required=True,
                    help="ruta del fichero IQ complex64 de salida")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--freq", default="868M",
                    help="frecuencia (solo informativa, no afecta al IQ)")
    args = ap.parse_args()

    full = b"\xff\xff\x00\x00" + args.text.encode("latin-1")
    print(f"[gen] payload ({len(full)} B): {full!r}")
    print(f"[gen] generando {args.repeats} tramas a {SAMP_RATE/1e6} Msps -> {args.out}")
    tb = tx_to_file(full, args.out, args.repeats)
    tb.start()
    # esperar a que se agote la fuente
    time.sleep(0.5 + args.repeats * 0.1)
    tb.stop()
    tb.wait()
    sz = os.path.getsize(args.out)
    print(f"[gen] {sz} bytes = {sz//8} muestras = {sz/8/SAMP_RATE*1000:.1f} ms")


if __name__ == "__main__":
    main()
