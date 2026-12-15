# La tabla de energia/eval_roturas.py sigue aplicando al código: cada caso del set fase_1 tiene al menos una
# rotura, y cada texto a romper está una sola vez en su archivo. La rotura misma no corre acá (tarda unos 25 s):
# .venv/bin/python -m energia.eval_roturas
from core.evaluacion import cargar_set
from energia.calendario import RAIZ
from energia.eval_roturas import ROTURAS


def test_cada_caso_del_set_tiene_su_rotura():
    casos = [c.id.split("_")[0] for c in cargar_set("energia", "fase_1").casos]
    assert list(dict.fromkeys(r[0] for r in ROTURAS)) == casos


def test_cada_texto_a_romper_esta_una_vez():
    for caso, archivo, actual, roto, _ in ROTURAS:
        assert (RAIZ / archivo).read_text(encoding="utf-8").count(actual) == 1, caso
        assert roto != actual, caso
