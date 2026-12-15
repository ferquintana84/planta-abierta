# Gráfico de la línea de base: precio arriba y consumo abajo, con el mismo eje de horas.
# Estilo «trabajo» (el de la ejecución de la línea de base, para trabajar y verificar) y estilo «publicacion»
# (el del Cuaderno, desde energia/graficos_cuaderno.py). Columnas para rehacerlo en docs/energia/linea_base.md.
# SVG escrito a mano, sin dependencias: la misma entrada da la misma salida, byte a byte.
# Uso: .venv/bin/python -m energia.grafico_linea_base runs/energia/<linea_base_v1> --comprobar
import argparse
import csv
import io
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

# El sistema visual vive en energia/estilo_graficos.py; numero_es se reexporta para quien lo importe de acá
from energia.estilo_graficos import (
    ANCHO_ETIQUETA, ANCHO_MONO, BANDA_OPACIDAD, BORDE_IZQUIERDO, ESPACIADO_EJE, FUENTES, PALETA, PUNTEADO,
    RELLENO_OPACIDAD, coord as _n, numero_es,
)

FORMATOS = {
    "escritorio": {
        "ancho": 800, "alto": 664, "texto": 18, "izquierda": 64, "derecha": 20,
        "panel_precio": (78, 300), "panel_kw": (370, 560),
        "titulo_precio": 34, "leyenda_precio": 60, "titulo_kw": 330, "leyenda_kw": 352,
        "dias_y": (590, None), "anotacion_y": (622, 648), "ticks_precio": 5, "ticks_kw": 5,
    },
    "celular": {
        "ancho": 600, "alto": 900, "texto": 28, "izquierda": 84, "derecha": 20,
        "panel_precio": (100, 330), "panel_kw": (434, 664),
        "titulo_precio": 44, "leyenda_precio": 82, "titulo_kw": 378, "leyenda_kw": 416,
        "dias_y": (704, 740), "anotacion_y": (790, 826, 862), "ticks_precio": 3, "ticks_kw": 3,
    },
}
# Estilo «publicacion»: lo que cambia sobre FORMATOS. El margen izquierdo se calcula con los números de los ejes.
# El rótulo de kW queda a 24 px o más del «0» del precio en escritorio y a 40 o más en celular, con el mismo alto.
# En celular la leyenda de precio va en dos filas.
PUBLICACION = {
    "escritorio": {
        "leyenda_precio": (60,), "panel_precio": (78, 280), "titulo_kw": 336, "leyenda_kw": 358,
        "panel_kw": (376, 560),
    },
    "celular": {
        "leyenda_precio": (82, 118), "panel_precio": (136, 346), "titulo_kw": 434, "leyenda_kw": 472,
        "panel_kw": (490, 690), "dias_y": (730, 766), "anotacion_y": (812, 848, 884),
    },
}
ESTILOS = ("trabajo", "publicacion")
SEPARACION_EJE = 8              # px entre el número de un eje y el panel
ARCHIVOS = {"escritorio": "grafico.svg", "celular": "grafico-celular.svg"}
DIAS = ("LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM")
LETRAS = ("L", "M", "X", "J", "V", "S", "D")
ESCENARIO = "lunes_a_viernes"


# --- datos ------------------------------------------------------------------

def datos_desde_textos(curva_texto, informe, escenario=ESCENARIO):
    """Series del gráfico a partir del CSV de la curva y del informe (lo mismo que queda guardado)."""
    filas = list(csv.DictReader(io.StringIO(curva_texto)))
    resumen = informe["escenarios"][escenario]
    return {
        "inicios": [datetime.fromisoformat(f["inicio"]) for f in filas],
        "omie": [float(f["eur_mwh_omie"]) for f in filas],
        "total": [float(f["eur_mwh_total"]) for f in filas],
        "kw": [float(f["total_kw"]) for f in filas],
        "produccion": [f["en_produccion"] == "1" for f in filas],
        "energia_mwh": resumen["energia_kwh"]["total"] / 1000,
        "costo_eur": resumen["costo_eur"]["total"],
        "costo_medio": resumen["costo_medio_eur_mwh"],
        "desde": informe["semana"]["desde"],
        "hasta": informe["semana"]["hasta"],
        "escenario": escenario,
    }


def datos_desde_ejecucion(carpeta, escenario=ESCENARIO):
    carpeta = Path(carpeta)
    curva = (carpeta / f"curva_{escenario}.csv").read_text(encoding="utf-8")
    informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    return datos_desde_textos(curva, informe, escenario)


# --- utilidades -------------------------------------------------------------

def _escala(minimo, maximo, a0, a1):
    return lambda v: a0 + (v - minimo) * (a1 - a0) / (maximo - minimo)


def _ticks(maximo, cantidad):
    """0 y cantidad − 1 valores redondos hasta cubrir el máximo."""
    paso_crudo = maximo / (cantidad - 1)
    for paso in (10, 20, 25, 50, 100, 150, 200, 250, 500, 1000):
        if paso >= paso_crudo:
            break
    return [paso * i for i in range(cantidad)]


def _texto(x, y, contenido, f, tipo, color, ancla="start", mayusculas=False, espaciado=True):
    contenido = contenido.upper() if mayusculas else contenido
    espaciado = f' letter-spacing="{ESPACIADO_EJE}"' if tipo == "eje" and espaciado else ""
    return (f'<text x="{_n(x)}" y="{_n(y)}" font-family="{FUENTES[tipo]}" font-size="{f["texto"]}" '
            f'fill="{color}" text-anchor="{ancla}"{espaciado}>{escape(contenido)}</text>')


def _polilinea(xs, ys, color, ancho, punteado=False):
    puntos = " ".join(f"{_n(x)},{_n(y)}" for x, y in zip(xs, ys))
    trazo = f' stroke-dasharray="{PUNTEADO}"' if punteado else ""
    return (f'<polyline points="{puntos}" fill="none" stroke="{color}" stroke-width="{ancho}"'
            f'{trazo} stroke-linejoin="round"/>')


def _escalon(x_de, ys, color, ancho, punteado=False):
    """Un tramo horizontal por cuarto de hora, unidos en vertical."""
    partes = []
    for i, y in enumerate(ys):
        partes.append(f"{'M' if i == 0 else 'L'}{_n(x_de(i))},{_n(y)}")
        partes.append(f"L{_n(x_de(i + 1))},{_n(y)}")
    trazo = f' stroke-dasharray="{PUNTEADO}"' if punteado else ""
    return (f'<path d="{" ".join(partes)}" fill="none" stroke="{color}" stroke-width="{ancho}"'
            f'{trazo}/>')


def _relleno_entre(x_de, arriba, abajo):
    """Área entre dos series en escalón sobre la misma grilla: ida por una, vuelta por la otra."""
    partes = []
    for i, y in enumerate(arriba):
        partes.append(f"{'M' if i == 0 else 'L'}{_n(x_de(i))},{_n(y)}")
        partes.append(f"L{_n(x_de(i + 1))},{_n(y)}")
    for i in reversed(range(len(abajo))):
        partes.append(f"L{_n(x_de(i + 1))},{_n(abajo[i])}")
        partes.append(f"L{_n(x_de(i))},{_n(abajo[i])}")
    return (f'<path d="{" ".join(partes)} Z" fill="{PALETA["texto"]}" fill-opacity="{RELLENO_OPACIDAD}" '
            f'stroke="none"/>')


# --- gráfico ----------------------------------------------------------------

def svg(datos, formato, estilo="trabajo"):
    if estilo not in ESTILOS:
        raise ValueError(f"estilo desconocido: {estilo!r}; se espera uno de {ESTILOS}")
    publicacion = estilo == "publicacion"
    f = FORMATOS[formato] | (PUBLICACION[formato] if publicacion else {})
    ancho, alto = f["ancho"], f["alto"]
    n = len(datos["inicios"])
    p_top, p_bot = f["panel_precio"]
    k_top, k_bot = f["panel_kw"]

    maximo_precio = max(max(datos["omie"]), max(datos["total"]))
    minimo_precio = min(0.0, min(datos["omie"]))
    ticks_p = _ticks(maximo_precio, f["ticks_precio"])
    y_p = _escala(min(minimo_precio, 0), ticks_p[-1], p_bot, p_top)
    ticks_k = _ticks(max(datos["kw"]), f["ticks_kw"])
    y_k = _escala(0, ticks_k[-1], k_bot, k_top)

    if publicacion:                                    # el número más ancho de los dos ejes, sin espaciado
        cifras = max(len(numero_es(v)) for v in ticks_p + ticks_k)
        x0 = BORDE_IZQUIERDO + math.ceil(cifras * ANCHO_MONO * f["texto"]) + SEPARACION_EJE
    else:
        x0 = f["izquierda"]
    x1 = ancho - f["derecha"]
    x_de = _escala(0, n, x0, x1)                       # índice de cuarto → x

    titulo = (f"Línea de base v1 y precio del mercado diario, del {datos['desde']} al {datos['hasta']}")
    desc = (
        f"Arriba, el precio de OMIE por cuarto de hora, entre {numero_es(min(datos['omie']), 2)} y "
        f"{numero_es(max(datos['omie']), 2)} €/MWh, y el precio total con peaje y cargo. Abajo, la línea de "
        f"base de la planta de referencia en kW, escenario lunes a viernes, entre {numero_es(min(datos['kw']), 1)} "
        f"y {numero_es(max(datos['kw']), 1)} kW, con los turnos como bandas. En la semana: "
        f"{numero_es(datos['energia_mwh'], 1)} MWh y {numero_es(datos['costo_eur'])} €; costo medio con peaje y cargo, "
        f"{numero_es(datos['costo_medio'], 1)} €/MWh."
    )
    s = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" '
        f'viewBox="0 0 {ancho} {alto}" role="img" aria-labelledby="titulo desc">',
        f'<rect width="{ancho}" height="{alto}" fill="{PALETA["fondo"]}"/>',
        f'<title id="titulo">{escape(titulo)}</title>',
        f'<desc id="desc">{escape(desc)}</desc>',
    ]

    # Panel de precio: grilla horizontal. Trabajo: OMIE lleno, total punteado en escalón.
    # Publicación: las dos en escalón y llenas; la protagonista es la banda entre ellas, el peaje y el cargo.
    s.append(_texto(x0, f["titulo_precio"], "Precio €/MWh", f, "eje", PALETA["secundario"], mayusculas=True))
    for v in ticks_p:
        y = y_p(v)
        s.append(f'<line x1="{_n(x0)}" y1="{_n(y)}" x2="{_n(x1)}" y2="{_n(y)}" '
                 f'stroke="{PALETA["grilla"]}" stroke-width="1"/>')
        s.append(_texto(x0 - SEPARACION_EJE, y + f["texto"] * 0.35, numero_es(v), f, "eje", PALETA["secundario"],
                        "end", espaciado=not publicacion))
    if publicacion:
        omie, total = [y_p(v) for v in datos["omie"]], [y_p(v) for v in datos["total"]]
        s.append(_leyenda_precio_publicacion(x0, x1, f))
        s.append(_relleno_entre(x_de, total, omie))
        s.append(_escalon(x_de, omie, PALETA["neutra"], 1.5))
        s.append(_escalon(x_de, total, PALETA["secundario"], 2))
    else:
        s.append(_leyenda_precio(x0, f["leyenda_precio"], f))
        medio = [x_de(i + 0.5) for i in range(n)]
        s.append(_polilinea(medio, [y_p(v) for v in datos["omie"]], PALETA["neutra"], 1.5))
        s.append(_escalon(x_de, [y_p(v) for v in datos["total"]], PALETA["secundario"], 1.5, punteado=True))

    # Panel de kW: bandas de turno, grilla horizontal, línea de base en dorado
    s.append(_texto(x0, f["titulo_kw"], "Línea de base kW", f, "eje", PALETA["secundario"], mayusculas=True))
    for inicio, fin in _tramos(datos["produccion"]):
        s.append(f'<rect x="{_n(x_de(inicio))}" y="{_n(k_top)}" width="{_n(x_de(fin) - x_de(inicio))}" '
                 f'height="{_n(k_bot - k_top)}" fill="{PALETA["grilla"]}" fill-opacity="{BANDA_OPACIDAD}"/>')
    for v in ticks_k:
        y = y_k(v)
        s.append(f'<line x1="{_n(x0)}" y1="{_n(y)}" x2="{_n(x1)}" y2="{_n(y)}" '
                 f'stroke="{PALETA["grilla"]}" stroke-width="1"/>')
        s.append(_texto(x0 - SEPARACION_EJE, y + f["texto"] * 0.35, numero_es(v), f, "eje", PALETA["secundario"],
                        "end", espaciado=not publicacion))
    s.append(_leyenda_kw(x0, f["leyenda_kw"], f))
    s.append(_escalon(x_de, [y_k(v) for v in datos["kw"]], PALETA["dorado"], 2))
    s.append(f'<line x1="{_n(x0)}" y1="{_n(k_bot)}" x2="{_n(x1)}" y2="{_n(k_bot)}" '
             f'stroke="{PALETA["neutra"]}" stroke-width="1"/>')

    # Eje de días, común a los dos paneles
    for i, (dia, centro) in enumerate(_dias(datos["inicios"], x_de)):
        if formato == "celular":
            s.append(_texto(centro, f["dias_y"][0], LETRAS[dia.weekday()], f, "eje", PALETA["secundario"], "middle"))
            s.append(_texto(centro, f["dias_y"][1], str(dia.day), f, "eje", PALETA["secundario"], "middle"))
        else:
            s.append(_texto(centro, f["dias_y"][0], f"{DIAS[dia.weekday()]} {dia.day}", f, "eje",
                            PALETA["secundario"], "middle"))

    # Anotación
    if formato == "celular":
        lineas = [f"{numero_es(datos['energia_mwh'], 1)} MWh y {numero_es(datos['costo_eur'])} € en la semana",
                  "costo medio con peaje y cargo:", f"{numero_es(datos['costo_medio'], 1)} €/MWh"]
    else:
        lineas = [f"{numero_es(datos['energia_mwh'], 1)} MWh y {numero_es(datos['costo_eur'])} € en la semana",
                  f"costo medio con peaje y cargo: {numero_es(datos['costo_medio'], 1)} €/MWh"]
    for y, linea in zip(f["anotacion_y"], lineas):
        s.append(_texto(x0, y, linea, f, "anotacion", PALETA["texto"]))
    s.append("</svg>")
    return "\n".join(s) + "\n"


def _leyenda_precio(x, y, f):
    largo = f["texto"] * 1.6
    medio = y - f["texto"] * 0.35
    segundo = x + largo + 8 + f["texto"] * 3.2
    return "\n".join([
        f'<line x1="{_n(x)}" y1="{_n(medio)}" x2="{_n(x + largo)}" y2="{_n(medio)}" '
        f'stroke="{PALETA["neutra"]}" stroke-width="1.5"/>',
        _texto(x + largo + 8, y, "OMIE", f, "etiqueta", PALETA["texto"]),
        f'<line x1="{_n(segundo)}" y1="{_n(medio)}" x2="{_n(segundo + largo)}" y2="{_n(medio)}" '
        f'stroke="{PALETA["secundario"]}" stroke-width="1.5" stroke-dasharray="{PUNTEADO}"/>',
        _texto(segundo + largo + 8, y, "Con peaje y cargo", f, "etiqueta", PALETA["texto"]),
    ])


def _leyenda_precio_publicacion(x0, x1, f):
    """Con peaje y cargo, OMIE y el relleno entre las dos. Lo que no entra en una fila pasa a la siguiente."""
    largo, lado = f["texto"] * 1.6, f["texto"] * 0.8
    muestras = [("Con peaje y cargo", PALETA["secundario"], 2), ("OMIE", PALETA["neutra"], 1.5),
                ("Diferencia: peaje y cargo", None, None)]
    filas = iter(f["leyenda_precio"])
    x, y = x0, next(filas)
    partes = []
    for rotulo, color, grosor in muestras:
        ocupa = largo + 8 + len(rotulo) * ANCHO_ETIQUETA * f["texto"]
        if x > x0 and x + ocupa > x1:
            x, y = x0, next(filas, None)
            if y is None:
                raise ValueError("la leyenda de precio no entra en las filas del formato")
        if color is None:
            partes.append(f'<rect x="{_n(x)}" y="{_n(y - lado)}" width="{_n(largo)}" height="{_n(lado)}" '
                          f'fill="{PALETA["texto"]}" fill-opacity="{RELLENO_OPACIDAD}"/>')
        else:
            medio = y - f["texto"] * 0.35
            partes.append(f'<line x1="{_n(x)}" y1="{_n(medio)}" x2="{_n(x + largo)}" y2="{_n(medio)}" '
                          f'stroke="{color}" stroke-width="{grosor}"/>')
        partes.append(_texto(x + largo + 8, y, rotulo, f, "etiqueta", PALETA["texto"]))
        x += ocupa + f["texto"]
    return "\n".join(partes)


def _leyenda_kw(x, y, f):
    lado = f["texto"] * 0.8
    return "\n".join([
        f'<rect x="{_n(x)}" y="{_n(y - lado)}" width="{_n(lado * 1.6)}" height="{_n(lado)}" '
        f'fill="{PALETA["grilla"]}" fill-opacity="{BANDA_OPACIDAD}" stroke="{PALETA["neutra"]}" stroke-width="1"/>',
        _texto(x + lado * 1.6 + 8, y, "Turnos (lunes a viernes)", f, "etiqueta", PALETA["texto"]),
    ])


def _tramos(produccion):
    """(índice de inicio, índice de fin) de cada tramo seguido de producción."""
    tramos, inicio = [], None
    for i, produce in enumerate(produccion + [False]):
        if produce and inicio is None:
            inicio = i
        elif not produce and inicio is not None:
            tramos.append((inicio, i))
            inicio = None
    return tramos


def _dias(inicios, x_de):
    """(día, x del centro del día) para cada día del rango."""
    por_dia = {}
    for i, t in enumerate(inicios):
        por_dia.setdefault(t.date(), []).append(i)
    return [(d, (x_de(ix[0]) + x_de(ix[-1] + 1)) / 2) for d, ix in sorted(por_dia.items())]


# --- línea de comandos ------------------------------------------------------

def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Regenera los SVG de una ejecución de la línea de base.")
    lector.add_argument("carpeta", type=Path)
    lector.add_argument("--comprobar", action="store_true",
                        help="compara con los SVG guardados, sin escribir nada")
    args = lector.parse_args(argumentos)
    datos = datos_desde_ejecucion(args.carpeta)
    iguales = True
    for formato, nombre in ARCHIVOS.items():
        nuevo = svg(datos, formato)
        if args.comprobar:
            igual = (args.carpeta / nombre).read_text(encoding="utf-8") == nuevo
            iguales &= igual
            print(f"{nombre}: {'idéntico' if igual else 'DISTINTO'}")
        else:
            print(nuevo, end="")
    return 0 if iguales else 1


if __name__ == "__main__":
    raise SystemExit(main())
