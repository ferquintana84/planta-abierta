# Pruebas de core.gasto, con pasos.jsonl armados a mano en carpetas temporales.
import json

import pytest

from core import documentador, gasto


@pytest.fixture
def runs(tmp_path, monkeypatch):
    carpeta = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", carpeta)
    return carpeta


def modelo(fin, costo, entrada=100, salida=20, estado="hecho"):
    return {"tipo": "modelo", "estado": estado, "fin": fin, "costo": costo,
            "tokens": {"entrada": entrada, "salida": salida, "cache_lectura": 0,
                       "cache_escritura_5m": 0, "cache_escritura_1h": 0}}


def codigo(fin):
    return {"tipo": "codigo", "estado": "hecho", "fin": fin, "salida": 1}


def corrida(runs, linea, nombre, pasos, run=None):
    """Arma runs/<linea>/<nombre>/pasos.jsonl; cada paso es un dict o una línea cruda."""
    carpeta = runs / linea / nombre
    carpeta.mkdir(parents=True)
    lineas = [p if isinstance(p, str) else json.dumps(p) for p in pasos]
    (carpeta / "pasos.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    if run is not None:
        (carpeta / "run.json").write_text(json.dumps(run), encoding="utf-8")


NOV = "2026-11-05T10:00:00-03:00"
OCT = "2026-10-31T22:00:00-03:00"


def test_suma_por_linea(runs):
    corrida(runs, "kit", "a", [modelo(NOV, 0.01, 100, 20), modelo(NOV, 0.02, 300, 40)])
    corrida(runs, "kit", "b", [modelo(NOV, 0.005)])
    corrida(runs, "hipotesis", "c", [modelo(NOV, 0.1, 1000, 200)])
    g = gasto.calcular("2026-11")
    kit, hip = g.lineas["kit"], g.lineas["hipotesis"]
    assert (kit.corridas, kit.llamadas, kit.tokens_entrada, kit.tokens_salida) == (2, 3, 500, 80)
    assert kit.costo == pytest.approx(0.035)
    assert (hip.corridas, hip.llamadas) == (1, 1)
    assert g.total == pytest.approx(0.135)
    assert g.avisos == []


def test_pasos_de_codigo_no_suman_costo(runs):
    corrida(runs, "kit", "a", [codigo(NOV), modelo(NOV, 0.01), codigo(NOV)])
    t = gasto.calcular("2026-11").lineas["kit"]
    assert t.llamadas == 1
    assert t.costo == pytest.approx(0.01)


def test_filtro_por_mes(runs):
    # El 31 de octubre a las 22 h de Buenos Aires es octubre, aunque en UTC ya sea noviembre
    corrida(runs, "kit", "a", [modelo(OCT, 0.5), modelo(NOV, 0.01)])
    corrida(runs, "kit", "b", [modelo(OCT, 0.3)])
    nov = gasto.calcular("2026-11").lineas["kit"]
    assert (nov.corridas, nov.llamadas) == (1, 1)
    assert nov.costo == pytest.approx(0.01)
    assert gasto.calcular("2026-10").lineas["kit"].costo == pytest.approx(0.8)


def test_corrida_caida_a_la_mitad_igual_cuenta(runs):
    corrida(runs, "kit", "caida", [modelo(NOV, 0.04)],
            run={"estado": "en curso", "fin": None, "costo_total": 0.0})
    corrida(runs, "kit", "sin_run", [modelo(NOV, 0.01)])
    t = gasto.calcular("2026-11").lineas["kit"]
    assert t.corridas == 2
    assert t.costo == pytest.approx(0.05)


def test_linea_cortada_se_avisa_y_no_rompe(runs):
    corrida(runs, "kit", "caida", [modelo(NOV, 0.02), '{"tipo": "modelo", "fin": "2026-11'])
    g = gasto.calcular("2026-11")
    assert g.lineas["kit"].costo == pytest.approx(0.02)
    assert len(g.avisos) == 1
    assert "runs/kit/caida/pasos.jsonl, línea 2" in g.avisos[0]
    assert str(runs) not in g.avisos[0]  # ruta relativa, no absoluta


def test_mes_sin_corridas(runs, capsys):
    corrida(runs, "kit", "a", [modelo(NOV, 0.01)])
    g = gasto.calcular("2026-09")
    assert g.lineas == {}
    assert g.total == 0
    assert gasto.main(["--mes", "2026-09"]) == 0
    assert "No hay corridas registradas en 2026-09." in capsys.readouterr().out


def test_sin_carpeta_runs(runs):
    assert gasto.calcular("2026-11").lineas == {}


def test_porcentaje_del_tope(runs):
    corrida(runs, "kit", "a", [modelo(NOV, 2.0)])
    corrida(runs, "hipotesis", "b", [modelo(NOV, 0.5)])
    g = gasto.calcular("2026-11")
    assert g.porcentaje_tope == pytest.approx(10.0)  # 2,5 de 25
    texto = gasto.formatear(g)
    assert "usado: 10,00 %" in texto
    assert "Solo cuenta lo registrado en runs/" in texto


def test_informe_muestra_seis_decimales(runs):
    corrida(runs, "kit", "a", [modelo(NOV, 0.0000295)])
    assert "0,000029" in gasto.formatear(gasto.calcular("2026-11"))


def test_mes_mal_escrito(runs):
    with pytest.raises(SystemExit) as salida:
        gasto.main(["--mes", "2026-13"])
    assert salida.value.code == 2
