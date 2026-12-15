# Pruebas de core.config, sin llamar a la API ni leer la clave real.
import importlib

import pytest


@pytest.fixture
def config(monkeypatch):
    """Importa core.config sin clave y sin cargar el archivo de claves."""
    import dotenv
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    import core.config
    return importlib.reload(core.config)


def test_importar_sin_clave_no_falla(config):
    assert config.MODELO_BARATO == "claude-haiku-5-5"


def test_pedir_clave_sin_clave_da_error_claro(config):
    with pytest.raises(config.FaltaClave, match="ANTHROPIC_API_KEY"):
        config.obtener_clave()


def test_clave_vacia_cuenta_como_falta(config, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    with pytest.raises(config.FaltaClave):
        config.obtener_clave()


def test_clave_presente(config, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    assert config.obtener_clave() == "clave-de-prueba"


def test_costo_sonnet(config):
    # 10.000 × 2 + 2.000 × 10, por millón
    assert config.costo(config.MODELO_MEDIO, 10_000, 2_000) == pytest.approx(0.04)


def test_costo_opus(config):
    # 10.000 × 4 + 2.000 × 20, por millón
    assert config.costo(config.MODELO_FUERTE, 10_000, 2_000) == pytest.approx(0.08)


def test_haiku_justo_en_el_umbral_es_tramo_barato(config):
    # 100.000 × 0,10 + 10.000 × 0,50, por millón
    assert config.costo(config.MODELO_BARATO, 100_000, 10_000) == pytest.approx(0.015)


def test_haiku_un_token_arriba_es_tramo_caro(config):
    # 100.001 × 0,50 + 10.000 × 2,50, por millón
    assert config.costo(config.MODELO_BARATO, 100_001, 10_000) == pytest.approx(0.0750005)


def test_haiku_la_cache_hace_cruzar_el_umbral(config):
    # 60.000 de entrada solos quedan abajo; con 50.000 de caché pasan el umbral
    precio = config.PRECIOS[config.MODELO_BARATO]
    assert config.tarifa_para(config.MODELO_BARATO, 60_000) == precio.normal
    assert config.tarifa_para(
        config.MODELO_BARATO, 60_000, cache_lectura=50_000
    ) == precio.largo


def test_costo_haiku_con_cache_en_tramo_largo(config):
    # 60.000 × 0,50 + 50.000 × 0,05 + 1.000 × 2,50, por millón
    assert config.costo(
        config.MODELO_BARATO, 60_000, 1_000, cache_lectura=50_000
    ) == pytest.approx(0.035)


def test_costo_opus_con_lectura_de_cache(config):
    # 10.000 × 4 + 2.000 × 20 + 100.000 × 0,20, por millón
    assert config.costo(
        config.MODELO_FUERTE, 10_000, 2_000, cache_lectura=100_000
    ) == pytest.approx(0.10)


def test_costo_sonnet_escritura_1h(config):
    # 10.000 × 4, por millón
    assert config.costo(
        config.MODELO_MEDIO, 0, 0, cache_escritura_1h=10_000
    ) == pytest.approx(0.04)


def test_modelo_desconocido(config):
    with pytest.raises(ValueError):
        config.costo("claude-inexistente", 1, 1)
