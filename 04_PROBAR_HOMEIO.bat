@echo off
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Falta el entorno. Ejecutar 01_INSTALAR.bat en esta PC.
    exit /b 1
)
if not exist "%~dp0.local\homeio.json" (
    echo Falta configurar .local\homeio.json. Ver docs\HOME_IO.md.
    exit /b 1
)
echo Home I/O debe estar abierto y la luz configurada en modo External.
"%~dp0.venv\Scripts\python.exe" "%~dp0codigo\integracion.py" --config "%~dp0configuraciones\luz.json" --receptor homeio --reloj real --sdk-config "%~dp0.local\homeio.json" %*
exit /b %errorlevel%
