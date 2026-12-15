# Llamadas a Claude: arma el pedido, lo registra en la corrida y devuelve una Respuesta.
import json
from dataclasses import dataclass
from typing import Any

import anthropic
import jsonschema

from core import config
from core.config import MODELO_BARATO
from core.documentador import CorridaNoAbierta
from core.prompts import Prompt

ESFUERZOS = ("low", "medium", "high", "xhigh", "max")
REINTENTOS = 4

# Cliente único, creado la primera vez que se usa (no al importar)
_cliente = None


class ErrorDeLlm(Exception):
    """Problema en una llamada a Claude."""


class EsfuerzoInvalido(ErrorDeLlm, ValueError):
    """esfuerzo fuera de low, medium, high, xhigh o max."""


class RespuestaFueraDeEsquema(ErrorDeLlm):
    """La respuesta no es JSON o no cumple el esquema."""

    def __init__(self, mensaje, salida):
        super().__init__(mensaje)
        self.salida = salida  # texto crudo devuelto por el modelo


class RespuestaCortada(RespuestaFueraDeEsquema):
    """Había esquema y la respuesta se cortó por max_tokens."""


class TopeDeCostoAlcanzado(ErrorDeLlm):
    """Lo gastado más la reserva de salida pasaría el tope_usd de la corrida: no se llama a la API."""


@dataclass(frozen=True)
class Respuesta:
    texto: str
    bloques: list           # bloques del SDK, tal cual: sirven para devolverlos en mensajes
    stop_reason: str | None
    objeto: Any             # el JSON ya leído, si se pasó esquema
    tokens_entrada: int
    tokens_salida: int
    costo: float


def _crear_cliente():
    # Las pruebas reemplazan esta función por una que devuelve un cliente falso
    return anthropic.Anthropic(api_key=config.obtener_clave(), max_retries=REINTENTOS)


def _obtener_cliente():
    global _cliente
    if _cliente is None:
        _cliente = _crear_cliente()
    return _cliente


def _reserva_salida(modelo, max_tokens):
    # Lo máximo que puede costar la salida: max_tokens al precio de salida más caro del modelo
    # (en Haiku, el del tramo largo, porque el tramo depende de la entrada y no se conoce antes)
    precio = config.PRECIOS[modelo]
    por_millon = max(precio.normal.salida, precio.largo.salida if precio.largo else 0.0)
    return max_tokens * por_millon / config.MILLON


def _usd(valor):
    return f"US$ {valor:.6f}".replace(".", ",")


def _tokens_cache(uso):
    # Lectura y escritura de caché por separado; los campos pueden faltar
    lectura = uso.cache_read_input_tokens or 0
    if uso.cache_creation is not None:
        return (lectura, uso.cache_creation.ephemeral_5m_input_tokens,
                uso.cache_creation.ephemeral_1h_input_tokens)
    # Sin desglose: se asume 5 minutos, la duración por defecto de la caché
    return lectura, uso.cache_creation_input_tokens or 0, 0


def _salida_para_registro(texto, bloques, objeto):
    # Lo que queda en pasos.jsonl: el objeto, o el texto y los pedidos de herramienta
    if objeto is not None:
        return objeto
    pedidos = [{"id": b.id, "nombre": b.name, "entrada": b.input}
               for b in bloques if b.type == "tool_use"]
    return {"texto": texto, "pedidos": pedidos} if pedidos else texto


def llamar(corrida, paso, mensajes, sistema=None, modelo=MODELO_BARATO, max_tokens=4096,
           esfuerzo=None, herramientas=None, esquema=None):
    """Llama a Claude, registra el paso en la corrida y devuelve una Respuesta."""
    # Controles antes de gastar: nada de esto llama a la API ni registra pasos
    if esfuerzo is not None and esfuerzo not in ESFUERZOS:
        raise EsfuerzoInvalido(f"esfuerzo debe ser uno de {', '.join(ESFUERZOS)}: {esfuerzo!r}")
    if modelo not in config.PRECIOS:
        raise ErrorDeLlm(f"Modelo sin precio en config: {modelo}")
    if esquema is not None:
        jsonschema.Draft202012Validator.check_schema(esquema)
    if not corrida._abierta:
        raise CorridaNoAbierta("llamar() se usa dentro del with de la Corrida.")
    # Tope de la corrida: lo gastado más lo máximo que puede costar esta salida
    if corrida.tope_usd is not None:
        gastado = corrida.costo
        reserva = _reserva_salida(modelo, max_tokens)
        if gastado + reserva > corrida.tope_usd:
            motivo = (f"tope alcanzado: gastado {_usd(gastado)} + reserva de salida {_usd(reserva)} "
                      f"pasaría el tope de {_usd(corrida.tope_usd)}; '{paso}' no se llamó.")
            corrida._registrar_modelo(paso, modelo=modelo, sistema=sistema, esfuerzo=esfuerzo,
                                      salida=f"TopeDeCostoAlcanzado: {motivo}", costo=0.0,
                                      estado="fallido", error=motivo)
            raise TopeDeCostoAlcanzado(motivo)

    pedido = {"model": modelo, "max_tokens": max_tokens, "messages": mensajes}
    if sistema is not None:
        pedido["system"] = sistema.texto if isinstance(sistema, Prompt) else sistema
    salida_config = {}
    if esfuerzo is not None:
        salida_config["effort"] = esfuerzo
    if esquema is not None:
        # La API no admite algunas restricciones: transform_schema las pasa a la descripción
        salida_config["format"] = {"type": "json_schema",
                                   "schema": anthropic.transform_schema(esquema)}
    if salida_config:
        pedido["output_config"] = salida_config
    if herramientas is not None:
        pedido["tools"] = herramientas  # tal cual; llm no ejecuta herramientas

    registro = {"modelo": modelo, "sistema": sistema, "esfuerzo": esfuerzo}

    try:
        mensaje = _obtener_cliente().messages.create(**pedido)
    except Exception as error:
        # Sin respuesta (falló tras los reintentos o la API rechazó el pedido): costo 0
        corrida._registrar_modelo(paso, **registro, salida=f"{type(error).__name__}: {error}",
                                  costo=0.0, estado="fallido")
        raise

    # Llegó respuesta: de acá en adelante se registran los tokens y el costo reales
    uso = mensaje.usage
    lectura, escritura_5m, escritura_1h = _tokens_cache(uso)
    costo = config.costo(modelo, uso.input_tokens, uso.output_tokens,
                         lectura, escritura_5m, escritura_1h)
    registro.update(
        costo=costo, stop_reason=mensaje.stop_reason,
        tokens_entrada=uso.input_tokens, tokens_salida=uso.output_tokens,
        cache_lectura=lectura, cache_escritura_5m=escritura_5m, cache_escritura_1h=escritura_1h,
    )
    bloques = list(mensaje.content)
    texto = "".join(b.text for b in bloques if b.type == "text")

    objeto = None
    if esquema is not None:
        if mensaje.stop_reason == "max_tokens":
            corrida._registrar_modelo(paso, **registro, salida=texto, estado="fallido")
            raise RespuestaCortada(
                f"La respuesta de '{paso}' se cortó por max_tokens ({max_tokens}); "
                "subí max_tokens o achicá el pedido.", salida=texto,
            )
        try:
            objeto = json.loads(texto)
            # Se valida contra el esquema original, con todas sus restricciones
            jsonschema.validate(objeto, esquema)
        except (json.JSONDecodeError, jsonschema.ValidationError) as error:
            corrida._registrar_modelo(paso, **registro, salida=texto, estado="fallido")
            motivo = error.message if isinstance(error, jsonschema.ValidationError) else "no es JSON"
            raise RespuestaFueraDeEsquema(
                f"La respuesta de '{paso}' no cumple el esquema ({motivo}; "
                f"stop_reason={mensaje.stop_reason}).", salida=texto,
            ) from error

    corrida._registrar_modelo(paso, **registro,
                              salida=_salida_para_registro(texto, bloques, objeto))
    return Respuesta(texto=texto, bloques=bloques, stop_reason=mensaje.stop_reason,
                     objeto=objeto, tokens_entrada=uso.input_tokens,
                     tokens_salida=uso.output_tokens, costo=costo)
