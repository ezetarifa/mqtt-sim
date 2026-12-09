# 08 - Saturacion por frecuencia en Home I/O (inciso 2.1)
#
# Barrido de frecuencia con ordenes de luz reales (luces_zona_A, 44/45 B de
# payload, 59/60 B de paquete MQTT). Cada escalon dura ~10 s de reproduccion.
#
# Correcciones respecto de la version anterior:
#  1. Los resultados se leen SIEMPRE, aunque integracion.py termine con error
#     (antes se cortaba con "break" sin contar abortos).
#  2. Perdidas = generados - ordenes aplicadas en Home I/O. Incluye descartes de
#     la red simulada y ordenes no aplicadas porque la reproduccion se aborto
#     por atraso (al abortar se cancelan esa orden y todas las siguientes).
#  3. Configuracion base (cola 10, jitter +-5 ms) en lugar de cola 0 sin jitter:
#     con servicio determinista las perdidas quedaban alineadas con el patron
#     encender/apagar (a 1000 msg/s llegaban solo "apagar" y a 1500 solo
#     "encender"), y la luz no reflejaba lo que pasaba.
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$sdkConfig = Join-Path $PSScriptRoot ".local\homeio.json"
 
# "prueba" para ensayar sin Home I/O (mismo flujo y tiempos, receptor Python)
$receptor = "homeio"
$segundosPorEscalon = 10
$colaMaxima = 10
 
if (-not (Test-Path $python)) {
    Write-Host "Falta el entorno .venv. Ejecutar 01_INSTALAR.bat." -ForegroundColor Red
    exit 1
}
 
if ($receptor -eq "homeio" -and -not (Test-Path $sdkConfig)) {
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
Write-Host "Receptor: $receptor | cola $colaMaxima, jitter +-5 ms, $segundosPorEscalon s por escalon" -ForegroundColor Gray
 
$filas = @()
 
foreach ($paso in $escalones) {
    $hz = $paso.Hz
    $mensajes = [int][math]::Max(20, $hz * $segundosPorEscalon)
    $salida = Join-Path $carpetaBase $paso.Nombre
 
    Write-Host "`n--- $($paso.Nombre): $hz msg/s, $mensajes mensajes ---" -ForegroundColor Yellow
 
    $argumentos = @(
        (Join-Path $PSScriptRoot "codigo\integracion.py"),
        "--config", (Join-Path $PSScriptRoot "configuraciones\luz.json"),
        "--receptor", $receptor,
        "--reloj", "real",
        "--frecuencia", $hz,
        "--mensajes", $mensajes,
        "--tolerancia-atraso-ms", 2000,
        "--cola", $colaMaxima,
        "--salida", $salida
    )
    if ($receptor -eq "homeio") { $argumentos += @("--sdk-config", $sdkConfig) }
 
    & $python @argumentos | Out-Null
    $codigo = $LASTEXITCODE
 
    # Leer resultados aunque la sesion haya terminado con error.
    $resumenRuta = Join-Path $salida "detalle\resumen.json"
    $integracionRuta = Join-Path $salida "integracion.json"
    if (-not (Test-Path $resumenRuta) -or -not (Test-Path $integracionRuta)) {
        Write-Host "No se generaron resultados en $($paso.Nombre) (codigo $codigo). Fin del barrido." -ForegroundColor Red
        break
    }
    $resumen = (Get-Content $resumenRuta -Raw | ConvertFrom-Json).resumen
    $integracion = Get-Content $integracionRuta -Raw | ConvertFrom-Json
 
    $abortos = 0
    $atrasoMax = 0
    $archivoAplicaciones = Join-Path $salida "aplicaciones_reales.jsonl"
    if (Test-Path $archivoAplicaciones) {
        $aplicaciones = @(Get-Content $archivoAplicaciones | Where-Object { $_ } | ForEach-Object { $_ | ConvertFrom-Json })
        $abortos = @($aplicaciones | Where-Object { $_.resultado -eq "abortado_por_atraso" }).Count
        if ($aplicaciones.Count -gt 0) {
            $atrasoMax = ($aplicaciones | Measure-Object -Property atraso_inicio_ms -Maximum).Maximum
        }
    }
 
    $generados = [int]$resumen.generados
    $recibidos = [int]$resumen.recibidos
    $descartados = [int]$resumen.descartados
    $aplicadas = [int]$integracion.llamadas_completadas
    $noAplicadas = $recibidos - $aplicadas
    $perdidas = $generados - $aplicadas
    $porcentaje = if ($generados -gt 0) { 100 * $perdidas / $generados } else { 0 }
 
    $filas += [pscustomobject]@{
        frecuencia_msg_s     = $hz
        generados            = $generados
        recibidos            = $recibidos
        descartados_red      = $descartados
        aplicadas_homeio     = $aplicadas
        no_aplicadas_atraso  = $noAplicadas
        abortos              = $abortos
        perdidas_pct         = [math]::Round($porcentaje, 2)
        latencia_media_ms    = [math]::Round([double]$resumen.latencia_media_ms, 2)
        jitter_ms            = [math]::Round([double]$resumen.jitter_desviacion_ms, 2)
        throughput_KiB_s     = [math]::Round([double]$resumen.throughput_util_KiB_s, 4)
        atraso_max_real_ms   = [math]::Round([double]$atrasoMax, 1)
        estado_sesion        = $integracion.estado
    }
 
    Write-Host ("Perdidas: {0:N2}% | descartados en red {1}, no aplicadas por atraso {2}, aplicadas en Home I/O {3} de {4} | latencia media {5:N1} ms | sesion: {6}" -f
        $porcentaje, $descartados, $noAplicadas, $aplicadas, $generados, $resumen.latencia_media_ms, $integracion.estado) -ForegroundColor Cyan
    if ($codigo -ne 0 -and $integracion.error) {
        Write-Host "Motivo: $($integracion.error)" -ForegroundColor DarkYellow
    }
 
    if ($porcentaje -ge 50) {
        Write-Host "Se alcanzo o supero el 50% de perdidas. Fin del barrido." -ForegroundColor Red
        break
    }
 
    Start-Sleep -Seconds 3
}
 
if ($filas.Count -gt 0) {
    $filas | Export-Csv -Path (Join-Path $carpetaBase "resumen_saturacion.csv") -NoTypeInformation -Encoding UTF8
    Write-Host "`nResumen (saturacion por frecuencia):" -ForegroundColor Green
    $filas | Format-Table frecuencia_msg_s, generados, recibidos, descartados_red, aplicadas_homeio, no_aplicadas_atraso, perdidas_pct, latencia_media_ms -AutoSize
}
 
Write-Host "`nBarrido finalizado. Resultados guardados en: $carpetaBase" -ForegroundColor Green
 