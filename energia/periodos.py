# Periodos tarifarios (Circular 3/2020, seis periodos) y precios regulados por periodo.
# Los meses, franjas, festivos y precios salen de regulados/; acá solo están las reglas.
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from energia import yaml_estricto
from energia.calendario import RAIZ, cargar_festivos, zona
from energia.campos import (
    DatosInvalidos, PeriodosInvalidos, claves, diccionario, numero, texto,
)

PERIODOS = ("P1", "P2", "P3", "P4", "P5", "P6")


@dataclass(frozen=True)
class CalendarioPeriodos:
    zona: object
    temporada_por_mes: dict[int, str]
    franjas: dict[str, tuple[tuple[float, float, str], ...]]
    no_laborable: str
    festivos: frozenset
    fuente: dict
    pendientes: tuple[str, ...]


@dataclass(frozen=True)
class Precios:
    anio: int
    concepto: str
    tarifa: str | None
    unidad: str
    valores: dict[str, float]
    fuente: dict


def _leer(ruta):
    try:
        return yaml_estricto.leer(ruta)
    except DatosInvalidos as problema:
        if isinstance(problema, PeriodosInvalidos):
            raise
        raise PeriodosInvalidos(str(problema)) from None


def _franjas(lista, donde):
    if not isinstance(lista, list) or not lista:
        raise PeriodosInvalidos(f"{donde}: se esperaba una lista de franjas")
    leidas = []
    for i, franja in enumerate(lista):
        lugar = f"{donde}[{i}]"
        claves(franja, lugar, ("inicio", "fin", "periodo"), error=PeriodosInvalidos)
        inicio = numero(franja, "inicio", lugar, minimo=0, maximo=24, error=PeriodosInvalidos)
        fin = numero(franja, "fin", lugar, minimo=0, maximo=24, error=PeriodosInvalidos)
        periodo = texto(franja, "periodo", lugar, set(PERIODOS), error=PeriodosInvalidos)
        if not inicio < fin:
            raise PeriodosInvalidos(f"{lugar}: el inicio tiene que ser anterior al fin")
        leidas.append((inicio, fin, periodo))
    leidas.sort()
    cursor = 0
    for inicio, fin, _ in leidas:
        if inicio != cursor:
            tipo = "un hueco" if inicio > cursor else "un solape"
            raise PeriodosInvalidos(f"{donde}: hay {tipo} en la hora {min(inicio, cursor):g}")
        cursor = fin
    if cursor != 24:
        raise PeriodosInvalidos(f"{donde}: las franjas no llegan a las 24 h")
    return tuple(leidas)


def cargar_periodos(ruta, raiz=RAIZ):
    ruta = Path(ruta)
    datos = _leer(ruta)
    donde = ruta.name
    claves(datos, donde, ("version", "fuente", "zona", "festivos", "temporadas", "laborable",
                          "no_laborable"), error=PeriodosInvalidos)
    numero(datos, "version", donde, minimo=1, entero=True, error=PeriodosInvalidos)
    fuente = datos["fuente"]
    claves(fuente, f"{donde}.fuente", ("documento",), ("ambito", "periodos"),
           error=PeriodosInvalidos)
    texto(fuente, "documento", f"{donde}.fuente", error=PeriodosInvalidos)

    temporadas = diccionario(datos["temporadas"], f"{donde}.temporadas", PeriodosInvalidos)
    por_mes = {}
    for temporada, meses in temporadas.items():
        if not isinstance(meses, list):
            raise PeriodosInvalidos(f"{donde}.temporadas.{temporada}: se esperaba una lista de meses")
        for mes in meses:
            if isinstance(mes, bool) or not isinstance(mes, int) or not 1 <= mes <= 12:
                raise PeriodosInvalidos(f"{donde}.temporadas.{temporada}: {mes!r} no es un mes 1..12")
            if mes in por_mes:
                raise PeriodosInvalidos(
                    f"{donde}.temporadas: el mes {mes} está en {por_mes[mes]} y en {temporada}"
                )
            por_mes[mes] = temporada
    faltan = sorted(set(range(1, 13)) - set(por_mes))
    if faltan:
        raise PeriodosInvalidos(f"{donde}.temporadas: faltan los meses {faltan}")

    laborable = diccionario(datos["laborable"], f"{donde}.laborable", PeriodosInvalidos)
    if set(laborable) != set(temporadas):
        raise PeriodosInvalidos(
            f"{donde}.laborable: tiene que tener las mismas temporadas que temporadas "
            f"({sorted(temporadas)})"
        )
    franjas = {t: _franjas(laborable[t], f"{donde}.laborable.{t}") for t in laborable}
    no_laborable = texto(datos, "no_laborable", donde, set(PERIODOS), error=PeriodosInvalidos)
    festivos, fechas = cargar_festivos(datos["festivos"], raiz, PeriodosInvalidos)
    return CalendarioPeriodos(
        zona=zona(datos["zona"], f"{donde}.zona", PeriodosInvalidos),
        temporada_por_mes=por_mes,
        franjas=franjas,
        no_laborable=no_laborable,
        festivos=fechas,
        fuente=dict(fuente),
        pendientes=festivos.pendientes,
    )


def cargar_precios(ruta):
    ruta = Path(ruta)
    datos = _leer(ruta)
    donde = ruta.name
    claves(datos, donde, ("version", "anio", "concepto", "unidad", "fuente", "valores"),
           ("tarifa",), error=PeriodosInvalidos)
    numero(datos, "version", donde, minimo=1, entero=True, error=PeriodosInvalidos)
    anio = numero(datos, "anio", donde, minimo=2000, maximo=2100, entero=True,
                  error=PeriodosInvalidos)
    concepto = texto(datos, "concepto", donde, {"peaje_energia", "cargo_energia"},
                     error=PeriodosInvalidos)
    tarifa = texto(datos, "tarifa", donde, {"6.1TD"}, error=PeriodosInvalidos) \
        if "tarifa" in datos else None
    unidad = texto(datos, "unidad", donde, {"EUR/kWh"}, error=PeriodosInvalidos)
    fuente = datos["fuente"]
    claves(fuente, f"{donde}.fuente", ("documento", "verificado"), error=PeriodosInvalidos)
    texto(fuente, "documento", f"{donde}.fuente", error=PeriodosInvalidos)
    texto(fuente, "verificado", f"{donde}.fuente", error=PeriodosInvalidos)
    valores = datos["valores"]
    claves(valores, f"{donde}.valores", PERIODOS, error=PeriodosInvalidos)
    for p in PERIODOS:
        numero(valores, p, f"{donde}.valores", minimo=0, error=PeriodosInvalidos)
    return Precios(anio, concepto, tarifa, unidad, dict(valores), dict(fuente))


def periodo(momento, cal):
    """Periodo tarifario (P1..P6) de un instante, según la hora oficial local."""
    if not isinstance(momento, datetime) or momento.tzinfo is None:
        raise ValueError("momento tiene que ser un datetime con zona horaria")
    local = momento.astimezone(cal.zona)
    if local.weekday() >= 5 or local.date() in cal.festivos:
        return cal.no_laborable
    h = local.hour + local.minute / 60 + local.second / 3600
    for inicio, fin, p in cal.franjas[cal.temporada_por_mes[local.month]]:
        if inicio <= h < fin:
            return p
    raise PeriodosInvalidos(f"la hora {h:g} no cae en ninguna franja")  # las franjas cubren 0–24
