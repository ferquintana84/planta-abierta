# Lectura de YAML sin sorpresas: safe_load que rechaza claves duplicadas.
# Con PyYAML solo, una clave repetida se queda con el último valor sin avisar.
from pathlib import Path

import yaml

from energia.campos import DatosInvalidos


class YamlInvalido(DatosInvalidos):
    """El archivo no se puede leer como YAML válido para este proyecto."""


class _CargadorEstricto(yaml.SafeLoader):
    pass


def _mapa_sin_duplicados(cargador, nodo, deep=False):
    vistas = set()
    for nodo_clave, _ in nodo.value:
        clave = cargador.construct_object(nodo_clave, deep=deep)
        if clave in vistas:
            marca = nodo_clave.start_mark
            raise YamlInvalido(
                f"{marca.name}, línea {marca.line + 1}: la clave {clave!r} está repetida"
            )
        vistas.add(clave)
    return cargador.construct_mapping(nodo, deep=deep)


_CargadorEstricto.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapa_sin_duplicados
)


def leer(ruta):
    """Lee un YAML y devuelve un dict; error si hay claves duplicadas o la raíz no es un mapa."""
    ruta = Path(ruta)
    try:
        with ruta.open(encoding="utf-8") as archivo:
            datos = yaml.load(archivo, Loader=_CargadorEstricto)
    except FileNotFoundError:
        raise YamlInvalido(f"{ruta}: no existe") from None
    except yaml.YAMLError as error:
        raise YamlInvalido(f"{ruta}: no es YAML válido ({error})") from None
    if not isinstance(datos, dict):
        raise YamlInvalido(f"{ruta}: la raíz tiene que ser un mapa")
    return datos
