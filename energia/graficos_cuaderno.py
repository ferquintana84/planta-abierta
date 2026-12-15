# Gráficos borrador de los Cuadernos 01 y 02. Cada gráfico sale con su SVG de escritorio, su SVG de celular,
# el CSV de lo dibujado y un pie propuesto. La pieza publicada se maqueta aparte, con otra herramienta.
# Ninguna cifra a mano: todo sale de las ejecuciones de entrada y de los regulados. Ver docs/energia/graficos_cuaderno.md.
# Uso: .venv/bin/python -m energia.graficos_cuaderno runs/energia/<linea_base_v1> runs/energia/<indicadores>
#      .venv/bin/python -m energia.graficos_cuaderno --cuaderno 02 runs/energia/<sensibilidad> \
#          runs/energia/<recomendacion> runs/energia/<decision> runs/energia/<emisiones_red> runs/energia/<emisiones_planes>
import argparse
import csv
import hashlib
import io
import json
from datetime import date, datetime
from pathlib import Path

from core.documentador import Corrida
from energia import analista, decidir, emisiones_planes, emisiones_red, planes, yaml_estricto
from energia import grafico_linea_base as glb
from energia import sensibilidad as sens
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos, claves, numero
from energia.estilo_graficos import (
    ANCHO, BANDAS, PALETA, PUNTEADO, TEXTO_MINIMO, abrir_svg, choques, coord, grupo_dorado, numero_es, texto,
)

NOMBRE = "graficos_cuaderno_01"
ESCENARIO = "lunes_a_viernes"
COMPONENTES = RAIZ / "regulados" / "componentes_precio.yaml"
DIAS_MINIMOS = ("2026-11-19", "2026-11-22")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre")
MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
RESTO = "resto_sin_asignar"


class GraficosInvalidos(DatosInvalidos):
    """Las entradas de los gráficos no son las esperadas."""


# --- utilidades -------------------------------------------------------------

def _linea(x1, y1, x2, y2, color, ancho=1, punteado=False):
    p = f' stroke-dasharray="{PUNTEADO}"' if punteado else ""
    return (f'<line x1="{coord(x1)}" y1="{coord(y1)}" x2="{coord(x2)}" y2="{coord(y2)}" '
            f'stroke="{color}" stroke-width="{ancho}"{p}/>')


def _tabla(filas):
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(list(filas[0]))
    for f in filas:
        escritor.writerow([f"{v:.6f}" if isinstance(v, float) else
                           ("true" if v is True else "false" if v is False else v) for v in f.values()])
    return salida.getvalue()


def _leer_csv(ruta):
    return list(csv.DictReader(io.StringIO(Path(ruta).read_text(encoding="utf-8"))))


def _leer_json(ruta):
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def huellas(carpeta):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(carpeta).iterdir()) if p.is_file()}


def relativa(ruta):
    ruta = Path(ruta).resolve()
    try:
        return ruta.relative_to(RAIZ).as_posix()
    except ValueError:
        return ruta.as_posix()


def _hora(iso):
    return datetime.fromisoformat(iso).strftime("%H:%M")


def _dia(iso):
    return date.fromisoformat(iso[:10])


def _semana_es(desde, hasta):
    """«del 16 al 22 nov 2026» (o con los dos meses si cambia)."""
    d, h = date.fromisoformat(desde), date.fromisoformat(hasta)
    if (d.year, d.month) == (h.year, h.month):
        return f"del {d.day} al {h.day} {MESES_CORTOS[h.month - 1]} {h.year}"
    return f"del {d.day} {MESES_CORTOS[d.month - 1]} al {h.day} {MESES_CORTOS[h.month - 1]} {h.year}"


def _lista_es(elementos):
    return elementos[0] if len(elementos) == 1 else ", ".join(elementos[:-1]) + " y " + elementos[-1]


# --- entradas ---------------------------------------------------------------

def leer_etiquetas(carpeta_planta, ids):
    """Nombres para mostrar de plantas/<planta>/etiquetas.yaml (opcional); si falta uno, se usa el id."""
    ruta = Path(carpeta_planta) / "etiquetas.yaml"
    if not ruta.exists():
        return {i: i for i in ids}
    datos = yaml_estricto.leer(ruta)
    claves(datos, "etiquetas.yaml", ("version", "etiquetas"), error=GraficosInvalidos)
    numero(datos, "version", "etiquetas.yaml", minimo=1, entero=True, error=GraficosInvalidos)
    etiquetas = datos["etiquetas"]
    if not isinstance(etiquetas, dict):
        raise GraficosInvalidos("etiquetas.yaml.etiquetas: se esperaba un mapa id → nombre")
    for id_, nombre in etiquetas.items():
        if id_ not in ids:
            raise GraficosInvalidos(f"etiquetas.yaml: {id_!r} no es un equipo de la planta ni {RESTO!r}")
        if not isinstance(nombre, str) or not nombre.strip():
            raise GraficosInvalidos(f"etiquetas.yaml.etiquetas.{id_}: el nombre tiene que ser un texto no vacío")
    return {i: etiquetas.get(i, i) for i in ids}


def leer_entradas(v1, indicadores):
    v1, indicadores = Path(v1), Path(indicadores)
    informe_v1 = _leer_json(v1 / "informe.json")
    informe_ind = _leer_json(indicadores / "informe.json")
    if informe_v1.get("linea_base") != "v1":
        raise GraficosInvalidos(f"{relativa(v1)}: no es la línea de base v1")
    if not informe_ind.get("publicable"):
        raise GraficosInvalidos(f"{relativa(indicadores)}: los indicadores no son publicables "
                                f"({informe_ind.get('marca')}); no se grafican")
    if informe_ind["linea_base"]["carpeta"] != relativa(v1):
        raise GraficosInvalidos(f"{relativa(indicadores)} es de la línea de base "
                                f"{informe_ind['linea_base']['carpeta']}, no de {relativa(v1)}")
    return informe_v1, informe_ind


# --- 1. semana-precios-linea-base -------------------------------------------

def semana(v1, informe_v1):
    datos = glb.datos_desde_ejecucion(v1)
    filas = [{"inicio": f["inicio"], "eur_mwh_omie": float(f["eur_mwh_omie"]),
              "eur_mwh_total": float(f["eur_mwh_total"]), "total_kw": float(f["total_kw"]),
              "en_produccion": f["en_produccion"]} for f in _leer_csv(Path(v1) / f"curva_{ESCENARIO}.csv")]
    s = informe_v1["semana"]
    cifras = {"energia": numero_es(datos["energia_mwh"], 1), "costo": numero_es(datos["costo_eur"], 2),
              "dia_desde": str(date.fromisoformat(s["desde"]).day),
              "dia_hasta": str(date.fromisoformat(s["hasta"]).day),
              "anio": str(date.fromisoformat(s["hasta"]).year)}
    pie = ("La línea de base es el consumo de siempre: sigue a los turnos y no mira el precio, que cambia cada "
           f"cuarto de hora. Semana {_semana_es(s['desde'], s['hasta'])}: {cifras['energia']} MWh y "
           f"{cifras['costo']} €.")
    return {"escritorio": glb.svg(datos, "escritorio", "publicacion"),
            "celular": glb.svg(datos, "celular", "publicacion"),
            "csv": _tabla(filas), "pie": pie, "cifras": cifras,
            "fuentes": [f"{relativa(v1)}/curva_{ESCENARIO}.csv", f"{relativa(v1)}/informe.json"]}


# --- 2. donde-va-el-costo ---------------------------------------------------

def donde_va(indicadores, etiquetas):
    filas = [f for f in _leer_csv(Path(indicadores) / "equipos.csv") if f["escenario"] == ESCENARIO]
    filas.sort(key=lambda f: -float(f["costo_eur"]))
    mov = next(f for f in _leer_csv(Path(indicadores) / "movible.csv")
               if f["escenario"] == ESCENARIO and f["grupo"] == "se mueve")
    datos = [{"equipo": f["equipo"], "etiqueta": etiquetas[f["equipo"]], "se_mueve": f["se_mueve"],
              "costo_eur": float(f["costo_eur"]), "costo_pct": float(f["costo_pct"])} for f in filas]
    por_id = {d["equipo"]: d for d in datos}
    if RESTO not in por_id or "secaderos" not in por_id:
        raise GraficosInvalidos("equipos.csv no trae resto_sin_asignar o secaderos, que nombra el pie")
    cifras = {"energia_pct_movible": numero_es(float(mov["energia_pct"]), 2),
              "costo_pct_movible": numero_es(float(mov["costo_pct"]), 2),
              "pct_resto_y_secaderos": numero_es(por_id[RESTO]["costo_pct"] + por_id["secaderos"]["costo_pct"], 1)}
    pie = (f"El techo del ahorro lo pone lo que se puede mover sin riesgo: {cifras['costo_pct_movible']} % del "
           f"costo de la semana. El resto sin asignar y los secaderos suman el {cifras['pct_resto_y_secaderos']} %.")
    titulo = "Dónde va el costo de la semana, por equipo (lunes a viernes)"
    desc = (f"Barras horizontales del costo de la semana por equipo, de mayor a menor. {datos[0]['etiqueta']}: "
            f"{numero_es(datos[0]['costo_eur'])} €; {datos[1]['etiqueta']}: {numero_es(datos[1]['costo_eur'])} €. "
            f"Las cargas que se pueden mover, en dorado, son el {cifras['energia_pct_movible']} % de la energía "
            f"y el {cifras['costo_pct_movible']} % del costo.")
    maximo = datos[0]["costo_eur"]

    def svg(formato):
        T, W = TEXTO_MINIMO[formato], ANCHO[formato]
        if formato == "escritorio":
            alto, y0, paso, xl, xb, xv_max, alto_barra = 560, 76, 34, 236, 250, 650, 20
        else:
            alto, y0, paso, xl, xb, xv_max, alto_barra = 900, 128, 58, 20, 20, 580, 18
        s = abrir_svg(W, alto, titulo, desc)
        if formato == "escritorio":
            s.append(texto(20, 36, "Costo de la semana por equipo, € (lunes a viernes)", T, "eje",
                           PALETA["secundario"], mayusculas=True))
        else:
            s.append(texto(20, 44, "Costo por equipo, €", T, "eje", PALETA["secundario"], mayusculas=True))
            s.append(texto(20, 82, "Lunes a viernes", T, "eje", PALETA["secundario"], mayusculas=True))
        escala = (xv_max - xb) / maximo
        dorados = []
        for i, d in enumerate(datos):
            if formato == "escritorio":
                yb = y0 + i * paso
                yv = yb + 15
                s.append(texto(xl, yv, d["etiqueta"], T, "etiqueta", PALETA["texto"], "end"))
            else:
                yb = y0 + i * paso + 10
                yv = yb - 10
                s.append(texto(xl, yv, d["etiqueta"], T, "etiqueta", PALETA["texto"]))
            largo = d["costo_eur"] * escala
            rect = f'<rect x="{coord(xb)}" y="{coord(yb)}" width="{coord(largo)}" height="{alto_barra}"'
            if d["se_mueve"] == "sí":
                dorados.append(rect + "/>")
            else:
                s.append(rect + f' fill="{PALETA["neutra"]}"/>')
            valor = f"{numero_es(d['costo_eur'])} €"
            if formato == "escritorio":
                s.append(texto(xb + largo + 8, yv, valor, T, "etiqueta", PALETA["secundario"]))
            else:
                s.append(texto(W - 20, yv, valor, T, "etiqueta", PALETA["secundario"], "end"))
        ya = y0 + len(datos) * paso + (30 if formato == "escritorio" else 26)
        e, c = cifras["energia_pct_movible"], cifras["costo_pct_movible"]
        if formato == "escritorio":
            dorados.append(f'<rect x="20" y="{coord(ya - 14)}" width="28" height="14"/>')
            s.append(texto(58, ya, f"Lo que se mueve: {e} % de la energía y {c} % del costo de la semana",
                           T, "anotacion", PALETA["texto"]))
        else:
            dorados.append(f'<rect x="20" y="{coord(ya - 22)}" width="36" height="22"/>')
            s.append(texto(66, ya, f"Lo que se mueve: {e} %", T, "anotacion", PALETA["texto"]))
            s.append(texto(20, ya + 36, f"de la energía y {c} % del costo", T, "anotacion", PALETA["texto"]))
        s += grupo_dorado(dorados)
        s.append("</svg>")
        return "\n".join(s) + "\n"

    return {"escritorio": svg("escritorio"), "celular": svg("celular"), "csv": _tabla(datos),
            "pie": pie, "cifras": cifras,
            "fuentes": [f"{relativa(indicadores)}/equipos.csv", f"{relativa(indicadores)}/movible.csv"]}


# --- 3. dos-minimos ---------------------------------------------------------

def dos_minimos(v1, indicadores, dias=DIAS_MINIMOS):
    curva = _leer_csv(Path(v1) / f"curva_{ESCENARIO}.csv")
    opor = {o["dia"]: o for o in _leer_csv(Path(indicadores) / "oportunidad.csv")}
    series = {d: [f for f in curva if f["inicio"].startswith(d)] for d in dias}
    if opor[dias[0]]["coinciden"] != "false" or opor[dias[1]]["coinciden"] != "true":
        raise GraficosInvalidos("el pie de dos-minimos supone que el primer día no coincide y el segundo sí")
    filas = [{"dia": d, "inicio": f["inicio"], "eur_mwh_omie": float(f["eur_mwh_omie"]),
              "eur_mwh_total": float(f["eur_mwh_total"]), "periodo_tarifario": f["periodo_tarifario"],
              "min_omie": f["inicio"] == opor[d]["inicio_min_omie"],
              "min_total": f["inicio"] == opor[d]["inicio_min_total"]} for d in dias for f in series[d]]

    def nombre(d):
        x = _dia(d)
        return f"{DIAS[x.weekday()]} {x.day}"

    o1, o2 = opor[dias[0]], opor[dias[1]]
    cifras = {"dia": str(_dia(dias[0]).day), "hora_omie": _hora(o1["inicio_min_omie"]),
              "hora_total": _hora(o1["inicio_min_total"]), "dia2": str(_dia(dias[1]).day),
              "hora_domingo": _hora(o2["inicio_min_total"])}
    pie = (f"El cuarto más barato del mercado no siempre es el más barato para la planta: el {DIAS[_dia(dias[0]).weekday()]} "
           f"{cifras['dia']} el peaje lo da vuelta ({cifras['hora_omie']} contra {cifras['hora_total']}); el "
           f"{DIAS[_dia(dias[1]).weekday()]} {cifras['dia2']} coinciden ({cifras['hora_domingo']}).")

    def frase(o):
        return (f"OMIE más bajo a las {_hora(o['inicio_min_omie'])} ({numero_es(float(o['omie_eur_mwh']), 2)} €/MWh, "
                f"{o['periodo']}); con peaje y cargo, a las {_hora(o['inicio_min_total'])} "
                f"({numero_es(float(o['total_eur_mwh_2']), 2)} €/MWh, {o['periodo_2']})")

    titulo = f"El cuarto de hora más barato, con y sin peaje y cargo: {nombre(dias[0])} y {nombre(dias[1])}"
    desc = (f"Dos paneles de 0 a 24 h con el precio de OMIE y el precio total con peaje y cargo por cuarto de hora. "
            f"{nombre(dias[0]).capitalize()}: {frase(o1)}; no coinciden. "
            f"{nombre(dias[1]).capitalize()}: {frase(o2)}; coinciden.")
    valores = [v for d in dias for f in series[d] for v in (float(f["eur_mwh_omie"]), float(f["eur_mwh_total"]))]
    tope = -(-max(valores) // 50) * 50
    piso = min(0.0, min(valores))

    def svg(formato):
        T, W = TEXTO_MINIMO[formato], ANCHO[formato]
        if formato == "escritorio":
            alto, x0, x1, xh = 670, 64, 780, 652
            cabecera, leyenda = (36, "Precio €/MWh por cuarto de hora"), [66, 94]
            paneles = [{"titulo": 132, "filas": (160, 182), "plot": (196, 352)},
                       {"titulo": 404, "filas": (432, 454), "plot": (468, 624)}]
            ticks_y = [0, 50, 100, 150, 200, 250]
        else:
            alto, x0, x1, xh = 900, 84, 580, 870
            cabecera, leyenda = (44, "Precio €/MWh · hora"), [82, 120, 158]
            paneles = [{"titulo": 206, "filas": (244, 280), "plot": (296, 500)},
                       {"titulo": 552, "filas": (590, 626), "plot": (642, 830)}]
            ticks_y = [0, 100, 200]
        s = abrir_svg(W, alto, titulo, desc)
        s.append(texto(x0, cabecera[0], cabecera[1], T, "eje", PALETA["secundario"], mayusculas=True))
        dorados = []
        largo, r = T * 1.6, T * 0.3

        def circulo_gris(cx, cy):
            return (f'<circle cx="{coord(cx)}" cy="{coord(cy)}" r="{coord(r)}" fill="none" '
                    f'stroke="{PALETA["texto"]}" stroke-width="2"/>')

        def circulo_dorado(cx, cy):
            return f'<circle cx="{coord(cx)}" cy="{coord(cy)}" r="{coord(r)}" fill="none" stroke-width="2.5"/>'

        # leyenda
        my = leyenda[0] - T * 0.35
        s.append(_linea(x0, my, x0 + largo, my, PALETA["neutra"], 1.5))
        s.append(texto(x0 + largo + 8, leyenda[0], "OMIE", T, "etiqueta", PALETA["texto"]))
        x2 = x0 + largo + 8 + T * 3.2
        s.append(_linea(x2, my, x2 + largo, my, PALETA["secundario"], 1.5, punteado=True))
        s.append(texto(x2 + largo + 8, leyenda[0], "Con peaje y cargo", T, "etiqueta", PALETA["texto"]))
        if formato == "escritorio":
            y2 = leyenda[1]
            s.append(circulo_gris(x0 + r, y2 - T * 0.35))
            s.append(texto(x0 + 2 * r + 8, y2, "OMIE más bajo", T, "etiqueta", PALETA["texto"]))
            x3 = x0 + 2 * r + 8 + T * 7.6
            dorados.append(circulo_dorado(x3 + r, y2 - T * 0.35))
            s.append(texto(x3 + 2 * r + 8, y2, "Total con peaje y cargo, más bajo", T, "etiqueta", PALETA["texto"]))
        else:
            s.append(circulo_gris(x0 + r, leyenda[1] - T * 0.35))
            s.append(texto(x0 + 2 * r + 10, leyenda[1], "OMIE más bajo", T, "etiqueta", PALETA["texto"]))
            dorados.append(circulo_dorado(x0 + r, leyenda[2] - T * 0.35))
            s.append(texto(x0 + 2 * r + 10, leyenda[2], "Total con peaje y cargo, más bajo", T, "etiqueta",
                           PALETA["texto"]))

        for k, d in enumerate(dias):
            pan = paneles[k]
            top, bot = pan["plot"]

            def y(v, top=top, bot=bot):
                return bot - (v - piso) * (bot - top) / (tope - piso)

            def x(i):
                return x0 + (i + 0.5) * (x1 - x0) / len(series[d])

            s.append(texto(x0, pan["titulo"], nombre(d), T, "eje", PALETA["secundario"], mayusculas=True))
            for v in ticks_y:
                s.append(_linea(x0, y(v), x1, y(v), PALETA["grilla"]))
                s.append(texto(x0 - 8, y(v) + T * 0.35, numero_es(v), T, "eje", PALETA["secundario"], "end"))
            filas_d = series[d]
            for columna, color, punteado in (("eur_mwh_omie", PALETA["neutra"], False),
                                             ("eur_mwh_total", PALETA["secundario"], True)):
                puntos = " ".join(f"{coord(x(i))},{coord(y(float(f[columna])))}" for i, f in enumerate(filas_d))
                p = f' stroke-dasharray="{PUNTEADO}"' if punteado else ""
                s.append(f'<polyline points="{puntos}" fill="none" stroke="{color}" stroke-width="1.5"{p}/>')
            s.append(_linea(x0, bot, x1, bot, PALETA["neutra"]))
            o = opor[d]
            ia = next(i for i, f in enumerate(filas_d) if f["inicio"] == o["inicio_min_omie"])
            ib = next(i for i, f in enumerate(filas_d) if f["inicio"] == o["inicio_min_total"])
            va, vb = float(o["omie_eur_mwh"]), float(o["total_eur_mwh_2"])
            s.append(circulo_gris(x(ia), y(va)))
            dorados.append(circulo_dorado(x(ib), y(vb)))
            etiquetas_ = [(ib, vb, f"total {_hora(o['inicio_min_total'])} · {numero_es(vb, 2)}"),
                          (ia, va, f"OMIE {_hora(o['inicio_min_omie'])} · {numero_es(va, 2)}")]

            def tramo(i_, texto_, ancla):
                """(x del texto, desde, hasta); el ancho se estima en medio cuerpo por carácter."""
                xa, ancho = x(i_), len(texto_) * T * 0.5
                if ancla == "start":
                    return xa + 8, xa + 8, xa + 8 + ancho
                return xa - 8, xa - 8 - ancho, xa - 8

            # Orden de los dos renglones y anclaje de cada etiqueta: que entren en el ancho y que la
            # etiqueta de abajo no tape la guía de la de arriba
            opciones = [(orden, a1, a2) for orden in (etiquetas_, etiquetas_[::-1])
                        for a1 in ("start", "end") for a2 in ("start", "end")]

            def valida(orden, a1, a2):
                (i1, _, t1), (i2, _, t2) = orden
                _, d1, h1 = tramo(i1, t1, a1)
                _, d2, h2 = tramo(i2, t2, a2)
                return d1 >= 8 and d2 >= 8 and h1 <= W - 8 and h2 <= W - 8 and not d2 <= x(i1) <= h2

            orden, a1, a2 = next((o_ for o_ in opciones if valida(*o_)), opciones[0])
            for fila_y, (i_, valor, texto_), ancla in zip(pan["filas"], orden, (a1, a2)):
                xt, _, _ = tramo(i_, texto_, ancla)
                s.append(texto(xt, fila_y, texto_, T, "etiqueta", PALETA["texto"], ancla))
                s.append(_linea(x(i_), fila_y - T * 0.8, x(i_), y(valor) - r - 2, PALETA["neutra"]))
        for h in (0, 6, 12, 18, 24):
            ancla = "start" if h == 0 else ("end" if h == 24 else "middle")
            etiqueta_h = f"{h} h" if formato == "escritorio" else str(h)
            s.append(texto(x0 + h * (x1 - x0) / 24, xh, etiqueta_h, T, "eje", PALETA["secundario"], ancla))
        s += grupo_dorado(dorados)
        s.append("</svg>")
        return "\n".join(s) + "\n"

    return {"escritorio": svg("escritorio"), "celular": svg("celular"), "csv": _tabla(filas),
            "pie": pie, "cifras": cifras,
            "fuentes": [f"{relativa(v1)}/curva_{ESCENARIO}.csv", f"{relativa(indicadores)}/oportunidad.csv"]}


# --- 4. que-entra-en-el-costo -----------------------------------------------

def que_entra(v1, informe_v1):
    comp = yaml_estricto.leer(COMPONENTES)
    for clave in ("excluidos_pendientes_fase_2", "excluidos_no_horarios"):
        if comp.get(clave) != informe_v1["componentes"][clave]:
            raise GraficosInvalidos(f"componentes_precio.yaml.{clave} no coincide con el informe de la v1")
    c = informe_v1["escenarios"][ESCENARIO]["costo_eur"]
    regulado = c["peaje"] + c["cargo"]
    pct_reg = regulado / c["total"] * 100
    filas = [{"componente": n, "costo_eur": c[k], "costo_pct": c[k] / c["total"] * 100}
             for n, k in (("mercado diario de OMIE", "mercado"), ("peaje de energía", "peaje"),
                          ("cargo de energía", "cargo"))]
    cifras = {"pct": numero_es(pct_reg, 1)}
    pie = (f"Peaje y cargo son el {cifras['pct']} % del costo de la semana, pero pueden cambiar la hora que "
           "conviene; los componentes que no entran se listan al lado.")
    excluidos = comp["excluidos_pendientes_fase_2"] + comp["excluidos_no_horarios"]
    titulo = "Qué entra en el costo de la línea de base y qué queda fuera"
    desc = (f"Barra apilada del costo de la semana, {numero_es(c['total'], 2)} €: mercado diario "
            f"{numero_es(c['mercado'], 2)} € y peaje más cargo de energía {numero_es(regulado, 2)} € "
            f"({cifras['pct']} %). Quedan fuera: {', '.join(excluidos)}.")

    def svg(formato):
        T, W = TEXTO_MINIMO[formato], ANCHO[formato]
        if formato == "escritorio":
            alto, bx, bw, btop, bbot, lx = 470, 20, 90, 70, 430, 124
            s = abrir_svg(W, alto, titulo, desc)
            s.append(texto(20, 36, "Costo de la semana por componente (lunes a viernes)", T, "eje",
                           PALETA["secundario"], mayusculas=True))
        else:
            alto, bx, bw, btop, bbot, lx = 900, 20, 90, 110, 440, 124
            s = abrir_svg(W, alto, titulo, desc)
            s.append(texto(20, 44, "Costo por componente", T, "eje", PALETA["secundario"], mayusculas=True))
            s.append(texto(20, 82, "Lunes a viernes", T, "eje", PALETA["secundario"], mayusculas=True))
        escala = (bbot - btop) / c["total"]
        alto_reg = regulado * escala
        s.append(f'<rect x="{bx}" y="{coord(btop + alto_reg)}" width="{bw}" '
                 f'height="{coord(bbot - btop - alto_reg)}" fill="{PALETA["neutra"]}"/>')
        dorados = [f'<rect x="{bx}" y="{coord(btop)}" width="{bw}" height="{coord(alto_reg)}"/>']
        lin = T * 1.3
        s.append(texto(lx, btop + T, "Peaje + cargo", T, "etiqueta", PALETA["texto"]))
        s.append(texto(lx, btop + T + lin, f"{numero_es(regulado, 2)} € · {cifras['pct']} %", T, "etiqueta",
                       PALETA["secundario"]))
        s.append(texto(lx, btop + T + 2 * lin, f"peaje {numero_es(c['peaje'], 2)} · cargo {numero_es(c['cargo'], 2)}",
                       T, "etiqueta", PALETA["secundario"]))
        ym = btop + alto_reg + (bbot - btop - alto_reg) / 2
        s.append(texto(lx, ym, "Mercado diario OMIE", T, "etiqueta", PALETA["texto"]))
        s.append(texto(lx, ym + lin, f"{numero_es(c['mercado'], 2)} € · {numero_es(c['mercado'] / c['total'] * 100, 1)} %",
                       T, "etiqueta", PALETA["secundario"]))
        y_total = bbot - 4 if formato == "escritorio" else ym + 2.4 * lin
        s.append(texto(lx, y_total, f"Total {numero_es(c['total'], 2)} €", T, "anotacion", PALETA["texto"]))
        x, y = (470, 90) if formato == "escritorio" else (20, 512)
        s.append(texto(x, y, "No incluidos", T, "eje", PALETA["secundario"], mayusculas=True))
        y += lin * 1.2
        for cabecera, clave in (("Pendientes para la fase 2:", "excluidos_pendientes_fase_2"),
                                ("No dependen de la hora:", "excluidos_no_horarios")):
            s.append(texto(x, y, cabecera, T, "etiqueta", PALETA["texto"]))
            y += lin
            for item in comp[clave]:
                s.append(texto(x + T, y, item, T, "etiqueta", PALETA["secundario"]))
                y += lin
            y += lin * 0.4
        s += grupo_dorado(dorados)
        s.append("</svg>")
        return "\n".join(s) + "\n"

    return {"escritorio": svg("escritorio"), "celular": svg("celular"), "csv": _tabla(filas),
            "pie": pie, "cifras": cifras,
            "fuentes": [f"{relativa(v1)}/informe.json", relativa(COMPONENTES)]}


# --- 5. escalera-regulada ---------------------------------------------------

def nota_periodos(ruta_periodos, mes):
    """«En noviembre (temporada media alta), los laborables tienen P2, P3 y P6; fines de semana y festivos, P6.»"""
    datos = yaml_estricto.leer(ruta_periodos)
    temporada = next(t for t, meses in datos["temporadas"].items() if mes in meses)
    laborables = sorted({f["periodo"] for f in datos["laborable"][temporada]})
    return (f"En {MESES[mes - 1]} (temporada {temporada.replace('_', ' ')}), los laborables tienen "
            f"{_lista_es(laborables)}; fines de semana y festivos, {datos['no_laborable']}.")


def escalera(indicadores, informe_v1):
    filas = _leer_csv(Path(indicadores) / "peaje_cargo.csv")
    ruta_periodos = next(RAIZ / r for r in informe_v1["regulados"] if r.endswith("periodos_peninsula.yaml"))
    mes = date.fromisoformat(informe_v1["semana"]["desde"]).month
    nota = nota_periodos(ruta_periodos, mes)
    p2 = next(f for f in filas if f["periodo"] == "P2")
    p6 = next(f for f in filas if f["periodo"] == "P6")
    dif = float(p2["diferencia_con_p6_eur_mwh"])
    datos = [{"periodo": f["periodo"], "peaje_mas_cargo_eur_mwh": float(f["peaje_mas_cargo_eur_mwh"]),
              "diferencia_con_p6_eur_mwh": float(f["diferencia_con_p6_eur_mwh"])} for f in filas]
    cifras = {"dif": numero_es(dif, 2)}
    pie = (f"Solo por peaje y cargo, consumir en P2 cuesta {cifras['dif']} €/MWh más que en P6: al mediodía de un "
           "laborable, el mercado tiene que bajar más que eso para que convenga.")
    titulo = "Peaje más cargo de energía por periodo, 6.1TD, 2026"
    desc = ("Barras horizontales de peaje más cargo de energía por periodo, de P1 a P6, en €/MWh: "
            + "; ".join(f"{d['periodo']} {numero_es(d['peaje_mas_cargo_eur_mwh'], 2)}" for d in datos)
            + f". P2 paga {cifras['dif']} €/MWh más que P6. {nota}")
    maximo = max(d["peaje_mas_cargo_eur_mwh"] for d in datos)

    def svg(formato):
        T, W = TEXTO_MINIMO[formato], ANCHO[formato]
        if formato == "escritorio":
            alto, xb, xv_max, y0, paso, hb = 440, 70, 620, 80, 46, 24
        else:
            alto, xb, xv_max, y0, paso, hb = 900, 84, 440, 130, 86, 34
        s = abrir_svg(W, alto, titulo, desc)
        if formato == "escritorio":
            s.append(texto(20, 36, "Peaje + cargo de energía, €/MWh (6.1TD, 2026)", T, "eje",
                           PALETA["secundario"], mayusculas=True))
        else:
            s.append(texto(20, 44, "Peaje + cargo, €/MWh", T, "eje", PALETA["secundario"], mayusculas=True))
            s.append(texto(20, 82, "6.1TD, 2026", T, "eje", PALETA["secundario"], mayusculas=True))
        escala = (xv_max - xb) / maximo
        x6 = xb + float(p6["peaje_mas_cargo_eur_mwh"]) * escala
        dorados = []
        for i, d in enumerate(datos):
            y = y0 + i * paso
            s.append(texto(xb - 12, y + hb * 0.75, d["periodo"], T, "eje", PALETA["secundario"], "end"))
            largo = d["peaje_mas_cargo_eur_mwh"] * escala
            if d["periodo"] == "P2":
                s.append(f'<rect x="{coord(xb)}" y="{coord(y)}" width="{coord(x6 - xb)}" height="{hb}" '
                         f'fill="{PALETA["neutra"]}"/>')
                dorados.append(f'<rect x="{coord(x6)}" y="{coord(y)}" width="{coord(largo - (x6 - xb))}" height="{hb}"/>')
            else:
                s.append(f'<rect x="{coord(xb)}" y="{coord(y)}" width="{coord(largo)}" height="{hb}" '
                         f'fill="{PALETA["neutra"]}"/>')
            s.append(texto(xb + largo + 8, y + hb * 0.75, numero_es(d["peaje_mas_cargo_eur_mwh"], 2), T,
                           "etiqueta", PALETA["secundario"]))
        ytop, ybot = y0 - 10, y0 + (len(datos) - 1) * paso + hb + 10
        s.append(_linea(x6, ytop, x6, ybot, PALETA["secundario"], 1, punteado=True))
        lin = T * 1.3
        ya = ybot + (36 if formato == "escritorio" else 56)
        s.append(texto(20, ya, f"P2 paga {cifras['dif']} €/MWh más que P6 (en dorado).", T, "anotacion",
                       PALETA["texto"]))
        if formato == "escritorio":
            partes = [nota[:nota.index(";") + 1], nota[nota.index(";") + 2:]]
        else:
            partes = _partir(nota, 34)
        for k, parte in enumerate(partes, start=1):
            s.append(texto(20, ya + k * lin, parte, T, "anotacion", PALETA["texto"]))
        s += grupo_dorado(dorados)
        s.append("</svg>")
        return "\n".join(s) + "\n"

    return {"escritorio": svg("escritorio"), "celular": svg("celular"), "csv": _tabla(datos),
            "pie": pie, "cifras": cifras, "nota": nota,
            "fuentes": [f"{relativa(indicadores)}/peaje_cargo.csv", relativa(ruta_periodos)]}


def _partir(frase, largo):
    """Parte una frase en renglones de hasta largo caracteres, por palabras."""
    renglones, actual = [], ""
    for palabra in frase.split():
        if actual and len(actual) + 1 + len(palabra) > largo:
            renglones.append(actual)
            actual = palabra
        else:
            actual = f"{actual} {palabra}".strip()
    return renglones + [actual]


# --- cálculo y ejecución ----------------------------------------------------

def calcular(v1, indicadores):
    """Los 20 archivos de los gráficos y el informe, sin escribir nada."""
    v1, indicadores = Path(v1), Path(indicadores)
    antes = {"v1": huellas(v1), "indicadores": huellas(indicadores)}
    informe_v1, _ = leer_entradas(v1, indicadores)
    ids = [f["equipo"] for f in _leer_csv(indicadores / "equipos.csv") if f["escenario"] == ESCENARIO]
    carpeta_planta = RAIZ / informe_v1["planta"]["carpeta"]
    etiquetas = leer_etiquetas(carpeta_planta, ids)
    graficos = {
        "semana-precios-linea-base": semana(v1, informe_v1),
        "donde-va-el-costo": donde_va(indicadores, etiquetas),
        "dos-minimos": dos_minimos(v1, indicadores),
        "que-entra-en-el-costo": que_entra(v1, informe_v1),
        "escalera-regulada": escalera(indicadores, informe_v1),
    }
    archivos = {}
    for nombre, g in graficos.items():
        archivos[f"{nombre}.svg"] = g["escritorio"]
        archivos[f"{nombre}-celular.svg"] = g["celular"]
        archivos[f"{nombre}.csv"] = g["csv"]
        archivos[f"{nombre}-pie.txt"] = g["pie"] + "\n"
    informe = {
        "graficos": NOMBRE,
        "entradas": {"linea_base": {"carpeta": relativa(v1), "huellas": antes["v1"]},
                     "indicadores": {"carpeta": relativa(indicadores), "huellas": antes["indicadores"]},
                     "etiquetas": relativa(carpeta_planta / "etiquetas.yaml")
                     if (carpeta_planta / "etiquetas.yaml").exists() else None},
        "lista": {nombre: {"pie": g["pie"], "cifras": g["cifras"], "fuentes": g["fuentes"],
                           **({"nota": g["nota"]} if "nota" in g else {})} for nombre, g in graficos.items()},
    }
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    if huellas(v1) != antes["v1"] or huellas(indicadores) != antes["indicadores"]:
        raise GraficosInvalidos("una carpeta de entrada cambió durante el cálculo")
    return archivos, informe


def ejecutar(v1, indicadores):
    archivos, informe = calcular(v1, indicadores)
    entrada = {"linea_base": informe["entradas"]["linea_base"]["carpeta"],
               "indicadores": informe["entradas"]["indicadores"]["carpeta"]}
    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada) as corrida:
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        intactas = (huellas(v1) == informe["entradas"]["linea_base"]["huellas"]
                    and huellas(indicadores) == informe["entradas"]["indicadores"]["huellas"])
        corrida.registrar("verificar_entradas_intactas", "hecho" if intactas else "fallido",
                          salida={"intactas": intactas})
        if not intactas:
            raise GraficosInvalidos("una carpeta de entrada cambió")
        corrida.decision(f"{len(informe['lista'])} gráficos del Cuaderno 01, cada uno con su SVG de escritorio, "
                         "su SVG de celular, su CSV y su pie")
        return corrida.carpeta


# --- Cuaderno 02 --------------------------------------------------------------

NOMBRE_02 = "graficos_cuaderno_02"
CARGAS = ("camaras", "camaras_y_litio")
SIN_RECORTADA, CON_RECORTADA = "ahorro_sin_ventana_recortada_eur", "ahorro_eur"
PASO_H = 0.25
CARDINALES = ("cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete")
# Componentes que nombra el pie de la sensibilidad, como los escribe el informe
INCLUIDOS = ["mercado diario de OMIE", "peaje de energía por periodo", "cargo de energía por periodo"]
EXCLUIDOS = ["servicios de ajuste", "pagos por capacidad", "coeficientes de pérdidas", "término de potencia",
             "impuesto eléctrico", "IVA", "margen de la comercializadora"]
# Lo que el pie resume del motivo de los rechazos
MOTIVO = ("corte en horario de producción", "puertas abriéndose", "sin dato de inercia en turno")


def _exigir(condicion, que):
    """Cada afirmación de un pie se comprueba contra los datos; si no se cumple, la ejecución frena."""
    if not condicion:
        raise GraficosInvalidos(f"los datos no cumplen lo que dice el pie: {que}")


def _h(horas):
    """4,25, 3,5 o 5, sin ceros de más."""
    return f"{horas:g}".replace(".", ",")


def _fecha(iso):
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {MESES_CORTOS[d.month - 1]} {d.year}"


def _rango(desde, hasta):
    """«16 al 22 nov 2026»."""
    return _semana_es(desde, hasta).removeprefix("del ")


def _svg_controlado(partes, nombre):
    svg = "\n".join(partes) + "\n"
    malos = choques(svg)
    if malos:
        raise GraficosInvalidos(f"{nombre}: " + "; ".join(malos))
    return svg


# --- 02.1 sensibilidad-horas-de-corte ----------------------------------------

def sensibilidad(filas_curva, filas_cruce, informe, dias_recortados, desde, hasta):
    """filas_curva y filas_cruce: curva_horas.csv y cruce.csv de sensibilidad_fase_1, con todos los calendarios.

    Las curvas con litio se dibujan sin la carga de la ventana recortada: es la serie que cruza en las horas
    que se publican. La cuenta con esa carga va solo en el pie.
    """
    series = {}
    for f in filas_curva:
        if f["calendario"] == ESCENARIO:
            series.setdefault((f["r14"], f["cargas"]), []).append(
                {"h": float(f["horas_validadas_h"]), "umbral": float(f["umbral_eur"]),
                 **{c: float(f[c]) for c in (SIN_RECORTADA, CON_RECORTADA)}})
    _exigir(set(series) == {(r, c) for r in ("activa", "inactiva") for c in CARGAS}, "son cuatro curvas")
    grilla = [1 + i * PASO_H for i in range(29)]
    _exigir(all([p["h"] for p in s] == grilla for s in series.values()), "el barrido va de 1 a 8 h, de a 15 minutos")
    umbrales = {p["umbral"] for s in series.values() for p in s}
    _exigir(len(umbrales) == 1, "hay un solo umbral")
    umbral = umbrales.pop()
    incluidos, excluidos = informe["componentes"]["incluidos"], (
        informe["componentes"]["excluidos_pendientes_fase_2"] + informe["componentes"]["excluidos_no_horarios"])
    _exigir(incluidos == INCLUIDOS and excluidos == EXCLUIDOS, "los componentes del costo que se nombran")

    def cruce(r14, cargas, columna):
        sobre = [p["h"] for p in series[r14, cargas] if p[columna] >= umbral]
        _exigir(sobre == [h for h in grilla if sobre and h >= sobre[0]], "la curva que cruza el umbral no vuelve a bajar")
        return sobre[0] if sobre else None

    def maximo(r14, cargas, columna):
        return max(p[columna] for p in series[r14, cargas])

    for columna in (SIN_RECORTADA, CON_RECORTADA):
        sobre = sum(p[columna] >= umbral for c in CARGAS for p in series["activa", c])
        _exigir(sobre == 0, f"fuera de turno ninguna curva llega al umbral ({columna}: {sobre} puntos llegan)")
    h_camaras, h_litio, h_recortada = (cruce("inactiva", *x) for x in (
        ("camaras", SIN_RECORTADA), ("camaras_y_litio", SIN_RECORTADA), ("camaras_y_litio", CON_RECORTADA)))
    _exigir(None not in (h_camaras, h_litio, h_recortada), "cortando también en turno se llega al umbral")
    _exigir(h_recortada < h_litio < h_camaras, "con litio se llega antes, y antes todavía con la carga recortada")
    _exigir(all(p[SIN_RECORTADA] == p[CON_RECORTADA] for r in ("activa", "inactiva") for p in series[r, "camaras"]),
            "la ventana recortada es solo de las carretillas")
    _exigir(all(b[SIN_RECORTADA] > a[SIN_RECORTADA] for r in ("activa", "inactiva")
                for a, b in zip(series[r, "camaras"], series[r, "camaras_y_litio"])), "la mejor curva es la de litio")
    recortada = [p[CON_RECORTADA] - p[SIN_RECORTADA] for r in ("activa", "inactiva")
                 for p in series[r, "camaras_y_litio"]]
    _exigir(max(recortada) - min(recortada) < 1e-5, "la carga recortada vale lo mismo en todos los puntos")
    _exigir([date.fromisoformat(d).weekday() for d in dias_recortados] == [4],
            "la carga con la ventana recortada es la del viernes")
    tope, tope_con = maximo("activa", "camaras_y_litio", SIN_RECORTADA), maximo("activa", "camaras_y_litio", CON_RECORTADA)
    # Los mismos cruces y máximos que publicó la ejecución de sensibilidad
    publicado = {(f["r14"], f["cargas"]): f for f in filas_cruce if f["calendario"] == ESCENARIO}
    for cargas, sin, con in (("camaras", h_camaras, h_camaras), ("camaras_y_litio", h_litio, h_recortada)):
        f, g = publicado["inactiva", cargas], publicado["activa", cargas]
        _exigir((float(f["horas_cruce_sin_ventana_recortada_h"]), float(f["horas_cruce_h"])) == (sin, con)
                and g["alcanza_umbral"] == "false"
                and abs(float(g["ahorro_maximo_eur"]) - maximo("activa", cargas, CON_RECORTADA)) < 1e-5,
                f"los cruces y el máximo de cruce.csv ({cargas})")

    falta = umbral - tope
    s = date.fromisoformat(desde), date.fromisoformat(hasta)
    cifras = {"dia_desde": str(s[0].day), "dia_hasta": str(s[1].day), "anio": str(s[1].year),
              "umbral": numero_es(umbral, 2), "horas_desde": _h(grilla[0]), "horas_hasta": _h(grilla[-1]),
              "falta": numero_es(falta, 2), "horas_camaras": _h(h_camaras), "horas_litio": _h(h_litio),
              "recortada": numero_es(recortada[0], 2), "horas_con_recortada": _h(h_recortada),
              "maximo_con_recortada": numero_es(tope_con, 2)}
    c = cifras
    pie = (f"Escenarios con supuestos sin medir, no ahorro: cuánto valdría la semana ({_rango(desde, hasta)}, lunes a "
           "viernes) según las horas que las cámaras aguanten sin frío. Si solo se corta fuera de turno, ninguna de "
           f"las dos curvas llega al umbral de {c['umbral']} € entre {c['horas_desde']} y {c['horas_hasta']} h: a la "
           f"mejor le faltan {c['falta']} €. Cortando también en turno se llega con {c['horas_camaras']} h, o con "
           f"{c['horas_litio']} h si las carretillas son de litio. No se cuentan los {c['recortada']} € de correr la "
           f"carga del viernes al sábado; con ellos serían {c['horas_con_recortada']} h, y fuera de turno tampoco se "
           f"llega (máximo {c['maximo_con_recortada']} €). El costo incluye mercado diario, peaje y cargo de energía; "
           "no incluye servicios de ajuste, pagos por capacidad, pérdidas, término de potencia, impuestos ni margen "
           "de la comercializadora.")
    titulo = "Escenarios: cuánto valdría la semana según las horas de corte validadas (lunes a viernes)"
    desc = (f"Escenarios con supuestos sin medir, no un ahorro logrado. Cuatro curvas de euros por semana, de "
            f"{c['horas_desde']} a {c['horas_hasta']} horas de corte, y la línea del umbral, {c['umbral']} €. Con cortes "
            f"solo fuera de turno, cámaras solas y cámaras con litio quedan por debajo del umbral: a la mejor le faltan "
            f"{c['falta']} €, la distancia en dorado. Con cortes también en turno, lo alcanzan las cámaras solas con "
            f"{c['horas_camaras']} h y las cámaras con litio con {c['horas_litio']} h.")

    def svg(formato):
        T, W, e = TEXTO_MINIMO[formato], ANCHO[formato], formato == "escritorio"
        alto, x0, x1, arriba, abajo = (590, 62, 780, 112, 520) if e else (900, 78, 580, 196, 790)

        def x(h):
            return x0 + (h - grilla[0]) / (grilla[-1] - grilla[0]) * (x1 - x0)

        def y(v):
            return abajo - v / 180 * (abajo - arriba)

        def etiqueta(px, py, frase, ancla="start", tono="texto"):
            return texto(px, py, frase, T, "etiqueta", PALETA[tono], ancla)

        _exigir(maximo("inactiva", "camaras_y_litio", SIN_RECORTADA) <= 180, "las curvas entran en el eje de 0 a 180 €")
        p = abrir_svg(W, alto, titulo, desc)
        if e:
            p.append(texto(20, 36, "Escenarios: € por semana según horas de corte", T, "eje", PALETA["secundario"],
                           mayusculas=True))
            p.append(texto(20, 68, "Con supuestos sin medir: no es un ahorro logrado. Lunes a viernes.", T,
                           "anotacion", PALETA["texto"]))
        else:
            p.append(texto(20, 44, "Escenarios: € por semana", T, "eje", PALETA["secundario"], mayusculas=True))
            p.append(texto(20, 84, "Con supuestos sin medir:", T, "anotacion", PALETA["texto"]))
            p.append(texto(20, 120, "no es ahorro logrado. Lunes a viernes.", T, "anotacion", PALETA["texto"]))
        for v in (0, 50, 100, 150):
            p.append(_linea(x0, y(v), x1, y(v), PALETA["grilla"]))
            p.append(texto(x0 - 8, y(v) + T * 0.35, str(v), T, "eje", PALETA["secundario"], "end", espaciado=False))
        for r14, banda in (("inactiva", BANDAS["en_turno"]), ("activa", BANDAS["fuera_de_turno"])):
            color = PALETA[banda["color"]]
            curvas = [[f"{coord(x(q['h']))},{coord(y(q[SIN_RECORTADA]))}" for q in series[r14, k]] for k in CARGAS]
            p.append(f'<polygon points="{" ".join(curvas[0] + curvas[1][::-1])}" fill="{color}" '
                     f'fill-opacity="{banda["relleno"]}"/>')
            for puntos in curvas:
                p.append(f'<polyline points="{" ".join(puntos)}" fill="none" stroke="{color}" '
                         f'stroke-width="{banda["trazo"]}"/>')
        p.append(_linea(x0, y(umbral), x1, y(umbral), PALETA["texto"], 1.5))
        p.append(etiqueta(x0 + 6, y(umbral) - 10, f"Umbral {c['umbral']} €"))
        for horas, cargas in ((h_litio, "camaras_y_litio"), (h_camaras, "camaras")):
            v = next(q[SIN_RECORTADA] for q in series["inactiva", cargas] if q["h"] == horas)
            p.append(f'<circle cx="{coord(x(horas))}" cy="{coord(y(v))}" r="{5 if e else 8}" fill="{PALETA["fondo"]}" '
                     f'stroke="{PALETA["texto"]}" stroke-width="2"/>')
        rotulo_litio, rotulo_camaras = f"{c['horas_litio']} h, con litio", f"{c['horas_camaras']} h, cámaras solas"
        if e:
            p.append(etiqueta(x(h_litio) - 12, y(140), rotulo_litio, "end"))
            p.append(etiqueta(x(h_camaras) + 16, y(105), rotulo_camaras))
            p.append(etiqueta(x(4.9), y(168), "Cortes también en turno", "end", "secundario"))
            p.append(etiqueta(x(4.9), y(13), "Cortes solo fuera de turno"))
        else:
            p.append(etiqueta(x(h_litio) - 10, y(137), rotulo_litio, "end"))
            p.append(etiqueta(x1 - 15, y(103), rotulo_camaras, "end"))
            p.append(etiqueta(x0 + 6, y(170), "Cortes también en turno", tono="secundario"))
            p.append(etiqueta(x1, y(14), "Cortes solo fuera de turno", "end"))
        p.append(etiqueta(x(6.2), y(73.5), "con litio", "end"))
        p.append(etiqueta(x(5.1), y(28), "cámaras solas"))
        for horas in range(1, 9):
            p.append(texto(x(horas), abajo + T * 1.4, str(horas), T, "eje", PALETA["secundario"],
                           "end" if horas == 8 else "middle", espaciado=False))
        p.append(texto((x0 + x1) / 2, alto - (16 if e else 24), "Horas de corte validadas", T, "eje",
                       PALETA["secundario"], "middle", mayusculas=True))
        xg, grosor = x1 - 4, 3 if e else 5
        p.append(texto(xg - 16, y(88 if e else 86), f"faltan {c['falta']} €", T, "anotacion", PALETA["texto"], "end"))
        ya, yb = y(umbral) + 1, y(tope) - 2
        p += grupo_dorado([_linea_sin_color(xg, ya, xg, yb, grosor), _linea_sin_color(xg - 8, ya, xg + 4, ya, 3),
                           _linea_sin_color(xg - 8, yb, xg + 4, yb, 3)])
        p.append("</svg>")
        return _svg_controlado(p, f"sensibilidad-horas-de-corte ({formato})")

    datos = [{"cortes_en_turno": "sí" if r14 == "inactiva" else "no", "cargas": cargas, "horas_de_corte_h": q["h"],
              "escenario_eur": q[SIN_RECORTADA], "umbral_eur": umbral, "distancia_umbral_eur": q[SIN_RECORTADA] - umbral,
              "alcanza_umbral": q[SIN_RECORTADA] >= umbral}
             for r14 in ("activa", "inactiva") for cargas in CARGAS for q in series[r14, cargas]]
    return {"escritorio": svg("escritorio"), "celular": svg("celular"), "csv": _tabla(datos), "pie": pie, "cifras": cifras}


def _linea_sin_color(x1, y1, x2, y2, ancho):
    """Para el grupo dorado, que pone el color."""
    return (f'<line x1="{coord(x1)}" y1="{coord(y1)}" x2="{coord(x2)}" y2="{coord(y2)}" '
            f'stroke-width="{ancho}"/>')


# --- 02.2 la-persona-en-la-puerta --------------------------------------------

def persona(recomendaciones, decisiones, cuartos_en_turno, informe):
    """recomendaciones.csv y decisiones.csv, y por día (cuartos del corte en turno, cuartos del corte)."""
    dias = [f["dia"] for f in recomendaciones]
    _exigir([(f["dia"], f["plan"]) for f in decisiones] == [(f["dia"], f["plan"]) for f in recomendaciones]
            and [date.fromisoformat(d).weekday() for d in dias] == list(range(7)),
            "hay una decisión para cada plan propuesto, de lunes a domingo")
    _exigir(all(f["estado"] == "sale" for f in recomendaciones), "los siete días tuvieron recomendación")
    filas = [{"dia": r["dia"], "plan": r["plan"], "propuesto_eur": float(r["ahorro_eur"]), "veredicto": d["veredicto"],
              "aprobado_eur": float(r["ahorro_eur"]) if d["veredicto"] == decidir.APRUEBA else 0.0,
              "cuartos_de_corte": cuartos_en_turno[r["dia"]][1],
              "cuartos_de_corte_en_turno": cuartos_en_turno[r["dia"]][0], "motivo": d["motivo"]}
             for r, d in zip(recomendaciones, decisiones)]
    aprobadas = [f for f in filas if f["veredicto"] == decidir.APRUEBA]
    rechazadas = [f for f in filas if f["veredicto"] == decidir.RECHAZA]
    _exigir([f["dia"] for f in aprobadas] == dias[5:] and [f["dia"] for f in rechazadas] == dias[:5],
            "se aprobaron el sábado y el domingo, y se rechazaron los cinco días laborables")
    motivos = {f["motivo"] for f in rechazadas}
    _exigir(len(motivos) == 1, f"los rechazos tienen el mismo motivo (hay {len(motivos)})")
    _exigir(all(parte in next(iter(motivos)) for parte in MOTIVO), "el motivo es el que resume el pie")
    _exigir(all(f["cuartos_de_corte"] > 0 and f["cuartos_de_corte_en_turno"] == f["cuartos_de_corte"] for f in rechazadas),
            "el corte de los días rechazados cae en horario de producción")
    _exigir(not any(f["cuartos_de_corte_en_turno"] for f in aprobadas), "los cortes aprobados caen fuera de turno")
    _exigir(all(f["propuesto_eur"] > 0 for f in filas), "todos los planes propuestos ahorran")
    _exigir("nada se ejecuta sobre un equipo" in informe["no_orden"], "nada se ejecutó sobre un equipo")
    total, aprobado = sum(f["propuesto_eur"] for f in filas), sum(f["aprobado_eur"] for f in filas)
    _exigir(abs(total - informe["resumen_semana"]["ahorro_eur"]) < 1e-5, "la suma de los días es el total de la semana")
    s = date.fromisoformat(dias[0]), date.fromisoformat(dias[-1])
    cifras = {"dia_desde": str(s[0].day), "dia_hasta": str(s[1].day), "anio": str(s[1].year),
              "propuesto": numero_es(total, 2), "aprobado": numero_es(aprobado, 2)}
    pie = (f"Lo que propuso el sistema y lo que aprobó la persona, semana del {_rango(dias[0], dias[-1])} (calendario de "
           f"lunes a viernes). De {cifras['propuesto']} € calculados se aprobaron {cifras['aprobado']} €, los del sábado "
           f"y el domingo. Los {CARDINALES[len(rechazadas)]} días laborables se rechazaron por el mismo motivo: el corte "
           "caía en horario de producción, con puertas abriéndose, y no hay dato de cuánto se calienta la cámara en "
           "turno. Son ahorros calculados contra la línea de base, no medidos; el costo incluye mercado diario, peaje y "
           "cargo de energía. Nada se ejecutó sobre un equipo.")

    def nombre(d):
        x = date.fromisoformat(d)
        return f"{DIAS[x.weekday()][:3]} {x.day}"

    titulo = "Lo que propuso el sistema y lo que aprobó la persona, por día"
    desc = ("Una barra por día con el ahorro calculado del plan propuesto: "
            + "; ".join(f"{nombre(f['dia'])}, {numero_es(f['propuesto_eur'], 2)} €, {f['veredicto'][:-1]}o" for f in filas)
            + f". En dorado, lo aprobado: {cifras['aprobado']} € de {cifras['propuesto']} €.")
    mayor = max(f["propuesto_eur"] for f in filas)
    cuantos = CARDINALES[len(rechazadas)]

    def svg(formato):
        T, W, e = TEXTO_MINIMO[formato], ANCHO[formato], formato == "escritorio"
        alto, y0, paso, alto_barra, xb, xm = (500, 76, 40, 22, 90, 520) if e else (800, 130, 72, 34, 118, 390)
        p, dorados = abrir_svg(W, alto, titulo, desc), []
        if e:
            p.append(texto(20, 36, "Ahorro propuesto y aprobado, € por día", T, "eje", PALETA["secundario"], mayusculas=True))
        else:
            p.append(texto(20, 44, "Propuesto y aprobado, €", T, "eje", PALETA["secundario"], mayusculas=True))
            p.append(texto(20, 84, f"Semana {_semana_es(dias[0], dias[-1])}", T, "anotacion", PALETA["texto"]))
        for i, f in enumerate(filas):
            y, largo, si = y0 + i * paso, (xm - xb) * f["propuesto_eur"] / mayor, f["veredicto"] == decidir.APRUEBA
            yt = y + alto_barra / 2 + T * 0.33
            p.append(texto(xb - 12, yt, nombre(f["dia"]), T, "etiqueta", PALETA["texto"], "end"))
            if si:
                dorados.append(f'<rect x="{coord(xb)}" y="{coord(y)}" width="{coord(largo)}" height="{alto_barra}"/>')
            else:
                p.append(f'<rect x="{coord(xb + 1)}" y="{coord(y + 1)}" width="{coord(largo - 2)}" '
                         f'height="{alto_barra - 2}" fill="none" stroke="{PALETA["secundario"]}" stroke-width="2"/>')
            valor = numero_es(f["propuesto_eur"], 2)
            frase = f"{valor} € · {'aprobado' if si else 'rechazado'}" if e else f"{valor} {'sí' if si else 'no'}"
            p.append(texto(xb + largo + 10, yt, frase, T, "etiqueta", PALETA["texto" if si else "secundario"]))
        y = y0 + len(filas) * paso + (34 if e else 54)
        notas = ([f"Propuesto en la semana: {cifras['propuesto']} €. Aprobado: {cifras['aprobado']} € (en dorado).",
                  f"Los {cuantos} rechazos tienen el mismo motivo: el corte cae en turno, con puertas",
                  "abriéndose y sin inercia medida."] if e else
                 [f"Aprobado: {cifras['aprobado']} € de {cifras['propuesto']} €.",
                  f"Los {cuantos} «no», por un motivo: corte", "en turno, sin inercia medida."])
        for k, nota in enumerate(notas):
            p.append(texto(20, y + k * T * 1.4, nota, T, "anotacion", PALETA["texto"]))
        p += grupo_dorado(dorados) + ["</svg>"]
        return _svg_controlado(p, f"la-persona-en-la-puerta ({formato})")

    return {"escritorio": svg("escritorio"), "celular": svg("celular"), "csv": _tabla(filas), "pie": pie, "cifras": cifras}


# --- 02.3 red-y-cortes (tabla, sin gráfico) ------------------------------------

def movimientos_elegidos(recomendaciones, curva, resultado):
    """{día: movimientos del plan propuesto}, rearmados por energia.planes."""
    por_id = {m.id(curva): m for lista in resultado["movimientos"].values() for m in lista}
    return {f["dia"]: [por_id[i] for i in f["movimientos"].split(";")] for f in recomendaciones}


def red_y_cortes(recomendaciones, elegidos, curva, intensidad, informe_emisiones, aprobados, actualizacion):
    """Tabla por día: la red durante el preenfriamiento y durante el corte, ponderada por la energía que se mueve.

    actualizacion: {"esios_consulta": iso, "redata": iso}, para citar a Red Eléctrica.
    """
    filas = []
    for r in recomendaciones:
        movimientos = elegidos[r["dia"]]
        _exigir({m.tipo for m in movimientos} == {"corte"} and len({(m.inicio_pre, m.inicio, m.fin) for m in movimientos}) == 1,
                f"el {r['dia']} las cámaras se cortan a la vez")
        sumas = {"pre": [0.0, 0.0], "corte": [0.0, 0.0]}          # kWh y kWh × intensidad
        for m in movimientos:
            for i, kw in zip(m.indices, m.kw):
                kwh = (kw - curva.kw[m.equipo][i]) * planes.CUARTO_H
                suma = sumas["pre" if i < m.inicio else "corte"]
                suma[0] += abs(kwh)
                suma[1] += abs(kwh) * intensidad[curva.filas[i]["inicio"]]
        kg = (sumas["pre"][1] - sumas["corte"][1]) / 1000
        _exigir(abs(kg + float(r["ahorro_kg"])) < 1e-5, f"los kg del {r['dia']} son los de la ejecución de emisiones")
        _exigir(sumas["pre"][0] > sumas["corte"][0], "el preenfriamiento gasta más de lo que ahorra el corte")
        m = movimientos[0]
        filas.append({"dia": r["dia"], "preenfriamiento": _hora(curva.filas[m.inicio_pre]["inicio"]),
                      "corte": _hora(curva.filas[m.inicio]["inicio"]),
                      "red_preenfriamiento_kg_co2_mwh": sumas["pre"][1] / sumas["pre"][0],
                      "red_corte_kg_co2_mwh": sumas["corte"][1] / sumas["corte"][0],
                      "ahorro_eur": float(r["ahorro_eur"]), "kg_co2_contra_linea_de_base": kg,
                      "aprobado": r["dia"] in aprobados})
    _exigir(all(f["ahorro_eur"] > 0 for f in filas), "todos los planes propuestos abaratan el día")
    mas = [f for f in filas if f["kg_co2_contra_linea_de_base"] > 0]
    _exigir(1 < len(mas) < len(filas), "hay varios planes que emiten más, pero no todos")
    _exigir(all(f["red_corte_kg_co2_mwh"] < f["red_preenfriamiento_kg_co2_mwh"] for f in mas),
            "los días que emiten más, la red estaba más limpia durante el corte")
    resumen = informe_emisiones["resumen"][ESCENARIO]
    ahorro = -sum(f["kg_co2_contra_linea_de_base"] for f in filas)
    _exigir(ahorro > 0 and abs(ahorro - resumen["ahorro_kg"]) < 1e-5, "en la semana se emite menos")
    contraste = informe_emisiones["emisiones_red"]["contraste_redata"]
    dias_mas = [str(date.fromisoformat(f["dia"]).day) for f in mas]
    cifras = {**{f"dia_{d}": d for d in dias_mas}, "ahorro_kg": numero_es(ahorro, 2),
              "kg_linea_de_base": numero_es(resumen["kg_v1_semana"]),
              "redata_min_pct": numero_es(contraste["diferencia_min_pct"], 1),
              "redata_max_pct": numero_es(contraste["diferencia_max_pct"], 1),
              **{f"{k}_{parte}": v for k, iso in actualizacion.items()
                 for parte, v in zip(("dia", "mes", "anio"), _fecha(iso).split()) if parte != "mes"}}
    pie = (f"Los {CARDINALES[len(filas)]} planes propuestos abaratan el día, pero {CARDINALES[len(mas)]} emiten más: "
           f"{_lista_es([f'el {d}' for d in dias_mas])} la red estaba más limpia durante el corte que durante el "
           f"preenfriamiento que lo compensa. En la semana serían {cifras['ahorro_kg']} kg menos de CO₂ sobre "
           f"{cifras['kg_linea_de_base']}, si se hubieran aplicado los {CARDINALES[len(filas)]}; solo se aprobaron "
           f"{CARDINALES[len(aprobados)]}. Fuente: ESIOS, Red Eléctrica, intensidad media en tiempo real; la serie "
           f"consolidada de REData difiere entre {cifras['redata_min_pct']} % y +{cifras['redata_max_pct']} % por día en "
           f"esta semana. REData, actualizada el {_fecha(actualizacion['redata'])}; ESIOS, consultado el "
           f"{_fecha(actualizacion['esios_consulta'])}, sin fecha de actualización publicada.")
    return {"csv": _tabla(filas), "pie": pie, "cifras": cifras}


def fechas_red(carpeta_red):
    """Fechas para citar a Red Eléctrica: last-update de REData y, como ESIOS no da una, la de la consulta."""
    informe = _leer_json(Path(carpeta_red) / "informe.json")
    redata = {o["last_update"] for o in informe["originales"] if o["archivo"].startswith("original_redata")}
    esios = [o for o in informe["originales"] if o["archivo"].startswith("original_esios")]
    _exigir(len({r[:10] for r in redata if r}) == 1 and None not in redata, "REData tiene una sola fecha de actualización")
    _exigir(esios and all(o["last_update"] is None for o in esios), "ESIOS no publica fecha de actualización")
    _exigir(all(o["origen"] == "bajado" for o in esios), "ESIOS se consultó en esa ejecución")
    return {"redata": max(redata), "esios_consulta": _leer_json(Path(carpeta_red) / "run.json")["inicio"]}


# --- 02, cálculo y ejecución ----------------------------------------------------

ENTRADAS_02 = {"sensibilidad": sens.NOMBRE, "recomendacion": analista.NOMBRE, "decision": decidir.NOMBRE,
               "emisiones_red": emisiones_red.NOMBRE, "emisiones_planes": emisiones_planes.NOMBRE}


def leer_cadena(carpetas):
    """Las cinco ejecuciones, más los planes y la v1 que declaran: {nombre: {carpeta, huellas}}. Frena si no son
    de la misma cadena o si cambió alguna huella."""
    for clave, nombre in ENTRADAS_02.items():
        analista.terminada(carpetas[clave], nombre)
    run = {k: _leer_json(Path(c) / "run.json") for k, c in carpetas.items()}
    inf = {k: _leer_json(Path(carpetas[k]) / "informe.json") for k in ("sensibilidad", "recomendacion", "emisiones_planes")}
    if run["sensibilidad"]["version_codigo"]["cambios_sin_commitear"] is not False:
        raise GraficosInvalidos(f"{relativa(carpetas['sensibilidad'])} se hizo con cambios sin commitear")
    s = inf["sensibilidad"]
    if not s["planes"]["base_reproduce_los_planes"] or s["reglas_de_plan"]["fallidas"]:
        raise GraficosInvalidos("la sensibilidad no reproduce los planes o tiene reglas fallidas")
    todas = {**carpetas, "planes": RAIZ / s["planes"]["carpeta"], "linea_base": RAIZ / s["linea_base"]["carpeta"]}
    cadena = {k: {"carpeta": relativa(c), "huellas": huellas(c)} for k, c in todas.items()}
    e, r, d = inf["emisiones_planes"], inf["recomendacion"], run["decision"]["entrada"]
    declaradas = [("planes", s["planes"]), ("linea_base", s["linea_base"]), ("emisiones_red", s["emisiones_red"]),
                  ("planes", e["planes"]), ("linea_base", e["linea_base"]), ("emisiones_red", e["emisiones_red"]),
                  ("planes", r["origen"]["planes"]), ("emisiones_planes", r["origen"]["emisiones_planes"]),
                  ("recomendacion", {"carpeta": d["recomendacion"], "huellas": d["huellas_recomendacion"]})]
    for clave, dicho in declaradas:
        if (dicho["carpeta"], dicho["huellas"]) != (cadena[clave]["carpeta"], cadena[clave]["huellas"]):
            raise GraficosInvalidos(f"{cadena[clave]['carpeta']} no es la que declara otra ejecución de la cadena, o cambió")
    if r["escenario"] != ESCENARIO:
        raise GraficosInvalidos(f"la recomendación es de {r['escenario']}, no de {ESCENARIO}")
    return cadena, inf


def calcular_02(carpetas):
    """Los archivos del Cuaderno 02 y su informe, sin escribir nada. carpetas: las claves de ENTRADAS_02."""
    carpetas = {k: Path(carpetas[k]) for k in ENTRADAS_02}
    cadena, inf = leer_cadena(carpetas)
    planes_ = RAIZ / cadena["planes"]["carpeta"]
    _, _, _, curvas, resultados = emisiones_planes.rearmar_planes(planes_)
    curva = curvas[ESCENARIO]
    _, intensidad = emisiones_planes.leer_red(carpetas["emisiones_red"])
    recs = _leer_csv(carpetas["recomendacion"] / "recomendaciones.csv")
    decs = _leer_csv(carpetas["decision"] / "decisiones.csv")
    elegidos = movimientos_elegidos(recs, curva, resultados[ESCENARIO])
    en_turno = {}
    for dia, movs in elegidos.items():
        cuartos = {i for m in movs for i in range(m.inicio, m.fin)}
        en_turno[dia] = (sum(curva.produce[i] for i in cuartos), len(cuartos))
    recortados = sorted({f["dia"] for f in _leer_csv(planes_ / "movimientos.csv")
                         if f["escenario"] == ESCENARIO and f["ventana_recortada_por_horizonte"] == "true"})
    aprobados = [f["dia"] for f in decs if f["veredicto"] == decidir.APRUEBA]
    ruta = {k: c["carpeta"] for k, c in cadena.items()}
    piezas = {
        "sensibilidad-horas-de-corte": {
            **sensibilidad(_leer_csv(carpetas["sensibilidad"] / "curva_horas.csv"),
                           _leer_csv(carpetas["sensibilidad"] / "cruce.csv"), inf["sensibilidad"], recortados,
                           recs[0]["dia"], recs[-1]["dia"]),
            "fuentes": [f"{ruta['sensibilidad']}/curva_horas.csv", f"{ruta['sensibilidad']}/cruce.csv",
                        f"{ruta['sensibilidad']}/informe.json", f"{ruta['planes']}/movimientos.csv"]},
        "la-persona-en-la-puerta": {
            **persona(recs, decs, en_turno, inf["recomendacion"]),
            "fuentes": [f"{ruta['recomendacion']}/recomendaciones.csv", f"{ruta['decision']}/decisiones.csv",
                        f"{ruta['linea_base']}/curva_{ESCENARIO}.csv"]},
        "red-y-cortes": {
            **red_y_cortes(recs, elegidos, curva, intensidad, inf["emisiones_planes"], aprobados,
                           fechas_red(carpetas["emisiones_red"])),
            "fuentes": [f"{ruta['emisiones_red']}/intensidad_red.csv", f"{ruta['emisiones_red']}/informe.json",
                        f"{ruta['emisiones_planes']}/informe.json", f"{ruta['recomendacion']}/recomendaciones.csv"]},
    }
    archivos = {}
    for nombre, g in piezas.items():
        if "escritorio" in g:
            archivos[f"{nombre}.svg"] = g["escritorio"]
            archivos[f"{nombre}-celular.svg"] = g["celular"]
        archivos[f"{nombre}.csv"] = g["csv"]
        archivos[f"{nombre}-pie.txt"] = g["pie"] + "\n"
    informe = {"graficos": NOMBRE_02, "entradas": cadena,
               "lista": {n: {"tipo": "gráfico" if "escritorio" in g else "tabla", "pie": g["pie"], "cifras": g["cifras"],
                             "fuentes": g["fuentes"]} for n, g in piezas.items()}}
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    comprobar_intactas(informe)
    return archivos, informe


def comprobar_intactas(informe):
    for e in informe["entradas"].values():
        if huellas(RAIZ / e["carpeta"]) != e["huellas"]:
            raise GraficosInvalidos(f"{e['carpeta']} cambió durante la ejecución")


def ejecutar_02(carpetas):
    archivos, informe = calcular_02(carpetas)
    with Corrida(linea="energia", nombre=NOMBRE_02,
                 entrada={k: e["carpeta"] for k, e in informe["entradas"].items()}) as corrida:
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        comprobar_intactas(informe)
        corrida.registrar("verificar_entradas_intactas", "hecho", salida={"intactas": True})
        corrida.decision("2 gráficos y 1 tabla del Cuaderno 02, con su CSV y su pie; cada afirmación de los pies, "
                         "comprobada contra los datos")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Gráficos borrador de los Cuadernos 01 y 02.")
    lector.add_argument("--cuaderno", choices=("01", "02"), default="01")
    lector.add_argument("carpetas", type=Path, nargs="+",
                        help="01: linea_base_v1 indicadores_linea_base_v1. 02: " + " ".join(ENTRADAS_02.values()))
    args = lector.parse_args(argumentos)
    esperadas = 2 if args.cuaderno == "01" else len(ENTRADAS_02)
    if len(args.carpetas) != esperadas:
        lector.error(f"el Cuaderno {args.cuaderno} lleva {esperadas} carpetas, no {len(args.carpetas)}")
    try:
        if args.cuaderno == "01":
            print(ejecutar(*args.carpetas))
        else:
            print(ejecutar_02(dict(zip(ENTRADAS_02, args.carpetas))))
    except DatosInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
