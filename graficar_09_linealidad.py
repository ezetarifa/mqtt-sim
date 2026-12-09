import csv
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
    corridas = sorted(base.glob("linealidad-homeio-*"))
    if not corridas:
        raise FileNotFoundError(
            "No se encontraron carpetas 'linealidad-homeio-*' en resultados/ejecuciones/"
        )
    return corridas[-1]


def parse_float(valor: str) -> float:
    return float(valor.strip().replace(",", "."))


def formatear_bytes(val, _pos=None) -> str:
    val = int(round(val))
    if val >= 1024 * 1024:
        mib = val / (1024 * 1024)
        return f"{int(mib)} MiB" if mib.is_integer() else f"{mib:.1f} MiB"
    if val >= 1024:
        kib = val / 1024
        return f"{int(kib)} KiB" if kib.is_integer() else f"{kib:.1f} KiB"
    return f"{val} B"


def cargar_desde_csv(carpeta: Path) -> list[dict]:
    csv_path = carpeta / "resumen_linealidad.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"No se encontró {csv_path}")

    datos = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        for fila in lector:
            tamanio_b = int(fila["tamanio_bytes"].strip())
            datos.append({
                "bytes": tamanio_b,
                "etiqueta": formatear_bytes(tamanio_b),
                "paquete_mqtt": int(fila["paquete_mqtt_bytes"].strip()),
                "fase": fila["fase"].strip(),
                "limita": fila["limita"].strip(),
                "f_teorica": parse_float(fila["f_teorica_msg_s"]),
                "frecuencia": parse_float(fila["frecuencia_msg_s"]),
                "generados": int(fila["generados"].strip()),
                "recibidos": int(fila["recibidos"].strip()),
                "descartados": int(fila["descartados"].strip()),
                "aplicadas": int(fila["aplicadas_homeio"].strip()),
                "abortos": int(fila["abortos"].strip()),
                "entrega_pct": parse_float(fila["entrega_pct"]),
                "aplicadas_pct": parse_float(fila["aplicadas_pct"]),
                "latencia_media": parse_float(fila["latencia_media_ms"]),
                "estado": fila.get("estado_sesion", "").strip(),
            })

    return datos


def generar_tablas(datos: list[dict], carpeta_salida: Path) -> None:
    encabezados = [
        "Payload",
        "Paquete MQTT (B)",
        "Fase",
        "Limita",
        "f teórica (msg/s)",
        "f aplicada (msg/s)",
        "Gen.",
        "Recib.",
        "Desc.",
        "Aplic. Home I/O",
        "Abortos",
        "Entrega (%)",
        "Aplic. (%)",
        "Lat. Media (ms)",
    ]

    filas = []
    for d in datos:
        filas.append([
            d["etiqueta"],
            str(d["paquete_mqtt"]),
            d["fase"],
            d["limita"],
            f"{d['f_teorica']:.3f}",
            f"{d['frecuencia']:.3f}",
            str(d["generados"]),
            str(d["recibidos"]),
            str(d["descartados"]),
            str(d["aplicadas"]),
            str(d["abortos"]),
            f"{d['entrega_pct']:.1f}%",
            f"{d['aplicadas_pct']:.1f}%",
            f"{d['latencia_media']:.1f}",
        ])

    # 1. Exportar CSV
    csv_path = carpeta_salida / "tabla_linealidad.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(encabezados)
        writer.writerows(filas)

    # 2. Exportar Markdown
    md_path = carpeta_salida / "tabla_linealidad.md"
    lineas_md = [
        "| " + " | ".join(encabezados) + " |",
        "| " + " | ".join(["---"] * len(encabezados)) + " |",
    ]
    for fila in filas:
        lineas_md.append("| " + " | ".join(fila) + " |")
    md_path.write_text("\n".join(lineas_md) + "\n", encoding="utf-8")

    # 3. Exportar imagen PNG de la tabla
    fig_h = max(2.4, 0.44 * (len(filas) + 2))
    fig, ax = plt.subplots(figsize=(16, fig_h))
    ax.axis("off")
    ax.set_title(
        f"Tabla de Resultados - Linealidad Peso-Frecuencia en Home I/O\n({carpeta_salida.name})",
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

    for (row, _col), cell in tabla.get_celld().items():
        if row == 0:
            cell.set_facecolor("#1f4e78")
            cell.get_text().set_color("white")
            cell.get_text().set_weight("bold")
        else:
            registro = datos[row - 1]
            if registro["fase"] == "sobrecarga":
                cell.set_facecolor("#fff3cd")
            elif registro["aplicadas_pct"] < 100.0:
                cell.set_facecolor("#f8d7da")
            elif row % 2 == 0:
                cell.set_facecolor("#f2f4f8")

    png_tabla = carpeta_salida / "tabla_linealidad.png"
    plt.tight_layout()
    plt.savefig(png_tabla, dpi=180, bbox_inches="tight")
    plt.close(fig)

    print(f"Tabla CSV guardada en:      {csv_path}")
    print(f"Tabla Markdown guardada en: {md_path}")
    print(f"Tabla PNG guardada en:      {png_tabla}")


def graficar(datos: list[dict], carpeta_salida: Path) -> None:
    fase_100 = sorted([d for d in datos if d["fase"] == "100%"], key=lambda x: x["bytes"])
    fase_sob = sorted([d for d in datos if d["fase"] == "sobrecarga"], key=lambda x: x["bytes"])

    fig, axes = plt.subplots(3, 1, figsize=(10.5, 11.5), sharex=True)
    fig.suptitle(
        f"Linealidad Peso-Frecuencia en Home I/O (10 Mbit/s, cola 1, sin jitter)\n({carpeta_salida.name})",
        fontsize=12.5,
        fontweight="bold",
    )

    # Panel 1: Relación inversa Tamaño vs Frecuencia (Teórica, 100% y Sobrecarga)
    if fase_100:
        x100 = [d["bytes"] for d in fase_100]
        axes[0].plot(
            x100,
            [d["f_teorica"] for d in fase_100],
            marker="o",
            linestyle="--",
            linewidth=1.8,
            color="#7f7f7f",
            label="Frecuencia máxima teórica (f_teórica)",
        )
        axes[0].plot(
            x100,
            [d["frecuencia"] for d in fase_100],
            marker="s",
            linewidth=2.2,
            color="#1f77b4",
            label="Fase 100% (0.999 × f_teórica)",
        )
    if fase_sob:
        xsob = [d["bytes"] for d in fase_sob]
        axes[0].plot(
            xsob,
            [d["frecuencia"] for d in fase_sob],
            marker="^",
            linewidth=2.2,
            color="#ff7f0e",
            label="Fase sobrecarga (1.5 × f_teórica)",
        )

    axes[0].set_yscale("log")
    axes[0].set_ylabel("Frecuencia (msg/s - log)")
    axes[0].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[0].legend(loc="upper right")

    # Panel 2: Entrega en red (%) y Aplicación efectiva en Home I/O (%)
    if fase_100:
        x100 = [d["bytes"] for d in fase_100]
        axes[1].plot(
            x100,
            [d["entrega_pct"] for d in fase_100],
            marker="o",
            linewidth=2.2,
            color="#2ca02c",
            label="Entrega en red - Fase 100% (%)",
        )
        axes[1].plot(
            x100,
            [d["aplicadas_pct"] for d in fase_100],
            marker="s",
            linestyle="--",
            linewidth=1.6,
            color="#17becf",
            label="Aplicadas Home I/O - Fase 100% (%)",
        )
    if fase_sob:
        xsob = [d["bytes"] for d in fase_sob]
        axes[1].plot(
            xsob,
            [d["entrega_pct"] for d in fase_sob],
            marker="D",
            linewidth=2.2,
            color="#d62728",
            label="Entrega en red - Fase sobrecarga (%)",
        )
        axes[1].plot(
            xsob,
            [d["aplicadas_pct"] for d in fase_sob],
            marker="x",
            linestyle="--",
            linewidth=1.6,
            color="#9467bd",
            label="Aplicadas Home I/O - Fase sobrecarga (%)",
        )

    axes[1].axhline(100.0, color="#2ca02c", linestyle=":", linewidth=1.1, alpha=0.7)
    axes[1].axhline(66.7, color="#d62728", linestyle=":", linewidth=1.1, alpha=0.7, label="Teórico sobrecarga 1.5x (66.7%)")
    axes[1].set_ylim(0, 110)
    axes[1].set_ylabel("Entrega / Aplicadas (%)")
    axes[1].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[1].legend(loc="lower left", ncol=2, fontsize=8.5)

    # Panel 3: Latencia media (ms)
    if fase_100:
        axes[2].plot(
            [d["bytes"] for d in fase_100],
            [d["latencia_media"] for d in fase_100],
            marker="o",
            linewidth=2.2,
            color="#1f77b4",
            label="Latencia media - Fase 100% (ms)",
        )
    if fase_sob:
        axes[2].plot(
            [d["bytes"] for d in fase_sob],
            [d["latencia_media"] for d in fase_sob],
            marker="^",
            linewidth=2.2,
            color="#ff7f0e",
            label="Latencia media - Fase sobrecarga (ms)",
        )

    axes[2].set_ylabel("Latencia media (ms)")
    axes[2].set_xlabel("Tamaño de Payload (escala logarítmica)")
    axes[2].grid(True, which="both", linestyle=":", alpha=0.6)
    axes[2].legend(loc="upper left")

    todos_bytes = sorted({d["bytes"] for d in datos})
    axes[2].set_xscale("log")
    axes[2].set_xticks(todos_bytes)
    axes[2].xaxis.set_major_formatter(ticker.FuncFormatter(formatear_bytes))
    axes[2].xaxis.set_minor_formatter(ticker.NullFormatter())

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    destino_png = carpeta_salida / "curva_linealidad_homeio.png"
    plt.savefig(destino_png, dpi=150)
    print(f"Gráfico guardado en:        {destino_png}")
    plt.show()


if __name__ == "__main__":
    carpeta = obtener_carpeta_ejecucion()
    registros = cargar_desde_csv(carpeta)

    if not registros:
        print(f"El archivo resumen_linealidad.csv en {carpeta} está vacío.")
        sys.exit(1)

    generar_tablas(registros, carpeta)
    graficar(registros, carpeta)