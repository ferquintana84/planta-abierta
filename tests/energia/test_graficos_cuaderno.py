# Pruebas de energia.graficos_cuaderno sin red y sin API. Las entradas se arman en tmp_path:
# una v1 con linea_base.calcular() sobre la copia de precios de las pruebas y sus indicadores
# con indicadores.calcular(). No dependen de runs/.
import csv
import hashlib
import io
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

from core import documentador
from energia import grafico_linea_base as glb
from energia import graficos_cuaderno as g
from energia import indicadores, linea_base, yaml_estricto
from energia.estilo_graficos import (
    ALTO_MAXIMO_CELULAR, ANCHO_ETIQUETA, ANCHO_MONO, BORDE_IZQUIERDO, PALETA, RELLENO_OPACIDAD, TEXTO_MINIMO,
    numero_es,
)

RAIZ = Path(__file__).resolve().parents[2]
PRECIOS = Path(__file__).resolve().parent / "datos" / "linea_base" / "precios_omie"
NOMBRES = ["semana-precios-linea-base", "donde-va-el-costo", "dos-minimos", "que-entra-en-el-costo",
           "escalera-regulada"]
SVGS = [f"{n}{s}.svg" for n in NOMBRES for s in ("", "-celular")]
NUMERO = re.compile(r"(?<![A-Za-z\d])[−-]?\d+(?:\.\d{3})*(?:,\d+)?(?::\d{2})?")


@lru_cache(maxsize=None)
def _v1_archivos():
    return linea_base.calcular(PRECIOS)[0]


def _escribir(carpeta, archivos):
    carpeta.mkdir()
    for nombre, contenido in archivos.items():
        (carpeta / nombre).write_text(contenido, encoding="utf-8")
    return carpeta


@pytest.fixture
def entradas(tmp_path):
    v1 = _escribir(tmp_path / "linea_base_v1", _v1_archivos())
    ind = _escribir(tmp_path / "indicadores", indicadores.calcular(v1)[0])
    return v1, ind


@pytest.fixture
def salida(entradas):
    return g.calcular(*entradas)


def _csv(ruta):
    return list(csv.DictReader(io.StringIO(Path(ruta).read_text(encoding="utf-8"))))


def _textos(svg):
    return re.findall(r"<text [^>]*>([^<]*)</text>", svg)


@pytest.mark.parametrize("nombre", SVGS)
def test_estructura(salida, nombre):
    svg = salida[0][nombre]
    celular = nombre.endswith("-celular.svg")
    ancho, alto = map(int, re.search(r'<svg [^>]*width="(\d+)" height="(\d+)"', svg).groups())
    assert ancho == (600 if celular else 800)
    if celular:
        assert alto <= 900
    assert 'role="img"' in svg and "<title" in svg and "<desc" in svg
    assert svg.split("\n")[1] == f'<rect width="{ancho}" height="{alto}" fill="#222222"/>'
    assert min(int(t) for t in re.findall(r'font-size="(\d+)"', svg)) >= (28 if celular else 18)
    assert set(re.findall(r"#[0-9a-fA-F]{6}", svg)) <= set(PALETA.values())
    # Una sola idea dorada: un único grupo dorado y nada dorado fuera de él, o un único elemento dorado
    grupo = f'<g fill="{PALETA["dorado"]}" stroke="{PALETA["dorado"]}">'
    if grupo in svg:
        assert svg.count(grupo) == 1
        assert svg.replace(grupo, "").count(PALETA["dorado"]) == 0
    else:
        assert svg.count(PALETA["dorado"]) == 1
    assert 'letter-spacing=".08em"' in svg
    for fuente in ("Source Code Pro", "Source Sans 3"):
        assert fuente in svg
    # Source Serif 4 va en la anotación; dos-minimos no tiene anotación (sus textos son ejes y etiquetas)
    assert ("Source Serif 4" in svg) == (not nombre.startswith("dos-minimos"))
    # El texto no se sale por abajo
    assert max(float(y) for y in re.findall(r'<text x="[\d.]+" y="([\d.]+)"', svg)) <= alto - 8


def test_donde_va_cifras(salida, entradas):
    _, ind = entradas
    archivos, informe = salida
    filas = sorted([f for f in _csv(ind / "equipos.csv") if f["escenario"] == "lunes_a_viernes"],
                   key=lambda f: -float(f["costo_eur"]))
    valores = [t for t in _textos(archivos["donde-va-el-costo.svg"]) if t.endswith(" €")]
    assert valores == [f"{numero_es(float(f['costo_eur']))} €" for f in filas]
    mov = next(f for f in _csv(ind / "movible.csv") if f["escenario"] == "lunes_a_viernes" and f["grupo"] == "se mueve")
    nota = f"Lo que se mueve: {numero_es(float(mov['energia_pct']), 2)} % de la energía y " \
           f"{numero_es(float(mov['costo_pct']), 2)} % del costo de la semana"
    assert nota in _textos(archivos["donde-va-el-costo.svg"])
    assert numero_es(float(mov["costo_pct"]), 2) == "12,83" and numero_es(float(mov["energia_pct"]), 2) == "13,45"
    # Las barras doradas son las cuatro que se mueven
    grupo = archivos["donde-va-el-costo.svg"].split('<g fill="#c9a84c"')[1]
    assert grupo.count("<rect") == 4 + 1          # cuatro barras y la muestra de la leyenda


def test_dos_minimos_cifras(salida):
    textos = _textos(salida[0]["dos-minimos.svg"])
    assert "total 04:15 · 2,59" in textos and "OMIE 12:15 · −0,30" in textos
    assert "total 10:45 · 1,29" in textos and "OMIE 10:45 · −0,30" in textos
    celular = _textos(salida[0]["dos-minimos-celular.svg"])
    assert "total 04:15 · 2,59" in celular and "OMIE 12:15 · −0,30" in celular
    csv_ = list(csv.DictReader(io.StringIO(salida[0]["dos-minimos.csv"])))
    assert [f["inicio"] for f in csv_ if f["min_omie"] == "true"] == [
        "2026-11-19T12:15:00+01:00", "2026-11-22T10:45:00+01:00"]
    assert [f["inicio"] for f in csv_ if f["min_total"] == "true"] == [
        "2026-11-19T04:15:00+01:00", "2026-11-22T10:45:00+01:00"]


def test_que_entra_cifras(salida, entradas):
    v1, _ = entradas
    c = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))["escenarios"]["lunes_a_viernes"]["costo_eur"]
    textos = _textos(salida[0]["que-entra-en-el-costo.svg"])
    assert f"{numero_es(c['peaje'] + c['cargo'], 2)} € · {numero_es((c['peaje'] + c['cargo']) / c['total'] * 100, 1)} %" in textos
    assert f"peaje {numero_es(c['peaje'], 2)} · cargo {numero_es(c['cargo'], 2)}" in textos
    assert f"Total {numero_es(c['total'], 2)} €" in textos
    comp = yaml_estricto.leer(RAIZ / "regulados" / "componentes_precio.yaml")
    for item in comp["excluidos_pendientes_fase_2"] + comp["excluidos_no_horarios"]:
        assert item in textos


def test_escalera_cifras(salida, entradas):
    _, ind = entradas
    filas = _csv(ind / "peaje_cargo.csv")
    textos = _textos(salida[0]["escalera-regulada.svg"])
    for f in filas:
        assert numero_es(float(f["peaje_mas_cargo_eur_mwh"]), 2) in textos
    dif = next(float(f["diferencia_con_p6_eur_mwh"]) for f in filas if f["periodo"] == "P2")
    assert f"P2 paga {numero_es(dif, 2)} €/MWh más que P6 (en dorado)." in textos
    assert numero_es(dif, 2) == "25,13"
    nota = salida[1]["lista"]["escalera-regulada"]["nota"]
    assert nota == ("En noviembre (temporada media alta), los laborables tienen P2, P3 y P6; "
                    "fines de semana y festivos, P6.")
    assert nota == g.nota_periodos(RAIZ / "regulados" / "2026" / "periodos_peninsula.yaml", 11)


def test_csv_de_cada_grafico(salida):
    filas = {n: list(csv.DictReader(io.StringIO(salida[0][f"{n}.csv"]))) for n in NOMBRES}
    assert [len(filas[n]) for n in NOMBRES] == [672, 12, 192, 3, 6]


def _cifras_desde_fuentes(entradas):
    """Las cifras de los pies, recalculadas desde los CSV y los informes."""
    v1, ind = entradas
    informe_v1 = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))
    r = informe_v1["escenarios"]["lunes_a_viernes"]
    equipos = {f["equipo"]: f for f in _csv(ind / "equipos.csv") if f["escenario"] == "lunes_a_viernes"}
    mov = next(f for f in _csv(ind / "movible.csv") if f["escenario"] == "lunes_a_viernes" and f["grupo"] == "se mueve")
    opor = {o["dia"]: o for o in _csv(ind / "oportunidad.csv")}
    p2 = next(f for f in _csv(ind / "peaje_cargo.csv") if f["periodo"] == "P2")
    return {
        "semana-precios-linea-base": {numero_es(r["energia_kwh"]["total"] / 1000, 1), numero_es(r["costo_eur"]["total"], 2),
                                      "16", "22", "2026"},
        "donde-va-el-costo": {numero_es(float(mov["costo_pct"]), 2), numero_es(float(mov["energia_pct"]), 2),
                              numero_es(float(equipos["resto_sin_asignar"]["costo_pct"])
                                        + float(equipos["secaderos"]["costo_pct"]), 1)},
        "dos-minimos": {"19", opor["2026-11-19"]["inicio_min_omie"][11:16], opor["2026-11-19"]["inicio_min_total"][11:16],
                        "22", opor["2026-11-22"]["inicio_min_total"][11:16]},
        "que-entra-en-el-costo": {numero_es((r["costo_eur"]["peaje"] + r["costo_eur"]["cargo"])
                                            / r["costo_eur"]["total"] * 100, 1)},
        "escalera-regulada": {numero_es(float(p2["diferencia_con_p6_eur_mwh"]), 2)},
    }


def test_pies(salida, entradas):
    fuentes = _cifras_desde_fuentes(entradas)
    for nombre in NOMBRES:
        pie = salida[0][f"{nombre}-pie.txt"]
        assert pie.endswith("\n") and pie.count("\n") == 1
        numeros = set(NUMERO.findall(pie))
        assert numeros, nombre
        assert numeros <= fuentes[nombre], (nombre, numeros - fuentes[nombre])
        assert numeros <= set(salida[1]["lista"][nombre]["cifras"].values()), nombre
        assert set(salida[1]["lista"][nombre]["cifras"].values()) == fuentes[nombre]
    assert salida[0]["dos-minimos-pie.txt"] == (
        "El cuarto más barato del mercado no siempre es el más barato para la planta: el jueves 19 el peaje "
        "lo da vuelta (12:15 contra 04:15); el domingo 22 coinciden (10:45).\n")
    assert "Semana del 16 al 22 nov 2026: 57,2 MWh y 5.920,09 €." in salida[0]["semana-precios-linea-base-pie.txt"]


def test_misma_entrada_misma_salida(entradas):
    primero, _ = g.calcular(*entradas)
    segundo, _ = g.calcular(*entradas)
    assert len(primero) == 21
    for nombre in primero:
        assert primero[nombre].encode("utf-8") == segundo[nombre].encode("utf-8"), nombre


def test_cuaderno_01_publicado_sin_cambios(salida):
    # Huella de los 20 SVG, CSV y pies de la ejecución del 6 dic 2026, la que usó el Cuaderno 01:
    # los cambios para otros cuadernos no pueden tocarlos. informe.json queda fuera porque lleva rutas.
    h = hashlib.sha256()
    for nombre in sorted(n for n in salida[0] if n != "informe.json"):
        h.update(nombre.encode() + b"\0" + salida[0][nombre].encode())
    assert h.hexdigest() == "9e61717a358eb7c118726ed3e4d52c9123c2cad02555234c604a5906681ed310"


def test_entradas_intactas(entradas, tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    v1, ind = entradas
    antes = (g.huellas(v1), g.huellas(ind))
    carpeta = g.ejecutar(v1, ind)
    assert (g.huellas(v1), g.huellas(ind)) == antes
    assert len([p for p in carpeta.iterdir() if p.name not in ("run.json", "pasos.jsonl", "resumen.md")]) == 21


def test_frena_si_no_es_publicable_o_es_de_otra_v1(entradas):
    v1, ind = entradas
    informe = json.loads((ind / "informe.json").read_text(encoding="utf-8"))
    otro = dict(informe, linea_base=dict(informe["linea_base"], carpeta="runs/energia/otra"))
    (ind / "informe.json").write_text(json.dumps(otro), encoding="utf-8")
    with pytest.raises(g.GraficosInvalidos, match="no de"):
        g.calcular(v1, ind)
    (ind / "informe.json").write_text(json.dumps(dict(informe, publicable=False, marca="x")), encoding="utf-8")
    with pytest.raises(g.GraficosInvalidos, match="no son publicables"):
        g.calcular(v1, ind)


def test_etiquetas(tmp_path):
    ids = ["camara_masas", "resto_sin_asignar"]
    assert g.leer_etiquetas(tmp_path, ids) == {"camara_masas": "camara_masas", "resto_sin_asignar": "resto_sin_asignar"}
    (tmp_path / "etiquetas.yaml").write_text("version: 1\netiquetas:\n  camara_masas: Cámara masas\n", encoding="utf-8")
    assert g.leer_etiquetas(tmp_path, ids) == {"camara_masas": "Cámara masas", "resto_sin_asignar": "resto_sin_asignar"}
    (tmp_path / "etiquetas.yaml").write_text("version: 1\netiquetas:\n  camara_masa: X\n", encoding="utf-8")
    with pytest.raises(g.GraficosInvalidos, match="camara_masa"):
        g.leer_etiquetas(tmp_path, ids)


def test_signo_menos():
    assert numero_es(-0.3, 2) == "−0,30"
    assert numero_es(-0.001, 2) == "0,00"
    assert numero_es(5920.09, 2) == "5.920,09"


def test_grafico_de_la_linea_base_sin_cambios_salvo_el_signo():
    # Huellas fijadas después de mudar la paleta a estilo_graficos.py y pasar al signo «−».
    # Es el estilo «trabajo»: el que guarda la ejecución de la línea de base. No cambia con el estilo «publicacion».
    a = _v1_archivos()
    assert hashlib.sha256(a["grafico.svg"].encode()).hexdigest() == \
        "9a9e55c1acb26d899e15f3710c087e782aaaba147ac2f9ddc8de855ff26b7bc4"
    assert hashlib.sha256(a["grafico-celular.svg"].encode()).hexdigest() == \
        "b64cad6b99c21fbd3cf20fd49284102a362b8b8770b54972512a2194ab0cb244"


# --- semana-precios-linea-base en estilo «publicacion» ----------------------

SEMANA = {"escritorio": "semana-precios-linea-base.svg", "celular": "semana-precios-linea-base-celular.svg"}
TEXTO = re.compile(r'<text x="([\d.]+)" y="([\d.]+)" font-family="([^"]+)" font-size="(\d+)" '
                   r'fill="[^"]+" text-anchor="(\w+)"( letter-spacing="[^"]+")?>([^<]*)</text>')


def _textos_con_atributos(svg):
    return [{"x": float(x), "y": float(y), "fuente": fuente, "tam": int(tam), "ancla": ancla,
             "espaciado": bool(esp), "texto": texto} for x, y, fuente, tam, ancla, esp, texto in TEXTO.findall(svg)]


def _bloque(svg, etiqueta):
    return re.search(rf"<{etiqueta}[^>]*>.*?</{etiqueta}>", svg, re.S).group(0)


def test_trabajo_es_el_estilo_por_omision(entradas):
    datos = glb.datos_desde_ejecucion(entradas[0])
    for formato, nombre in glb.ARCHIVOS.items():
        assert glb.svg(datos, formato) == glb.svg(datos, formato, "trabajo") == _v1_archivos()[nombre]
    with pytest.raises(ValueError, match="estilo desconocido"):
        glb.svg(datos, "celular", "otro")


@pytest.mark.parametrize("formato", ["escritorio", "celular"])
def test_semana_publicacion_mismas_cifras(salida, formato):
    trabajo = _v1_archivos()[glb.ARCHIVOS[formato]]
    publicacion = salida[0][SEMANA[formato]]
    assert publicacion != trabajo
    for etiqueta in ("title", "desc"):
        assert _bloque(publicacion, etiqueta) == _bloque(trabajo, etiqueta)
    anotacion = [t["texto"] for t in _textos_con_atributos(trabajo) if "Serif" in t["fuente"]]
    assert anotacion == [t["texto"] for t in _textos_con_atributos(publicacion) if "Serif" in t["fuente"]]
    assert publicacion.count(PALETA["dorado"]) == 1


@pytest.mark.parametrize("formato", ["escritorio", "celular"])
def test_semana_publicacion_series(salida, formato):
    svg = salida[0][SEMANA[formato]]
    assert "stroke-dasharray" not in svg and "<polyline" not in svg
    omie = re.search(r'<path d="([^"]+)" fill="none" stroke="#6b6b6b" stroke-width="1.5"/>', svg)
    total = re.search(r'<path d="([^"]+)" fill="none" stroke="#9d9d9d" stroke-width="2"/>', svg)
    relleno = re.search(rf'<path d="([^"]+) Z" fill="{PALETA["texto"]}" fill-opacity="{RELLENO_OPACIDAD}" '
                        r'stroke="none"/>', svg)
    assert omie and total and relleno
    # Las dos series sobre la misma grilla de x, y el relleno va por una y vuelve por la otra
    xs = lambda d: [p.split(",")[0] for p in re.findall(r"[ML]([\d.]+,[\d.]+)", d)]
    assert xs(omie.group(1)) == xs(total.group(1))
    puntos = re.findall(r"[ML]([\d.]+,[\d.]+)", relleno.group(1))
    ida = re.findall(r"[ML]([\d.]+,[\d.]+)", total.group(1))
    vuelta = re.findall(r"[ML]([\d.]+,[\d.]+)", omie.group(1))
    assert puntos == ida + vuelta[::-1]
    # El relleno va debajo de las líneas
    assert svg.index(relleno.group(0)) < svg.index(omie.group(0)) < svg.index(total.group(0))
    # La leyenda tiene la muestra del relleno
    assert svg.count(f'fill-opacity="{RELLENO_OPACIDAD}"') == 2
    assert "Diferencia: peaje y cargo" in _textos(svg)
    # El dorado es el trazo más brillante del gráfico
    trazos = set(re.findall(r'stroke="(#[0-9a-f]{6})"', svg)) - {PALETA["dorado"]}
    assert trazos and all(_luminancia(c) < _luminancia(PALETA["dorado"]) for c in trazos)


def _luminancia(color):
    """Luminancia relativa (WCAG 2) de un color #rrggbb."""
    def canal(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g_, b = (canal(int(color[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g_ + 0.0722 * b


@pytest.mark.parametrize("formato", ["escritorio", "celular"])
def test_semana_publicacion_ejes_y_margen(salida, formato):
    textos = _textos_con_atributos(salida[0][SEMANA[formato]])
    numeros = [t for t in textos if t["ancla"] == "end"]
    assert numeros and all(re.fullmatch(r"[\d.]+", t["texto"]) for t in numeros)
    assert not any(t["espaciado"] for t in numeros)
    assert all(t["espaciado"] for t in textos if t["texto"] in ("PRECIO €/MWH", "LÍNEA DE BASE KW"))
    # Margen izquierdo = borde + número más ancho + 8 hasta el panel
    tam = TEXTO_MINIMO[formato]
    x0 = next(t["x"] for t in textos if t["texto"] == "PRECIO €/MWH")
    ancho_numero = max(len(t["texto"]) for t in numeros) * ANCHO_MONO * tam
    sobra = x0 - 8 - ancho_numero - BORDE_IZQUIERDO
    assert 0 <= sobra < 1
    # La leyenda de precio entra a lo ancho (con el ancho de etiqueta estimado por arriba)
    for t in textos:
        if "Sans" in t["fuente"]:
            assert t["x"] + len(t["texto"]) * ANCHO_ETIQUETA * tam <= glb.FORMATOS[formato]["ancho"] - 20


@pytest.mark.parametrize("formato,aire", [("escritorio", 24), ("celular", 40)])
def test_semana_publicacion_aire_y_alto(salida, formato, aire):
    svg = salida[0][SEMANA[formato]]
    alto = int(re.search(r'<svg [^>]*height="(\d+)"', svg).group(1))
    assert alto == glb.FORMATOS[formato]["alto"]
    if formato == "celular":
        assert alto <= ALTO_MAXIMO_CELULAR
    textos = _textos_con_atributos(svg)
    tam = TEXTO_MINIMO[formato]
    assert min(t["tam"] for t in textos) >= tam
    assert max(t["y"] for t in textos) + 0.3 * tam <= alto
    # Aire mínimo entre el pie del «0» del precio y la cabeza del rótulo de kW
    # (medida conservadora: 0,3 em bajo la línea de base del «0» y 1 em sobre la del rótulo)
    rotulo = next(t for t in textos if t["texto"] == "LÍNEA DE BASE KW")
    cero = min((t for t in textos if t["texto"] == "0"), key=lambda t: t["y"])
    assert (rotulo["y"] - rotulo["tam"]) - (cero["y"] + 0.3 * cero["tam"]) >= aire
