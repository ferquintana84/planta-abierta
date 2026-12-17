# La tabla de energia/eval_roturas.py sigue aplicando al código: cada caso del set fase_1 tiene al menos una
# rotura, y cada texto a romper está una sola vez en su archivo. La rotura misma no corre acá (tarda unos 25 s):
# .venv/bin/python -m energia.eval_roturas
import csv
import json

import pytest

from core import documentador
from core.evaluacion import cargar_set
from energia import eval_roturas
from energia.calendario import RAIZ
from energia.eval_roturas import ROTURAS


def test_cada_caso_del_set_tiene_su_rotura():
    casos = [c.id.split("_")[0] for c in cargar_set("energia", "fase_1").casos]
    assert list(dict.fromkeys(r[0] for r in ROTURAS)) == casos


def test_cada_texto_a_romper_esta_una_vez():
    for caso, archivo, actual, roto, _ in ROTURAS:
        assert (RAIZ / archivo).read_text(encoding="utf-8").count(actual) == 1, caso
        assert roto != actual, caso


def _correr_simulado(no_falla=None, control="pasa"):
    """Reemplazo de correr(): sin rotura, todos en `control`; con rotura, falla su caso, salvo el de no_falla."""
    def correr(rotura=None):
        estados = {f"C{i}": "pasa" if rotura else control for i in range(1, 13)}
        if rotura and rotura[0] != no_falla:
            estados[rotura[0]] = "falla"
        return estados
    return correr


def test_guarda_su_ejecucion(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path)
    monkeypatch.setattr(eval_roturas, "correr", _correr_simulado())
    assert eval_roturas.main([]) == 0
    carpeta = next((tmp_path / "energia").glob("*_eval_roturas_fase_1"))
    assert str(carpeta) in capsys.readouterr().out
    filas = list(csv.DictReader((carpeta / "roturas.csv").open(encoding="utf-8")))
    assert [f["caso"] for f in filas] == [r[0] for r in ROTURAS] and {f["falla_el_caso"] for f in filas} == {"true"}
    run = json.loads((carpeta / "run.json").read_text(encoding="utf-8"))
    assert run["estado"] == "terminada" and run["pasos"] == 1 + len(ROTURAS)


def test_una_rotura_que_no_hace_fallar_su_caso_da_error(monkeypatch, tmp_path):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path)
    monkeypatch.setattr(eval_roturas, "correr", _correr_simulado(no_falla="C4"))
    assert eval_roturas.main(["--casos", "C4", "C1"]) == 1


def test_frena_si_el_control_no_pasa(monkeypatch, tmp_path):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path)
    monkeypatch.setattr(eval_roturas, "correr", _correr_simulado(control="falla"))
    with pytest.raises(SystemExit, match="sin rotura, no pasan todos"):
        eval_roturas.main([])
