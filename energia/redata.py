# Lector de REData (apidatos.ree.es, Red Eléctrica): emisiones y generación diarias de la península,
# para contrastar la intensidad de ESIOS y para el control del carbón. REData no da resolución horaria
# para la península en estos widgets (HTTP 400, verificado el 9 dic 2026). Ver docs/energia/emisiones.md.
# Ante cualquier cosa inesperada frena con un error: nunca rellena ni interpola.
import json
import math
from datetime import datetime, timedelta, timezone

from core.descarga import descargar
from energia.campos import DatosInvalidos, es_numero
from energia.esios import MADRID

URL = "https://apidatos.ree.es/es/datos/{widget}"
EMISIONES = "generacion/no-renovables-detalle-emisiones-CO2"
GENERACION = "generacion/estructura-generacion"
WIDGETS = {"emisiones": EMISIONES, "generacion": GENERACION}
TOTAL_T, FACTOR = "Total tCO2 eq.", "tCO2 eq./MWh"
GEN_TOTAL = "Generación total"
CARBON = "Carbón"
OBLIGATORIAS = {"emisiones": (TOTAL_T, FACTOR), "generacion": (GEN_TOTAL,)}
TOL = 1e-6


class ErrorDeRedata(DatosInvalidos):
    """Problema con los datos de REData."""


class RespuestaRedataInvalida(ErrorDeRedata):
    """La respuesta no tiene la estructura esperada."""


class SerieRedataIncompleta(ErrorDeRedata):
    """A una serie obligatoria le faltan días: no se rellenan."""


class SerieRedataIncoherente(ErrorDeRedata):
    """Los totales no cierran con sus partes."""


def parametros(desde, hasta):
    return {"start_date": f"{desde.isoformat()}T00:00", "end_date": f"{hasta.isoformat()}T23:59",
            "time_trunc": "day", "geo_trunc": "electric_system", "geo_limit": "peninsular", "geo_ids": "8741"}


def _dias(desde, hasta):
    return [desde + timedelta(days=k) for k in range((hasta - desde).days + 1)]


def leer_widget(contenido, clave, desde, hasta):
    """Lee los bytes de un widget diario. Devuelve ({título: {día: valor}}, last-update)."""
    def falla(mensaje):
        return RespuestaRedataInvalida(f"REData {clave}: {mensaje}")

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
    if not isinstance(datos, dict) or "errors" in datos:
        raise falla(f"llegó un error o un objeto inesperado: {texto[:120]!r}")
    atributos = (datos.get("data") or {}).get("attributes") if isinstance(datos.get("data"), dict) else None
    if not isinstance(atributos, dict) or not isinstance(atributos.get("last-update"), str):
        raise falla("falta data.attributes.last-update")
    try:
        actualizado = datetime.fromisoformat(atributos["last-update"])
    except ValueError:
        raise falla(f"data.attributes.last-update inválida: {atributos['last-update'][:40]!r}") from None
    if actualizado.tzinfo is None:
        raise falla("data.attributes.last-update no trae zona")
    incluidos = datos.get("included")
    if not isinstance(incluidos, list) or not incluidos:
        raise falla("falta included")
    dias = set(_dias(desde, hasta))
    series = {}
    for k, item in enumerate(incluidos):
        donde = f"included[{k}]"
        a = item.get("attributes") if isinstance(item, dict) else None
        if not isinstance(a, dict) or not isinstance(a.get("title"), str) or not isinstance(a.get("values"), list):
            raise falla(f"{donde}: faltan attributes.title o attributes.values")
        titulo = a["title"]
        if titulo in series:
            raise falla(f"{donde}: la serie {titulo!r} está repetida")
        serie = {}
        for j, v in enumerate(a["values"]):
            lugar = f"{donde}.values[{j}]"
            if not isinstance(v, dict) or "value" not in v or not isinstance(v.get("datetime"), str):
                raise falla(f"{lugar}: faltan value o datetime")
            valor = v["value"]
            if not es_numero(valor) or not math.isfinite(valor):
                raise falla(f"{lugar}.value: se esperaba un número y llegó {valor!r}")
            try:
                momento = datetime.fromisoformat(v["datetime"])
            except ValueError:
                raise falla(f"{lugar}.datetime inválida: {v['datetime'][:40]!r}") from None
            if momento.tzinfo is None:
                raise falla(f"{lugar}.datetime no trae zona")
            local = momento.astimezone(MADRID)
            if (local.hour, local.minute, local.second) != (0, 0, 0) or local.date() not in dias:
                raise falla(f"{lugar}.datetime {v['datetime'][:40]!r} no es la medianoche de un día pedido")
            if local.date() in serie:
                raise falla(f"{lugar}: el día {local.date()} está repetido en {titulo!r}")
            serie[local.date()] = float(valor)
        series[titulo] = serie
    for titulo in OBLIGATORIAS[clave]:
        if titulo not in series:
            raise falla(f"falta la serie {titulo!r}")
        faltan = sorted(dias - set(series[titulo]))
        if faltan:
            raise SerieRedataIncompleta(f"REData {clave}: a {titulo!r} le faltan los días "
                                        f"{[d.isoformat() for d in faltan]}; no se rellenan")
    return series, actualizado.astimezone(timezone.utc).astimezone(MADRID).isoformat()


def _cerca(a, b):
    return abs(a - b) <= TOL * max(abs(a), abs(b), 1.0)


def coherencia(emisiones, generacion, desde, hasta):
    """Verifica los totales de REData. Devuelve, por día, (t CO₂, kg/MWh, MWh generados)."""
    salida = {}
    partes = [t for t in emisiones if t not in (TOTAL_T, FACTOR)]
    for dia in _dias(desde, hasta):
        total = emisiones[TOTAL_T][dia]
        suma = sum(emisiones[t].get(dia, 0.0) for t in partes)
        if not _cerca(total, suma):
            raise SerieRedataIncoherente(f"REData {dia}: el total de emisiones ({total}) no es la suma de sus "
                                         f"series ({suma})")
        gen = generacion[GEN_TOTAL][dia]
        if not _cerca(emisiones[FACTOR][dia] * gen, total):
            raise SerieRedataIncoherente(f"REData {dia}: tCO2 eq./MWh × generación total no da el total de "
                                         "emisiones")
        salida[dia] = (total, emisiones[FACTOR][dia] * 1000, gen)
    return salida


def carbon(emisiones, generacion):
    """Generación diaria de carbón de REData y los días con generación de carbón sin emisiones de carbón."""
    gen = generacion.get(CARBON, {})
    emi = emisiones.get(CARBON, {})
    sin_emisiones = sorted(d for d, v in gen.items() if v > 0 and d not in emi)
    return gen, sin_emisiones


def bajar_widget(corrida, clave, desde, hasta):
    """Baja y valida un widget. Devuelve (series, last-update, bytes originales, huella)."""
    paso = f"redata_{clave}_{desde:%Y%m%d}_{hasta:%Y%m%d}"
    descarga = descargar(corrida, paso, URL.format(widget=WIDGETS[clave]), params=parametros(desde, hasta),
                         formato="bytes")
    series, actualizado = validar(corrida, clave, descarga.contenido, desde, hasta, paso)
    return series, actualizado, descarga.contenido, descarga.huella


def validar(corrida, clave, contenido, desde, hasta, paso):
    try:
        series, actualizado = leer_widget(contenido, clave, desde, hasta)
    except ErrorDeRedata as error:
        corrida.registrar(f"validar_{paso}", "fallido", salida={"error": str(error)})
        raise
    corrida.registrar(f"validar_{paso}", "hecho", salida={"series": len(series), "last_update": actualizado})
    return series, actualizado
