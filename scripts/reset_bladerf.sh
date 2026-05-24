#!/bin/bash
# Restablece el bladeRF a un estado limpio (loopback off, calibración base).
# Ejecutar después de un cuelgue o antes de empezar pruebas.

source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

echo "[reset] Setting loopback=none ..."
$BLADERF -e "set loopback none" -e "quit"
echo "[reset] bladeRF reset OK"
