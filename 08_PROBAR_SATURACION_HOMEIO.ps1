$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$sdkConfig = Join-Path $PSScriptRoot ".local\homeio.json"

if (-not (Test-Path $python)) {
    Write-Host "Falta el entorno .venv. Ejecutar 01_INSTALAR.bat." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $sdkConfig)) {
    Write-Host "Falta configurar .local\homeio.json." -ForegroundColor Red
    exit 1
}

$escalones = @(
    @{ Hz = 1;     Nombre = "01_base_1Hz" },
    @{ Hz = 5;     Nombre = "02_normal_5Hz" },
    @{ Hz = 10;    Nombre = "03_medio_10Hz" },
    @{ Hz = 25;    Nombre = "04_alto_25Hz" },
    @{ Hz = 50;    Nombre = "05_limite_50Hz" },
    @{ Hz = 100;   Nombre = "06_sobrecarga_100Hz" },
    @{ Hz = 200;   Nombre = "07_200Hz" },
    @{ Hz = 300;   Nombre = "08_300Hz" },
    @{ Hz = 500;   Nombre = "09_500Hz" },
    @{ Hz = 750;   Nombre = "10_750Hz" },
    @{ Hz = 1000;  Nombre = "11_1kHz" },
    @{ Hz = 1500;  Nombre = "12_1500Hz" },
    @{ Hz = 2000;  Nombre = "13_2kHz" },
    @{ Hz = 5000;  Nombre = "14_5kHz" },
    @{ Hz = 10000; Nombre = "15_10kHz" }
)

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$carpetaBase = Join-Path $PSScriptRoot "resultados\ejecuciones\saturacion-homeio-$timestamp"
New-Item -ItemType Directory -Force -Path $carpetaBase | Out-Null

Write-Host "Iniciando barrido REAL de saturacion en Home I/O..." -ForegroundColor Cyan

foreach ($paso in $escalones) {
    $hz = $paso.Hz
    $mensajes = $hz * 10
    $salida = Join-Path $carpetaBase $paso.Nombre

    Write-Host "`n--- $($paso.Nombre): $hz msg/s, $mensajes mensajes ---" -ForegroundColor Yellow

    & $python (Join-Path $PSScriptRoot "codigo\integracion.py") `
        --config (Join-Path $PSScriptRoot "configuraciones\luz.json") `
        --receptor homeio `
        --reloj real `
        --sdk-config $sdkConfig `
        --frecuencia $hz `
        --mensajes $mensajes `
        --tolerancia-atraso-ms 2000 `
        --cola 0 `
        --sin-jitter `
        --salida $salida

    if ($LASTEXITCODE -ne 0) {
        Write-Host "Saturacion o error en $($paso.Nombre). Abortando barrido." -ForegroundColor Red
        break
    }

    $integracion = Get-Content (Join-Path $salida "integracion.json") -Raw | ConvertFrom-Json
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

    Write-Host ("Corte acumulado: {0:N2}% (descartados {1}, abortos {2}, generados {3})" -f
        $porcentaje, $resumen.descartados, $abortos, $generados) -ForegroundColor Cyan

    if ($porcentaje -ge 50) {
        Write-Host "Se alcanzo o supero el 50% de perdidas/abortos. Fin del barrido." -ForegroundColor Red
        break
    }

    Start-Sleep -Seconds 3
}

Write-Host "`nBarrido finalizado. Resultados guardados en: $carpetaBase" -ForegroundColor Green
