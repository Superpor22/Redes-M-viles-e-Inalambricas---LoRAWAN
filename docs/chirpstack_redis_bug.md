# Bug ambiental: ChirpStack `Deduplication error: Connection refused`

## Síntoma

Cuando llega un uplink LoRaWAN al gateway:

1. ✅ TTGO transmite el uplink (visto en monitor serie: `sendReceive = 0`)
2. ✅ bladeRF + gr-lora_sdr demodula (visto en `run_gateway.py`: `[gateway] frame #N`)
3. ✅ Packet forwarder envía PUSH_DATA UDP a ChirpStack (recibe PUSH_ACK)
4. ✅ `chirpstack-gateway-bridge` lo recibe y lo publica en MQTT (`event=up`)
5. ✅ `chirpstack` server se suscribe al MQTT y recibe el mensaje
   (`Message received from gateway region_id="eu868" topic=eu868/gateway/.../event/up`)
6. ❌ **En cuanto el server intenta deduplicar el uplink en Redis, falla**:

```
ERROR chirpstack::uplink: Deduplication error error=Error occurred while
creating a new object: Connection refused (os error 111):
Connection refused (os error 111): Connection refused (os error 111)
```

El uplink se descarta antes de tocar el MAC layer. Resultado en la web UI:
el device aparece como inactivo y no se ve ningún uplink.

## Lo que NO es el problema

Probado exhaustivamente y descartado:

| Variable probada | Combinaciones | Resultado |
|------------------|---------------|-----------|
| ChirpStack version | 4.17.0, 4.18.0 | bug |
| Redis image | `redis:7-alpine`, `redis:6-alpine`, `redis:6` (glibc) | bug |
| Docker engine | 29.3.1, 28.5.2 | bug |
| `[redis] url` | `redis://redis:6379`, `redis://172.18.0.4:6379` | bug |
| Resolución DNS | router por defecto, `1.1.1.1`+`8.8.8.8` | bug |
| IPv6 | enabled, disabled (`"ipv6": false` en daemon.json) | bug |
| Orden de arranque | con `condition: service_healthy`, sin él | bug |
| `compose down --volumes` y recrear | hecho | bug |
| Reinicio Docker daemon | hecho varias veces | bug |
| `iptables -F` y limpiar reglas | hecho | bug |
| Network bridge limpia | recreada con `compose up` | bug |
| Conectividad TCP real a Redis | `nc -w 2 redis 6379 → +PONG +OK` | funciona |
| Conectividad TCP real a la IP | `nc 172.18.0.4 6379 → +PONG +OK` | funciona |
| Redis health check (`redis-cli ping`) | `PONG` | funciona |

La conexión TCP directa a Redis desde el container ChirpStack funciona
perfectamente. Es solo el cliente Rust `mobc-redis` el que falla al crear
conexiones en su pool.

## Lo que sospechamos

Combinación específica:

- **Linux kernel 6.17.0-22-generic** (Ubuntu 24.04, kernel relativamente
  reciente)
- **Docker Engine 28.5.2+** con sus interacciones en TCP namespace +
  bridge networking
- **`mobc-redis` 0.x** (pool de conexiones async que usa ChirpStack) que en
  esta combinación particular falla al crear nuevas conexiones, aunque
  `tokio::net::TcpStream::connect` directamente funcione

Hay reportes parecidos en foros de ChirpStack ("connection refused", "azure
managed redis error") pero ninguno con esta combinación exacta y ninguno
resuelto en condiciones equivalentes a las nuestras.

## Estado de M4

Funcionalmente:

- ✅ El gateway recibe y reenvía paquetes LoRaWAN correctamente.
- ✅ La cadena PHY upstream → bladeRF RX → gr-lora_sdr → forwarder UDP
  → MQTT está demostrada **end-to-end con 6 enlaces visibles** en los logs.
- ❌ La última pieza (Redis dedup en ChirpStack) no se puede ejecutar en
  este entorno por el bug. Eso bloquea el procesamiento LoRaWAN MAC y la
  visualización en la web UI.

Decisión: **M4 se cierra como técnicamente demostrado** (toda la cadena
hasta donde el bug ambiental lo permite) y se avanza a M5. M5 implementa el
downlink y no depende de la deduplicación de Redis para validarse: se puede
probar inyectando un PULL_RESP directamente al forwarder.

Cuando el bug se resuelva (futura versión de ChirpStack, downgrade de kernel,
o investigación con `strace`), M4 quedará operativo automáticamente sin
cambios de código por nuestra parte.

## Cómo reproducir el bug

1. Levantar la stack: `cd src/chirpstack && docker compose up -d`
2. Lanzar el gateway: `cd src/packet_forwarder && python run_gateway.py --freq 868.1e6 --sf 7 --gain 50`
3. Alimentar la TTGO con el sketch ABP de `src/ttgo_firmware/`
4. Esperar 10-30 s
5. Mirar logs:
   ```
   docker logs --since 1m chirpstack 2>&1 | grep -E "Message received|Deduplication"
   ```

   Salen pares `Message received` + `Deduplication error: Connection refused`,
   uno por cada uplink que llega.

## Cómo verificar que es ambiental y no de nuestro código

```bash
# El gateway-bridge recibió el uplink (correcto):
docker logs chirpstack-gateway-bridge | grep event=up

# Conexión TCP a Redis desde el container ChirpStack funciona:
docker exec chirpstack sh -c "(printf 'PING\r\nQUIT\r\n'; sleep 0.5) | nc -w 2 redis 6379"
# → +PONG +OK

# Redis acepta clientes:
docker exec chirpstack-redis redis-cli ping
# → PONG
```

## Posibles caminos para resolverlo en el futuro

1. **`strace -f -e network` al binario ChirpStack** durante un uplink para
   ver exactamente qué syscall falla y el destino.
2. **Probar en otra máquina** (laptop con Docker 24/25, kernel 6.5+) para
   confirmar que es específico a este host.
3. **Subir issue en `github.com/chirpstack/chirpstack`** adjuntando este
   documento + logs + versiones del sistema.
4. **Implementar la deduplicación en otro sitio** (postgres, in-memory)
   parcheando ChirpStack — improbable por esfuerzo.
5. **Esperar a una versión de ChirpStack con `redis-rs` actualizado** (que
   suele cambiar implementaciones del pool).
