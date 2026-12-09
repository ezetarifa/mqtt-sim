@echo off
setlocal
title 10 - Prueba de Domotica Completa en Home I/O (casa mixta)
set "RAIZ_BAT=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$m = '#PS_' + 'START'; $c = Get-Content -LiteralPath '%~f0' -Raw -Encoding UTF8; Invoke-Expression $c.Substring($c.IndexOf($m))"
echo.
pause
exit /b %ERRORLEVEL%
 
#PS_START
# Domotica completa (inciso 2.4): escena "llegue a casa" con TODA la casa.
# La escena activa en el mismo instante cada actuador real de Home I/O: luces,
# persianas, calefactores, garaje y porton de todas las zonas (52 dispositivos,
# ver configuraciones\casa_dispositivos.json). Las ordenes comparten la red
# simulada (jitter +-5 ms): pasan Cola + 1 ordenes y el resto se pierde.
# Con Cola = 25 se activa la mitad de la casa; con Cola = 10 (base) solo 11.
# Al final se compara el estado pedido con el aplicado en cada dispositivo.
$raiz = $env:RAIZ_BAT.TrimEnd('\')
 
# Configuracion de la prueba
$Receptor = "homeio"                      # "prueba" para ensayar sin Home I/O
$Dispositivos = ""                        # vacio = toda la casa; o "luz_A,persiana_D,porton_O"
$Cola = 25                                # pasan Cola + 1 ordenes (51 o mas: no se pierde nada)
$PausaS = 10                              # para observar antes y despues (persianas y porton tardan)
 
$python = Join-Path $raiz ".venv\Scripts\python.exe"
$sdkConfig = Join-Path $raiz ".local\homeio.json"
 
if (-not (Test-Path $python)) {
    Write-Host "Falta el entorno .venv. Ejecutar 01_INSTALAR.bat." -ForegroundColor Red
    exit 1
}
 
if ($Receptor -eq "homeio" -and -not (Test-Path $sdkConfig)) {
    Write-Host "Falta configurar .local\homeio.json. Ver docs\HOME_IO.md." -ForegroundColor Red
    exit 1
}
 
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$carpetaBase = Join-Path $raiz "resultados\ejecuciones\casa-homeio-$timestamp"
 
Write-Host "Iniciando prueba REAL de domotica completa en Home I/O..." -ForegroundColor Cyan
Write-Host "Poner en modo External los dispositivos de la casa (luces, persianas, calefactores, garaje, porton)." -ForegroundColor Gray
 
$argumentos = @(
    (Join-Path $raiz "codigo\casa.py"),
    "--receptor", $Receptor,
    "--cola", $Cola,
    "--pausa-s", $PausaS,
    "--salida", $carpetaBase
)
if ($Dispositivos) { $argumentos += @("--dispositivos", $Dispositivos) }
if ($Receptor -eq "homeio") { $argumentos += @("--sdk-config", $sdkConfig) }
 
& $python @argumentos
$codigo = $LASTEXITCODE
 
$resumenFases = Join-Path $carpetaBase "resumen_fases.csv"
if (Test-Path $resumenFases) {
    Write-Host "`nResumen de la escena:" -ForegroundColor Green
    Import-Csv $resumenFases | Format-Table ordenes, recibidos, descartados, ordenes_aplicadas_homeio, latencia_maxima_ms, dispositivos_en_estado_pedido -AutoSize
    $estados = Join-Path $carpetaBase "estados_dispositivos.csv"
    $distintos = @(Import-Csv $estados | Where-Object { $_.coincide -ne "True" })
    if ($distintos.Count -gt 0) {
        Write-Host "Dispositivos que no se activaron (orden perdida):" -ForegroundColor Yellow
        $distintos | Format-Table dispositivo, pedido, aplicado -AutoSize
    }
}
 
if ($codigo -ne 0) {
    Write-Host "La prueba termino con error (codigo $codigo)." -ForegroundColor Red
}
Write-Host "`nPrueba finalizada. Resultados guardados en: $carpetaBase" -ForegroundColor Green
exit $codigo
 