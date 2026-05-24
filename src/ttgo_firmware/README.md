# TTGO T-Beam — Firmware LoRaWAN Class A ABP (EU868)

Firmware para la TTGO T-Beam v1.1 que implementa un nodo LoRaWAN Class A
usando **RadioLib v7.6+** con activación **ABP** (Activation By
Personalization).

## ¿Por qué ABP y no OTAA?

OTAA requiere que el gateway transmita el **JoinAccept** de vuelta al
nodo en la ventana RX1 (1 s después del uplink, mismo canal) o RX2 (2 s
después, 869.525 MHz / SF12). Eso es **M5 del plan** y todavía no está
implementado.

En el diagnóstico de M4 confirmamos:

| Test | Resultado | Por qué |
|------|-----------|---------|
| LoRa simple TX (sync 0x34) | ✅ gateway recibe 13/13 | No requiere downlink |
| ABP + `sendReceive` | ✅ gateway recibe uplinks | Uplink puro, no requiere JoinAccept |
| OTAA `activateOTAA()` | ❌ `-1116 NO_JOIN_ACCEPT` | El gateway recibe el JoinRequest, ChirpStack genera el JoinAccept, pero **el gateway no lo transmite** porque M5 no existe |
| Posterior `sendReceive` OTAA | ❌ `-1101 NETWORK_NOT_JOINED` | Como `activateOTAA()` falló, no hay sesión activa |

Por tanto, **M4 cierra con ABP**. Cuando M5 esté listo se podrá cambiar
a OTAA simplemente sustituyendo `node.activateABP()` por
`node.activateOTAA()` (las credenciales OTAA siguen en el sketch
preparadas).

## Requisitos

- [PlatformIO](https://platformio.org/) (VS Code o CLI)
- TTGO T-Beam v1.1 con SX1276
- ChirpStack v4 corriendo (`../chirpstack/start.sh`)

## Alta del dispositivo en ChirpStack (modo ABP)

1. **http://localhost:8080** → **Device profiles** → **Add device profile**
   - Name: `TTGO ABP EU868`
   - Region: `EU868`
   - LoRaWAN MAC version: `1.0.4` (o `1.0.3` si está la opción)
   - Regional Parameters revision: `RP002-1.0.3` / `B`
   - Class B/C: desmarcados
   - **Submit**

2. **Applications** → **Add application**
   - Name: `TTGO Test App`
   - **Submit**

3. Dentro de la aplicación: **Devices** → **Add device**
   - Name: `ttgo-beam-abp`
   - Device profile: `TTGO ABP EU868`
   - **DevEUI**: `0001D0057ED5B370` (en hex, se usa solo para identificar)
   - **JoinEUI**: dejar en blanco para ABP
   - **Submit**

4. En el device recién creado → pestaña **Activation** → modo **ABP**:
   - **Device address (DevAddr)**: lo genera ChirpStack al pulsar "Generate", o lo inventas (4 bytes hex). Anótalo.
   - **Network session key**: pulsa "Generate" → anótalo (16 bytes hex).
   - **Application session key**: pulsa "Generate" → anótalo (16 bytes hex).
   - **Activate device**.

## Credenciales en el firmware

Abre `src/main.cpp` y rellena los tres campos con lo que generó ChirpStack:

```cpp
uint32_t devAddr = 0xXXXXXXXX;                       // DevAddr de tu NS

uint8_t nwkSKey[] = {                                // NwkSKey (16 bytes)
  0xAA, 0xBB, ... ,
};
uint8_t appSKey[] = {                                // AppSKey (16 bytes)
  0x11, 0x22, ... ,
};
```

El sketch valida al arrancar que no están todos a cero y para con
"Faltan keys ABP" en la OLED si lo están.

## Flasheo

```bash
cd src/ttgo_firmware
pio run -t upload
pio device monitor
```

## Verificación end-to-end

1. `../chirpstack/start.sh` — levanta ChirpStack
2. `../packet_forwarder/run_gateway.py` — levanta el packet forwarder
3. Flashear la TTGO (paso anterior)
4. Monitor serie: deberías ver:
   ```
   [3] activateABP() = -1118  activated=1  isActivated()=1
   [OK] Sesion ABP activa. DevAddr=XXXXXXXX. Uplinks cada 10000 ms.
   [TX#0] sendReceive = 0  dt=120ms  dl_len=0
   ```
   (El código `-1118 = RADIOLIB_LORAWAN_NEW_SESSION` es éxito.)
5. En ChirpStack web UI → tu device → pestaña **Device data**: deberías
   ver los uplinks con `fCnt` incrementándose, RSSI, SNR, payload hex.

## Pines TTGO T-Beam v1.1

| Pin | Función   |
|-----|-----------|
| 5   | LoRa SCK  |
| 19  | LoRa MISO |
| 27  | LoRa MOSI |
| 18  | LoRa NSS  |
| 23  | LoRa RST  |
| 26  | LoRa DIO0 |
| 33  | LoRa DIO1 |
| 21  | OLED SDA  |
| 22  | OLED SCL  |
| 16  | OLED RST  |
