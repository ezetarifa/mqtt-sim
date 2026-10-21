"""Prueba de instalación local con entornos reales, sin descargar dependencias."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from instalar import preparar


class PruebasInstalacion(unittest.TestCase):
    def test_crear_reutilizar_mover_y_reparar(self):
        with tempfile.TemporaryDirectory(prefix='mqtt portable ') as temporal:
            contenedor = Path(temporal).resolve()
            original = contenedor / 'PC A con espacios'
            movida = contenedor / 'PC B con espacios'
            original.mkdir()
            (original / 'trabajo.txt').write_text('Conservar trabajo del grupo', encoding='utf-8')
            ejecutable = preparar(original, sys.executable)
            marcador = original / '.venv' / 'proyecto_mqtt.json'
            fecha = marcador.stat().st_mtime_ns
            self.assertEqual(preparar(original, sys.executable), ejecutable)
            self.assertEqual(marcador.stat().st_mtime_ns, fecha)
            self.assertFalse(list(original.glob('.venv.respaldo-*')))
            self.assertTrue(original.resolve().is_relative_to(contenedor))
            self.assertTrue(movida.resolve().is_relative_to(contenedor))
            original.rename(movida)
            nuevo_python = preparar(movida, sys.executable)
            self.assertEqual(len(list(movida.glob('.venv.respaldo-*'))), 1)
            self.assertEqual((movida / 'trabajo.txt').read_text(encoding='utf-8'), 'Conservar trabajo del grupo')
            proceso = subprocess.run([str(nuevo_python), '-c', 'import sys, pip; print(sys.prefix)'],
                                     capture_output=True, text=True, check=True)
            self.assertEqual(Path(proceso.stdout.strip()).resolve(), (movida / '.venv').resolve())
            nuevo_python.rename(nuevo_python.with_suffix('.roto'))
            reparado = preparar(movida, sys.executable)
            self.assertTrue(reparado.is_file())
            self.assertEqual(len(list(movida.glob('.venv.respaldo-*'))), 2)
            identidad = json.loads((movida / '.venv' / 'proyecto_mqtt.json').read_text(encoding='utf-8'))
            self.assertEqual(identidad['carpeta'], str(movida.resolve()))

    def test_no_modificar_carpeta_ajena(self):
        with tempfile.TemporaryDirectory(prefix='mqtt ajeno ') as temporal:
            raiz = Path(temporal)
            (raiz / '.venv').mkdir()
            archivo = raiz / '.venv' / 'trabajo.txt'
            archivo.write_text('No borrar', encoding='utf-8')
            with self.assertRaises(ValueError):
                preparar(raiz, sys.executable)
            self.assertEqual(archivo.read_text(encoding='utf-8'), 'No borrar')


if __name__ == '__main__':
    unittest.main()
