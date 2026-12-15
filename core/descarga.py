# Descarga HTTP con reintentos: baja una URL, la registra como paso de código y devuelve el contenido.
import email.utils
import hashlib
import json
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, quote_plus, urlencode

import httpx2

from core.documentador import CorridaNoAbierta, _sin_rutas

FORMATOS = ("json", "texto", "bytes")
# Identifica al proyecto ante cada servidor, sin datos personales; no se puede pisar
USER_AGENT = "planta-abierta/1.0 (core.descarga)"
# Fallas de red que se reintentan; las otras (protocolo no admitido, demasiadas redirecciones) no
FALLAS_PASAJERAS = (httpx2.TimeoutException, httpx2.NetworkError, httpx2.RemoteProtocolError)
ESPERA_BASE = 1.0     # segundos antes del primer reintento; después se duplica
ESPERA_MAXIMA = 60.0  # techo de cada espera; si Retry-After pide más, no se espera y se falla
LARGO_RESUMEN = 120   # caracteres del resumen en pasos.jsonl y del pedazo de cuerpo en errores
OCULTO = "***"

# Cliente único, creado la primera vez que se usa (no al importar)
_cliente = None
# Las pruebas reemplazan estas dos: así no esperan de verdad ni dependen del azar
_esperar = time.sleep
_azar = random.random


class ErrorDeDescarga(Exception):
    """Problema al descargar."""

    def __init__(self, mensaje, estado=None, intentos=0):
        super().__init__(mensaje)
        self.estado = estado      # último estado HTTP, o None si no hubo respuesta
        self.intentos = intentos


class ParametroInvalido(ErrorDeDescarga, ValueError):
    """formato, params, secretos, tiempo_maximo o reintentos fuera de lo permitido."""


class ReintentosAgotados(ErrorDeDescarga):
    """Se agotaron los intentos ante fallas pasajeras: red, tiempo agotado, 429 o 5xx."""


class EsperaDemasiadoLarga(ErrorDeDescarga):
    """El servidor pidió con Retry-After esperar más que ESPERA_MAXIMA: no se espera."""

    def __init__(self, mensaje, estado, intentos, segundos):
        super().__init__(mensaje, estado, intentos)
        self.segundos = segundos  # lo que pidió el servidor


class PedidoRechazado(ErrorDeDescarga):
    """El servidor contestó un estado que no se reintenta (un 4xx que no es 429, u otro no 2xx)."""


class RespuestaNoEsJson(ErrorDeDescarga):
    """Se pidió formato json y el cuerpo no es JSON válido."""

    def __init__(self, mensaje, estado, intentos, pedazo):
        super().__init__(mensaje, estado, intentos)
        self.pedazo = pedazo  # comienzo del cuerpo, con los secretos tapados


@dataclass(frozen=True)
class Descarga:
    contenido: Any   # JSON ya leído, str o bytes, según formato
    estado: int      # estado HTTP de la respuesta
    intentos: int    # 1 si salió a la primera
    huella: str      # primeros 8 caracteres del sha256 de los bytes recibidos


def _crear_cliente():
    # Las pruebas reemplazan el cliente por uno con transporte falso
    return httpx2.Client(follow_redirects=True)


def _obtener_cliente():
    global _cliente
    if _cliente is None:
        _cliente = _crear_cliente()
    return _cliente


def _validar(params, formato, secretos, tiempo_maximo, reintentos):
    # Los mensajes nombran parámetros, nunca sus valores: podrían ser secretos
    if formato not in FORMATOS:
        raise ParametroInvalido(f"formato debe ser uno de {', '.join(FORMATOS)}: {formato!r}")
    if params is not None and not isinstance(params, dict):
        raise ParametroInvalido(f"params tiene que ser un dict o None: {type(params).__name__}")
    # Un texto suelto se recorrería letra por letra: se pide una lista de nombres
    if isinstance(secretos, str) or not all(isinstance(s, str) for s in secretos):
        raise ParametroInvalido("secretos es una lista de nombres de parámetros, por ejemplo ('token',)")
    # bool es int en Python: se descarta a mano; NaN no pasa el > 0
    if (isinstance(tiempo_maximo, bool) or not isinstance(tiempo_maximo, (int, float))
            or not tiempo_maximo > 0):
        raise ParametroInvalido(f"tiempo_maximo debe ser un número mayor que 0: {tiempo_maximo!r}")
    if isinstance(reintentos, bool) or not isinstance(reintentos, int) or reintentos < 0:
        raise ParametroInvalido(f"reintentos debe ser un entero mayor o igual a 0: {reintentos!r}")


def _tapar(texto, valores):
    # Cambia cada valor secreto por ***, tal cual y como queda codificado en una URL
    for valor in sorted(valores, key=len, reverse=True):
        for forma in {valor, quote_plus(valor), quote(valor, safe="")}:
            texto = texto.replace(forma, OCULTO)
    return _sin_rutas(texto)


def _url_para_registro(url, secretos):
    # URL completa, con el valor de cada parámetro secreto cambiado por ***
    pares = [(k, OCULTO if k in secretos else v) for k, v in url.params.multi_items()]
    base = str(url.copy_with(query=None))
    return f"{base}?{urlencode(pares, safe='*')}" if pares else base


def _espera_pedida(respuesta):
    # Retry-After en segundos o como fecha HTTP; None si no viene o no se entiende
    valor = respuesta.headers.get("retry-after") if respuesta is not None else None
    if not valor:
        return None
    try:
        return max(0.0, float(valor))
    except ValueError:
        pass
    try:
        fecha = email.utils.parsedate_to_datetime(valor)
    except (TypeError, ValueError):
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return max(0.0, (fecha - datetime.now(timezone.utc)).total_seconds())


def _espera(intento, respuesta):
    # Si el servidor dice cuánto esperar, se devuelve tal cual (quien llama controla el techo)
    pedida = _espera_pedida(respuesta)
    if pedida is not None:
        return pedida
    # Si no: 1, 2, 4, 8... s, cada una entre la mitad y una vez y media, para no chocar en sincronía
    return min(ESPERA_BASE * 2 ** (intento - 1) * (0.5 + _azar()), ESPERA_MAXIMA)


def _reintentable(estado):
    return estado == 429 or estado >= 500


def _huella(datos):
    return hashlib.sha256(datos).hexdigest()[:8]


def _corto(texto):
    # Una sola línea, de LARGO_RESUMEN caracteres como mucho
    texto = " ".join(texto.split())
    return texto if len(texto) <= LARGO_RESUMEN else texto[: LARGO_RESUMEN - 1] + "…"


def _resumen(contenido, formato):
    # Descripción corta de lo recibido, nunca el cuerpo completo
    if formato == "bytes":
        return f"{len(contenido)} bytes"
    if formato == "texto":
        return contenido
    if isinstance(contenido, dict):
        return f"objeto con {len(contenido)} claves: {', '.join(map(str, list(contenido)[:10]))}"
    if isinstance(contenido, list):
        return f"lista de {len(contenido)} elementos"
    return f"{type(contenido).__name__}: {contenido!r}"


def _intentar(cliente, pedido):
    """Un intento: devuelve (respuesta, None) o (None, falla pasajera)."""
    try:
        return cliente.send(pedido), None
    except FALLAS_PASAJERAS as falla:
        return None, falla


def _anotar(corrida, paso, entrada, respuesta, intentos, inicio, **extra):
    """Registra la descarga como un paso de código: nunca encabezados ni el cuerpo completo."""
    estado_paso = "fallido" if "error" in extra else "hecho"
    datos = respuesta.content if respuesta is not None else None
    corrida.registrar(paso, estado_paso, entrada=entrada, salida={
        "estado_http": respuesta.status_code if respuesta is not None else None,
        "bytes": len(datos) if datos is not None else 0,
        "intentos": intentos,
        "duracion_s": round(time.monotonic() - inicio, 2),
        "huella": _huella(datos) if datos is not None else None,
        **extra,
    })


def descargar(corrida, paso, url, params=None, encabezados=None, formato="json",
              secretos=(), tiempo_maximo=30, reintentos=4):
    """Baja una URL con reintentos, la registra como paso de código y devuelve una Descarga."""
    # Controles antes de salir a la red: nada de esto registra pasos
    _validar(params, formato, secretos, tiempo_maximo, reintentos)
    if not corrida._abierta:
        raise CorridaNoAbierta("descargar() se usa dentro del with de la Corrida.")
    secretos = frozenset(secretos)
    # Valores ya conocidos: sirven para tapar aunque la URL no se pueda armar
    valores = {str(params[k]) for k in secretos if params and k in params} - {""}
    cabeceras = httpx2.Headers(encabezados or {})
    cabeceras["User-Agent"] = USER_AGENT  # fijo: pisa cualquier otro
    cliente = _obtener_cliente()
    try:
        # Se suman params a lo que ya traiga la URL (httpx, solo, lo reemplazaría)
        destino = httpx2.URL(url).copy_merge_params(params or {})
        pedido = cliente.build_request("GET", destino, headers=cabeceras, timeout=tiempo_maximo)
    except (httpx2.InvalidURL, TypeError, ValueError) as error:
        # Sin el texto del error: podría traer la URL con un secreto
        motivo = f"URL inválida para '{paso}' ({type(error).__name__})"
        corrida.registrar(paso, "fallido", salida={"error": motivo},
                          entrada={"url": None, "formato": formato})
        raise ErrorDeDescarga(motivo) from None

    url_registro = _url_para_registro(pedido.url, secretos)
    valores |= {v for k, v in pedido.url.params.multi_items() if k in secretos and v}
    entrada = {"url": url_registro, "formato": formato}
    inicio = time.monotonic()
    respuesta, falla, intentos = None, None, 0
    try:
        for intentos in range(1, reintentos + 2):
            respuesta, falla = _intentar(cliente, pedido)
            if falla is None and not _reintentable(respuesta.status_code):
                break
            if intentos > reintentos:  # después del último no se espera
                break
            espera = _espera(intentos, respuesta)
            if espera > ESPERA_MAXIMA:
                # Esperar tanto frenaría la corrida: se falla enseguida y se dice cuánto pidió
                motivo = _tapar(
                    f"'{paso}': el servidor respondió HTTP {respuesta.status_code} y pidió esperar "
                    f"{espera:g} s (Retry-After) antes de reintentar {url_registro}; pasa el "
                    f"máximo de {ESPERA_MAXIMA:g} s, así que no se espera", valores)
                _anotar(corrida, paso, entrada, respuesta, intentos, inicio, error=motivo)
                raise EsperaDemasiadoLarga(motivo, respuesta.status_code, intentos, espera)
            _esperar(espera)
    except httpx2.HTTPError as error:
        # Falla que reintentar no arregla: protocolo no admitido, demasiadas redirecciones
        motivo = _tapar(f"'{paso}': falla que no se reintenta en {url_registro}: "
                        f"{type(error).__name__}: {error}", valores)
        _anotar(corrida, paso, entrada, None, intentos, inicio, error=motivo)
        raise ErrorDeDescarga(motivo, None, intentos) from None

    if falla is not None or _reintentable(respuesta.status_code):
        ultima = (f"{type(falla).__name__}: {falla}" if falla is not None
                  else f"HTTP {respuesta.status_code}")
        motivo = _tapar(f"'{paso}': se agotaron los {intentos} intentos para {url_registro}; "
                        f"última falla: {ultima}", valores)
        _anotar(corrida, paso, entrada, respuesta, intentos, inicio, error=motivo)
        estado = respuesta.status_code if respuesta is not None else None
        raise ReintentosAgotados(motivo, estado, intentos) from None

    estado = respuesta.status_code
    if not 200 <= estado < 300:
        pedazo = _corto(_tapar(respuesta.text, valores))
        motivo = _tapar(f"'{paso}': {url_registro} respondió HTTP {estado}; "
                        f"no se reintenta. Cuerpo: {pedazo}", valores)
        _anotar(corrida, paso, entrada, respuesta, intentos, inicio, error=motivo)
        raise PedidoRechazado(motivo, estado, intentos)

    if formato == "json":
        try:
            contenido = json.loads(respuesta.text)
        except ValueError:
            pedazo = _corto(_tapar(respuesta.text, valores))
            motivo = _tapar(f"'{paso}': {url_registro} respondió HTTP {estado} pero el cuerpo "
                            f"no es JSON: {pedazo}", valores)
            _anotar(corrida, paso, entrada, respuesta, intentos, inicio, error=motivo)
            raise RespuestaNoEsJson(motivo, estado, intentos, pedazo) from None
    elif formato == "texto":
        contenido = respuesta.text
    else:
        contenido = respuesta.content

    _anotar(corrida, paso, entrada, respuesta, intentos, inicio,
            resumen=_corto(_tapar(_resumen(contenido, formato), valores)))
    return Descarga(contenido, estado, intentos, _huella(respuesta.content))
