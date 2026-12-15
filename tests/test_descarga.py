# Pruebas de core.descarga: sin red, con un transporte falso y sin esperas de verdad.
import hashlib
import json
from urllib.parse import quote_plus

import httpx2
import pytest

from core import descarga, documentador
from core.descarga import (USER_AGENT, EsperaDemasiadoLarga, ParametroInvalido, PedidoRechazado,
                           ReintentosAgotados, RespuestaNoEsJson, descargar)
from core.documentador import Corrida

URL = "https://api.ejemplo.org/datos"
SECRETO = "S3CRETO/abc+1"  # con caracteres que la URL codifica


@pytest.fixture(autouse=True)
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")


@pytest.fixture(autouse=True)
def esperas(monkeypatch):
    """Anota cada espera en vez de dormir; el azar queda fijo en el medio (factor 1)."""
    lista = []
    monkeypatch.setattr(descarga, "_esperar", lista.append)
    monkeypatch.setattr(descarga, "_azar", lambda: 0.5)
    return lista


@pytest.fixture
def corrida():
    with Corrida("kit", "prueba", {}) as c:
        yield c


def servidor(monkeypatch, *respuestas):
    """Transporte falso: contesta en orden; una clase de excepción se lanza como falla de red."""
    pedidos, cola = [], list(respuestas)

    def contestar(pedido):
        pedidos.append(pedido)
        r = cola.pop(0)
        if isinstance(r, type):
            raise r("falla simulada", request=pedido)
        return r

    cliente = httpx2.Client(transport=httpx2.MockTransport(contestar), follow_redirects=True)
    monkeypatch.setattr(descarga, "_cliente", cliente)
    return pedidos


def pasos(c):
    texto = (c.carpeta / "pasos.jsonl").read_text(encoding="utf-8")
    return [json.loads(linea) for linea in texto.splitlines()]


def archivos(c):
    """Todo lo que una corrida cerrada dejó escrito, junto."""
    return "".join((c.carpeta / n).read_text(encoding="utf-8")
                   for n in ("pasos.jsonl", "run.json", "resumen.md"))


def test_exito_al_primer_intento(monkeypatch, corrida, esperas):
    cuerpo = {"total": 2, "resultados": [{"titulo": "texto largo que no se registra"}]}
    crudo = httpx2.Response(200, json=cuerpo).content
    pedidos = servidor(monkeypatch, httpx2.Response(200, json=cuerpo))
    r = descargar(corrida, "buscar", URL, params={"q": "TP53"})
    assert r.contenido == cuerpo and r.estado == 200 and r.intentos == 1
    assert r.huella == hashlib.sha256(crudo).hexdigest()[:8]
    assert esperas == [] and pedidos[0].headers["user-agent"] == USER_AGENT
    [p] = pasos(corrida)
    assert p["tipo"] == "codigo" and p["estado"] == "hecho"
    assert p["entrada"] == {"url": f"{URL}?q=TP53", "formato": "json"}
    s = p["salida"]
    assert (s["estado_http"], s["intentos"], s["bytes"], s["huella"]) == (200, 1, len(crudo), r.huella)
    assert s["resumen"] == "objeto con 2 claves: total, resultados"
    assert "texto largo" not in json.dumps(p)  # nunca el cuerpo completo


def test_503_y_despues_200(monkeypatch, corrida, esperas):
    servidor(monkeypatch, httpx2.Response(503), httpx2.Response(200, json=[1, 2]))
    r = descargar(corrida, "bajar", URL)
    assert r.contenido == [1, 2] and r.intentos == 2
    assert esperas == [1.0]  # ESPERA_BASE con el azar en el medio
    [p] = pasos(corrida)  # un solo paso por descarga, aunque haya reintentos
    assert p["estado"] == "hecho" and p["salida"]["intentos"] == 2


@pytest.mark.parametrize("pedida, esperada", [("7", 7.0), ("60", 60.0)])
def test_429_respeta_retry_after(monkeypatch, corrida, esperas, pedida, esperada):
    servidor(monkeypatch, httpx2.Response(429, headers={"Retry-After": pedida}),
             httpx2.Response(200, json={}))
    assert descargar(corrida, "bajar", URL).intentos == 2
    assert esperas == [esperada]


def test_retry_after_mayor_al_maximo_falla_sin_esperar(monkeypatch, corrida, esperas):
    pedidos = servidor(monkeypatch, httpx2.Response(429, headers={"Retry-After": "3600"}))
    with pytest.raises(EsperaDemasiadoLarga, match="pidió esperar 3600 s") as info:
        descargar(corrida, "bajar", URL)
    assert info.value.segundos == 3600 and info.value.estado == 429 and info.value.intentos == 1
    assert esperas == [] and len(pedidos) == 1
    [p] = pasos(corrida)
    assert p["estado"] == "fallido" and "3600 s" in p["salida"]["error"]


def test_retry_after_como_fecha_pasada():
    r = httpx2.Response(503, headers={"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"})
    assert descarga._espera_pedida(r) == 0.0


def test_404_sin_reintento(monkeypatch, corrida, esperas):
    pedidos = servidor(monkeypatch, httpx2.Response(404, text="no existe"))
    with pytest.raises(PedidoRechazado, match="HTTP 404") as info:
        descargar(corrida, "bajar", URL)
    assert info.value.estado == 404 and info.value.intentos == 1
    assert len(pedidos) == 1 and esperas == []
    [p] = pasos(corrida)
    assert p["estado"] == "fallido" and p["salida"]["estado_http"] == 404
    assert "no existe" in p["salida"]["error"]


def test_reintentos_agotados(monkeypatch, corrida, esperas):
    servidor(monkeypatch, httpx2.ConnectError, httpx2.ReadTimeout, httpx2.Response(500),
             httpx2.Response(502), httpx2.Response(503))
    with pytest.raises(ReintentosAgotados, match="5 intentos") as info:
        descargar(corrida, "bajar", URL)  # reintentos=4: hasta 5 intentos
    assert info.value.estado == 503 and info.value.intentos == 5
    assert esperas == [1.0, 2.0, 4.0, 8.0]  # creciente, y sin espera después del último
    [p] = pasos(corrida)
    assert p["estado"] == "fallido" and p["salida"]["intentos"] == 5


def test_json_invalido(monkeypatch, corrida):
    servidor(monkeypatch, httpx2.Response(200, text="<html>En mantenimiento</html>"))
    with pytest.raises(RespuestaNoEsJson, match="no es JSON") as info:
        descargar(corrida, "bajar", URL)
    assert info.value.estado == 200 and "En mantenimiento" in info.value.pedazo
    [p] = pasos(corrida)
    assert p["estado"] == "fallido" and p["salida"]["huella"] is not None


def test_secreto_no_queda_registrado(monkeypatch):
    # El servidor devuelve el token en el cuerpo del error: tampoco ahí tiene que aparecer
    pedidos = servidor(monkeypatch, httpx2.Response(500),
                       httpx2.Response(400, text=f"token {SECRETO} vencido"))
    with pytest.raises(PedidoRechazado) as info:
        with Corrida("kit", "secreto", {}) as c:
            descargar(c, "bajar", URL, params={"token": SECRETO, "anio": 2024},
                      secretos=("token",), reintentos=1)
    assert pedidos[0].url.params["token"] == SECRETO  # al servidor le llega el valor real
    escrito = archivos(c) + str(info.value)
    for forma in (SECRETO, quote_plus(SECRETO)):
        assert forma not in escrito
    assert "token=***" in escrito and "token *** vencido" in str(info.value)


def test_encabezados_nunca_se_registran(monkeypatch):
    pedidos = servidor(monkeypatch, httpx2.Response(200, json={"ok": True}))
    with Corrida("kit", "encabezados", {}) as c:
        descargar(c, "bajar", URL, encabezados={"x-api-key": "CLAVE-999", "User-Agent": "otro"})
    assert pedidos[0].headers["x-api-key"] == "CLAVE-999"
    assert pedidos[0].headers["user-agent"] == USER_AGENT  # fijo: no se puede pisar
    escrito = archivos(c)
    assert "CLAVE-999" not in escrito and "x-api-key" not in escrito


def test_formatos_texto_y_bytes(monkeypatch, corrida):
    servidor(monkeypatch, httpx2.Response(200, text="fecha;mw\n2024-01-01;10"),
             httpx2.Response(200, content=b"\x00\x01"))
    assert descargar(corrida, "csv", URL, formato="texto").contenido.startswith("fecha;mw")
    assert descargar(corrida, "bin", URL, formato="bytes").contenido == b"\x00\x01"
    assert [p["salida"]["resumen"] for p in pasos(corrida)] == ["fecha;mw 2024-01-01;10", "2 bytes"]


def test_params_se_suman_a_la_url(monkeypatch, corrida):
    pedidos = servidor(monkeypatch, httpx2.Response(200, json={}))
    descargar(corrida, "bajar", f"{URL}?a=1", params={"b": 2})
    assert dict(pedidos[0].url.params) == {"a": "1", "b": "2"}


@pytest.mark.parametrize("cambio", [{"formato": "xml"}, {"secretos": "token"},
                                    {"tiempo_maximo": 0}, {"reintentos": -1},
                                    {"params": [("a", 1)]}])
def test_parametros_invalidos_no_salen_a_la_red(monkeypatch, corrida, cambio):
    pedidos = servidor(monkeypatch)
    with pytest.raises(ParametroInvalido):
        descargar(corrida, "bajar", URL, **cambio)
    assert pedidos == [] and pasos(corrida) == []
