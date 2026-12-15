# Errores y comprobaciones de campos comunes a los archivos de datos.
# Cada mensaje dice dónde (archivo y ruta del campo) y qué está mal.
import re
from datetime import date


class DatosInvalidos(ValueError):
    """Un archivo de datos no cumple su esquema o sus reglas."""


class PlantaInvalida(DatosInvalidos):
    """Los archivos de una planta no cumplen el contrato de entrada."""


class PeriodosInvalidos(DatosInvalidos):
    """Los datos regulados (periodos, precios) no cumplen su esquema."""


HORA = re.compile(r"^([01]\d|2[0-4]):([0-5]\d)$")


def es_numero(valor):
    # bool es subclase de int: true no es un número
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def diccionario(valor, donde, error=PlantaInvalida):
    if not isinstance(valor, dict):
        raise error(f"{donde}: se esperaba un mapa y llegó {type(valor).__name__}")
    return valor


def claves(datos, donde, obligatorias, opcionales=(), error=PlantaInvalida):
    """Exige las claves obligatorias y rechaza las desconocidas."""
    diccionario(datos, donde, error)
    faltan = [c for c in obligatorias if c not in datos]
    if faltan:
        raise error(f"{donde}: faltan claves {faltan}")
    permitidas = set(obligatorias) | set(opcionales)
    sobran = sorted(str(c) for c in datos if c not in permitidas)
    if sobran:
        raise error(f"{donde}: claves desconocidas {sobran}")


def numero(datos, clave, donde, minimo=None, maximo=None, minimo_excluido=False,
           entero=False, error=PlantaInvalida):
    valor = datos[clave]
    if not es_numero(valor):
        raise error(f"{donde}.{clave}: se esperaba un número y llegó {valor!r}")
    if entero and not isinstance(valor, int):
        raise error(f"{donde}.{clave}: se esperaba un entero y llegó {valor!r}")
    if minimo is not None:
        if minimo_excluido and not valor > minimo:
            raise error(f"{donde}.{clave}: tiene que ser mayor que {minimo} y vale {valor}")
        if not minimo_excluido and not valor >= minimo:
            raise error(f"{donde}.{clave}: tiene que ser mayor o igual a {minimo} y vale {valor}")
    if maximo is not None and not valor <= maximo:
        raise error(f"{donde}.{clave}: tiene que ser menor o igual a {maximo} y vale {valor}")
    return valor


def fraccion(datos, clave, donde, error=PlantaInvalida):
    """Número en (0, 1]."""
    return numero(datos, clave, donde, minimo=0, maximo=1, minimo_excluido=True, error=error)


def texto(datos, clave, donde, opciones=None, error=PlantaInvalida):
    valor = datos[clave]
    if not isinstance(valor, str) or not valor.strip():
        raise error(f"{donde}.{clave}: se esperaba un texto y llegó {valor!r}")
    if opciones is not None and valor not in opciones:
        raise error(f"{donde}.{clave}: {valor!r} no es uno de {sorted(opciones)}")
    return valor


def booleano(datos, clave, donde, error=PlantaInvalida):
    valor = datos[clave]
    if not isinstance(valor, bool):
        raise error(f"{donde}.{clave}: se esperaba true o false y llegó {valor!r}")
    return valor


def hora(valor, donde, error=PlantaInvalida):
    """Texto "HH:MM" entre 00:00 y 24:00; devuelve las horas como número."""
    if not isinstance(valor, str):
        raise error(
            f"{donde}: la hora tiene que ir entre comillas (\"HH:MM\") y llegó {valor!r}; "
            "sin comillas, YAML lee 14:00 como el número 840"
        )
    encontrada = HORA.match(valor)
    if not encontrada:
        raise error(f"{donde}: {valor!r} no es una hora HH:MM")
    horas, minutos = int(encontrada.group(1)), int(encontrada.group(2))
    if horas == 24 and minutos:
        raise error(f"{donde}: {valor!r} pasa de 24:00")
    return horas + minutos / 60


def fecha(valor, donde, anio=None, error=PlantaInvalida):
    """Texto ISO "AAAA-MM-DD"; si se da anio, tiene que ser de ese año."""
    if not isinstance(valor, str):
        raise error(f"{donde}: la fecha tiene que ir entre comillas (\"AAAA-MM-DD\") y llegó {valor!r}")
    try:
        dia = date.fromisoformat(valor)
    except ValueError:
        raise error(f"{donde}: {valor!r} no es una fecha AAAA-MM-DD") from None
    if anio is not None and dia.year != anio:
        raise error(f"{donde}: {valor} no es del año {anio}")
    return dia


def notas(datos, clave, donde, error=PlantaInvalida):
    """Mapa campo → texto no vacío (lo usan supuesto y fuente)."""
    valor = diccionario(datos[clave], f"{donde}.{clave}", error)
    for campo, nota in valor.items():
        if not isinstance(nota, str) or not nota.strip():
            raise error(f"{donde}.{clave}.{campo}: la nota tiene que ser un texto no vacío")
    return valor


def trazabilidad(datos, donde, prefijo, error=PlantaInvalida):
    """Regla de supuestos y fuentes de un bloque.

    Cada campo numérico está en supuesto o en fuente (o en los dos). Lo que nombran
    supuesto, fuente y pendiente tiene que existir en el bloque. Devuelve
    (supuestos, pendientes) como rutas completas.
    """
    reservadas = {"tipo", "supuesto", "fuente", "pendiente", "nota"}
    supuesto = notas(datos, "supuesto", donde, error) if "supuesto" in datos else {}
    fuente = notas(datos, "fuente", donde, error) if "fuente" in datos else {}
    pendiente = datos.get("pendiente", [])
    if not isinstance(pendiente, list) or not all(isinstance(p, str) for p in pendiente):
        raise error(f"{donde}.pendiente: se esperaba una lista de nombres de campo")
    campos = {c for c in datos if c not in reservadas}
    for nombre, lista in (("supuesto", supuesto), ("fuente", fuente), ("pendiente", pendiente)):
        for campo in lista:
            if campo not in campos:
                raise error(f"{donde}.{nombre}: {campo!r} no es un campo de este bloque")
    for campo in sorted(campos):
        if es_numero(datos[campo]) and campo not in supuesto and campo not in fuente:
            raise error(f"{donde}.{campo}: no está en supuesto ni tiene fuente")
    return (
        tuple(f"{prefijo}.{c}" for c in supuesto),
        tuple(f"{prefijo}.{c}" for c in pendiente),
    )
