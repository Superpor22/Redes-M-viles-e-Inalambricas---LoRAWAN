#!/usr/bin/env python3
"""
Lee SC16Q11 del bladeRF (FIFO de entrada) y convierte a complex64 (FIFO de salida).

bladeRF-cli rx escribe muestras SC16Q11 (int16 I,Q interleaved) en FIFO_A.
Este script las lee, las convierte a complex64, y las escribe en FIFO_B
para que GNU Radio las lea con file_source.

Uso standalone:
  python sc16q11_to_complex.py <fifo_in> <fifo_out>
  python sc16q11_to_complex.py /tmp/rx_sc16q11_fifo /tmp/rx_complex64_fifo
"""

import sys
import os
import time
import numpy as np

CHUNK_SAMPLES = 4096
CHUNK_BYTES = CHUNK_SAMPLES * 4  # 2 × int16 = 4 bytes por muestra complex
SCALE = 1.0 / 2048.0             # SC16Q11: valor int16 / 2048 → float


def sc16q11_to_complex64(data: bytes) -> np.ndarray:
    """Convierte un chunk de bytes SC16Q11 a array numpy complex64."""
    interleaved = np.frombuffer(data, dtype=np.int16)
    # I en indices pares, Q en impares
    I = interleaved[0::2].astype(np.float32) * SCALE
    Q = interleaved[1::2].astype(np.float32) * SCALE
    return I + 1j * Q


def converter_loop(fifo_in: str, fifo_out: str):
    """Bucle principal: lee de fifo_in, convierte, escribe en fifo_out."""
    # Abrir FIFO de entrada (bloquea hasta que bladeRF-cli abra el otro extremo)
    print(f"[sc16q11_to_complex] Esperando datos en {fifo_in}...", flush=True)
    with open(fifo_in, 'rb', buffering=0) as fin:
        print(f"[sc16q11_to_complex] FIFO entrada abierta, abriendo {fifo_out}...", flush=True)
        with open(fifo_out, 'wb', buffering=0) as fout:
            print(f"[sc16q11_to_complex] Convirtiendo SC16Q11 → complex64 (1 Msps)", flush=True)
            samples_total = 0
            while True:
                data = fin.read(CHUNK_BYTES)
                if not data:
                    break
                complex_samples = sc16q11_to_complex64(data)
                fout.write(complex_samples.tobytes())
                samples_total += len(complex_samples)
                if samples_total % (1_000_000) < CHUNK_SAMPLES:
                    print(f"[sc16q11_to_complex]  {samples_total // 1_000_000} Msamples procesados", flush=True)
    print("[sc16q11_to_complex] FIFO cerrada, saliendo.", flush=True)


def main():
    if len(sys.argv) >= 3:
        fifo_in = sys.argv[1]
        fifo_out = sys.argv[2]
    else:
        fifo_in = '/tmp/rx_sc16q11_fifo'
        fifo_out = '/tmp/rx_complex64_fifo'

    # Asegurar que las FIFOs existen
    for fifo in [fifo_in, fifo_out]:
        if not os.path.exists(fifo):
            print(f"[sc16q11_to_complex] ERROR: {fifo} no existe. Créala con mkfifo.", file=sys.stderr)
            sys.exit(1)

    converter_loop(fifo_in, fifo_out)


if __name__ == '__main__':
    main()
