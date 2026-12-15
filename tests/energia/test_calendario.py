# Pruebas de energia.calendario y del reparto por escenario en el balance.
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from energia import yaml_estricto
from energia.calendario import cargar_festivos, es_produccion, horas_escenario, validar_calendario
from energia.planta import cargar_planta

RAIZ = Path(__file__).resolve().parents[2]
REFERENCIA = RAIZ / "plantas" / "referencia"
MADRID = ZoneInfo("Europe/Madrid")


@pytest.fixture(scope="module")
def calendario():
    return validar_calendario(yaml_estricto.leer(REFERENCIA / "calendario.yaml"), "calendario.yaml")


@pytest.fixture(scope="module")
def festivos(calendario):
    return cargar_festivos(calendario.festivos_produccion)[1]


def test_dias_produccion_lunes_a_viernes(calendario, festivos):
    horas = horas_escenario(calendario, "lunes_a_viernes", festivos)
    assert horas.dias_produccion == 254
    assert horas.horas_produccion == 4064
    assert horas.horas_fuera == 8760 - 4064
    assert horas.horas_fuera_nocturnas == 8


def test_quince_de_agosto_cuenta_solo_en_lunes_a_sabado(calendario, festivos):
    # 52 sábados en 2026; el 15 ago es sábado y festivo: 254 + 52 − 1
    assert horas_escenario(calendario, "lunes_a_sabado", festivos).dias_produccion == 305


def test_aire_factor_calculado():
    base = cargar_planta(REFERENCIA).balances["lunes_a_viernes"]
    assert base.por_equipo_kwh["aire_comprimido"] == pytest.approx(22500)
    assert base.derivados["aire_comprimido.factor_carga"] == pytest.approx(0.1795, abs=0.0001)


def test_lunes_a_sabado_conserva_energia_de_produccion():
    balances = cargar_planta(REFERENCIA).balances
    base, sabado = balances["lunes_a_viernes"], balances["lunes_a_sabado"]
    for equipo in ("proceso", "aire_comprimido", "carretillas",
                   "camara_recepcion_carne", "camara_congelacion", "secaderos"):
        assert sabado.por_equipo_kwh[equipo] == pytest.approx(base.por_equipo_kwh[equipo])
    # La celda conserva su parte en turno (3 kW × 4.064 h); el reposo sigue al escenario
    assert sabado.por_equipo_kwh["celda_paletizado"] == pytest.approx(3 * 4064 + 0.2 * (8760 - 4880))
    # Las cargas fijas siguen al turno del escenario evaluado
    assert sabado.por_equipo_kwh["cargas_fijas"] == pytest.approx(18 * 4880 + 3 * (8760 - 4880))


def test_es_produccion(calendario, festivos):
    assert es_produccion(datetime(2026, 1, 14, 10, tzinfo=MADRID), calendario, "lunes_a_viernes", festivos)
    assert not es_produccion(datetime(2026, 1, 14, 23, tzinfo=MADRID), calendario, "lunes_a_viernes", festivos)
    assert not es_produccion(datetime(2026, 1, 6, 10, tzinfo=MADRID), calendario, "lunes_a_viernes", festivos)
    assert es_produccion(datetime(2026, 1, 10, 10, tzinfo=MADRID), calendario, "lunes_a_sabado", festivos)
