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
    corridas = sorted(base.glob("saturacion-payload-homeio-*"))
    if not corridas:
        raise FileNotFoundError(
            "No se encontraron carpetas 'saturacion-payload-homeio-*' en resultados/ejecuciones/"
        )
    return corridas[-1]


def extraer_payload_bytes(subcarpeta: Path, integracion: dict, resumen: dict) -> int:
    for fuente in (integracion, resumen):
        for clave in ("payload_bytes", "payload", "tamano_payload"):
            if clave in fuente and fuente[clave] is not None:
                return int(fuente[clave])

    nombre = subcarpeta.name
    match_mib = re.search(r"(\d+(?:\.\d+)?)MiB", nombre, re.IGNORECASE)
    if match_mib:
        return int(float(match_mib.group(1)) * 1024 * 1024)

    match_kib = re.search(r"(\d+(?:\.\d+)?)KiB", nombre, re.IGNORECASE)
    if match_kib:
        return int(float(match_kib.group(1)) * 1024)

    match_b = re.search(r"(\d+)B(?:_|$)", nombre, re.IGNORECASE)
    if match_b:
        return int(match_b.group(1))

    return 0


def formatear_bytes(val, _pos=None) -> str:
    val = int(round(val))
    if val >= 1024 * 1024:
        mib = val / (1024 * 1024)
        return f"{int(mib)} MiB" if mib.is_integer() else f"{mib:.1f} MiB"
    if val >= 1024:
        kib = val / 1024
        return f"{int(kib)} KiB" if kib.is_integer() else f"{kib:.1f} KiB"
    return f"{val} B"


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
        aplicados_ok = 0
        atraso_max_ms = 0.0
        jsonl_path = sub / "aplicaciones_reales.jsonl"
        if jsonl_path.exists():
            for linea in jsonl_path.read_text(encoding="utf-8").splitlines():
                if not linea.strip():
                    continue
                registro = json.loads(linea)
                if registro.get("resultado") == "abortado_por_atraso":
                    abortos += 1
                else:
                    aplicados_ok += 1
                atraso_val = float(registro.get("atraso_inicio_ms", 0.0))
                if atraso_val > atraso_max_ms:
                    atraso_max_ms = atraso_val

        generados = int(resumen.get("generados", 0))
        recibidos = int(resumen.get("recibidos", 0))
        descartados = int(resumen.get("descartados", 0))
        perdidas_totales = descartados + abortos
        rechazo_pct = (100.0 * perdidas_totales / generados) if generados > 0 else 0.0

        payload_b = extraer_payload_bytes(sub, integracion, resumen)
        datos.append({
            "nombre": sub.name,
            "bytes": payload_b,
            "etiqueta": formatear_bytes(payload_b),
            "generados": generados,
            "recibidos": recibidos,
            "aplicados_ok": aplicados_ok,
            "descartados": descartados,
            "abortos": abortos,
            "rechazo_pct": rechazo_pct,
            "latencia_media": float(resumen.get("latencia_media_ms", 0.0)),
            "latencia_max": float(resumen.get("latencia_maxima_ms", 0.0)),
            "jitter": float(resumen.get("jitter_desviacion_ms", 0.0)),
            "throughput": float(resumen.get("throughput_util_KiB_s", 0.0)),
            "atraso_max": atraso_max_ms,
        })

    return sorted(datos, key=lambda x: x["bytes"])


def generar_tablas(datos: list[dict], carpeta_salida: Path) -> None:
    encabezados = [
        "Escalón",
        "Payload",
        "Bytes",
        "Gen.",
        "Recib.",
        "Aplic. Home I/O",
        "Desc. Red",
        "Abort. Atraso",
        "Rechazo (%)",
        "Lat. Media (ms)",
        "Lat. Máx (ms)",
        "Jitter (ms)",
        "Throughput (KiB/s)",
    ]

    filas = []
    for d in datos:
        filas.append([
            d["nombre"],
            d["etiqueta"],
            str(d["bytes"]),
            str(d["generados"]),
            str(d["recibidos"]),
            str(d["aplicados_ok"]),
            str(d["descartados"]),
            str(d["abortos"]),
            f"{d['rechazo_pct']:.2f}%",
            f"{d['latencia_media']:.2f}",
            f"{d['latencia_max']:.2f}",
            f"{d['jitter']:.3f}",
            f"{d['throughput']:.2f}",
        ])

    # 1. Exportar CSV (con BOM utf-8-sig para Excel en Windows)
    csv_path = carpeta_salida / "tabla_saturacion_payload.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(encabezados)
        writer.writerows(filas)

    # 2. Exportar tabla Markdown
    md_path = carpeta_salida / "tabla_saturacion_payload.md"
    lineas_md = [
        "| " + " | ".join(encabezados) + " |",
        "| " + " | ".join(["---"] * len(encabezados)) + " |",
    ]
    for fila in filas:
        lineas_md.append("| " + " | ".join(fila) + " |")
    md_path.write_text("\n".join(lineas_md) + "\n", encoding="utf-8")

    # 3. Exportar imagen PNG de la tabla
    fig_h = max(2.2, 0.45 * (len(filas) + 2))
    fig, ax = plt.subplots(figsize=(15, fig_h))
    ax.axis("off")
    ax.set_title(
        f"Tabla de Resultados - Saturación por Payload (Home I/O @ 10 msg/s)\n({carpeta_salida.name})",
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
    tabla.set_fontsize(8.5)
    tabla.scale(1.0, 1.45)

    # Estilizar celdas: encabezado oscuro, filas alternadas y rojo suave si rechazo > 50%
    for (row, col), cell in tabla.get_celld().items():
        if row == 0:
            cell.set_facecolor("#1f4e78")
            cell.get_text().set_color("white")
            cell.get_text().set_weight("bold")
        else:
            rechazo_val = datos[row - 1]["rechazo_pct"]
            if rechazo_val > 50.0:
                cell.set_facecolor("#f8d7da")
            elif rechazo_val > 0.0:
                cell.set_facecolor("#fff3cd")
            elif row % 2 == 0:
                cell.set_facecolor("#f2f4f8")

    png_tabla = carpeta_salida / "tabla_saturacion_payload.png"
    plt.tight_layout()
    plt.savefig(png_tabla, dpi=180, bbox_inches="tight")
    plt.close(fig)

    print(f"Tabla CSV guardada en:      {csv_path}")
    print(f"Tabla Markdown guardada en: {md_path}")
    print(f"Tabla PNG guardada en:      {png_tabla}")


def graficar(datos: list[dict], carpeta_salida: Path) -> None:
    tamanos = [d["bytes"] for d in datos]
    lat_media = [d["latencia_media"] for d in datos]
    lat_max = [d["latencia_max"] for d in datos]
    jitter = [d["jitter"] for d in datos]
    throughput = [d["throughput"] for d in datos]
    rechazo_pct = [d["rechazo_pct"] for d in datos]
    abortos_pct = [(100.0 * d["abortos"] / d["generados"]) if d["generados"] else 0.0 for d in datos]
    descartes_pct = [(100.0 * d["descartados"] / d["generados"]) if d["generados"] else 0.0 for d in datos]

    fig, axes = plt.subplots(4, 1, figsize=(10.5, 13), sharex=True)
    fig.suptitle(
        f"Saturación por Tamaño de Payload en Home I/O (Persianas Zona A @ 10 msg/s)\n({carpeta_salida.name})",
        fontsize=12.5,
        fontweight="bold",
    )

    axes[0].plot(tamanos, lat_media, marker="o", linewidth=2, color="#1f77b4", label="Latencia media (ms)")
    axes[0].plot(tamanos, lat_max, marker="s", linestyle="--", linewidth=1.5, color="#ff7f0e", label="Latencia máxima (ms)")
    tope_lat = max(lat_max) if lat_max else 100.0
    axes[0].set_ylim(0, max(tope_lat * 1.25, 10.0))
    axes[0].set_ylabel("Latencia (ms)")
    axes[0].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[0].legend(loc="upper left")

    axes[1].plot(tamanos, jitter, marker="^", linewidth=2, color="#2ca02c", label="Jitter (desv. estándar ms)")
    tope_jit = max(jitter) if jitter else 1.0
    axes[1].set_ylim(0, max(tope_jit * 1.25, 0.5))
    axes[1].set_ylabel("Jitter (ms)")
    axes[1].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[1].legend(loc="upper left")

    axes[2].plot(tamanos, throughput, marker="P", linewidth=2, color="#17becf", label="Throughput útil (KiB/s)")
    tope_tp = max(throughput) if throughput else 1.0
    axes[2].set_ylim(0, tope_tp * 1.20)
    axes[2].set_ylabel("Throughput (KiB/s)")
    axes[2].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[2].legend(loc="upper left")

    axes[3].plot(tamanos, rechazo_pct, marker="D", linewidth=2.2, color="#d62728", label="Rechazo total (descartados + abortos %)")
    axes[3].plot(tamanos, descartes_pct, marker=".", linestyle=":", linewidth=1.4, color="#8c564b", label="Descartados en red/enlace (%)")
    axes[3].plot(tamanos, abortos_pct, marker="x", linestyle="--", linewidth=1.4, color="#9467bd", label="Abortados por atraso (%)")
    axes[3].axhline(50.0, color="#d62728", linestyle="--", linewidth=1.2, alpha=0.75, label="Umbral de corte (50%)")
    axes[3].set_ylabel("Rechazo (%)")
    axes[3].set_xlabel("Tamaño de Payload (escala logarítmica)")
    axes[3].set_ylim(-2, 105)
    axes[3].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[3].legend(loc="upper left")

    axes[3].set_xscale("log")
    axes[3].set_xticks(tamanos)
    axes[3].xaxis.set_major_formatter(ticker.FuncFormatter(formatear_bytes))
    axes[3].xaxis.set_minor_formatter(ticker.NullFormatter())
    plt.setp(axes[3].get_xticklabels(), rotation=35, ha="right")

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    destino_png = carpeta_salida / "curva_saturacion_payload.png"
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
        f"{'Escalón':<22} | {'Payload':>8} | {'Gen':>4} | {'OK':>4} | {'Desc':>4} | "
        f"{'Abort':>5} | {'Rech%':>6} | {'Lat.Med':>8} | {'Lat.Max':>8} | {'Thp(KiB/s)':>10}"
    )
    print("-" * 106)
    for e in escalones:
        print(
            f"{e['nombre']:<22} | {e['etiqueta']:>8} | {e['generados']:>4} | {e['aplicados_ok']:>4} | "
            f"{e['descartados']:>4} | {e['abortos']:>5} | {e['rechazo_pct']:>5.1f}% | "
            f"{e['latencia_media']:>8.2f} | {e['latencia_max']:>8.2f} | {e['throughput']:>10.2f}"
        )

    print()
    generar_tablas(escalones, carpeta)
    graficar(escalones, carpeta)