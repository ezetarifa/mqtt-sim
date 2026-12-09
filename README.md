# Simulación de mensajes MQTT con Home I/O

**Sistemas de Tiempo Real · Ingeniería en Computación · Grupo 6**

Python y SimPy simulan la generación de mensajes, dos enlaces y un broker. El receptor puede ejecutarse en Python o aplicar órdenes reales en Home I/O. Estudiamos latencia, jitter, throughput y descarte al variar payload y frecuencia.

> No hay tráfico MQTT real ni servicios Cloud contratados.

## Instalación y uso

Se necesita Python 3.10 o superior y acceso a Internet para instalar dependencias. Desde PowerShell, en la raíz del proyecto:

```powershell
.\01_INSTALAR.bat
.\03_PROBAR.bat
.\07_MENU_PRUEBAS.bat
.\02_EJECUTAR.bat
```

La instalación crea `.venv` en cada PC; no hace falta activarlo. Los scripts admiten rutas con espacios. No compartir entornos Python entre equipos. Si no se encuentra Python, instalarlo o indicar su ejecutable con `$env:MQTT_PYTHON = 'C:\ruta\python.exe'` antes de ejecutar el instalador.

### Caso personalizado

```powershell
.\.venv\Scripts\python.exe codigo/simulacion.py --payload 1024 --frecuencia 5 --mensajes 100
.\.venv\Scripts\python.exe codigo/simulacion.py --config configuraciones/base.json --frecuencia 4
```

### Órdenes de luz sin Home I/O

```powershell
.\.venv\Scripts\python.exe codigo/integracion.py --config configuraciones/luz.json
```

Genera cuatro órdenes: encender, apagar, encender y apagar. El receptor Python permite comprobar contenido y estado sin abrir Home I/O.

### Conexión con Home I/O

Abrir Home I/O y poner las luces de zona A en modo **External** (azul). Preparar las dependencias opcionales y el archivo local según la [guía de integración](docs/HOME_IO.md). Luego ejecutar:

```powershell
.\04_PROBAR_HOMEIO.bat
```

## Pruebas teóricas (sin Home I/O)

### Límites del modelo

La suite teórica se ejecuta completa con `.\05_PROBAR_LIMITE.bat`. Para elegir pruebas individuales:

```powershell
.\07_MENU_PRUEBAS.bat
```

El menú asigna números a las pruebas. Introducir un número para una prueba, varios separados por comas para ejecutarlos en ese orden (por ejemplo `3,1,7`) o `todas` para la lista completa. Son **19 pruebas de límites** (protocolo MQTT, capacidad de enlaces/broker y sobrecarga) y **7 de linealidad**. `python codigo/pruebas_limite.py --barrido` imprime la tabla frecuencia vs. descarte.

### Frecuencia máxima según el tamaño (inciso 2.3, tabla)

```powershell
.\06_FRECUENCIA_MAXIMA.bat
.\06_FRECUENCIA_MAXIMA.bat --cola 0 --sin-jitter
```

Para cada tamaño de payload (2 B a 1 MiB) busca por bisección la mayor frecuencia con 100 % de entrega (0 descartes) y la compara con la capacidad teórica `min(1/broker_s, C/(8·S))`. Hasta ~1,2 KB de paquete limita el broker (1000 msg/s); por encima limita el enlace y el intervalo mínimo crece linealmente con el tamaño. Guarda `frecuencia_maxima.csv` y `.json` en `resultados/ejecuciones/frecuencia-maxima-*`. Pruebas unitarias: `python codigo/pruebas_frecuencia_maxima.py -v`.

## Pruebas prácticas en Home I/O

Requisitos comunes: `.venv` instalado, `.local/homeio.json` configurado, Home I/O abierto en la misma sesión de Windows y la escena del grupo cargada (ver [Escena de Home I/O](#escena-de-home-io)). Cada prueba reproduce en tiempo real (1 s virtual = 1 s real) las entregas calculadas por SimPy y aplica las órdenes con el SDK.

| Script | Inciso | Dispositivo | Qué varía | Duración aprox. |
|---|---|---|---|---|
| `04_PROBAR_HOMEIO.bat` | demo | Luces zona A | 4 órdenes alternadas | 5 s |
| `08_PROBAR_SATURACION_HOMEIO.ps1` | 2.1 Saturación | Luces zona A | Frecuencia 1 a 10 000 msg/s (corta al 50 % de pérdidas, ~5000 msg/s) | 10 s por escalón |
| `07_PROBAR_PAYLOAD_HOMEIO.BAT` | 2.2 Payload | Persianas zona A | Tamaño 2 B a 1 MiB a 10 msg/s (corta al 50 % de rechazo, ~256 KiB) | 5 s por escalón |
| `09_PROBAR_LINEALIDAD_HOMEIO.BAT` | 2.3 Linealidad | Luces zona A | Tamaño 64 KiB a 1 MiB a f máx. y ×1,5 | ~6 s por fase |
| `10_PROBAR_DOMOTICA_HOMEIO.BAT` | 2.4 Domótica | Toda la casa: luces, persianas, calefactores, garaje, portón | Escena de hasta 52 órdenes simultáneas | ~25 s |

```powershell
.\04_PROBAR_HOMEIO.bat
powershell -ExecutionPolicy Bypass -File .\08_PROBAR_SATURACION_HOMEIO.ps1
.\07_PROBAR_PAYLOAD_HOMEIO.BAT
.\09_PROBAR_LINEALIDAD_HOMEIO.BAT
.\10_PROBAR_DOMOTICA_HOMEIO.BAT
```

### Escena de Home I/O

`homeio/STR Grupo 6 External.xml` es una partida guardada de Home I/O con los 54 dispositivos de la casa en modo External. Copiarla una vez a la carpeta de partidas de Home I/O y cargarla desde **Cargar**:

```powershell
Copy-Item "homeio\STR Grupo 6 External.xml" "$env:USERPROFILE\Documents\Home IO\Saves\STR Grupo 6 External_2026_12_9_3_13_37.xml"
```

Home I/O nombra las partidas `Nombre_AAAA_M_D_H_M_S.xml`; con otro nombre puede no listarla.

### 2.1 Saturación por frecuencia (08)

Órdenes de luz reales (44/45 B de payload, 59/60 B de paquete MQTT) con la configuración base: cola 10 y jitter ±5 ms. Cada escalón dura 10 s (mínimo 20 mensajes). Las pérdidas se calculan como generados − órdenes aplicadas en Home I/O: incluyen los descartes de la red simulada y las órdenes no aplicadas porque la reproducción se abortó por atraso (más de 2000 ms). Los resultados se leen aunque la sesión termine con error. El barrido termina al llegar al 50 % de pérdidas y guarda `resumen_saturacion.csv`.

**Qué se ve:** a frecuencias bajas la luz alterna encendido/apagado con cada orden; por encima de ~10 msg/s el parpadeo es demasiado rápido para el ojo y la saturación se lee en la consola y en el CSV. La cola 10 con jitter evita que las pérdidas queden alineadas con el patrón encender/apagar.

### 2.2 Tamaño de payload (07)

Barrido de tamaño a 10 msg/s sobre las persianas de la zona A (subir/bajar). El tamaño es declarado: la red simula S bytes y a Home I/O le llega la orden JSON real (~48 B). Termina al superar el 50 % de rechazo.

### 2.3 Linealidad peso-frecuencia (09)

Para cada tamaño calcula la frecuencia máxima teórica con 100 % de entrega y reproduce dos fases: **100 %** (f × 0,999, llegan y se aplican todas las órdenes) y **sobrecarga** (f × 1,5, se pierde ~1 de cada 3). Usa cola 1 y sin jitter para que el corte coincida con la teoría aun con pocos mensajes. Con mensajes grandes (1-5 msg/s) cada orden perdida se ve como un cambio de luz que no ocurre. Cuenta recibidos, órdenes aplicadas y abortos, y guarda `resumen_linealidad.csv` en `resultados/ejecuciones/linealidad-homeio-*`.

### 2.4 Domótica completa (10)

Escena "llegué a casa": se activa toda la casa en el mismo instante, con una orden por actuador real de Home I/O. Son 52 dispositivos: 25 luces, 13 persianas, 12 calefactores, garaje y portón (`configuraciones/casa_dispositivos.json`). Todo lo que viaja por la red simulada es una orden a un dispositivo de la casa (`codigo/casa.py`, pruebas en `codigo/pruebas.py`).

Pasan `Cola + 1` órdenes (1 en servicio + la cola en espera) y el resto se pierde. Con `$Cola = 25` (valor del BAT) se activan 26 dispositivos; con 10 (configuración base) sólo 11; con 51 o más, todos. El orden de emisión se mezcla con la semilla, así que lo que queda sin activar está repartido por la casa. Al final se imprime el estado pedido contra el aplicado.

Las direcciones salen de la documentación oficial de Home I/O. Al arrancar, el script muestra el nombre que el SDK da a cada salida para verificarlas y excluye las que no identifica. Con la [escena del grupo](#escena-de-home-io) identifica las 52; con otra escena puede identificar menos (por ejemplo 44). Para quitar un dispositivo, borrar su línea del JSON o elegir un subconjunto con `$Dispositivos`. Los pares (persianas, garaje, portón) usan dos salidas: activar (subir/abrir) y desactivar (bajar/cerrar). Guarda `resumen_fases.csv`, `resumen_flujos.csv` y `estados_dispositivos.csv` en `resultados/ejecuciones/casa-homeio-*`.

### Ensayo sin Home I/O

Para ensayar 08, 09 o 10 sin Home I/O, cambiar al principio del archivo `$receptor = "prueba"` (08) o `$Receptor = "prueba"` (09 y 10): se ejecuta el mismo flujo y los mismos tiempos con el receptor Python.

## Gráficos y tablas

Requieren matplotlib (`.\.venv\Scripts\pip install matplotlib`). Cada script toma la última corrida de su prueba en `resultados/ejecuciones/` (o la carpeta pasada como argumento) y guarda ahí un gráfico `.png` y la tabla en `.csv`, `.md` y `.png`:

```powershell
.\.venv\Scripts\python.exe graficar_07_saturacion_payload.py
.\.venv\Scripts\python.exe graficar_08_saturacion_frecuencia.py
.\.venv\Scripts\python.exe graficar_09_linealidad.py
.\.venv\Scripts\python.exe graficar_10_domotica_casa.py
```

## Resultados y documentación

Las ejecuciones se guardan en `resultados/ejecuciones/`, con configuración, mensajes, eventos y métricas. La demo agrega una comparación CSV, JSON y SVG. Cada ejecución tiene su propia carpeta; `--salida` rechaza destinos existentes. `resultados/referencia/` conserva los resúmenes originales usados en las pruebas.

- [Modelo, parámetros, métricas y reproducción](docs/MODELO.md)
- [Instalación del SDK, sincronización y evidencia de Home I/O](docs/HOME_IO.md)

## Estructura

```text
codigo/           Simulador, receptores, instalación y pruebas
configuraciones/  Ejemplos de red, orden de luz, dispositivos de la casa y SDK
docs/             Modelo e integración
homeio/           Escena de Home I/O con los 52 dispositivos en External
resultados/       Referencia y ejecuciones
01_...10_*        Instalación, pruebas, ejecución y pruebas en Home I/O
graficar_07..10*  Gráficos y tablas de resultados en Home I/O (requieren matplotlib)
```

`.venv/` y `.local/` son privados de cada PC. Git excluye entornos, cachés, binarios del SDK, configuración local y ejecuciones generadas.

## Verificación

`03_PROBAR.bat` ejecuta la suite unificada (41 pruebas: núcleo, límites, integración Home I/O, domótica completa y menú). Las 7 de linealidad se corren con `python codigo/pruebas_frecuencia_maxima.py -v` o desde el menú. La prueba de instalación usa entornos temporales reales:

```powershell
python codigo/pruebas_instalacion.py -v
```

En Linux/macOS, sólo para simulación: `python3 codigo/instalar.py`, `.venv/bin/python codigo/pruebas.py -v` y `.venv/bin/python codigo/demo.py`. La integración Home I/O se comprobó en Windows.
