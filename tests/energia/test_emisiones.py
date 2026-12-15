# Pruebas de energia.esios, energia.redata, energia.emisiones_red y energia.emisiones_planes, sin red.
# Todas las respuestas de ESIOS y REData son sintéticas, generadas en energia/sinteticos.py con la forma de
# las respuestas reales (ver docs/energia/emisiones.md): por el aviso legal de Red Eléctrica, ninguna serie
# real va al repo.
import csv
import io
import json
import math
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx2
import pytest

from core import descarga, documentador
from energia import emisiones_planes, emisiones_red, esios, eval_planes, planes, redata
from energia.indicadores import huellas
from energia.sinteticos import TOKEN, Servidor, esios_json, intensidad_variable, redata_json

MADRID = esios.MADRID
D16, D22 = date(2026, 11, 16), date(2026, 11, 22)
PRECIOS = "tests/energia/datos/linea_base/precios_omie"


@pytest.fixture(autouse=True)
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    monkeypatch.setenv("ESIOS_TOKEN", TOKEN)


def servir(monkeypatch, servidor):
    monkeypatch.setattr(descarga, "_cliente", httpx2.Client(transport=httpx2.MockTransport(servidor),
                                                            follow_redirects=True))
    monkeypatch.setattr(descarga, "_esperar", lambda s: None)
    return servidor


def _filas(texto):
    return list(csv.DictReader(io.StringIO(texto)))


# --- lector de ESIOS ---------------------------------------------------------

def test_lee_indicador_sintetico():
    serie = esios.leer_indicador(esios_json(esios.CO2, D16, D22), esios.CO2, D16, D22)
    assert len(serie) == 7 * 288
    primero = min(serie)
    assert primero == datetime(2026, 11, 15, 23, 0, tzinfo=timezone.utc)
    assert serie[primero] == pytest.approx(intensidad_variable(primero))


def _poner(ruta, valor):
    def cambiar(datos):
        destino = datos["indicator"]
        for clave in ruta[:-1]:
            destino = destino[clave]
        destino[ruta[-1]] = valor
    return cambiar


@pytest.mark.parametrize("cambiar,mensaje", [
    (_poner(("magnitud",), [{"name": "MW"}]), "indicator.magnitud"),
    (_poner(("tiempo",), [{"name": "Hora"}]), "indicator.tiempo"),
    (_poner(("geos",), [{"geo_id": 3, "geo_name": "España"}]), "indicator.geos"),
    (_poner(("name",), "Otro nombre"), "indicator.name"),
    (_poner(("values", 5, "value"), "0,05"), "values[5].value"),
    (_poner(("values", 5, "value"), -0.1), "values[5].value"),
    (_poner(("values", 5, "datetime"), "2026-11-16T00:25:00"), "no trae zona"),
    (_poner(("values", 5, "geo_id"), 8742), "values[5].geo_id"),
    (lambda d: d["indicator"]["values"].insert(6, dict(d["indicator"]["values"][5])), "repetido"),
    (lambda d: d["indicator"]["values"][5].update(datetime_utc="2026-11-15T23:27:00Z",
                                                  datetime="2026-11-16T00:27:00.000+01:00"), "rango pedido"),
    (lambda d: d.pop("indicator"), "falta el objeto indicator"),
])
def test_formato_cambiado_frena(cambiar, mensaje):
    contenido = esios_json(esios.CO2, D16, D16, cambiar=cambiar)
    with pytest.raises(esios.RespuestaEsiosInvalida, match=mensaje.replace("[", r"\[").replace("]", r"\]")):
        esios.leer_indicador(contenido, esios.CO2, D16, D16)


def test_html_frena():
    with pytest.raises(esios.RespuestaEsiosInvalida, match="HTML"):
        esios.leer_indicador(b"<!DOCTYPE html><html></html>", esios.CO2, D16, D16)


def test_valor_faltante_frena_y_no_se_rellena():
    contenido = esios_json(esios.RENOVABLE, D16, D16, cambiar=lambda d: d["indicator"]["values"].pop(100))
    with pytest.raises(esios.SerieEsiosIncompleta, match="faltan 1 de 288.*2026-11-16T08:20:00\\+01:00"):
        esios.leer_indicador(contenido, esios.RENOVABLE, D16, D16)


@pytest.mark.parametrize("dia,muestras,cuartos", [(date(2026, 10, 25), 300, 100), (date(2026, 3, 29), 276, 92)])
def test_dias_de_cambio_de_hora(dia, muestras, cuartos):
    series = [esios.leer_indicador(esios_json(i, dia, dia), i, dia, dia)
              for i in (esios.CO2, esios.RENOVABLE, esios.NO_RENOVABLE)]
    assert len(series[0]) == muestras
    assert len(esios.intensidad_cuartos(*series)) == cuartos


def test_intensidad_ponderada_por_la_generacion():
    t0 = datetime(2026, 11, 15, 23, 0, tzinfo=timezone.utc)
    ts = [t0 + timedelta(minutes=5 * k) for k in range(3)]
    co2 = dict(zip(ts, (0.1, 0.2, 0.3)))
    ren = dict(zip(ts, (1.0, 1.0, 2.0)))
    nren = dict(zip(ts, (0.0, 0.0, 0.0)))
    (c,) = esios.intensidad_cuartos(co2, ren, nren)
    assert c.kg_co2_mwh == pytest.approx(225.0)          # la media simple daría 200
    assert c.mwh_generacion == pytest.approx(4 * 5 / 60)
    assert c.inicio.isoformat() == "2026-11-16T00:00:00+01:00"


def test_series_con_instantes_distintos_frenan():
    t0 = datetime(2026, 11, 15, 23, 0, tzinfo=timezone.utc)
    ts = [t0 + timedelta(minutes=5 * k) for k in range(3)]
    a = dict.fromkeys(ts, 1.0)
    with pytest.raises(esios.SerieEsiosIncompleta):
        esios.intensidad_cuartos(a, a, dict.fromkeys(ts[:2], 1.0))


def test_falta_token():
    import os
    os.environ.pop("ESIOS_TOKEN", None)
    with pytest.raises(esios.FaltaTokenEsios, match="Falta ESIOS_TOKEN"):
        esios.obtener_token()


# --- lector de REData --------------------------------------------------------

def test_redata_lee_y_cierra():
    e, act = redata.leer_widget(redata_json("emisiones", D16, D22), "emisiones", D16, D22)
    g, _ = redata.leer_widget(redata_json("generacion", D16, D22), "generacion", D16, D22)
    assert act == "2026-12-04T10:17:45+01:00"
    por_dia = redata.coherencia(e, g, D16, D22)
    assert por_dia[D16][1] == pytest.approx(28000 / 700000 * 1000)


def test_redata_dia_faltante_frena():
    def quitar(datos):
        for item in datos["included"]:
            if item["attributes"]["title"] == redata.TOTAL_T:
                item["attributes"]["values"].pop(3)
    with pytest.raises(redata.SerieRedataIncompleta, match="2026-11-19"):
        redata.leer_widget(redata_json("emisiones", D16, D22, cambiar=quitar), "emisiones", D16, D22)


def test_redata_total_incoherente_frena():
    def romper(datos):
        for item in datos["included"]:
            if item["attributes"]["title"] == redata.TOTAL_T:
                item["attributes"]["values"][0]["value"] += 5
    e, _ = redata.leer_widget(redata_json("emisiones", D16, D22, cambiar=romper), "emisiones", D16, D22)
    g, _ = redata.leer_widget(redata_json("generacion", D16, D22), "generacion", D16, D22)
    with pytest.raises(redata.SerieRedataIncoherente, match="2026-11-16"):
        redata.coherencia(e, g, D16, D22)


@pytest.mark.parametrize("contenido,mensaje", [
    (b'{"errors":[{"status":"400"}]}', "error"),
    (b"<html></html>", "HTML"),
    (b'{"data":{"attributes":{}},"included":[]}', "last-update"),
])
def test_redata_formato_cambiado_frena(contenido, mensaje):
    with pytest.raises(redata.RespuestaRedataInvalida, match=mensaje):
        redata.leer_widget(contenido, "emisiones", D16, D22)


def test_redata_carbon_sin_emisiones():
    e, _ = redata.leer_widget(redata_json("emisiones", D16, D22), "emisiones", D16, D22)
    g, _ = redata.leer_widget(redata_json("generacion", D16, D22, carbon_gen={date(2026, 11, 20): 5719.1}),
                              "generacion", D16, D22)
    gen, sin = redata.carbon(e, g)
    assert gen == {date(2026, 11, 20): 5719.1} and sin == [date(2026, 11, 20)]


# --- ejecución emisiones_red -------------------------------------------------

def test_emisiones_red_completa(monkeypatch):
    servidor = servir(monkeypatch, Servidor(carbon_gen={date(2026, 11, 20): 5719.1, date(2026, 11, 21): 1841.0}))
    carpeta = emisiones_red.ejecutar(D16, D22)
    assert len(servidor.pedidos) == 6                     # 4 indicadores de ESIOS y 2 widgets de REData
    cuartos = _filas((carpeta / "intensidad_red.csv").read_text(encoding="utf-8"))
    assert len(cuartos) == 672
    assert cuartos[0]["inicio"] == "2026-11-16T00:00:00+01:00" and cuartos[-1]["inicio"] == "2026-11-22T23:45:00+01:00"
    informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    difs = [d["diferencia_pct"] for d in informe["contraste_redata"]["por_dia"]]
    x, y = min(difs), max(difs)
    assert informe["texto_kg"] == emisiones_red.texto_kg(x, y)
    assert informe["texto_kg"].startswith("intensidad media en tiempo real de ESIOS (Red Eléctrica); la serie "
                                          "consolidada de REData difiere entre ")
    assert informe["contraste_redata"]["frena"] is False
    aviso = informe["carbon"]["aviso"]
    assert "ESIOS en tiempo real (indicador 547) da 0 MW en toda la semana" in aviso
    assert "REData da entre 1.841 y 5.719,1 MWh por día en los 2 días que trae" in aviso
    assert "2026-11-20, 2026-11-21" in aviso and "No se rellena nada" in aviso
    assert informe["supuesto_no_verificado"] == emisiones_red.SUPUESTO
    for nombre in ("original_esios_10355_20261116_20261122.json", "original_redata_emisiones_20261116_20261122.json"):
        assert (carpeta / nombre).is_file()


def test_el_token_no_queda_en_ningun_archivo(monkeypatch):
    servir(monkeypatch, Servidor())
    carpeta = emisiones_red.ejecutar(D16, D22)
    base = documentador.CARPETA
    for ruta in base.rglob("*"):
        if ruta.is_file():
            assert TOKEN.encode() not in ruta.read_bytes(), ruta.name


def test_repeticion_identica_sin_pedir_nada(monkeypatch):
    servidor = servir(monkeypatch, Servidor())
    primera = emisiones_red.ejecutar(D16, D22)
    monkeypatch.delenv("ESIOS_TOKEN")                     # si no hay que pedir nada, no hace falta el token
    segunda = emisiones_red.ejecutar(D16, D22)
    assert len(servidor.pedidos) == 6                     # la segunda no pidió nada
    for nombre in ("intensidad_red.csv", "contraste_redata.csv", "original_esios_10355_20261116_20261122.json",
                   "original_redata_generacion_20261116_20261122.json"):
        assert (primera / nombre).read_bytes() == (segunda / nombre).read_bytes()
    informe = json.loads((segunda / "informe.json").read_text(encoding="utf-8"))
    assert informe["consultas"] == {"esios": 0, "redata": 0}
    assert {o["origen"] for o in informe["originales"]} == {primera.name}


def test_pide_solo_lo_que_falta(monkeypatch):
    servidor = servir(monkeypatch, Servidor())
    emisiones_red.ejecutar(D16, date(2026, 11, 18))
    servidor.pedidos.clear()
    carpeta = emisiones_red.ejecutar(D16, D22)
    assert len(servidor.pedidos) == 6
    assert all(q.get("start_date", "")[:10] == "2026-11-19" for _, _, q, _ in servidor.pedidos)
    assert len(_filas((carpeta / "intensidad_red.csv").read_text(encoding="utf-8"))) == 672


def test_valor_faltante_frena_la_ejecucion(monkeypatch):
    servir(monkeypatch, Servidor(esios_cambiar={esios.NO_RENOVABLE: lambda d: d["indicator"]["values"].pop(500)}))
    with pytest.raises(esios.SerieEsiosIncompleta):
        emisiones_red.ejecutar(D16, D22)
    (carpeta,) = (documentador.CARPETA / "energia").glob("*_emisiones_red")
    assert json.loads((carpeta / "run.json").read_text(encoding="utf-8"))["estado"] == "fallida"
    assert not (carpeta / "intensidad_red.csv").exists()


def test_una_ejecucion_fallida_no_se_reutiliza(monkeypatch):
    servir(monkeypatch, Servidor(esios_cambiar={esios.NO_RENOVABLE: lambda d: d["indicator"]["values"].pop(500)}))
    with pytest.raises(esios.SerieEsiosIncompleta):
        emisiones_red.ejecutar(D16, D22)
    servidor = servir(monkeypatch, Servidor())
    emisiones_red.ejecutar(D16, D22)
    assert len(servidor.pedidos) == 6


def test_sin_token_y_con_algo_que_pedir_frena(monkeypatch):
    servir(monkeypatch, Servidor())
    monkeypatch.delenv("ESIOS_TOKEN")
    with pytest.raises(esios.FaltaTokenEsios):
        emisiones_red.ejecutar(D16, D22)


# --- ejecución emisiones_planes_fase_1 ---------------------------------------

@pytest.fixture
def planes_publicados(tmp_path):
    v1 = eval_planes.armar_v1(PRECIOS, tmp_path / "v1" / "linea_base_v1")
    return planes.ejecutar(v1)


def test_emisiones_de_los_planes(monkeypatch, planes_publicados):
    servir(monkeypatch, Servidor())
    red = emisiones_red.ejecutar(D16, D22)
    antes = huellas(planes_publicados)
    carpeta = emisiones_planes.ejecutar(planes_publicados, red)
    assert huellas(planes_publicados) == antes
    filas = _filas((carpeta / "emisiones_planes.csv").read_text(encoding="utf-8"))
    movs = _filas((carpeta / "emisiones_movimientos.csv").read_text(encoding="utf-8"))
    for tabla in (filas, movs):
        assert not any("eur" in columna for columna in tabla[0])          # ninguna cifra en euros
    informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    red_inf = json.loads((red / "informe.json").read_text(encoding="utf-8"))
    assert all(f["nota_kg"] == red_inf["texto_kg"] for f in filas + movs)
    # Los planes son los publicados, en el mismo orden
    publicados = _filas((planes_publicados / "planes.csv").read_text(encoding="utf-8"))
    assert [(f["escenario"], f["dia"], f["plan"], f["movimientos"]) for f in filas] == \
           [(f["escenario"], f["dia"], f["plan"], f["movimientos"]) for f in publicados]
    # kg de la v1 de un día, calculados aparte con la curva y la intensidad
    inten = {f["inicio"]: float(f["kg_co2_mwh"]) for f in _filas((red / "intensidad_red.csv").read_text(encoding="utf-8"))}
    v1 = planes_publicados.parent.parent.parent / "v1" / "linea_base_v1"
    curva = _filas((v1 / "curva_lunes_a_viernes.csv").read_text(encoding="utf-8"))
    esperado = sum(float(f["kwh"]) / 1000 * inten[f["inicio"]] for f in curva if f["inicio"].startswith("2026-11-18"))
    fila = next(f for f in filas if f["escenario"] == "lunes_a_viernes" and f["dia"] == "2026-11-18"
                and f["plan"] == "no_mover")
    assert float(fila["kg_v1_dia"]) == pytest.approx(esperado, abs=1e-4)
    assert float(fila["ahorro_kg"]) == 0 and fila["sentido"] == "igual"
    # combinado = suma de los solos, por día
    for esc in ("lunes_a_viernes", "lunes_a_sabado"):
        for dia in sorted({f["dia"] for f in filas}):
            del_dia = [f for f in filas if f["escenario"] == esc and f["dia"] == dia]
            solos = sum(float(f["ahorro_kg"]) for f in del_dia if f["plan"].startswith("solo_"))
            comb = next(float(f["ahorro_kg"]) for f in del_dia if f["plan"] == "combinado")
            assert comb == pytest.approx(solos, abs=1e-5)
    for f in filas:
        a = float(f["ahorro_kg"])
        assert f["sentido"] == emisiones_planes.sentido(a)
        if a < -1e-9:
            assert f["texto"].startswith("emite ") and "más que la línea de base" in f["texto"]
    assert set(informe["resumen"]) == {"lunes_a_viernes", "lunes_a_sabado"}
    assert informe["avisos"][0] == red_inf["carbon"]["aviso"]


def test_emisiones_con_r14_y_sin_r14(monkeypatch, tmp_path):
    v1 = eval_planes.armar_v1(PRECIOS, tmp_path / "v1" / "linea_base_v1")
    servir(monkeypatch, Servidor())
    red = emisiones_red.ejecutar(D16, D22)
    for permitir, clave in ((False, "prohibidos"), (True, None)):
        publicados = planes.ejecutar(v1, cortes_en_turno=permitir)
        pub = json.loads((publicados / "informe.json").read_text(encoding="utf-8"))
        # sin R14 la clave falta, como en las ejecuciones anteriores a ella
        assert pub.get("cortes_en_turno") == clave
        carpeta = emisiones_planes.ejecutar(publicados, red)
        informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
        assert informe["planes"].get("cortes_en_turno") == clave
        for esc, r in informe["resumen"].items():
            assert r["movimientos"] == pub["resumen"][esc]["movimientos"]


def test_intensidad_constante_el_combinado_emite_mas(monkeypatch, planes_publicados):
    # Con intensidad constante, mover carga no cambia los kg: solo suma la energía de penalización
    servir(monkeypatch, Servidor(valor_co2=lambda t: 0.05))
    red = emisiones_red.ejecutar(D16, D22)
    carpeta = emisiones_planes.ejecutar(planes_publicados, red)
    informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    pub = json.loads((planes_publicados / "informe.json").read_text(encoding="utf-8"))
    for esc, r in informe["resumen"].items():
        pen = sum(float(f["kwh_penalizacion"]) for f in _filas((planes_publicados / "planes.csv").read_text(encoding="utf-8"))
                  if f["escenario"] == esc and f["plan"] == "combinado")
        assert r["ahorro_kg"] == pytest.approx(-pen / 1000 * 50, abs=1e-6)
        assert r["sentido"] == "emite más" and "más que la línea de base" in r["texto"]
        assert pub["resumen"][esc]["movimientos"] == r["movimientos"]


def test_rearmado_distinto_frena(monkeypatch, planes_publicados, tmp_path):
    servir(monkeypatch, Servidor())
    red = emisiones_red.ejecutar(D16, D22)
    copia = tmp_path / "planes_tocados"
    shutil.copytree(planes_publicados, copia)
    texto = (copia / "planes.csv").read_text(encoding="utf-8")
    (copia / "planes.csv").write_text(texto.replace("true", "false", 1), encoding="utf-8")
    with pytest.raises(emisiones_planes.EmisionesPlanesInvalidas, match="planes.csv rearmado no coincide"):
        emisiones_planes.ejecutar(copia, red)


def test_intensidad_incompleta_frena(monkeypatch, planes_publicados):
    servir(monkeypatch, Servidor())
    red = emisiones_red.ejecutar(D16, date(2026, 11, 21))
    with pytest.raises(emisiones_planes.EmisionesPlanesInvalidas, match="sin intensidad.*2026-11-22T00:00"):
        emisiones_planes.ejecutar(planes_publicados, red)


def test_repeticion_identica_de_los_planes(monkeypatch, planes_publicados):
    servir(monkeypatch, Servidor())
    red = emisiones_red.ejecutar(D16, D22)
    a, _ = emisiones_planes.calcular(planes_publicados, red)
    b, _ = emisiones_planes.calcular(planes_publicados, red)
    assert a == b
