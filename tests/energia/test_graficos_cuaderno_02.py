# Pruebas de los gráficos del Cuaderno 02 (energia.graficos_cuaderno --cuaderno 02), sin red y sin API.
# La cadena es de verdad (planes, emisiones, recomendación y decisión) con precios de la copia de las pruebas,
# intensidad de la red sintética y modelo simulado. La sensibilidad se arma a mano, porque su barrido tarda dos
# minutos: curvas sintéticas con la forma de las reales.
import copy
import csv
import io
import json
import re
from datetime import date

import pytest

from energia import analista, decidir, emisiones_planes, emisiones_red, eval_planes, planes, sensibilidad
from energia import graficos_cuaderno as g
from energia.calendario import RAIZ
from energia.estilo_graficos import BORDE_LIENZO, PALETA, TEXTO_MINIMO, abrir_svg, choques, texto
from energia.eval_fase_1 import PLANTILLA, PRECIOS, QUIEN, aislado
from energia.indicadores import huellas, relativa, tabla_csv
from energia.sinteticos import MADRID, Servidor, plantilla

MOTIVO = ("corte en horario de producción: con puertas abriéndose, la subida de 1 °C/h no está validada; "
          "sin dato de inercia en turno no lo apruebo")
GRAFICOS = ("sensibilidad-horas-de-corte", "la-persona-en-la-puerta")
SVGS = [f"{n}{s}.svg" for n in GRAFICOS for s in ("", "-celular")]
UMBRAL, RECORTADA = 118.401853, 16.91
REALES = {k: RAIZ / "runs" / "energia" / c for k, c in {
    "sensibilidad": "2026-12-14_12-54-27_sensibilidad_fase_1",
    "recomendacion": "2026-12-10_10-47-55_recomendacion_fase_1",
    "decision": "2026-12-10_10-52-17_decision_recomendacion_fase_1",
    "emisiones_red": "2026-12-09_18-57-40_emisiones_red",
    "emisiones_planes": "2026-12-09_18-59-21_emisiones_planes_fase_1"}.items()}


def _filas(texto_csv):
    return list(csv.DictReader(io.StringIO(texto_csv)))


def _curvas():
    """Filas de curva_horas.csv sintéticas: sin R14 cruzan en 5 h y 4,25 h (3,5 h con la carga recortada)."""
    filas = []
    for r14, camaras in (("activa", lambda h: min(8 * h - 2, 52.0)),
                         ("inactiva", lambda h: min(23.7 * h, 118.5 + 8 * (h - 5)))):
        for cargas, litio in (("camaras", 0.0), ("camaras_y_litio", 18.8)):
            for i in range(29):
                h = 1 + i * 0.25
                sin = camaras(h) + litio
                con = sin + (RECORTADA if litio else 0.0)
                filas.append({"calendario": "lunes_a_viernes", "r14": r14, "cargas": cargas, "horas_validadas_h": h,
                              "ahorro_eur": con, "umbral_eur": UMBRAL, "alcanza_umbral": con >= UMBRAL,
                              "ahorro_ventana_recortada_eur": con - sin, "ahorro_sin_ventana_recortada_eur": sin})
    return filas


def _armar_sensibilidad(carpeta, v1, cp, red):
    carpeta.mkdir()
    curvas = _curvas()
    (carpeta / "curva_horas.csv").write_text(tabla_csv(curvas), encoding="utf-8")
    (carpeta / "cruce.csv").write_text(tabla_csv(sensibilidad.cruces(curvas)), encoding="utf-8")
    informe = {
        "componentes": {"incluidos": g.INCLUIDOS, "excluidos_pendientes_fase_2": g.EXCLUIDOS[:3],
                        "excluidos_no_horarios": g.EXCLUIDOS[3:]},
        "planes": {"carpeta": relativa(cp), "huellas": huellas(cp), "base_reproduce_los_planes": True},
        "linea_base": {"carpeta": relativa(v1), "huellas": huellas(v1)},
        "emisiones_red": {"carpeta": relativa(red), "huellas": huellas(red)},
        "reglas_de_plan": {"fallidas": 0}}
    (carpeta / "informe.json").write_text(json.dumps(informe), encoding="utf-8")
    run = {"nombre": sensibilidad.NOMBRE, "estado": "terminada", "version_codigo": {"cambios_sin_commitear": False}}
    (carpeta / "run.json").write_text(json.dumps(run), encoding="utf-8")
    return carpeta


def _intensidad(t):
    """t CO₂/MWh: baja durante la mañana y sube de golpe a las 17, para que haya días de los dos signos."""
    hora = t.astimezone(MADRID).hour
    return 0.09 if hora >= 17 else 0.06 - 0.002 * hora


@pytest.fixture(scope="module")
def entradas():
    with aislado() as amb:
        v1 = eval_planes.armar_v1(PRECIOS, amb.tmp / "linea_base_v1")
        cp = planes.ejecutar(v1, cortes_en_turno=True)                 # como la del 9 dic, anterior a R14
        amb.servir(Servidor(valor_co2=_intensidad))
        red = emisiones_red.ejecutar(date(2026, 11, 16), date(2026, 11, 22))
        ce = emisiones_planes.ejecutar(cp, red)
        amb.modelo([plantilla(PLANTILLA)] * 7)
        rec = analista.ejecutar(cp, ce)
        respuestas = iter(["r", MOTIVO] * 5 + ["a", "a"])
        dec = decidir.decidir(rec, QUIEN, leer=lambda _: next(respuestas), escribir=lambda *_: None)
        sen = _armar_sensibilidad(amb.tmp / "sensibilidad", v1, cp, red)
        yield {"sensibilidad": sen, "recomendacion": rec, "decision": dec, "emisiones_red": red, "emisiones_planes": ce}


@pytest.fixture(scope="module")
def salida(entradas):
    antes = {k: huellas(c) for k, c in entradas.items()}
    resultado = g.calcular_02(entradas)
    assert {k: huellas(c) for k, c in entradas.items()} == antes
    return resultado


# --- archivos y estilo ----------------------------------------------------------

def test_archivos(salida):
    assert set(salida[0]) == {*SVGS, "informe.json", *(f"{n}{s}" for n in (*GRAFICOS, "red-y-cortes")
                                                       for s in (".csv", "-pie.txt"))}
    assert [p["tipo"] for p in salida[1]["lista"].values()] == ["gráfico", "gráfico", "tabla"]
    assert [len(_filas(salida[0][f"{n}.csv"])) for n in (*GRAFICOS, "red-y-cortes")] == [116, 7, 7]
    assert "planificador" not in "".join(salida[0].values())          # quién decidió no sale en los gráficos


@pytest.mark.parametrize("nombre", SVGS)
def test_estilo(salida, nombre):
    svg, celular = salida[0][nombre], "-celular" in nombre
    ancho, alto = map(int, re.search(r'<svg [^>]*width="(\d+)" height="(\d+)"', svg).groups())
    assert ancho == (600 if celular else 800) and alto <= 900
    assert 'role="img"' in svg and "<title" in svg and "<desc" in svg
    assert set(re.findall(r"#[0-9a-fA-F]{6}", svg)) <= set(PALETA.values())
    grupo = f'<g fill="{PALETA["dorado"]}" stroke="{PALETA["dorado"]}">'
    assert svg.count(grupo) == 1 and svg.count(PALETA["dorado"]) == 2
    assert "stroke-dasharray" not in svg
    assert min(map(int, re.findall(r'font-size="(\d+)"', svg))) >= TEXTO_MINIMO["celular" if celular else "escritorio"]
    assert choques(svg) == []


def test_sensibilidad_dibuja_la_serie_sin_la_carga_recortada(salida):
    svg = salida[0]["sensibilidad-horas-de-corte.svg"]
    assert svg.count("<polyline") == 4 and svg.count("<polygon") == 2 and svg.count("<circle") == 2
    assert "Escenarios" in svg and "no es un ahorro logrado" in svg and "3,5 h" not in svg
    dibujado = {(f["cortes_en_turno"], f["cargas"], float(f["horas_de_corte_h"])): float(f["escenario_eur"])
                for f in _filas(salida[0]["sensibilidad-horas-de-corte.csv"])}
    for f in _curvas():
        clave = ("sí" if f["r14"] == "inactiva" else "no", f["cargas"], f["horas_validadas_h"])
        assert dibujado[clave] == pytest.approx(f["ahorro_sin_ventana_recortada_eur"], abs=1e-6)


def test_sensibilidad_mismos_rotulos_en_los_dos_formatos(salida):
    for sufijo in ("", "-celular"):
        svg = salida[0][f"sensibilidad-horas-de-corte{sufijo}.svg"]
        assert ">5 h, cámaras solas</text>" in svg and ">4,25 h, con litio</text>" in svg and "sin litio" not in svg


def test_persona(salida):
    svg = salida[0]["la-persona-en-la-puerta.svg"]
    assert svg.split("<g ")[1].count("<rect") == 2                     # en dorado, solo lo aprobado
    assert svg.count("rechazado</text>") == 5 and svg.count("aprobado</text>") == 2
    filas = _filas(salida[0]["la-persona-en-la-puerta.csv"])
    assert {f["motivo"] for f in filas if f["veredicto"] == "rechazada"} == {MOTIVO}
    # los euros salen de los precios de las pruebas, que son los de la semana real
    assert "De 14,46 € calculados se aprobaron 5,00 €, los del sábado y el domingo." in \
        salida[0]["la-persona-en-la-puerta-pie.txt"]


def test_cada_numero_de_un_pie_es_una_cifra_del_informe(salida):
    for nombre, pieza in salida[1]["lista"].items():
        assert salida[0][f"{nombre}-pie.txt"] == pieza["pie"] + "\n"
        numeros = set(re.findall(r"−?\d+(?:\.\d{3})*(?:,\d+)?", pieza["pie"]))
        assert numeros <= set(pieza["cifras"].values()), nombre


def test_red_y_cortes_cierra_con_las_emisiones(salida, entradas):
    filas = _filas(salida[0]["red-y-cortes.csv"])
    recs = _filas((entradas["recomendacion"] / "recomendaciones.csv").read_text(encoding="utf-8"))
    for f, r in zip(filas, recs, strict=True):
        assert float(f["kg_co2_contra_linea_de_base"]) == pytest.approx(-float(r["ahorro_kg"]), abs=2e-6)
    pie = salida[0]["red-y-cortes-pie.txt"]
    assert "Red Eléctrica" in pie and "REData, actualizada el " in pie and "ESIOS, consultado el " in pie


def test_misma_entrada_misma_salida_y_ejecucion(salida, entradas):
    carpeta = g.ejecutar_02(entradas)
    assert carpeta.name.endswith("_graficos_cuaderno_02")
    for nombre, contenido in salida[0].items():
        assert (carpeta / nombre).read_text(encoding="utf-8") == contenido


# --- frenos: un pie que los datos dejan de cumplir no se publica --------------------

def _sensibilidad(entradas, curvas, dias=("2026-11-20",), componentes=None):
    informe = json.loads((entradas["sensibilidad"] / "informe.json").read_text(encoding="utf-8"))
    if componentes:
        informe["componentes"].update(componentes)
    como_texto = _filas(tabla_csv(curvas)), _filas(tabla_csv(sensibilidad.cruces(curvas)))
    return g.sensibilidad(*como_texto, informe, list(dias), "2026-11-16", "2026-11-22")


def _cambiar(filas, r14, cargas, horas, suma):
    for f in filas:
        if (f["r14"], f["cargas"]) == (r14, cargas) and f["horas_validadas_h"] in horas:
            for c in ("ahorro_eur", "ahorro_sin_ventana_recortada_eur"):
                f[c] += suma
            f["alcanza_umbral"] = f["ahorro_eur"] >= f["umbral_eur"]
    return filas


@pytest.mark.parametrize("cambio,mensaje", [
    (lambda f: _cambiar(f, "activa", "camaras_y_litio", (8.0,), 60), "ninguna curva llega"),
    # llega solo con la carga recortada: el pie dice que tampoco así
    (lambda f: _cambiar(f, "activa", "camaras_y_litio", (8.0,), 40), "ninguna curva llega"),
    (lambda f: _cambiar(f, "inactiva", "camaras", (6.0,), -40), "no vuelve a bajar"),
    (lambda f: _cambiar(f, "activa", "camaras_y_litio", (3.0,), -30), "la mejor curva es la de litio"),
    (lambda f: f[:-1], "el barrido va de 1 a 8 h"),
])
def test_sensibilidad_frena(entradas, cambio, mensaje):
    _sensibilidad(entradas, _curvas())
    with pytest.raises(g.GraficosInvalidos, match=mensaje):
        _sensibilidad(entradas, cambio(_curvas()))


def test_sensibilidad_frena_por_el_dia_recortado_o_los_componentes(entradas):
    with pytest.raises(g.GraficosInvalidos, match="la del viernes"):
        _sensibilidad(entradas, _curvas(), dias=("2026-11-21",))
    with pytest.raises(g.GraficosInvalidos, match="componentes"):
        _sensibilidad(entradas, _curvas(), componentes={"excluidos_no_horarios": ["IVA"]})


@pytest.fixture
def decision(entradas):
    recs = _filas((entradas["recomendacion"] / "recomendaciones.csv").read_text(encoding="utf-8"))
    decs = _filas((entradas["decision"] / "decisiones.csv").read_text(encoding="utf-8"))
    informe = json.loads((entradas["recomendacion"] / "informe.json").read_text(encoding="utf-8"))
    return copy.deepcopy([recs, decs, {f["dia"]: (4 if i < 5 else 0, 4) for i, f in enumerate(recs)}, informe])


@pytest.mark.parametrize("cambio,mensaje", [
    (lambda r, d, t, i: d[0].update(motivo=MOTIVO + " (otro)"), "el mismo motivo"),
    (lambda r, d, t, i: [f.update(motivo="otro") for f in d[:5]], "el que resume el pie"),
    (lambda r, d, t, i: d[0].update(veredicto="aprobada", motivo=""), "se aprobaron el sábado y el domingo"),
    (lambda r, d, t, i: t.update({"2026-11-16": (3, 4)}), "cae en horario de producción"),
    (lambda r, d, t, i: t.update({"2026-11-22": (1, 4)}), "caen fuera de turno"),
    (lambda r, d, t, i: i["resumen_semana"].update(ahorro_eur=14.0), "el total de la semana"),
    (lambda r, d, t, i: d.pop(), "una decisión para cada plan"),
])
def test_persona_frena(decision, cambio, mensaje):
    g.persona(*decision)
    cambio(*decision)
    with pytest.raises(g.GraficosInvalidos, match=mensaje):
        g.persona(*decision)


@pytest.fixture
def red(entradas, decision):
    """Los argumentos de red_y_cortes, para cambiarlos de a uno."""
    cp = RAIZ / json.loads((entradas["recomendacion"] / "run.json").read_text(encoding="utf-8"))["entrada"]["planes"]
    _, _, _, curvas, resultados = emisiones_planes.rearmar_planes(cp)
    curva = curvas["lunes_a_viernes"]
    return {"recomendaciones": decision[0], "curva": curva,
            "elegidos": g.movimientos_elegidos(decision[0], curva, resultados["lunes_a_viernes"]),
            "intensidad": emisiones_planes.leer_red(entradas["emisiones_red"])[1],
            "informe_emisiones": json.loads((entradas["emisiones_planes"] / "informe.json").read_text(encoding="utf-8")),
            "aprobados": ["2026-11-21", "2026-11-22"], "actualizacion": g.fechas_red(entradas["emisiones_red"])}


@pytest.mark.parametrize("cambio,mensaje", [
    (lambda a: a["recomendaciones"][0].update(ahorro_eur="-0.1"), "abaratan el día"),
    (lambda a: a["recomendaciones"][0].update(ahorro_kg="0.5"), "son los de la ejecución de emisiones"),
    (lambda a: a["intensidad"].update(dict.fromkeys(a["intensidad"], 50.0)), "son los de la ejecución de emisiones"),
    (lambda a: a["informe_emisiones"]["resumen"]["lunes_a_viernes"].update(ahorro_kg=-1.0), "en la semana se emite menos"),
])
def test_red_y_cortes_frena(red, cambio, mensaje):
    g.red_y_cortes(**red)
    cambio(red)
    with pytest.raises(g.GraficosInvalidos, match=mensaje):
        g.red_y_cortes(**red)


def test_frena_si_la_cadena_no_es_la_misma(entradas, tmp_path):
    def copia(clave, archivo, cambio):
        destino = tmp_path / f"{clave}-{len(list(tmp_path.iterdir()))}"
        destino.mkdir()
        for p in entradas[clave].iterdir():
            (destino / p.name).write_bytes(p.read_bytes())
        datos = json.loads((destino / archivo).read_text(encoding="utf-8"))
        cambio(datos)
        (destino / archivo).write_text(json.dumps(datos), encoding="utf-8")
        return {**entradas, clave: destino}

    with pytest.raises(g.GraficosInvalidos, match="sin commitear"):
        g.calcular_02(copia("sensibilidad", "run.json",
                            lambda d: d["version_codigo"].update(cambios_sin_commitear=True)))
    with pytest.raises(g.GraficosInvalidos, match="no es la que declara"):
        g.calcular_02(copia("sensibilidad", "informe.json", lambda d: d["planes"]["huellas"].update({"planes.csv": "0"})))
    with pytest.raises(g.GraficosInvalidos, match="no es la que declara"):        # otra carpeta, aunque sea igual
        g.calcular_02(copia("recomendacion", "run.json", lambda d: None))


def test_linea_de_comandos_frena_con_otras_carpetas(entradas, capsys):
    with pytest.raises(SystemExit):
        g.main(["--cuaderno", "02", "una", "dos"])
    assert "lleva 5 carpetas" in capsys.readouterr().err


# --- control de maqueta ------------------------------------------------------------

@pytest.mark.parametrize("forma,esperado", [
    ('<line x1="0" y1="78" x2="300" y2="78" stroke="#fff" stroke-width="1"/>', "line"),
    ('<line x1="0" y1="88" x2="300" y2="88" stroke="#fff" stroke-width="1"/>', None),
    ('<polyline points="0,0 160,200" fill="none" stroke="#fff" stroke-width="2"/>', "polyline"),
    ('<polyline points="0,0 300,40" fill="none" stroke="#fff" stroke-width="2"/>', None),
    ('<rect x="80" y="60" width="20" height="30"/>', "polygon"),
    ('<rect x="10" y="10" width="280" height="180"/>', "polygon"),                             # texto dentro de la barra
    ('<polygon points="10,10 290,10 290,190 10,190" fill="#fff"/>', "polygon"),
    ('<circle cx="150" cy="60" r="6"/>', None),
    ('<circle cx="60" cy="80" r="6"/>', "circle"),
])
def test_choques(forma, esperado):
    svg = "\n".join([*abrir_svg(300, 200, "t", "d"), texto(50, 80, "hola", 20, "etiqueta", "#fff"), forma, "</svg>"])
    assert choques(svg) == ([f"«hola» toca un elemento {esperado}"] if esperado else [])


def test_choques_entre_textos_y_con_el_borde():
    def svg(*textos):
        return "\n".join([*abrir_svg(300, 200, "t", "d"), *textos, "</svg>"])
    a = texto(50, 80, "hola", 20, "etiqueta", "#fff")
    assert choques(svg(a, texto(60, 90, "chau", 20, "etiqueta", "#fff"))) == ["«hola» toca a «chau»"]
    assert choques(svg(a, texto(50, 110, "chau", 20, "etiqueta", "#fff"))) == []
    assert choques(svg(texto(BORDE_LIENZO - 1, 80, "hola", 20, "etiqueta", "#fff"))) == ["«hola» sale del lienzo"]
    with pytest.raises(ValueError, match="path"):
        choques(svg(a, '<path d="M0,0 L10,10"/>'))


# --- datos reales ------------------------------------------------------------------

@pytest.mark.skipif(not all(c.is_dir() for c in REALES.values()), reason="runs/ no está (fuera de git)")
def test_pies_con_las_ejecuciones_reales():
    lista = g.calcular_02(REALES)[1]["lista"]
    c = lista["sensibilidad-horas-de-corte"]["cifras"]
    assert [c[k] for k in ("umbral", "falta", "horas_camaras", "horas_litio", "recortada", "horas_con_recortada",
                           "maximo_con_recortada")] == ["118,40", "47,02", "5", "4,25", "16,91", "3,5", "88,29"]
    assert "el 16, el 17 y el 18 la red estaba más limpia" in lista["red-y-cortes"]["pie"]
    assert "0,93 kg menos de CO₂ sobre 2.766" in lista["red-y-cortes"]["pie"]
    assert lista["red-y-cortes"]["pie"].endswith(
        "REData, actualizada el 4 dic 2026; ESIOS, consultado el 9 dic 2026, sin fecha de actualización publicada.")
