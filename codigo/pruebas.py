"""Suite unificada de pruebas del simulador MQTT, límites, integración y domótica."""
import unittest
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

from calculos import tamanio_publish  # noqa: E402
from casa import AdaptadorCasa, cargar_dispositivos, simular  # noqa: E402
from domotica import OrdenLuz, ReceptorPrueba  # noqa: E402
from experimentos_finales import medir  # noqa: E402
from homeio import AdaptadorHomeIO  # noqa: E402
import menu_pruebas  # noqa: E402
from pruebas_limite import CuelloDeBotella, ProtocoloLimite, SobrecargaExtrema  # noqa: E402, F401
from salidas import crear_destino  # noqa: E402
from simulacion import Configuracion, Mockup, guardar  # noqa: E402
from sincronizacion import reproducir  # noqa: E402


class Pruebas(unittest.TestCase):
    def test_mensaje_aislado(self):
        c = Configuracion(payload_bytes=1024, mensajes=1, jitter_por_trayecto_s=0)
        r = Mockup(c).ejecutar()
        esperado = 1000 * (2 * 8 * tamanio_publish(1024, c.tema) / 10_000_000 + 0.081)
        self.assertAlmostEqual(r['resumen']['latencia_media_ms'], esperado)

    def test_propagacion_no_bloquea_transmisor(self):
        c = Configuracion(payload_bytes=2, frecuencia=50, mensajes=10, jitter_por_trayecto_s=0)
        r = Mockup(c).ejecutar()
        self.assertTrue(all(m['espera_subida_s'] == 0 for m in r['mensajes']))
        self.assertEqual(r['resumen']['descartados'], 0)

    def test_descarte_y_conservacion(self):
        c = Configuracion(payload_bytes=131072, frecuencia=50, mensajes=100, cola_maxima=3)
        r = Mockup(c).ejecutar()
        s = r['resumen']
        self.assertGreater(s['descartados'], 0)
        self.assertEqual(s['generados'], s['recibidos'] + s['descartados'] + s['pendientes'])
        self.assertLessEqual(s['cola_maxima_subida'], 3)

    def test_entradas_invalidas(self):
        casos = [{'frecuencia': valor} for valor in (0, -1, float('nan'), float('inf'), True)]
        for campo in ('subida_bps', 'bajada_bps', 'propagacion_por_trayecto_s',
                      'jitter_por_trayecto_s', 'broker_s', 'plazo_s'):
            casos.extend({campo: valor} for valor in (float('nan'), float('inf'), -1))
        casos.extend([{'subida_bps': 0}, {'bajada_bps': 0},
                      {'mensajes': True}, {'mensajes': 0}, {'mensajes': 1.5},
                      {'payload_bytes': True}, {'payload_bytes': -1}, {'payload_bytes': 268435455},
                      {'cola_maxima': True}, {'cola_maxima': -1}, {'semilla': None},
                      {'jitter_por_trayecto_s': 0.1}, {'tema': ''}, {'tema': None}, {'tema': 'hogar/+'}])
        for cambios in casos:
            with self.subTest(cambios=cambios), self.assertRaises(ValueError):
                Mockup(replace(Configuracion(), **cambios))

    def test_cuellos_de_botella_independientes(self):
        for cambios, etapa in (({'broker_s': 0.1}, 'broker'), ({'bajada_bps': 1000}, 'bajada')):
            with self.subTest(etapa=etapa):
                resultado = Mockup(Configuracion(payload_bytes=100, frecuencia=50,
                    mensajes=50, cola_maxima=1, jitter_por_trayecto_s=0, **cambios)).ejecutar()
                descartes = [mensaje for mensaje in resultado['mensajes'] if mensaje['estado'] == 'descartado']
                self.assertTrue(descartes)
                self.assertTrue(all(mensaje['descarte_en'] == etapa for mensaje in descartes))
                self.assertTrue(all(mensaje['latencia_ms'] >= 0 for mensaje in resultado['mensajes']
                                    if mensaje['latencia_ms'] != ''))

    def test_no_sobrescribir_resultados(self):
        with tempfile.TemporaryDirectory(prefix='mqtt con espacios ') as temporal:
            destino = crear_destino(Path(temporal) / 'resultado')
            resultado = Mockup(Configuracion(mensajes=1)).ejecutar()
            guardar(resultado, destino / 'detalle')
            original = (destino / 'detalle' / 'resumen.json').read_bytes()
            with self.assertRaises(FileExistsError):
                guardar(resultado, destino / 'detalle')
            with self.assertRaises(FileExistsError):
                crear_destino(destino)
            self.assertEqual(original, (destino / 'detalle' / 'resumen.json').read_bytes())

    def test_cli_json_y_precedencia(self):
        with tempfile.TemporaryDirectory(prefix='mqtt con espacios ') as temporal:
            config = Path(temporal) / 'config.json'
            config.write_text(json.dumps({'payload_bytes': 64, 'frecuencia': 2,
                                         'mensajes': 3, 'semilla': 7}), encoding='utf-8')
            destino = Path(temporal) / 'salida'
            comando = [sys.executable, str(Path(__file__).with_name('simulacion.py')),
                       '--config', str(config), '--frecuencia', '4', '--sin-jitter', '--salida', str(destino)]
            proceso = subprocess.run(comando, capture_output=True, text=True)
            self.assertEqual(proceso.returncode, 0, proceso.stderr)
            resultado = json.loads((destino / 'detalle' / 'resumen.json').read_text(encoding='utf-8'))
            self.assertEqual(resultado['configuracion']['frecuencia'], 4)
            self.assertEqual(resultado['configuracion']['jitter_por_trayecto_s'], 0)
            self.assertEqual(resultado['resumen']['generados'], 3)
            repetido = subprocess.run(comando, capture_output=True, text=True)
            self.assertNotEqual(repetido.returncode, 0)
            invalido = subprocess.run(comando + ['--frecuencia', 'nan'], capture_output=True, text=True)
            self.assertNotEqual(invalido.returncode, 0)
            self.assertNotIn('Traceback', invalido.stderr)

    def test_demo_regresion_y_trazabilidad(self):
        raiz = Path(__file__).resolve().parents[1]
        referencia = json.loads((raiz / 'resultados' / 'referencia' / 'comparacion.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory(prefix='mqtt demo ') as temporal:
            destino = Path(temporal) / 'demo'
            proceso = subprocess.run([sys.executable, str(raiz / 'codigo' / 'demo.py'),
                                      '--salida', str(destino)], capture_output=True, text=True)
            self.assertEqual(proceso.returncode, 0, proceso.stderr)
            actual = json.loads((destino / 'comparacion.json').read_text(encoding='utf-8'))
            self.assertEqual(len(actual), len(referencia))
            for fila, esperada in zip(actual, referencia):
                for clave, valor in esperada.items():
                    with self.subTest(escenario=fila['escenario'], metrica=clave):
                        if isinstance(valor, float):
                            self.assertAlmostEqual(fila[clave], valor, places=8)
                        else:
                            self.assertEqual(fila[clave], valor)
            manifiesto = json.loads((destino / 'manifiesto.json').read_text(encoding='utf-8'))
            self.assertEqual(len(manifiesto['configuraciones']), 5)
            self.assertEqual(manifiesto['simpy'], '4.1.2')
            self.assertIn('codigo/simulacion.py', manifiesto['fuentes_sha256'])
            arbol = ET.parse(destino / 'comparacion.svg')
            textos = [elemento.text for elemento in arbol.iter('{http://www.w3.org/2000/svg}text')]
            for fila in actual:
                self.assertIn(fila['escenario'], textos)

    def test_orden_luz_utf8_y_estado_explicito(self):
        for estado in (True, False):
            orden = OrdenLuz('luz_habitación', estado)
            self.assertEqual(OrdenLuz.decodificar(orden.codificar()), orden)
            self.assertGreater(len(orden.codificar()), len(orden.codificar().decode('utf-8')))
        for contenido in (b'{"dispositivo":"luz","estado":1}', b'{}',
                          b'{"dispositivo":"luz","estado":true,"otro":1}', b'\xff'):
            with self.subTest(contenido=contenido), self.assertRaises(ValueError):
                OrdenLuz.decodificar(contenido)

    def test_cadena_domotica_y_bytes_reales(self):
        receptor = ReceptorPrueba()
        config = Configuracion(tipo_payload='orden_luz', payload_bytes=None, mensajes=4,
                               jitter_por_trayecto_s=0)
        resultado = Mockup(config, receptor=receptor).ejecutar()
        self.assertEqual([fila['estado'] for fila in receptor.entregas], [True, False, True, False])
        self.assertFalse(receptor.estados[config.dispositivo])
        total_bytes = 0
        for mensaje in resultado['mensajes']:
            cantidad = len(mensaje['payload_utf8'].encode('utf-8'))
            self.assertEqual(mensaje['payload_bytes'], cantidad)
            self.assertEqual(mensaje['paquete_mqtt_bytes'], tamanio_publish(cantidad, config.tema))
            esperado_ms = 1000 * (0.081 + 2 * 8 * mensaje['paquete_mqtt_bytes'] / config.subida_bps)
            self.assertAlmostEqual(mensaje['latencia_ms'], esperado_ms)
            total_bytes += cantidad
        self.assertAlmostEqual(resultado['resumen']['throughput_util_KiB_s'],
                               total_bytes / 1024 / resultado['resumen']['duracion_total_s'])

    def test_descartados_no_accionan_receptor(self):
        receptor = ReceptorPrueba()
        resultado = Mockup(Configuracion(tipo_payload='orden_luz', payload_bytes=None,
            mensajes=30, frecuencia=50, broker_s=0.1, cola_maxima=0), receptor=receptor).ejecutar()
        self.assertGreater(resultado['resumen']['descartados'], 0)
        recibidos = {fila['id'] for fila in resultado['mensajes'] if fila['latencia_ms'] != ''}
        self.assertEqual({fila['id'] for fila in receptor.entregas}, recibidos)

    def test_reproduccion_monotonica_sin_deriva(self):
        ahora = [12.0]
        aplicaciones = []
        def aplicar(orden):
            aplicaciones.append((ahora[0], orden.estado))
            ahora[0] += 0.02
        def dormir(segundos):
            ahora[0] += segundos
        receptor = ReceptorPrueba()
        Mockup(Configuracion(tipo_payload='orden_luz', payload_bytes=None, mensajes=4,
                            jitter_por_trayecto_s=0), receptor=receptor).ejecutar()
        registros = reproducir(receptor.entregas, SimpleNamespace(aplicar=aplicar),
                               reloj=lambda: ahora[0], dormir=dormir)
        for entrega, aplicacion, registro in zip(receptor.entregas, aplicaciones, registros):
            self.assertAlmostEqual(aplicacion[0] - 12, entrega['recepcion_virtual_s'])
            self.assertAlmostEqual(registro['duracion_llamada_real_ms'], 20)
            self.assertEqual(registro['resultado'], 'llamada_completada')

    def test_atraso_aborta_sin_rafaga(self):
        ahora = [0.0]
        receptor = ReceptorPrueba()
        registros = []
        entregas = [{'id': 0, 'recepcion_virtual_s': 1, 'payload_utf8': OrdenLuz('luz', True).codificar().decode()}]
        def dormir(segundos):
            ahora[0] += segundos + 0.2
        with self.assertRaises(RuntimeError):
            reproducir(entregas, receptor, tolerancia_s=0.1, reloj=lambda: ahora[0],
                       dormir=dormir, registrar=registros.append)
        self.assertEqual(receptor.estados, {})
        self.assertEqual(registros[0]['resultado'], 'abortado_por_atraso')

    def test_adaptador_sdk_con_doble(self):
        salida = SimpleNamespace(Value=False)
        escrituras = []
        llamadas = []
        def obtener(direccion, grupo):
            llamadas.append((direccion, grupo))
            return salida
        memoria = SimpleNamespace(GetBit=obtener, Update=lambda: escrituras.append(salida.Value),
                                  Dispose=lambda: llamadas.append('Dispose'))
        adaptador = AdaptadorHomeIO(memoria, 'Output de prueba', {'luz': 0})
        for estado in (True, True, False):
            adaptador.aplicar(OrdenLuz('luz', estado))
        self.assertEqual(escrituras, [True, True, False])
        self.assertEqual(llamadas, [(0, 'Output de prueba')])
        with self.assertRaises(ValueError):
            adaptador.aplicar(OrdenLuz('otro', True))
        adaptador.cerrar()
        self.assertEqual(llamadas[-1], 'Dispose')

    def test_error_aplicacion_registrado(self):
        registros = []
        def fallar(orden):
            raise RuntimeError('SDK de prueba indisponible')
        entregas = [{'id': 0, 'recepcion_virtual_s': 0,
                     'payload_utf8': OrdenLuz('luz', True).codificar().decode()}]
        with self.assertRaises(RuntimeError):
            reproducir(entregas, SimpleNamespace(aplicar=fallar), reloj=lambda: 0, registrar=registros.append)
        self.assertEqual(registros[0]['resultado'], 'error_aplicacion')
        self.assertIn('SDK de prueba', registros[0]['error'])

    def test_sdk_sin_salida_identificada_no_se_considera_disponible(self):
        salida = SimpleNamespace(Value=False, Name='', Address=0)
        memoria = SimpleNamespace(GetBit=lambda direccion, grupo: salida, Update=lambda: None,
                                  Dispose=lambda: None)
        adaptador = AdaptadorHomeIO(memoria, 'Output de prueba', {'luz': 0})
        with self.assertRaises(ValueError):
            adaptador.verificar_salidas()
        self.assertFalse(salida.Value)
        salida.Name = 'A - Lights'
        self.assertEqual(adaptador.verificar_salidas(), {'luz': {'direccion': 0, 'nombre_sdk': 'A - Lights'}})

    def test_cli_integracion_y_fallo_sdk_sin_simular_exito(self):
        with tempfile.TemporaryDirectory(prefix='mqtt integracion ') as temporal:
            destino = Path(temporal) / 'virtual'
            comando = [sys.executable, str(Path(__file__).with_name('integracion.py')),
                       '--mensajes', '2', '--salida', str(destino)]
            proceso = subprocess.run(comando, capture_output=True, text=True)
            self.assertEqual(proceso.returncode, 0, proceso.stderr)
            sesion = json.loads((destino / 'integracion.json').read_text(encoding='utf-8'))
            self.assertEqual(sesion['estado'], 'solo_simulacion_virtual')
            self.assertEqual(sesion['llamadas_completadas'], 0)
            fallo = Path(temporal) / 'sin-sdk'
            comando = comando[:-2] + ['--salida', str(fallo), '--receptor', 'homeio',
                                     '--reloj', 'real', '--sdk-config', str(Path(temporal) / 'ausente.json')]
            proceso = subprocess.run(comando, capture_output=True, text=True)
            self.assertNotEqual(proceso.returncode, 0)
            sesion = json.loads((fallo / 'integracion.json').read_text(encoding='utf-8'))
            self.assertEqual(sesion['estado'], 'fallida')
            self.assertEqual(sesion['llamadas_completadas'], 0)


class PruebasCasa(unittest.TestCase):
    def test_cargar_dispositivos_52_actuadores(self):
        simples, pares = cargar_dispositivos()
        self.assertEqual(len(simples) + len(pares), 52)
        self.assertFalse(set(simples) & set(pares))
        self.assertIn('luz_A', simples)
        self.assertIn('persiana_A1', pares)

    def test_rafaga_escena_pasan_cola_mas_uno(self):
        simples, pares = cargar_dispositivos()
        dispositivos = (*simples, *pares)
        for cola, esperado in ((10, 11), (25, 26), (51, 52)):
            with self.subTest(cola=cola):
                resultado, entregas = simular('escena', dispositivos, semilla=14, cola=cola)
                resumen = resultado['resumen']
                self.assertEqual(resumen['generados'], 52)
                self.assertEqual(resumen['recibidos'], esperado)
                self.assertEqual(len(entregas), esperado)
                self.assertEqual(resumen['descartados'], 52 - esperado)
                descartes = [m for m in resultado['mensajes'] if m['estado'] == 'descartado']
                self.assertTrue(all(m['descarte_en'] == 'subida' for m in descartes))

    def test_adaptador_casa_simples_y_pares(self):
        bits = {}
        actualizaciones = []
        def obtener(direccion, grupo):
            bits.setdefault(direccion, SimpleNamespace(Value=False, Name=f'Out {direccion}'))
            return bits[direccion]
        memoria = SimpleNamespace(GetBit=obtener, Update=lambda: actualizaciones.append(
            {d: b.Value for d, b in bits.items()}))
        adaptador = AdaptadorCasa(memoria, 'Output', {'luz_A': 0}, {'persiana_A1': (1, 2)})
        adaptador.aplicar(OrdenLuz('luz_A', True))
        self.assertTrue(bits[0].Value)
        adaptador.aplicar(OrdenLuz('persiana_A1', True))
        self.assertTrue(bits[1].Value)
        self.assertFalse(bits[2].Value)
        adaptador.aplicar(OrdenLuz('persiana_A1', False))
        self.assertFalse(bits[1].Value)
        self.assertTrue(bits[2].Value)
        adaptador.detener()
        self.assertFalse(bits[1].Value)
        self.assertFalse(bits[2].Value)
        with self.assertRaises(ValueError):
            adaptador.aplicar(OrdenLuz('inexistente', True))

    def test_orden_persiana_payload_declarado(self):
        receptor = ReceptorPrueba()
        config = Configuracion(tipo_payload='orden_persiana', dispositivo='persianas_zona_A',
                               payload_bytes=65_536, frecuencia=10, mensajes=4,
                               cola_maxima=0, jitter_por_trayecto_s=0)
        resultado = Mockup(config, receptor=receptor).ejecutar()
        self.assertEqual(resultado['resumen']['recibidos'], 4)
        self.assertEqual([e['estado'] for e in receptor.entregas], [True, False, True, False])
        for m in resultado['mensajes']:
            self.assertEqual(m['payload_bytes'], 65_536)
            self.assertEqual(m['paquete_mqtt_bytes'], tamanio_publish(65_536, config.tema))
            self.assertEqual(json.loads(m['payload_utf8'])['dispositivo'], 'persianas_zona_A')


class PruebasHerramientas(unittest.TestCase):
    def test_experimentos_medir_metricas(self):
        resultado = Mockup(Configuracion(payload_bytes=1024, frecuencia=10, mensajes=20,
                                         jitter_por_trayecto_s=0)).ejecutar()
        m = medir(resultado['mensajes'])
        self.assertEqual(m['generados'], 20)
        self.assertEqual(m['recibidos'], 20)
        self.assertEqual(m['descartados'], 0)
        self.assertEqual(m['descarte_pct'], 0)
        self.assertAlmostEqual(m['latencia_media_ms'], m['p95_ms'])
        self.assertAlmostEqual(m['jitter_ms'], 0)
        self.assertGreater(m['throughput_KiB_s'], 0)

    def test_menu_pruebas_catalogo_y_seleccion(self):
        pruebas = menu_pruebas.catalogo()
        self.assertEqual(len(pruebas), 19)
        self.assertEqual(menu_pruebas.analizar_seleccion('todas', len(pruebas)),
                         list(range(1, len(pruebas) + 1)))
        self.assertEqual(menu_pruebas.analizar_seleccion('3, 1, 7', len(pruebas)), [3, 1, 7])
        for mala in ('', '0', '99', 'a,b'):
            with self.subTest(entrada=mala), self.assertRaises(ValueError):
                menu_pruebas.analizar_seleccion(mala, len(pruebas))


if __name__ == '__main__':
    unittest.main()
