# Pruebas de energia.huella_planta y de su uso en los indicadores, sin red y sin API.
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from energia import huella_planta as hp
from energia import linea_base
from energia.indicadores import IndicadoresInvalidos, calcular, huellas

RAIZ = Path(__file__).resolve().parents[2]
REFERENCIA = RAIZ / "plantas" / "referencia"
V1_REAL = RAIZ / "runs" / "energia" / "2026-11-27_11-29-11_linea_base_v1"
PRECIOS = Path(__file__).resolve().parent / "datos" / "linea_base" / "precios_omie"
IND_REAL = RAIZ / "runs" / "energia" / "2026-11-27_17-34-31_indicadores_linea_base_v1"
CAMPO = 'produccion_anual_t: "planta de referencia, documento fundacional 3.9'
TRES = ("contrato.yaml", "calendario.yaml", "equipos.yaml")


def _reemplazar(ruta, viejo, nuevo):
    texto = ruta.read_text(encoding="utf-8")
    assert texto.count(viejo) == 1, viejo
    ruta.write_text(texto.replace(viejo, nuevo), encoding="utf-8")


def _registrar(carpeta, vieja, nueva, valores):
    (carpeta / hp.REGISTRO).write_text(
        "version: 1\ncambios:\n"
        f'  - archivo: equipos.yaml\n    huella_vieja: "{vieja}"\n    huella_nueva: "{nueva}"\n'
        f'    huella_valores: "{valores}"\n    fecha: 2026-12-09\n'
        "    campos: [calibracion.fuente.produccion_anual_t]\n    porque: prueba\n", encoding="utf-8")


@pytest.fixture
def planta(tmp_path):
    """Copia de plantas/referencia sin registro, con sus huellas tal como las dejaría una línea de base."""
    destino = tmp_path / "planta"
    shutil.copytree(REFERENCIA, destino)
    (destino / hp.REGISTRO).unlink(missing_ok=True)
    return destino, {n: hp.huella(destino / n) for n in TRES}


def test_acepta_un_cambio_de_texto_registrado(planta):
    carpeta, registradas = planta
    valores = hp.huella_valores(carpeta / "equipos.yaml")
    _reemplazar(carpeta / "equipos.yaml", CAMPO, CAMPO.replace("planta de", "otra planta de"))
    nueva = hp.huella(carpeta / "equipos.yaml")
    _registrar(carpeta, registradas["equipos.yaml"], nueva, valores)
    actuales, aceptados, misma = hp.comparar(carpeta, registradas)
    assert misma is True and actuales["equipos.yaml"] == nueva
    assert aceptados == [{"archivo": "equipos.yaml", "huella_vieja": registradas["equipos.yaml"],
                          "huella_nueva": nueva, "campos": ["calibracion.fuente.produccion_anual_t"],
                          "fecha": "2026-12-09"}]


def test_frena_si_cambia_un_valor_aunque_este_registrado(planta):
    carpeta, registradas = planta
    valores = hp.huella_valores(carpeta / "equipos.yaml")          # la del archivo viejo, como manda el registro
    _reemplazar(carpeta / "equipos.yaml", CAMPO, CAMPO.replace("planta de", "otra planta de"))
    _reemplazar(carpeta / "equipos.yaml", "produccion_anual_t: 4500", "produccion_anual_t: 4501")
    _registrar(carpeta, registradas["equipos.yaml"], hp.huella(carpeta / "equipos.yaml"), valores)
    assert hp.comparar(carpeta, registradas)[2] is False


@pytest.mark.parametrize("viejo, nuevo", [
    ("pendiente: [capacidad_util_kwh, cargador_kw, rendimiento_carga]", "pendiente: [cargador_kw]"),
    ('      cantidad: "sin fuente declarada"\n      consumo_kwh_h', "      consumo_kwh_h"),
])
def test_frena_si_cambia_pendiente_o_que_campos_tienen_nota(planta, viejo, nuevo):
    carpeta, registradas = planta
    valores = hp.huella_valores(carpeta / "equipos.yaml")
    _reemplazar(carpeta / "equipos.yaml", viejo, nuevo)
    _registrar(carpeta, registradas["equipos.yaml"], hp.huella(carpeta / "equipos.yaml"), valores)
    assert hp.comparar(carpeta, registradas)[2] is False


def test_frena_si_la_huella_no_esta_en_el_registro(planta):
    carpeta, registradas = planta
    valores = hp.huella_valores(carpeta / "equipos.yaml")
    _reemplazar(carpeta / "equipos.yaml", CAMPO, CAMPO.replace("planta de", "otra planta de"))
    assert hp.comparar(carpeta, registradas)[2] is False                      # sin registro
    _registrar(carpeta, registradas["equipos.yaml"], "00000000", valores)     # registro de otro paso
    assert hp.comparar(carpeta, registradas)[2] is False


def test_registro_mal_formado_es_error(planta):
    carpeta, registradas = planta
    (carpeta / hp.REGISTRO).write_text("version: 1\ncambios:\n  - archivo: equipos.yaml\n", encoding="utf-8")
    with pytest.raises(hp.RegistroInvalido):
        hp.comparar(carpeta, registradas)


def test_equipos_corregido_y_su_registro():
    ruta = REFERENCIA / "equipos.yaml"
    assert hp.huella(ruta) == "89b6ae34"
    (cambio,) = hp.leer_registro(REFERENCIA / hp.REGISTRO)
    assert (cambio["huella_vieja"], cambio["huella_nueva"]) == ("8ebaec4a", "89b6ae34")
    assert hp.huella_valores(ruta) == cambio["huella_valores"]


def test_indicadores_aceptan_el_cambio_registrado(tmp_path, planta):
    carpeta, registradas = planta
    v1 = tmp_path / "v1"
    v1.mkdir()
    for nombre, contenido in linea_base.calcular(PRECIOS)[0].items():
        (v1 / nombre).write_text(contenido, encoding="utf-8")
    informe_v1 = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))
    informe_v1["planta"]["carpeta"] = str(carpeta)
    (v1 / "informe.json").write_text(json.dumps(informe_v1, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    valores = hp.huella_valores(carpeta / "equipos.yaml")
    _reemplazar(carpeta / "equipos.yaml", CAMPO, CAMPO.replace("planta de", "otra planta de"))
    with pytest.raises(IndicadoresInvalidos, match="cambios_texto.yaml"):
        calcular(v1)
    _registrar(carpeta, registradas["equipos.yaml"], hp.huella(carpeta / "equipos.yaml"), valores)
    _, informe = calcular(v1)
    assert informe["publicable"] is True
    assert [c["archivo"] for c in informe["planta"]["cambios_texto"]] == ["equipos.yaml"]


@pytest.mark.skipif(not V1_REAL.exists(), reason="runs/ no está (fuera de git)")
def test_v1_real_aceptada_y_sus_informes_intactos():
    antes = (huellas(V1_REAL), huellas(IND_REAL))
    _, informe = calcular(V1_REAL)
    assert informe["publicable"] is True and informe["planta"]["huellas"]["equipos.yaml"] == "89b6ae34"
    assert (huellas(V1_REAL), huellas(IND_REAL)) == antes
    for ruta, sha in ((V1_REAL / "informe.json",
                       "f3ec9bcf2b38d3e267dd1731f8e03fe4e02647ca08820d33bfa3663987970b7a"),
                      (IND_REAL / "informe.json",
                       "a8aa3c103a5c9e5e0018d71e326a0c79541a511639b9b534c33c62eee84cdca8")):
        assert hashlib.sha256(ruta.read_bytes()).hexdigest() == sha, ruta.name
