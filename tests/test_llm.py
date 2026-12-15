# Pruebas de core.llm: todas con cliente falso, salvo la marcada api.
import json

import anthropic
import httpx2
import pytest
from anthropic.types import Message

from core import documentador, llm
from core.documentador import Corrida
from core.prompts import Prompt

ESQUEMA = {
    "type": "object",
    "properties": {"puntaje": {"type": "integer", "minimum": 1, "maximum": 5}},
    "required": ["puntaje"],
    "additionalProperties": False,
}

# Costo de 1000 de entrada y 200 de salida en Haiku, tramo barato
COSTO_BASE = (1000 * 0.10 + 200 * 0.50) / 1e6
# Reserva de salida de Haiku con max_tokens=4096: precio de salida del tramo largo
RESERVA_HAIKU = 4096 * 2.50 / 1e6


def mensaje(contenido, stop_reason="end_turn", entrada=1000, salida=200, uso_extra=None):
    """Un Message real del SDK, armado a mano."""
    uso = {"input_tokens": entrada, "output_tokens": salida, **(uso_extra or {})}
    return Message.model_validate({
        "id": "msg_falso", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": contenido, "stop_reason": stop_reason, "stop_sequence": None, "usage": uso,
    })


def texto(t):
    return [{"type": "text", "text": t}]


class ClienteFalso:
    """Imita client.messages.create: guarda los pedidos y devuelve lo preparado."""

    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.pedidos = respuesta, error, []
        self.messages = self

    def create(self, **pedido):
        self.pedidos.append(pedido)
        if self.error:
            raise self.error
        return self.respuesta


@pytest.fixture
def corrida(tmp_path, monkeypatch):
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    with Corrida("kit", "prueba", {}) as c:
        yield c


@pytest.fixture
def usar(monkeypatch):
    """Instala un cliente falso en llm y lo devuelve."""
    def instalar(cliente):
        monkeypatch.setattr(llm, "_cliente", None)
        monkeypatch.setattr(llm, "_crear_cliente", lambda: cliente)
        return cliente
    return instalar


def pasos(c):
    return [json.loads(l) for l in (c.carpeta / "pasos.jsonl").read_text().splitlines()]


def test_llamada_simple_registrada_con_costo(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto("hola"))))
    r = llm.llamar(corrida, "saludar", [{"role": "user", "content": "decí hola"}])
    assert r.texto == "hola"
    assert r.costo == pytest.approx(COSTO_BASE)
    paso = pasos(corrida)[0]
    assert paso["tipo"] == "modelo" and paso["estado"] == "hecho"
    assert paso["costo"] == pytest.approx(r.costo)
    assert paso["stop_reason"] == "end_turn"
    assert cliente.pedidos[0]["max_tokens"] == 4096
    assert "output_config" not in cliente.pedidos[0]  # esfuerzo None no se manda
    assert "temperature" not in cliente.pedidos[0]


def test_prompt_registra_ruta_y_version_y_manda_su_texto(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    p = Prompt(ruta="kit/matriz.md", texto="Sos un evaluador.", version="aaaa1111")
    llm.llamar(corrida, "proponer", [{"role": "user", "content": "x"}], sistema=p)
    assert cliente.pedidos[0]["system"] == "Sos un evaluador."
    assert pasos(corrida)[0]["prompt"] == {"ruta": "kit/matriz.md", "version": "aaaa1111"}


def test_esfuerzo_se_manda_en_output_config(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    llm.llamar(corrida, "x", [{"role": "user", "content": "x"}], esfuerzo="low")
    assert cliente.pedidos[0]["output_config"] == {"effort": "low"}
    assert pasos(corrida)[0]["esfuerzo"] == "low"


def test_esfuerzo_invalido_da_error_sin_llamar(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    with pytest.raises(llm.EsfuerzoInvalido):
        llm.llamar(corrida, "x", [{"role": "user", "content": "x"}], esfuerzo="altísimo")
    assert cliente.pedidos == []
    assert pasos(corrida) == []


def test_modelo_sin_precio_da_error_sin_llamar(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    with pytest.raises(llm.ErrorDeLlm):
        llm.llamar(corrida, "x", [{"role": "user", "content": "x"}], modelo="claude-inexistente")
    assert cliente.pedidos == []
    assert pasos(corrida) == []


def test_esquema_valido_devuelve_objeto(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto('{"puntaje": 4}'))))
    r = llm.llamar(corrida, "puntuar", [{"role": "user", "content": "x"}], esquema=ESQUEMA)
    assert r.objeto == {"puntaje": 4}
    formato = cliente.pedidos[0]["output_config"]["format"]
    assert formato["type"] == "json_schema"
    assert "minimum" not in formato["schema"]["properties"]["puntaje"]  # lo sacó transform_schema
    assert pasos(corrida)[0]["salida"] == {"puntaje": 4}


def test_esquema_incumplido_deja_fallido_con_salida_cruda_y_costo_real(corrida, usar):
    # La API no garantiza minimum/maximum: un 9 tiene que caer en la validación local
    usar(ClienteFalso(mensaje(texto('{"puntaje": 9}'))))
    with pytest.raises(llm.RespuestaFueraDeEsquema, match="no cumple el esquema") as error:
        llm.llamar(corrida, "puntuar", [{"role": "user", "content": "x"}], esquema=ESQUEMA)
    assert error.value.salida == '{"puntaje": 9}'
    paso = pasos(corrida)[0]
    assert paso["estado"] == "fallido"
    assert paso["salida"] == '{"puntaje": 9}'
    assert paso["costo"] == pytest.approx(COSTO_BASE)
    assert paso["tokens"]["entrada"] == 1000 and paso["tokens"]["salida"] == 200


def test_corte_por_max_tokens_con_esquema_lo_dice_y_registra_costo_real(corrida, usar):
    usar(ClienteFalso(mensaje(texto('{"puntaje": '), stop_reason="max_tokens")))
    with pytest.raises(llm.RespuestaCortada, match="se cortó por max_tokens") as error:
        llm.llamar(corrida, "puntuar", [{"role": "user", "content": "x"}], esquema=ESQUEMA)
    assert "no cumple el esquema" not in str(error.value)
    paso = pasos(corrida)[0]
    assert paso["estado"] == "fallido"
    assert paso["stop_reason"] == "max_tokens"
    assert paso["salida"] == '{"puntaje": '
    assert paso["costo"] == pytest.approx(COSTO_BASE)


def test_error_de_api_deja_fallido_con_costo_cero_y_sube(corrida, usar):
    pedido = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    falla = anthropic.BadRequestError("effort no admitido",
                                      response=httpx2.Response(400, request=pedido), body=None)
    usar(ClienteFalso(error=falla))
    with pytest.raises(anthropic.BadRequestError):
        llm.llamar(corrida, "x", [{"role": "user", "content": "x"}], esfuerzo="max")
    paso = pasos(corrida)[0]
    assert paso["estado"] == "fallido"
    assert "BadRequestError" in paso["salida"]
    assert paso["costo"] == 0


def test_pedido_de_herramienta_vuelve_en_bloques(corrida, usar):
    herramienta = {"name": "buscar", "description": "busca",
                   "input_schema": {"type": "object", "properties": {}}}
    contenido = texto("voy a buscar") + [
        {"type": "tool_use", "id": "tu_1", "name": "buscar", "input": {"q": "x"}}]
    cliente = usar(ClienteFalso(mensaje(contenido, stop_reason="tool_use")))
    r = llm.llamar(corrida, "x", [{"role": "user", "content": "x"}], herramientas=[herramienta])
    assert cliente.pedidos[0]["tools"] == [herramienta]
    assert r.stop_reason == "tool_use"
    assert [b.type for b in r.bloques] == ["text", "tool_use"]
    assert r.bloques[1].input == {"q": "x"}
    assert pasos(corrida)[0]["salida"]["pedidos"] == [
        {"id": "tu_1", "nombre": "buscar", "entrada": {"q": "x"}}]


def test_tokens_de_cache_llegan_separados(corrida, usar):
    extra = {"cache_read_input_tokens": 5000,
             "cache_creation": {"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 200}}
    usar(ClienteFalso(mensaje(texto("ok"), uso_extra=extra)))
    r = llm.llamar(corrida, "x", [{"role": "user", "content": "x"}])
    tokens = pasos(corrida)[0]["tokens"]
    assert tokens == {"entrada": 1000, "salida": 200, "cache_lectura": 5000,
                      "cache_escritura_5m": 300, "cache_escritura_1h": 200}
    esperado = (1000 * 0.10 + 200 * 0.50 + 5000 * 0.01 + 300 * 0.125 + 200 * 0.20) / 1e6
    assert r.costo == pytest.approx(esperado)


def test_cliente_se_crea_una_sola_vez(corrida, monkeypatch):
    creados = []

    def crear():
        creados.append(1)
        return ClienteFalso(mensaje(texto("ok")))

    monkeypatch.setattr(llm, "_cliente", None)
    monkeypatch.setattr(llm, "_crear_cliente", crear)
    llm.llamar(corrida, "a", [{"role": "user", "content": "x"}])
    llm.llamar(corrida, "b", [{"role": "user", "content": "x"}])
    assert creados == [1]


# --- tope de costo por corrida ---


@pytest.fixture
def con_tope(tmp_path, monkeypatch):
    """Devuelve una función que arma una Corrida con tope, en carpeta temporal."""
    monkeypatch.setattr(documentador, "CARPETA", tmp_path / "runs")
    return lambda tope: Corrida("kit", "prueba", {}, tope_usd=tope)


def run_json(c):
    return json.loads((c.carpeta / "run.json").read_text())


def test_reserva_de_salida_usa_el_precio_mas_caro_del_modelo():
    assert llm._reserva_salida("claude-haiku-5-5", 4096) == pytest.approx(RESERVA_HAIKU)
    assert llm._reserva_salida("claude-sonnet-5-5", 1000) == pytest.approx(1000 * 10.0 / 1e6)
    assert llm._reserva_salida("claude-opus-5-5", 1000) == pytest.approx(1000 * 20.0 / 1e6)


def test_debajo_del_tope_llama_normal(con_tope, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    with con_tope(1.0) as c:
        llm.llamar(c, "a", [{"role": "user", "content": "x"}])
        llm.llamar(c, "b", [{"role": "user", "content": "x"}])
    assert len(cliente.pedidos) == 2
    assert run_json(c)["estado"] == "terminada"


def test_tope_alcanzado_no_llama_a_la_api(con_tope, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    # La primera entra justo (0 + reserva = tope); la segunda ya no
    with con_tope(RESERVA_HAIKU) as c:
        llm.llamar(c, "a", [{"role": "user", "content": "x"}])
        with pytest.raises(llm.TopeDeCostoAlcanzado, match="tope alcanzado") as error:
            llm.llamar(c, "b", [{"role": "user", "content": "x"}])
    assert isinstance(error.value, llm.ErrorDeLlm)
    assert len(cliente.pedidos) == 1  # la segunda no salió
    bloqueado = pasos(c)[1]
    assert bloqueado["tipo"] == "modelo"
    assert bloqueado["estado"] == "fallido" and bloqueado["costo"] == 0
    assert bloqueado["error"].startswith("tope alcanzado")
    assert pasos(c)[0]["error"] is None
    assert run_json(c)["costo_total"] == pytest.approx(COSTO_BASE)
    resumen = (c.carpeta / "resumen.md").read_text()
    assert "Paso 2 (b): tope alcanzado" in resumen


def test_reserva_bloquea_la_primera_llamada_si_no_entra(con_tope, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    with con_tope(0.005) as c:
        with pytest.raises(llm.TopeDeCostoAlcanzado):
            llm.llamar(c, "a", [{"role": "user", "content": "x"}])  # reserva 0,01024 > 0,005
        llm.llamar(c, "b", [{"role": "user", "content": "x"}], max_tokens=512)  # 0,00128: entra
    assert len(cliente.pedidos) == 1
    assert cliente.pedidos[0]["max_tokens"] == 512


def test_reserva_usa_el_modelo_de_esa_llamada(con_tope, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    with con_tope(0.04) as c:
        with pytest.raises(llm.TopeDeCostoAlcanzado):
            # Sonnet: 4096 × 10 por millón = 0,04096 > 0,04
            llm.llamar(c, "a", [{"role": "user", "content": "x"}], modelo="claude-sonnet-5-5")
        llm.llamar(c, "b", [{"role": "user", "content": "x"}])  # Haiku: 0,01024, entra
    assert [p["model"] for p in cliente.pedidos] == ["claude-haiku-5-5"]


def test_tope_sin_atrapar_deja_la_corrida_fallida(con_tope, usar):
    usar(ClienteFalso(mensaje(texto("ok"))))
    with pytest.raises(llm.TopeDeCostoAlcanzado):
        with con_tope(RESERVA_HAIKU) as c:
            llm.llamar(c, "a", [{"role": "user", "content": "x"}])
            llm.llamar(c, "b", [{"role": "user", "content": "x"}])
    run = run_json(c)
    assert run["estado"] == "fallida"
    assert "TopeDeCostoAlcanzado: tope alcanzado" in run["error"]


def test_el_tope_solo_se_pasa_por_la_entrada_de_una_llamada(con_tope, usar):
    # Documenta el margen: la salida está reservada; la entrada de la última llamada no
    entrada = 300_000  # tramo largo de Haiku
    usar(ClienteFalso(mensaje(texto("ok"), entrada=entrada)))
    with con_tope(RESERVA_HAIKU) as c:
        llm.llamar(c, "a", [{"role": "user", "content": "x"}])
    run = run_json(c)
    assert run["costo_total"] > run["tope_usd"]
    assert run["costo_total"] <= run["tope_usd"] + entrada * 0.50 / 1e6


def test_sin_tope_no_hay_reserva(corrida, usar):
    cliente = usar(ClienteFalso(mensaje(texto("ok"))))
    llm.llamar(corrida, "a", [{"role": "user", "content": "x"}], max_tokens=1_000_000)
    assert len(cliente.pedidos) == 1


@pytest.mark.api
def test_llamada_real_con_esquema(monkeypatch):
    """Llama a la API real con Haiku y gasta unos centavos. Escribe en runs/pruebas/. Se corre a mano."""
    monkeypatch.setattr(llm, "_cliente", None)
    esquema = {"type": "object",
               "properties": {"color": {"type": "string", "enum": ["rojo", "verde", "azul"]}},
               "required": ["color"], "additionalProperties": False}
    with Corrida("pruebas", "llamada_api", {"prueba": "test_llamada_real_con_esquema"}) as c:
        r = llm.llamar(c, "elegir_color",
                       [{"role": "user", "content": "Elegí un color: rojo, verde o azul."}],
                       max_tokens=512, esfuerzo="low", esquema=esquema)
    assert r.objeto["color"] in ("rojo", "verde", "azul")
    assert r.costo > 0
    assert json.loads((c.carpeta / "run.json").read_text())["estado"] == "terminada"
