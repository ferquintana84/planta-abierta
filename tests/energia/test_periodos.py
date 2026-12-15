# Pruebas de energia.periodos con los datos regulados reales de regulados/2026/.
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from energia.periodos import cargar_periodos, cargar_precios, periodo

RAIZ = Path(__file__).resolve().parents[2]
REGULADOS = RAIZ / "regulados" / "2026"
MADRID = ZoneInfo("Europe/Madrid")


@pytest.fixture(scope="module")
def cal():
    return cargar_periodos(REGULADOS / "periodos_peninsula.yaml")


@pytest.mark.parametrize("caso, momento, esperado", [
    ("alta 10:00", (2026, 1, 14, 10, 0), "P1"),
    ("alta 08:30", (2026, 1, 14, 8, 30), "P2"),
    ("alta 03:00", (2026, 1, 14, 3, 0), "P6"),
    ("alta 23:00", (2026, 1, 14, 23, 0), "P2"),
    ("media alta 10:00", (2026, 3, 11, 10, 0), "P2"),
    ("media alta 15:00", (2026, 3, 11, 15, 0), "P3"),
    ("media 10:00", (2026, 6, 10, 10, 0), "P3"),
    ("media 15:00", (2026, 6, 10, 15, 0), "P4"),
    ("baja 10:00", (2026, 4, 15, 10, 0), "P4"),
    ("baja 15:00", (2026, 4, 15, 15, 0), "P5"),
    ("sábado", (2026, 1, 10, 10, 0), "P6"),
    ("6 de enero", (2026, 1, 6, 10, 0), "P6"),
])
def test_periodo(cal, caso, momento, esperado):
    assert periodo(datetime(*momento, tzinfo=MADRID), cal) == esperado


def test_seis_de_enero_sale_de_la_lista_de_festivos(cal):
    assert datetime(2026, 1, 6).date() in cal.festivos
    assert "festivos.fuente" in cal.pendientes


def test_sin_zona_es_error(cal):
    with pytest.raises(ValueError, match="zona horaria"):
        periodo(datetime(2026, 1, 14, 10), cal)


def test_utc_se_clasifica_por_hora_local(cal):
    # 14 ene 08:30 UTC son las 09:30 en Madrid (invierno, UTC+1): P1, no P2
    assert periodo(datetime(2026, 1, 14, 8, 30, tzinfo=timezone.utc), cal) == "P1"


def test_precios():
    peajes = cargar_precios(REGULADOS / "peajes_6.1TD.yaml")
    cargos = cargar_precios(REGULADOS / "cargos.yaml")
    assert peajes.tarifa == "6.1TD" and peajes.unidad == "EUR/kWh"
    assert peajes.valores["P1"] == 0.026785
    assert cargos.valores["P6"] == 0.001559
    assert set(peajes.valores) == set(cargos.valores) == {"P1", "P2", "P3", "P4", "P5", "P6"}
