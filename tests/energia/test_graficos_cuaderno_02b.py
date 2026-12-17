# Pruebas de las piezas nuevas del Cuaderno 02 (energia.graficos_cuaderno_02b), sin red y sin API: cada pieza sobre la
# cadena sintética de test_graficos_cuaderno_02, un freno por cada afirmación de su pie y, si están las ejecuciones
# reales, la salida completa.
import copy
import json
import re
from types import SimpleNamespace

import pytest
from tests.energia.test_graficos_cuaderno_02 import REALES, _filas, entradas  # noqa: F401  (entradas es un fixture)

from energia import emisiones_planes, eval_roturas, planes
from energia import graficos_cuaderno as g
from energia import graficos_cuaderno_02b as b
from energia.calendario import RAIZ
from energia.estilo_graficos import PALETA, TEXTO_MINIMO, abrir_svg, caja, choques, flecha, texto

RUNS = RAIZ / "runs" / "energia"
LV = g.ESCENARIO
C10 = ("rechazada (intento 1: cifra escrita por el modelo: 0 1 4 | intento 2: número en palabras: dos) | "
       "rechazada (intento 1: falta el marcador {kg_co2} | intento 2: falta el marcador {ahorro_eur})")


# --- cajas y flechas --------------------------------------------------------------

def _svg(*partes):
    return "\n".join(abrir_svg(400, 200, "t", "d") + list(partes) + ["</svg>"])


HOLA = texto(50, 80, "hola", 20, "etiqueta", "#fff")


@pytest.mark.parametrize("formas,esperado", [
    ([caja(30, 50, 120, 50, "#999999")], []),                                          # adentro, con aire
    ([caja(200, 50, 120, 50, "#999999")], []),                                         # afuera
    ([caja(48, 50, 120, 50, "#999999")], ["«hola» toca el borde de una caja"]),
    ([caja(30, 50, 40, 50, "#999999")], ["«hola» toca el borde de una caja"]),          # el texto se sale
    ([caja(30, 50, 120, 50, "#999999"), caja(140, 90, 60, 50, "#999999")], ["dos cajas se pisan"]),
    (flecha([(10, 150), (200, 150)], "#999999"), []),
    (flecha([(10, 75), (200, 75)], "#999999"), ["«hola» toca un elemento polyline"]),
    ([caja(200, 50, 120, 50, "#999999"), *flecha([(150, 75), (197, 75)], "#999999")], []),
    ([caja(200, 50, 120, 50, "#999999"), *flecha([(150, 75), (230, 75)], "#999999")],
     ["un elemento polyline entra en una caja", "un elemento polygon entra en una caja"]),
])
def test_choques_de_cajas_y_flechas(formas, esperado):
    assert choques(_svg(HOLA, *formas)) == esperado


def test_una_flecha_termina_recta():
    with pytest.raises(ValueError, match="horizontal o vertical"):
        flecha([(0, 0), (10, 10)], "#999999")


# --- las piezas, sobre la cadena sintética -------------------------------------------

@pytest.fixture(scope="module")
def datos(entradas):  # noqa: F811
    cadena, inf = g.leer_cadena(entradas)
    cp = entradas["emisiones_planes"].parent / cadena["planes"]["carpeta"]
    cp = cp if cp.is_dir() else RAIZ / cadena["planes"]["carpeta"]
    _, _, _, curvas, resultados = emisiones_planes.rearmar_planes(cp)
    v1 = RAIZ / cadena["linea_base"]["carpeta"]
    _, _, _, con = planes.calcular_con_movimientos(v1)
    _, intensidad = emisiones_planes.leer_red(entradas["emisiones_red"])
    rec = entradas["recomendacion"]
    recs = _filas((rec / "recomendaciones.csv").read_text(encoding="utf-8"))
    decs = _filas((entradas["decision"] / "decisiones.csv").read_text(encoding="utf-8"))
    elegidos, fechas = g.movimientos_elegidos(recs, curvas[LV], resultados[LV]), g.fechas_red(entradas["emisiones_red"])
    red = g.red_y_cortes(recs, elegidos, curvas[LV], intensidad, inf["emisiones_planes"], [recs[5]["dia"], recs[6]["dia"]], fechas)
    evaluacion = {"comparadores": [{"casos": 12, "pasaron": 12}],
                  "casos": [{"id": f"{c}_x", "pasa": True, "repeticiones": [{"salida": {"detalle": C10}}]} for c in b.COMPRUEBA]}
    return SimpleNamespace(
        sin=resultados[LV], con=con[LV], curva=curvas[LV], recs=recs, decs=decs, elegidos=elegidos, fechas=fechas,
        red=_filas(red["csv"]), informe_planes=json.loads((cp / "informe.json").read_text(encoding="utf-8")),
        planes=_filas((cp / "planes.csv").read_text(encoding="utf-8")), evaluacion=evaluacion, hechos=b.hechos_del_repo(514),
        pasos=[json.loads(x) for x in (rec / "pasos.jsonl").read_text(encoding="utf-8").splitlines()],
        run=json.loads((rec / "run.json").read_text(encoding="utf-8")),
        mensajes=json.loads((rec / "entradas.json").read_text(encoding="utf-8")),
        roturas=[{"caso": r[0], "que_se_rompe": r[4], "archivo": r[1], "falla_el_caso": "true", "fallan_ademas": ""}
                 for r in eval_roturas.ROTURAS])


PIEZAS = {
    "embudo": lambda d: b.embudo(d.sin, d.con, d.con["resumen"]["ahorro_eur"], d.informe_planes),
    "mapa": lambda d: b.mapa(d.sin, d.curva),
    "precio_y_red": lambda d: b.precio_y_red(d.recs, d.elegidos, d.curva, d.red, d.fechas),
    "flujo": lambda d: b.flujo(d.planes, d.informe_planes, d.recs, d.decs, d.pasos),
    "verificador": lambda d: b.verificador(d.evaluacion, d.recs, d.pasos),
    "arquitectura": lambda d: b.arquitectura(d.hechos, d.evaluacion),
    "herramientas_por_fase": lambda d: b.herramientas_por_fase(d.hechos),
    "evaluacion": lambda d: b.evaluacion(d.evaluacion, d.roturas),
    "anatomia": lambda d: b.anatomia(d.run, d.pasos, d.mensajes, {"run.json": 1000}),
    "herramientas": lambda d: b.herramientas(d.hechos, d.recs, d.pasos),
}
DIBUJOS = list(PIEZAS)[:7]


def _estilo(svg, celular):
    ancho, alto = map(int, re.search(r'<svg [^>]*width="(\d+)" height="(\d+)"', svg).groups())
    assert ancho == (600 if celular else 800) and alto <= 900
    assert 'role="img"' in svg and "<title" in svg and "<desc" in svg and "stroke-dasharray" not in svg
    assert set(re.findall(r"#[0-9a-fA-F]{6}", svg)) <= set(PALETA.values())
    assert svg.count(f'<g fill="{PALETA["dorado"]}" stroke="{PALETA["dorado"]}">') == 1 and svg.count(PALETA["dorado"]) == 2
    assert min(map(int, re.findall(r'font-size="(\d+)"', svg))) >= TEXTO_MINIMO["celular" if celular else "escritorio"]
    assert choques(svg) == []


def _numeros_del_pie(pieza):
    pie = re.sub(r"fase \d", "fase", pieza["pie"])
    assert set(re.findall(r"−?\d+(?:\.\d{3})*(?:,\d+)?", pie)) <= set(pieza["cifras"].values())


@pytest.mark.parametrize("nombre", PIEZAS)
def test_pieza(datos, nombre):
    pieza = PIEZAS[nombre](datos)
    _numeros_del_pie(pieza)
    for formato in ("escritorio", "celular") if nombre in DIBUJOS else ():
        _estilo(pieza[formato], formato == "celular")


def test_una_caja_dorada_va_debajo_de_su_texto(datos):
    flujo, verificador = PIEZAS["flujo"](datos), PIEZAS["verificador"](datos)
    svg = flujo["escritorio"]
    assert svg.index(PALETA["dorado"]) < svg.index("Aprueba o rechaza")
    # el pie nombra lo dorado, y frena si la caja dorada de un SVG es otra o si el pie deja de nombrarla
    assert flujo["pie"].endswith("En dorado, la persona que decide.")
    assert verificador["pie"].endswith("En dorado, el día que sale sin recomendación.")
    for formato in ("escritorio", "celular"):
        with pytest.raises(g.GraficosInvalidos, match=f"en {formato}, la caja dorada"):
            b._con_dorado({**flujo, formato: verificador[formato]}, "persona")
    with pytest.raises(g.GraficosInvalidos, match="el pie termina diciendo"):
        b._con_dorado({**flujo, "pie": "La persona decide."}, "persona")


# --- frenos: un pie que los datos dejan de cumplir no se publica ------------------------

def _con(d, **cambios):
    return SimpleNamespace(**{**vars(d), **cambios})


def _mas_ahorro(sin, signo):
    """Copia del resultado con el signo del ahorro de los cortes cambiado por signo(movimiento)."""
    movs = {n: [SimpleNamespace(dia=m.dia, inicio=m.inicio, fin=m.fin, ahorro_eur=signo(n, m)) for m in lista]
            for n, lista in sin["movimientos"].items()}
    return {**sin, "movimientos": movs}


def _editar(filas, i, **cambios):
    filas = copy.deepcopy(filas)
    filas[i].update(cambios)
    return filas


FRENOS = [
    ("embudo", lambda d: _con(d, con=d.sin), "R14 descarta"),
    ("embudo", lambda d: _con(d, sin=d.con), "R14 es la única diferencia"),
    ("embudo", lambda d: _con(d, informe_planes={**d.informe_planes, "cortes_en_turno": False}), "sin la restricción de turno"),
    ("mapa", lambda d: _con(d, sin=_mas_ahorro(d.sin, lambda n, m: m.ahorro_eur if n != "camara_masas" else 0.0)),
     "las tres cámaras ahorran o ninguna"),
    ("mapa", lambda d: _con(d, sin=_mas_ahorro(d.sin, lambda n, m: 1.0)), "tres de cada cuatro"),
    ("precio_y_red", lambda d: _con(d, red=_editar(d.red, 0, kg_co2_contra_linea_de_base=str(
        -float(d.red[0]["kg_co2_contra_linea_de_base"])))), "la red más limpia en el corte"),
    ("precio_y_red", lambda d: _con(d, recs=_editar(d.recs, 0, ahorro_eur="9")), "dan su ahorro"),
    ("flujo", lambda d: _con(d, recs=_editar(d.recs, 0, intentos="2")), "al primer intento"),
    ("flujo", lambda d: _con(d, decs=_editar(d.decs, 0, motivo="")), "cada rechazo tiene su motivo"),
    ("flujo", lambda d: _con(d, informe_planes={**d.informe_planes, "cortes_en_turno": False}), "anteriores a la regla de turno"),
    ("verificador", lambda d: _con(d, recs=_editar(d.recs, 0, intentos="2")), "al primer intento"),
    ("verificador", lambda d: _con(d, evaluacion=json.loads(json.dumps(d.evaluacion).replace("dos)", "dos | intento 3: otro)"))),
     "cuatro rechazos"),
    ("arquitectura", lambda d: _con(d, evaluacion={**d.evaluacion, "comparadores": [{"casos": 12, "pasaron": 11}]}), "doce casos"),
    ("evaluacion", lambda d: _con(d, roturas=_editar(d.roturas, 3, falla_el_caso="false")), "hace fallar el caso"),
    ("evaluacion", lambda d: _con(d, roturas=d.roturas[:-1]), "son las de energia.eval_roturas"),
    ("anatomia", lambda d: _con(d, run={**d.run, "costo_total": 1.0}), "la suma de las llamadas"),
    ("anatomia", lambda d: _con(d, pasos=d.pasos[:-1]), "los pasos de código"),
    ("herramientas", lambda d: _con(d, hechos={**d.hechos, "python": ("3.12", "3.15")}), "3.12 a 3.14"),
    ("herramientas", lambda d: _con(d, recs=d.recs[:-1]), "una llamada por día"),
]


@pytest.mark.parametrize("pieza,cambio,mensaje", FRENOS, ids=[f"{p}-{m}" for p, _, m in FRENOS])
def test_frena(datos, pieza, cambio, mensaje):
    with pytest.raises(g.GraficosInvalidos, match=mensaje):
        PIEZAS[pieza](cambio(datos))


def test_embudo_frena_si_la_sensibilidad_dice_otra_cifra(datos):
    with pytest.raises(g.GraficosInvalidos, match="lo que dice la sensibilidad"):
        b.embudo(datos.sin, datos.con, datos.con["resumen"]["ahorro_eur"] + 0.01, datos.informe_planes)


# --- reproducibilidad ---------------------------------------------------------------

def _par(tmp, clave, archivos, informes=({}, {})):
    par = []
    for i, informe in enumerate(informes):
        c = tmp / f"{clave}_{i}"
        c.mkdir()
        run = {"inicio": f"2026-12-1{i}T10:00:00", "version_codigo": {"cambios_sin_commitear": i == 0}}
        (c / "run.json").write_text(json.dumps(run), encoding="utf-8")
        for nombre in archivos:
            (c / nombre).write_text("igual", encoding="utf-8")
        (c / "informe.json").write_text(json.dumps(informe), encoding="utf-8")
        par.append(c)
    return tuple(par)


@pytest.fixture
def pares(tmp_path):
    casos = {"comparadores": [{"casos": 12, "pasaron": 12}]}
    return {"linea_base": _par(tmp_path, "v1", ["curva_a.csv"], [{"planta": {"huellas": {"equipos.yaml": i}}} for i in "ab"]),
            "sensibilidad": _par(tmp_path, "sen", ["curva_horas.csv"]), "graficos_02": _par(tmp_path, "g", ["x.svg"]),
            "evaluacion": _par(tmp_path, "ev", [], [{**casos, "carpeta": i} for i in "ab"])}


def test_reproducibilidad(pares):
    filas = _filas(b.reproducibilidad(pares)["csv"])
    assert [f["salvedad"] for f in filas][1:3] == ["La primera, antes de guardar el código"] * 2
    assert filas[0]["primera"] == "10 dic, 10:00" and len(filas) == 4


@pytest.mark.parametrize("clave,archivo,contenido,mensaje", [
    ("linea_base", "curva_a.csv", "otra", "igual byte a byte"),
    ("linea_base", "informe.json", '{"otro": 1}', "solo en la huella"),
    ("sensibilidad", "curva_horas.csv", "otra", "igual byte a byte"),
    ("graficos_02", "de_mas.svg", "x", "los mismos archivos"),
    ("evaluacion", "informe.json", '{"casos": 1}', "solo en los nombres de carpeta"),
])
def test_reproducibilidad_frena(pares, clave, archivo, contenido, mensaje):
    (pares[clave][1] / archivo).write_text(contenido, encoding="utf-8")
    with pytest.raises(g.GraficosInvalidos, match=mensaje):
        b.reproducibilidad(pares)


# --- con las ejecuciones reales -------------------------------------------------------

COMPLETAS = {**REALES, **{k: RUNS / c for k, c in {
    "evaluacion": "2026-12-16_16-10-46_eval_fase_1",
    "graficos_02": "2026-12-14_17-05-28_graficos_cuaderno_02",
    "linea_base_repeticion": "2026-12-11_11-03-19_linea_base_v1_repeticion",
    "sensibilidad_previa": "2026-12-14_12-41-01_sensibilidad_fase_1",
    "graficos_02_previa": "2026-12-14_16-00-47_graficos_cuaderno_02",
    "evaluacion_previa": "2026-12-15_11-42-57_eval_fase_1"}.items()}}


@pytest.mark.skipif(not all(c.is_dir() for c in COMPLETAS.values()), reason="sin las ejecuciones reales de runs/")
def test_con_las_ejecuciones_reales(datos, tmp_path):
    roturas = tmp_path / "roturas"
    roturas.mkdir()
    (roturas / "roturas.csv").write_text(b._tabla(datos.roturas), encoding="utf-8")
    run = {"nombre": eval_roturas.NOMBRE, "estado": "terminada", "version_codigo": {"cambios_sin_commitear": False}}
    (roturas / "run.json").write_text(json.dumps(run), encoding="utf-8")
    archivos, informe = b.calcular({**COMPLETAS, "roturas": roturas}, 514)
    assert [k for k in informe["entradas"] if k in b.ENTRADAS] == list(b.ENTRADAS)      # mismo orden en cada proceso
    tipos = [p["tipo"] for p in informe["lista"].values()]
    assert (tipos.count("gráfico"), tipos.count("diagrama"), tipos.count("tabla")) == (3, 4, 4)
    assert "planificador" not in "".join(archivos.values())            # quién decidió no sale en las piezas
    for nombre, pieza in informe["lista"].items():
        _numeros_del_pie(pieza)
        if pieza["tipo"] == "tabla":
            assert len(pieza["columnas"]) == len(_filas(archivos[f"{nombre}.csv"])[0])
        else:
            _estilo(archivos[f"{nombre}.svg"], False)
            _estilo(archivos[f"{nombre}-celular.svg"], True)
    pie = {n: p["pie"] for n, p in informe["lista"].items()}
    assert "De 16.128 cortes" in pie["embudo-de-restricciones"] and "solo 168 ahorran" in pie["embudo-de-restricciones"]
    assert "de 228, la restricción de turno deja 56" in pie["mapa-de-cortes"]
    assert "el 16, el 17 y el 18 la red estaba más limpia" in pie["precio-y-red"]
    assert "24 pasos, 7 llamadas al modelo, 12 segundos y 0,0016 dólares" in pie["anatomia-de-la-ejecucion"]
