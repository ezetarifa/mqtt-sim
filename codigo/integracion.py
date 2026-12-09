"""Orden domótica: red SimPy y receptor de prueba o reproducción hacia Home I/O."""
import argparse
import json
import math
import time
from dataclasses import asdict, replace

from domotica import ReceptorPrueba
from homeio import cargar_homeio
from salidas import crear_destino, guardar_manifiesto
from simulacion import Mockup, argumentos_configuracion, configurar, guardar
from sincronizacion import reproducir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    argumentos_configuracion(parser)
    parser.set_defaults(tipo_payload='orden_luz')
    parser.add_argument('--receptor', choices=('prueba', 'homeio'), default='prueba')
    parser.add_argument('--reloj', choices=('virtual', 'real'), default='virtual')
    parser.add_argument('--sdk-config', help='JSON local con DLL y mapeo de salidas')
    parser.add_argument('--tolerancia-atraso-ms', type=float, default=100)
    args = parser.parse_args()
    if args.receptor == 'homeio' and (args.reloj != 'real' or not args.sdk_config):
        parser.error('Home I/O requiere --reloj real y --sdk-config con la configuración local')
    if args.tipo_payload not in ('orden_luz', 'orden_persiana'):
        parser.error('Este comando utiliza órdenes domóticas; usar simulacion.py para estrés sintético')
    if not math.isfinite(args.tolerancia_atraso_ms) or args.tolerancia_atraso_ms < 0:
        parser.error('La tolerancia debe ser finita y no negativa')
    try:
        config = configurar(args)
        if args.mensajes is None and args.config is None:
            config = replace(config, mensajes=4)
        destino = crear_destino(args.salida, 'luz')
    except (OSError, ValueError) as error:
        parser.error(str(error))
    prueba = ReceptorPrueba()
    resultado = Mockup(config, receptor=prueba).ejecutar()
    guardar(resultado, destino / 'detalle')
    guardar_manifiesto(destino, args.tipo_payload, [asdict(config)])
    (destino / 'entregas_virtuales.json').write_text(
        json.dumps(prueba.entregas, indent=2, ensure_ascii=False), encoding='utf-8')
    sesion = {'receptor': args.receptor, 'reloj': args.reloj, 'escala': '1 segundo virtual = 1 segundo real',
              'tolerancia_atraso_ms': args.tolerancia_atraso_ms,
              'estado': 'pendiente', 'error': '', 'entregas_virtuales': len(prueba.entregas),
              'llamadas_completadas': 0, 'prueba_visual_homeio': 'pendiente',
              'estados_receptor_prueba': prueba.estados, 'sdk': None}
    reloj_real = time.get_clock_info('perf_counter')
    sesion['contador_real'] = {'nombre': 'time.perf_counter', 'implementacion': reloj_real.implementation,
                               'monotonico': reloj_real.monotonic, 'resolucion_s': reloj_real.resolution}
    adaptador = None
    codigo_salida = 0
    try:
        if args.reloj == 'real':
            if args.receptor == 'homeio':
                adaptador, sesion['sdk'] = cargar_homeio(args.sdk_config)
                if config.dispositivo == 'persianas_zona_A':
                    adaptador._resolver_persianas('A - ')
                elif config.dispositivo not in adaptador.salidas:
                    raise ValueError('El dispositivo solicitado no está en el mapeo del SDK')
            else:
                adaptador = ReceptorPrueba()
            with (destino / 'aplicaciones_reales.jsonl').open('w', encoding='utf-8') as archivo:
                def registrar(fila):
                    archivo.write(json.dumps(fila, ensure_ascii=False, allow_nan=False) + '\n')
                    archivo.flush()
                    if fila['resultado'] == 'llamada_completada':
                        sesion['llamadas_completadas'] += 1
                reproducir(prueba.entregas, adaptador, args.tolerancia_atraso_ms / 1000, registrar=registrar)
        sesion['estado'] = 'completada' if args.reloj == 'real' else 'solo_simulacion_virtual'
    except (Exception, KeyboardInterrupt) as error:
        sesion['estado'] = 'interrumpida' if isinstance(error, KeyboardInterrupt) else 'fallida'
        sesion['error'] = str(error) or type(error).__name__
        codigo_salida = 1
    finally:
        if adaptador is not None:
            try:
                if hasattr(adaptador, 'detener_persianas'):
                    adaptador.detener_persianas()
                adaptador.cerrar()
            except Exception as error:
                sesion['error'] += f' Error al liberar SDK: {error}'
                sesion['estado'] = 'fallida'
                codigo_salida = 1
        (destino / 'integracion.json').write_text(
            json.dumps(sesion, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    print(json.dumps(resultado['resumen'], indent=2, ensure_ascii=False))
    print('Sesión:', sesion['estado'], sesion['error'])
    print('Resultados:', destino)
    print('Las entregas son simuladas. La comprobación visual en Home I/O sigue pendiente.')
    return codigo_salida


if __name__ == '__main__':
    raise SystemExit(main())