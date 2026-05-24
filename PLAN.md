# Plan: bladeRF 2.0 micro como Gateway LoRaWAN EU868

Plan modular del proyecto. Cada módulo es independiente y tiene sus
pre-requisitos claros. Se construye uno detrás de otro sin saltar al siguiente
hasta que el anterior esté validado.

## 0. Resumen ejecutivo

- **Hardware**: bladeRF 2.0 micro xA4 (TX+RX simultáneo, full-duplex)
- **PHY**: `gr-lora_sdr` upstream (validado bit-exacto con SX1276)
- **TX al aire**: `bladeRF-cli` (sin SoapySDR, ver `lora_bladerf_pipeline/docs/problemas.md`)
- **NS**: ChirpStack local con Docker
- **Nodo de pruebas**: TTGO T-Beam con firmware LoRaWAN (RadioLib o LMIC)
- **Banda**: EU868 (canales 868.1 / 868.3 / 868.5 + RX2 869.525)
- **Alcance final**: gateway EU868 multi-canal multi-SF compliant, con
  detección blind de SF al recibir

## 1. Alcance acordado

| Módulo | Fase | Estado | Estimación |
|--------|------|--------|------------|
| M0 — Setup base                        | —  | ✅ hecho     | 0.5 día |
| M1 — RX single-channel single-SF       | A  | ✅ hecho     | 3 días  |
| M2 — Packet Forwarder Semtech UDP      | B  | ✅ hecho     | 4 días  |
| M3 — ChirpStack local                  | —  | ✅ hecho     | 1 día   |
| M4 — TTGO firmware LoRaWAN (ABP)       | —  | ✅ hecho     | 2 días  |
| M5 — TX downlink (RX1/RX2)             | C  | pendiente   | 1 sem   |
| M6 — Multi-canal (3 ch EU868)          | D  | pendiente   | 2-3 sem |
| M7 — Multi-SF blind detection          | E  | pendiente   | 2-3 sem |
| M8 — Compliance EU868 (duty/LBT)       | F  | pendiente   | 1 sem   |
| M9 — Validación end-to-end + docs      | —  | pendiente   | 1 sem   |

> **Cambio de orden M5 ↔ M6 respecto a la versión inicial del plan.**
> Durante M4 se descubrió que OTAA no puede cerrarse sin downlink (la TTGO
> recibe `-1116 NO_JOIN_ACCEPT` porque el gateway no retransmite el
> JoinAccept que ChirpStack genera). Sin M5 no hay OTAA, ni Class A real,
> ni MAC commands, ni ADR. Por eso **M5 va inmediatamente después de M4**,
> antes de Multi-canal. M4 se cierra con ABP (ya validado: 2/2 uplinks
> demodulados por el gateway y registrados en ChirpStack).

**Total estimado**: 10-12 semanas a media jornada. M7 es la pieza más
investigativa y donde podría aparecer aportación original para el TFG.

## 2. Arquitectura final

```
┌──────────────────────────────────────────────────────────────────────────┐
│                          bladeRF 2.0 micro xA4                           │
│           RX 1 Msps  ◄──────  USB 3.0  ──────►  TX 1 Msps                │
└────────────┬────────────────────────────────────────────────┬────────────┘
             │                                                ▲
       bladeRF-cli rx (fichero/FIFO)                bladeRF-cli tx
             │                                                │
             ▼                                                │
   ┌─────────────────────────┐                  ┌─────────────┴──────────┐
   │  GR rx_demod.py         │                  │  GR tx_modulate.py     │
   │  - frame_sync (xN)      │  uplink frames   │  - tx upstream         │
   │  - fft_demod            │                  │  - SC16Q11 a fichero   │
   │  - decoder upstream     │                  └────────────────────────┘
   │  - blind SF detector    │                              ▲
   └─────────────┬───────────┘                              │
                 │ frames + metadata                        │
                 │ (RSSI, SNR, freq, SF, time)              │ downlink frames
                 ▼                                          │
   ┌──────────────────────────────────────────────────────────┐
   │              packet_forwarder.py                         │
   │  Protocolo Semtech UDP:                                  │
   │    PUSH_DATA (uplink)   PUSH_ACK                         │
   │    PULL_DATA (heartbeat) PULL_ACK                        │
   │    PULL_RESP (downlink)  TX_ACK                          │
   └──────────────────────────┬───────────────────────────────┘
                              │ UDP/JSON
                              ▼
   ┌──────────────────────────────────────────────────────────┐
   │  ChirpStack v4 (local, docker-compose)                   │
   │  - Network Server (MAC layer)                            │
   │  - Application Server                                    │
   │  - Gateway Bridge                                        │
   └────────┬────────────────────────┬────────────────────────┘
            │ MQTT                   │ HTTP REST + Web UI
            ▼                        ▼
       Aplicación demo          Operador del gateway
```

## 3. Convenciones del proyecto

- **Lengua**: comentarios en español, identificadores en inglés.
- **Estructura del repo**: cada módulo añade ficheros bajo `src/<modulo>/`.
- **Tests**: cada módulo entrega al menos un test ejecutable que demuestra
  que el módulo cumple su objetivo.
- **Entorno**: conda env `lora_sdr` (ya existe en
  `~/miniconda3/envs/lora_sdr` con `gnuradio-lora_sdr` + `bladerf`).
- **Patrón TX**: `gr-lora_sdr` Python genera IQ → `iq_to_sc16q11.py` →
  `bladeRF-cli tx`. **No usar `soapy.sink`** (ver deuda técnica).
- **Patrón RX**: `bladeRF-cli rx` → FIFO/fichero → GR `file_source` →
  cadena RX upstream. Igual: no usar `soapy.source` por ahora.
- **Sin LoRaWAN** se usa el sketch RadioLib actual del TTGO; **con LoRaWAN**
  se cambia al de M4.

---

## M0 — Setup base

**Objetivo**: tener el repo `lorawan_gateway/` listo, con la estructura
de directorios, scripts de utilidad básicos, y verificación de que el
pipeline TX heredado de `lora_bladerf_pipeline/` sigue funcionando.

**Pre-requisitos**: ninguno. (Asume conda env `lora_sdr` operativo.)

**Tareas**

1. Crear estructura:
   ```
   lorawan_gateway/
   ├── PLAN.md (este fichero)
   ├── README.md
   ├── docs/
   ├── scripts/
   │   ├── env.sh                  # exports SOAPY/LD_LIBRARY, define $PY $BLADERF
   │   └── reset_bladerf.sh        # set loopback none, reset estado
   ├── src/
   │   ├── common/                 # utilidades compartidas (paths, logging)
   │   ├── tx/                     # heredado de lora_bladerf_pipeline + adaptado
   │   ├── rx/                     # M1
   │   ├── packet_forwarder/       # M2
   │   ├── chirpstack/             # M3 (docker-compose)
   │   ├── ttgo_firmware/          # M4
   │   ├── multi_channel/          # M6
   │   ├── blind_sf/               # M7
   │   └── compliance/             # M8
   ├── tests/                      # tests por modulo
   └── iq/                         # capturas y ficheros intermedios
   ```
2. Copiar `lora_bladerf_pipeline/scripts/lora_send.sh` →
   `lorawan_gateway/src/tx/lora_send.sh` y adaptar paths.
3. Crear `scripts/env.sh` con las exports correctas.

**Entregables**: el árbol arriba, `env.sh`, `reset_bladerf.sh`,
`README.md` con guía de "primer arranque".

**Validación**: ejecutar
`./src/tx/lora_send.sh "HOLA M0" 3` y ver la TTGO recibiendo el mensaje
con CRC válido. (Mismo test que el del pipeline original.)

---

## M1 — RX single-channel single-SF (fase A)

**Objetivo**: recibir paquetes LoRa con el bladeRF a 868.0 MHz, SF=7,
BW=125k, decodificarlos con `gr-lora_sdr` upstream, y mostrar payload +
metadata (RSSI, SNR, timestamp).

**Pre-requisitos**: M0.

**Diseño**

El RX no puede usar `soapy.source` (misma incógnita que `soapy.sink`). En
su lugar:

```
bladeRF-cli rx config file=<FIFO> format=bin → FIFO →
  Python reader → vector_source_c (en GR) →
  cadena RX upstream → handler en Python que captura frames + metadata
```

Una **FIFO de Unix** (`mkfifo`) permite a `bladeRF-cli` escribir muestras
SC16Q11 en streaming y a un proceso Python leerlas en tiempo real sin
disco. Esto elimina el problema de buffer del fichero.

**Tareas**

1. `src/rx/run_bladerf_rx.sh`: lanza `bladeRF-cli rx` permanente:
   ```
   bladeRF-cli -e "set frequency rx 868M" \
               -e "set samplerate rx 1M" \
               -e "set bandwidth rx 1.5M" \
               -e "set gain rx 50" \
               -e "rx config file=/tmp/rx_fifo format=bin samples=4096" \
               -e "rx start" \
               -e "rx wait 0"
   ```
2. `src/rx/sc16q11_to_complex.py`: lee la FIFO en chunks, convierte
   SC16Q11 → complex64, lo entrega a la cadena GR via Python pipe.
3. `src/rx/rx_demod.py`: flowgraph GR `file_source(pipe)` →
   `lora_sdr_lora_rx` → callback que emite `frame_event` con campos
   `{payload, rssi, snr, freq, sf, ts}`.
4. `src/rx/test_rx_loopback.py`: usa `lora_send.sh` para emitir desde
   el bladeRF (TX) y graba el RX (otro modo, no simultáneo si xA4 no lo
   permite; alternativa: usar un segundo dispositivo). Si no, usar la
   TTGO/LILYGO como TX.

**Entregables**:

- `src/rx/run_bladerf_rx.sh`
- `src/rx/rx_demod.py` con CLI: `python rx_demod.py --freq 868e6 --sf 7`
- `tests/test_rx_basic.sh` que arranca el RX y espera 30 segundos de
  transmisiones del LILYGO.

**Validación**: encender el LILYGO con su sketch RadioLib (transmite cada
2 s `"Paquete N desde T3 V1.6"`), arrancar nuestro RX, y ver en consola:

```
[RX] frame ts=... rssi=-65 snr=8.0 sf=7 freq=868.0M len=29
     payload=b'\xff\xff\x00\x00Paquete 12 desde T3 V1.6'
```

Con al menos 5 tramas seguidas decodificadas correctamente.

---

## M2 — Packet Forwarder Semtech UDP (fase B)

**Objetivo**: convertir cada frame entregado por M1 en un mensaje UDP
JSON con el protocolo Semtech Packet Forwarder y enviarlo a un servidor.
Por ahora, el "servidor" es un `nc -ul 1700` que sirve para verificar el
formato. M3 lo sustituye por ChirpStack real.

**Pre-requisitos**: M1.

**Diseño**

Protocolo Semtech UDP (especificación de Nuand/Semtech, también usado
por todos los gateways comerciales):

- **PUSH_DATA**: gateway → server, contiene RXPK (lista de frames RX).
- **PUSH_ACK**: server → gateway, confirma recepción.
- **PULL_DATA**: gateway → server cada 10 s (keepalive).
- **PULL_ACK**: server → gateway en respuesta.
- **PULL_RESP**: server → gateway, contiene TXPK (frame a transmitir).
- **TX_ACK**: gateway → server, confirma TX.

Cada mensaje empieza con un header binario (protocol version, random
token, identifier, gateway EUI) seguido del JSON.

**Tareas**

1. `src/packet_forwarder/protocol.py`: codificador/decodificador del
   protocolo Semtech UDP. Cubre PUSH_DATA, PUSH_ACK, PULL_DATA, PULL_ACK,
   PULL_RESP, TX_ACK.
2. `src/packet_forwarder/gateway_eui.py`: deriva un EUI64 estable del
   bladeRF serial (`6fa70090...`) y lo persiste a config.
3. `src/packet_forwarder/forwarder.py`: proceso principal:
   - Conecta con M1 (via socket Unix o cola en memoria) para recibir
     frames RX.
   - Encapsula en PUSH_DATA y envía vía UDP a `<NS_HOST>:1700`.
   - Mantiene PULL_DATA cada 10 s.
   - Recibe PULL_RESP y los pone en cola para M5 (TX downlink). M5 aún
     no existe, por ahora solo guardar en log.
4. `src/packet_forwarder/config.yaml`: config con `gateway_eui`,
   `ns_host`, `ns_port`, `frequency_plan` (EU868 ch0 por ahora).
5. `tests/test_pf_local.sh`: levanta `nc -ul 1700` en una terminal,
   arranca el forwarder en otra, y comprueba que llegan los PUSH_DATA
   bien formados.

**Entregables**:

- `src/packet_forwarder/{protocol,forwarder,config.yaml}.py`
- Test que valida JSON producido contra el formato Semtech.

**Validación**: con `nc -ul 1700` recibiendo y nuestro forwarder
emitiendo a partir de los frames del LILYGO, ver mensajes JSON tipo:

```json
{
  "rxpk": [{
    "tmst": 1234567,
    "freq": 868.1,
    "chan": 0,
    "rfch": 0,
    "stat": 1,
    "modu": "LORA",
    "datr": "SF7BW125",
    "codr": "4/5",
    "rssi": -65,
    "lsnr": 8.0,
    "size": 29,
    "data": "<base64 payload>"
  }]
}
```

---

## M3 — ChirpStack local

**Objetivo**: levantar un Network Server LoRaWAN al que se conecte
nuestro packet forwarder.

**Pre-requisitos**: ninguno (independiente; se puede hacer en paralelo a M1/M2).

**Tareas**

1. `src/chirpstack/docker-compose.yml`: stack mínimo de ChirpStack v4:
   - `chirpstack` (server)
   - `chirpstack-gateway-bridge` (UDP → MQTT)
   - `mosquitto` (broker MQTT)
   - `postgresql`
   - `redis`
2. `src/chirpstack/configuration/`: configs por defecto adaptadas a
   EU868 y a nuestro gateway EUI.
3. `src/chirpstack/start.sh`, `stop.sh`.
4. Documentar el procedimiento de alta de:
   - Gateway (con EUI = el que produce M2).
   - Device profile (LoRaWAN 1.0.3, Class A, OTAA).
   - Application + Device (AppEUI, AppKey).

**Entregables**:

- `src/chirpstack/docker-compose.yml`
- `src/chirpstack/README.md` con paso a paso del bring-up (web UI en
  `http://localhost:8080`, credenciales por defecto, alta de entidades).

**Validación**: web UI accesible. Si M2 está corriendo y apuntando a
`localhost:1700`, debería verse el gateway como "online" en la UI.

---

## M4 — TTGO firmware LoRaWAN

**Objetivo**: cargar en la TTGO T-Beam un firmware que use **LoRaWAN
Class A** (OTAA) en vez del sketch actual de LoRa puro.

**Pre-requisitos**: ninguno (independiente de M1/M2/M3, pero se valida
junto a ellos).

**Tareas**

1. Decidir librería: **RadioLib LoRaWAN** (moderna, mantenida) vs
   **MCCI LMIC** (estándar histórico). Recomendado: RadioLib.
2. `src/ttgo_firmware/lorawan_ttgo.ino`:
   - Init RadioLib SX1276 con los pines de T-Beam v1.1 (mismos que el
     sketch actual).
   - Configurar región EU868.
   - OTAA con `DevEUI`, `AppEUI` (`JoinEUI`), `AppKey` que se den de alta
     en M3.
   - Enviar uplink cada N segundos con un payload sencillo (contador,
     temperatura interna del ESP32, lo que sea).
   - Mostrar en OLED: estado de join, frame counter, último downlink
     recibido.
3. `src/ttgo_firmware/platformio.ini` con dependencias y build.
4. `src/ttgo_firmware/README.md` con instrucciones de flasheo.

**Entregables**: sketch que compila y flashea.

**Validación**: TTGO arranca, hace ABP, envía uplinks. En ChirpStack
debería verse el device "online" y los uplinks con `fCnt` creciendo.

### Diagnóstico encontrado durante M4

OTAA da `-1116 NO_JOIN_ACCEPT` porque:

```
TTGO TX JoinRequest @ 868.1 MHz
    │
    ▼
gateway RX → forwarder → ChirpStack ✅
                            │
                            ▼
                  JoinAccept generado
                            │
                            ▼
                  PULL_RESP UDP → forwarder ✅ (lo recibe, lo encola)
                            │
                            ▼
                  ❌ tx_queue sin consumidor (M5 no existe)
                            │
                            ▼
                  TTGO espera en RX1/RX2 → timeout → -1116
```

`forwarder.py:93-103` recibe `PULL_RESP` correctamente y mete el `txpk`
en `self.tx_queue`. **Nadie lo consume**, así que el JoinAccept se
queda en RAM. Por eso ABP (que no necesita JoinAccept) sí funciona y
OTAA no.

### Segundo hallazgo: bug ambiental Redis en ChirpStack

Incluso con ABP, los uplinks que llegan a ChirpStack se descartan en la
fase de deduplicación con `Connection refused (os error 111)`. Tras
matriz exhaustiva de pruebas (Docker 28/29, Redis 6/7 alpine/glibc, DNS,
IPv6, IP literal, etc.) se concluye que es un bug **ambiental** del
cliente Rust `mobc-redis` en combinación con kernel 6.17 + Docker.

Cadena demostrada end-to-end **hasta el último paso**:
- ✅ TTGO emite uplinks LoRaWAN ABP
- ✅ Gateway bladeRF demodula
- ✅ Forwarder envía PUSH_DATA UDP
- ✅ gateway-bridge publica MQTT (`event=up`)
- ✅ chirpstack server recibe el mensaje
- ❌ chirpstack server falla la dedup Redis → descarta antes del MAC layer

Diagnóstico completo y matriz de pruebas en
`docs/chirpstack_redis_bug.md`.

Decisión: **M4 se cierra como técnicamente validado** con la deuda
documentada. M5 no depende de la deduplicación: se puede desarrollar
y probar inyectando PULL_RESP directamente al forwarder. Mantengo el
orden M5 antes que M6.

---

## M5 — TX downlink (RX1/RX2, fase C)

**Objetivo**: cerrar el bucle. Cuando ChirpStack quiere mandar un
downlink, llega a M2 vía PULL_RESP. M5 lo recibe y lo transmite por
el bladeRF con timing preciso (RX1 = 1 s tras uplink ± 20 µs, RX2 = 2 s
en 869.525 MHz).

**Pre-requisitos**: M1, M2, M3, M4.

**Diseño**

La ventana RX1 obliga a tiempos al microsegundo. Esto requiere:

- Sello de tiempo del bladeRF (`tmst` en metadata) para cada frame RX.
- Llamar a `bladeRF-cli tx` con timestamp programado (formato `metadata`
  en lugar de `bin`).

`bladeRF-cli` soporta TX programado con timestamps absolutos. Hay que
cambiar el formato del fichero IQ a "SC16Q11 + metadata" (16 bytes de
header con `tmst` antes de las muestras).

**Tareas**

1. `src/tx/sc16q11_metadata.py`: empaqueta SC16Q11 + header de timestamp
   absoluto.
2. `src/tx/tx_scheduler.py`: recibe `TXPK` del forwarder, calcula
   `tmst` objetivo = `tmst_uplink + 1_000_000` µs, genera IQ con el
   payload del PULL_RESP usando el TX upstream, lo escribe en formato
   metadata, y lanza `bladeRF-cli tx`.
3. Extender M2 (`packet_forwarder/forwarder.py`) para conectarse con
   M5 vía cola interna o socket Unix.
4. Manejar TX_ACK al server.

**Entregables**: cadena downlink funcional.

**Validación**:

- Desde ChirpStack web UI, encolar un downlink a la TTGO ("queue
  downlink").
- Tras el siguiente uplink, la TTGO debería recibir el downlink en su
  ventana RX1 y mostrarlo en la OLED.

---

## M6 — Multi-canal (3 canales EU868, fase D)

**Objetivo**: recibir simultáneamente en los 3 canales obligatorios de
LoRaWAN EU868 (868.1, 868.3, 868.5 MHz).

**Pre-requisitos**: M1, M2.

**Diseño**

El bladeRF transmite a 1 Msps por canal con BW=125 kHz. Los 3 canales
ocupan 400 kHz de ancho. Captamos a **2 Msps** centrado en 868.3 MHz
(media de los 3 canales) y aplicamos 3 down-converters digitales en
GR para extraer cada canal.

```
   bladeRF-cli rx @ 868.3 MHz, 2 Msps
              │
              ▼
    GR rotator + LPF + decimate por canal
              │     │     │
              ▼     ▼     ▼
            ch0   ch1   ch2
            -200k  0   +200k    (offset desde 868.3)
              │     │     │
              ▼     ▼     ▼
            RX0   RX1   RX2     (cada uno = M1 demod)
              │     │     │
              └──┬──┴──┬──┘
                 │     │
                 ▼     ▼
              packet_forwarder
```

**Tareas**

1. `src/multi_channel/channelizer.py`: implementa el split en 3
   canales con `gr.filter.freq_xlating_fir_filter_ccf`.
2. `src/multi_channel/multi_rx.py`: orquesta los 3 receptores en
   paralelo (3 hilos GR o 3 procesos), publica frames con etiqueta de
   canal a M2.
3. Extender M2 para anotar correctamente `chan`, `rfch`, `freq` en
   PUSH_DATA por canal.

**Entregables**: gateway de 3 canales.

**Validación**:

- Configurar el TTGO M4 para usar los 3 canales EU868 (RadioLib lo
  hace por defecto).
- Forzar a la TTGO a transmitir uplinks en canales distintos (saltos
  de canal aleatorios).
- Ver en la UI de ChirpStack que los uplinks aparecen con `freq`
  cambiando entre los tres valores.

---

## M7 — Multi-SF blind detection (fase E, "auto-chirp")

**Objetivo**: detectar y demodular paquetes de cualquier SF (7..12)
sin conocer el SF a priori. Hoy nuestro RX corre con SF=7 fijo. Un
gateway real ejecuta 6 demoduladores en paralelo o aplica un algoritmo
que detecta el SF observando la señal.

**Pre-requisitos**: M1, M6.

**Diseño**

Aproximación clásica: lanzar **6 `frame_sync` en paralelo**, uno por
SF, sobre el mismo stream IQ. Cada uno engancha solo los preámbulos de
su SF. Cuesta CPU pero es fiable.

Aproximación que tu TFG de referencia llama "auto-chirp": detección
**bidimensional** en el espacio (frecuencia × tiempo) del preámbulo,
que tiene una forma característica para cada SF. El algoritmo:

1. Calcula el espectrograma del stream IQ con FFTs solapadas.
2. Busca el patrón rectangular del preámbulo LoRa (8 chirps idénticos
   ocupando todo el BW).
3. La pendiente espectral del chirp = `BW / T_symbol = BW · 2^(-SF)`,
   que da el SF directamente.
4. Una vez detectado SF y posición temporal, dispara el demodulador
   para ese frame específico (no es necesario tenerlo siempre
   corriendo).

Ventaja: una sola CPU para los 6 SFs si los preámbulos no llegan
simultáneamente.

**Tareas**

1. `src/blind_sf/spectrogram_detector.py`: detector de preámbulo LoRa
   en espectrograma. Devuelve `(t0, sf)` por cada detección.
2. `src/blind_sf/demod_dispatcher.py`: dado `(t0, sf)`, arranca el
   demodulador correspondiente con `lora_sdr_lora_rx(sf=sf)` sobre el
   slice de IQ que empieza en `t0`.
3. `src/blind_sf/multi_sf_rx.py`: integra detector + dispatcher. Es
   sustituto/extensión del `rx_demod.py` de M1.
4. Comparativa de rendimiento (sensibilidad, CPU, missed-detection)
   entre "6 demods en paralelo" y "detector + dispatcher". Esto es la
   contribución original del TFG.

**Entregables**: detector blind operativo, comparativa de las dos
aproximaciones.

**Validación**: TTGO transmite en SF7. LILYGO transmite en SF9 (mismo
canal). El gateway detecta y decodifica ambos correctamente sin saber
a priori qué SF usa cada uno.

---

## M8 — Compliance EU868

**Objetivo**: cumplir con la regulación EU868 para no ser nukeado por
el NS ni ser ilegal:

- **Duty cycle**: 1 % en banda g1 (868.0-868.6), 10 % en g2 (869.4-869.65 RX2).
- **LBT (Listen Before Talk)**: opcional pero recomendado.
- **Frame counter / replay protection**: ChirpStack lo gestiona, hay
  que asegurarse de no enviar duplicados.

**Pre-requisitos**: M2, M5.

**Tareas**

1. `src/compliance/duty_cycle.py`: tracker por sub-banda. Cuenta tiempo
   en aire acumulado en ventanas de 1h y bloquea TX si excede el
   porcentaje permitido.
2. `src/compliance/lbt.py`: antes de cada TX downlink, escuchar 5 ms en
   el canal y abortar si hay actividad por encima de -80 dBm.
3. Integrar en M5.

**Entregables**: gateway que respeta duty cycle. Log de TX rechazadas
por compliance.

**Validación**: en una hora seguida, comprobar en el log que el tiempo
acumulado en banda g1 no supera 36 s (1 % de 3600 s).

---

## M9 — Validación end-to-end + docs

**Objetivo**: prueba final integrada y documentación de proyecto.

**Pre-requisitos**: todos los anteriores.

**Tareas**

1. Demo end-to-end: TTGO (M4) → bladeRF gateway (M1+M2+M5+M6+M7+M8) →
   ChirpStack (M3) → app demo (consumidora MQTT que muestra los
   uplinks en una página web simple).
2. Métricas: PDR (packet delivery ratio) a distancia, número de
   reconexiones, latencia RX1/RX2.
3. Documentación: cada módulo con su propio README. README maestro
   del proyecto con arquitectura, capturas de la UI y resultados.
4. Memoria del TFG.

**Entregables**: proyecto completo + memoria.

---

## 4. Cronograma orientativo

Asumiendo 20 h/semana:

| Semana | Módulos                  |
|--------|--------------------------|
| 1      | M0 + M1                  |
| 2      | M2 + M3                  |
| 3      | M4 + arranque M5         |
| 4      | M5 + primera demo OTAA   |
| 5-6    | M6                       |
| 7-9    | M7 (incluye experimentación con el algoritmo blind) |
| 10     | M8                       |
| 11-12  | M9 + memoria             |

## 5. Riesgos y plan B

| Riesgo | Probabilidad | Plan B |
|--------|--------------|--------|
| Timing RX1 imposible vía bladeRF-cli con timestamps | Media | Pre-calcular IQ con padding de silencio, dejar `bladeRF-cli` corriendo permanente |
| Limitación de un solo TX o un solo RX simultáneos en xA4 | Baja | El xA4 es full-duplex, debería ir |
| Multi-SF saturando la CPU | Media | Empezar por SF7-9 (los más usados), añadir SF10-12 si CPU permite |
| RX vía pipe FIFO con latencia variable que rompa el timing | Media | Pasar a `bladeRF-cli rx config samples=N` con read directo de socket; o usar shared memory |
| TTGO LoRaWAN no se une a ChirpStack | Baja | Verificar DevEUI/AppKey, mirar logs de Gateway Bridge |
| `soapy.source` con los mismos problemas que `soapy.sink` | Confirmada | Plan ya: usar `bladeRF-cli rx` con pipe |

## 6. Referencias

- `tapparelj/gr-lora_sdr` ([github](https://github.com/tapparelj/gr-lora_sdr))
- Semtech UDP Packet Forwarder protocol ([github](https://github.com/Lora-net/packet_forwarder/blob/master/PROTOCOL.TXT))
- ChirpStack ([web](https://www.chirpstack.io/docs/))
- RadioLib LoRaWAN ([github](https://github.com/jgromes/RadioLib))
- LoRaWAN 1.0.3 spec / RP002 regional EU868 ([web](https://lora-alliance.org/resource_hub/lorawan-specification-v1-0-3/))
- bladeRF wiki ([github](https://github.com/Nuand/bladeRF/wiki))
- Pipeline TX heredado: `../lora_bladerf_pipeline/`
- Deuda técnica documentada: `../lora_bladerf_pipeline/docs/problemas.md`
