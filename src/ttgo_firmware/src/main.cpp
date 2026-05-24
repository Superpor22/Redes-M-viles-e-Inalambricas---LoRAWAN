/**
 * TTGO T-Beam v1.1 — LoRaWAN Class A ABP node (EU868)
 *
 * M4 del plan. Usa ABP en vez de OTAA porque OTAA requiere downlink
 * (JoinAccept) y M5 (TX downlink) aun no esta implementado. Cuando M5
 * este listo, se cambia a OTAA cambiando solo activateABP() por
 * activateOTAA() (las credenciales OTAA estan abajo).
 *
 * Parametros LoRa:
 *   freq=868.1 MHz  SF=7  BW=125 kHz  CR=4/5  sync=0x34 (LoRaWAN)
 *   power=14 dBm (limite regulatorio EU868)  preamble=8
 *
 * RadioLib v7.6+
 */
#include <Arduino.h>
#include <RadioLib.h>
#include <U8g2lib.h>
#include <SPI.h>

// ---------------------------------------------------------------------------
// Pines TTGO T-Beam v1.1
// ---------------------------------------------------------------------------
#define LORA_SCK   5
#define LORA_MISO  19
#define LORA_MOSI  27
#define LORA_NSS   18
#define LORA_RST   23
#define LORA_DIO0  26
#define LORA_DIO1  33

#define OLED_SDA   21
#define OLED_SCL   22
#define OLED_RST   16

// ---------------------------------------------------------------------------
// Credenciales LoRaWAN — RELLENAR con las del Network Server (TTN o ChirpStack)
// ---------------------------------------------------------------------------
// NUNCA subir keys reales a un repo publico. Los valores aqui son placeholders
// a cero; el sketch comprueba al arrancar que estan rellenos y aborta con un
// mensaje en la OLED si siguen a cero.
//
// TTN: Console -> Applications -> <app> -> End devices -> + Register end device
//      -> Manually. Modo ABP. Pulsa "Generate" en DevAddr, NwkSKey y AppSKey,
//      anotalos en un fichero local (fuera del repo) y pegalos aqui.
//      IMPORTANTE: el DevAddr generado por TTN empieza por 26... (su NetID).
//      Un DevAddr arbitrario como 0x01020304 NO funciona contra TTN.
//
// ChirpStack v4: Applications -> <app> -> <device> -> Activation -> ABP.

uint32_t devAddr = 0x00000000;                 // DevAddr (4 bytes)

uint8_t nwkSKey[] = {                          // NwkSKey (16 bytes)
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
};
uint8_t appSKey[] = {                          // AppSKey (16 bytes)
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
};

// Credenciales OTAA, preparadas para cuando M5 (TX downlink) este listo.
// Mientras tanto el sketch las ignora y usa ABP.
uint64_t joinEUI = 0x0000000000000000;
uint64_t devEUI  = 0x0000000000000000;
uint8_t nwkKey[] = { 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                     0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 };
uint8_t appKey[] = { 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                     0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 };

// ---------------------------------------------------------------------------
// Tiempos
// ---------------------------------------------------------------------------
#define TX_INTERVAL_MS  10000   // 10 s entre uplinks (debug; subir a 30+ para EU868 duty cycle)

// ---------------------------------------------------------------------------
// Hardware
// ---------------------------------------------------------------------------
SPIClass spiLoRa(VSPI);
SX1276 radio = new Module(LORA_NSS, LORA_DIO0, LORA_RST, LORA_DIO1,
                          spiLoRa, RADIOLIB_DEFAULT_SPI_SETTINGS);
LoRaWANNode node(&radio, &EU868);
U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, OLED_RST, OLED_SCL, OLED_SDA);

// ---------------------------------------------------------------------------
// Estado
// ---------------------------------------------------------------------------
bool activated = false;
String last_event = "Init";
uint32_t up_count = 0;
uint32_t err_count = 0;
int16_t last_state = 0;
uint32_t last_dl_size = 0;

// ---------------------------------------------------------------------------
// OLED
// ---------------------------------------------------------------------------
void draw_oled() {
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x10_tf);

  oled.setCursor(0, 10);
  oled.print("LoRaWAN ABP EU868");

  oled.setCursor(0, 22);
  oled.printf("Addr: %08X", devAddr);

  oled.setCursor(0, 34);
  oled.printf("Estado: %s", activated ? "ACTIVADO" : "NO ACTIVO");

  oled.setCursor(0, 46);
  oled.printf("Up: %u  Err: %u", up_count, err_count);

  oled.setCursor(0, 58);
  oled.print(last_event.substring(0, 21));

  oled.sendBuffer();
}

// ---------------------------------------------------------------------------
// Validar que las credenciales ABP estan rellenas (no todo ceros)
// ---------------------------------------------------------------------------
bool credentials_ok() {
  if (devAddr == 0) return false;
  bool zeros_nwk = true, zeros_app = true;
  for (int i = 0; i < 16; i++) {
    if (nwkSKey[i] != 0) zeros_nwk = false;
    if (appSKey[i] != 0) zeros_app = false;
  }
  return !zeros_nwk && !zeros_app;
}

// ---------------------------------------------------------------------------
// Setup
// ---------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println();
  Serial.println("=================================================");
  Serial.println("  TTGO T-Beam LoRaWAN ABP node (EU868)  --  M4");
  Serial.println("=================================================");

  oled.begin();
  draw_oled();

  if (!credentials_ok()) {
    Serial.println("[!!] Credenciales ABP a CERO. Rellena devAddr / nwkSKey / appSKey en main.cpp.");
    last_event = "Faltan keys ABP";
    draw_oled();
    while (true) { delay(2000); }
  }

  // 1) SX1276 directo
  spiLoRa.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_NSS);
  int16_t s = radio.begin(868.1, 125.0, 7, 5, 0x34, 14, 8);
  Serial.printf("[1] radio.begin = %d (0=OK)\n", s);
  if (s != RADIOLIB_ERR_NONE) {
    last_event = "radio.begin err " + String(s);
    draw_oled();
    while (true) { delay(2000); }
  }

  // 2) Configurar ABP. En LoRaWAN 1.0 las 3 keys de network coinciden.
  s = node.beginABP(devAddr, nwkSKey, nwkSKey, nwkSKey, appSKey);
  Serial.printf("[2] beginABP = %d\n", s);
  if (s != RADIOLIB_ERR_NONE) {
    last_event = "beginABP err " + String(s);
    draw_oled();
    while (true) { delay(2000); }
  }

  // 3) Forzar SF7, sin ADR, sin duty cycle interno (lo gestionamos nosotros).
  //    setDatarate(5) = DR5 = SF7 BW125 en EU868.
  node.setDutyCycle(false);
  node.setADR(false);
  node.setDatarate(5);

  // 4) Activar la sesion ABP. RadioLib 7.x: sin argumentos.
  s = node.activateABP();
  activated = (s == RADIOLIB_LORAWAN_NEW_SESSION || s == RADIOLIB_ERR_NONE
               || s == RADIOLIB_LORAWAN_SESSION_RESTORED);
  Serial.printf("[3] activateABP() = %d  activated=%d  isActivated()=%d\n",
                s, activated, node.isActivated());

  if (!activated) {
    last_event = "activateABP err " + String(s);
    draw_oled();
    while (true) { delay(2000); }
  }

  last_event = "ABP listo";
  draw_oled();
  Serial.printf("[OK] Sesion ABP activa. DevAddr=%08X. Uplinks cada %u ms.\n",
                devAddr, TX_INTERVAL_MS);
}

// ---------------------------------------------------------------------------
// Loop
// ---------------------------------------------------------------------------
void loop() {
  static uint32_t last_tx = 0;
  static uint32_t last_oled = 0;
  uint32_t now = millis();

  if (now - last_tx >= TX_INTERVAL_MS) {
    last_tx = now;

    // Payload: contador de uplink en big-endian (4 bytes).
    uint8_t payload[4] = {
      (uint8_t)((up_count >> 24) & 0xFF),
      (uint8_t)((up_count >> 16) & 0xFF),
      (uint8_t)((up_count >>  8) & 0xFF),
      (uint8_t)( up_count        & 0xFF),
    };

    uint8_t  dl_buf[64];
    size_t   dl_len = 0;
    uint32_t t0 = millis();
    int16_t  s  = node.sendReceive(payload, sizeof(payload), 1, dl_buf, &dl_len);
    uint32_t dt = millis() - t0;

    last_state = s;
    Serial.printf("[TX#%u] sendReceive = %d  dt=%lums  dl_len=%u\n",
                  up_count, s, dt, (unsigned)dl_len);

    if (s == RADIOLIB_ERR_NONE || s == RADIOLIB_LORAWAN_NEW_SESSION) {
      // OK sin downlink
      up_count++;
      last_event = "TX OK #" + String(up_count);
    } else if (s > 0) {
      // valor positivo en RadioLib LoRaWAN suele indicar "downlink recibido con tamano s".
      // dl_len es lo unico fiable.
      up_count++;
      last_dl_size = dl_len;
      last_event = "TX+DL " + String((unsigned)dl_len) + "B";
      Serial.print("       Downlink hex:");
      for (size_t i = 0; i < dl_len; i++) Serial.printf(" %02X", dl_buf[i]);
      Serial.println();
    } else {
      err_count++;
      last_event = "TX err " + String(s);
    }
    draw_oled();
  }

  if (now - last_oled > 2000) {
    draw_oled();
    last_oled = now;
  }
}
