"""Pruebas de límite del modelo MQTT (no del hardware de la PC).

Llevan al extremo:
  1. El protocolo: Remaining Length, tamaño máximo de PUBLISH, límites del tema.
  2. El cuello de botella: se calcula la capacidad teórica (broker o enlace) y se
     comprueba que el descarte aparece justo donde la teoría lo predice.
  3. El comportamiento bajo sobrecarga: ráfagas, cola 0, enlaces asimétricos,
     jitter máximo, invariantes de conservación y determinismo.

Uso:
    python codigo/pruebas_limite.py -v        # pruebas
    python codigo/pruebas_limite.py --barrido # tabla frecuencia vs descarte
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from calculos import bytes_remaining_length, tamanio_publish  # noqa: E402
from simulacion import Configuracion, Mockup  # noqa: E402

TEMA = 'hogar/orden'
MAX_REMAINING = 268_435_455  # límite de MQTT 3.1.1


def correr(**kw):
    return Mockup(Configuracion(**kw)).ejecutar()


def capacidad(payload, subida_bps=10_000_000, bajada_bps=10_000_000,
              broker_s=0.001, tema=TEMA):
    """Mensajes/s máximos sostenibles y qué etapa limita."""
    bits = 8 * tamanio_publish(payload, tema)
    etapas = {'subida': subida_bps / bits, 'broker': 1 / broker_s if broker_s else float('inf'),
              'bajada': bajada_bps / bits}
    etapa = min(etapas, key=etapas.get)
    return etapas[etapa], etapa


class ProtocoloLimite(unittest.TestCase):
    def test_fronteras_remaining_length(self):
        casos = [(0, 1), (127, 1), (128, 2), (16_383, 2), (16_384, 3),
                 (2_097_151, 3), (2_097_152, 4), (MAX_REMAINING, 4)]
        for valor, esperado in casos:
            with self.subTest(valor=valor):
                self.assertEqual(bytes_remaining_length(valor), esperado)
        for invalido in (-1, MAX_REMAINING + 1):
            with self.subTest(invalido=invalido), self.assertRaises(ValueError):
                bytes_remaining_length(invalido)

    def test_tamanio_publish_en_cada_frontera(self):
        t = len(TEMA.encode())
        for restante, bytes_rl in [(127, 1), (128, 2), (16_384, 3), (2_097_152, 4)]:
            with self.subTest(restante=restante):
                payload = restante - 2 - t
                self.assertEqual(tamanio_publish(payload, TEMA), 1 + bytes_rl + restante)

    def test_payload_maximo_y_uno_mas(self):
        maximo = MAX_REMAINING - 2 - len(TEMA.encode())
        self.assertEqual(tamanio_publish(maximo, TEMA), 1 + 4 + MAX_REMAINING)
        with self.assertRaises(ValueError):
            tamanio_publish(maximo + 1, TEMA)
        with self.assertRaises(ValueError):
            Configuracion(payload_bytes=maximo + 1).validar()

    def test_limites_del_tema(self):
        self.assertGreater(tamanio_publish(0, 'a' * 65_535), 65_535)
        for malo in ('a' * 65_536, '', 'hogar/+', 'hogar/#', 'a\0b', 'ñ' * 32_768):
            with self.subTest(tema=malo[:12]), self.assertRaises(ValueError):
                tamanio_publish(0, malo)
        # Se cuentan bytes UTF-8, no caracteres: 32767 'ñ' = 65534 bytes, válido.
        self.assertGreater(tamanio_publish(0, 'ñ' * 32_767), 65_534)

    def test_payload_gigante_latencia_exacta(self):
        maximo = MAX_REMAINING - 2 - len(TEMA.encode())
        r = correr(payload_bytes=maximo, mensajes=1, jitter_por_trayecto_s=0,
                   plazo_s=10)
        s = r['resumen']
        tx_ms = 1000 * 8 * (1 + 4 + MAX_REMAINING) / 10_000_000
        esperado = 2 * tx_ms + 2 * 40 + 1
        self.assertAlmostEqual(s['latencia_media_ms'], esperado, delta=0.01)
        self.assertEqual(s['tardios_entre_recibidos_pct'], 100)


class CuelloDeBotella(unittest.TestCase):
    def _descarte(self, factor, **kw):
        payload = kw.get('payload_bytes', 2)
        cap, etapa = capacidad(payload, kw.get('subida_bps', 10_000_000),
                               kw.get('bajada_bps', 10_000_000),
                               kw.get('broker_s', 0.001))
        s = correr(frecuencia=cap * factor, **kw)['resumen']
        return cap, etapa, s

    def test_mensaje_chico_limita_el_broker(self):
        cap, etapa, _ = self._descarte(1, payload_bytes=2, mensajes=10)
        self.assertEqual(etapa, 'broker')
        self.assertAlmostEqual(cap, 1000, places=6)

    def test_mensaje_grande_limita_el_enlace(self):
        cap, etapa, _ = self._descarte(1, payload_bytes=131_072, mensajes=10)
        self.assertIn(etapa, ('subida', 'bajada'))
        self.assertLess(cap, 10)

    def test_por_debajo_de_la_capacidad_no_hay_descarte(self):
        for payload, mensajes in ((2, 3000), (131_072, 300)):
            with self.subTest(payload=payload):
                _, _, s = self._descarte(0.8, payload_bytes=payload, mensajes=mensajes)
                self.assertEqual(s['descartados'], 0)

    def test_al_doble_de_la_capacidad_descarta_la_mitad(self):
        # Con servicio determinista el descarte en régimen es 1 - cap/f.
        for payload, mensajes in ((2, 6000), (131_072, 600)):
            with self.subTest(payload=payload):
                _, _, s = self._descarte(2, payload_bytes=payload, mensajes=mensajes)
                self.assertAlmostEqual(s['tasa_descarte_pct'], 50, delta=3)

    def test_throughput_no_supera_el_enlace(self):
        cap, _ = capacidad(131_072)
        limite_kib = (10_000_000 / 8 / 1024) * 131_072 / tamanio_publish(131_072, TEMA)
        s = correr(payload_bytes=131_072, frecuencia=cap * 5, mensajes=400)['resumen']
        self.assertLessEqual(s['throughput_util_KiB_s'], limite_kib * 1.001)

    def test_codo_de_saturacion_salto_de_latencia(self):
        # Bufferbloat: al pasar de 0,9x a 1,1x la capacidad se llena la cola.
        def media(payload, mensajes, factor):
            cap, _ = capacidad(payload)
            return correr(payload_bytes=payload, frecuencia=cap * factor,
                          mensajes=mensajes)['resumen']['latencia_media_ms']
        antes, despues = media(131_072, 400, 0.9), media(131_072, 400, 1.1)
        self.assertGreater(despues, 3 * antes)          # ~295 ms -> ~1150 ms
        self.assertGreater(despues, 1000)
        self.assertLess(despues, 1400)
        # Con mensajes chicos el mismo codo agrega apenas ~10 ms.
        chico = media(2, 4000, 1.1) - media(2, 4000, 0.9)
        self.assertGreater(chico, 0)
        self.assertLess(chico, 20)

    def test_la_espera_en_cola_esta_acotada_por_el_buffer(self):
        # Latencia maxima <= latencia sin carga + cola x tiempo de servicio + jitter.
        payload = 131_072
        servicio = 8 * tamanio_publish(payload, TEMA) / 10_000_000
        sin_carga = 2 * servicio + 2 * 0.040 + 0.001
        cap, _ = capacidad(payload)
        for cola in (0, 5, 10):
            with self.subTest(cola=cola):
                s = correr(payload_bytes=payload, frecuencia=2 * cap, mensajes=600,
                           cola_maxima=cola)['resumen']
                tope_ms = 1000 * (sin_carga + cola * servicio + 0.010)
                piso_ms = 1000 * (sin_carga + cola * servicio) - 15
                self.assertLessEqual(s['latencia_maxima_ms'], tope_ms + 1)
                self.assertGreaterEqual(s['latencia_maxima_ms'], piso_ms)  # la cota se alcanza

    def test_enlace_asimetrico_descarta_en_la_bajada(self):
        r = correr(payload_bytes=1024, frecuencia=300, mensajes=1500,
                   bajada_bps=1_000_000)
        causas = [m['descarte_en'] for m in r['mensajes'] if m['estado'] == 'descartado']
        self.assertGreater(len(causas), 0)
        self.assertGreater(causas.count('bajada') / len(causas), 0.9)


class SobrecargaExtrema(unittest.TestCase):
    def _invariantes(self, r, cola):
        s = r['resumen']
        self.assertEqual(s['generados'], s['recibidos'] + s['descartados'])
        self.assertEqual(s['pendientes'], 0)
        for etapa in ('subida', 'broker', 'bajada'):
            self.assertLessEqual(s['cola_maxima_' + etapa], cola)
        for m in r['mensajes']:
            if m['estado'] != 'descartado':
                self.assertGreater(m['latencia_ms'], 0)

    def test_rafaga_instantanea(self):
        r = correr(payload_bytes=2, frecuencia=1_000_000, mensajes=1000)
        self._invariantes(r, 10)
        self.assertGreater(r['resumen']['descartados'], 0)
        self.assertGreaterEqual(r['resumen']['recibidos'], 1)

    def test_cola_cero_solo_admite_servicio_inmediato(self):
        r = correr(payload_bytes=2, frecuencia=3000, mensajes=3000, cola_maxima=0)
        self._invariantes(r, 0)
        self.assertGreater(r['resumen']['descartados'], 0)
        self.assertGreater(r['resumen']['recibidos'], 0)

    def test_cola_enorme_no_descarta_pero_la_latencia_crece(self):
        r = correr(payload_bytes=2, frecuencia=1500, mensajes=3000, cola_maxima=100_000)
        s = r['resumen']
        self.assertEqual(s['descartados'], 0)
        lat = [m['latencia_ms'] for m in r['mensajes']]
        self.assertGreater(lat[-1], 10 * lat[0])  # bufferbloat

    def test_jitter_igual_a_la_propagacion(self):
        r = correr(payload_bytes=2, mensajes=500, jitter_por_trayecto_s=0.040)
        self._invariantes(r, 10)
        self.assertEqual(r['resumen']['descartados'], 0)

    def test_plazo_cero_marca_todo_como_tardio(self):
        s = correr(payload_bytes=2, mensajes=50, plazo_s=0)['resumen']
        self.assertEqual(s['tardios_entre_recibidos_pct'], 100)

    def test_determinismo_y_semilla(self):
        a = correr(payload_bytes=1024, frecuencia=50, mensajes=300, semilla=1)
        b = correr(payload_bytes=1024, frecuencia=50, mensajes=300, semilla=1)
        c = correr(payload_bytes=1024, frecuencia=50, mensajes=300, semilla=2)
        self.assertEqual(a['mensajes'], b['mensajes'])
        self.assertNotEqual(a['resumen']['latencia_media_ms'],
                            c['resumen']['latencia_media_ms'])

    def test_parametros_fuera_de_rango_se_rechazan(self):
        malos = [dict(frecuencia=float('inf')), dict(frecuencia=float('nan')),
                 dict(frecuencia=0), dict(mensajes=0), dict(cola_maxima=-1),
                 dict(subida_bps=0), dict(broker_s=-1), dict(plazo_s=-0.1),
                 dict(jitter_por_trayecto_s=0.05), dict(payload_bytes=-1),
                 dict(frecuencia=True), dict(mensajes=1.5)]
        for kw in malos:
            with self.subTest(**kw), self.assertRaises(ValueError):
                Configuracion(**kw).validar()


def barrido():
    print(f'{"payload":>8} {"f (msg/s)":>10} {"x cap":>6} {"descarte %":>11} '
          f'{"lat media ms":>13} {"tardíos %":>10}  limita')
    for payload, mensajes in ((2, 4000), (1024, 2000), (131_072, 400)):
        cap, etapa = capacidad(payload)
        for factor in (0.5, 0.9, 1.0, 1.1, 1.5, 2, 5, 20):
            s = correr(payload_bytes=payload, frecuencia=cap * factor,
                       mensajes=mensajes)['resumen']
            tard = s['tardios_entre_recibidos_pct']
            print(f'{payload:>8} {cap * factor:>10.1f} {factor:>6} '
                  f'{s["tasa_descarte_pct"]:>11.1f} '
                  f'{s["latencia_media_ms"] or 0:>13.1f} '
                  f'{tard if tard is not None else 0:>10.1f}  {etapa}')
        print()


if __name__ == '__main__':
    if '--barrido' in sys.argv:
        barrido()
    else:
        unittest.main()
