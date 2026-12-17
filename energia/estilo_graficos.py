# Sistema visual de los gráficos de Planta Abierta: el único lugar con colores, fuentes y tamaños.
# Lo usan energia/grafico_linea_base.py, energia/graficos_cuaderno.py y energia/graficos_cuaderno_02b.py.
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

PALETA = {
    "fondo": "#222222",
    "texto": "#d7d7d7",
    "secundario": "#9d9d9d",     # texto secundario y ejes
    "neutra": "#6b6b6b",         # líneas neutras
    "grilla": "#3a3a3a",
    "dorado": "#c9a84c",         # una sola idea por gráfico
}
FUENTES = {
    "anotacion": "'Source Serif 4', serif",
    "etiqueta": "'Source Sans 3', sans-serif",
    "eje": "'Source Code Pro', monospace",
}
ESPACIADO_EJE = ".08em"
BANDA_OPACIDAD = ".5"
RELLENO_OPACIDAD = ".2"      # relleno entre dos series, en el color del texto
BORDE_IZQUIERDO = 12         # px desde el borde del SVG hasta el número más ancho de los ejes
ANCHO_MONO = 0.6             # avance de cada carácter de Source Code Pro, en em
ANCHO_ETIQUETA = 0.5         # em por carácter de Source Sans 3, estimado por arriba, para ubicar leyendas
PUNTEADO = "5 4"
# Bandas de la sensibilidad: se distinguen por tono, grosor y relleno, sin punteado ni otro color
BANDAS = {
    "fuera_de_turno": {"color": "texto", "trazo": 3, "relleno": ".3"},
    "en_turno": {"color": "secundario", "trazo": 2, "relleno": ".18"},
}
TEXTO_MINIMO = {"escritorio": 18, "celular": 28}
ANCHO = {"escritorio": 800, "celular": 600}
ALTO_MAXIMO_CELULAR = 900
MENOS = "−"                 # signo menos tipográfico


def numero_es(x, decimales=0):
    """Número con formato español y signo menos tipográfico: 5.920, 57,2 o −0,30."""
    texto = f"{abs(x):,.{decimales}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if x < 0 and texto.strip("0,.") != "":
        return MENOS + texto
    return texto


def coord(x):
    """Coordenada con un decimal, sin -0.0."""
    texto = f"{x:.1f}"
    return "0.0" if texto == "-0.0" else texto


def texto(x, y, contenido, tam, tipo, color, ancla="start", mayusculas=False, espaciado=True):
    contenido = contenido.upper() if mayusculas else contenido
    espaciado = f' letter-spacing="{ESPACIADO_EJE}"' if tipo == "eje" and espaciado else ""
    return (f'<text x="{coord(x)}" y="{coord(y)}" font-family="{FUENTES[tipo]}" font-size="{tam}" '
            f'fill="{color}" text-anchor="{ancla}"{espaciado}>{escape(contenido)}</text>')


def abrir_svg(ancho, alto, titulo, desc):
    """Raíz accesible, el fondo como primer elemento, <title> y <desc>."""
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" '
        f'viewBox="0 0 {ancho} {alto}" role="img" aria-labelledby="titulo desc">',
        f'<rect width="{ancho}" height="{alto}" fill="{PALETA["fondo"]}"/>',
        f'<title id="titulo">{escape(titulo)}</title>',
        f'<desc id="desc">{escape(desc)}</desc>',
    ]


def grupo_dorado(elementos):
    """Todo lo dorado de un gráfico va en un solo grupo: una sola idea."""
    return [f'<g fill="{PALETA["dorado"]}" stroke="{PALETA["dorado"]}">', *elementos, "</g>"]


# --- cajas y flechas de los diagramas ------------------------------------------

def caja(x, y, ancho, alto, color=None):
    """Caja de un diagrama. Sin color, la dorada: va dentro de grupo_dorado(), que se lo pone.

    data-caja le dice a choques() que el texto va adentro; sin esa marca, un rectángulo es una barra.
    """
    medidas = (f'<rect x="{coord(x)}" y="{coord(y)}" width="{coord(ancho)}" height="{coord(alto)}" rx="10" '
               'data-caja="1"')
    return (f'{medidas} fill-opacity=".12" stroke-width="2"/>' if color is None
            else f'{medidas} fill="none" stroke="{color}" stroke-width="1.5"/>')


def flecha(puntos, color, punta=7):
    """Línea por los puntos dados, con la punta en el último. El último tramo es horizontal o vertical."""
    (xa, ya), (xb, yb) = puntos[-2:]
    if (xa == xb) == (ya == yb):
        raise ValueError("el último tramo de una flecha tiene que ser horizontal o vertical")
    dx, dy = (xb > xa) - (xb < xa), (yb > ya) - (yb < ya)
    base = (xb - dx * punta * 1.4, yb - dy * punta * 1.4)
    trazo = " ".join(f"{coord(x)},{coord(y)}" for x, y in [*puntos[:-1], base])
    cabeza = " ".join(f"{coord(x)},{coord(y)}" for x, y in (
        (xb, yb), (base[0] + dy * punta * 0.7, base[1] + dx * punta * 0.7),
        (base[0] - dy * punta * 0.7, base[1] - dx * punta * 0.7)))
    return [f'<polyline points="{trazo}" fill="none" stroke="{color}" stroke-width="1.5"/>',
            f'<polygon points="{cabeza}" fill="{color}"/>']


# --- control de maqueta ------------------------------------------------------

ALTO_SOBRE, ALTO_BAJO = 0.75, 0.22   # alto del texto sobre y bajo su línea de base, en em
AIRE_TEXTO = 2                       # px de aire mínimo entre un texto y cualquier otro elemento
# Avance máximo de cada grupo de letras, en em, medido en Chromium con las fuentes del sitio y redondeado hacia
# arriba. Un carácter que no está en ningún grupo cuenta 1 em.
AVANCES = {
    "Source Sans 3": ((0.21, " "), (0.27, "ijlí,.:;·I"), (0.36, "ftr/()"), (0.43, "sz«»"), (0.47, "cvxy"),
                      (0.51, "aáeégk0123456789€−+FJLY"), (0.56, "bdhnñopqóuúüAÁEÉSTVXZ"), (0.63, "BCDGKPR"),
                      (0.67, "HNOÓQUÚ"), (0.83, "mwMW%")),
    "Source Serif 4": ((0.24, " "), (0.31, "ijlí,.:;·"), (0.38, "ft/()IÍJ"), (0.45, "rs"), (0.52, "aáeécz0123456789€«»"),
                       (0.6, "bdgkopqóuúüvxy−+FPSZ"), (0.65, "hnñBCELÉTY"), (0.75, "ADGKNOQRUVXÁÓÚ"), (0.98, "mwHMW%")),
}
BORDE_LIENZO = 8                     # px mínimos entre un texto y el borde del lienzo
AIRE_CAJA = 4                        # px mínimos entre un texto y el borde de la caja que lo contiene


def ancho_texto(contenido, familia, tam, espaciado=0.0):
    """Ancho estimado por arriba; las capturas en Chromium lo contrastan con las fuentes reales."""
    if "Code" in familia:
        return len(contenido) * (ANCHO_MONO + espaciado) * tam
    grupos = AVANCES[familia.split("'")[1]]
    return tam * sum(next((avance for avance, letras in grupos if c in letras), 1.0) for c in contenido)


def caja_texto(e):
    """(x0, y0, x1, y1) de un <text>, con el ancho estimado."""
    tam, x, y = (float(e.get(k)) for k in ("font-size", "x", "y"))
    ancho = ancho_texto(e.text or "", e.get("font-family"), tam,
                        float((e.get("letter-spacing") or "0").replace("em", "")))
    x0 = {"start": x, "middle": x - ancho / 2, "end": x - ancho}[e.get("text-anchor", "start")]
    return x0, y - ALTO_SOBRE * tam, x0 + ancho, y + ALTO_BAJO * tam


def _cruza(a, b, caja):
    """Si el segmento a-b toca la caja (recorte de Liang-Barsky)."""
    x0, y0, x1, y1 = caja
    dx, dy, t0, t1 = b[0] - a[0], b[1] - a[1], 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if p == 0:
            if q < 0:
                return False
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
    return t0 <= t1


def _dentro(punto, poligono):
    x, y, adentro = *punto, False
    for (xa, ya), (xb, yb) in zip(poligono, poligono[1:] + poligono[:1]):
        if (ya > y) != (yb > y) and x < (xb - xa) * (y - ya) / (yb - ya) + xa:
            adentro = not adentro
    return adentro


def _choques_de_cajas(textos, formas, cajas):
    """Textos que tocan el borde de una caja, cajas que se pisan y trazos que entran en una caja."""
    salida = []
    for nombre, (x0, y0, x1, y1) in textos:
        for a0, b0, a1, b1 in cajas:
            afuera = (x1 + AIRE_CAJA <= a0 or x0 - AIRE_CAJA >= a1 or y1 + AIRE_CAJA <= b0 or y0 - AIRE_CAJA >= b1)
            adentro = (x0 - AIRE_CAJA >= a0 and x1 + AIRE_CAJA <= a1 and y0 - AIRE_CAJA >= b0 and y1 + AIRE_CAJA <= b1)
            if not (afuera or adentro):
                salida.append(f"«{nombre}» toca el borde de una caja")
    for i, (a0, b0, a1, b1) in enumerate(cajas):
        if any(a0 < c1 and c0 < a1 and b0 < d1 and d0 < b1 for c0, d0, c1, d1 in cajas[i + 1:]):
            salida.append("dos cajas se pisan")
        interior = (a0 + AIRE_TEXTO, b0 + AIRE_TEXTO, a1 - AIRE_TEXTO, b1 - AIRE_TEXTO)
        for tipo, puntos, _ in formas:
            if any(_cruza(p, q, interior) for p, q in zip(puntos, puntos[1:])):
                salida.append(f"un elemento {tipo} entra en una caja")
    return salida


def choques(svg):
    """Textos fuera del lienzo o a menos de AIRE_TEXTO de otro texto, una línea, una curva, un relleno, una
    barra o un círculo. En un diagrama, además, lo que no respeta las cajas (data-caja): el texto va entero
    adentro o entero afuera. Lista vacía si no hay ninguno. Un elemento que no sabe medir es un error, no un silencio."""
    raiz = ET.fromstring(svg)
    ancho, alto = float(raiz.get("width")), float(raiz.get("height"))
    textos, formas, cajas = [], [], []
    for e in list(raiz.iter())[1:]:
        tipo = e.tag.split("}")[1]
        if tipo == "text":
            textos.append((e.text, caja_texto(e)))
        elif tipo in ("line", "polyline", "polygon"):
            if tipo == "line":
                puntos = [(float(e.get("x1")), float(e.get("y1"))), (float(e.get("x2")), float(e.get("y2")))]
            else:
                puntos = [tuple(map(float, p.split(","))) for p in e.get("points").split()]
            formas.append((tipo, puntos, float(e.get("stroke-width", 0)) / 2))
        elif tipo == "rect" and e is not raiz[0]:          # el primero es el fondo
            x, y = float(e.get("x")), float(e.get("y"))
            b, h = float(e.get("width")), float(e.get("height"))
            if e.get("data-caja"):
                cajas.append((x, y, x + b, y + h))
                continue
            formas.append(("polygon", [(x, y), (x + b, y), (x + b, y + h), (x, y + h)],
                           float(e.get("stroke-width", 1)) / 2))
        elif tipo == "circle":
            x, y, r = float(e.get("cx")), float(e.get("cy")), float(e.get("r"))
            formas.append(("circle", [(x, y)], r + float(e.get("stroke-width", 1)) / 2))
        elif tipo not in ("rect", "title", "desc", "g"):
            raise ValueError(f"el control de maqueta no sabe medir <{tipo}>")
    salida = []
    for i, (nombre, caja) in enumerate(textos):
        x0, y0, x1, y1 = caja
        if x0 < BORDE_LIENZO or y0 < BORDE_LIENZO or x1 > ancho - BORDE_LIENZO or y1 > alto - BORDE_LIENZO:
            salida.append(f"«{nombre}» sale del lienzo")
        for otro, (a0, b0, a1, b1) in textos[i + 1:]:
            if x0 < a1 + AIRE_TEXTO and a0 < x1 + AIRE_TEXTO and y0 < b1 + AIRE_TEXTO and b0 < y1 + AIRE_TEXTO:
                salida.append(f"«{nombre}» toca a «{otro}»")
        for tipo, puntos, medio in formas:
            m = AIRE_TEXTO + medio
            amplia = (x0 - m, y0 - m, x1 + m, y1 + m)
            segmentos = list(zip(puntos, puntos[1:])) or [(puntos[0], puntos[0])]
            if tipo == "polygon":
                segmentos.append((puntos[-1], puntos[0]))
            if (any(_cruza(a, b, amplia) for a, b in segmentos)
                    or tipo == "polygon" and _dentro(((x0 + x1) / 2, (y0 + y1) / 2), puntos)):
                salida.append(f"«{nombre}» toca un elemento {tipo}")
    return salida + _choques_de_cajas(textos, formas, cajas)
