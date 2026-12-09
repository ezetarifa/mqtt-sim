"""Frecuencia máxima con 100 % de entrega según el tamaño del mensaje (inciso 2.3).

Linealidad peso-frecuencia: el intervalo mínimo entre mensajes es
max(broker_s, 8·S/C), con S el tamaño del PUBLISH y C la capacidad del enlace.
Mientras limita el broker la frecuencia es constante (1/broker_s); cuando
limita el enlace el intervalo crece linealmente con S y la frecuencia cae como
C/(8·S), es decir f·S constante (la carga MQTT se mantiene en C/8).

Para cada tamaño de payload se busca, por bisección sobre la simulación SimPy,
la mayor frecuencia de envío (msg/s) con la que no se descarta ningún mensaje
(recibidos = generados). El resultado se compara con la capacidad teórica
min(broker, subida, bajada) calculada con el tamaño real del PUBLISH MQTT.

Condiciones por defecto (configuración base de docs/MODELO.md):
  enlaces 10 Mbit/s, propagación 40 ms ± 5 ms, broker 1 ms, cola 10,
  2000 mensajes por corrida, semilla 14, tema hogar/orden, QoS 0.
Con una corrida finita el buffer puede absorber un pequeño exceso sobre la
capacidad; por eso se informan la frecuencia simulada y la teórica. La
frecuencia sostenible indefinidamente es la teórica.

Uso:
    python codigo/pruebas_frecuencia_maxima.py -v          # pruebas
    python codigo/pruebas_frecuencia_maxima.py --tabla     # tabla CSV/JSON
    python codigo/pruebas_frecuencia_maxima.py --tabla --cola 0 --sin-jitter --mensajes 5000
"""
import argparse
import csv
import json
import sys
import unittest
from dataclasses import asdict, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from calculos import tamanio_publish  # noqa: E402
from simulacion import Configuracion, Mockup  # noqa: E402

TAMANIOS = (2, 44, 128, 512, 1024, 2048, 10_240, 65_536,
            131_072, 262_144, 524_288, 1_048_576)
MENSAJES = 2000
TOLERANCIA_RELATIVA = 0.001  # la bisección se detiene con 0,1 % de precisión


def capacidad_teorica(config, payload):
    """Mensajes/s sostenibles por cada etapa y la etapa que limita."""
    bits = 8 * tamanio_publish(payload, config.tema)
    etapas = {'subida': config.subida_bps / bits,
              'broker': 1 / config.broker_s if config.broker_s else float('inf'),
              'bajada': config.bajada_bps / bits}
    etapa = min(etapas, key=etapas.get)
    return etapas[etapa], etapa


def correr(config, payload, frecuencia):
    return Mockup(replace(config, payload_bytes=payload, frecuencia=frecuencia,
                          tipo_payload='sintetico')).ejecutar()['resumen']


def sin_descarte(config, payload, frecuencia):
    return correr(config, payload, frecuencia)['descartados'] == 0


def frecuencia_maxima(config, payload, tolerancia=TOLERANCIA_RELATIVA):
    """Mayor frecuencia (msg/s) sin descartes, hallada por bisección."""
    cap, _ = capacidad_teorica(config, payload)
    bajo, alto = cap / 2, cap * 2
    while not sin_descarte(config, payload, bajo):
        bajo /= 2
        if bajo < 1e-9:
            raise ValueError('No se encontró una frecuencia sin descartes')
    while sin_descarte(config, payload, alto):
        bajo, alto = alto, alto * 2
        if alto > 1e9:
            return float('inf')
    while (alto - bajo) / bajo > tolerancia:
        medio = (bajo + alto) / 2
        if sin_descarte(config, payload, medio):
            bajo = medio
        else:
            alto = medio
    return bajo


def fila_tabla(config, payload):
    cap, etapa = capacidad_teorica(config, payload)
    f_max = frecuencia_maxima(config, payload)
    s = correr(config, payload, f_max)
    return {
        'payload_bytes': payload,
        'paquete_mqtt_bytes': tamanio_publish(payload, config.tema),
        'etapa_limitante': etapa,
        'f_teorica_msg_s': cap,
        'f_max_simulada_msg_s': f_max,
        'diferencia_pct': 100 * (f_max - cap) / cap,
        'intervalo_min_ms': 1000 / f_max,
        'intervalo_teorico_ms': 1000 / cap,
        'carga_mqtt_KiB_s': f_max * tamanio_publish(payload, config.tema) / 1024,
        'recibidos': s['recibidos'],
        'generados': s['generados'],
        'latencia_media_ms': s['latencia_media_ms'],
        'latencia_maxima_ms': s['latencia_maxima_ms'],
        'tardios_pct': s['tardios_entre_recibidos_pct'],
        'throughput_util_KiB_s': s['throughput_util_KiB_s'],
    }


def tabla(config, tamanios=TAMANIOS):
    return [fila_tabla(config, payload) for payload in tamanios]


def imprimir(filas, config):
    print(f'Condiciones: cola={config.cola_maxima}, jitter=±{1000 * config.jitter_por_trayecto_s:g} ms, '
          f'mensajes={config.mensajes}, enlaces={config.subida_bps / 1e6:g}/{config.bajada_bps / 1e6:g} Mbit/s, '
          f'broker={1000 * config.broker_s:g} ms, propagación={1000 * config.propagacion_por_trayecto_s:g} ms, '
          f'plazo={1000 * config.plazo_s:g} ms, semilla={config.semilla}')
    print(f'{"payload B":>10} {"MQTT B":>9} {"limita":>7} {"f teórica":>11} {"f máx sim":>11} '
          f'{"dif %":>6} {"interv ms":>10} {"carga KiB/s":>11} {"lat media":>10} {"lat máx":>9} {"tardíos %":>9}')
    for f in filas:
        print(f'{f["payload_bytes"]:>10} {f["paquete_mqtt_bytes"]:>9} {f["etapa_limitante"]:>7} '
              f'{f["f_teorica_msg_s"]:>11.3f} {f["f_max_simulada_msg_s"]:>11.3f} '
              f'{f["diferencia_pct"]:>6.2f} {f["intervalo_min_ms"]:>10.3f} {f["carga_mqtt_KiB_s"]:>11.1f} '
              f'{f["latencia_media_ms"]:>10.2f} '
              f'{f["latencia_maxima_ms"]:>9.2f} {f["tardios_pct"]:>9.1f}')


def guardar_tabla(filas, config, salida=None):
    from salidas import crear_destino, guardar_manifiesto
    destino = crear_destino(salida, 'frecuencia-maxima')
    with (destino / 'frecuencia_maxima.csv').open('w', newline='', encoding='utf-8') as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=filas[0].keys())
        escritor.writeheader()
        escritor.writerows(filas)
    (destino / 'frecuencia_maxima.json').write_text(json.dumps(
        {'condiciones': asdict(config), 'criterio': '0 descartes (recibidos = generados)',
         'filas': filas}, indent=2, ensure_ascii=False), encoding='utf-8')
    guardar_manifiesto(destino, 'frecuencia_maxima', [asdict(config)])
    return destino


# ---------------------------------------------------------------- pruebas
BASE = Configuracion(mensajes=MENSAJES)


class FrecuenciaMaxima(unittest.TestCase):
    def test_mensaje_chico_limita_el_broker_a_1000_msg_s(self):
        cap, etapa = capacidad_teorica(BASE, 2)
        self.assertEqual(etapa, 'broker')
        f_max = frecuencia_maxima(BASE, 2)
        self.assertAlmostEqual(f_max / cap, 1, delta=0.02)

    def test_mensaje_grande_limita_el_enlace(self):
        cap, etapa = capacidad_teorica(BASE, 131_072)
        self.assertIn(etapa, ('subida', 'bajada'))
        self.assertAlmostEqual(cap, 10_000_000 / (8 * tamanio_publish(131_072, BASE.tema)))
        self.assertAlmostEqual(frecuencia_maxima(BASE, 131_072) / cap, 1, delta=0.02)

    def test_en_la_frecuencia_maxima_llegan_todos(self):
        for payload in (44, 65_536):
            with self.subTest(payload=payload):
                f_max = frecuencia_maxima(BASE, payload)
                s = correr(BASE, payload, f_max)
                self.assertEqual(s['recibidos'], s['generados'])
                self.assertEqual(s['descartados'], 0)

    def test_por_encima_de_la_frecuencia_maxima_hay_descarte(self):
        for payload in (44, 65_536):
            with self.subTest(payload=payload):
                f_max = frecuencia_maxima(BASE, payload)
                self.assertGreater(correr(BASE, payload, f_max * 1.01)['descartados'], 0)

    def test_la_frecuencia_maxima_no_crece_con_el_tamanio(self):
        filas = [frecuencia_maxima(BASE, p) for p in (2, 1024, 10_240, 131_072, 1_048_576)]
        for anterior, siguiente in zip(filas, filas[1:]):
            self.assertLessEqual(siguiente, anterior * 1.001)

    def test_linealidad_intervalo_proporcional_al_tamanio(self):
        # En la zona limitada por el enlace, f·S es constante = C/8 bytes/s.
        exacta = replace(BASE, cola_maxima=0, jitter_por_trayecto_s=0)
        for payload in (10_240, 131_072, 1_048_576):
            with self.subTest(payload=payload):
                carga = frecuencia_maxima(exacta, payload) * tamanio_publish(payload, BASE.tema)
                self.assertAlmostEqual(carga / (BASE.subida_bps / 8), 1, delta=0.002)

    def test_sin_jitter_y_cola_cero_coincide_con_la_teoria(self):
        exacta = replace(BASE, cola_maxima=0, jitter_por_trayecto_s=0)
        for payload in (2, 131_072):
            with self.subTest(payload=payload):
                cap, _ = capacidad_teorica(exacta, payload)
                self.assertAlmostEqual(frecuencia_maxima(exacta, payload) / cap, 1, delta=0.002)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tabla', action='store_true', help='Calcular y guardar la tabla')
    parser.add_argument('--mensajes', type=int, default=MENSAJES)
    parser.add_argument('--cola', type=int, default=None)
    parser.add_argument('--sin-jitter', action='store_true')
    parser.add_argument('--tamanios', type=lambda t: tuple(int(x) for x in t.split(',')),
                        default=TAMANIOS, help='Bytes separados por comas')
    parser.add_argument('--salida', type=Path, help='Carpeta nueva para la tabla')
    args, resto = parser.parse_known_args()
    if not args.tabla:
        unittest.main(argv=[sys.argv[0]] + resto)
        return 0
    config = replace(Configuracion(), mensajes=args.mensajes)
    if args.cola is not None:
        config = replace(config, cola_maxima=args.cola)
    if args.sin_jitter:
        config = replace(config, jitter_por_trayecto_s=0)
    config.validar()
    filas = tabla(config, args.tamanios)
    imprimir(filas, config)
    print('Resultados:', guardar_tabla(filas, config, args.salida))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
