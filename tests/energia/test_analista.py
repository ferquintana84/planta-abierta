# Pruebas de energia.analista y energia.decidir. Sin API: cliente simulado y ejecuciones de origen sintéticas,
# con la forma de las reales (energia/sinteticos.py). Las marcadas api llaman al modelo y gastan; el hook Stop
# no las corre.
import csv
import io
import json
from pathlib import Path

import anthropic
import httpx2
import pytest

from core import documentador, llm
from energia import analista, decidir, emisiones_planes, planes
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos
from energia.indicadores import huellas
from energia.sinteticos import ClienteFalso, armar, dia_tipo, plantilla, respuesta

REAL_PLANES = RAIZ / "runs/energia/2026-12-09_18-10-21_planes_fase_1"
REAL_EMISIONES = RAIZ / "runs/energia/2026-12-09_18-59-21_emisiones_planes_fase_1"
BUENA = "El {dia} conviene el combinado: {kg_co2}, y ahorra {ahorro_eur}, un {ahorro_pct} del costo del día."


@pytest.fixture
def usar(monkeypatch):
    def instalar(respuestas):
        cliente = ClienteFalso(respuestas)
        monkeypatch.setattr(llm, "_cliente", None)
        monkeypatch.setattr(llm, "_crear_cliente", lambda: cliente)
        return cliente
    return instalar


@pytest.fixture(autouse=True)
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    return tmp_path / "runs"


@pytest.fixture
def origen(tmp_path):
    return armar(tmp_path, {"2026-11-18": dia_tipo("2026-11-18"),
                            "2026-11-19": dia_tipo("2026-11-19", kg=(0.048404, 0.060505))})


def leer(ruta):
    return list(csv.DictReader(io.StringIO(Path(ruta).read_text(encoding="utf-8"))))


def pasos(carpeta):
    return [json.loads(l) for l in (Path(carpeta) / "pasos.jsonl").read_text().splitlines()]


# --- elección por código -----------------------------------------------------

def _planes(tmp_path, filas_movs):
    cp, ce = armar(tmp_path, {"2026-11-18": filas_movs})
    return analista.leer_origen(cp, ce).dias["2026-11-18"]


def test_elige_el_de_mayor_ahorro(tmp_path):
    plan, motivo = analista.elegir(_planes(tmp_path, dia_tipo("2026-11-18")))
    assert plan.plan == "combinado" and motivo == "es el plan de mayor ahorro en euros del día"


def test_ningun_plan_ahorra_elige_no_mover(tmp_path):
    plan, motivo = analista.elegir(_planes(tmp_path, dia_tipo("2026-11-18", eur=(0.0, 0.0))))
    assert plan.plan == "no_mover" and "ningún plan ahorra" in motivo


def test_empate_elige_no_mover(tmp_path):
    filas, movs = dia_tipo("2026-11-18")
    filas = [f for f in filas if f[0] != "combinado"]
    filas = [(p, i, 0.5 if p != "no_mover" else 0.0, k) for p, i, e, k in filas]
    plan, motivo = analista.elegir(_planes(tmp_path, (filas, movs)))
    assert plan.plan == "no_mover" and motivo.startswith("empate")


def test_mismos_movimientos_no_es_empate(tmp_path):
    # Solo una cámara ahorra: combinado y su solo_ tienen los mismos movimientos y son el mismo plan
    plan, _ = analista.elegir(_planes(tmp_path, dia_tipo("2026-11-18", eur=(0.0, 0.635213))))
    assert plan.plan == "solo_camara_frescos"


# --- verificador -------------------------------------------------------------

DISPONIBLES = ["dia", "ahorro_eur", "ahorro_pct", "kg_co2", "hora_corte"]


@pytest.mark.parametrize("texto, rechazo", [
    ("Conviene el combinado: ahorra {ahorro_eur} y {kg_co2}.", None),
    ("El corte de un cuarto de hora, con la intensidad media de la red, CO₂, CO2, {ahorro_eur} y {kg_co2}.", None),
    ("Ahorra 1,40 € y {kg_co2}.", "cifra escrita"),
    ("Ahorra {ahorro_eur}, {kg_co2}, a las 6.", "cifra escrita"),
    ("Ahorra la ½ de {ahorro_eur}.", "cifra escrita"),
    ("Ahorra {ahorro_eur} en m² y {kg_co2}.", "cifra escrita"),
    ("Ahorra {ahorro_eur} con dos cámaras, {kg_co2}.", "número en palabras"),
    ("Ahorra el doble: {ahorro_eur}, {kg_co2}.", "número en palabras"),
    ("Ahorra {ahorro_eur}, dieciséis veces más, {kg_co2}.", "número en palabras"),
    ("Ahorra {ahorro} y {kg_co2}.", "marcador desconocido"),
    ("Ahorra {ahorro_eur}, {kg_co2}, preenfría a las {hora_preenfriamiento}.", "no disponible"),
    ("Ahorra {ahorro_eur} y {kg co2}.", "llave suelta"),
    ("Ahorra {ahorro_eur} aunque emite más CO₂.", "falta el marcador {kg_co2}"),
    ("Conviene el combinado, aunque {kg_co2}.", "falta el marcador {ahorro_eur}"),
])
def test_verificador(texto, rechazo):
    motivos = analista.verificar(texto, DISPONIBLES, exige=("ahorro_eur", "kg_co2"))
    if rechazo is None:
        assert motivos == []
    else:
        assert any(rechazo in m for m in motivos), motivos


def test_reemplazo_usa_las_cifras_del_plan():
    assert analista.reemplazar("Ahorra {ahorro_eur}; {kg_co2}.", {"ahorro_eur": "1,40 €", "kg_co2": "emite x"}) \
        == "Ahorra 1,40 €; emite x."


# --- ejecución con cliente simulado -----------------------------------------

def test_sale_con_cifras_reemplazadas_y_origen_intacto(origen, usar):
    cp, ce = origen
    antes = (huellas(cp), huellas(ce))
    cliente = usar([plantilla(BUENA), plantilla(BUENA)])
    carpeta = analista.ejecutar(cp, ce)
    filas = leer(carpeta / "recomendaciones.csv")
    assert [f["estado"] for f in filas] == ["sale", "sale"]
    assert filas[0]["plantilla"] == BUENA
    assert filas[0]["texto"] == ("El miércoles 18 nov conviene el combinado: emite 0,266 kg CO₂ más que la línea de "
                                 "base, y ahorra 1,14 €, un 0,19 % del costo del día.")
    assert (huellas(cp), huellas(ce)) == antes
    run = json.loads((carpeta / "run.json").read_text())
    assert run["tope_usd"] == 0.05 and analista.PROMPT in run["prompts"]
    assert run["entrada"]["huellas_planes"] == antes[0] and run["entrada"]["huellas_emisiones"] == antes[1]
    informe = json.loads((carpeta / "informe.json").read_text())
    assert informe["origen"]["planes"]["huellas"] == antes[0]
    assert "no alcanza el umbral" in informe["resumen_semana"]["texto"]
    pedido = cliente.pedidos[0]
    assert pedido["model"] == analista.MODELO and pedido["output_config"]["effort"] == "low"
    assert pedido["output_config"]["format"]["type"] == "json_schema"
    # El modelo no recibe ninguna cifra: el verificador no encontraría nada en su mensaje
    recibido = analista.PATRON_MARCADOR.sub(" ", pedido["messages"][0]["content"])
    assert not [m for m in analista.verificar(recibido, []) if "cifra" in m]


def test_ninguna_cifra_en_euros_ni_kg_cambia(origen, usar):
    cp, ce = origen
    usar([plantilla(BUENA), plantilla(BUENA)])
    filas = leer(analista.ejecutar(cp, ce) / "recomendaciones.csv")
    fp = {(f["dia"], f["plan"]): f for f in leer(cp / "planes.csv") if f["escenario"] == "lunes_a_viernes"}
    fe = {(f["dia"], f["plan"]): f for f in leer(ce / "emisiones_planes.csv") if f["escenario"] == "lunes_a_viernes"}
    for f in filas:
        clave = (f["dia"], f["plan"])
        for c in analista.COLUMNAS_PLANES:
            assert f[c] == fp[clave][c]
        for c in analista.COLUMNAS_EMISIONES:
            assert f["texto_co2" if c == "texto" else c] == fe[clave][c]


def test_cifra_escrita_sale_rechazada(origen, usar):
    cp, ce = origen
    mala = "Conviene el combinado: ahorra 1,45 € y {kg_co2}."
    usar([plantilla(mala), plantilla(mala), plantilla(BUENA)])
    carpeta = analista.ejecutar(cp, ce)
    f = leer(carpeta / "recomendaciones.csv")[0]
    assert f["estado"] == "no_sale" and f["texto"] == "" and f["intentos"] == "2"
    assert "cifra escrita por el modelo" in f["motivo"]
    nombres = [p["nombre"] for p in pasos(carpeta) if p["estado"] == "fallido"]
    assert nombres == ["2026-11-18/verificar_1", "2026-11-18/verificar_2"]


def test_formato_roto_se_reintenta_y_no_sale(origen, usar):
    cp, ce = origen
    usar([respuesta("no es json"), respuesta('{"plantilla": '), plantilla(BUENA)])
    carpeta = analista.ejecutar(cp, ce)
    f = leer(carpeta / "recomendaciones.csv")[0]
    assert f["estado"] == "no_sale" and "RespuestaFueraDeEsquema" in f["motivo"]
    fallidos = [p["nombre"] for p in pasos(carpeta) if p["estado"] == "fallido"]
    assert fallidos == ["2026-11-18/intento_1", "2026-11-18/intento_2"]


def test_formato_roto_y_despues_bien_sale(origen, usar):
    cp, ce = origen
    usar([respuesta("no es json"), plantilla(BUENA), plantilla(BUENA)])
    f = leer(analista.ejecutar(cp, ce) / "recomendaciones.csv")[0]
    assert f["estado"] == "sale" and f["intentos"] == "2"


def test_emite_mas_sin_marcador_de_kg_no_sale(origen, usar):
    cp, ce = origen
    sin_kg = "Conviene el combinado, que ahorra {ahorro_eur}."
    usar([plantilla(sin_kg), plantilla(sin_kg), plantilla(sin_kg)])
    filas = leer(analista.ejecutar(cp, ce) / "recomendaciones.csv")
    # El 18 emite más (exige {kg_co2}); el 19 ahorra CO₂ y no lo exige
    assert [f["estado"] for f in filas] == ["no_sale", "sale"]
    assert "falta el marcador {kg_co2}" in filas[0]["motivo"]


def test_emite_mas_sin_marcador_de_euros_no_sale(origen, usar):
    cp, ce = origen
    sin_eur = "Conviene el combinado, aunque {kg_co2}."
    usar([plantilla(sin_eur), plantilla(sin_eur), plantilla(sin_eur)])
    carpeta = analista.ejecutar(cp, ce)
    filas = leer(carpeta / "recomendaciones.csv")
    # El 18 emite más (exige {ahorro_eur} y {kg_co2}); el 19 ahorra CO₂ y no los exige
    assert [f["estado"] for f in filas] == ["no_sale", "sale"]
    assert "falta el marcador {ahorro_eur}" in filas[0]["motivo"]
    entradas = json.loads((carpeta / "entradas.json").read_text())
    assert entradas["2026-11-18"]["exige"] == ["ahorro_eur", "kg_co2"] and entradas["2026-11-19"]["exige"] == []


def test_falla_de_api_deja_la_ejecucion_fallida_y_dice_el_dia(origen, usar, runs):
    cp, ce = origen
    pedido = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    falla = anthropic.InternalServerError("caída", response=httpx2.Response(500, request=pedido), body=None)
    usar([plantilla(BUENA), falla])
    with pytest.raises(analista.FallaEnDia, match="^2026-11-19: InternalServerError"):
        analista.ejecutar(cp, ce)
    carpeta = next(p for p in (runs / "energia").iterdir() if p.is_dir())
    run = json.loads((carpeta / "run.json").read_text())
    assert run["estado"] == "fallida" and "2026-11-19" in run["error"]
    ultimos = [(p["nombre"], p["estado"]) for p in pasos(carpeta)][-2:]
    assert ultimos == [("2026-11-19/intento_1", "fallido"), ("2026-11-19/resultado", "fallido")]
    assert not (carpeta / "recomendaciones.csv").exists()


def test_no_mover_es_valido(tmp_path, usar):
    cp, ce = armar(tmp_path, {"2026-11-18": dia_tipo("2026-11-18", eur=(0.0, 0.0))})
    usar([plantilla("Hoy no conviene mover nada: ningún plan ahorra y {kg_co2}.")])
    f = leer(analista.ejecutar(cp, ce) / "recomendaciones.csv")[0]
    assert f["plan"] == "no_mover" and f["estado"] == "sale"
    assert f["texto"] == "Hoy no conviene mover nada: ningún plan ahorra y emite lo mismo que la línea de base."


def test_cadena_rota_frena_antes_de_llamar(origen, usar):
    cp, ce = origen
    cliente = usar([])
    with open(cp / "planes.csv", "a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(analista.RecomendacionInvalida, match="cambió desde que se calcularon"):
        analista.ejecutar(cp, ce)
    assert cliente.pedidos == []


def test_tope_corta_y_cierra_con_informe(origen, usar):
    cp, ce = origen
    cliente = usar([])
    carpeta = analista.ejecutar(cp, ce, tope_usd=0.001)
    filas = leer(carpeta / "recomendaciones.csv")
    assert [f["estado"] for f in filas] == ["cortado", "no_corrido"]
    assert cliente.pedidos == []
    run = json.loads((carpeta / "run.json").read_text())
    assert run["estado"] == "terminada" and "cortada por tope" in run["decision"]


def test_resumen_semana_lo_arma_el_codigo(origen):
    o = analista.leer_origen(*origen)
    elegidos = {d: e["plan"] for d, e in analista.preparar(o).items()}
    r = analista.resumen_semana(o, elegidos)
    assert r["texto"].startswith("planes elegidos por el código, los 2 días: ahorro 2,29 € (0,04 % del costo de la "
                                 "semana); umbral 2 % = 118,40 €: no alcanza el umbral; CO₂:")


# --- con las ejecuciones reales, si están (runs/ está fuera de git) ----------

reales = pytest.mark.skipif(not (REAL_PLANES.is_dir() and REAL_EMISIONES.is_dir()),
                            reason="faltan las ejecuciones de origen en runs/")


@reales
def test_semana_real_euros_y_kg_iguales_al_origen(usar):
    usar([plantilla(BUENA)] * 7)
    carpeta = analista.ejecutar(REAL_PLANES, REAL_EMISIONES)
    filas = leer(carpeta / "recomendaciones.csv")
    assert [f["plan"] for f in filas] == ["combinado"] * 7 and all(f["estado"] == "sale" for f in filas)
    fp = {(f["dia"], f["plan"]): f for f in leer(REAL_PLANES / "planes.csv") if f["escenario"] == "lunes_a_viernes"}
    fe = {(f["dia"], f["plan"]): f for f in leer(REAL_EMISIONES / "emisiones_planes.csv")
          if f["escenario"] == "lunes_a_viernes"}
    for f in filas:
        for c in analista.COLUMNAS_PLANES:
            assert f[c] == fp[(f["dia"], f["plan"])][c]
        assert f["ahorro_kg"] == fe[(f["dia"], f["plan"])]["ahorro_kg"]


# --- persona en la puerta ----------------------------------------------------

def _recomendacion(origen, usar, respuestas):
    usar(respuestas)
    return analista.ejecutar(*origen)


def test_decidir_aprueba_y_rechaza_con_motivo(origen, usar):
    carpeta = _recomendacion(origen, usar, [plantilla(BUENA), plantilla(BUENA)])
    antes = huellas(carpeta)
    respuestas = iter(["x", "a", "r", "", "el corte choca con la limpieza"])
    salida = decidir.decidir(carpeta, "planificador (prueba, fase 1)", leer=lambda _: next(respuestas),
                             escribir=lambda *_: None)
    assert huellas(carpeta) == antes and salida != carpeta
    d = leer(salida / "decisiones.csv")
    assert [x["veredicto"] for x in d] == ["aprobada", "rechazada"]
    assert d[1]["motivo"] == "el corte choca con la limpieza" and d[0]["quien"] == "planificador (prueba, fase 1)"
    run = json.loads((salida / "run.json").read_text())
    assert run["nombre"] == decidir.NOMBRE and "1 aprobadas, 1 rechazadas" in run["decision"]


def test_decidir_dia_que_no_salio_no_se_aprueba(origen, usar):
    mala = "Ahorra 1,45 €."
    carpeta = _recomendacion(origen, usar, [plantilla(mala), plantilla(mala), plantilla(BUENA)])
    respuestas = iter(["a"])
    salida = decidir.decidir(carpeta, "planificador (prueba, fase 1)", leer=lambda _: next(respuestas),
                             escribir=lambda *_: None)
    assert [x["veredicto"] for x in leer(salida / "decisiones.csv")] == ["sin recomendación", "aprobada"]


def test_decidir_sin_quien_frena(origen, usar):
    carpeta = _recomendacion(origen, usar, [plantilla(BUENA), plantilla(BUENA)])
    with pytest.raises(DatosInvalidos, match="quién decide"):
        decidir.decidir(carpeta, "  ", leer=lambda _: "a", escribir=lambda *_: None)


# --- con API (gastan; el hook Stop no las corre) ----------------------------

@pytest.mark.api
@reales
def test_api_dia_real_que_emite_mas():
    carpeta = analista.ejecutar(REAL_PLANES, REAL_EMISIONES, dias=["2026-11-18"], tope_usd=0.01)
    f = leer(carpeta / "recomendaciones.csv")[0]
    assert f["estado"] in ("sale", "no_sale") and (f["estado"] == "sale" or f["motivo"])
    if f["estado"] == "sale":
        assert "{kg_co2}" in f["plantilla"] and analista.verificar(f["plantilla"], analista.MARCADORES) == []


@pytest.mark.api
def test_api_dia_sin_ahorro_explica_no_mover(tmp_path):
    cp, ce = armar(tmp_path, {"2026-11-18": dia_tipo("2026-11-18", eur=(0.0, 0.0))})
    f = leer(analista.ejecutar(cp, ce, tope_usd=0.01) / "recomendaciones.csv")[0]
    assert f["plan"] == "no_mover" and (f["estado"] == "sale" or f["motivo"])
