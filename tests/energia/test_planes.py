# Pruebas de energia.planes sin red y sin API. La v1 se arma en una carpeta temporal con
# linea_base.calcular() sobre la copia de precios de tests/energia/datos/linea_base/ (ver FUENTE.md),
# igual que en test_indicadores.py. Los casos E1 a E5 del set evals/energia/planes_fase_1.json se
# corren acá también, con la misma función que usa core.evaluacion.
import csv
import io
import json
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from core import documentador
from core.evaluacion import cargar_set
from energia import eval_planes, planes
from energia.indicadores import huellas
from energia.planes import FlexibilidadInvalida, PlanesInvalidos, calcular

RAIZ = Path(__file__).resolve().parents[2]
PRECIOS = "tests/energia/datos/linea_base/precios_omie"
PLANTA = RAIZ / "plantas" / "referencia"
ESCENARIOS = ("lunes_a_viernes", "lunes_a_sabado")
CAMARAS = ("camara_recepcion_carne", "camara_masas", "camara_frescos")
DIAS = [f"2026-11-{d}" for d in range(16, 23)]


@pytest.fixture(scope="module")
def v1(tmp_path_factory):
    return eval_planes.armar_v1(PRECIOS, tmp_path_factory.mktemp("planes") / "linea_base_v1")


@pytest.fixture(scope="module")
def resultado(v1):
    """Sin R14, como la fase 1."""
    return calcular(v1, cortes_en_turno=True)


@pytest.fixture(scope="module")
def con_r14(v1):
    """El valor por defecto: sin cortes en turno."""
    return planes.calcular_con_movimientos(v1)


def _filas(texto_csv):
    return list(csv.DictReader(io.StringIO(texto_csv)))


def _flex(tmp_path, cambios):
    return eval_planes.armar_flexibilidad(tmp_path, cambios)


# --- planes ------------------------------------------------------------------

def test_archivos(resultado):
    archivos, informe = resultado
    assert list(archivos) == ["movimientos.csv", "planes.csv", "rechazados.csv", "informe.json"]
    assert json.loads(archivos["informe.json"]) == informe
    assert informe["publicable"] is True and informe["marca"] is None


def test_no_mover_en_cada_dia_con_ahorro_cero(resultado):
    filas = _filas(resultado[0]["planes.csv"])
    for escenario in ESCENARIOS:
        for dia in DIAS:
            del_dia = [f for f in filas if f["escenario"] == escenario and f["dia"] == dia]
            assert [f["plan"] for f in del_dia][0] == "no_mover"
            assert [f["plan"] for f in del_dia][-1] == "combinado"
            no_mover = del_dia[0]
            assert no_mover["movimientos"] == "" and float(no_mover["ahorro_eur"]) == 0.0


def test_combinado_es_la_suma_de_los_solos(resultado):
    filas = _filas(resultado[0]["planes.csv"])
    for escenario in ESCENARIOS:
        for dia in DIAS:
            del_dia = [f for f in filas if f["escenario"] == escenario and f["dia"] == dia]
            solos = [f for f in del_dia if f["plan"].startswith("solo_")]
            combinado = del_dia[-1]
            assert all(float(f["ahorro_eur"]) > 0 for f in solos)
            assert combinado["movimientos"].split(";") == [f["movimientos"] for f in solos] or not solos
            assert abs(float(combinado["ahorro_eur"]) - sum(float(f["ahorro_eur"]) for f in solos)) < 1e-5


def test_cada_corte_cumple_sus_restricciones(resultado):
    equipos = yaml.safe_load((PLANTA / "equipos.yaml").read_text(encoding="utf-8"))["equipos"]
    flex = yaml.safe_load((PLANTA / "flexibilidad.yaml").read_text(encoding="utf-8"))["equipos"]
    cortes = [m for m in _filas(resultado[0]["movimientos.csv"]) if m["tipo"] == "corte"]
    assert cortes
    for m in cortes:
        eq, fx = equipos[m["equipo"]], flex[m["equipo"]]
        horas = float(m["duracion_h"])
        assert 1 <= horas <= eq["horas_max_corte_h"]                                       # R1
        assert float(m["t_alta_c"]) <= eq["limite_legal_c"] - eq["holgura_c"] + 1e-9       # R3
        assert float(m["t_baja_c"]) >= fx["temperatura_minima_c"] - 1e-9                   # R4
        assert m["inicio_preenfriamiento"][:10] == m["dia"] == m["fin"][:10]               # R5 y R12
        assert m["inicio_preenfriamiento"] < m["inicio"]                                   # R2


def test_cortes_validos_con_los_valores_decididos(resultado):
    # subida 1 °C/h y piso 0 °C: masas y frescos, techo 3 °C desde 2 °C → 1 h; recepción, piso 0 °C desde 1 °C → 1 h
    informe = resultado[1]
    for escenario in ESCENARIOS:
        for camara in CAMARAS:
            for dia in DIAS:
                d = informe["por_carga"][escenario][camara][dia]
                assert d["duraciones_validas_h"] == [1.0]
                assert d["validos"] == 88 and d["candidatos"] == 768
    assert informe["por_carga"]["lunes_a_viernes"]["camara_recepcion_carne"][DIAS[0]]["rechazos"] == {
        "R1": 288, "R4": 384, "R5": 8}
    assert informe["por_carga"]["lunes_a_viernes"]["camara_masas"][DIAS[0]]["rechazos"] == {
        "R1": 288, "R3": 384, "R5": 8}


def test_carretillas_empiezan_al_terminar_el_turno(resultado):
    cargas = [m for m in _filas(resultado[0]["movimientos.csv"]) if m["tipo"] == "carga"]
    assert len(cargas) == 5 + 6                       # una por día de producción y escenario
    for m in cargas:
        assert m["inicio"][11:16] == "22:00" and m["inicio"][:10] == m["dia"]       # R8 y R13
        assert float(m["ahorro_eur"]) == 0.0
        fin = datetime.fromisoformat(m["fin"]) + timedelta(minutes=15)
        assert fin.hour < 6                                                          # R6


def test_regla_de_precios_publicados(v1, tmp_path):
    # Con espera de 24 h, la carga del viernes podría ir al domingo; la regla de precios la frena (R12)
    archivos, informe = calcular(v1, flexibilidad=_flex(tmp_path, {"carretillas.horas_max_espera_carga_h": 24}))
    viernes = informe["por_carga"]["lunes_a_viernes"]["carretillas"]["2026-11-20"]
    assert viernes["rechazos"]["R12"] > 0 and viernes["ventana_recortada_por_horizonte"] is True
    for m in _filas(archivos["movimientos.csv"]):
        if m["tipo"] == "carga":
            dia = date.fromisoformat(m["dia"])
            assert date.fromisoformat(m["fin"][:10]) <= dia + timedelta(days=1)
    assert informe["por_carga"]["lunes_a_viernes"]["carretillas"]["2026-11-17"]["ventanas"] == 7


# --- carretillas con espera mayor que 0 ---------------------------------------

@pytest.mark.parametrize("espera", [1.5, 24])
def test_carga_corrida_borra_la_original_y_conserva_la_energia(v1, tmp_path, espera):
    _, _, curvas, resultados = planes.calcular_con_movimientos(
        v1, flexibilidad=_flex(tmp_path, {"carretillas.horas_max_espera_carga_h": espera}))
    for escenario, curva in curvas.items():
        costo_v1 = planes._costo_curva(curva, curva.kw)
        kw_v1 = curva.kw["carretillas"]
        cargas = resultados[escenario]["movimientos"]["carretillas"]
        originales = {m.dia: m for m in cargas if m.kw == tuple(kw_v1[i] for i in m.indices)}
        corridas = [m for m in cargas if m is not originales[m.dia]]
        assert corridas and all(m.ahorro_eur == 0.0 for m in originales.values())
        for m in corridas:
            assert planes.verificar_plan(curva, [m], costo_v1) == ["R9", "R10", "R11"]
            assert abs(sum(m.kw) - sum(kw_v1[i] for i in m.indices)) < 1e-9
            # la carga de la v1 queda en 0 antes del inicio nuevo
            assert all(k == 0.0 for i, k in zip(m.indices, m.kw) if i < m.inicio)


def test_carga_corrida_de_p3_a_p6_ahorra(v1, tmp_path):
    _, informe, curvas, resultados = planes.calcular_con_movimientos(
        v1, flexibilidad=_flex(tmp_path, {"carretillas.horas_max_espera_carga_h": 1.5}))
    curva = curvas["lunes_a_viernes"]
    lunes = [m for m in resultados["lunes_a_viernes"]["movimientos"]["carretillas"] if m.dia == date(2026, 11, 16)]
    original = min(lunes, key=lambda m: m.inicio)
    corrida = max(lunes, key=lambda m: m.inicio)
    assert curva.filas[original.inicio]["inicio"][11:16] == "22:00" and curva.periodo[original.inicio] == "P3"
    assert curva.filas[corrida.inicio]["inicio"][11:16] == "23:30" and curva.periodo[corrida.fin - 1] == "P6"
    assert corrida.ahorro_eur > 0 and corrida.ahorro[1] > 0 and corrida.ahorro[2] > 0
    assert informe["resumen"]["lunes_a_viernes"]["movimientos"] > 0


def test_espera_cero_deja_la_carga_de_la_v1(con_r14):
    _, _, curvas, resultados = con_r14
    for escenario, curva in curvas.items():
        for m in resultados[escenario]["movimientos"]["carretillas"]:
            assert m.indices == tuple(range(m.inicio, m.fin))
            assert m.kw == tuple(curva.kw["carretillas"][i] for i in m.indices)
            assert m.ahorro == (0.0, 0.0, 0.0)


# --- R14: no cortar en turno --------------------------------------------------

@pytest.mark.parametrize("escenario", ESCENARIOS)
def test_r14_ningun_corte_en_turno_y_quedan_los_de_noche(con_r14, escenario):
    _, _, curvas, resultados = con_r14
    curva = curvas[escenario]
    cortes = [m for c in CAMARAS for m in resultados[escenario]["movimientos"][c]]
    assert not any(curva.produce[i] for m in cortes for i in range(m.inicio, m.fin))
    laborables = {date(2026, 11, d) for d in range(16, 21)}
    for camara in CAMARAS:
        assert {m.dia for m in cortes if m.equipo == camara} >= laborables


def test_r14_mira_el_corte_y_no_el_preenfriamiento(con_r14):
    _, _, curvas, resultados = con_r14
    curva = curvas["lunes_a_viernes"]
    cortes = [m for c in CAMARAS for m in resultados["lunes_a_viernes"]["movimientos"][c]]
    assert any(curva.produce[i] for m in cortes for i in range(m.inicio_pre, m.inicio))


def test_r14_solo_quita_los_cortes_en_turno(v1, resultado, con_r14):
    archivos, informe = con_r14[0], con_r14[1]
    for escenario in ESCENARIOS:
        curva = con_r14[2][escenario]
        produce = {f["inicio"]: p for f, p in zip(curva.filas, curva.produce)}

        def en_turno(m):
            a, b = datetime.fromisoformat(m["inicio"]), datetime.fromisoformat(m["fin"])
            cuartos = [(a + k * timedelta(minutes=15)).isoformat() for k in range(int((b - a).seconds / 900) + 1)]
            return m["tipo"] == "corte" and any(produce[c] for c in cuartos)
        antes = [m for m in _filas(resultado[0]["movimientos.csv"]) if m["escenario"] == escenario]
        ahora = [m for m in _filas(archivos["movimientos.csv"]) if m["escenario"] == escenario]
        assert ahora == [m for m in antes if not en_turno(m)]
        assert informe["resumen"][escenario]["ahorro_eur"] < resultado[1]["resumen"][escenario]["ahorro_eur"]


def test_r14_en_el_informe_y_en_la_ejecucion(v1, resultado, con_r14, tmp_path, monkeypatch):
    sin, con = resultado[1], con_r14[1]
    assert "cortes_en_turno" not in sin and "R14" not in sin["restricciones"]
    assert con["cortes_en_turno"] == "prohibidos" and con["restricciones"]["R14"]["rechazos"] > 0
    assert planes.cortes_permitidos(sin) is True and planes.cortes_permitidos(con) is False
    assert not any("mismos cortes posibles que un laborable" in a for a in con["avisos"])
    with pytest.raises(PlanesInvalidos, match="cortes_en_turno"):
        planes.cortes_permitidos({"cortes_en_turno": "otra cosa"})
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    for permitir, valor in ((False, "prohibidos"), (True, "permitidos")):
        carpeta = planes.ejecutar(v1, cortes_en_turno=permitir)
        run = json.loads((carpeta / "run.json").read_text(encoding="utf-8"))
        assert run["entrada"]["cortes_en_turno"] == valor


def test_opcion_de_la_linea_de_comandos(monkeypatch):
    vistos = []
    monkeypatch.setattr(planes, "ejecutar", lambda *a: vistos.append(a))
    planes.main(["v1"])
    planes.main(["v1", "--permitir-cortes-en-turno"])
    assert [a[2] for a in vistos] == [False, True]


V1_REAL = RAIZ / "runs/energia/2026-11-27_11-29-11_linea_base_v1"
PLANES_REAL = RAIZ / "runs/energia/2026-12-09_18-10-21_planes_fase_1"


@pytest.mark.skipif(not (V1_REAL.exists() and PLANES_REAL.exists()), reason="runs/ no está (fuera de git)")
def test_sin_r14_reproduce_la_ejecucion_de_la_fase_1():
    archivos, _ = calcular(V1_REAL, cortes_en_turno=True)
    for nombre, texto in archivos.items():
        assert texto.encode("utf-8") == (PLANES_REAL / nombre).read_bytes(), nombre


def test_verificacion_detecta_un_plan_mal_armado(v1, resultado):
    _, filas = planes.leer_v1(v1)
    curva = planes._curva("lunes_a_viernes", filas["lunes_a_viernes"])
    planta = planes.cargar_planta(PLANTA)
    flex = planes.leer_flexibilidad(PLANTA / "flexibilidad.yaml", planta)
    eq = planta.equipos.equipos["camara_masas"]
    validos, _ = planes.cortes(curva, "camara_masas", eq, flex["parametros"]["camara_masas"],
                               planta.equipos.fraccion_marcha_frio, cortes_en_turno=True)
    costo_v1 = planes._costo_curva(curva, curva.kw)
    assert planes.verificar_plan(curva, [validos[0]], costo_v1) == ["R9", "R10", "R11"]
    from dataclasses import replace
    with pytest.raises(PlanesInvalidos, match="R10"):
        planes.verificar_plan(curva, [replace(validos[0], kwh_penalizacion=0.0)], costo_v1)
    with pytest.raises(PlanesInvalidos, match="R11"):
        planes.verificar_plan(curva, [replace(validos[0], ahorro=(1.0, 0.0, 0.0))], costo_v1)


def test_camaras_iguales_en_los_dos_escenarios(resultado):
    archivos, informe = resultado
    cortes = [m for m in _filas(archivos["movimientos.csv"]) if m["tipo"] == "corte"]
    a = [{k: v for k, v in m.items() if k != "escenario"} for m in cortes if m["escenario"] == ESCENARIOS[0]]
    b = [{k: v for k, v in m.items() if k != "escenario"} for m in cortes if m["escenario"] == ESCENARIOS[1]]
    assert a == b
    assert any(x.startswith("cámaras: movimientos y ahorros iguales") for x in informe["avisos"])


def test_restricciones_en_el_informe(resultado):
    r = resultado[1]["restricciones"]
    assert list(r) == [f"R{i}" for i in range(1, 14)]
    for regla in ("R9", "R10", "R11"):
        assert r[regla]["fallidas"] == 0 and r[regla]["verificadas"] == 2 * (7 * 5 + 1)
    assert r["R2"]["rechazos"] == 0 and r["R13"]["rechazos"] > 0


def test_umbral_no_alcanza_como_resultado_valido(resultado):
    informe = resultado[1]
    for escenario in ESCENARIOS:
        r = informe["resumen"][escenario]
        assert r["alcanza_umbral"] is (r["ahorro_eur"] >= r["umbral_eur"])
        assert r["alcanza_umbral"] is False
        assert r["texto_umbral"].endswith("no alcanza el umbral")
        assert abs(r["ahorro_eur"] - 14.459802) < 1e-6
    assert "no alcanza el umbral" in planes.decision(informe)


def test_misma_entrada_misma_salida(v1, resultado):
    otra, _ = calcular(v1, cortes_en_turno=True)
    for nombre, texto in resultado[0].items():
        assert texto.encode("utf-8") == otra[nombre].encode("utf-8"), nombre


# --- ejecución y anclas ------------------------------------------------------

def test_v1_no_se_modifica(v1, tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    antes = huellas(v1)
    carpeta = planes.ejecutar(v1)
    assert huellas(v1) == antes
    informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    assert informe["linea_base"]["huellas"] == antes
    assert informe["flexibilidad"]["archivo"] == "plantas/referencia/flexibilidad.yaml"
    assert sorted(p.name for p in carpeta.iterdir()) == sorted(
        ["run.json", "pasos.jsonl", "resumen.md", "movimientos.csv", "planes.csv", "rechazados.csv",
         "informe.json"])


@pytest.fixture
def planta_con_otro_valor(tmp_path):
    """Copia de la planta con un valor distinto en una cámara que no se mueve."""
    destino = tmp_path / "planta"
    shutil.copytree(PLANTA, destino)
    ruta = destino / "equipos.yaml"
    texto = ruta.read_text(encoding="utf-8")
    inicio = texto.index("  camara_curados_terminado:")
    i = texto.index("consigna_c: 10", inicio)
    ruta.write_text(texto[:i] + "consigna_c: 11" + texto[i + len("consigna_c: 10"):], encoding="utf-8")
    return destino


def test_planta_distinta_frena_por_defecto(v1, planta_con_otro_valor, monkeypatch):
    informe = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))
    informe["planta"]["carpeta"] = str(planta_con_otro_valor)
    copia = v1.parent / "v1_otra_planta"
    shutil.copytree(v1, copia, dirs_exist_ok=True)
    (copia / "informe.json").write_text(json.dumps(informe), encoding="utf-8")
    with pytest.raises(PlanesInvalidos, match="no es la de la línea de base"):
        calcular(copia)


def test_planta_distinta_con_opcion_explicita(v1, planta_con_otro_valor):
    _, informe = calcular(v1, planta_distinta=planta_con_otro_valor)
    assert informe["publicable"] is False
    assert informe["marca"] == "no publicable: planta distinta de la línea de base"
    assert planes.decision(informe).startswith("NO PUBLICABLE")


# --- flexibilidad.yaml -------------------------------------------------------

def _escribir(tmp_path, datos):
    ruta = tmp_path / "flexibilidad.yaml"
    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return ruta


def _base():
    return yaml.safe_load((PLANTA / "flexibilidad.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("cambiar, mensaje", [
    (lambda d: d["equipos"]["camara_masas"].update(otra_c=1), "claves desconocidas"),
    (lambda d: d["equipos"].pop("camara_frescos"), "faltan los equipos que se mueven"),
    (lambda d: d["equipos"].update(secaderos={"horas_max_espera_carga_h": 0}), "no son equipos con se_mueve"),
    (lambda d: d["equipos"]["carretillas"].pop("fuente"), "no está en supuesto ni tiene fuente"),
    (lambda d: d["equipos"]["camara_masas"].update(fraccion_corte=0.7), "fraccion_corte"),
    (lambda d: d["equipos"]["camara_masas"].update(temperatura_minima_c=2), "por debajo de consigna_c"),
    (lambda d: d["equipos"]["camara_masas"].update(subida_corte_c_h=0), "mayor que 0"),
    (lambda d: d["equipos"]["carretillas"].update(horas_max_espera_carga_h=-1), "mayor o igual a 0"),
    (lambda d: d["equipos"]["camara_masas"].update(pendiente=["no_existe"]), "no es un campo"),
])
def test_flexibilidad_estricta(tmp_path, cambiar, mensaje):
    datos = _base()
    cambiar(datos)
    planta = planes.cargar_planta(PLANTA)
    with pytest.raises(FlexibilidadInvalida, match=mensaje):
        planes.leer_flexibilidad(_escribir(tmp_path, datos), planta)


def test_flexibilidad_real_y_sus_marcas():
    planta = planes.cargar_planta(PLANTA)
    flex = planes.leer_flexibilidad(PLANTA / "flexibilidad.yaml", planta)
    assert list(flex["parametros"]) == [*CAMARAS, "carretillas"]
    for camara in CAMARAS:
        assert flex["parametros"][camara] == {
            "subida_corte_c_h": 1.0, "temperatura_minima_c": 0, "fraccion_preenfriamiento": 1.0,
            "fraccion_corte": 0.15, "penalizacion_energia_pct": 5}
        assert f"flexibilidad.{camara}.subida_corte_c_h" in flex["pendientes"]
        assert f"flexibilidad.{camara}.fraccion_corte" in flex["pendientes"]
    assert flex["parametros"]["carretillas"] == {"horas_max_espera_carga_h": 0}
    assert flex["fuentes"]["carretillas"]["horas_max_espera_carga_h"].startswith("EnerSys")


def test_flexibilidad_fuera_de_las_huellas_de_la_v1(v1):
    informe = json.loads((v1 / "informe.json").read_text(encoding="utf-8"))
    assert "flexibilidad.yaml" not in informe["planta"]["huellas"]


# --- casos de evaluación -----------------------------------------------------

SET = cargar_set("energia", "planes_fase_1")


def test_el_set_se_lee():
    assert [c.id for c in SET.casos] == ["E1_precios_negativos", "E2_camara_sin_margen",
                                         "E3_fin_de_semana_camaras", "E4_plomo_sin_eleccion", "E5_repeticion"]


@pytest.mark.parametrize("caso", SET.casos, ids=[c.id for c in SET.casos])
def test_caso_de_evaluacion(caso):
    salida = eval_planes.correr_caso(caso.entrada)
    assert salida["cumple"] is caso.esperado["cumple"], salida["detalle"]
