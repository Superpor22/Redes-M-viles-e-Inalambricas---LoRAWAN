#!/bin/bash
# Entorno para todos los scripts del gateway LoRaWAN.
# Sourcear antes de ejecutar cualquier cosa:
#   source scripts/env.sh

CONDA_PREFIX="$HOME/miniconda3/envs/lora_sdr"

export SOAPY_SDR_PLUGIN_PATH="$CONDA_PREFIX/lib/SoapySDR/modules0.8"
export LD_LIBRARY_PATH="$CONDA_PREFIX/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

PY="$CONDA_PREFIX/bin/python"
BLADERF="$CONDA_PREFIX/bin/bladeRF-cli"

export PY BLADERF CONDA_PREFIX

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export REPO_DIR
