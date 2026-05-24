#!/bin/bash
# Arranca el stack ChirpStack v4 con Docker Compose.
#
# Uso: ./start.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== ChirpStack v4 — Iniciando servicios ==="
cd "$SCRIPT_DIR"

# Crear directorio de datos si no existe
mkdir -p postgres-data

# Descargar imágenes y arrancar
docker compose up -d

echo ""
echo "Esperando a que los servicios estén listos..."
sleep 3

# Verificar estado
echo ""
echo "Estado de los contenedores:"
docker compose ps

echo ""
echo "=== ChirpStack v4 arrancado ==="
echo ""
echo "Web UI:       http://localhost:8080"
echo "  Usuario:    admin"
echo "  Password:   admin"
echo ""
echo "Gateway Bridge UDP: 0.0.0.0:1700"
echo "MQTT Broker:        localhost:1883"
echo ""
echo "Gateway EUI (para dar de alta en la UI):"
echo "  Ejecuta: python ../packet_forwarder/gateway_eui.py"
