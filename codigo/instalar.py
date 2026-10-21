"""Crea un entorno por PC; conserva como respaldo los entornos movidos o rotos."""
import argparse
import json
import os
import subprocess
import sys
import uuid
import venv
from pathlib import Path


RAIZ = Path(__file__).resolve().parents[1]


def preparar(raiz, interprete):
    entorno = raiz / '.venv'
    ejecutable = entorno / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    marcador = entorno / 'proyecto_mqtt.json'
    identidad = {'carpeta': str(raiz.resolve()), 'python_base': str(Path(interprete).resolve())}
    reutilizable = False
    if entorno.is_symlink():
        raise ValueError('No se modifica .venv porque es un enlace simbólico')
    if entorno.exists():
        if not (entorno / 'pyvenv.cfg').is_file():
            raise ValueError('.venv no parece un entorno generado; revisar manualmente sin borrar archivos')
        try:
            if json.loads(marcador.read_text(encoding='utf-8')) == identidad:
                comprobacion = subprocess.run(
                    [str(ejecutable), '-c', 'import sys, pip; print(sys.prefix)'],
                    capture_output=True, text=True, timeout=30, check=True)
                reutilizable = Path(comprobacion.stdout.strip()).resolve() == entorno.resolve()
        except (OSError, ValueError, subprocess.SubprocessError):
            reutilizable = False
        if not reutilizable:
            if Path(sys.prefix).resolve() == entorno.resolve():
                raise ValueError('Ejecutar el instalador con Python base, fuera de .venv')
            respaldo = raiz / ('.venv.respaldo-' + uuid.uuid4().hex)
            entorno.rename(respaldo)
            print('Entorno anterior conservado en', respaldo.name)
    if not reutilizable:
        venv.EnvBuilder(with_pip=True).create(entorno)
        marcador.write_text(json.dumps(identidad, indent=2), encoding='utf-8')
    return ejecutable


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    if sys.version_info < (3, 10):
        raise SystemExit('Se necesita Python 3.10 o superior')
    if sys.prefix != sys.base_prefix:
        raise SystemExit('Usar Python base, sin activar un entorno virtual')
    try:
        ejecutable = preparar(RAIZ, sys.executable)
        subprocess.run([str(ejecutable), '-m', 'pip', 'install', '--disable-pip-version-check',
                        '-r', str(RAIZ / 'codigo' / 'requirements.txt')], check=True)
        subprocess.run([str(ejecutable), '-c', 'import simpy; print("SimPy", simpy.__version__)'], check=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f'No se pudo instalar: {error}. Revisar Python, permisos y acceso a PyPI.') from error
    print('Instalación lista. Ejecutar 03_PROBAR.bat y 02_EJECUTAR.bat.')


if __name__ == '__main__':
    main()
