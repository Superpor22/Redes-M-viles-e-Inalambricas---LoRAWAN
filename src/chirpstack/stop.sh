#!/bin/bash
# Para el stack ChirpStack v4.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== ChirpStack v4 — Parando servicios ==="
cd "$SCRIPT_DIR"
docker compose down

echo ""
echo "=== ChirpStack v4 parado ==="
echo "Los datos de PostgreSQL persisten en ./postgres-data/"
echo "Para borrarlos: rm -rf ./postgres-data/"
