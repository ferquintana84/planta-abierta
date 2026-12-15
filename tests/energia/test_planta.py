# Pruebas de energia.planta con la planta de referencia real y copias modificadas en tmp_path.
import shutil
from pathlib import Path

import pytest
import yaml

from energia.planta import (
    InventarioSobreCalibracion, PlantaInvalida, RestoSobreTope, cargar_planta,
)

RAIZ = Path(__file__).resolve().parents[2]
REFERENCIA = RAIZ / "plantas" / "referencia"


@pytest.fixture
def copia(tmp_path):
    """Copia de la planta de referencia; las referencias a regulados/ siguen apuntando al repo."""
    destino = tmp_path / "planta"
    shutil.copytree(REFERENCIA, destino)
    return destino


def modificar(carpeta, archivo, cambio):
    """Lee un YAML de la copia, le aplica cambio(datos) y lo vuelve a escribir."""
    ruta = carpeta / archivo
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    cambio(datos)
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True, sort_keys=False), encoding="utf-8")


def reemplazar(carpeta, archivo, viejo, nuevo):
    ruta = carpeta / archivo
    texto = ruta.read_text(encoding="utf-8")
    assert texto.count(viejo) == 1, f"{viejo!r} tiene que aparecer una sola vez en {archivo}"
    ruta.write_text(texto.replace(viejo, nuevo), encoding="utf-8")


def test_carga_valida():
    planta = cargar_planta(REFERENCIA)
    base = planta.balances["lunes_a_viernes"]
    assert base.derivados["dias_produccion"] == 254
    assert base.inventario_kwh / 1000 == pytest.approx(1944.60, abs=0.01)
    assert 1025.3 <= base.resto_kwh / 1000 <= 1025.5
    assert base.fraccion_resto == pytest.approx(0.3453, abs=0.0001)
    sabado = planta.balances["lunes_a_sabado"]
    assert sabado.derivados["dias_produccion"] == 305
    assert sabado.fraccion_resto == pytest.approx(0.3412, abs=0.0001)
    assert "equipos.carretillas.cargador_kw" in planta.supuestos
    assert "calendario.festivos_sin_autonomicos_ni_locales" in planta.supuestos
    assert "festivos.fuente" in planta.pendientes
    for campo in ("capacidad_util_kwh", "cargador_kw", "rendimiento_carga"):
        assert f"equipos.carretillas.{campo}" in planta.pendientes
    # La densidad tiene fuente: no es supuesto
    assert "equipos.camara_masas.densidad_w_m2" not in planta.supuestos


def test_camara_desplazable_sin_limite_es_error(copia):
    def sin_limite(datos):
        datos["equipos"]["camara_masas"]["limite_legal_c"] = None
        del datos["equipos"]["camara_masas"]["fuente"]["limite_legal_c"]
    modificar(copia, "equipos.yaml", sin_limite)
    with pytest.raises(PlantaInvalida, match=r"camara_masas.*se_mueve.*limite_legal_c"):
        cargar_planta(copia)


def test_resto_sobre_tope_frena(copia):
    modificar(copia, "contrato.yaml", lambda d: d.update(tope_resto_sin_asignar=0.30))
    with pytest.raises(RestoSobreTope, match="resto sin asignar"):
        cargar_planta(copia)


def test_inventario_mayor_que_calibracion_frena(copia):
    def menos_energia(datos):
        # 400 kWh/t × 4.500 t = 1.800 MWh, por debajo del inventario de 1.944,6 MWh
        datos["calibracion"]["energia_anual_mwh"] = 1800
        datos["calibracion"]["intensidad_kwh_t"] = 400
    modificar(copia, "equipos.yaml", menos_energia)
    with pytest.raises(InventarioSobreCalibracion, match="inventario declara"):
        cargar_planta(copia)


def test_consigna_no_menor_que_t_max_es_error(copia):
    # masas: T_max = 4 − 1 = 3; consigna 3 no queda por debajo
    modificar(copia, "equipos.yaml",
              lambda d: d["equipos"]["camara_masas"].update(consigna_c=3))
    with pytest.raises(PlantaInvalida, match=r"consigna_c.*T_max.*3"):
        cargar_planta(copia)


def test_clave_desconocida_es_error(copia):
    modificar(copia, "equipos.yaml",
              lambda d: d["equipos"]["proceso"].update(potencia_w=143800))
    with pytest.raises(PlantaInvalida, match=r"claves desconocidas \['potencia_w'\]"):
        cargar_planta(copia)


def test_hora_sin_comillas_es_error(copia):
    reemplazar(copia, "calendario.yaml",
               '  lunes_a_sabado:\n    dias: [lun, mar, mie, jue, vie, sab]\n    turnos:\n'
               '      - {inicio: "06:00", fin: "14:00"}',
               '  lunes_a_sabado:\n    dias: [lun, mar, mie, jue, vie, sab]\n    turnos:\n'
               '      - {inicio: "06:00", fin: 14:00}')
    with pytest.raises(PlantaInvalida, match="entre comillas.*840"):
        cargar_planta(copia)


def test_clave_duplicada_es_error(copia):
    reemplazar(copia, "contrato.yaml", "tarifa: 6.1TD\n", "tarifa: 6.1TD\ntarifa: 3.0TD\n")
    with pytest.raises(PlantaInvalida, match="'tarifa' está repetida"):
        cargar_planta(copia)


def test_supuesto_que_no_existe_es_error(copia):
    modificar(copia, "equipos.yaml",
              lambda d: d["equipos"]["proceso"]["supuesto"].update(eficiencia="inventado"))
    with pytest.raises(PlantaInvalida, match="'eficiencia' no es un campo"):
        cargar_planta(copia)


def test_campo_sin_supuesto_ni_fuente_es_error(copia):
    modificar(copia, "equipos.yaml",
              lambda d: d["equipos"]["proceso"]["supuesto"].pop("factor_uso"))
    with pytest.raises(PlantaInvalida, match="factor_uso: no está en supuesto ni tiene fuente"):
        cargar_planta(copia)


def test_carga_que_no_entra_en_la_ventana_es_error(copia):
    # 44 / 0,85 / 5 = 10,35 h de carga; entre 22:00 y 6:00 hay 8 h
    modificar(copia, "equipos.yaml",
              lambda d: d["equipos"]["carretillas"].update(cargador_kw=5))
    with pytest.raises(PlantaInvalida, match="la carga lleva 10.35 h"):
        cargar_planta(copia)
