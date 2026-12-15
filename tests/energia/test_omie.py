# Pruebas de energia.omie sin red: ficheros reales de OMIE y un listado sintético en tests/energia/datos/omie/
# (ver FUENTE.md).
import json
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from core import descarga, documentador
from core.documentador import Corrida
from energia.omie import (
    MADRID, DiaNoPublicado, FicheroOmieInvalido, ListadoOmieInvalido, leer_marginalpdbc,
    periodos_esperados, precios_dia, precios_rango, versiones_en_listado,
)

DATOS = Path(__file__).resolve().parent / "datos" / "omie"
D18 = date(2026, 11, 18)


def fichero(nombre):
    return (DATOS / nombre).read_bytes()


@pytest.fixture(autouse=True)
def runs(tmp_path, monkeypatch):
    # Igual que las pruebas de core: las ejecuciones de prueba van a tmp_path, no a runs/
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")


def test_lee_fichero_real():
    precios = leer_marginalpdbc(fichero("marginalpdbc_20261118.1"), D18)
    assert len(precios) == 96
    assert precios[0].inicio == datetime(2026, 11, 18, 0, 0, tzinfo=MADRID)
    assert precios[0].inicio.isoformat() == "2026-11-18T00:00:00+01:00"
    assert precios[-1].inicio.isoformat() == "2026-11-18T23:45:00+01:00"
    assert all(p.minutos == 15 for p in precios)
    assert all(p.inicio.tzinfo == MADRID for p in precios)
    assert [p.periodo for p in precios] == list(range(1, 97))
    assert precios[0].eur_mwh == 12.17
    assert precios[-1].eur_mwh == 57.07


def test_lee_columna_de_espana():
    # 1 oct 2025: periodo 40 → PT 60,87 y ES 60,00; periodo 73 → PT 60,00 y ES 59,07
    precios = leer_marginalpdbc(fichero("marginalpdbc_20251001.1"), date(2025, 10, 1))
    assert precios[39].periodo == 40 and precios[39].eur_mwh == 60.0
    assert precios[72].periodo == 73 and precios[72].eur_mwh == 59.07


def test_precio_negativo():
    precios = leer_marginalpdbc(fichero("marginalpdbc_20261119.1"), date(2026, 11, 19))
    assert precios[44].periodo == 45 and precios[44].eur_mwh == -0.01
    assert sum(p.eur_mwh < 0 for p in precios) == 16


def test_dia_de_100_periodos():
    dia = date(2026, 10, 25)
    precios = leer_marginalpdbc(fichero("marginalpdbc_20261025.1"), dia)
    assert periodos_esperados(dia) == len(precios) == 100
    assert precios[8].inicio.isoformat() == "2026-10-25T02:00:00+02:00"    # periodo 9
    assert precios[12].inicio.isoformat() == "2026-10-25T02:00:00+01:00"   # periodo 13, hora repetida
    assert precios[-1].inicio.isoformat() == "2026-10-25T23:45:00+01:00"


def test_dia_de_92_periodos():
    dia = date(2026, 3, 29)
    precios = leer_marginalpdbc(fichero("marginalpdbc_20260329.1"), dia)
    assert periodos_esperados(dia) == len(precios) == 92
    assert precios[7].inicio.isoformat() == "2026-03-29T01:45:00+01:00"    # periodo 8
    assert precios[8].inicio.isoformat() == "2026-03-29T03:00:00+02:00"    # periodo 9
    assert precios[-1].inicio.isoformat() == "2026-03-29T23:45:00+02:00"


def _cambiar(cambio):
    """Copia en memoria del fichero del 18 nov con un cambio aplicado a sus líneas."""
    lineas = fichero("marginalpdbc_20261118.1").decode("ascii").split("\r\n")
    return "\r\n".join(cambio(lineas)).encode("ascii")


def _reemplazar(indice, nuevo):
    def cambio(lineas):
        lineas[indice] = nuevo
        return lineas
    return cambio


HTML_404 = b'<!DOCTYPE html>\n<html lang="es" dir="ltr">\n  <head>\n    <meta charset="utf-8" />'

CAMBIADOS = {
    "encabezado distinto": _cambiar(_reemplazar(0, "MARGINALPDBCPT;")),
    "falta el cierre": _cambiar(lambda l: l[:-2] + [""]),
    "algo después del cierre": _cambiar(lambda l: l[:-1] + ["2026;11;18;97;1;1;", ""]),
    "columna de más": _cambiar(_reemplazar(1, "2026;11;18;1;12.17;12.17;0;")),
    "columna de menos": _cambiar(_reemplazar(1, "2026;11;18;1;12.17;")),
    "coma decimal": _cambiar(_reemplazar(1, "2026;11;18;1;12,17;12,17;")),
    "precio de texto": _cambiar(_reemplazar(1, "2026;11;18;1;n/d;n/d;")),
    # Sin el periodo 5 y con un 97 al final, para que la cuenta siga en 96
    "periodo que falta": _cambiar(lambda l: l[:5] + l[6:-2] + ["2026;11;18;97;1;1;", "*", ""]),
    "periodo repetido": _cambiar(_reemplazar(2, "2026;11;18;1;11.2;11.2;")),
    "fecha de otro día": _cambiar(_reemplazar(1, "2026;11;17;1;12.17;12.17;")),
    "24 filas horarias": _cambiar(lambda l: l[:25] + ["*", ""]),
    "página HTML de 404": HTML_404,
    "bytes no ASCII": fichero("marginalpdbc_20261118.1").replace(
        b"2026;11;18;1;", "2026;11;18;1;é".encode("utf-8")),
}


@pytest.mark.parametrize("caso", sorted(CAMBIADOS))
def test_estructura_cambiada_falla(caso):
    with pytest.raises(FicheroOmieInvalido, match="marginalpdbc del 2026-11-18"):
        leer_marginalpdbc(CAMBIADOS[caso], D18)


def test_mensaje_dice_la_linea():
    with pytest.raises(FicheroOmieInvalido, match=r"línea 2: estructura inesperada '2026;11;18;1;12,17"):
        leer_marginalpdbc(CAMBIADOS["coma decimal"], D18)
    with pytest.raises(FicheroOmieInvalido, match="línea 6: se esperaba el periodo 5 y llegó el 6"):
        leer_marginalpdbc(CAMBIADOS["periodo que falta"], D18)


def test_listado_elige_ultima_version():
    versiones = versiones_en_listado((DATOS / "listado_sintetico.html").read_text(encoding="utf-8"))
    assert versiones[date(2025, 10, 30)] == 3
    assert versiones[date(2025, 11, 27)] == 2
    assert all(versiones[date(2026, 11, d)] == 1 for d in range(16, 23))
    assert len(versiones) == 9                      # el zip anual no cuenta


def test_listado_elige_la_mayor_si_aparecen_varias():
    html = ('<a href="/es/file-download?parents=marginalpdbc&amp;filename=marginalpdbc_20261118.1">'
            '<a href="/es/file-download?parents=marginalpdbc&amp;filename=marginalpdbc_20261118.2">')
    assert versiones_en_listado(html) == {D18: 2}


def test_listado_sin_ficheros_falla():
    with pytest.raises(ListadoOmieInvalido, match="ningún fichero marginalpdbc"):
        versiones_en_listado("<html><body>En mantenimiento</body></html>")


def test_dia_no_publicado():
    with Corrida(linea="energia", nombre="prueba", entrada={}) as corrida:
        with pytest.raises(DiaNoPublicado, match="2026-11-23 no figura"):
            precios_dia(corrida, date(2026, 11, 23), {D18: 1})
        # Frena antes de salir a la red: no quedó ningún paso de descarga
        assert not (corrida.carpeta / "pasos.jsonl").read_text(encoding="utf-8").strip()


def _omie_falso(monkeypatch, dias):
    """Reemplaza el cliente de core.descarga por un transporte falso que sirve el listado y los ficheros."""
    listado = (DATOS / "listado_sintetico.html").read_text(encoding="utf-8")
    pedidos = []

    def contestar(pedido):
        pedidos.append(str(pedido.url))
        consulta = parse_qs(urlsplit(str(pedido.url)).query)
        if pedido.url.path == "/es/file-access-list":
            return httpx2.Response(200, text=listado)
        nombre = consulta["filename"][0]
        if nombre in dias:
            return httpx2.Response(200, content=fichero(dias[nombre]))
        return httpx2.Response(404, text="<!DOCTYPE html><html></html>")

    cliente = httpx2.Client(transport=httpx2.MockTransport(contestar), follow_redirects=True)
    monkeypatch.setattr(descarga, "_cliente", cliente)
    return pedidos


def _pasos(corrida):
    texto = (corrida.carpeta / "pasos.jsonl").read_text(encoding="utf-8")
    return [json.loads(l) for l in texto.splitlines() if l.strip()]


def test_precios_rango_sin_red(monkeypatch):
    # El listado dice .1 para el 18 y el 19 nov; el servidor falso sirve los ficheros reales
    pedidos = _omie_falso(monkeypatch, {
        "marginalpdbc_20261118.1": "marginalpdbc_20261118.1",
        "marginalpdbc_20261119.1": "marginalpdbc_20261119.1",
    })
    with Corrida(linea="energia", nombre="prueba", entrada={}) as corrida:
        resultado = precios_rango(corrida, D18, date(2026, 11, 19))
        pasos = _pasos(corrida)
    assert [len(v) for v in resultado.values()] == [96, 96]
    assert [p["nombre"] for p in pasos] == [
        "omie_listado", "omie_20261118", "validar_20261118", "omie_20261119", "validar_20261119",
    ]
    assert all(p["estado"] == "hecho" for p in pasos)
    assert pasos[4]["salida"]["negativos"] == 16
    assert len(pedidos) == 3


def test_precios_rango_corta_en_el_dia_que_falta(monkeypatch):
    # El 23 nov no está en el listado sintético: corta ahí, sin probar otro día ni otra versión
    _omie_falso(monkeypatch, {"marginalpdbc_20261122.1": "marginalpdbc_20261119.1"})
    with Corrida(linea="energia", nombre="prueba", entrada={}) as corrida:
        with pytest.raises(DiaNoPublicado, match="2026-11-23"):
            precios_rango(corrida, date(2026, 11, 23), date(2026, 11, 24))
        nombres = [p["nombre"] for p in _pasos(corrida)]
    assert nombres == ["omie_listado"]


def test_fichero_invalido_queda_como_paso_fallido(monkeypatch):
    # El servidor falso sirve el fichero del 19 cuando se pide el 18: la fecha no coincide
    _omie_falso(monkeypatch, {"marginalpdbc_20261118.1": "marginalpdbc_20261119.1"})
    with Corrida(linea="energia", nombre="prueba", entrada={}) as corrida:
        with pytest.raises(FicheroOmieInvalido, match="no del día pedido"):
            precios_rango(corrida, D18, D18)
        ultimo = _pasos(corrida)[-1]
    assert ultimo["nombre"] == "validar_20261118" and ultimo["estado"] == "fallido"
