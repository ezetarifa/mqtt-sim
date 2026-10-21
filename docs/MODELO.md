# Modelo y experimentos

Estudiamos cómo el tamaño del payload y la frecuencia afectan latencia, jitter,
throughput y descarte. Las frecuencias base son **1, 2, 4, 5 y 10 msg/s**, con
estrés hasta 50 msg/s. Los tamaños están en bytes; **1 KiB = 1024 bytes**.

## Arquitectura y supuestos

`generador → subida → broker simulado → bajada → receptor`

SimPy usa reloj virtual y recursos FIFO independientes, con un mensaje en
servicio por recurso. La propagación ocurre después de liberar el transmisor.
El receptor puede ser una prueba Python o la integración con Home I/O.

| Parámetro base | Valor |
| --- | --- |
| Subida y bajada | 10 Mbit/s cada una |
| Propagación por trayecto | 40 ms, con variación uniforme de ±5 ms |
| Procesamiento del broker | 1 ms |
| Buffer por recurso | 10 mensajes esperando, sin contar el que está en servicio |
| Plazo del escenario | 250 ms desde generación hasta recepción |
| Demostración | 100 mensajes por escenario, semilla 14 |
| Tema y formato | `hogar/orden`, tamaño de PUBLISH MQTT 3.1.1 QoS 0 |

Son supuestos configurables, sin calibración con AWS, Azure ni otro proveedor.
No se transmiten paquetes MQTT reales. No se modelan TCP, TLS, fragmentación,
confirmaciones, retransmisiones, pérdidas aleatorias ni varios suscriptores.
Se descarta el mensaje nuevo cuando el recurso está ocupado y su buffer lleno.
`--cola 0` admite servicio inmediato pero no espera.

El tiempo de transmisión es `8 × paquete_mqtt_bytes / capacidad_bps`.
La ventana comienza en la primera generación y termina al drenar el sistema.
No hay calentamiento. Se verifica `generados = recibidos + descartados + pendientes`;
al terminar, pendientes es cero.

## Métricas

| Métrica | Definición |
| --- | --- |
| Latencia media y máxima | Recepción menos generación, sólo recibidos, en ms |
| Jitter | Desviación estándar poblacional de latencias, en ms |
| Throughput útil | Bytes de payload recibidos / 1024 / duración virtual total, KiB/s |
| Descarte | Descartados por buffer / generados × 100, con etapa por mensaje |
| Tardíos | Recibidos con latencia estrictamente mayor al plazo / recibidos × 100 |
| Colas máximas | Máximo de mensajes esperando por recurso |

Latencia y jitter excluyen descartados: deben leerse junto con su tasa.
El plazo de 250 ms es del escenario, no un estándar domótico universal.
Los tiempos de llamadas SDK y atrasos reales se registran aparte de estas métricas.

## Configuración

`configuraciones/base.json` contiene los parámetros; puede usarse un JSON parcial.
La prioridad es valores base → JSON → CLI → `--sin-jitter`.
Se rechazan campos desconocidos, NaN, infinito y valores inválidos.

| CLI | Campo JSON / unidad |
| --- | --- |
| `--payload` | `payload_bytes`, bytes enteros, sólo modo sintético |
| `--frecuencia`, `--mensajes` | `frecuencia` en msg/s, `mensajes` entero positivo |
| `--cola` | `cola_maxima`, entero no negativo |
| `--subida-bps`, `--bajada-bps` | `subida_bps`, `bajada_bps`, bit/s positivos |
| `--propagacion-s`, `--jitter-s` | `propagacion_por_trayecto_s`, `jitter_por_trayecto_s` |
| `--broker-s`, `--plazo-s` | `broker_s`, `plazo_s`, segundos |
| `--semilla`, `--tema` | `semilla` entera, `tema` UTF-8 |
| `--tipo-payload`, `--dispositivo` | `tipo_payload`: `sintetico` u `orden_luz`; alias del dispositivo |
| `--salida` | Carpeta nueva, sin sobrescribir una existente |

Los tiempos son no negativos y la variación no puede superar la propagación.
El payload sintético representa longitud. En `orden_luz`, `payload_bytes` es
`null`: el tamaño se obtiene del JSON real de cada orden.

## Resultados y reproducción

Cada ejecución guarda configuración efectiva, mensajes, eventos y resumen.
El manifiesto incluye versiones y hashes de fuentes. Su fecha UTC es administrativa;
las métricas usan exclusivamente reloj virtual. Misma configuración, fuentes,
versiones y semilla reproducen los datos simulados, no los tiempos reales del SDK.
El SVG de la demo se genera desde el JSON de esa misma ejecución.

`resultados/referencia/` conserva los resúmenes originales del commit `034017b`
para la prueba de regresión; no son mediciones Cloud. Los detalles se regeneran
con la demo. Esta demo no es una campaña completa ni una reproducción del artículo.

Con 128 KiB, el PUBLISH ocupa 131089 B y cada enlace necesita 104,8712 ms.
La capacidad teórica ronda 9,54 msg/s. A 10 msg/s, no perder mensajes en una
corrida de 100 no demuestra estabilidad: la cola acumula espera.
Falta acordar duración, calentamiento, repeticiones, tamaños, percentiles y
criterio de operación sostenible para la campaña del grupo.
