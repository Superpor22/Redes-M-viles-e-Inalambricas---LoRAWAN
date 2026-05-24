# lorawan-gateway-bladerf

**Gateway LoRaWAN EU868 basado en SDR**, construido sobre un **bladeRF 2.0
micro xA4** y la implementación PHY de `tapparelj/gr-lora_sdr`. Incluye nodo
LoRaWAN Class A ABP/OTAA de referencia para validación, basado en una
**TTGO T-Beam v1.1** con SX1276 y firmware RadioLib.

Proyecto desarrollado como Trabajo de Fin de Grado. Forma la base de un
gateway compliant EU868 con visión de extenderlo a multi-canal y detección
ciega de Spreading Factor.

---

## Tabla de contenidos

- [Qué hace y qué no](#qué-hace-y-qué-no)
- [Estado actual](#estado-actual)
- [Arquitectura](#arquitectura)
- [Stack de hardware y software](#stack-de-hardware-y-software)
- [Quick start](#quick-start)
- [Uso](#uso)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Roadmap](#roadmap)
- [Problemas conocidos y deuda técnica](#problemas-conocidos-y-deuda-técnica)
- [Referencias](#referencias)
- [Licencia](#licencia)

---

## Qué hace y qué no

**Hace** (a día de hoy):

- Recibe paquetes LoRa **EU868 SF7 BW125 sync 0x34 CRC ON** en 868.1 MHz con
  el bladeRF como SDR.
- Demodula con la cadena upstream `gr-lora_sdr` (frame_sync → fft_demod →
  deinterleaver → hamming_dec → header_decoder → dewhitening → crc_verif).
- Empaqueta cada frame en JSON Semtech UDP Packet Forwarder (rxpk con
  freq/tmst/datr/rssi/lsnr/size/data) y lo reenvía a un Network Server.
- Mantiene el ciclo PULL_DATA/PULL_RESP/TX_ACK del protocolo.
- Incluye sketch ABP de referencia para la TTGO T-Beam (RadioLib 7.6) que
  emite uplinks cada 10 s.
- Soporta tanto **The Things Network cloud** (`eu1.cloud.thethings.network`)
  como una instancia local de **ChirpStack v4** (esta última con limitaciones,
  ver "Problemas conocidos").

**No hace** (todavía, ver Roadmap):

- Transmitir downlinks LoRaWAN con timing RX1/RX2 al microsegundo.
- Procesar múltiples canales EU868 simultáneamente.
- Detectar Spreading Factor de forma ciega.
- Aplicar duty cycle EU868 / Listen-Before-Talk.

---

## Estado actual

| Módulo | Descripción                            | Estado |
|--------|----------------------------------------|--------|
| M0     | Setup base y estructura del repo       | ✅     |
| M1     | RX single-channel single-SF            | ✅     |
| M2     | Packet Forwarder Semtech UDP           | ✅     |
| M3     | Network Server (ChirpStack / TTN)      | ✅     |
| M4     | TTGO firmware LoRaWAN ABP              | ✅     |
| M5     | TX downlink RX1/RX2                    | ⏳ pendiente |
| M6     | Multi-canal (3 canales EU868)          | ⏳ pendiente |
| M7     | Multi-SF blind detection ("auto-chirp")| ⏳ pendiente |
| M8     | Compliance EU868 (duty cycle, LBT)     | ⏳ pendiente |
| M9     | Validación end-to-end + memoria        | ⏳ pendiente |

El plan completo y modular está en [`PLAN.md`](PLAN.md).

---

## Arquitectura

```
   ┌────────────────────────────────────────────────────────────────┐
   │             nodos LoRaWAN Class A (TTGO T-Beam)                │
   │             SF7 BW125 sync 0x34 EU868 ABP                      │
   └────────────────────────────┬───────────────────────────────────┘
                                │ 868.1 MHz (uplink)
                                │ 869.525 MHz (RX2, futuro M5)
                                ▼
                    ┌───────────────────────┐
                    │  bladeRF 2.0 micro    │  (AD9361, USB 3.0)
                    │  RX 1 Msps            │
                    └──────────┬────────────┘
                               │
                               ▼   SC16Q11 stream
                    ┌───────────────────────┐
                    │  python-bladerf       │
                    │  sync_rx → cola       │
                    └──────────┬────────────┘
                               │   complex64
                               ▼
                ┌────────────────────────────────┐
                │  GNU Radio 3.10 flowgraph      │
                │  lora_sdr_lora_rx              │
                │   frame_sync ─ fft_demod ─     │
                │   hamming_dec ─ header_decoder │
                │   dewhitening ─ crc_verif      │
                └──────────────┬─────────────────┘
                               │ frame (PMT) + metadata
                               ▼
                ┌────────────────────────────────┐
                │  packet_forwarder.py           │
                │  Semtech UDP protocol          │
                │   PUSH_DATA / PUSH_ACK         │
                │   PULL_DATA / PULL_ACK         │
                │   PULL_RESP / TX_ACK (futuro)  │
                └──────────────┬─────────────────┘
                               │ JSON UDP
                               ▼
        ┌──────────────────────────────────────────────────────┐
        │           Network Server LoRaWAN                     │
        │  • TTN cloud (eu1.cloud.thethings.network:1700)      │
        │  • o ChirpStack v4 local (Docker)                    │
        └──────────────────────────────────────────────────────┘
                               │ MQTT / HTTP
                               ▼
                          aplicación
```

---

## Stack de hardware y software

### Hardware

| Componente              | Modelo / versión                                |
|-------------------------|-------------------------------------------------|
| SDR gateway             | Nuand bladeRF 2.0 micro xA4 (AD9361, USB 3.0)   |
| Firmware bladeRF        | 2.4.0-git-a3d5c55f (mínimo: 2.4)                |
| FPGA bladeRF            | 0.15.0 (mínimo: 0.15)                            |
| libbladeRF              | 2.5.0                                            |
| Nodo LoRaWAN            | LilyGO TTGO T-Beam v1.1 (ESP32 + Semtech SX1276) |
| Antenas                 | 868 MHz por canal RF (estándar SMA)              |

### Software

| Componente              | Versión                                          |
|-------------------------|--------------------------------------------------|
| Sistema operativo       | Ubuntu 24.04 (kernel 6.5+)                       |
| Entorno Python          | conda-forge env `lora_sdr`, Python 3.10          |
| GNU Radio               | 3.10.11 (conda-forge)                            |
| gr-lora_sdr             | upstream `tapparelj/gr-lora_sdr` (conda-forge)   |
| RadioLib (firmware)     | 7.6+                                              |
| ESP32 framework         | Arduino (PlatformIO espressif32 7.0)             |
| Build system firmware   | PlatformIO                                       |
| Docker (para ChirpStack)| 28.5.2+ (29.x tiene incompatibilidad conocida)   |
| ChirpStack              | v4.18 (Docker)                                   |
| Network Server alterno  | The Things Network cloud (UDP packet forwarder)  |

### Parámetros LoRa de referencia

| Parámetro     | Valor                |
|---------------|----------------------|
| Banda         | EU868 (RP002-1.0.3)  |
| Frecuencia    | 868.1 MHz (canal 0)  |
| Spreading     | SF = 7               |
| Bandwidth     | 125 kHz              |
| Coding rate   | 4/5                  |
| Sync word     | 0x34 (LoRaWAN)       |
| CRC           | activado             |
| Preámbulo     | 8 símbolos           |
| Sample rate   | 1 Msps (mínimo AD9361)|
| RX2           | 869.525 MHz SF12     |

---

## Quick start

### 1. Pre-requisitos

- Ubuntu 24.04 (otras distros Linux con kernel 6.5+ deberían funcionar).
- Miniconda o Anaconda instalado.
- bladeRF 2.0 micro xA4 conectado por USB 3.0.
- TTGO T-Beam v1.1 conectada por USB para flasheo del firmware.
- Cuenta gratuita en https://www.thethingsnetwork.org/ (recomendado, ver M3
  para opción local ChirpStack).

### 2. Acceso al bladeRF sin sudo

Instalar la regla udev (incluida en el repo):

```bash
sudo cp docs/88-bladerf-plugdev.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
# desenchufar y reenchufar el bladeRF
```

Asegúrate de pertenecer al grupo `plugdev` (`getent group plugdev`).

### 3. Entorno conda

```bash
conda create -n lora_sdr -c conda-forge \
    python=3.10 gnuradio gnuradio-lora_sdr \
    soapysdr gnuradio-soapy soapysdr-module-bladerf \
    libbladerf bladerf
conda activate lora_sdr
```

### 4. Network Server: opción TTN (recomendada)

1. Crea una cuenta en https://eu1.cloud.thethings.network.
2. Registra un gateway (Console → Gateways → Add):
   - Gateway EUI: el que reporta tu bladeRF (autodetectado por
     `run_gateway.py`).
   - Frequency plan: **Europe 863–870 MHz (SF12 for RX2)**.
   - **Desactiva** *Require authenticated connection*.
3. Crea una aplicación y registra el end device (manual entry):
   - LoRaWAN MAC version 1.0.3, RP001 1.0.3 rev A.
   - Activation: **ABP**.
   - **Activa** *Resets frame counters*.
   - Anota DevAddr, NwkSKey y AppSKey que te da TTN — **deben estar en el
     NetID de TTN** (DevAddr empieza por `26...`).

### 5. Firmware TTGO (M4)

```bash
cd src/ttgo_firmware
```

Edita `src/main.cpp` y rellena `devAddr`, `nwkSKey` y `appSKey` con los
valores que generó TTN. Después:

```bash
pio run -t upload
pio device monitor
```

Deberías ver `[3] activateABP() = -1118  activated=1` y uplinks cada 10 s.

### 6. Lanzar el gateway

```bash
conda activate lora_sdr
cd src/packet_forwarder
python run_gateway.py \
    --freq 868.1e6 --sf 7 --gain 50 \
    --ns-host eu1.cloud.thethings.network --ns-port 1700
```

En unos segundos en TTN deberías ver:
- Gateways → tu gateway → **Connected** (verde).
- App → device → **Live data** → eventos `Forward uplink data message` con
  `fCnt` creciendo.

### 7. Opcional — ChirpStack local

```bash
cd src/chirpstack
./start.sh
```

Web UI en http://localhost:8080 (`admin` / `admin`). Ver
[`docs/chirpstack_redis_bug.md`](docs/chirpstack_redis_bug.md) si tu Docker
es 29.x.

---

## Uso

### Transmitir un mensaje LoRa simple (sin LoRaWAN)

```bash
./src/tx/lora_send.sh "HOLA MUNDO" 5
```

Emite el texto 5 veces en 868.0 MHz SF7. Útil para validar la cadena TX.

### Validar la cadena PHY sin hardware

```bash
python python/test_loopback.py
python python/compare_symbols.py
```

`test_loopback.py` cierra TX→canal AWGN→RX en memoria. `compare_symbols.py`
genera una trama con el TX y compara símbolos post-FFT contra una captura
real de SX1276, demostrando bit-exactitud.

### Levantar el gateway contra TTN

```bash
cd src/packet_forwarder
python run_gateway.py --freq 868.1e6 --sf 7 --gain 50 \
    --ns-host eu1.cloud.thethings.network --ns-port 1700
```

### Levantar el gateway contra ChirpStack local

```bash
cd src/packet_forwarder
python run_gateway.py --freq 868.1e6 --sf 7 --gain 50 \
    --ns-host 127.0.0.1 --ns-port 1700
```

---

## Estructura del repositorio

```
lorawan-gateway-bladerf/
├── PLAN.md                       plan modular M0–M9 con tradeoffs y cronograma
├── README.md                     este fichero
├── LICENSE                       GPL-3.0
├── docs/                         documentación técnica
│   ├── pipeline.md               descripción del pipeline TX
│   ├── problemas.md              problemas encontrados durante el desarrollo
│   ├── chirpstack_redis_bug.md   deuda técnica del NS local
│   └── 88-bladerf-plugdev.rules  regla udev para acceso sin sudo
├── scripts/                      utilidades
│   ├── env.sh                    exporta SOAPY/LD_LIBRARY del env conda
│   └── reset_bladerf.sh          reset del estado del bladeRF
├── src/
│   ├── tx/                       pipeline TX heredado (gen_iq + SC16Q11 + bladeRF-cli)
│   ├── rx/                       M1: RX bladeRF + gr-lora_sdr
│   ├── packet_forwarder/         M2: cliente Semtech UDP
│   ├── chirpstack/               M3: docker-compose para NS local
│   ├── ttgo_firmware/            M4: sketch LoRaWAN ABP para TTGO T-Beam
│   ├── multi_channel/            M6 (vacío, pendiente)
│   ├── blind_sf/                 M7 "auto-chirp" (vacío, pendiente)
│   └── compliance/               M8 (vacío, pendiente)
├── tests/                        scripts de test
└── iq/                           ficheros IQ temporales (gitignored)
```

---

## Roadmap

- [ ] **M5** — TX downlink LoRaWAN: timing RX1 (1 s ± 20 µs) y RX2 (2 s,
  869.525 MHz, SF12). Implementación con `bladeRF-cli tx` en formato
  metadata-tagged + timestamp absoluto del bladeRF.
- [ ] **M6** — Multi-canal EU868: 3 canales obligatorios 868.1 / 868.3 /
  868.5 MHz con `freq_xlating_fir_filter` en GNU Radio decimando a 1 Msps
  por canal.
- [ ] **M7** — Multi-SF blind detection ("auto-chirp"): detección
  bidimensional en espectrograma del patrón de preámbulo LoRa, identificando
  el SF por la pendiente espectral del chirp. Sustituto eficiente a los 6
  demoduladores en paralelo (uno por SF).
- [ ] **M8** — Compliance EU868: tracker de duty cycle por sub-banda (1 %
  g1, 10 % g2) + LBT en cada downlink.
- [ ] **M9** — Validación end-to-end con métricas (PDR, latencia RX1/RX2,
  uptime).

---

## Problemas conocidos y deuda técnica

### `soapy.sink` corrompe el TX en vivo

`soapy.sink` de GNU Radio + plugin `SoapyBladeRF` corrompe sistemáticamente
los bits del payload LoRa, mientras `bladeRF-cli tx` con el mismo IQ
funciona perfectamente. Tras descartar underflow USB, conversión
fc32→sc16q11, sample rate efectivo, gain y bias-tee, se documenta como
deuda técnica y se decide saltar SoapySDR en el TX (ver
[`docs/problemas.md`](docs/problemas.md)).

### ChirpStack local: `Deduplication error: Connection refused`

En la combinación específica de kernel Linux 6.17 + Docker 28/29 + cliente
Rust `mobc-redis`, todos los uplinks que llegan al ChirpStack server son
descartados antes de procesarse aunque la conexión TCP directa a Redis
funciona. Probado exhaustivamente con varias versiones de ChirpStack
(4.17, 4.18), Redis (6 y 7, alpine y glibc), Docker, IPv4/IPv6 y rutas DNS;
el bug persiste en todas las combinaciones. Detalle completo en
[`docs/chirpstack_redis_bug.md`](docs/chirpstack_redis_bug.md). Solución
operativa: usar TTN cloud.

### Docker engine 29.x con kernel reciente

Docker 29.3.1 con kernel 6.17 tiene problemas tirando de imágenes y la
preferencia IPv6 sin ruta. Si lo encuentras:

```bash
# /etc/docker/daemon.json
{"dns":["1.1.1.1","8.8.8.8"],"ipv6":false,"registry-mirrors":["https://mirror.gcr.io"]}
```

y considera bajar a Docker 28.5.2.

### DevAddr para TTN

TTN exige que el DevAddr del device ABP esté dentro del NetID del operador
(rango `26...` aprox). Si registras un DevAddr arbitrario (p.ej.
`01020304`), TTN recibe el frame en el Gateway Server pero el Network
Server lo descarta. Solución: usar el botón "Generate" de TTN para obtener
un DevAddr válido.

---

## Referencias

- [`tapparelj/gr-lora_sdr`](https://github.com/tapparelj/gr-lora_sdr) — implementación PHY de LoRa para GNU Radio (EPFL).
- [Semtech UDP Packet Forwarder protocol](https://github.com/Lora-net/packet_forwarder/blob/master/PROTOCOL.TXT)
- [ChirpStack v4 documentation](https://www.chirpstack.io/docs/)
- [The Things Network documentation](https://www.thethingsnetwork.org/docs/)
- [LoRaWAN 1.0.4 Specification & RP002 Regional Parameters](https://lora-alliance.org/resource_hub/lorawan-specification-v1-0-4/)
- [RadioLib LoRaWAN guides](https://github.com/jgromes/RadioLib/wiki)
- [Nuand bladeRF documentation](https://github.com/Nuand/bladeRF/wiki)

---

## Licencia

Este proyecto se distribuye bajo la licencia **GNU General Public License
v3.0** (GPL-3.0), por compatibilidad con la licencia de `gr-lora_sdr` (del
que depende como librería PHY).

Ver el fichero [`LICENSE`](LICENSE) para el texto completo.

```
Copyright (C) 2026

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
```
