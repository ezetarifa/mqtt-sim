import csv
import json
import re
import sys
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker


def obtener_carpeta_ejecucion() -> Path:
    if len(sys.argv) > 1:
        ruta = Path(sys.argv[1])
        if not ruta.exists():
            raise FileNotFoundError(f"No existe la carpeta: {ruta}")
        return ruta

    base = Path("resultados/ejecuciones")
    corridas = sorted(base.glob("saturacion-homeio-*"))
    if not corridas:
        raise FileNotFoundError(
            "No se encontraron carpetas 'saturacion-homeio-*' en resultados/ejecuciones/"
        )
    return corridas[-1]


def extraer_frecuencia_hz(subcarpeta: Path, integracion: dict) -> float:
    for clave in ("frecuencia", "frecuencia_hz"):
        if clave in integracion and integracion[clave] is not None:
            return float(integracion[clave])

    match_khz = re.search(r"(\d+(?:\.\d+)?)kHz", subcarpeta.name, re.IGNORECASE)
    if match_khz:
        return float(match_khz.group(1)) * 1000.0

    match_hz = re.search(r"(\d+(?:\.\d+)?)Hz", subcarpeta.name, re.IGNORECASE)
    if match_hz:
        return float(match_hz.group(1))

    return 0.0


def cargar_escalones(carpeta: Path) -> list[dict]:
    datos = []
    for sub in sorted(carpeta.iterdir()):
        if not sub.is_dir():
            continue

        resumen_path = sub / "detalle" / "resumen.json"
        if not resumen_path.exists():
            continue

        detalle = json.loads(resumen_path.read_text(encoding="utf-8"))
        resumen = detalle.get("resumen", detalle)

        integracion = {}
        integ_path = sub / "integracion.json"
        if integ_path.exists():
            integracion = json.loads(integ_path.read_text(encoding="utf-8"))

        abortos = 0
        jsonl_path = sub / "aplicaciones_reales.jsonl"
        if jsonl_path.exists():
            for linea in jsonl_path.read_text(encoding="utf-8").splitlines():
                if not linea.strip():
                    continue
                registro = json.loads(linea)
                if registro.get("resultado") == "abortado_por_atraso":
                    abortos += 1

        generados = int(resumen.get("generados", 0))
        recibidos = int(resumen.get("recibidos", 0))
        descartados = int(resumen.get("descartados", 0))
        tasa_descarte_pct = float(resumen.get("tasa_descarte_pct", 0.0))

        perdidas_totales = descartados + abortos
        corte_pct = (100.0 * perdidas_totales / generados) if generados > 0 else 0.0

        hz = extraer_frecuencia_hz(sub, integracion)
        datos.append({
            "nombre": sub.name,
            "hz": hz,
            "generados": generados,
            "recibidos": recibidos,
            "descartados": descartados,
            "abortos": abortos,
            "tasa_descarte_pct": tasa_descarte_pct,
            "corte_pct": corte_pct,
            "latencia_media": float(resumen.get("latencia_media_ms", 0.0)),
            "latencia_max": float(resumen.get("latencia_maxima_ms", 0.0)),
            "jitter": float(resumen.get("jitter_desviacion_ms", 0.0)),
            "throughput": float(resumen.get("throughput_util_KiB_s", 0.0)),
            "duracion_total": float(resumen.get("duracion_total_s", 0.0)),
        })

    return sorted(datos, key=lambda x: x["hz"])


def generar_tablas(datos: list[dict], carpeta_salida: Path) -> None:
    encabezados = [
        "Frecuencia (msg/s)",
        "Generados",
        "Recibidos",
        "Descartados",
        "Tasa de descarte (%)",
        "Latencia media (ms)",
        "Throughput útil (KiB/s)",
        "Duración total (s)",
    ]

    filas = []
    for d in datos:
        freq_str = f"{int(d['hz'])}" if d["hz"].is_integer() else f"{d['hz']:.2f}"
        filas.append([
            freq_str,
            str(d["generados"]),
            str(d["recibidos"]),
            str(d["descartados"]),
            f"{d['tasa_descarte_pct']:.2f}",
            f"{d['latencia_media']:.2f}",
            f"{d['throughput']:.3f}",
            f"{d['duracion_total']:.2f}",
        ])

    # 1. Exportar CSV (con BOM utf-8-sig para Excel en Windows)
    csv_path = carpeta_salida / "tabla_saturacion_frecuencia.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(encabezados)
        writer.writerows(filas)

    # 2. Exportar tabla Markdown
    md_path = carpeta_salida / "tabla_saturacion_frecuencia.md"
    lineas_md = [
        "| " + " | ".join(encabezados) + " |",
        "| " + " | ".join(["---"] * len(encabezados)) + " |",
    ]
    for fila in filas:
        lineas_md.append("| " + " | ".join(fila) + " |")
    md_path.write_text("\n".join(lineas_md) + "\n", encoding="utf-8")

    # 3. Exportar imagen PNG de la tabla
    fig_h = max(2.2, 0.45 * (len(filas) + 2))
    fig, ax = plt.subplots(figsize=(13.5, fig_h))
    ax.axis("off")
    ax.set_title(
        f"Tabla de Resultados - Saturación por Frecuencia en Home I/O\n({carpeta_salida.name})",
        fontsize=12,
        fontweight="bold",
        pad=12,
    )

    tabla = ax.table(
        cellText=filas,
        colLabels=encabezados,
        loc="center",
        cellLoc="center",
    )
    tabla.auto_set_font_size(False)
    tabla.set_fontsize(9)
    tabla.scale(1.0, 1.45)

    for (row, _col), cell in tabla.get_celld().items():
        if row == 0:
            cell.set_facecolor("#1f4e78")
            cell.get_text().set_color("white")
            cell.get_text().set_weight("bold")
        else:
            descarte_val = datos[row - 1]["tasa_descarte_pct"]
            if descarte_val >= 50.0:
                cell.set_facecolor("#f8d7da")
            elif descarte_val > 0.0:
                cell.set_facecolor("#fff3cd")
            elif row % 2 == 0:
                cell.set_facecolor("#f2f4f8")

    png_tabla = carpeta_salida / "tabla_saturacion_frecuencia.png"
    plt.tight_layout()
    plt.savefig(png_tabla, dpi=180, bbox_inches="tight")
    plt.close(fig)

    print(f"Tabla CSV guardada en:      {csv_path}")
    print(f"Tabla Markdown guardada en: {md_path}")
    print(f"Tabla PNG guardada en:      {png_tabla}")


def graficar(datos: list[dict], carpeta_salida: Path) -> None:
    frecuencias = [d["hz"] for d in datos]
    lat_media = [d["latencia_media"] for d in datos]
    lat_max = [d["latencia_max"] for d in datos]
    jitter = [d["jitter"] for d in datos]
    throughput = [d["throughput"] for d in datos]
    corte_pct = [d["corte_pct"] for d in datos]
    abortos_pct = [(100.0 * d["abortos"] / d["generados"]) if d["generados"] else 0.0 for d in datos]
    descartes_pct = [d["tasa_descarte_pct"] for d in datos]

    fig, axes = plt.subplots(4, 1, figsize=(10, 13), sharex=True)
    fig.suptitle(
        f"Barrido Real de Saturación en Home I/O\n({carpeta_salida.name})",
        fontsize=13,
        fontweight="bold",
    )

    axes[0].plot(frecuencias, lat_media, marker="o", linewidth=2, color="#1f77b4", label="Latencia media (ms)")
    axes[0].plot(frecuencias, lat_max, marker="s", linestyle="--", linewidth=1.5, color="#ff7f0e", label="Latencia máxima (ms)")
    tope_lat = max(lat_max) if lat_max else 100.0
    axes[0].set_ylim(0, max(tope_lat * 1.25, 10.0))
    axes[0].set_ylabel("Latencia (ms)")
    axes[0].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[0].legend(loc="upper left")

    axes[1].plot(frecuencias, jitter, marker="^", linewidth=2, color="#2ca02c", label="Jitter (desv. estándar ms)")
    tope_jit = max(jitter) if jitter else 1.0
    axes[1].set_ylim(0, max(tope_jit * 1.25, 0.5))
    axes[1].set_ylabel("Jitter (ms)")
    axes[1].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[1].legend(loc="upper left")

    axes[2].plot(frecuencias, throughput, marker="P", linewidth=2, color="#17becf", label="Throughput útil (KiB/s)")
    tope_tp = max(throughput) if throughput else 1.0
    axes[2].set_ylim(0, tope_tp * 1.20)
    axes[2].set_ylabel("Throughput (KiB/s)")
    axes[2].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[2].legend(loc="upper left")

    axes[3].plot(frecuencias, corte_pct, marker="D", linewidth=2.2, color="#d62728", label="Pérdida total (descartados + abortos %)")
    axes[3].plot(frecuencias, abortos_pct, marker="x", linestyle="--", linewidth=1.3, color="#9467bd", label="Abortados por atraso (%)")
    axes[3].plot(frecuencias, descartes_pct, marker=".", linestyle=":", linewidth=1.3, color="#8c564b", label="Tasa de descarte red/broker (%)")
    axes[3].axhline(50.0, color="#d62728", linestyle="--", linewidth=1.2, alpha=0.8, label="Umbral de corte (50%)")
    axes[3].set_ylabel("Pérdidas / Abortos (%)")
    axes[3].set_xlabel("Frecuencia de envío (msg/s - escala logarítmica)")
    axes[3].set_ylim(-2, 105)
    axes[3].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[3].legend(loc="upper left")

    axes[3].set_xscale("log")
    axes[3].set_xticks(frecuencias)
    axes[3].xaxis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{int(v // 1000)}k" if v >= 1000 else f"{int(v)}"))
    axes[3].xaxis.set_minor_formatter(ticker.NullFormatter())
    plt.setp(axes[3].get_xticklabels(), rotation=35, ha="right")

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    destino_png = carpeta_salida / "curva_saturacion_real.png"
    plt.savefig(destino_png, dpi=150)
    print(f"Gráfico guardado en:        {destino_png}")
    plt.show()


if __name__ == "__main__":
    carpeta = obtener_carpeta_ejecucion()
    escalones = cargar_escalones(carpeta)

    if not escalones:
        print(f"No se encontraron resultados válidos en {carpeta}")
        sys.exit(1)

    print(
        f"{'Frec.(msg/s)':>12} | {'Gen.':>6} | {'Recib.':>6} | {'Desc.':>6} | "
        f"{'Desc.(%)':>8} | {'Lat.Med(ms)':>11} | {'Thp(KiB/s)':>10} | {'Durac.(s)':>9}"
    )
    print("-" * 89)
    for e in escalones:
        print(
            f"{e['hz']:>12.0f} | {e['generados']:>6} | {e['recibidos']:>6} | {e['descartados']:>6} | "
            f"{e['tasa_descarte_pct']:>8.2f} | {e['latencia_media']:>11.2f} | {e['throughput']:>10.3f} | {e['duracion_total']:>9.2f}"
        )

    print()
    generar_tablas(escalones, carpeta)
    graficar(escalones, carpeta)