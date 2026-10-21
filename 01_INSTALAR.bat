@echo off
setlocal
if defined MQTT_PYTHON (
    "%MQTT_PYTHON%" "%~dp0codigo\instalar.py"
    exit /b
)
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0codigo\instalar.py"
    exit /b
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    python "%~dp0codigo\instalar.py"
    exit /b
)
echo No se encontro Python 3.10 o superior. Instalar Python o definir MQTT_PYTHON con su ruta.
exit /b 1
