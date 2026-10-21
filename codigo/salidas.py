"""Salidas aisladas y trazabilidad; las fechas de archivo usan reloj real UTC."""
import hashlib
import json
import platform
import sys
import uuid
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import simpy


RAIZ = Path(__file__).resolve().parents[1]


def crear_destino(salida=None, prefijo='demo'):
    if salida is None:
        nombre = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        salida = RAIZ / 'resultados' / 'ejecuciones' / f'{prefijo}-{nombre}-{uuid.uuid4().hex[:8]}'
    destino = Path(salida).resolve()
    destino.mkdir(parents=True, exist_ok=False)
    return destino


def guardar_manifiesto(destino, tipo, configuraciones):
    fuentes = sorted((RAIZ / 'codigo').glob('*.py')) + sorted((RAIZ / 'codigo').glob('requirements*.txt'))
    manifiesto = {
        'modelo': ('fifo-qos0-orden-luz-v1' if any(config.get('tipo_payload') == 'orden_luz'
                   for config in configuraciones) else 'fifo-qos0-v1'), 'tipo': tipo,
        'creacion_utc_reloj_real': datetime.now(timezone.utc).isoformat(),
        'reloj_metricas': 'virtual SimPy, segundos desde la primera generación hasta drenar',
        'python': platform.python_version(), 'simpy': simpy.__version__,
        'plataforma': sys.platform, 'configuraciones': configuraciones,
        'fuentes_sha256': {archivo.relative_to(RAIZ).as_posix(): hashlib.sha256(
            archivo.read_bytes()).hexdigest() for archivo in fuentes},
        'supuestos': 'QoS 0; sin TCP/TLS ni pérdidas de red; descarte sólo por buffer lleno',
    }
    (destino / 'manifiesto.json').write_text(
        json.dumps(manifiesto, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def graficar_comparacion(destino):
    destino = Path(destino)
    filas = json.loads((destino / 'comparacion.json').read_text(encoding='utf-8'))
    paneles = [('latencia_media_ms', 'Latencia media (ms)'),
               ('jitter_desviacion_ms', 'Jitter: desviación poblacional (ms)'),
               ('throughput_util_KiB_s', 'Throughput útil (KiB/s)'),
               ('tasa_descarte_pct', 'Descarte por buffer (%)')]
    partes = ['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="850" viewBox="0 0 1100 850">',
              '<title>Comparación de escenarios simulados</title>',
              '<rect width="1100" height="850" fill="white"/>',
              '<g font-family="sans-serif" fill="#172b4d">',
              '<text x="30" y="30" font-size="22">Simulación MQTT · comparación de escenarios</text>',
              '<text x="30" y="55" font-size="14">Fuente: comparacion.json de esta ejecución. Cada panel tiene su propia escala.</text>']
    for indice, (campo, titulo) in enumerate(paneles):
        origen_x = 30 + (indice % 2) * 550
        origen_y = 90 + (indice // 2) * 370
        escala = max((fila[campo] or 0 for fila in filas), default=0) or 1
        partes.append(f'<text x="{origen_x}" y="{origen_y}" font-size="17">{titulo}</text>')
        for numero, fila in enumerate(filas):
            altura = origen_y + 42 + numero * 57
            valor = fila[campo]
            ancho = 370 * (valor or 0) / escala
            etiqueta = escape(fila['escenario'])
            texto = 'sin recibidos' if valor is None else f'{valor:.3f}'
            partes.extend([
                f'<text x="{origen_x}" y="{altura}" font-size="13">{etiqueta}</text>',
                f'<rect x="{origen_x}" y="{altura + 6}" width="{ancho:.3f}" height="17" fill="#2369a8"/>',
                f'<text x="{origen_x + ancho + 6:.3f}" y="{altura + 20}" font-size="12">{texto}</text>'])
    partes.append('</g></svg>')
    (destino / 'comparacion.svg').write_text('\n'.join(partes), encoding='utf-8')
