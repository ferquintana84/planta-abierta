# Lector mínimo de precios marginales del mercado diario de OMIE, zona España, en cuartos de hora.
# Formato, evidencia y condiciones de uso en docs/energia/omie.md.
# Ante cualquier cosa inesperada frena con un error: nunca interpreta un fichero raro como precio.
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from core.descarga import descargar
from energia.campos import DatosInvalidos

URL_DESCARGA = "https://www.omie.es/es/file-download"
URL_LISTADO = "https://www.omie.es/es/file-access-list"
PARAMS_LISTADO = {
    "parents": "/Mercado Diario/1. Precios",
    "dir": "Precios horarios del mercado diario en España",
    "realdir": "marginalpdbc",
}
MADRID = ZoneInfo("Europe/Madrid")
MINUTOS = 15
ENCABEZADO = "MARGINALPDBC;"
CIERRE = "*"
# año;mes;día;periodo;precio Portugal;precio España;  (columna 6 = España, ver docs/energia/omie.md)
LINEA = re.compile(r"^(\d{4});(\d{2});(\d{2});(\d{1,3});(-?\d+(?:\.\d+)?);(-?\d+(?:\.\d+)?);$")
ENLACE = re.compile(r"filename=marginalpdbc_(\d{8})\.(\d+)\b")


class ErrorDeOmie(DatosInvalidos):
    """Problema con los datos de OMIE."""


class FicheroOmieInvalido(ErrorDeOmie):
    """El fichero no tiene la estructura esperada."""


class ListadoOmieInvalido(ErrorDeOmie):
    """El listado no trae ningún fichero reconocible."""


class DiaNoPublicado(ErrorDeOmie):
    """El día no figura en el listado de OMIE; no se rellena con otro día."""


@dataclass(frozen=True)
class PrecioCuarto:
    inicio: datetime        # con zona Europe/Madrid
    minutos: int            # 15
    eur_mwh: float          # España; los negativos son válidos
    periodo: int            # 1..N, como figura en el fichero


def nombre_fichero(dia, version):
    return f"marginalpdbc_{dia:%Y%m%d}.{version}"


def _medianoche_utc(dia):
    return datetime(dia.year, dia.month, dia.day, tzinfo=MADRID).astimezone(timezone.utc)


def periodos_esperados(dia):
    """Cuartos de hora del día en Europe/Madrid: 96, o 92 y 100 los días de cambio de hora."""
    duracion = _medianoche_utc(dia + timedelta(days=1)) - _medianoche_utc(dia)
    return int(duracion.total_seconds()) // (MINUTOS * 60)


def leer_marginalpdbc(contenido, dia):
    """Lee los bytes de un marginalpdbc y devuelve los precios de España del día, validados."""
    def falla(mensaje):
        return FicheroOmieInvalido(f"marginalpdbc del {dia.isoformat()}: {mensaje}")

    if not isinstance(contenido, bytes):
        raise falla(f"se esperaban bytes y llegó {type(contenido).__name__}")
    try:
        texto = contenido.decode("ascii")
    except UnicodeDecodeError as error:
        raise falla(f"no es ASCII (byte {error.start})") from None
    if texto.startswith("<") or "<html" in texto[:500].lower():
        raise falla("llegó una página HTML, no un fichero de precios")
    lineas = texto.replace("\r\n", "\n").split("\n")
    if "\r" in texto.replace("\r\n", ""):
        raise falla("tiene retornos de carro sueltos")
    # Un solo salto de línea al final: después del cierre no puede haber nada
    if lineas and lineas[-1] == "":
        lineas.pop()
    if not lineas or lineas[0] != ENCABEZADO:
        primera = lineas[0] if lineas else ""
        raise falla(f"línea 1: se esperaba {ENCABEZADO!r} y llegó {primera[:40]!r}")
    if len(lineas) < 2 or lineas[-1] != CIERRE:
        raise falla(f"la última línea tiene que ser {CIERRE!r}")

    esperados = periodos_esperados(dia)
    datos = lineas[1:-1]
    if len(datos) != esperados:
        raise falla(f"trae {len(datos)} periodos y el día tiene {esperados} cuartos de hora")

    base = _medianoche_utc(dia)
    precios = []
    for numero, linea in enumerate(datos, start=2):
        encontrada = LINEA.match(linea)
        if not encontrada:
            raise falla(f"línea {numero}: estructura inesperada {linea[:60]!r}")
        anio, mes, dia_linea, periodo, _portugal, espana = encontrada.groups()
        if (int(anio), int(mes), int(dia_linea)) != (dia.year, dia.month, dia.day):
            raise falla(f"línea {numero}: es del {anio}-{mes}-{dia_linea}, no del día pedido")
        periodo = int(periodo)
        if periodo != numero - 1:
            raise falla(f"línea {numero}: se esperaba el periodo {numero - 1} y llegó el {periodo}")
        inicio = (base + timedelta(minutes=MINUTOS * (periodo - 1))).astimezone(MADRID)
        precios.append(PrecioCuarto(inicio, MINUTOS, float(espana), periodo))
    return precios


def versiones_en_listado(html):
    """Día → versión más alta, según los enlaces del listado de OMIE."""
    if not isinstance(html, str):
        raise ListadoOmieInvalido("el listado tiene que ser texto")
    versiones = {}
    for fecha, version in ENLACE.findall(html):
        try:
            dia = datetime.strptime(fecha, "%Y%m%d").date()
        except ValueError:
            raise ListadoOmieInvalido(f"el listado trae una fecha inválida: {fecha}") from None
        versiones[dia] = max(versiones.get(dia, 0), int(version))
    if not versiones:
        raise ListadoOmieInvalido(
            "el listado de OMIE no trae ningún fichero marginalpdbc reconocible; puede haber cambiado la página"
        )
    return versiones


def versiones_publicadas(corrida):
    """Baja el listado una vez (un paso "omie_listado") y devuelve día → versión."""
    listado = descargar(corrida, "omie_listado", URL_LISTADO, params=PARAMS_LISTADO, formato="texto")
    return versiones_en_listado(listado.contenido)


def bajar_dia(corrida, dia, versiones):
    """Baja y valida un día. Devuelve (precios, nombre del fichero, bytes originales)."""
    if dia not in versiones:
        raise DiaNoPublicado(
            f"el {dia.isoformat()} no figura en el listado de OMIE; no se rellena con otro día"
        )
    nombre = nombre_fichero(dia, versiones[dia])
    descarga = descargar(corrida, f"omie_{dia:%Y%m%d}", URL_DESCARGA,
                         params={"parents": "marginalpdbc", "filename": nombre}, formato="bytes")
    paso = f"validar_{dia:%Y%m%d}"
    try:
        precios = leer_marginalpdbc(descarga.contenido, dia)
    except FicheroOmieInvalido as error:
        corrida.registrar(paso, "fallido", salida={"fichero": nombre, "error": str(error)})
        raise
    valores = [p.eur_mwh for p in precios]
    corrida.registrar(paso, "hecho", salida={
        "fichero": nombre, "huella": descarga.huella, "filas": len(precios),
        "min": min(valores), "max": max(valores),
        "negativos": sum(v < 0 for v in valores),
    })
    return precios, nombre, descarga.contenido


def precios_dia(corrida, dia, versiones):
    return bajar_dia(corrida, dia, versiones)[0]


def precios_rango(corrida, desde, hasta):
    """Día → precios, de desde a hasta inclusive. Baja el listado una vez; corta en el primer día que falte."""
    if hasta < desde:
        raise ValueError("hasta no puede ser anterior a desde")
    versiones = versiones_publicadas(corrida)
    resultado = {}
    dia = desde
    while dia <= hasta:
        resultado[dia] = precios_dia(corrida, dia, versiones)
        dia += timedelta(days=1)
    return resultado
