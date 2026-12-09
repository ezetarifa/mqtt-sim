@echo off
setlocal
title 07 - Prueba de Saturacion por Payload en Home I/O
set "RAIZ_BAT=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$m = '#PS_' + 'START'; $c = Get-Content -LiteralPath '%~f0' -Raw -Encoding UTF8; Invoke-Expression $c.Substring($c.IndexOf($m))"
echo.
pause
exit /b %ERRORLEVEL%

#PS_START
$raiz = $env:RAIZ_BAT.TrimEnd('\')
$python = Join-Path $raiz ".venv\Scripts\python.exe"
$sdkConfig = Join-Path $raiz ".local\homeio.json"
$configBaseRuta = Join-Path $raiz "configuraciones\luz.json"

if (-not (Test-Path $python)) {
    Write-Host "Falta el entorno .venv. Ejecutar 01_INSTALAR.bat." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $sdkConfig)) {
    Write-Host "Falta configurar .local\homeio.json." -ForegroundColor Red
    exit 1
}

# Dispositivo objetivo en Zona A (Living / Sala de estar).
# Si integracion.py solo reconoce luces, cambiar a "luces_zona_A".
$dispositivoObjetivo = "persianas_zona_A"

# Parametros fijos del barrido por tamano
$frecuenciaFija = 10   # msg/s (sobre 10 Mbps, el enlace satura cerca de 128 KiB)
$mensajesPorPaso = 50  # 5 segundos de reproduccion por escalon

$escalones = @(
    @{ Bytes = 2;       Clase = "Base";  Nombre = "01_minimo_2B" },
    @{ Bytes = 64;      Clase = "Bajo";  Nombre = "02_bajo_64B" },
    @{ Bytes = 512;     Clase = "Bajo";  Nombre = "03_bajo_512B" },
    @{ Bytes = 1024;    Clase = "Medio"; Nombre = "04_medio_1KiB" },
    @{ Bytes = 10240;   Clase = "Medio"; Nombre = "05_medio_10KiB" },
    @{ Bytes = 65536;   Clase = "Alto";  Nombre = "06_alto_64KiB" },
    @{ Bytes = 131072;  Clase = "Alto";  Nombre = "07_limite_128KiB" },
    @{ Bytes = 196608;  Clase = "Alto";  Nombre = "08_sobrecarga_192KiB" },
    @{ Bytes = 262144;  Clase = "Alto";  Nombre = "09_critico_256KiB" },
    @{ Bytes = 524288;  Clase = "Alto";  Nombre = "10_extremo_512KiB" },
    @{ Bytes = 1048576; Clase = "Alto";  Nombre = "11_colapso_1MiB" }
)

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$carpetaBase = Join-Path $raiz "resultados\ejecuciones\saturacion-payload-homeio-$timestamp"
New-Item -ItemType Directory -Force -Path $carpetaBase | Out-Null

Write-Host "Iniciando barrido REAL por TAMANO DE PAYLOAD en Home I/O..." -ForegroundColor Cyan
Write-Host "Zona: A (Living) | Dispositivo: $dispositivoObjetivo | Frecuencia: $frecuenciaFija msg/s" -ForegroundColor Gray

foreach ($paso in $escalones) {
    $bytes = $paso.Bytes
    $salida = Join-Path $carpetaBase $paso.Nombre

    Write-Host "`n--- $($paso.Nombre) [$($paso.Clase)]: $bytes Bytes @ $frecuenciaFija msg/s ---" -ForegroundColor Yellow

    & $python (Join-Path $raiz "codigo\integracion.py") `
        --config $configBaseRuta `
        --receptor homeio `
        --reloj real `
        --sdk-config $sdkConfig `
        --payload $bytes `
        --tipo-payload sintetico `
        --dispositivo $dispositivoObjetivo `
        --frecuencia $frecuenciaFija `
        --mensajes $mensajesPorPaso `
        --tolerancia-atraso-ms 2000 `
        --cola 0 `
        --sin-jitter `
        --salida $salida

    if ($LASTEXITCODE -ne 0) {
        Write-Host "Saturacion o error en $($paso.Nombre). Abortando barrido." -ForegroundColor Red
        break
    }

    $detalle = Get-Content (Join-Path $salida "detalle\resumen.json") -Raw | ConvertFrom-Json
    $resumen = $detalle.resumen

    $abortos = 0
    $archivoAplicaciones = Join-Path $salida "aplicaciones_reales.jsonl"
    if (Test-Path $archivoAplicaciones) {
        $abortos = (Get-Content $archivoAplicaciones |
            Where-Object { $_ } |
            ForEach-Object { $_ | ConvertFrom-Json } |
            Where-Object { $_.resultado -eq "abortado_por_atraso" }).Count
        if ($null -eq $abortos) { $abortos = 0 }
    }

    $generados = [int]$resumen.generados
    $perdidas = [int]$resumen.descartados + [int]$abortos
    $porcentaje = if ($generados -gt 0) { 100 * $perdidas / $generados } else { 0 }

    Write-Host ("Rechazo acumulado: {0:N2}% (descartados {1}, abortos {2}, generados {3} | latencia media: {4:N1} ms)" -f
        $porcentaje, $resumen.descartados, $abortos, $generados, $resumen.latencia_media_ms) -ForegroundColor Cyan

    if ($porcentaje -gt 50) {
        Write-Host "Se supero el 50% de rechazo en $($paso.Nombre) ($bytes Bytes). Fin del barrido." -ForegroundColor Red
        break
    }

    Start-Sleep -Seconds 3
}

Write-Host "`nBarrido finalizado. Resultados guardados en: $carpetaBase" -ForegroundColor Green