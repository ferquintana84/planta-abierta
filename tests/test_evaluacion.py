# Pruebas de core.evaluacion: sin API, con una función falsa y carpetas temporales.
import hashlib
import json
from collections import Counter

import pytest

from core import documentador, evaluacion, llm
from core.documentador import Corrida, NombreInvalido
from core.evaluacion import SalidaInvalida, SetInvalido, cargar_set, evaluar

LINEA, NOMBRE = "hipotesis", "novedad"
IGUAL = "igual(novedad.ya_publicada)"
RANGO = "rango(puntaje)"
CONTIENE = "contiene(genes)"
VARIACION = "variacion_maxima(puntaje)"
MAYORIA = "mayoria_igual(veredicto)"


@pytest.fixture
def carpetas(tmp_path, monkeypatch):
    """Redirige runs/ y evals/ a carpetas temporales."""
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    monkeypatch.setattr(evaluacion, "CARPETA", tmp_path / "evals")
    return tmp_path


def esperado(**cambios):
    return {"ya_publicada": False, "puntaje_min": 3, "puntaje_max": 5, "gen": "TP53",
            "veredicto": "sigue", "novedad": {"explicacion": "mecanismo nuevo"}, **cambios}


def set_base():
    return {
        "nombre": NOMBRE, "repeticiones": 3,
        "comparadores": [
            {"tipo": "igual", "campo": "novedad.ya_publicada", "esperado": "ya_publicada", "umbral": 1.0},
            {"tipo": "rango", "campo": "puntaje", "minimo": "puntaje_min", "maximo": "puntaje_max", "umbral": 0.5},
            {"tipo": "contiene", "campo": "genes", "esperado": "gen", "umbral": 1.0},
            {"tipo": "variacion_maxima", "campo": "puntaje", "variacion": 1, "umbral": 1.0},
            {"tipo": "mayoria_igual", "campo": "veredicto", "esperado": "veredicto", "umbral": 1.0},
        ],
        "informativos": ["novedad.explicacion"],
        "casos": [
            {"id": "c1", "entrada": {"id": "c1"}, "esperado": esperado(), "metadatos": {"fuente": "manual"}},
            {"id": "c2", "entrada": {"id": "c2"}, "esperado": esperado()},
        ],
    }


def escribir_set(carpetas, datos, nombre=NOMBRE):
    carpeta = carpetas / "evals" / LINEA
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"{nombre}.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def salida(puntaje=4, ya_publicada=False, veredicto="sigue", genes=("TP53", "KRAS")):
    return {"novedad": {"ya_publicada": ya_publicada, "explicacion": "otra cosa"},
            "puntaje": puntaje, "genes": list(genes), "veredicto": veredicto}


def falsa(respuestas=None):
    """Función falsa: respuestas[caso] es la lista de salidas (o excepciones) por repetición."""
    respuestas = respuestas or {}
    vueltas = Counter()

    def funcion(corrida, entrada):
        caso = entrada["id"]
        lista = respuestas.get(caso)
        resultado = lista[vueltas[caso]] if lista else salida()
        vueltas[caso] += 1
        if isinstance(resultado, Exception):
            raise resultado
        return resultado
    return funcion


def comp(informe, caso, comparador):
    return next(c for c in informe["casos"] if c["id"] == caso)["comparadores"][comparador]


def resumen(informe, comparador):
    return next(c for c in informe["comparadores"] if c["id"] == comparador)


def leer(carpetas, informe, archivo):
    return (carpetas / informe["carpeta"] / archivo).read_text(encoding="utf-8")


# --- recorrido completo ---

def test_set_que_pasa_deja_informe_pasos_y_decision(carpetas):
    escribir_set(carpetas, set_base())
    inf = evaluar(LINEA, NOMBRE, falsa())
    assert inf["veredicto"] == "pasa" and inf["estado"] == "completa"
    assert all(c["alcanza"] and c["fraccion"] == 1 for c in inf["comparadores"])
    assert inf["carpeta"].endswith("_eval_novedad")
    assert json.loads(leer(carpetas, inf, "informe.json"))["veredicto"] == "pasa"
    assert "Veredicto: **pasa**" in leer(carpetas, inf, "informe.md")
    pasos = [json.loads(l) for l in leer(carpetas, inf, "pasos.jsonl").splitlines()]
    assert [p["nombre"] for p in pasos] == [f"{c}/rep_{n}" for c in ("c1", "c2") for n in (1, 2, 3)]
    assert all(p["tipo"] == "codigo" and p["estado"] == "hecho" for p in pasos)
    assert pasos[0]["entrada"] == {"caso": "c1"}
    run = json.loads(leer(carpetas, inf, "run.json"))
    assert run["estado"] == "terminada"
    assert run["entrada"]["version"] == inf["set"]["version"]
    assert ": pasa (5 de 5 comparadores" in run["decision"]


def test_version_es_la_huella_del_archivo(carpetas):
    escribir_set(carpetas, set_base())
    crudo = (carpetas / "evals" / LINEA / "novedad.json").read_bytes()
    assert cargar_set(LINEA, NOMBRE).version == hashlib.sha256(crudo).hexdigest()[:8]


def test_informativos_muestran_esperado_y_obtenido_sin_decidir(carpetas):
    escribir_set(carpetas, set_base())
    inf = evaluar(LINEA, NOMBRE, falsa())
    caso = inf["casos"][0]
    assert caso["informativos"] == {
        "novedad.explicacion": {"esperado": "mecanismo nuevo", "obtenido": ["otra cosa"] * 3}}
    assert caso["metadatos"] == {"fuente": "manual"}
    assert inf["veredicto"] == "pasa"  # no coinciden y no importa
    assert "Campos informativos (no deciden)" in leer(carpetas, inf, "informe.md")


# --- comparadores por repetición ---

def test_igual_con_campo_con_puntos_y_una_repeticion_mala(carpetas):
    escribir_set(carpetas, set_base())
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(), salida(ya_publicada=True), salida()]}))
    assert comp(inf, "c1", IGUAL) == {"pasa": False, "motivo": "rep_2: true ≠ false"}
    assert comp(inf, "c2", IGUAL)["pasa"]
    assert resumen(inf, IGUAL)["fraccion"] == 0.5 and not resumen(inf, IGUAL)["alcanza"]
    assert inf["veredicto"] == "no pasa"


def test_bool_no_es_igual_a_uno(carpetas):
    datos = set_base()
    datos["casos"][0]["esperado"]["ya_publicada"] = 1
    escribir_set(carpetas, datos)
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(ya_publicada=True)] * 3}))
    assert not comp(inf, "c1", IGUAL)["pasa"]


def test_campo_con_puntos_que_falta(carpetas):
    escribir_set(carpetas, set_base())
    sin_campo = salida()
    del sin_campo["novedad"]["ya_publicada"]
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [sin_campo] * 3}))
    assert comp(inf, "c1", IGUAL)["motivo"].startswith("rep_1: falta el campo novedad.ya_publicada")


def test_rango_y_umbral_del_set(carpetas):
    escribir_set(carpetas, set_base())  # umbral de rango: 0.5
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(puntaje=6)] * 3}))
    assert comp(inf, "c1", RANGO)["motivo"].startswith("rep_1: 6 fuera de [3, 5]")
    assert resumen(inf, RANGO)["pasaron"] == 1 and resumen(inf, RANGO)["alcanza"]
    assert comp(inf, "c1", VARIACION)["pasa"]  # 6, 6, 6 no varía
    assert inf["veredicto"] == "pasa"


def test_rango_con_valor_no_numerico(carpetas):
    escribir_set(carpetas, set_base())
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(puntaje="alto")] * 3}))
    assert comp(inf, "c1", RANGO)["motivo"].startswith('rep_1: "alto" no es un número')


def test_contiene_en_lista_y_en_texto(carpetas):
    datos = set_base()
    datos["comparadores"].append({"tipo": "contiene", "campo": "resumen", "esperado": "palabra", "umbral": 1.0})
    for caso in datos["casos"]:
        caso["esperado"]["palabra"] = "p53"
    escribir_set(carpetas, datos)
    con = {**salida(), "resumen": "la vía de p53 se reactiva"}
    sin = {**salida(genes=["KRAS"]), "resumen": "nada que ver"}
    raro = {**salida(), "resumen": 42}
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [con] * 3, "c2": [con, sin, raro]}))
    assert comp(inf, "c1", "contiene(resumen)")["pasa"] and comp(inf, "c1", CONTIENE)["pasa"]
    motivo = comp(inf, "c2", "contiene(resumen)")["motivo"]
    assert 'rep_2: no contiene "p53"' in motivo
    assert "rep_3: contiene necesita texto o lista; llegó int" in motivo
    assert comp(inf, "c2", CONTIENE)["motivo"] == 'rep_2: no contiene "TP53"'


def test_contiene_texto_con_esperado_no_texto(carpetas):
    datos = set_base()
    datos["comparadores"].append({"tipo": "contiene", "campo": "resumen", "esperado": "palabra", "umbral": 1.0})
    for caso in datos["casos"]:
        caso["esperado"]["palabra"] = 53
    escribir_set(carpetas, datos)
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [{**salida(), "resumen": "la vía de p53"}] * 3}))
    assert comp(inf, "c1", "contiene(resumen)")["motivo"].startswith(
        "rep_1: el esperado tiene que ser texto para buscar en un texto; llegó int")


# --- comparadores entre repeticiones ---

def test_variacion_maxima(carpetas):
    escribir_set(carpetas, set_base())  # variacion 1
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(3), salida(4), salida(5)],
                                        "c2": [salida(3), salida(4), salida(4)]}))
    assert comp(inf, "c1", VARIACION) == {"pasa": False, "motivo": "variación 2 > 1"}
    assert comp(inf, "c2", VARIACION)["pasa"]


def test_variacion_tolera_restas_de_decimales(carpetas):
    datos = set_base()
    datos["comparadores"][3]["variacion"] = 0.1
    escribir_set(carpetas, datos)
    # 1.1 - 1.0 da 0.10000000000000009
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(1.0), salida(1.1), salida(1.1)]}))
    assert comp(inf, "c1", VARIACION)["pasa"]


def test_mayoria_igual(carpetas):
    escribir_set(carpetas, set_base())
    inf = evaluar(LINEA, NOMBRE, falsa({
        "c1": [salida(veredicto="sigue"), salida(veredicto="descarta"), salida(veredicto="sigue")],
        "c2": [salida(veredicto="descarta"), salida(veredicto="descarta"), salida(veredicto="sigue")],
    }))
    assert comp(inf, "c1", MAYORIA)["pasa"]
    assert comp(inf, "c2", MAYORIA)["motivo"] == 'mayoría "descarta" (2 de 3) ≠ "sigue"'


def test_mayoria_sin_mayoria_no_pasa(carpetas):
    escribir_set(carpetas, set_base())
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(veredicto=v) for v in ("sigue", "descarta", "revisar")]}))
    assert comp(inf, "c1", MAYORIA) == {"pasa": False, "motivo": "sin mayoría estricta (1 de 3)"}


def test_mayoria_con_empate_no_pasa_aunque_aparezca_el_esperado(carpetas):
    datos = set_base()
    datos["repeticiones"] = 2
    escribir_set(carpetas, datos)
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(veredicto="sigue"), salida(veredicto="descarta")]}))
    assert comp(inf, "c1", MAYORIA) == {"pasa": False, "motivo": "sin mayoría estricta (1 de 2)"}


# --- fallas ---

def test_repeticion_fallida_por_error_de_llm(carpetas):
    escribir_set(carpetas, set_base())
    error = llm.RespuestaFueraDeEsquema("no cumple el esquema", salida="{")
    inf = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(), error, salida()]}))
    caso = inf["casos"][0]
    assert caso["estado"] == "con repeticiones fallidas"
    assert all(not c["pasa"] for c in caso["comparadores"].values())
    assert [r["estado"] for r in caso["repeticiones"]] == ["hecho", "fallido", "hecho"]
    assert inf["repeticiones_fallidas"] == [
        {"caso": "c1", "rep": 2, "error": "RespuestaFueraDeEsquema: no cumple el esquema"}]
    assert inf["estado"] == "completa" and inf["veredicto"] == "no pasa"
    assert "## Repeticiones fallidas" in leer(carpetas, inf, "informe.md")


def test_tope_alcanzado_corta_y_queda_en_el_informe(carpetas):
    escribir_set(carpetas, set_base())

    def con_costo(corrida, entrada):
        if corrida.costo + 0.4 > corrida.tope_usd:
            raise llm.TopeDeCostoAlcanzado("tope alcanzado: prueba")
        corrida._registrar_modelo("puntuar", modelo="claude-haiku-5-5", sistema=None,
                                  salida={}, costo=0.4)
        return salida()

    inf = evaluar(LINEA, NOMBRE, con_costo, tope_usd=1.0)
    assert inf["estado"] == "cortada por tope" and inf["veredicto"] == "no pasa"
    assert inf["corte"] == "TopeDeCostoAlcanzado: tope alcanzado: prueba"
    assert [c["estado"] for c in inf["casos"]] == ["cortado", "no corrido"]
    assert inf["costo"] == pytest.approx(0.8) and inf["tope_usd"] == 1.0
    run = json.loads(leer(carpetas, inf, "run.json"))
    assert run["estado"] == "terminada" and run["decision"].endswith("cortada por tope")


def test_error_del_proyecto_sube_y_la_corrida_queda_fallida(carpetas):
    escribir_set(carpetas, set_base())
    with pytest.raises(KeyError):
        evaluar(LINEA, NOMBRE, falsa({"c1": [KeyError("x")]}))
    indice = (carpetas / "runs" / LINEA / "indice.jsonl").read_text(encoding="utf-8")
    assert json.loads(indice.splitlines()[-1])["estado"] == "fallida"


def test_salida_que_no_es_dict(carpetas):
    escribir_set(carpetas, set_base())
    with pytest.raises(SalidaInvalida, match="c1/rep_1"):
        evaluar(LINEA, NOMBRE, lambda corrida, entrada: ["no", "dict"])


# --- formato del set ---

def _sin(clave):
    return lambda d: d.pop(clave)


INVALIDOS = [
    (_sin("repeticiones"), "faltan claves: repeticiones"),
    (lambda d: d.update(extra=1), "claves desconocidas: extra"),
    (lambda d: d.update(nombre="otro"), "no coincide con el archivo"),
    (lambda d: d.update(repeticiones=0), "repeticiones tiene que ser"),
    (lambda d: d.update(repeticiones=True), "repeticiones tiene que ser"),
    (lambda d: d.update(comparadores=[]), "al menos uno"),
    (lambda d: d["comparadores"][0].update(tipo="parecido"), "tipo 'parecido' desconocido"),
    (lambda d: d["comparadores"][0].update(umbral=0), "umbral es la fracción"),
    (lambda d: d["comparadores"][0].update(umbral=1.5), "umbral es la fracción"),
    (lambda d: d["comparadores"][3].update(variacion=-1), "variacion tiene que ser"),
    (lambda d: d["comparadores"][0].pop("esperado"), r"comparador 1 \(igual\): faltan claves: esperado"),
    (lambda d: d["comparadores"].append(dict(d["comparadores"][0])),
     r"comparadores repetidos: igual\(novedad\.ya_publicada\)"),
    (lambda d: d.update(informativos="novedad"), "informativos tiene que ser"),
    (lambda d: d["casos"][1].update(id="c1"), "id repetido 'c1'"),
    (lambda d: d["casos"][0].pop("entrada"), "caso 1: faltan claves: entrada"),
    (lambda d: d["casos"][0]["esperado"].pop("gen"),
     r"caso 'c1': falta 'gen' en esperado \(lo pide contiene\(genes\)\)"),
    (lambda d: d["casos"][0]["esperado"].update(puntaje_min=9), "mínimo <= máximo"),
]


@pytest.mark.parametrize("cambio, mensaje", INVALIDOS)
def test_formato_invalido(carpetas, cambio, mensaje):
    datos = set_base()
    cambio(datos)
    escribir_set(carpetas, datos)
    with pytest.raises(SetInvalido, match=mensaje):
        evaluar(LINEA, NOMBRE, falsa())
    assert not (carpetas / "runs").exists()  # no se abrió ninguna corrida


def test_archivo_inexistente_json_roto_y_nombre_invalido(carpetas):
    with pytest.raises(SetInvalido, match="No existe el set: evals/hipotesis/novedad.json"):
        cargar_set(LINEA, NOMBRE)
    (carpetas / "evals" / LINEA).mkdir(parents=True)
    (carpetas / "evals" / LINEA / "novedad.json").write_text("{ roto", encoding="utf-8")
    with pytest.raises(SetInvalido, match="no es JSON válido"):
        cargar_set(LINEA, NOMBRE)
    with pytest.raises(NombreInvalido):
        cargar_set("../kit", NOMBRE)


# --- diferencia contra la corrida anterior ---

def test_diferencia_contra_la_corrida_anterior(carpetas):
    escribir_set(carpetas, set_base())
    primera = evaluar(LINEA, NOMBRE, falsa({"c2": [salida(veredicto="descarta")] * 3}))
    assert primera["diferencia"] == {"anterior": None}
    with Corrida(LINEA, "otra", {}):  # otra corrida en el índice: no cuenta
        pass
    segunda = evaluar(LINEA, NOMBRE, falsa({"c1": [salida(ya_publicada=True)] * 3}))
    d = segunda["diferencia"]
    assert d["anterior"] == primera["carpeta"]
    assert d["version_cambio"] is False
    assert d["empeoraron"] == [{"caso": "c1", "comparador": IGUAL}]
    assert d["mejoraron"] == [{"caso": "c2", "comparador": MAYORIA}]
    assert f"Empeoró: c1 · {IGUAL}" in leer(carpetas, segunda, "informe.md")


def test_diferencia_salta_corridas_sin_informe(carpetas):
    escribir_set(carpetas, set_base())
    primera = evaluar(LINEA, NOMBRE, falsa())
    with pytest.raises(KeyError):
        evaluar(LINEA, NOMBRE, falsa({"c1": [KeyError("x")]}))
    tercera = evaluar(LINEA, NOMBRE, falsa())
    assert tercera["diferencia"]["anterior"] == primera["carpeta"]


def test_version_del_set_cambiada(carpetas):
    datos = set_base()
    escribir_set(carpetas, datos)
    primera = evaluar(LINEA, NOMBRE, falsa())
    datos["casos"][0]["metadatos"]["nota"] = "revisado"
    datos["casos"].append({"id": "c3", "entrada": {"id": "c3"}, "esperado": esperado()})
    escribir_set(carpetas, datos)
    segunda = evaluar(LINEA, NOMBRE, falsa())
    d = segunda["diferencia"]
    assert d["version_cambio"] is True
    assert d["version_anterior"] == primera["set"]["version"] != segunda["set"]["version"]
    assert d["casos_nuevos"] == ["c3"]
    assert "La versión del set cambió" in leer(carpetas, segunda, "informe.md")
