import csv
import sys
from collections import defaultdict
from pathlib import Path
import matplotlib.pyplot as plt


def obtener_carpeta_ejecucion() -> Path:
    if len(sys.argv) > 1:
        ruta = Path(sys.argv[1])
        if not ruta.exists():
            raise FileNotFoundError(f"No existe la carpeta: {ruta}")
        return ruta

    base = Path("resultados/ejecuciones")
    corridas = sorted(base.glob("casa-homeio-*"))
    if not corridas:
        raise FileNotFoundError(
            "No se encontraron carpetas 'casa-homeio-*' en resultados/ejecuciones/"
        )
    return corridas[-1]


def parse_float(valor: str) -> float:
    texto = str(valor).strip().replace(",", ".")
    if "/" in texto:
        texto = texto.split("/", 1)[0].strip()
    return float(texto) if texto else 0.0


def parse_int(valor: str) -> int:
    texto = str(valor).strip().replace(",", ".")
    if "/" in texto:
        texto = texto.split("/", 1)[0].strip()
    return int(float(texto)) if texto else 0


def parse_fraccion(valor: str) -> tuple[int, int | None, str]:
    texto = str(valor).strip()
    if "/" in texto:
        num_str, den_str = texto.split("/", 1)
        num = int(float(num_str.strip().replace(",", ".")))
        den = int(float(den_str.strip().replace(",", ".")))
        return num, den, f"{num}/{den}"
    num = int(float(texto.replace(",", "."))) if texto else 0
    return num, None, str(num)


def clasificar_dispositivo(nombre: str) -> str:
    n = nombre.lower().strip()
    if n.startswith("luz") or "luces" in n:
        return "Luces"
    if n.startswith("persiana"):
        return "Persianas"
    if n.startswith("calefactor"):
        return "Calefactores"
    if n.startswith("garaje"):
        return "Garaje"
    if n.startswith("porton"):
        return "Portón"
    return "Otros"


def cargar_fases(carpeta: Path) -> list[dict]:
    csv_path = carpeta / "resumen_fases.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"No se encontró {csv_path}")

    fases = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        for idx, fila in enumerate(lector, start=1):
            nombre_fase = (
                fila.get("fase")
                or fila.get("escena")
                or fila.get("nombre")
                or f"Fase {idx}"
            ).strip()

            ordenes = parse_int(fila.get("ordenes", 0))
            recibidos = parse_int(fila.get("recibidos", 0))
            descartados = parse_int(fila.get("descartados", 0))
            aplicadas = parse_int(fila.get("ordenes_aplicadas_homeio", 0))
            en_estado, total_disp, en_estado_texto = parse_fraccion(
                fila.get("dispositivos_en_estado_pedido", "0")
            )
            lat_max = parse_float(fila.get("latencia_maxima_ms", 0.0))
            lat_med = parse_float(fila.get("latencia_media_ms", 0.0))

            denominador = total_disp if (total_disp and total_disp > 0) else ordenes
            exito_pct = (100.0 * en_estado / denominador) if denominador > 0 else 0.0

            fases.append({
                "fase": nombre_fase,
                "ordenes": ordenes,
                "recibidos": recibidos,
                "descartados": descartados,
                "aplicadas": aplicadas,
                "en_estado": en_estado,
                "en_estado_texto": en_estado_texto,
                "latencia_max": lat_max,
                "latencia_media": lat_med,
                "exito_pct": exito_pct,
            })

    return fases


def cargar_dispositivos(carpeta: Path) -> tuple[list[dict], list[dict]]:
    csv_path = carpeta / "estados_dispositivos.csv"
    if not csv_path.exists():
        return [], []

    dispositivos = []
    por_tipo = defaultdict(lambda: {"total": 0, "coinciden": 0, "perdidos": 0})

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        for fila in lector:
            nombre = fila.get("dispositivo", "").strip()
            pedido = fila.get("pedido", "").strip()
            aplicado = fila.get("aplicado", "").strip()
            coincide = fila.get("coincide", "").strip().lower() in ("true", "1", "si", "sí")
            tipo = (fila.get("tipo") or clasificar_dispositivo(nombre)).strip()

            dispositivos.append({
                "dispositivo": nombre,
                "tipo": tipo,
                "pedido": pedido,
                "aplicado": aplicado,
                "coincide": coincide,
            })

            por_tipo[tipo]["total"] += 1
            if coincide:
                por_tipo[tipo]["coinciden"] += 1
            else:
                por_tipo[tipo]["perdidos"] += 1

    resumen_tipos = []
    for tipo, cont in sorted(por_tipo.items(), key=lambda x: -x[1]["total"]):
        tot = cont["total"]
        ok = cont["coinciden"]
        err = cont["perdidos"]
        resumen_tipos.append({
            "tipo": tipo,
            "total": tot,
            "coinciden": ok,
            "perdidos": err,
            "exito_pct": (100.0 * ok / tot) if tot > 0 else 0.0,
        })

    return dispositivos, resumen_tipos


def exportar_tabla(
    encabezados: list[str],
    filas: list[list[str]],
    titulo: str,
    prefijo_archivo: str,
    carpeta_salida: Path,
    colores_fila: list[str | None] | None = None,
    ancho_fig: float = 13.5,
) -> None:
    # 1. CSV
    csv_path = carpeta_salida / f"{prefijo_archivo}.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(encabezados)
        writer.writerows(filas)

    # 2. Markdown
    md_path = carpeta_salida / f"{prefijo_archivo}.md"
    lineas_md = [
        "| " + " | ".join(encabezados) + " |",
        "| " + " | ".join(["---"] * len(encabezados)) + " |",
    ]
    for fila in filas:
        lineas_md.append("| " + " | ".join(fila) + " |")
    md_path.write_text("\n".join(lineas_md) + "\n", encoding="utf-8")

    # 3. PNG
    fig_h = max(2.2, 0.46 * (len(filas) + 2))
    fig, ax = plt.subplots(figsize=(ancho_fig, fig_h))
    ax.axis("off")
    ax.set_title(titulo, fontsize=11.5, fontweight="bold", pad=12)

    tabla = ax.table(
        cellText=filas,
        colLabels=encabezados,
        loc="center",
        cellLoc="center",
    )
    tabla.auto_set_font_size(False)
    tabla.set_fontsize(8.8)
    tabla.scale(1.0, 1.45)

    for (row, _col), cell in tabla.get_celld().items():
        if row == 0:
            cell.set_facecolor("#1f4e78")
            cell.get_text().set_color("white")
            cell.get_text().set_weight("bold")
        else:
            color = colores_fila[row - 1] if colores_fila and (row - 1) < len(colores_fila) else None
            if color:
                cell.set_facecolor(color)
            elif row % 2 == 0:
                cell.set_facecolor("#f2f4f8")

    png_path = carpeta_salida / f"{prefijo_archivo}.png"
    plt.tight_layout()
    plt.savefig(png_path, dpi=180, bbox_inches="tight")
    plt.close(fig)

    print(f"Tablas generadas ({prefijo_archivo}): .csv, .md y .png")


def generar_todas_las_tablas(
    fases: list[dict],
    resumen_tipos: list[dict],
    carpeta_salida: Path,
) -> None:
    enc_fases = [
        "Fase",
        "Órdenes",
        "Recibidos",
        "Descartados",
        "Aplicadas Home I/O",
        "En estado pedido",
        "Efectividad (%)",
        "Latencia Máx (ms)",
    ]
    filas_fases = []
    colores_fases = []
    for f in fases:
        filas_fases.append([
            f["fase"],
            str(f["ordenes"]),
            str(f["recibidos"]),
            str(f["descartados"]),
            str(f["aplicadas"]),
            f["en_estado_texto"],
            f"{f['exito_pct']:.1f}%",
            f"{f['latencia_max']:.2f}",
        ])
        if f["descartados"] > 0 and f["exito_pct"] >= 40.0:
            colores_fases.append("#fff3cd")
        elif f["descartados"] > 0:
            colores_fases.append("#f8d7da")
        else:
            colores_fases.append("#d4edda")

    exportar_tabla(
        enc_fases,
        filas_fases,
        f"Resumen de Escena Domótica Completa - Home I/O\n({carpeta_salida.name})",
        "tabla_resumen_casa",
        carpeta_salida,
        colores_fases,
        ancho_fig=13.5,
    )

    if resumen_tipos:
        enc_tipos = [
            "Tipo de Dispositivo",
            "Total",
            "Activados (Coincide)",
            "Perdidos (No coincide)",
            "Activación (%)",
        ]
        filas_tipos = []
        colores_tipos = []
        tot_d = tot_ok = tot_err = 0

        for t in resumen_tipos:
            filas_tipos.append([
                t["tipo"],
                str(t["total"]),
                str(t["coinciden"]),
                str(t["perdidos"]),
                f"{t['exito_pct']:.1f}%",
            ])
            colores_tipos.append("#fff3cd" if t["perdidos"] > 0 else "#d4edda")
            tot_d += t["total"]
            tot_ok += t["coinciden"]
            tot_err += t["perdidos"]

        exito_global = (100.0 * tot_ok / tot_d) if tot_d > 0 else 0.0
        filas_tipos.append([
            "TOTAL CASA",
            str(tot_d),
            str(tot_ok),
            str(tot_err),
            f"{exito_global:.1f}%",
        ])
        colores_tipos.append("#d9e1f2")

        exportar_tabla(
            enc_tipos,
            filas_tipos,
            f"Estado Final por Tipo de Dispositivo - Home I/O\n({carpeta_salida.name})",
            "tabla_dispositivos_casa",
            carpeta_salida,
            colores_tipos,
            ancho_fig=10.5,
        )


def graficar(
    fases: list[dict],
    resumen_tipos: list[dict],
    carpeta_salida: Path,
) -> None:
    fig = plt.figure(figsize=(11.5, 9.5))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.15])
    ax_ordenes = fig.add_subplot(gs[0, 0])
    ax_latencia = fig.add_subplot(gs[0, 1])
    ax_tipos = fig.add_subplot(gs[1, :])

    fig.suptitle(
        f"Prueba de Domótica Completa en Home I/O — Escena 'Llegué a Casa'\n({carpeta_salida.name})",
        fontsize=13,
        fontweight="bold",
    )

    # Panel Superior Izquierdo: Embudo de órdenes por fase
    nombres_fases = [f["fase"] for f in fases]
    x = list(range(len(nombres_fases)))
    ancho = 0.18

    metricas_barras = [
        ("Órdenes enviadas", [f["ordenes"] for f in fases], "#4e79a7", -1.5 * ancho),
        ("Recibidos en red", [f["recibidos"] for f in fases], "#59a14f", -0.5 * ancho),
        ("Descartados (cola)", [f["descartados"] for f in fases], "#e15759", 0.5 * ancho),
        ("En estado pedido", [f["en_estado"] for f in fases], "#f28e2b", 1.5 * ancho),
    ]

    for etiqueta, valores, color, offset in metricas_barras:
        posiciones = [i + offset for i in x]
        barras = ax_ordenes.bar(posiciones, valores, width=ancho, label=etiqueta, color=color)
        for b in barras:
            h = b.get_height()
            ax_ordenes.annotate(
                f"{int(h)}",
                xy=(b.get_x() + b.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
                fontweight="bold",
            )

    max_ord = max((f["ordenes"] for f in fases), default=52)
    ax_ordenes.set_ylim(0, max_ord * 1.25)
    ax_ordenes.set_xticks(x)
    ax_ordenes.set_xticklabels(nombres_fases)
    ax_ordenes.set_ylabel("Cantidad de órdenes / dispositivos")
    ax_ordenes.set_title("Balance de Órdenes y Activación", fontsize=10.5, fontweight="bold")
    ax_ordenes.grid(axis="y", linestyle=":", alpha=0.6)
    ax_ordenes.legend(loc="upper right", fontsize=8)

    # Panel Superior Derecho: Latencia máxima por fase
    lats = [f["latencia_max"] for f in fases]
    barras_lat = ax_latencia.bar(x, lats, width=0.42, color="#76b7b2", edgecolor="#2b5c58")
    for b in barras_lat:
        h = b.get_height()
        ax_latencia.annotate(
            f"{h:.1f} ms",
            xy=(b.get_x() + b.get_width() / 2, h),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
        )

    max_lat = max(lats, default=100.0)
    ax_latencia.set_ylim(0, max(max_lat * 1.28, 10.0))
    ax_latencia.set_xticks(x)
    ax_latencia.set_xticklabels(nombres_fases)
    ax_latencia.set_ylabel("Latencia máxima (ms)")
    ax_latencia.set_title("Latencia Máxima de Ráfaga Simultánea", fontsize=10.5, fontweight="bold")
    ax_latencia.grid(axis="y", linestyle=":", alpha=0.6)

    # Panel Inferior: Desglose apilado por tipo de actuador (Coincide vs Orden Perdida)
    if resumen_tipos:
        tipos = [t["tipo"] for t in resumen_tipos]
        ok_vals = [t["coinciden"] for t in resumen_tipos]
        err_vals = [t["perdidos"] for t in resumen_tipos]
        xt = list(range(len(tipos)))

        ax_tipos.bar(xt, ok_vals, width=0.5, label="Activado / Estado coincide", color="#2ca02c")
        ax_tipos.bar(xt, err_vals, width=0.5, bottom=ok_vals, label="Orden perdida / No coincide", color="#d62728")

        for i, (ok, err) in enumerate(zip(ok_vals, err_vals)):
            if ok > 0:
                ax_tipos.text(i, ok / 2, str(ok), ha="center", va="center", color="white", fontweight="bold", fontsize=9)
            if err > 0:
                ax_tipos.text(i, ok + err / 2, str(err), ha="center", va="center", color="white", fontweight="bold", fontsize=9)
            tot = ok + err
            pct = (100.0 * ok / tot) if tot > 0 else 0.0
            ax_tipos.text(i, tot + 0.6, f"{ok}/{tot} ({pct:.0f}%)", ha="center", va="bottom", fontsize=8.5, fontweight="bold")

        max_tot = max((t["total"] for t in resumen_tipos), default=20)
        ax_tipos.set_ylim(0, max_tot * 1.22)
        ax_tipos.set_xticks(xt)
        ax_tipos.set_xticklabels(tipos, fontsize=9.5)
        ax_tipos.set_ylabel("Cantidad de dispositivos")
        ax_tipos.set_title("Resultado por Subsistema de la Casa", fontsize=10.5, fontweight="bold")
        ax_tipos.grid(axis="y", linestyle=":", alpha=0.6)
        ax_tipos.legend(loc="upper right", fontsize=9)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    destino_png = carpeta_salida / "grafica_domotica_casa.png"
    plt.savefig(destino_png, dpi=150)
    print(f"Gráfico guardado en:        {destino_png}")
    plt.show()


if __name__ == "__main__":
    carpeta = obtener_carpeta_ejecucion()
    fases = cargar_fases(carpeta)
    _, resumen_tipos = cargar_dispositivos(carpeta)

    if not fases:
        print(f"No se encontraron datos válidos en {carpeta}")
        sys.exit(1)

    generar_todas_las_tablas(fases, resumen_tipos, carpeta)
    graficar(fases, resumen_tipos, carpeta)