"""Matriz estadística del informe (Tabla 3): tamaño x frecuencia con varias semillas.

Para cada combinación corre la simulación SimPy con la configuración base
(cola 10, jitter ±5 ms, enlaces 10 Mbit/s, broker 1 ms, plazo 250 ms) y 30
semillas (14 a 43). Cada corrida genera 120 mensajes, descarta los 20 primeros
(calentamiento) y mide los 100 siguientes. Informa el promedio entre semillas de:
latencia media, p95 (rango más cercano), jitter (desvío poblacional), throughput
útil (KiB/s), descarte (%) y tardíos (% de los recibidos con latencia > plazo).

Uso:  python codigo/matriz_estadistica.py            (tabla completa + CSV)
      python codigo/matriz_estadistica.py --informe  (solo las 7 filas de la Tabla 3)
"""
import argparse
import csv
import math
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from simulacion import Configuracion, Mockup  # noqa: E402

KIB = 1024
TAMANIOS = (2, 128, 512, 1 * KIB, 10 * KIB, 64 * KIB, 128 * KIB)
FRECUENCIAS = (5, 10, 50)
SEMILLAS = range(14, 44)
CALENTAMIENTO, MEDIDOS = 20, 100
FILAS_INFORME = ((2, 10), (KIB, 50), (64 * KIB, 10), (64 * KIB, 50),
                 (128 * KIB, 5), (128 * KIB, 10), (128 * KIB, 50))


def medir(payload, frecuencia):
    medias, p95s, jitters, thr = [], [], [], []
    total = descartados = tardios = 0
    for semilla in SEMILLAS:
        conf = Configuracion(payload_bytes=payload, frecuencia=frecuencia,
                             mensajes=CALENTAMIENTO + MEDIDOS, semilla=semilla)
        msgs = Mockup(conf).ejecutar()['mensajes'][CALENTAMIENTO:]
        rec = [m for m in msgs if not m['descarte_en'] and m['latencia_ms'] is not None]
        total += len(msgs)
        descartados += len(msgs) - len(rec)
        tardios += sum(1 for m in rec if m['fuera_de_plazo'])
        if not rec:
            continue
        lat = sorted(m['latencia_ms'] for m in rec)
        medias.append(st.mean(lat))
        p95s.append(lat[math.ceil(0.95 * len(lat)) - 1])
        jitters.append(st.pstdev(lat))
        duracion = max(m['final_s'] for m in rec) - min(m['generacion_s'] for m in msgs)
        thr.append(len(rec) * payload / KIB / duracion)
    recibidos = total - descartados
    return {'payload_bytes': payload, 'frecuencia_msg_s': frecuencia,
            'media_ms': round(st.mean(medias), 1), 'p95_ms': round(st.mean(p95s), 1),
            'jitter_ms': round(st.mean(jitters), 1), 'throughput_KiB_s': round(st.mean(thr), 2),
            'descarte_pct': round(100 * descartados / total, 1),
            'tardios_pct': round(100 * tardios / recibidos, 1) if recibidos else 0.0}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--informe', action='store_true', help='solo las filas de la Tabla 3')
    args = parser.parse_args()
    casos = FILAS_INFORME if args.informe else [(t, f) for t in TAMANIOS for f in FRECUENCIAS]
    filas = []
    print(f"{'Payload':>9} {'msg/s':>5} {'Media':>8} {'p95':>8} {'Jitter':>7} {'KiB/s':>9} {'Desc%':>6} {'Tard%':>6}")
    for payload, frecuencia in casos:
        r = medir(payload, frecuencia)
        filas.append(r)
        print(f"{payload:>9} {frecuencia:>5} {r['media_ms']:>8} {r['p95_ms']:>8} {r['jitter_ms']:>7} "
              f"{r['throughput_KiB_s']:>9} {r['descarte_pct']:>6} {r['tardios_pct']:>6}", flush=True)
    destino = Path('resultados/ejecuciones') / f"matriz-estadistica-{datetime.now():%Y%m%d_%H%M%S}"
    destino.mkdir(parents=True, exist_ok=False)
    with (destino / 'matriz_estadistica.csv').open('w', newline='', encoding='utf-8') as fp:
        w = csv.DictWriter(fp, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(f'\nCSV guardado en {destino / "matriz_estadistica.csv"}')


if __name__ == '__main__':
    main()
