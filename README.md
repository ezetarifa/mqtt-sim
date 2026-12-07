# Simulación de mensajes MQTT con Home I/O

Sistemas de Tiempo Real · Ingeniería en Computación · Grupo 6

Python y SimPy simulan la generación de mensajes, dos enlaces y un broker.
El receptor puede ejecutarse en Python o aplicar órdenes de luz en Home I/O.
Estudiamos latencia, jitter, throughput y descarte al variar payload y frecuencia.
**No hay tráfico MQTT real ni servicios Cloud contratados.**

## Instalación y uso

Se necesita Python 3.10 o superior y acceso a Internet para instalar dependencias.
Desde PowerShell, en la raíz del proyecto:

```powershell
.\01_INSTALAR.bat
.\03_PROBAR.bat
.\07_MENU_PRUEBAS.bat
.\02_EJECUTAR.bat
```

La instalación crea `.venv` en cada PC; no hace falta activarlo. Los scripts
admiten rutas con espacios. No compartir entornos Python entre equipos.
Si no se encuentra Python, instalarlo o indicar su ejecutable con
`$env:MQTT_PYTHON = 'C:\ruta\python.exe'` antes de ejecutar el instalador.

### Caso personalizado

```powershell
.\.venv\Scripts\python.exe codigo/simulacion.py --payload 1024 --frecuencia 5 --mensajes 100
.\.venv\Scripts\python.exe codigo/simulacion.py --config configuraciones/base.json --frecuencia 4
```

### Órdenes de luz sin Home I/O

```powershell
.\.venv\Scripts\python.exe codigo/integracion.py --config configuraciones/luz.json
```

Genera cuatro órdenes: encender, apagar, encender y apagar. El receptor Python
permite comprobar contenido y estado sin abrir Home I/O.

### Conexión con Home I/O

Abrir Home I/O y poner las luces de zona A en modo **External** (azul).
Preparar las dependencias opcionales y el archivo local según
[la guía de integración](docs/HOME_IO.md). Luego ejecutar:

```powershell
.\04_PROBAR_HOMEIO.bat
```

### Pruebas de escenarios y límites

Las suites adicionales se pueden ejecutar completas con `.\05_PROBAR_LIMITE.bat`
y `.\06_PROBAR_ESCENARIOS.bat`. Para elegir pruebas individuales, ejecuta:

```powershell
.\07_MENU_PRUEBAS.bat
```

El menú asigna números a las pruebas de escenarios y límites. Introduce un número
para una prueba, varios separados por comas para ejecutarlos en ese orden (por
ejemplo `3,1,7`) o `todas` para ejecutar la lista completa. Las pruebas de
escenarios incluyen la matriz de diapositivas, límites de tamaño y velocidad,
y tráfico mixto de una casa domótica. Las de límites cubren protocolo MQTT,
capacidad de enlaces/broker y sobrecarga. En total son 22 pruebas de escenarios
y 20 pruebas de límites; la suite original de `03_PROBAR.bat` se mantiene aparte.

## Resultados y documentación

Las ejecuciones se guardan en `resultados/ejecuciones/`, con configuración,
mensajes, eventos y métricas. La demo agrega una comparación CSV, JSON y SVG.
Cada ejecución tiene su propia carpeta; `--salida` rechaza destinos existentes.
`resultados/referencia/` conserva los resúmenes originales usados en las pruebas.

- [Modelo, parámetros, métricas y reproducción](docs/MODELO.md).
- [Instalación del SDK, sincronización y evidencia de Home I/O](docs/HOME_IO.md).

## Estructura

```text
codigo/           Simulador, receptores, instalación y pruebas
configuraciones/  Ejemplos de red, orden de luz y SDK
docs/             Modelo e integración
resultados/       Referencia y ejecuciones
01_...07_*.bat     Comandos de instalación, prueba y ejecución
```

`.venv/` y `.local/` son privados de cada PC. Git excluye entornos, cachés,
binarios del SDK, configuración local y ejecuciones generadas.

## Verificación

`03_PROBAR.bat` ejecuta 20 pruebas, incluida la regresión de los cinco escenarios
originales. La prueba adicional de instalación usa entornos temporales reales:

```powershell
python codigo/pruebas_instalacion.py -v
```

En Linux/macOS, sólo para simulación: `python3 codigo/instalar.py`,
`.venv/bin/python codigo/pruebas.py -v` y `.venv/bin/python codigo/demo.py`.
La integración Home I/O se comprobó en Windows.
