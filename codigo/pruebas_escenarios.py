"""Pruebas de escenarios del trabajo, alineadas con las diapositivas.

  1. Base                  2 B a 1, 2, 4, 5 y 10 msg/s; coincide con la referencia.
  2. Matriz de diapositivas Bajo/Medio/Alto x 1, 2, 4, 5, 10 y 50 msg/s.
  3. Tamaño máximo         el máximo de MQTT y el máximo que cumple el plazo.
  4. Velocidad máxima      tasa máxima sin descarte con el mensaje mínimo.
  5. Velocidad vs tamaño   tasa máxima calculada (fórmula) y medida (simulación).
  6. Casa domótica         tráfico mixto realista compartiendo el mismo broker.

Uso:
    python codigo/pruebas_escenarios.py -v
    python codigo/pruebas_escenarios.py --informe [--salida CARPETA_NUEVA]

Requiere pruebas_limite.py en la misma carpeta (usa sus utilidades).
"""
import csv
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from calculos import tamanio_publish  # noqa: E402
from domotica import OrdenLuz, ReceptorPrueba  # noqa: E402
from pruebas_limite import MAX_REMAINING, TEMA, capacidad, correr  # noqa: E402
from simulacion import Configuracion, Mockup  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
KIB = 1024

# Valores de las diapositivas (1 KiB = 1024 bytes, como en docs/MODELO.md).
TAMANIOS_DIAPOS = (2, 512, 1 * KIB, 10 * KIB, 64 * KIB, 128 * KIB)
FRECUENCIAS_BASE = (1, 2, 4, 5)
FRECUENCIA_INTERMEDIA = 10
FRECUENCIA_ESTRES = 50
FRECUENCIAS_DIAPOS = FRECUENCIAS_BASE + (FRECUENCIA_INTERMEDIA, FRECUENCIA_ESTRES)
TAMANIOS_TABLA = (2, 128, 512, 1 * KIB, 2 * KIB, 10 * KIB, 64 * KIB, 128 * KIB)


# ---------------------------------------------------------------- utilidades
def latencia_sin_carga_s(payload, tema=TEMA, subida_bps=10_000_000,
                         bajada_bps=10_000_000, propagacion_s=0.040, broker_s=0.001):
    """Latencia de un mensaje solo en el sistema (sin colas y sin jitter)."""
    bits = 8 * tamanio_publish(payload, tema)
    return bits / subida_bps + bits / bajada_bps + 2 * propagacion_s + broker_s


def velocidad_maxima(payload, mensajes=3000, iteraciones=14, **kw):
    """Mayor frecuencia (msg/s) sin descarte, hallada por bisección en la simulación."""
    cap, _ = capacidad(payload, **{k: v for k, v in kw.items()
                                   if k in ('subida_bps', 'bajada_bps', 'broker_s')})
    bajo, alto = cap * 0.5, cap * 2
    for _ in range(iteraciones):
        medio = (bajo + alto) / 2
        r = correr(payload_bytes=payload, frecuencia=medio, mensajes=mensajes, **kw)
        if r['resumen']['descartados'] == 0:
            bajo = medio
        else:
            alto = medio
    return bajo


def tamanio_maximo_en_plazo(plazo_s=0.250, **kw):
    """Mayor payload (bytes) cuya latencia sin carga y sin jitter cumple el plazo."""
    bajo, alto = 0, MAX_REMAINING - 2 - len(TEMA.encode())
    if latencia_sin_carga_s(0, **kw) > plazo_s:
        return None
    while bajo < alto:
        medio = (bajo + alto + 1) // 2
        if latencia_sin_carga_s(medio, **kw) <= plazo_s:
            bajo = medio
        else:
            alto = medio - 1
    return bajo


def tamanio_de_cruce(subida_bps=10_000_000, broker_s=0.001):
    """Mayor payload para el que todavía manda el broker (más allá manda el enlace)."""
    p = 0
    while 8 * tamanio_publish(p + 1, TEMA) / subida_bps <= broker_s:
        p += 1
    return p


# ---------------------------------------------------- tráfico mixto (la casa)
@dataclass(frozen=True)
class Flujo:
    """Un tipo de tráfico: `cantidad` mensajes cada `intervalo_s` (0 = todos juntos)."""
    nombre: str
    tema: str
    cantidad: int
    intervalo_s: float
    payload_bytes: int | None = None   # None: orden de luz JSON (tamaño real del JSON)
    inicio_s: float = 0.0
    dispositivos: tuple = ()           # para órdenes: se reparten cíclicamente

    def contenido(self, k):
        if self.payload_bytes is not None:
            return None, self.payload_bytes
        n = len(self.dispositivos)
        payload = OrdenLuz(self.dispositivos[k % n], (k // n) % 2 == 0).codificar()
        return payload, len(payload)

    def estados_finales(self):
        estados = {}
        for k in range(self.cantidad):
            payload, _ = self.contenido(k)
            orden = OrdenLuz.decodificar(payload)
            estados[orden.dispositivo] = orden.estado
        return estados


class MockupMixto(Mockup):
    """Varios flujos con payload y ritmo propios que comparten subida, broker y bajada."""

    def __init__(self, flujos, receptor=None, **cfg):
        total = sum(f.cantidad for f in flujos)
        super().__init__(Configuracion(payload_bytes=2, mensajes=total, **cfg), receptor)
        self.flujos = flujos
        self.contador = 0

    def generar(self):
        for flujo in self.flujos:
            self.env.process(self.emitir(flujo))
        yield self.env.timeout(0)

    def emitir(self, flujo):
        yield self.env.timeout(flujo.inicio_s)
        for k in range(flujo.cantidad):
            identificador, self.contador = self.contador, self.contador + 1
            self.env.process(self.mensaje_de(identificador, flujo, k))
            if k + 1 < flujo.cantidad and flujo.intervalo_s > 0:
                yield self.env.timeout(flujo.intervalo_s)

    def mensaje_de(self, identificador, flujo, k):
        c = self.config
        payload, n = flujo.contenido(k)
        fila = {'id': identificador, 'flujo': flujo.nombre, 'payload_bytes': n,
                'paquete_mqtt_bytes': tamanio_publish(n, flujo.tema),
                'generacion_s': self.env.now, 'final_s': '', 'estado': 'en transito',
                'descarte_en': '', 'espera_subida_s': 0.0, 'espera_broker_s': 0.0,
                'espera_bajada_s': 0.0, 'latencia_ms': '', 'fuera_de_plazo': ''}
        self.registros.append(fila)
        self.evento(fila, 'generado')
        bits = fila['paquete_mqtt_bytes'] * 8
        if not (yield self.env.process(self.atender(fila, 'subida', bits / c.subida_bps))):
            return
        yield self.env.timeout(self.propagaciones[identificador][0])
        if not (yield self.env.process(self.atender(fila, 'broker', c.broker_s))):
            return
        if not (yield self.env.process(self.atender(fila, 'bajada', bits / c.bajada_bps))):
            return
        yield self.env.timeout(self.propagaciones[identificador][1])
        fila['final_s'] = self.env.now
        fila['estado'] = 'recibido en receptor provisional'
        fila['latencia_ms'] = 1000 * (self.env.now - fila['generacion_s'])
        fila['fuera_de_plazo'] = (self.env.now - fila['generacion_s']) > c.plazo_s
        self.evento(fila, 'recibido en receptor provisional')
        self.receptor.recibir(fila, payload)


DISPOSITIVOS_ESCENA = ('luces_sala', 'luces_cocina', 'luces_pasillo', 'luces_dormitorio',
                       'luces_bano', 'luces_garage', 'luces_jardin', 'luces_entrada')

# Casa de ~10 minutos. Las cantidades y tamaños son SUPUESTOS razonables, no mediciones.
CASA = (
    Flujo('ambiente', 'hogar/sensores/ambiente', 120, 5.0, payload_bytes=96),      # 12 sensores x 1/min
    Flujo('puertas_movimiento', 'hogar/sensores/eventos', 300, 2.0, payload_bytes=48, inicio_s=0.7),
    Flujo('energia', 'hogar/energia', 600, 1.0, payload_bytes=160, inicio_s=0.31),  # medidor, 1 Hz
    Flujo('luces', 'hogar/orden', 85, 7.0, inicio_s=1.1,
          dispositivos=('luces_zona_A', 'luces_zona_B', 'luces_zona_C')),
    Flujo('timbre_snapshot', 'hogar/camara/timbre', 10, 60.0, payload_bytes=10 * KIB, inicio_s=13.0),
    Flujo('escena_llegada', 'hogar/orden', 8, 0.0, inicio_s=300.5,                 # "llegué a casa"
          dispositivos=DISPOSITIVOS_ESCENA),
)


def correr_casa(flujos=CASA, **cfg):
    receptor = ReceptorPrueba()
    sim = MockupMixto(flujos, receptor, **cfg)
    return sim.ejecutar(), receptor


def resumen_por_flujo(resultado):
    filas = []
    for nombre in dict.fromkeys(m['flujo'] for m in resultado['mensajes']):
        ms = [m for m in resultado['mensajes'] if m['flujo'] == nombre]
        lat = [m['latencia_ms'] for m in ms if m['latencia_ms'] != '']
        filas.append({'flujo': nombre, 'mensajes': len(ms), 'payload_bytes': ms[0]['payload_bytes'],
                      'descartados': sum(m['estado'] == 'descartado' for m in ms),
                      'latencia_media_ms': sum(lat) / len(lat) if lat else None,
                      'latencia_maxima_ms': max(lat) if lat else None})
    return filas


# ------------------------------------------------------------------- pruebas
class PruebaBase(unittest.TestCase):
    def test_base_coincide_con_la_referencia_original(self):
        archivo = RAIZ / 'resultados' / 'referencia' / 'comparacion.csv'
        if not archivo.exists():
            self.skipTest('no está resultados/referencia/comparacion.csv')
        with archivo.open(encoding='utf-8') as f:
            ref = next(r for r in csv.DictReader(f) if r['escenario'] == 'base_2B_1msg')
        s = correr(payload_bytes=2, frecuencia=1, mensajes=100)['resumen']
        for clave in ('latencia_media_ms', 'jitter_desviacion_ms', 'latencia_maxima_ms',
                      'throughput_util_KiB_s', 'duracion_total_s'):
            with self.subTest(clave=clave):
                self.assertAlmostEqual(s[clave], float(ref[clave]), places=9)
        self.assertEqual((s['recibidos'], s['descartados']), (100, 0))

    def test_base_2_bytes_en_todas_las_frecuencias_de_la_diapositiva(self):
        medias = []
        for f in FRECUENCIAS_BASE + (FRECUENCIA_INTERMEDIA,):
            with self.subTest(frecuencia=f):
                s = correr(payload_bytes=2, frecuencia=f, mensajes=100)['resumen']
                self.assertEqual(s['descartados'], 0)
                self.assertEqual(s['tardios_entre_recibidos_pct'], 0)
                self.assertLess(s['latencia_maxima_ms'], 250)
                medias.append(s['latencia_media_ms'])
        # Bajo la capacidad la latencia no depende de la frecuencia.
        self.assertAlmostEqual(max(medias), min(medias), delta=1e-6)


class MatrizDiapositivas(unittest.TestCase):
    def test_cada_celda_cumple_la_teoria(self):
        for payload in TAMANIOS_DIAPOS:
            cap, _ = capacidad(payload)
            teorica_ms = 1000 * latencia_sin_carga_s(payload)
            for f in FRECUENCIAS_DIAPOS:
                with self.subTest(payload=payload, frecuencia=f):
                    r = correr(payload_bytes=payload, frecuencia=f, mensajes=100)
                    s = r['resumen']
                    self.assertEqual(s['generados'], s['recibidos'] + s['descartados'])
                    if f <= 0.9 * cap:
                        self.assertEqual(s['descartados'], 0)
                        for m in r['mensajes']:  # jitter: hasta ±5 ms por trayecto
                            self.assertAlmostEqual(m['latencia_ms'], teorica_ms, delta=10.001)
                    elif f >= 1.5 * cap:
                        self.assertGreater(s['descartados'], 0)

    def test_conclusiones_para_el_informe(self):
        # Bajo y medio (2 B a 10 KiB) aguantan hasta 50 msg/s sin perder nada.
        for payload in (2, 512, 1 * KIB, 10 * KIB):
            for f in FRECUENCIAS_DIAPOS:
                with self.subTest(payload=payload, frecuencia=f):
                    self.assertEqual(correr(payload_bytes=payload, frecuencia=f,
                                            mensajes=100)['resumen']['descartados'], 0)
        # 64 KiB: sin pérdida hasta 10 msg/s, se satura a 50.
        for f in FRECUENCIAS_BASE + (FRECUENCIA_INTERMEDIA,):
            self.assertEqual(correr(payload_bytes=64 * KIB, frecuencia=f,
                                    mensajes=100)['resumen']['descartados'], 0)
        self.assertGreater(correr(payload_bytes=64 * KIB, frecuencia=50,
                                  mensajes=100)['resumen']['descartados'], 0)
        # 128 KiB: sin pérdida hasta 5 msg/s; a 10 msg/s ya llega todo fuera de plazo;
        # a 50 msg/s se pierde la mayor parte.
        for f in FRECUENCIAS_BASE:
            self.assertEqual(correr(payload_bytes=128 * KIB, frecuencia=f,
                                    mensajes=100)['resumen']['descartados'], 0)
        s10 = correr(payload_bytes=128 * KIB, frecuencia=10, mensajes=100)['resumen']
        self.assertEqual(s10['tardios_entre_recibidos_pct'], 100)
        s50 = correr(payload_bytes=128 * KIB, frecuencia=50, mensajes=100)['resumen']
        self.assertGreater(s50['tasa_descarte_pct'], 50)

    def test_plazo_de_250_ms(self):
        for payload in (2, 512, 1 * KIB, 10 * KIB, 64 * KIB):
            s = correr(payload_bytes=payload, frecuencia=1, mensajes=100)['resumen']
            self.assertEqual(s['tardios_entre_recibidos_pct'], 0, payload)
        for f in FRECUENCIAS_DIAPOS:  # 128 KiB no cumple el plazo ni sin carga
            s = correr(payload_bytes=128 * KIB, frecuencia=f, mensajes=100)['resumen']
            self.assertEqual(s['tardios_entre_recibidos_pct'], 100, f)


class TamanioMaximo(unittest.TestCase):
    def test_maximo_permitido_por_mqtt(self):
        maximo = MAX_REMAINING - 2 - len(TEMA.encode())
        r = correr(payload_bytes=maximo, mensajes=1, jitter_por_trayecto_s=0)
        m = r['mensajes'][0]
        self.assertEqual(m['paquete_mqtt_bytes'], 1 + 4 + MAX_REMAINING)
        self.assertEqual(m['estado'], 'recibido en receptor provisional')
        self.assertAlmostEqual(m['latencia_ms'], 1000 * latencia_sin_carga_s(maximo), delta=0.01)
        self.assertGreater(m['latencia_ms'], 400_000)  # más de 6 minutos para un solo mensaje

    def test_maximo_que_cumple_el_plazo(self):
        p = tamanio_maximo_en_plazo()
        self.assertGreater(p, 64 * KIB)       # 64 KiB cumple
        self.assertLess(p, 128 * KIB)         # 128 KiB no cumple
        sin_jitter = dict(mensajes=1, jitter_por_trayecto_s=0)
        dentro = correr(payload_bytes=p, **sin_jitter)['resumen']
        fuera = correr(payload_bytes=p + 1, **sin_jitter)['resumen']
        self.assertEqual(dentro['tardios_entre_recibidos_pct'], 0)
        self.assertEqual(fuera['tardios_entre_recibidos_pct'], 100)

    def test_el_maximo_depende_del_plazo_y_del_enlace(self):
        base = tamanio_maximo_en_plazo()
        self.assertGreater(tamanio_maximo_en_plazo(plazo_s=0.500), base)
        self.assertGreater(tamanio_maximo_en_plazo(subida_bps=100_000_000,
                                                   bajada_bps=100_000_000), base)
        self.assertIsNone(tamanio_maximo_en_plazo(plazo_s=0.05))  # ni vacío cumple 50 ms


class VelocidadMaxima(unittest.TestCase):
    def test_velocidad_maxima_con_mensaje_minimo(self):
        cap, etapa = capacidad(2)
        self.assertEqual(etapa, 'broker')
        medida = velocidad_maxima(2, mensajes=5000)
        self.assertAlmostEqual(medida / cap, 1, delta=0.03)
        self.assertAlmostEqual(medida, 1000, delta=30)   # 1 ms por mensaje

    def test_sin_costo_de_broker_manda_el_enlace(self):
        cap, etapa = capacidad(2, broker_s=0)
        self.assertEqual(etapa, 'subida')
        self.assertAlmostEqual(cap, 10_000_000 / (8 * tamanio_publish(2, TEMA)), places=6)
        mensajes = 8000
        kw = dict(payload_bytes=2, mensajes=mensajes, broker_s=0, jitter_por_trayecto_s=0)
        ok = correr(frecuencia=cap * 0.9, **kw)
        mal = correr(frecuencia=cap * 2, **kw)
        self.assertEqual(ok['resumen']['descartados'], 0)
        self.assertGreater(mal['resumen']['descartados'], 0)

    def test_a_muy_alta_tasa_el_jitter_pierde_mensajes_bajo_la_capacidad(self):
        # Con ~66.000 msg/s, el jitter de ±5 ms desordena las llegadas y forma ráfagas
        # de más de 10 mensajes: se pierde algo aunque la carga sea el 90 % del enlace.
        cap, _ = capacidad(2, broker_s=0)
        kw = dict(payload_bytes=2, mensajes=8000, broker_s=0, frecuencia=cap * 0.9)
        sin = correr(jitter_por_trayecto_s=0, **kw)['resumen']
        con = correr(**kw)['resumen']
        self.assertEqual(sin['descartados'], 0)
        self.assertGreater(con['tasa_descarte_pct'], 0)
        self.assertLess(con['tasa_descarte_pct'], 5)
        # Con una cola mayor que las ráfagas, el problema desaparece.
        self.assertEqual(correr(cola_maxima=100, **kw)['resumen']['descartados'], 0)

    def test_mas_ancho_de_banda_no_ayuda_si_limita_el_broker(self):
        lento, _ = capacidad(2)
        rapido, etapa = capacidad(2, subida_bps=1_000_000_000, bajada_bps=1_000_000_000)
        self.assertEqual(etapa, 'broker')
        self.assertEqual(lento, rapido)

    def test_estres_de_las_diapositivas_a_50_msg_por_segundo(self):
        s = correr(payload_bytes=2, frecuencia=FRECUENCIA_ESTRES, mensajes=500)['resumen']
        self.assertEqual(s['descartados'], 0)   # 50 msg/s es solo el 5 % de lo que aguanta


class VelocidadSegunTamanio(unittest.TestCase):
    def test_tabla_formula_contra_simulacion(self):
        anterior = None
        for p in TAMANIOS_TABLA:
            teorica, _ = capacidad(p)
            medida = velocidad_maxima(p)
            with self.subTest(payload=p):
                self.assertAlmostEqual(medida / teorica, 1, delta=0.03)
            if anterior is not None:
                self.assertLessEqual(medida, anterior * 1.001)  # más grande nunca es más rápido
            anterior = medida

    def test_cruce_entre_broker_y_enlace(self):
        cruce = tamanio_de_cruce()
        self.assertAlmostEqual(cruce, 1234, delta=2)
        self.assertEqual(capacidad(cruce - 100)[1], 'broker')
        self.assertEqual(capacidad(cruce + 100)[1], 'subida')
        # Hasta el cruce la velocidad máxima es constante; después cae como 1/tamaño.
        self.assertEqual(capacidad(2)[0], capacidad(cruce - 100)[0])
        self.assertAlmostEqual(capacidad(20 * KIB)[0] / capacidad(40 * KIB)[0], 2, delta=0.01)

    def test_con_enlace_saturado_el_throughput_es_constante(self):
        # Velocidad máxima x tamaño del paquete = capacidad del enlace (10 Mbit/s).
        for p in (10 * KIB, 64 * KIB, 128 * KIB):
            with self.subTest(payload=p):
                bits = velocidad_maxima(p) * 8 * tamanio_publish(p, TEMA)
                self.assertAlmostEqual(bits / 10_000_000, 1, delta=0.03)


class CasaDomotica(unittest.TestCase):
    def test_trafico_realista_sin_perdidas_y_dentro_del_plazo(self):
        r, _ = correr_casa()
        s = r['resumen']
        self.assertEqual(s['generados'], sum(f.cantidad for f in CASA))
        self.assertEqual(s['descartados'], 0)
        self.assertEqual(s['tardios_entre_recibidos_pct'], 0)
        self.assertLess(s['latencia_maxima_ms'], 250)
        self.assertLess(s['generados'] / s['duracion_total_s'], 5)   # tráfico de casa: pocos msg/s
        self.assertEqual(max(s['cola_maxima_' + e] for e in ('subida', 'broker', 'bajada')) <= 10, True)

    def test_las_ordenes_dejan_los_dispositivos_en_el_estado_esperado(self):
        _, receptor = correr_casa()
        esperado = {}
        for flujo in CASA:
            if flujo.payload_bytes is None:
                esperado.update(flujo.estados_finales())
        self.assertEqual(receptor.estados, esperado)
        self.assertEqual(len(receptor.entregas), 85 + 8)

    def test_el_mensaje_mas_pesado_de_la_casa_es_la_foto_del_timbre(self):
        r, _ = correr_casa()
        por_flujo = {f['flujo']: f for f in resumen_por_flujo(r)}
        peor = max(por_flujo.values(), key=lambda f: f['latencia_media_ms'])
        self.assertEqual(peor['flujo'], 'timbre_snapshot')
        self.assertGreater(por_flujo['timbre_snapshot']['latencia_media_ms'],
                           por_flujo['luces']['latencia_media_ms'])

    def test_escena_simultanea_pierde_lo_que_excede_la_cola(self):
        # N órdenes en el mismo instante: 1 en servicio + cola_maxima en espera.
        for n, perdidos in ((1, 0), (11, 0), (12, 1), (20, 9)):
            with self.subTest(simultaneas=n):
                flujo = Flujo('escena', 'hogar/orden', n, 0.0,
                              dispositivos=tuple(f'luz_{i}' for i in range(n)))
                r, receptor = correr_casa((flujo,))
                self.assertEqual(r['resumen']['descartados'], perdidos)
                en_subida = [m for m in r['mensajes'] if m['descarte_en'] == 'subida']
                self.assertEqual(len(en_subida), perdidos)
                self.assertEqual(len(receptor.entregas), n - perdidos)

    def test_una_cola_mayor_absorbe_la_escena(self):
        flujo = Flujo('escena', 'hogar/orden', 50, 0.0,
                      dispositivos=tuple(f'luz_{i}' for i in range(50)))
        r, _ = correr_casa((flujo,), cola_maxima=60)
        self.assertEqual(r['resumen']['descartados'], 0)

    def test_cuantas_casas_aguanta_un_broker(self):
        r, _ = correr_casa()
        tasa_casa = r['resumen']['generados'] / 600       # msg/s promedio de una casa
        casas = capacidad(2)[0] / tasa_casa                # el broker manda: 1000 msg/s
        self.assertGreater(casas, 400)
        self.assertLess(casas, 700)


# ------------------------------------------------------------------- informe
def informe(salida=None):
    matriz = []
    for p in TAMANIOS_DIAPOS:
        cap, etapa = capacidad(p)
        for f in FRECUENCIAS_DIAPOS:
            s = correr(payload_bytes=p, frecuencia=f, mensajes=100)['resumen']
            matriz.append({'payload_bytes': p, 'frecuencia_msg_s': f,
                           'capacidad_teorica_msg_s': round(cap, 2), 'limita': etapa,
                           'descarte_pct': round(s['tasa_descarte_pct'], 1),
                           'latencia_media_ms': round(s['latencia_media_ms'], 1),
                           'latencia_maxima_ms': round(s['latencia_maxima_ms'], 1),
                           'jitter_ms': round(s['jitter_desviacion_ms'], 2),
                           'throughput_KiB_s': round(s['throughput_util_KiB_s'], 2),
                           'tardios_pct': round(s['tardios_entre_recibidos_pct'], 1)})
    tabla = []
    for p in TAMANIOS_TABLA:
        teo, etapa = capacidad(p)
        med = velocidad_maxima(p)
        tabla.append({'payload_bytes': p, 'paquete_mqtt_bytes': tamanio_publish(p, TEMA),
                      'limita': etapa, 'velocidad_max_teorica_msg_s': round(teo, 2),
                      'velocidad_max_medida_msg_s': round(med, 2),
                      'error_pct': round(100 * (med / teo - 1), 2)})
    casa, _ = correr_casa()
    flujos = resumen_por_flujo(casa)

    print('== Matriz de las diapositivas (100 mensajes por celda)')
    for fila in matriz:
        print('  {payload_bytes:>7} B {frecuencia_msg_s:>3} msg/s  cap {capacidad_teorica_msg_s:>8}  '
              'descarte {descarte_pct:>5}%  lat {latencia_media_ms:>7} ms  '
              'tardíos {tardios_pct:>5}%'.format(**fila))
    print('\n== Velocidad máxima según tamaño (fórmula vs simulación)')
    for fila in tabla:
        print('  {payload_bytes:>7} B  paquete {paquete_mqtt_bytes:>7} B  {limita:<7} '
              'teórica {velocidad_max_teorica_msg_s:>9} msg/s  medida {velocidad_max_medida_msg_s:>9} '
              'msg/s  ({error_pct:+}%)'.format(**fila))
    print(f'\n  El broker manda hasta payloads de {tamanio_de_cruce()} B; después manda el enlace.')
    print(f'  Tamaño máximo que cumple el plazo de 250 ms: {tamanio_maximo_en_plazo()} B '
          f'({tamanio_maximo_en_plazo() / KIB:.1f} KiB).')
    print(f'  Tamaño máximo de MQTT: {MAX_REMAINING - 2 - len(TEMA.encode())} B.')
    print('\n== Casa domótica (10 min)')
    for f in flujos:
        print('  {flujo:<20} {mensajes:>4} msgs  {payload_bytes:>6} B  perdidos {descartados}  '
              'lat media {latencia_media_ms:7.1f} ms  máx {latencia_maxima_ms:7.1f} ms'.format(**f))
    if salida:
        salida = Path(salida)
        salida.mkdir(parents=True, exist_ok=False)
        for nombre, filas in (('matriz_diapositivas', matriz),
                              ('velocidad_maxima_por_tamanio', tabla),
                              ('casa_domotica_por_flujo', flujos)):
            with (salida / (nombre + '.csv')).open('w', encoding='utf-8', newline='') as f:
                w = csv.DictWriter(f, fieldnames=filas[0].keys())
                w.writeheader()
                w.writerows(filas)
        print('\nCSV guardados en', salida)


if __name__ == '__main__':
    if '--informe' in sys.argv:
        argv = sys.argv[1:]
        destino = argv[argv.index('--salida') + 1] if '--salida' in argv else None
        informe(destino)
    else:
        unittest.main()
