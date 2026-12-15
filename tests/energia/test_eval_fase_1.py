# Pruebas del set evals/energia/fase_1.json, sin red y sin API, con la misma función que usa core.evaluacion.
# Los casos que solo reusan uno de planes_fase_1 (C1, C4, C6 y C7) ya se corren en test_planes.py.
import pytest

from core import documentador, llm
from core.evaluacion import cargar_set
from energia import eval_fase_1

SET = cargar_set("energia", eval_fase_1.SET)
PROPIOS = [c for c in SET.casos if "comprobar" in c.entrada]


def test_el_set_es_valido_y_cada_caso_tiene_comprobacion():
    assert [c.id[:3].rstrip("_") for c in SET.casos] == [f"C{i}" for i in range(1, 13)]
    for c in SET.casos:
        assert c.metadatos["respuesta"]
        if "comprobar" in c.entrada:
            assert c.entrada["comprobar"] in eval_fase_1.COMPROBACIONES
        else:
            nombre_set, caso_id = c.entrada["reusa"].split("/")
            assert caso_id in {x.id for x in cargar_set("energia", nombre_set).casos}
    assert [c.id for c in SET.casos if c.esperado["conocido"]] == []


@pytest.mark.parametrize("caso", PROPIOS, ids=[c.id for c in PROPIOS])
def test_caso(caso):
    antes = (documentador.CARPETA, llm._crear_cliente)
    salida = eval_fase_1.correr_caso(caso.entrada)
    assert salida["cumple"] is caso.esperado["cumple"], salida["detalle"]
    assert salida["conocido"] == caso.esperado["conocido"]
    assert (documentador.CARPETA, llm._crear_cliente) == antes        # el entorno aislado se restituye
