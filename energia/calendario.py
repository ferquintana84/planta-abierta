# Calendario de producción y festivos: de qué días y horas se produce en cada escenario.
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from energia import yaml_estricto
from energia.campos import (
    DatosInvalidos, PlantaInvalida, claves, diccionario, fecha, hora, notas, numero, texto,
)

RAIZ = Path(__file__).resolve().parent.parent
DIAS = ("lun", "mar", "mie", "jue", "vie", "sab", "dom")


@dataclass(frozen=True)
class Turno:
    inicio_h: float
    fin_h: float


@dataclass(frozen=True)
class Escenario:
    nombre: str
    dias: frozenset[int]            # 0 = lunes … 6 = domingo
    turnos: tuple[Turno, ...]       # ordenados por inicio


@dataclass(frozen=True)
class Calendario:
    anio: int
    zona: ZoneInfo
    festivos_produccion: str        # referencia "archivo#lista"
    escenario_base: str
    escenarios: dict[str, Escenario]
    supuestos: tuple[str, ...]


@dataclass(frozen=True)
class Festivos:
    anio: int
    fuente: dict
    listas: dict[str, frozenset[date]]
    pendientes: tuple[str, ...]


@dataclass(frozen=True)
class Horas:
    dias_produccion: int
    horas_produccion: float
    horas_anio: float
    horas_fuera: float              # horas_anio − horas_produccion
    horas_fuera_nocturnas: float    # del fin del último turno al comienzo del primero


def zona(valor, donde, error=PlantaInvalida):
    if not isinstance(valor, str):
        raise error(f"{donde}: la zona horaria tiene que ser un texto y llegó {valor!r}")
    try:
        return ZoneInfo(valor)
    except (ZoneInfoNotFoundError, ValueError):
        raise error(f"{donde}: {valor!r} no es una zona horaria conocida") from None


def _escenario(nombre, datos, donde):
    claves(datos, donde, ("dias", "turnos"))
    dias = datos["dias"]
    if not isinstance(dias, list) or not dias:
        raise PlantaInvalida(f"{donde}.dias: se esperaba una lista no vacía de {list(DIAS)}")
    for dia in dias:
        if dia not in DIAS:
            raise PlantaInvalida(f"{donde}.dias: {dia!r} no es uno de {list(DIAS)}")
    if len(set(dias)) != len(dias):
        raise PlantaInvalida(f"{donde}.dias: hay días repetidos")
    turnos = datos["turnos"]
    if not isinstance(turnos, list) or not turnos:
        raise PlantaInvalida(f"{donde}.turnos: se esperaba una lista no vacía")
    leidos = []
    for i, turno in enumerate(turnos):
        lugar = f"{donde}.turnos[{i}]"
        claves(turno, lugar, ("inicio", "fin"))
        inicio = hora(turno["inicio"], f"{lugar}.inicio")
        fin = hora(turno["fin"], f"{lugar}.fin")
        if not inicio < fin:
            raise PlantaInvalida(f"{lugar}: el inicio tiene que ser anterior al fin")
        leidos.append(Turno(inicio, fin))
    leidos.sort(key=lambda t: t.inicio_h)
    for anterior, siguiente in zip(leidos, leidos[1:]):
        if siguiente.inicio_h < anterior.fin_h:
            raise PlantaInvalida(f"{donde}.turnos: hay turnos que se solapan")
    return Escenario(nombre, frozenset(DIAS.index(d) for d in dias), tuple(leidos))


def validar_calendario(datos, archivo):
    donde = archivo
    claves(datos, donde, ("version", "anio", "zona", "festivos_produccion",
                          "escenario_base", "escenarios"), ("supuesto",))
    numero(datos, "version", donde, minimo=1, entero=True)
    anio = numero(datos, "anio", donde, minimo=2000, maximo=2100, entero=True)
    referencia = texto(datos, "festivos_produccion", donde)
    escenarios_datos = diccionario(datos["escenarios"], f"{donde}.escenarios")
    if not escenarios_datos:
        raise PlantaInvalida(f"{donde}.escenarios: no hay ningún escenario")
    escenarios = {
        nombre: _escenario(nombre, valor, f"{donde}.escenarios.{nombre}")
        for nombre, valor in escenarios_datos.items()
    }
    base = texto(datos, "escenario_base", donde)
    if base not in escenarios:
        raise PlantaInvalida(f"{donde}.escenario_base: {base!r} no es un escenario declarado")
    # En el calendario, los supuestos nombran decisiones, no campos: no se exige que existan
    supuesto = notas(datos, "supuesto", donde) if "supuesto" in datos else {}
    return Calendario(
        anio=anio,
        zona=zona(datos["zona"], f"{donde}.zona"),
        festivos_produccion=referencia,
        escenario_base=base,
        escenarios=escenarios,
        supuestos=tuple(f"calendario.{c}" for c in supuesto),
    )


def _lista_festivos(datos, donde, anio, error):
    claves(datos, donde, ("criterio", "fechas"), ("notas",), error=error)
    texto(datos, "criterio", donde, error=error)
    fechas = datos["fechas"]
    if not isinstance(fechas, list):
        raise error(f"{donde}.fechas: se esperaba una lista de fechas")
    dias = [fecha(f, f"{donde}.fechas[{i}]", anio, error) for i, f in enumerate(fechas)]
    if len(set(dias)) != len(dias):
        raise error(f"{donde}.fechas: hay fechas repetidas")
    return frozenset(dias)


def validar_festivos(datos, archivo, error=PlantaInvalida):
    donde = archivo
    claves(datos, donde, ("version", "anio", "fuente", "periodos_tarifarios", "produccion"),
           error=error)
    numero(datos, "version", donde, minimo=1, entero=True, error=error)
    anio = numero(datos, "anio", donde, minimo=2000, maximo=2100, entero=True, error=error)
    fuente = datos["fuente"]
    claves(fuente, f"{donde}.fuente", ("documento", "boe", "id", "estado"), error=error)
    for clave in ("documento", "boe", "id", "estado"):
        texto(fuente, clave, f"{donde}.fuente", error=error)
    pendientes = ("festivos.fuente",) if fuente["estado"].startswith("pendiente") else ()
    listas = {
        nombre: _lista_festivos(datos[nombre], f"{donde}.{nombre}", anio, error)
        for nombre in ("periodos_tarifarios", "produccion")
    }
    return Festivos(anio=anio, fuente=dict(fuente), listas=listas, pendientes=pendientes)


def cargar_festivos(referencia, raiz=RAIZ, error=PlantaInvalida):
    """Resuelve "archivo#lista" contra la raíz del repo y devuelve (Festivos, fechas de la lista)."""
    if not isinstance(referencia, str) or referencia.count("#") != 1:
        raise error(f"referencia de festivos {referencia!r}: se esperaba 'archivo#lista'")
    archivo, lista = referencia.split("#")
    ruta = Path(raiz) / archivo
    try:
        festivos = validar_festivos(yaml_estricto.leer(ruta), archivo, error)
    except DatosInvalidos as problema:
        if isinstance(problema, error):
            raise
        raise error(str(problema)) from None
    if lista not in festivos.listas:
        raise error(f"referencia de festivos {referencia!r}: {lista!r} no es una lista de {archivo}")
    return festivos, festivos.listas[lista]


def horas_escenario(calendario, escenario, festivos):
    """Días y horas de producción del año en un escenario; los festivos solo cuentan en días del escenario."""
    if escenario not in calendario.escenarios:
        raise PlantaInvalida(f"escenario {escenario!r} no está en el calendario")
    esc = calendario.escenarios[escenario]
    dia = date(calendario.anio, 1, 1)
    fin = date(calendario.anio + 1, 1, 1)
    dias = 0
    while dia < fin:
        if dia.weekday() in esc.dias and dia not in festivos:
            dias += 1
        dia += timedelta(days=1)
    horas_dia = sum(t.fin_h - t.inicio_h for t in esc.turnos)
    horas_anio = (fin - date(calendario.anio, 1, 1)).days * 24
    produccion = dias * horas_dia
    nocturnas = (24 - esc.turnos[-1].fin_h) + esc.turnos[0].inicio_h
    return Horas(
        dias_produccion=dias,
        horas_produccion=produccion,
        horas_anio=horas_anio,
        horas_fuera=horas_anio - produccion,
        horas_fuera_nocturnas=nocturnas,
    )


def es_produccion(momento, calendario, escenario, festivos):
    """Si en ese instante se produce, según la hora local del calendario."""
    if not isinstance(momento, datetime) or momento.tzinfo is None:
        raise ValueError("momento tiene que ser un datetime con zona horaria")
    esc = calendario.escenarios[escenario]
    local = momento.astimezone(calendario.zona)
    if local.weekday() not in esc.dias or local.date() in festivos:
        return False
    h = local.hour + local.minute / 60 + local.second / 3600
    return any(t.inicio_h <= h < t.fin_h for t in esc.turnos)
