# Carga y validación de una planta: contrato, calendario y equipos, y su balance anual.
# Todo número sale de los YAML; el código solo conoce nombres de campos y reglas.
from dataclasses import dataclass
from pathlib import Path

from energia import yaml_estricto
from energia.calendario import (
    RAIZ, Calendario, cargar_festivos, horas_escenario, validar_calendario,
    validar_festivos,
)
from energia.campos import (
    DatosInvalidos, PlantaInvalida, booleano, claves, diccionario, fraccion, numero, texto,
    trazabilidad,
)

__all__ = [
    "PlantaInvalida", "RestoSobreTope", "InventarioSobreCalibracion",
    "Contrato", "Equipos", "Balance", "Planta",
    "cargar_planta", "validar_contrato", "validar_calendario", "validar_festivos",
    "validar_equipos", "balance_anual", "comprobar_balance",
    "Regla", "reglas_escenario", "energia_regla",
]

TOLERANCIA = 0.005                  # 0,5 % para cifras que se derivan de otras


class RestoSobreTope(PlantaInvalida):
    """El resto sin asignar supera el tope del contrato."""


class InventarioSobreCalibracion(PlantaInvalida):
    """El inventario declara más energía que la calibración anual."""


@dataclass(frozen=True)
class Contrato:
    version: int
    tipo: str
    tarifa: str
    tope_resto_sin_asignar: float
    supuestos: tuple[str, ...]


@dataclass(frozen=True)
class Equipos:
    calibracion: dict
    fraccion_marcha_frio: float
    perfil_resto: str
    equipos: dict[str, dict]
    supuestos: tuple[str, ...]
    pendientes: tuple[str, ...]


@dataclass(frozen=True)
class Balance:
    escenario: str
    por_equipo_kwh: dict[str, float]
    inventario_kwh: float
    calibracion_kwh: float
    resto_kwh: float
    fraccion_resto: float
    derivados: dict[str, float]


@dataclass(frozen=True)
class Planta:
    contrato: Contrato
    calendario: Calendario
    equipos: Equipos
    festivos_produccion: frozenset
    balances: dict[str, Balance]
    supuestos: tuple[str, ...]
    pendientes: tuple[str, ...]


# --- contrato ---------------------------------------------------------------

def validar_contrato(datos, archivo):
    donde = archivo
    claves(datos, donde, ("version", "tipo", "tarifa", "tope_resto_sin_asignar"),
           ("supuesto", "fuente"))
    version = numero(datos, "version", donde, minimo=1, entero=True)
    tipo = texto(datos, "tipo", donde, {"horario"})
    tarifa = texto(datos, "tarifa", donde, {"6.1TD"})
    tope = numero(datos, "tope_resto_sin_asignar", donde, minimo=0, maximo=1,
                  minimo_excluido=True)
    if tope >= 1:
        raise PlantaInvalida(f"{donde}.tope_resto_sin_asignar: tiene que ser menor que 1")
    supuestos, _ = trazabilidad({k: v for k, v in datos.items() if k != "version"},
                                donde, "contrato")
    return Contrato(version, tipo, tarifa, tope, supuestos)


# --- equipos ----------------------------------------------------------------

COMUNES = ("tipo", "se_mueve")
OPCIONALES = ("supuesto", "fuente", "pendiente", "nota")   # la trazabilidad exige lo necesario

ESQUEMAS = {
    "camara": (
        ("superficie_m2", "densidad_w_m2", "potencia_kw", "consigna_c", "limite_legal_c"),
        ("holgura_c", "horas_max_corte_h"),
    ),
    "secadero": (("cantidad", "superficie_m2", "potencia_kw"), ()),
    "proceso": (("juegos", "potencia_placa_juego_kw", "factor_uso"), ()),
    "aire": (("potencia_kw", "intensidad_kwh_t"), ()),
    "carretillas": (
        ("cantidad", "consumo_kwh_h", "horas_dia_h", "bateria", "capacidad_util_kwh",
         "cargador_kw", "rendimiento_carga"),
        (),
    ),
    "turno_reposo": (("potencia_turno_kw", "potencia_reposo_kw", "sigue_produccion"), ()),
}


def _camara(eq, donde):
    numero(eq, "superficie_m2", donde, minimo=0, minimo_excluido=True)
    numero(eq, "densidad_w_m2", donde, minimo=0, minimo_excluido=True)
    potencia = numero(eq, "potencia_kw", donde, minimo=0, minimo_excluido=True)
    calculada = eq["superficie_m2"] * eq["densidad_w_m2"] / 1000
    if abs(potencia - calculada) > TOLERANCIA * calculada:
        raise PlantaInvalida(
            f"{donde}.potencia_kw: vale {potencia} y superficie_m2 × densidad_w_m2 da {calculada:g}"
        )
    consigna = numero(eq, "consigna_c", donde)
    limite = eq["limite_legal_c"]
    if limite is None:
        if eq["se_mueve"]:
            raise PlantaInvalida(
                f"{donde}: la cámara se puede mover (se_mueve: true) y no tiene limite_legal_c"
            )
        return
    numero(eq, "limite_legal_c", donde)
    for clave in ("holgura_c", "horas_max_corte_h"):
        if clave not in eq:
            raise PlantaInvalida(f"{donde}: con limite_legal_c hace falta {clave}")
    holgura = numero(eq, "holgura_c", donde, minimo=0)
    numero(eq, "horas_max_corte_h", donde, minimo=0, minimo_excluido=True)
    t_max = limite - holgura
    if not consigna < t_max:
        raise PlantaInvalida(
            f"{donde}.consigna_c: vale {consigna} y tiene que quedar por debajo de "
            f"T_max = limite_legal_c − holgura_c = {t_max:g}"
        )


def _equipo(nombre, eq, donde):
    diccionario(eq, donde)
    if "tipo" not in eq:
        raise PlantaInvalida(f"{donde}: falta la clave tipo")
    tipo = texto(eq, "tipo", donde, set(ESQUEMAS))
    obligatorias, opcionales = ESQUEMAS[tipo]
    claves(eq, donde, COMUNES + obligatorias, OPCIONALES + opcionales)
    booleano(eq, "se_mueve", donde)
    if tipo == "camara":
        _camara(eq, donde)
    elif tipo == "secadero":
        numero(eq, "cantidad", donde, minimo=1, entero=True)
        numero(eq, "superficie_m2", donde, minimo=0, minimo_excluido=True)
        numero(eq, "potencia_kw", donde, minimo=0, minimo_excluido=True)
    elif tipo == "proceso":
        numero(eq, "juegos", donde, minimo=1, entero=True)
        numero(eq, "potencia_placa_juego_kw", donde, minimo=0, minimo_excluido=True)
        fraccion(eq, "factor_uso", donde)
    elif tipo == "aire":
        numero(eq, "potencia_kw", donde, minimo=0, minimo_excluido=True)
        numero(eq, "intensidad_kwh_t", donde, minimo=0, minimo_excluido=True)
    elif tipo == "carretillas":
        numero(eq, "cantidad", donde, minimo=1, entero=True)
        numero(eq, "consumo_kwh_h", donde, minimo=0, minimo_excluido=True)
        numero(eq, "horas_dia_h", donde, minimo=0, maximo=24, minimo_excluido=True)
        texto(eq, "bateria", donde, {"plomo"})
        numero(eq, "capacidad_util_kwh", donde, minimo=0, minimo_excluido=True)
        numero(eq, "cargador_kw", donde, minimo=0, minimo_excluido=True)
        fraccion(eq, "rendimiento_carga", donde)
    elif tipo == "turno_reposo":
        numero(eq, "potencia_turno_kw", donde, minimo=0)
        numero(eq, "potencia_reposo_kw", donde, minimo=0)
        booleano(eq, "sigue_produccion", donde)
    if "nota" in eq:
        texto(eq, "nota", donde)
    return trazabilidad(eq, donde, f"equipos.{nombre}")


def validar_equipos(datos, archivo):
    donde = archivo
    claves(datos, donde, ("version", "calibracion", "frio", "resto_sin_asignar", "equipos"))
    numero(datos, "version", donde, minimo=1, entero=True)
    supuestos, pendientes = [], []

    cal = datos["calibracion"]
    lugar = f"{donde}.calibracion"
    claves(cal, lugar, ("energia_anual_mwh", "produccion_anual_t", "intensidad_kwh_t"),
           ("supuesto", "fuente", "pendiente"))
    for clave in ("energia_anual_mwh", "produccion_anual_t", "intensidad_kwh_t"):
        numero(cal, clave, lugar, minimo=0, minimo_excluido=True)
    calculada = cal["intensidad_kwh_t"] * cal["produccion_anual_t"] / 1000
    if abs(calculada - cal["energia_anual_mwh"]) > 1e-6 * cal["energia_anual_mwh"]:
        raise PlantaInvalida(
            f"{lugar}: intensidad_kwh_t × produccion_anual_t / 1000 da {calculada:g} MWh "
            f"y energia_anual_mwh vale {cal['energia_anual_mwh']}"
        )
    s, p = trazabilidad(cal, lugar, "calibracion")
    supuestos += s
    pendientes += p

    frio = datos["frio"]
    lugar = f"{donde}.frio"
    claves(frio, lugar, ("fraccion_marcha",), ("supuesto", "fuente", "pendiente"))
    fraccion(frio, "fraccion_marcha", lugar)
    s, p = trazabilidad(frio, lugar, "frio")
    supuestos += s
    pendientes += p

    resto = datos["resto_sin_asignar"]
    claves(resto, f"{donde}.resto_sin_asignar", ("perfil",))
    perfil = texto(resto, "perfil", f"{donde}.resto_sin_asignar", {"plano"})

    equipos = diccionario(datos["equipos"], f"{donde}.equipos")
    if not equipos:
        raise PlantaInvalida(f"{donde}.equipos: no hay ningún equipo")
    for nombre, eq in equipos.items():
        s, p = _equipo(nombre, eq, f"{donde}.equipos.{nombre}")
        supuestos += s
        pendientes += p

    return Equipos(
        calibracion=dict(cal),
        fraccion_marcha_frio=frio["fraccion_marcha"],
        perfil_resto=perfil,
        equipos={n: dict(e) for n, e in equipos.items()},
        supuestos=tuple(supuestos),
        pendientes=tuple(pendientes),
    )


# --- reglas y balance -------------------------------------------------------

@dataclass(frozen=True)
class Regla:
    """Cómo consume un equipo en un escenario. La usan el balance anual y la curva de 15 minutos."""
    produccion_kw: float              # potencia media en cada hora de producción del escenario
    fuera_kw: float                   # potencia media en cada hora fuera de producción
    carga_diaria_kwh: float = 0.0     # energía de red que se repone después de cada día de producción
    carga_kw: float = 0.0             # potencia de red mientras se repone (todas las unidades)


def reglas_escenario(equipos, calendario, escenario, festivos):
    """Regla de cada equipo en un escenario; devuelve (reglas, derivados, horas del escenario).

    Frío: potencia × fracción de marcha, igual dentro y fuera de producción.
    Cargas que siguen a la producción: energía anual fijada con el escenario base,
    repartida en las horas de producción del escenario evaluado.
    Carretillas: después de cada día de producción reponen el trabajo del día / rendimiento.
    Reposo y cargas que siguen al turno: potencias del escenario evaluado.
    """
    base = horas_escenario(calendario, calendario.escenario_base, festivos)
    horas = horas_escenario(calendario, escenario, festivos)
    marcha = equipos.fraccion_marcha_frio
    produccion_t = equipos.calibracion["produccion_anual_t"]
    reglas, derivados = {}, {}

    for nombre, eq in equipos.equipos.items():
        tipo = eq["tipo"]
        if tipo == "camara":
            kw = eq["potencia_kw"] * marcha
            reglas[nombre] = Regla(kw, kw)
        elif tipo == "secadero":
            kw = eq["cantidad"] * eq["potencia_kw"] * marcha
            reglas[nombre] = Regla(kw, kw)
        elif tipo == "proceso":
            anual = eq["juegos"] * eq["potencia_placa_juego_kw"] * eq["factor_uso"] * base.horas_produccion
            reglas[nombre] = Regla(anual / horas.horas_produccion, 0.0)
            derivados[f"{nombre}.potencia_media_kw"] = anual / horas.horas_produccion
        elif tipo == "aire":
            anual = eq["intensidad_kwh_t"] * produccion_t
            factor = anual / (eq["potencia_kw"] * horas.horas_produccion)
            if not 0 < factor <= 1:
                raise PlantaInvalida(
                    f"equipos.{nombre}: el factor de carga calculado da {factor:.4f}, fuera de (0, 1]"
                )
            reglas[nombre] = Regla(anual / horas.horas_produccion, 0.0)
            derivados[f"{nombre}.factor_carga"] = factor
        elif tipo == "carretillas":
            trabajo = eq["cantidad"] * eq["consumo_kwh_h"] * eq["horas_dia_h"] * base.dias_produccion
            por_dia = trabajo / eq["cantidad"] / horas.dias_produccion
            horas_carga = por_dia / eq["rendimiento_carga"] / eq["cargador_kw"]
            if por_dia > eq["capacidad_util_kwh"]:
                raise PlantaInvalida(
                    f"equipos.{nombre}: el trabajo diario por carretilla ({por_dia:.1f} kWh) "
                    f"supera capacidad_util_kwh ({eq['capacidad_util_kwh']})"
                )
            if horas_carga > horas.horas_fuera_nocturnas:
                raise PlantaInvalida(
                    f"equipos.{nombre}: la carga lleva {horas_carga:.2f} h y entre el fin del último "
                    f"turno y el comienzo del primero hay {horas.horas_fuera_nocturnas:g} h"
                )
            reglas[nombre] = Regla(
                0.0, 0.0,
                carga_diaria_kwh=trabajo / eq["rendimiento_carga"] / horas.dias_produccion,
                carga_kw=eq["cantidad"] * eq["cargador_kw"],
            )
            derivados[f"{nombre}.trabajo_dia_carretilla_kwh"] = por_dia
            derivados[f"{nombre}.horas_carga_h"] = horas_carga
        elif tipo == "turno_reposo":
            horas_turno = base.horas_produccion if eq["sigue_produccion"] else horas.horas_produccion
            reglas[nombre] = Regla(eq["potencia_turno_kw"] * horas_turno / horas.horas_produccion,
                                   eq["potencia_reposo_kw"])
        else:                                       # validar_equipos ya lo impide
            raise PlantaInvalida(f"equipos.{nombre}: tipo {tipo!r} sin regla de energía")
    return reglas, derivados, horas


def energia_regla(regla, horas_produccion, horas_fuera, dias_produccion):
    """Energía (kWh) de una regla en un lapso dado por sus horas y días de producción."""
    return (regla.produccion_kw * horas_produccion + regla.fuera_kw * horas_fuera
            + regla.carga_diaria_kwh * dias_produccion)


def balance_anual(equipos, calendario, escenario, festivos):
    """Energía anual por equipo en un escenario, con las reglas de reglas_escenario()."""
    reglas, derivados, horas = reglas_escenario(equipos, calendario, escenario, festivos)
    energia = {
        nombre: energia_regla(regla, horas.horas_produccion, horas.horas_fuera, horas.dias_produccion)
        for nombre, regla in reglas.items()
    }
    inventario = sum(energia.values())
    calibracion = equipos.calibracion["energia_anual_mwh"] * 1000
    resto = calibracion - inventario
    derivados["dias_produccion"] = horas.dias_produccion
    derivados["horas_produccion"] = horas.horas_produccion
    return Balance(
        escenario=escenario,
        por_equipo_kwh=energia,
        inventario_kwh=inventario,
        calibracion_kwh=calibracion,
        resto_kwh=resto,
        fraccion_resto=resto / calibracion,
        derivados=derivados,
    )


def comprobar_balance(balance, contrato):
    if balance.inventario_kwh > balance.calibracion_kwh:
        raise InventarioSobreCalibracion(
            f"escenario {balance.escenario}: el inventario declara "
            f"{balance.inventario_kwh / 1000:.2f} MWh y la calibración es "
            f"{balance.calibracion_kwh / 1000:.2f} MWh"
        )
    if balance.fraccion_resto > contrato.tope_resto_sin_asignar:
        raise RestoSobreTope(
            f"escenario {balance.escenario}: el resto sin asignar es "
            f"{balance.resto_kwh / 1000:.2f} MWh ({balance.fraccion_resto:.2%}) y el tope "
            f"del contrato es {contrato.tope_resto_sin_asignar:.2%}"
        )


# --- carga ------------------------------------------------------------------

def _leer(ruta):
    try:
        return yaml_estricto.leer(ruta)
    except DatosInvalidos as problema:
        raise PlantaInvalida(str(problema)) from None


def cargar_planta(carpeta, raiz=RAIZ):
    """Carga y valida contrato.yaml, calendario.yaml y equipos.yaml de una carpeta.

    Las referencias a datos regulados ("archivo#lista") se resuelven contra raiz.
    Comprueba el balance de cada escenario y frena con un error si alguno no cierra.
    """
    carpeta = Path(carpeta)
    contrato = validar_contrato(_leer(carpeta / "contrato.yaml"), "contrato.yaml")
    calendario = validar_calendario(_leer(carpeta / "calendario.yaml"), "calendario.yaml")
    festivos, fechas = cargar_festivos(calendario.festivos_produccion, raiz)
    if festivos.anio != calendario.anio:
        raise PlantaInvalida(
            f"calendario.yaml: el año es {calendario.anio} y los festivos son de {festivos.anio}"
        )
    equipos = validar_equipos(_leer(carpeta / "equipos.yaml"), "equipos.yaml")
    balances = {}
    for escenario in calendario.escenarios:
        balance = balance_anual(equipos, calendario, escenario, fechas)
        comprobar_balance(balance, contrato)
        balances[escenario] = balance
    return Planta(
        contrato=contrato,
        calendario=calendario,
        equipos=equipos,
        festivos_produccion=fechas,
        balances=balances,
        supuestos=contrato.supuestos + calendario.supuestos + equipos.supuestos,
        pendientes=festivos.pendientes + equipos.pendientes,
    )
