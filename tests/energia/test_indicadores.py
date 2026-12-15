# Pruebas de energia.indicadores sin red y sin API. Cada prueba arma su propia v1 en tmp_path con
# linea_base.calcular() sobre la copia de precios de tests/energia/datos/linea_base/ (ver FUENTE.md).
import json
import shutil
from functools import lru_cache
from pathlib import Path

import pytest

from core import documentador
from energia import indicadores, linea_base
from energia.indicadores import IndicadoresInvalidos, calcular, huellas, leer_criterios

RAIZ = Path(__file__).resolve().parents[2]
PRECIOS = Path(__file__).resolve().parent / "datos" / "linea_base" / "precios_omie"
V1_REAL = RAIZ / "runs" / "energia" / "2026-11-27_11-29-11_linea_base_v1"


@lru_cache(maxsize=None)
def _archivos_v1():
    return linea_base.calcular(PRECIOS)[0]


@pytest.fixture
def v1(tmp_path):
    """Una carpeta con los archivos de una linea_base_v1, como la que deja la ejecución."""
    carpeta = tmp_path / "linea_base_v1"
    carpeta.mkdir()
    for nombre, contenido in _archivos_v1().items():
        (carpeta / nombre).write_text(contenido, encoding="utf-8")
    return carpeta


@pytest.fixture
def planta_sin_masas(tmp_path):
    """Copia de plantas/referencia con camara_masas.se_mueve: false."""
    destino = tmp_path / "planta"
    shutil.copytree(RAIZ / "plantas" / "referencia", destino)
    ruta = destino / "equipos.yaml"
    texto = ruta.read_text(encoding="utf-8")
    inicio = texto.index("  camara_masas:")
    i = texto.index("se_mueve: true", inicio)
    ruta.write_text(texto[:i] + "se_mueve: false" + texto[i + len("se_mueve: true"):], encoding="utf-8")
    return destino


def _por(informe, clave, escenario, campo, valor):
    return next(f for f in informe[clave] if f["escenario"] == escenario and f[campo] == valor)


@pytest.mark.parametrize("escenario", ["lunes_a_viernes", "lunes_a_sabado"])
def test_sumas_dan_el_total_de_la_v1(v1, escenario):
    _, informe = calcular(v1)
    v1_informe = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))
    total_kwh = v1_informe["escenarios"][escenario]["energia_kwh"]["total"]
    total_eur = v1_informe["escenarios"][escenario]["costo_eur"]["total"]
    for clave in ("por_equipo", "por_periodo", "movible"):
        filas = [f for f in informe[clave] if f["escenario"] == escenario]
        assert sum(f["energia_kwh"] for f in filas) == pytest.approx(total_kwh, abs=1e-3), clave
        assert sum(f["costo_eur"] for f in filas) == pytest.approx(total_eur, abs=1e-3), clave
        assert sum(f["energia_pct"] for f in filas) == pytest.approx(100, abs=1e-6), clave
        for f in filas:
            # cada valor del informe va redondeado a 6 decimales: la suma de tres puede diferir en 1,5e-6
            assert f["mercado_eur"] + f["peaje_eur"] + f["cargo_eur"] == pytest.approx(f["costo_eur"], abs=5e-6)
    assert [f["periodo"] for f in informe["por_periodo"] if f["escenario"] == escenario] == \
        ["P1", "P2", "P3", "P4", "P5", "P6"]


def test_jueves_19(v1):
    _, informe = calcular(v1)
    jueves = next(o for o in informe["oportunidad"] if o["dia"] == "2026-11-19")
    assert jueves["inicio_min_omie"] == "2026-11-19T12:15:00+01:00"
    assert jueves["omie_eur_mwh"] == -0.3 and jueves["total_eur_mwh"] == 26.417 and jueves["periodo"] == "P2"
    assert jueves["inicio_min_total"] == "2026-11-19T04:15:00+01:00"
    assert jueves["omie_eur_mwh_2"] == 1.0 and jueves["total_eur_mwh_2"] == 2.588 and jueves["periodo_2"] == "P6"
    assert jueves["coinciden"] is False
    assert sum(o["coinciden"] for o in informe["oportunidad"]) == 6


def test_lo_que_se_mueve_sale_del_yaml(v1):
    _, informe = calcular(v1)
    assert informe["se_mueven"]["equipos"] == [
        "camara_recepcion_carne", "camara_masas", "camara_frescos", "carretillas"]
    assert informe["publicable"] is True and informe["marca"] is None
    g = _por(informe, "movible", "lunes_a_viernes", "grupo", "se mueve")
    assert g["energia_kwh"] == pytest.approx(7688.094, abs=1e-3)
    assert g["energia_pct"] == pytest.approx(13.445, abs=1e-3)
    assert g["costo_pct"] == pytest.approx(12.830, abs=1e-3)


def test_planta_distinta_frena_por_defecto(v1, planta_sin_masas):
    # Simula que la planta que nombra la v1 cambió después: sin opción explícita, frena
    v1_informe = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))
    v1_informe["planta"]["carpeta"] = str(planta_sin_masas)      # ruta absoluta, la de la copia cambiada
    (v1 / "informe.json").write_text(json.dumps(v1_informe, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    with pytest.raises(IndicadoresInvalidos, match="no es la de la línea de base.*--planta-distinta"):
        calcular(v1)


def test_planta_distinta_con_opcion_explicita(v1, planta_sin_masas):
    _, normal = calcular(v1)
    _, distinto = calcular(v1, planta_distinta=planta_sin_masas)
    assert distinto["publicable"] is False
    assert distinto["marca"] == "no publicable: planta distinta de la línea de base"
    assert indicadores.decision(distinto).startswith("NO PUBLICABLE: PLANTA DISTINTA")
    assert "camara_masas" not in distinto["se_mueven"]["equipos"]
    antes = _por(normal, "movible", "lunes_a_viernes", "grupo", "se mueve")
    despues = _por(distinto, "movible", "lunes_a_viernes", "grupo", "se mueve")
    assert antes["energia_kwh"] - despues["energia_kwh"] == pytest.approx(1209.6, abs=1e-3)
    assert _por(distinto, "por_equipo", "lunes_a_viernes", "equipo", "camara_masas")["se_mueve"] == "no"


def test_peaje_cargo_contra_p6(v1):
    _, informe = calcular(v1)
    por = {f["periodo"]: f for f in informe["peaje_cargo"]}
    assert por["P2"]["peaje_mas_cargo_eur_mwh"] == pytest.approx(26.717)
    assert por["P2"]["diferencia_con_p6_eur_mwh"] == pytest.approx(25.129)
    assert por["P6"]["peaje_mas_cargo_eur_mwh"] == pytest.approx(1.588)
    assert por["P6"]["diferencia_con_p6_eur_mwh"] == 0


def test_umbral(v1):
    _, informe = calcular(v1)
    u = next(f for f in informe["umbral"] if f["escenario"] == "lunes_a_viernes")
    assert u["umbral_pct"] == 2
    assert u["umbral_eur"] == pytest.approx(118.40, abs=0.01)
    assert u["ahorro_necesario_pct"] == pytest.approx(15.59, abs=0.01)
    assert informe["criterio_umbral"]["estado"] == "provisional, criterio propio del proyecto"


def test_criterios_estrictos(tmp_path):
    criterio = leer_criterios()
    assert criterio["fuente"] == "documento fundacional, sección 7.3, decidido el 26 nov 2026"
    malo = tmp_path / "criterios.yaml"
    malo.write_text((RAIZ / "evals" / "energia" / "criterios_fase_1.yaml").read_text(encoding="utf-8")
                    .replace("  estado:", "  esatdo: x\n  estado:"), encoding="utf-8")
    with pytest.raises(IndicadoresInvalidos, match=r"claves desconocidas \['esatdo'\]"):
        leer_criterios(malo)


def test_misma_entrada_misma_salida(v1):
    primero, _ = calcular(v1)
    segundo, _ = calcular(v1)
    assert list(primero) == ["equipos.csv", "movible.csv", "periodos.csv", "peaje_cargo.csv",
                             "oportunidad.csv", "umbral.csv", "informe.json"]
    for nombre in primero:
        assert primero[nombre].encode("utf-8") == segundo[nombre].encode("utf-8"), nombre


@pytest.mark.skipif(not V1_REAL.exists(), reason="runs/ no está (fuera de git)")
def test_la_v1_de_prueba_es_la_v1_real(v1):
    for nombre in ("curva_lunes_a_viernes.csv", "curva_lunes_a_sabado.csv"):
        assert (v1 / nombre).read_bytes() == (V1_REAL / nombre).read_bytes(), nombre


def test_v1_no_se_modifica(v1, tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    antes = huellas(v1)
    carpeta = indicadores.ejecutar(v1)
    assert huellas(v1) == antes
    informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    assert informe["linea_base"]["huellas"] == antes
    assert sorted(p.name for p in carpeta.iterdir()) == sorted(
        ["run.json", "pasos.jsonl", "resumen.md", "equipos.csv", "movible.csv", "periodos.csv",
         "peaje_cargo.csv", "oportunidad.csv", "umbral.csv", "informe.json"])
