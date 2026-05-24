#!/usr/bin/env python3
"""
Convierte un fichero IQ complex64 (formato GNU Radio) a SC16Q11
(formato nativo bladeRF: int16 I, int16 Q intercalados, escala 2047).
"""
import sys
import numpy as np

def main():
    inp, out = sys.argv[1], sys.argv[2]
    iq = np.fromfile(inp, dtype=np.complex64)
    print(f"[conv] {len(iq)} muestras complex64 desde {inp}")
    m = np.max(np.abs(iq))
    if m > 0:
        iq = iq / m * 0.7   # headroom moderado
    print(f"[conv] amplitud max normalizada a 0.7 (era {m:.3f})")
    # escala a sc16q11: -2048..2047
    scale = 2047.0
    I = np.clip(np.real(iq) * scale, -2048, 2047).astype(np.int16)
    Q = np.clip(np.imag(iq) * scale, -2048, 2047).astype(np.int16)
    # intercalar I,Q,I,Q...
    inter = np.empty(2 * len(iq), dtype=np.int16)
    inter[0::2] = I
    inter[1::2] = Q
    inter.tofile(out)
    print(f"[conv] {inter.nbytes} bytes escritos en {out}")

if __name__ == "__main__":
    main()
