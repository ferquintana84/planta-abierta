# Prueba de punta a punta de la fase 1: prompts, llm, documentador y gasto juntos.
# Llama a la API real con Haiku (dos llamadas, unos centavos) y escribe en runs/pruebas/.
# Se corre a mano: .venv/bin/python -m pytest -m api tests/test_punta_a_punta.py -q
import json
from datetime import datetime

import pytest

from core import gasto, llm, prompts
from core.config import MODELO_BARATO
from core.documentador import Corrida

MENSAJES = [{"role": "user", "content": "¿Cómo se saluda a la mañana?"}]


def corrida_con_saludo(nombre):
    """Una Corrida real con una llamada que usa prompts/pruebas/saludo.md como sistema."""
    sistema = prompts.cargar("pruebas/saludo.md")
    with Corrida("pruebas", nombre, {"prompt": sistema.ruta}) as c:
        r = llm.llamar(c, "saludar", MENSAJES, sistema=sistema, modelo=MODELO_BARATO,
                       max_tokens=256, esfuerzo="low")
    return c, r


def leer_run(corrida):
    return json.loads((corrida.carpeta / "run.json").read_text(encoding="utf-8"))


@pytest.mark.api
def test_punta_a_punta(tmp_path, monkeypatch):
    # Prompts en carpeta temporal; las corridas van a runs/ real
    carpeta_prompts = tmp_path / "prompts"
    (carpeta_prompts / "pruebas").mkdir(parents=True)
    monkeypatch.setattr(prompts, "CARPETA", carpeta_prompts)
    monkeypatch.setattr(llm, "_cliente", None)
    saludo = carpeta_prompts / "pruebas" / "saludo.md"

    mes = datetime.now().strftime("%Y-%m")
    antes = gasto.calcular(mes).lineas.get("pruebas")
    corridas_antes = antes.corridas if antes else 0

    # Primera corrida con el prompt original
    saludo.write_text("Respondé en una palabra.", encoding="utf-8")
    c1, r1 = corrida_con_saludo("punta_a_punta")

    # Segunda corrida con una coma de más: tiene que cambiar la versión
    saludo.write_text("Respondé, en una palabra.", encoding="utf-8")
    c2, r2 = corrida_con_saludo("punta_a_punta")

    run1, run2 = leer_run(c1), leer_run(c2)
    assert c1.carpeta != c2.carpeta
    assert run1["estado"] == run2["estado"] == "terminada"

    versiones1 = run1["prompts"]["pruebas/saludo.md"]
    versiones2 = run2["prompts"]["pruebas/saludo.md"]
    assert len(versiones1) == len(versiones2) == 1
    assert versiones1 != versiones2

    assert r1.costo > 0 and r2.costo > 0
    assert run1["costo_total"] > 0 and run2["costo_total"] > 0

    assert (c1.carpeta / "resumen.md").is_file()
    assert (c2.carpeta / "resumen.md").is_file()

    despues = gasto.calcular(mes).lineas["pruebas"]
    assert despues.corridas >= corridas_antes + 2
