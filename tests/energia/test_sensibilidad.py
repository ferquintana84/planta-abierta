# Pruebas de energia.sensibilidad, sin red y sin API: la v1 sale de la copia de precios de
# tests/energia/datos/linea_base/ y la intensidad de la red es sintética (energia/sinteticos.py).
# El barrido completo tarda cerca de dos minutos: acá corre con pocos puntos.
import csv
import io
import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from core import documentador
from energia import emisiones_red, eval_planes, planes, sensibilidad
from energia.calendario import RAIZ
from energia.eval_fase_1 import PRECIOS, aislado
from energia.indicadores import huellas
from energia.sensibilidad import SensibilidadInvalida, aplicar, calcular, cruces, horas_de_corte, leer_escenarios
from energia.sinteticos import Servidor

PLANTA = RAIZ / "plantas" / "referencia"
ARCHIVO, FLEX = PLANTA / "sensibilidad.yaml", PLANTA / "flexibilidad.yaml"
CALENDARIOS = ("lunes_a_viernes", "lunes_a_sabado")
HORAS = {"base": 1, "corte_2h": 2, "corte_3h": 3, "corte_4h": 4, "corte_5h": 5, "litio": 1, "corte_4h_litio": 4}


def _base():
    return yaml.safe_load(ARCHIVO.read_text(encoding="utf-8"))


def _escribir(carpeta, datos):
    ruta = Path(carpeta) / "sensibilidad.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return ruta


@pytest.fixture(scope="module")
def origen():
    """Ejecuciones de planes (sin R14, como la del 9 dic) y de emisiones_red, en una carpeta temporal."""
    with aislado() as amb:
        v1 = eval_planes.armar_v1(PRECIOS, amb.tmp / "linea_base_v1")
        amb.servir(Servidor())
        red = emisiones_red.ejecutar(date(2026, 11, 16), date(2026, 11, 22))
        yield v1, planes.ejecutar(v1, cortes_en_turno=True), red


@pytest.fixture(scope="module")
def resultado(origen):
    v1, cp, red = origen
    planta = {p.name: p.read_bytes() for p in PLANTA.iterdir()}
    antes = huellas(v1), huellas(cp), huellas(red)
    salida = calcular(cp, red, barrido=(4.75, 5.0))
    # planta, flexibilidad, v1, planes y emisiones quedan intactas
    assert {p.name: p.read_bytes() for p in PLANTA.iterdir()} == planta
    assert (huellas(v1), huellas(cp), huellas(red)) == antes
    return salida


@pytest.fixture(scope="module")
def filas(resultado):
    return {(f["escenario"], f["calendario"], f["r14"]): f
            for f in csv.DictReader(io.StringIO(resultado[0]["escenarios.csv"]))}


# --- escenarios --------------------------------------------------------------

def test_escenarios_completos(resultado, filas):
    archivos, informe = resultado
    assert list(archivos) == ["escenarios.csv", "curva_horas.csv", "cruce.csv", "informe.json"]
    assert json.loads(archivos["informe.json"]) == informe
    assert set(filas) == {(e, c, r) for e in HORAS for c in CALENDARIOS for r in ("activa", "inactiva")}


def test_base_sin_r14_reproduce_la_fase_1(filas):
    for calendario in CALENDARIOS:
        assert float(filas["base", calendario, "inactiva"]["ahorro_eur"]) == 14.459802
        assert filas["base", calendario, "inactiva"]["alcanza_umbral"] == "false"


def test_horas_por_escenario(resultado, filas):
    for nombre, horas in HORAS.items():
        obtenidas = resultado[1]["escenarios"][nombre]["horas_obtenidas_sin_r14_h"]
        assert len(obtenidas) == 3 and set(obtenidas.values()) == {horas}
        assert float(filas[nombre, "lunes_a_viernes", "inactiva"]["horas_corte_h"]) == horas


def test_subida_025_con_tope_2_da_2_horas(origen):
    prep = planes.preparar(origen[0])
    margen = sensibilidad.margenes(prep)
    assert set(margen.values()) == {1}
    cambiados = aplicar(prep, {c: {"subida_corte_c_h": 0.25, "horas_max_corte_h": 2} for c in margen}, {})
    res = sensibilidad._resolver(prep, "lunes_a_viernes", cambiados, True)
    assert set(horas_de_corte(res, margen).values()) == {2.0}
    # los cambios van sobre copias
    assert prep.flex["parametros"]["camara_masas"]["subida_corte_c_h"] == 1.0
    assert prep.planta.equipos.equipos["camara_masas"]["horas_max_corte_h"] == 2


def test_mas_horas_no_bajan_el_ahorro_y_r14_no_lo_sube(filas):
    for calendario in CALENDARIOS:
        for r14 in ("activa", "inactiva"):
            ahorros = [float(filas[e, calendario, r14]["ahorro_eur"])
                       for e in ("base", "corte_2h", "corte_3h", "corte_4h", "corte_5h")]
            assert ahorros == sorted(ahorros)
        for e in HORAS:
            con, sin = filas[e, calendario, "activa"], filas[e, calendario, "inactiva"]
            assert float(con["ahorro_eur"]) <= float(sin["ahorro_eur"])
            assert con["cortes_en_turno"] == "0" and int(sin["cortes_en_turno"]) > 0


def test_ventana_recortada_por_separado(filas):
    for calendario, dia in (("lunes_a_viernes", "2026-11-20"), ("lunes_a_sabado", "2026-11-21")):
        f = filas["litio", calendario, "activa"]
        assert f["dia_ventana_recortada"] == dia and float(f["ahorro_ventana_recortada_eur"]) > 0
        assert float(f["ahorro_eur"]) == pytest.approx(
            float(f["ahorro_ventana_recortada_eur"]) + float(f["ahorro_sin_ventana_recortada_eur"]), abs=2e-6)
        assert float(filas["base", calendario, "activa"]["ahorro_ventana_recortada_eur"]) == 0


def test_informe_con_ambito_componentes_y_limites(resultado):
    informe = resultado[1]
    assert "término de potencia" in informe["componentes"]["excluidos_no_horarios"]
    assert len(informe["componentes"]["incluidos"]) == 3
    assert "sin ningún cuarto de hora en P1" in informe["limites"][0]
    assert "término de potencia" in informe["limites"][1]
    assert informe["texto_kg"].startswith("intensidad media en tiempo real de ESIOS")
    assert informe["reglas_de_plan"]["reglas"] == ["R9", "R10", "R11"]
    assert "Toyota" in informe["escenarios"]["litio"]["fuente"]["horas_max_espera_carga_h"]
    assert "horas_max_espera_carga_h" in informe["escenarios"]["litio"]["supuesto"]


# --- barrido y cruce ----------------------------------------------------------

def test_cruce_de_las_camaras_sin_r14(resultado):
    cruce = {(c["calendario"], c["r14"], c["cargas"]): c for c in resultado[1]["cruce"]}
    c = cruce["lunes_a_viernes", "inactiva", "camaras"]
    assert c["horas_cruce_h"] == 5.0
    assert c["ahorro_punto_anterior_eur"] < c["umbral_eur"] <= c["ahorro_cruce_eur"]
    sin = cruce["lunes_a_viernes", "activa", "camaras"]
    assert sin["alcanza_umbral"] is False and sin["horas_cruce_h"] == "" and sin["ahorro_maximo_eur"] > 0
    assert "no alcanza el umbral" in sin["texto"]


def test_el_barrido_coincide_con_el_escenario(resultado, filas):
    for p in csv.DictReader(io.StringIO(resultado[0]["curva_horas.csv"])):
        if float(p["horas_validadas_h"]) == 5 and p["cargas"] == "camaras":
            assert p["ahorro_eur"] == filas["corte_5h", p["calendario"], p["r14"]]["ahorro_eur"]


def test_barrido_de_1_a_8_horas_de_a_15_minutos():
    b = sensibilidad.BARRIDO
    assert (b[0], b[-1], len(b)) == (1.0, 8.0, 29) and {y - x for x, y in zip(b, b[1:])} == {0.25}


def _puntos(ahorros, recortado=0.0):
    return [{"calendario": "c", "r14": "activa", "cargas": "camaras", "horas_validadas_h": float(h), "ahorro_eur": a,
             "umbral_eur": 10.0, "alcanza_umbral": a >= 10, "ahorro_sin_ventana_recortada_eur": a - recortado}
            for h, a in enumerate(ahorros, 1)]


def test_cruces_casos_de_borde():
    (c,) = cruces(_puntos([12.0, 13.0]))                   # alcanza en el primer punto: no hay anterior
    assert c["horas_cruce_h"] == 1.0 and c["ahorro_punto_anterior_eur"] == ""
    (c,) = cruces(_puntos([4.0, 10.0, 11.0]))              # igual al umbral, alcanza
    assert c["horas_cruce_h"] == 2.0 and c["ahorro_punto_anterior_eur"] == 4.0
    (c,) = cruces(_puntos([4.0, 7.0, 7.0]))                # no alcanza: el máximo y su primera hora
    assert c["alcanza_umbral"] is False and (c["ahorro_maximo_eur"], c["horas_maximo_h"]) == (7.0, 2.0)
    (c,) = cruces(_puntos([8.0, 11.0, 14.0], recortado=3.0))
    assert (c["horas_cruce_h"], c["horas_cruce_sin_ventana_recortada_h"]) == (2.0, 3.0)
    assert "ventana recortada, con 3 h" in c["texto"]


# --- repetición y frenos -------------------------------------------------------

def _chico(carpeta, **cambios):
    datos = _base()
    datos["escenarios"] = {n: datos["escenarios"][n] for n in ("base", "corte_2h", "litio")}
    datos["escenarios"]["corte_2h"].update(cambios)
    return _escribir(carpeta, datos)


def test_misma_entrada_misma_salida_y_ejecucion(origen, tmp_path, monkeypatch):
    _, cp, red = origen
    ruta = _chico(tmp_path)
    archivos, _ = calcular(cp, red, ruta, barrido=(1.0,))
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    carpeta = sensibilidad.ejecutar(cp, red, ruta, barrido=(1.0,))
    for nombre, contenido in archivos.items():
        assert (carpeta / nombre).read_bytes() == contenido.encode("utf-8"), nombre
    assert json.loads((carpeta / "run.json").read_text(encoding="utf-8"))["estado"] == "terminada"


def test_horas_distintas_de_las_esperadas_frena(origen, tmp_path):
    _, cp, red = origen
    with pytest.raises(SensibilidadInvalida, match="corte_2h: se esperaban 3,00 h"):
        calcular(cp, red, _chico(tmp_path, horas_esperadas_h=3), barrido=(1.0,))


# --- lector estricto ------------------------------------------------------------

def test_lee_el_archivo_real():
    escenarios = leer_escenarios(ARCHIVO, FLEX)
    assert list(escenarios) == list(HORAS)
    assert escenarios["litio"].carretillas == {"horas_max_espera_carga_h": 24}


@pytest.mark.parametrize("cambiar, mensaje", [
    (lambda d: d["escenarios"]["corte_2h"].update(otra=1), "claves desconocidas"),
    (lambda d: d["escenarios"]["corte_2h"]["camaras"].update(holgura_c=0), "claves desconocidas"),
    (lambda d: d["escenarios"]["corte_2h"]["camaras"].pop("horas_max_corte_h"), "faltan claves"),
    (lambda d: d["escenarios"]["corte_2h"].pop("horas_esperadas_h"), "horas_esperadas_h va si"),
    (lambda d: d["escenarios"]["corte_2h"].update(horas_esperadas_h=2.1), "múltiplo de un cuarto"),
    (lambda d: d["escenarios"]["corte_2h"]["supuesto"].pop("subida_corte_c_h"), "no está en supuesto ni tiene fuente"),
    (lambda d: d["escenarios"]["corte_2h"]["camaras"].update(subida_corte_c_h=0), "mayor que 0"),
    (lambda d: d["escenarios"]["litio"]["carretillas"].update(horas_max_espera_carga_h=25), "menor o igual a 24"),
    (lambda d: d["escenarios"]["base"].update(carretillas={"horas_max_espera_carga_h": 1}), "claves desconocidas"),
    (lambda d: d["escenarios"].pop("base"), "faltan"),
    (lambda d: d["escenarios"].update(vacio={"descripcion": "nada"}), "no cambia nada"),
    (lambda d: d["base"].update(huella="00000000"), "otra flexibilidad"),
])
def test_lector_estricto(tmp_path, cambiar, mensaje):
    datos = _base()
    cambiar(datos)
    with pytest.raises(SensibilidadInvalida, match=mensaje):
        leer_escenarios(_escribir(tmp_path, datos), FLEX)


def test_clave_repetida(tmp_path):
    ruta = tmp_path / "sensibilidad.yaml"
    ruta.write_text(ARCHIVO.read_text(encoding="utf-8") + "\n  litio:\n    descripcion: otra\n", encoding="utf-8")
    with pytest.raises(SensibilidadInvalida, match="repetida"):
        leer_escenarios(ruta, FLEX)
