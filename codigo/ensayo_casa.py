"""Ensayo en Home I/O con capturas y lectura independiente de los sensores."""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path.cwd() / 'codigo'))
from casa import AdaptadorCasa, cargar_dispositivos
from homeio import cargar_homeio

CONFIG = Path('.local/homeio.json')


def sensores():
    with urlopen('http://127.0.0.1:9797/poll', timeout=3) as respuesta:
        pares = (line.split(maxsplit=1) for line in respuesta.read().decode().splitlines())
        return {k: v for k, v in pares if k.startswith(('rso/', 'gts/'))}


def observar():
    sdk, _ = cargar_homeio(CONFIG)
    try:
        from EngineIO import MemoryType
        lectura = sdk.memoria.GetFloat(141, MemoryType.Memory)
        sdk.memoria.Update()
        if not str(lectura.Name or '').strip():
            raise RuntimeError('El SDK no identifica el dato de potencia instantánea')
        potencia = float(lectura.Value)
    finally:
        sdk.cerrar()
    return {'instante_local': datetime.now().astimezone().isoformat(),
            'potencia_W': potencia, 'posiciones': sensores()}


def reponer():
    sdk, _ = cargar_homeio(CONFIG)
    try:
        lista, pares = cargar_dispositivos()
        casa = AdaptadorCasa(sdk.memoria, sdk.tipo_salida, lista, pares)
        for salida in casa.simples.values():
            salida.Value = False
        for abrir, cerrar in casa.pares.values():
            abrir.Value = False
            cerrar.Value = True
        sdk.memoria.Update()
        limite = time.monotonic() + 22
        while True:
            pos = sensores()
            cerradas = all(float(v) <= 0.01 for k, v in pos.items() if k.startswith('rso/'))
            porton = pos.get('gts/entrance_gate/closed') == 'true'
            garaje = pos.get('gts/garage_door/closed') == 'true'
            if cerradas and porton and garaje:
                break
            if time.monotonic() >= limite:
                raise RuntimeError(f'No se pudo volver al estado inicial: {pos}')
            time.sleep(0.5)
    finally:
        if 'casa' in locals():
            casa.detener()
        sdk.cerrar()


def fase(cola, raiz):
    carpeta = raiz / f'casa-cola-{cola}'
    video = carpeta.with_suffix('.mp4')
    reponer()
    time.sleep(0.5)
    antes = observar()
    with carpeta.with_suffix('.ffmpeg.log').open('w', encoding='utf-8') as log:
        captura = subprocess.Popen(
            ['ffmpeg', '-hide_banner', '-loglevel', 'warning', '-nostdin', '-f', 'gdigrab',
             '-draw_mouse', '0', '-framerate', '15', '-i', 'title=Home I/O', '-t', '39',
             '-an', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264', '-preset',
             'ultrafast', '-pix_fmt', 'yuv420p', str(video)],
            stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            time.sleep(2)
            comando = [sys.executable, 'codigo/casa.py', '--receptor', 'homeio', '--sdk-config',
                       str(CONFIG), '--cola', str(cola), '--pausa-s', '16', '--salida', str(carpeta)]
            with carpeta.with_suffix('.log').open('w', encoding='utf-8') as prueba:
                subprocess.run(comando, stdout=prueba, stderr=subprocess.STDOUT,
                               env={**os.environ, 'PYTHONUTF8':'1'}, check=True)
            time.sleep(0.5)
            despues = observar()
            (carpeta / 'sensores_observados.json').write_text(
                json.dumps({'antes': antes, 'despues': despues}, indent=2, ensure_ascii=False),
                encoding='utf-8')
        finally:
            captura.wait(timeout=35)
    if captura.returncode != 0:
        raise RuntimeError(f'No se completó la grabación de la fase {cola}')
    with (carpeta / 'resumen_fases.csv').open(encoding='utf-8') as fp:
        resultado = next(csv.DictReader(fp))
    print(cola, resultado['recibidos'], resultado['ordenes_aplicadas_homeio'],
          antes['potencia_W'], despues['potencia_W'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('salida', type=Path)
    args = parser.parse_args()
    try:
        for cola in (10, 25, 51):
            fase(cola, args.salida)
    finally:
        reponer()

