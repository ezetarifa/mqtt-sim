@echo off
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Falta el entorno. Ejecutar 01_INSTALAR.bat en esta PC.
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0codigo\pruebas_frecuencia_maxima.py" --tabla %*
exit /b %errorlevel%
