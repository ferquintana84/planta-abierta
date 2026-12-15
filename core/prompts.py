# Carga de prompts versionados desde la carpeta prompts/ de la raíz.
import hashlib
from dataclasses import dataclass
from pathlib import Path

# Carpeta de prompts: se calcula desde este archivo, no desde donde se corre el comando
CARPETA = Path(__file__).resolve().parent.parent / "prompts"


class ErrorDePrompt(Exception):
    """Problema al cargar un prompt."""


class PromptInexistente(ErrorDePrompt):
    """El archivo del prompt no existe."""


class PromptVacio(ErrorDePrompt):
    """El archivo del prompt está vacío o tiene solo espacios."""


class RutaFueraDePrompts(ErrorDePrompt):
    """La ruta apunta afuera de prompts/."""


class PromptNoUtf8(ErrorDePrompt):
    """El archivo del prompt no está en UTF-8."""


@dataclass(frozen=True)
class Prompt:
    ruta: str     # relativa a prompts/, con barras normales
    texto: str
    version: str  # primeros 8 caracteres de la huella sha256


def cargar(ruta: str | Path) -> Prompt:
    """Lee prompts/<ruta> y devuelve su ruta, su texto y su versión."""
    base = CARPETA.resolve()
    archivo = (base / ruta).resolve()

    # Primero se controla que no se escape (con ../ o con una ruta absoluta)
    if not archivo.is_relative_to(base):
        raise RutaFueraDePrompts(f"La ruta sale de prompts/: {ruta}")
    if not archivo.is_file():
        raise PromptInexistente(f"No existe el prompt: prompts/{ruta}")

    # Se leen los bytes tal cual: sin recortes ni conversión de saltos de línea
    crudo = archivo.read_bytes()
    try:
        texto = crudo.decode("utf-8")
    except UnicodeDecodeError as e:
        raise PromptNoUtf8(f"El prompt no está en UTF-8: prompts/{ruta}") from e
    if not texto.strip():
        raise PromptVacio(f"El prompt está vacío: prompts/{ruta}")

    # La huella se calcula sobre los bytes exactos
    huella = hashlib.sha256(crudo).hexdigest()
    relativa = archivo.relative_to(base).as_posix()
    return Prompt(ruta=relativa, texto=texto, version=huella[:8])
