# Comparación de la planta contra las huellas que dejó una línea de base.
# Un archivo coincide si su huella es la registrada o si el cambio está en el registro de cambios de
# solo texto de la carpeta (cambios_texto.yaml) y el código comprueba que los valores no cambiaron.
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from energia import yaml_estricto
from energia.campos import DatosInvalidos

REGISTRO = "cambios_texto.yaml"
NOTAS = ("fuente", "supuesto")   # mapas campo → texto: se compara qué campos nombran, no su texto
HUELLA = re.compile(r"[0-9a-f]{8}")
CLAVES = ("archivo", "huella_vieja", "huella_nueva", "huella_valores", "fecha", "campos", "porque")


class RegistroInvalido(DatosInvalidos):
    """cambios_texto.yaml no es el esperado."""


def huella(ruta):
    """8 caracteres del sha256 de los bytes del archivo, como en el informe de la línea de base."""
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()[:8]


def _sin_texto(dato):
    # Deja todo igual salvo el texto de las notas de fuente y supuesto; pendiente y nota quedan
    # enteros. Los comentarios del YAML no llegan acá.
    if isinstance(dato, dict):
        return {k: ({c: None for c in v} if k in NOTAS and isinstance(v, dict) else _sin_texto(v))
                for k, v in dato.items()}
    if isinstance(dato, list):
        return [_sin_texto(v) for v in dato]
    return dato


def huella_valores(ruta):
    """8 caracteres del sha256 del contenido sin el texto de fuente y supuesto, en JSON canónico."""
    datos = _sin_texto(yaml_estricto.leer(ruta))
    texto = json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:8]


def leer_registro(ruta):
    ruta = Path(ruta)
    if not ruta.exists():
        return []
    datos = yaml_estricto.leer(ruta)
    if set(datos) != {"version", "cambios"} or datos["version"] != 1 or not isinstance(datos["cambios"], list):
        raise RegistroInvalido(f"{ruta.name}: se esperaba version: 1 y una lista cambios")
    for i, c in enumerate(datos["cambios"]):
        donde = f"{ruta.name}, cambio {i + 1}"
        if not isinstance(c, dict) or set(c) != set(CLAVES):
            raise RegistroInvalido(f"{donde}: las claves tienen que ser {list(CLAVES)}")
        for k in ("huella_vieja", "huella_nueva", "huella_valores"):
            if not isinstance(c[k], str) or not HUELLA.fullmatch(c[k]):
                raise RegistroInvalido(f"{donde}.{k}: se esperaban 8 hexadecimales entre comillas")
        if c["huella_vieja"] == c["huella_nueva"]:
            raise RegistroInvalido(f"{donde}: la huella vieja y la nueva son iguales")
        if not isinstance(c["fecha"], date):
            raise RegistroInvalido(f"{donde}.fecha: se esperaba una fecha AAAA-MM-DD")
        if not c["campos"] or not all(isinstance(x, str) and x for x in c["campos"]):
            raise RegistroInvalido(f"{donde}.campos: se esperaba una lista de rutas de campo")
        for k in ("archivo", "porque"):
            if not isinstance(c[k], str) or not c[k].strip():
                raise RegistroInvalido(f"{donde}.{k}: se esperaba un texto")
    return datos["cambios"]


def comparar(carpeta_planta, registradas):
    """Compara la planta con las huellas registradas por una línea de base.

    Devuelve (actuales, cambios_aceptados, misma_planta). Un archivo con otra huella se acepta solo
    si el registro de la carpeta tiene ese paso exacto (huella vieja → huella nueva) y si la huella
    de valores del archivo actual es la registrada. Cualquier otra diferencia da misma_planta False.
    """
    carpeta_planta = Path(carpeta_planta)
    cambios = leer_registro(carpeta_planta / REGISTRO)
    actuales, aceptados, misma = {}, [], True
    for nombre, vieja in registradas.items():
        actual = huella(carpeta_planta / nombre)
        actuales[nombre] = actual
        if actual == vieja:
            continue
        cambio = next((c for c in cambios if c["archivo"] == nombre and c["huella_vieja"] == vieja
                       and c["huella_nueva"] == actual), None)
        if cambio is None or huella_valores(carpeta_planta / nombre) != cambio["huella_valores"]:
            misma = False
            continue
        aceptados.append({"archivo": nombre, "huella_vieja": vieja, "huella_nueva": actual,
                          "campos": list(cambio["campos"]), "fecha": cambio["fecha"].isoformat()})
    return actuales, aceptados, misma
