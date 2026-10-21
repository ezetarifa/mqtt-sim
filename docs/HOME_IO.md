# Integración con Home I/O

La casa es el programa Home I/O. SimPy calcula las entregas de la red y del broker;
el receptor traduce las órdenes a acciones en la casa. No se necesita un broker
MQTT externo.

## Preparación por PC

1. Instalar y abrir Home I/O.
2. Descargar el SDK Python desde la [página oficial](https://docs.realgames.co/homeio/en/python/)
   y conservar `EngineIO.dll` en una carpeta local.
3. Poner las luces del salón, zona A, en modo **External** (azul).
4. Usar Python 3.11 o superior para la dependencia opcional. Después de la
   instalación base, ejecutar:

```powershell
.\.venv\Scripts\python.exe -m pip install -r codigo/requirements-homeio.txt
.\.venv\Scripts\python.exe -m pip check
```

Crear `.local/homeio.json` a partir de `configuraciones/homeio.ejemplo.json`,
sin reemplazar un archivo local existente. Completar la versión instalada,
la ruta de la DLL y el mapeo. Las rutas relativas se resuelven respecto del JSON.
En JSON puede usarse `C:/carpeta/EngineIO.dll`.

El alias `luces_zona_A` se mapea a `Output / Bool / 0`, identificado en esta PC
como **A - Lights**. Confirmar dirección y dispositivo en cada instalación.
La configuración actual de esta PC ya está preparada.

```powershell
.\04_PROBAR_HOMEIO.bat
```

Comando equivalente:

```powershell
.\.venv\Scripts\python.exe codigo/integracion.py --config configuraciones/luz.json --receptor homeio --reloj real --sdk-config .local/homeio.json
```

## Orden y SDK

```json
{"dispositivo":"luces_zona_A","estado":true}
```

El JSON es UTF-8 compacto. `estado` es booleano y explícito: repetir `true`
mantiene la luz encendida. Con este alias, el payload ocupa 44 B para `true` y
45 B para `false`; no se agrega relleno de estrés.

El SDK oficial utiliza memoria compartida, no MQTT. El adaptador obtiene la
salida con `GetBit`, asigna `Value`, sincroniza con `Update()` y libera con
`Dispose()`. Antes de escribir comprueba que el SDK identifique las salidas.
Una salida identificada no confirma por sí sola el modo External ni el cambio visual.

Fuentes: [SDK oficial](https://docs.realgames.co/homeio/en/sdk-getting-started/),
[direcciones](https://docs.realgames.co/homeio/en/memory-addresses/) y
[modos de dispositivos](https://docs.realgames.co/homeio/en/device-modes/).

## Sincronización y registros

Primero SimPy calcula y drena la traza completa. Después se reproduce a escala
1:1: una entrega virtual en `t` tiene objetivo real `origen + t`, usando
`time.perf_counter()`. Los plazos son absolutos; la duración de cada llamada
no se acumula sobre los siguientes.

Si el atraso supera 100 ms, se aborta antes de aplicar esa orden y las siguientes.
El valor se configura con `--tolerancia-atraso-ms`. Un error SDK también detiene
la reproducción. No se envía una ráfaga para recuperar tiempo ni una orden extra
de apagado al abortar: verificar el estado final en pantalla.

La integración es unidireccional, sin realimentación de Home I/O ni cola de
actuador. No ofrece tiempo real duro en Windows.

| Archivo de ejecución | Contenido |
| --- | --- |
| `detalle/` y `manifiesto.json` | Métricas virtuales, configuración y fuentes |
| `entregas_virtuales.json` | Órdenes en orden de recepción |
| `aplicaciones_reales.jsonl` | Inicio relativo real, atraso, duración de llamada y errores |
| `integracion.json` | Estado, llamadas completadas y datos del SDK/runtime |

Los descartes por buffer no llegan al receptor. Los errores de aplicación no
son pérdidas de red. Una llamada completada no mide el instante del cambio
gráfico; su comprobación visual queda pendiente en cada registro automático.

## Prueba local comprobada

En la sesión del 20 al 21/10/2026 se observó encendido y apagado del salón;
las luces quedaron apagadas. Se completaron también las cuatro órdenes del
`.bat`. La combinación utilizada fue:

| Componente | Versión |
| --- | --- |
| Home I/O | 1.7.2 |
| EngineIO SDK externo | 1.2.1.0 |
| Python | 3.12.14, 64 bits |
| Python.NET / .NET Framework | 3.2.1 / registro 4.8.09221 |
| SimPy | 4.1.2 |

Las dependencias Python completas están fijadas en `requirements-homeio.txt`.
No se reemplazaron las DLL internas de Home I/O.

Evidencia local, excluida de Git:

- [Encendido](../resultados/ejecuciones/homeio-encendido-primera-prueba/homeio-encendido.png).
- [Apagado](../resultados/ejecuciones/homeio-encendido-apagado-primera-prueba/homeio-apagado.png).
- `resultados/ejecuciones/homeio-encendido-apagado-primera-prueba/verificacion_visual.json`:
  relaciona capturas, dispositivo y ejecuciones.
- `resultados/ejecuciones/homeio-cuatro-ordenes-verificada/`: cuatro llamadas completadas.

Las capturas muestran estados posteriores; no miden latencia gráfica ni estabilidad.
La red y el broker siguen simulados. Para el hito del 28/10 queda repetir el
ensayo con el grupo; también falta comprobar la preparación en otra PC.
