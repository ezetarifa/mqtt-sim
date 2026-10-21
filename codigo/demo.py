"""Cinco escenarios demostrativos, sin conexión real con Home I/O."""
import argparse
import csv
import json
from dataclasses import asdict, replace
from pathlib import Path
from simulacion import Mockup, argumentos_configuracion, configurar, guardar
from salidas import crear_destino, guardar_manifiesto, graficar_comparacion


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    argumentos_configuracion(parser)
    args = parser.parse_args()
    if args.payload_bytes is not None or args.frecuencia is not None:
        parser.error('Usar simulacion.py para un payload o frecuencia individual')
    try:
        base = configurar(args)
        if base.tipo_payload != 'sintetico':
            raise ValueError('La demo de tamaños usa payload sintético; usar integracion.py para órdenes de luz')
        destino = crear_destino(args.salida)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    casos = [('base_2B_1msg', 2, 1), ('base_3B_10msg', 3, 10),
             ('medio_1KiB_10msg', 1024, 10), ('alto_128KiB_10msg', 131072, 10),
             ('estres_128KiB_50msg', 131072, 50)]
    filas = []
    configuraciones = []
    for nombre, payload, frecuencia in casos:
        config = replace(base, payload_bytes=payload, frecuencia=frecuencia)
        r = Mockup(config).ejecutar()
        configuraciones.append({'escenario': nombre, **asdict(config)})
        guardar(r, destino / 'detalle' / nombre)
        filas.append({'escenario': nombre, 'payload_bytes': payload,
                      'frecuencia': frecuencia, **r['resumen']})
        s = r['resumen']
        print(f"{nombre}: recibidos={s['recibidos']} descartados={s['descartados']} "
              f"latencia={s['latencia_media_ms']:.3f} ms "
              f"jitter={s['jitter_desviacion_ms']:.3f} ms "
              f"throughput={s['throughput_util_KiB_s']:.3f} KiB/s")
    with (destino / 'comparacion.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=filas[0].keys()); w.writeheader(); w.writerows(filas)
    (destino / 'comparacion.json').write_text(json.dumps(filas, indent=2), encoding='utf-8')
    guardar_manifiesto(destino, 'demo', configuraciones)
    graficar_comparacion(destino)
    print('Resultados:', destino)
    print('Los cinco casos son simulados. Home I/O se reemplaza temporalmente por un receptor de prueba.')


if __name__ == '__main__':
    main()
