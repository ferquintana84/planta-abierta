# Lector de indicadores de ESIOS (Red Eléctrica): intensidad de CO₂ y generación de la península,
# en valores de 5 minutos. Formato, evidencia y condiciones de uso en docs/energia/emisiones.md.
# Ante cualquier cosa inesperada frena con un error: nunca rellena, interpola ni toma otra serie.
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from core import config  # noqa: F401  al importarse carga el archivo de claves, como para la API de Anthropic
from core.descarga import descargar
from energia.campos import DatosInvalidos, es_numero

URL = "https://api.esios.ree.es/indicators/{id}"
ACEPTA = "application/json; application/vnd.esios-api-v1+json"
MADRID = ZoneInfo("Europe/Madrid")
PASO = timedelta(minutes=5)
CUARTO = timedelta(minutes=15)
GEO_ID, GEO_NOMBRE = 8741, "Península"
TIEMPO = "Cinco minutos"

CO2, RENOVABLE, NO_RENOVABLE, CARBON = 10355, 10351, 10352, 547
# id → (nombre, magnitud), tal como los publica ESIOS (catálogo y respuestas del 9 dic 2026)
INDICADORES = {
    CO2: ("CO2 Asociado Generación T.Real", "tCO2/MW"),
    RENOVABLE: ("Generación T.Real renovable (Península)", "Potencia"),
    NO_RENOVABLE: ("Generación T.Real no renovable (Península)", "Potencia"),
    CARBON: ("Generación T.Real carbón", "Potencia"),
}


class ErrorDeEsios(DatosInvalidos):
    """Problema con los datos de ESIOS."""


class RespuestaEsiosInvalida(ErrorDeEsios):
    """La respuesta no tiene la estructura esperada."""


class SerieEsiosIncompleta(ErrorDeEsios):
    """Faltan valores de 5 minutos: no se rellenan."""


class FaltaTokenEsios(RuntimeError):
    """No está cargado ESIOS_TOKEN."""


def obtener_token():
    """Devuelve el token de ESIOS. Nunca se imprime, se registra ni se escribe."""
    token = os.getenv("ESIOS_TOKEN", "").strip()
    if not token:
        raise FaltaTokenEsios("Falta ESIOS_TOKEN. Cargalo en el archivo de claves de la raíz del repo.")
    return token


def _medianoche_utc(dia):
    return datetime(dia.year, dia.month, dia.day, tzinfo=MADRID).astimezone(timezone.utc)


def instantes(desde, hasta):
    """Instantes UTC de 5 minutos de desde a hasta (días locales de Europe/Madrid), inclusive."""
    inicio, fin = _medianoche_utc(desde), _medianoche_utc(hasta + timedelta(days=1))
    n = int((fin - inicio) / PASO)
    return [inicio + PASO * k for k in range(n)]


def parametros(desde, hasta):
    """Rango en hora oficial peninsular: de la medianoche de desde al último segundo de hasta."""
    fin = datetime(hasta.year, hasta.month, hasta.day, 23, 59, 59, tzinfo=MADRID)
    return {"start_date": datetime(desde.year, desde.month, desde.day, tzinfo=MADRID).isoformat(),
            "end_date": fin.isoformat(), "locale": "es"}


def _fecha(valor, donde, falla):
    if not isinstance(valor, str):
        raise falla(f"{donde}: se esperaba una fecha ISO y llegó {type(valor).__name__}")
    try:
        momento = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        raise falla(f"{donde}: fecha inválida {valor[:40]!r}") from None
    if momento.tzinfo is None:
        raise falla(f"{donde}: la fecha {valor[:40]!r} no trae zona")
    return momento.astimezone(timezone.utc)


def leer_indicador(contenido, indicador, desde, hasta):
    """Lee los bytes de una respuesta de /indicators/<id> y devuelve {instante UTC: valor}, validado."""
    nombre, magnitud = INDICADORES[indicador]

    def falla(mensaje):
        return RespuestaEsiosInvalida(f"ESIOS {indicador}: {mensaje}")

    if not isinstance(contenido, bytes):
        raise falla(f"se esperaban bytes y llegó {type(contenido).__name__}")
    try:
        texto = contenido.decode("utf-8")
    except UnicodeDecodeError as error:
        raise falla(f"no es UTF-8 (byte {error.start})") from None
    if texto.lstrip().startswith("<"):
        raise falla("llegó una página HTML, no JSON")
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError as error:
        raise falla(f"no es JSON ({error.msg}, posición {error.pos})") from None
    ind = datos.get("indicator") if isinstance(datos, dict) else None
    if not isinstance(ind, dict):
        raise falla("falta el objeto indicator")
    if ind.get("id") != indicador:
        raise falla(f"indicator.id: se esperaba {indicador} y llegó {ind.get('id')!r}")
    if ind.get("name") != nombre:
        raise falla(f"indicator.name: se esperaba {nombre!r} y llegó {ind.get('name')!r}")
    for campo, esperado in (("magnitud", magnitud), ("tiempo", TIEMPO)):
        lista = ind.get(campo)
        if not (isinstance(lista, list) and len(lista) == 1 and isinstance(lista[0], dict)
                and lista[0].get("name") == esperado):
            raise falla(f"indicator.{campo}: se esperaba [{esperado!r}] y llegó {str(lista)[:80]}")
    geos = ind.get("geos")
    if not (isinstance(geos, list) and len(geos) == 1 and isinstance(geos[0], dict)
            and geos[0].get("geo_id") == GEO_ID and geos[0].get("geo_name") == GEO_NOMBRE):
        raise falla(f"indicator.geos: se esperaba solo {GEO_ID} {GEO_NOMBRE!r} y llegó {str(geos)[:80]}")
    valores = ind.get("values")
    if not isinstance(valores, list):
        raise falla("indicator.values no es una lista")

    esperados = instantes(desde, hasta)
    validos = set(esperados)
    serie = {}
    for k, v in enumerate(valores):
        donde = f"indicator.values[{k}]"
        if not isinstance(v, dict):
            raise falla(f"{donde}: no es un objeto")
        for clave in ("value", "datetime", "datetime_utc", "geo_id"):
            if clave not in v:
                raise falla(f"{donde}: falta {clave}")
        if v["geo_id"] != GEO_ID:
            raise falla(f"{donde}.geo_id: se esperaba {GEO_ID} y llegó {v['geo_id']!r}")
        valor = v["value"]
        if not es_numero(valor) or not math.isfinite(valor) or valor < 0:
            raise falla(f"{donde}.value: se esperaba un número ≥ 0 y llegó {valor!r}")
        utc = _fecha(v["datetime_utc"], f"{donde}.datetime_utc", falla)
        if _fecha(v["datetime"], f"{donde}.datetime", falla) != utc:
            raise falla(f"{donde}: datetime y datetime_utc no son el mismo instante")
        if utc not in validos:
            raise falla(f"{donde}: el instante {utc.isoformat()} no es de 5 minutos dentro del rango pedido")
        if utc in serie:
            raise falla(f"{donde}: el instante {utc.isoformat()} está repetido")
        serie[utc] = float(valor)
    faltan = [t for t in esperados if t not in serie]
    if faltan:
        raise SerieEsiosIncompleta(
            f"ESIOS {indicador}: faltan {len(faltan)} de {len(esperados)} valores de 5 minutos, el primero "
            f"{faltan[0].astimezone(MADRID).isoformat()}; no se rellenan")
    return serie


def bajar_indicador(corrida, indicador, desde, hasta, token):
    """Baja y valida un indicador. Devuelve (serie, bytes originales, huella)."""
    paso = f"esios_{indicador}_{desde:%Y%m%d}_{hasta:%Y%m%d}"
    descarga = descargar(corrida, paso, URL.format(id=indicador), params=parametros(desde, hasta),
                         encabezados={"Accept": ACEPTA, "Content-Type": "application/json", "x-api-key": token},
                         formato="bytes")
    serie = validar(corrida, indicador, descarga.contenido, desde, hasta, paso)
    return serie, descarga.contenido, descarga.huella


def validar(corrida, indicador, contenido, desde, hasta, paso):
    """Valida un original (bajado o reutilizado) y registra el paso."""
    try:
        serie = leer_indicador(contenido, indicador, desde, hasta)
    except ErrorDeEsios as error:
        corrida.registrar(f"validar_{paso}", "fallido", salida={"error": str(error)})
        raise
    valores = list(serie.values())
    corrida.registrar(f"validar_{paso}", "hecho", salida={
        "valores": len(valores), "min": min(valores), "max": max(valores)})
    return serie


@dataclass(frozen=True)
class IntensidadCuarto:
    inicio: datetime        # con zona Europe/Madrid
    minutos: int            # 15
    kg_co2_mwh: float
    mwh_generacion: float
    muestras: int           # 3


def intensidad_cuartos(co2, renovable, no_renovable):
    """Intensidad de cada cuarto: valores de 10355 ponderados por la generación 10351 + 10352, en kg/MWh."""
    if not (set(co2) == set(renovable) == set(no_renovable)):
        raise SerieEsiosIncompleta("ESIOS: las tres series no tienen los mismos instantes; no se completan")
    cuartos = []
    orden = sorted(co2)
    if len(orden) % 3:
        raise SerieEsiosIncompleta("ESIOS: la serie no se divide en cuartos de hora completos")
    for k in range(0, len(orden), 3):
        grupo = orden[k:k + 3]
        if grupo[0].minute % 15 or grupo[-1] - grupo[0] != 2 * PASO:
            raise SerieEsiosIncompleta(f"ESIOS: el cuarto de {grupo[0].isoformat()} no tiene sus tres valores")
        gen = [renovable[t] + no_renovable[t] for t in grupo]
        total = sum(gen)
        if total <= 0:
            raise RespuestaEsiosInvalida(f"ESIOS: generación cero en el cuarto de "
                                         f"{grupo[0].astimezone(MADRID).isoformat()}")
        kg = sum(co2[t] * g for t, g in zip(grupo, gen)) / total * 1000
        cuartos.append(IntensidadCuarto(grupo[0].astimezone(MADRID), 15, kg, total * PASO.seconds / 3600, 3))
    return cuartos


def intensidad_dia(cuartos):
    """Día local → intensidad media del día ponderada por la generación, en kg CO₂/MWh."""
    acumulado = {}
    for c in cuartos:
        kg_mwh, mwh = acumulado.get(c.inicio.date(), (0.0, 0.0))
        acumulado[c.inicio.date()] = (kg_mwh + c.kg_co2_mwh * c.mwh_generacion, mwh + c.mwh_generacion)
    return {d: (k / m, m) for d, (k, m) in acumulado.items()}
