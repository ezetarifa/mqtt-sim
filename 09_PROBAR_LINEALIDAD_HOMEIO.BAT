@echo off
setlocal
title 09 - Prueba de Linealidad Peso-Frecuencia en Home I/O
set "RAIZ_BAT=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$m = '#PS_' + 'START'; $c = Get-Content -LiteralPath '%~f0' -Raw -Encoding UTF8; Invoke-Expression $c.Substring($c.IndexOf($m))"
echo.
pause
exit /b %ERRORLEVEL%

#PS_START
# Linealidad peso-frecuencia (inciso 2.3), visible en Home I/O.
# Para cada tamano se calcula la frecuencia maxima teorica con 100 % de entrega:
#   f = min(1 / broker, C / (8 * paquete MQTT))
# y se reproducen dos fases en Home I/O:
#   - "100%":       f * 0.999 -> llegan y se aplican todas las ordenes
#   - "sobrecarga": f * 1.5   -> aparecen descartes (~1 de cada 3)
# Cola 1 y sin jitter: el corte coincide con la teoria aun con pocos mensajes.
# (Con cola 0 se perderia 1 de cada 2 ordenes, alineado con encender/apagar.)
$raiz = $env:RAIZ_BAT.TrimEnd('\')

# Configuracion de la prueba
$Receptor = "homeio"            # "prueba" para ensayar sin Home I/O
$Dispositivo = "luces_zona_A"
$DuracionPorFase = 6            # segundos de reproduccion por fase
$FactorSobrecarga = 1.5         # evitar 2, 4, ... (perdidas alineadas)
$PausaEntreFases = 3            # segundos

$python = Join-Path $raiz ".venv\Scripts\python.exe"
$sdkConfig = Join-Path $raiz ".local\homeio.json"

if (-not (Test-Path $python)) {
    Write-Host "Falta el entorno .venv. Ejecutar 01_INSTALAR.bat." -ForegroundColor Red
    exit 1
}

if ($Receptor -eq "homeio" -and -not (Test-Path $sdkConfig)) {
    Write-Host "Falta configurar .local\homeio.json." -ForegroundColor Red
    exit 1
}

# Parametros de red (deben coincidir con configuraciones/base.json)
$enlaceBps = 10000000
$brokerS = 0.001
$tema = "hogar/orden"

$escalones = @(
    @{ Bytes = 65536;   Nombre = "01_64KiB" },
    @{ Bytes = 131072;  Nombre = "02_128KiB" },
    @{ Bytes = 262144;  Nombre = "03_256KiB" },
    @{ Bytes = 524288;  Nombre = "04_512KiB" },
    @{ Bytes = 1048576; Nombre = "05_1MiB" }
)

function Get-PaqueteMqtt([int]$payload) {
    # PUBLISH QoS 0: 1 byte fijo + Remaining Length + 2 + tema + payload
    $restante = 2 + [System.Text.Encoding]::UTF8.GetByteCount($tema) + $payload
    $bytesRL = 1
    $valor = $restante
    while ($valor -ge 128) { $valor = [math]::Floor($valor / 128); $bytesRL++ }
    return 1 + $bytesRL + $restante
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$carpetaBase = Join-Path $raiz "resultados\ejecuciones\linealidad-homeio-$timestamp"
New-Item -ItemType Directory -Force -Path $carpetaBase | Out-Null

Write-Host "Iniciando prueba REAL de linealidad peso-frecuencia en Home I/O..." -ForegroundColor Cyan
Write-Host "Receptor: $Receptor | Dispositivo: $Dispositivo | cola 1, sin jitter, enlaces 10 Mbit/s, broker 1 ms" -ForegroundColor Gray

$filas = @()
$huboError = $false

foreach ($paso in $escalones) {
    $bytes = $paso.Bytes
    $paquete = Get-PaqueteMqtt $bytes
    $capEnlace = $enlaceBps / (8 * $paquete)
    $capBroker = 1 / $brokerS
    $fTeorica = [math]::Min($capEnlace, $capBroker)
    $limita = if ($capEnlace -lt $capBroker) { "enlace" } else { "broker" }

    $fases = @(@{ Fase = "100%"; Hz = $fTeorica * 0.999 })
    if ($FactorSobrecarga -gt 1) { $fases += @{ Fase = "sobrecarga"; Hz = $fTeorica * $FactorSobrecarga } }

    foreach ($fase in $fases) {
        $hz = $fase.Hz
        $mensajes = [int][math]::Max(6, [math]::Ceiling($hz * $DuracionPorFase))
        $nombreFase = if ($fase.Fase -eq "100%") { "100pct" } else { "sobrecarga" }
        $salida = Join-Path $carpetaBase "$($paso.Nombre)_$nombreFase"

        Write-Host ("`n--- {0} {1}: {2} B (paquete {3} B), {4:N3} msg/s, {5} mensajes, limita {6} ---" -f
            $paso.Nombre, $fase.Fase, $bytes, $paquete, $hz, $mensajes, $limita) -ForegroundColor Yellow

        $argumentos = @(
            (Join-Path $raiz "codigo\integracion.py"),
            "--config", (Join-Path $raiz "configuraciones\luz.json"),
            "--receptor", $Receptor,
            "--reloj", "real",
            "--tipo-payload", "orden_persiana",
            "--dispositivo", $Dispositivo,
            "--payload", $bytes,
            "--frecuencia", $hz.ToString([System.Globalization.CultureInfo]::InvariantCulture),
            "--mensajes", $mensajes,
            "--tolerancia-atraso-ms", 500,
            "--cola", 1,
            "--sin-jitter",
            "--salida", $salida
        )
        if ($Receptor -eq "homeio") { $argumentos += @("--sdk-config", $sdkConfig) }

        & $python @argumentos | Out-Null
        $codigo = $LASTEXITCODE

        # Se leen los resultados SIEMPRE, aunque la sesion haya terminado con error,
        # para contar abortos y llamadas completadas (en el 08 se cortaba antes).
        $resumenRuta = Join-Path $salida "detalle\resumen.json"
        if (-not (Test-Path $resumenRuta)) {
            Write-Host "No se generaron resultados en $($paso.Nombre). Abortando." -ForegroundColor Red
            $huboError = $true
            break
        }
        $resumen = (Get-Content $resumenRuta -Raw | ConvertFrom-Json).resumen
        $integracion = Get-Content (Join-Path $salida "integracion.json") -Raw | ConvertFrom-Json

        $abortos = 0
        $archivoAplicaciones = Join-Path $salida "aplicaciones_reales.jsonl"
        if (Test-Path $archivoAplicaciones) {
            $abortos = @(Get-Content $archivoAplicaciones |
                Where-Object { $_ } |
                ForEach-Object { $_ | ConvertFrom-Json } |
                Where-Object { $_.resultado -eq "abortado_por_atraso" }).Count
        }

        $generados = [int]$resumen.generados
        $recibidos = [int]$resumen.recibidos
        $aplicadas = [int]$integracion.llamadas_completadas
        $entrega = if ($generados -gt 0) { 100 * $recibidos / $generados } else { 0 }
        $enHomeIO = if ($generados -gt 0) { 100 * $aplicadas / $generados } else { 0 }

        $filas += [pscustomobject]@{
            tamanio_bytes       = $bytes
            paquete_mqtt_bytes  = $paquete
            fase                = $fase.Fase
            limita              = $limita
            f_teorica_msg_s     = [math]::Round($fTeorica, 3)
            frecuencia_msg_s    = [math]::Round($hz, 3)
            generados           = $generados
            recibidos           = $recibidos
            descartados         = [int]$resumen.descartados
            aplicadas_homeio    = $aplicadas
            abortos             = $abortos
            entrega_pct         = [math]::Round($entrega, 1)
            aplicadas_pct       = [math]::Round($enHomeIO, 1)
            latencia_media_ms   = [math]::Round([double]$resumen.latencia_media_ms, 1)
            estado_sesion       = $integracion.estado
        }

        Write-Host ("Entrega: {0:N1}% ({1}/{2}) | aplicadas en Home I/O: {3} | abortos: {4} | latencia media: {5:N1} ms | sesion: {6}" -f
            $entrega, $recibidos, $generados, $aplicadas, $abortos, $resumen.latencia_media_ms, $integracion.estado) -ForegroundColor Cyan

        if ($fase.Fase -eq "100%" -and $recibidos -ne $generados) {
            Write-Host "ATENCION: a la frecuencia maxima no llegaron todos los mensajes." -ForegroundColor Red
        }
        if ($codigo -ne 0) {
            Write-Host "La sesion termino con error ($($integracion.error)). Fin de la prueba." -ForegroundColor Red
            $huboError = $true
            break
        }

        Start-Sleep -Seconds $PausaEntreFases
    }
    if ($huboError) { break }
}

if ($filas.Count -gt 0) {
    $filas | Export-Csv -Path (Join-Path $carpetaBase "resumen_linealidad.csv") -NoTypeInformation -Encoding UTF8
    Write-Host "`nResumen (linealidad peso-frecuencia):" -ForegroundColor Green
    $filas | Format-Table tamanio_bytes, fase, frecuencia_msg_s, generados, recibidos, aplicadas_homeio, abortos, entrega_pct, latencia_media_ms -AutoSize
}

Write-Host "`nPrueba finalizada. Resultados guardados en: $carpetaBase" -ForegroundColor Green
if ($huboError) { exit 1 }
