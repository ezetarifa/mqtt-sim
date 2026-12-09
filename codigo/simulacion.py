"""Mock-up de eventos discretos. Home I/O todavía no está conectado."""
import argparse
import csv
import json
import math
import random
import statistics
from dataclasses import asdict, dataclass
from pathlib import Path

import simpy
from calculos import tamanio_publish
from domotica import OrdenLuz, ReceptorPrueba
from salidas import crear_destino, guardar_manifiesto


@dataclass(frozen=True)
class Configuracion:
    payload_bytes: int | None = 2
    frecuencia: float = 1
    mensajes: int = 100
    subida_bps: float = 10_000_000
    bajada_bps: float = 10_000_000
    propagacion_por_trayecto_s: float = 0.040
    jitter_por_trayecto_s: float = 0.005
    broker_s: float = 0.001
    cola_maxima: int = 10
    plazo_s: float = 0.250
    semilla: int = 14
    tema: str = 'hogar/orden'
    tipo_payload: str = 'sintetico'
    dispositivo: str = 'luces_zona_A'

    def validar(self):
        for nombre in ('frecuencia', 'subida_bps', 'bajada_bps', 'propagacion_por_trayecto_s',
                       'jitter_por_trayecto_s', 'broker_s', 'plazo_s'):
            valor = getattr(self, nombre)
            if type(valor) not in (int, float) or not math.isfinite(valor):
                raise ValueError(f'{nombre} debe ser un número finito')
        if self.frecuencia <= 0 or self.subida_bps <= 0 or self.bajada_bps <= 0:
            raise ValueError('Frecuencia y capacidades deben ser positivas')
        if type(self.mensajes) is not int or self.mensajes < 1:
            raise ValueError('Se necesita al menos un mensaje')
        if type(self.cola_maxima) is not int or self.cola_maxima < 0:
            raise ValueError('La cola debe ser un entero no negativo')
        if min(self.propagacion_por_trayecto_s, self.jitter_por_trayecto_s, self.broker_s, self.plazo_s) < 0:
            raise ValueError('Los tiempos no pueden ser negativos')
        if self.jitter_por_trayecto_s > self.propagacion_por_trayecto_s:
            raise ValueError('El jitter no puede generar propagación negativa')
        if type(self.semilla) is not int:
            raise ValueError('La semilla debe ser un entero')
        if self.tipo_payload == 'sintetico':
            tamanio_publish(self.payload_bytes, self.tema)
        elif self.tipo_payload == 'orden_luz':
            if self.payload_bytes is not None:
                raise ValueError('En orden_luz el tamaño se calcula del contenido: payload_bytes debe ser null')
            for estado in (True, False):
                tamanio_publish(len(OrdenLuz(self.dispositivo, estado).codificar()), self.tema)
        elif self.tipo_payload == 'orden_persiana':
            if self.payload_bytes is not None:
                tamanio_publish(self.payload_bytes, self.tema)
            else:
                for estado in (True, False):
                    tamanio_publish(len(OrdenLuz(self.dispositivo, estado).codificar()), self.tema)
        else:
            raise ValueError('tipo_payload debe ser sintetico, orden_luz u orden_persiana')


class Mockup:
    def __init__(self, config, receptor=None):
        config.validar()
        self.config = config
        self.receptor = receptor if receptor is not None else ReceptorPrueba()
        self.env = simpy.Environment()
        self.recursos = {nombre: simpy.Resource(self.env, capacity=1)
                         for nombre in ('subida', 'broker', 'bajada')}
        self.registros = []
        self.eventos = []
        self.maximos = dict.fromkeys(self.recursos, 0)
        rng = random.Random(config.semilla)
        self.propagaciones = [tuple(config.propagacion_por_trayecto_s + rng.uniform(
            -config.jitter_por_trayecto_s, config.jitter_por_trayecto_s)
            for _ in range(2)) for _ in range(config.mensajes)]

    def evento(self, mensaje, estado, etapa=''):
        self.eventos.append({'tiempo_s': self.env.now, 'id': mensaje['id'],
                             'evento': estado, 'etapa': etapa,
                             **{'cola_' + k: len(r.queue) for k, r in self.recursos.items()}})

    def atender(self, mensaje, etapa, duracion):
        recurso = self.recursos[etapa]
        if recurso.count >= recurso.capacity and len(recurso.queue) >= self.config.cola_maxima:
            mensaje['estado'] = 'descartado'
            mensaje['descarte_en'] = etapa
            mensaje['final_s'] = self.env.now
            self.evento(mensaje, 'descarte por buffer lleno', etapa)
            return False
        inicio = self.env.now
        with recurso.request() as solicitud:
            self.maximos[etapa] = max(self.maximos[etapa], len(recurso.queue))
            self.evento(mensaje, 'solicitud', etapa)
            yield solicitud
            mensaje['espera_' + etapa + '_s'] = self.env.now - inicio
            self.evento(mensaje, 'inicio de servicio', etapa)
            yield self.env.timeout(duracion)
        self.evento(mensaje, 'fin de servicio', etapa)
        return True

    def mensaje(self, identificador):
        c = self.config
        payload = (OrdenLuz(c.dispositivo, identificador % 2 == 0).codificar()
                   if c.tipo_payload in ('orden_luz', 'orden_persiana') else None)
        cantidad_bytes = c.payload_bytes if c.payload_bytes is not None else len(payload)
        fila = {'id': identificador, 'payload_bytes': cantidad_bytes,
                'paquete_mqtt_bytes': tamanio_publish(cantidad_bytes, c.tema),
                'generacion_s': self.env.now, 'final_s': '',
                'estado': 'en transito', 'descarte_en': '',
                'espera_subida_s': 0.0, 'espera_broker_s': 0.0, 'espera_bajada_s': 0.0,
                'latencia_ms': '', 'fuera_de_plazo': ''}
        if payload is not None:
            fila['payload_utf8'] = payload.decode('utf-8')
        self.registros.append(fila)
        self.evento(fila, 'generado')
        bits = fila['paquete_mqtt_bytes'] * 8
        ok = yield self.env.process(self.atender(fila, 'subida', bits / c.subida_bps))
        if not ok:
            return
        # La propagación no bloquea el transmisor.
        yield self.env.timeout(self.propagaciones[identificador][0])
        ok = yield self.env.process(self.atender(fila, 'broker', c.broker_s))
        if not ok:
            return
        ok = yield self.env.process(self.atender(fila, 'bajada', bits / c.bajada_bps))
        if not ok:
            return
        yield self.env.timeout(self.propagaciones[identificador][1])
        fila['final_s'] = self.env.now
        fila['estado'] = 'recibido en receptor provisional'
        fila['latencia_ms'] = 1000 * (self.env.now - fila['generacion_s'])
        fila['fuera_de_plazo'] = (self.env.now - fila['generacion_s']) > c.plazo_s
        self.evento(fila, 'recibido en receptor provisional')
        self.receptor.recibir(fila, payload)

    def generar(self):
        for identificador in range(self.config.mensajes):
            self.env.process(self.mensaje(identificador))
            if identificador + 1 < self.config.mensajes:
                yield self.env.timeout(1 / self.config.frecuencia)

    def ejecutar(self):
        self.env.process(self.generar())
        self.env.run()  # Se vacían todas las colas al finalizar la generación.
        recibidos = [r for r in self.registros if r['latencia_ms'] != '']
        latencias = [r['latencia_ms'] for r in recibidos]
        descartados = sum(r['estado'] == 'descartado' for r in self.registros)
        assert len(self.registros) == len(recibidos) + descartados
        s = {'generados': len(self.registros), 'recibidos': len(recibidos),
             'descartados': descartados, 'pendientes': 0,
             'latencia_media_ms': statistics.mean(latencias) if latencias else None,
             'jitter_desviacion_ms': statistics.pstdev(latencias) if latencias else None,
             'latencia_maxima_ms': max(latencias) if latencias else None,
             'throughput_util_KiB_s': sum(r['payload_bytes'] for r in recibidos) / 1024 / self.env.now if self.env.now else 0,
             'tasa_descarte_pct': 100 * descartados / self.config.mensajes,
             'tardios_entre_recibidos_pct': 100 * sum(r['fuera_de_plazo'] for r in recibidos) / len(recibidos) if recibidos else None,
             'duracion_total_s': self.env.now, **{'cola_maxima_' + k: v for k, v in self.maximos.items()}}
        return {'configuracion': asdict(self.config), 'resumen': s,
                'mensajes': self.registros, 'eventos': self.eventos}


def guardar(resultado, carpeta):
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=False)
    for clave in ('mensajes', 'eventos'):
        filas = resultado[clave]
        with (carpeta / (clave + '.csv')).open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=filas[0].keys())
            writer.writeheader()
            writer.writerows(filas)
    (carpeta / 'resumen.json').write_text(json.dumps(
        {k: resultado[k] for k in ('configuracion', 'resumen')}, indent=2, ensure_ascii=False), encoding='utf-8')


def argumentos_configuracion(parser):
    parser.add_argument('--config', type=Path, help='JSON con campos de Configuracion')
    campos = {'payload': ('payload_bytes', int), 'frecuencia': ('frecuencia', float),
              'mensajes': ('mensajes', int), 'cola': ('cola_maxima', int),
              'subida-bps': ('subida_bps', float), 'bajada-bps': ('bajada_bps', float),
              'propagacion-s': ('propagacion_por_trayecto_s', float),
              'jitter-s': ('jitter_por_trayecto_s', float), 'broker-s': ('broker_s', float),
              'plazo-s': ('plazo_s', float), 'semilla': ('semilla', int), 'tema': ('tema', str),
              'tipo-payload': ('tipo_payload', str), 'dispositivo': ('dispositivo', str)}
    for opcion, (campo, tipo) in campos.items():
        parser.add_argument('--' + opcion, dest=campo, type=tipo, default=None)
    parser.add_argument('--sin-jitter', action='store_true')
    parser.add_argument('--salida', type=Path, help='Carpeta nueva; rechaza una existente')


def configurar(args):
    valores = {}
    if args.config:
        valores = json.loads(args.config.read_text(encoding='utf-8'))
        if not isinstance(valores, dict):
            raise ValueError('La configuración debe ser un objeto JSON')
        desconocidos = valores.keys() - Configuracion.__dataclass_fields__.keys()
        if desconocidos:
            raise ValueError('Campos desconocidos: ' + ', '.join(sorted(desconocidos)))
    for campo in Configuracion.__dataclass_fields__:
        valor = getattr(args, campo)
        if valor is not None:
            valores[campo] = valor
    if args.sin_jitter:
        valores['jitter_por_trayecto_s'] = 0
    if valores.get('tipo_payload') == 'orden_luz':
        if valores.get('payload_bytes') is not None:
            raise ValueError('No indicar payload_bytes/--payload con orden_luz; se calcula del JSON UTF-8')
        valores['payload_bytes'] = None
    config = Configuracion(**valores)
    config.validar()
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    argumentos_configuracion(parser)
    args = parser.parse_args()
    try:
        config = configurar(args)
        destino = crear_destino(args.salida, 'caso')
        r = Mockup(config).ejecutar()
        guardar(r, destino / 'detalle')
        guardar_manifiesto(destino, 'caso', [asdict(config)])
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(r['resumen'], indent=2, ensure_ascii=False))
    print('Resultados:', destino)
    print('Receptor provisional: Home I/O todavía no está conectado.')


if __name__ == '__main__':
    main()