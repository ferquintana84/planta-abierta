# Pruebas de core.prompts, con archivos temporales y sin tocar prompts/ real.
import hashlib
import string
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from core import prompts


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    """Apunta prompts.CARPETA a una carpeta temporal."""
    base = tmp_path / "prompts"
    (base / "kit").mkdir(parents=True)
    monkeypatch.setattr(prompts, "CARPETA", base)
    return base


def escribir(carpeta, ruta, texto):
    (carpeta / ruta).write_bytes(texto.encode("utf-8"))


def test_misma_lectura_misma_version(carpeta):
    escribir(carpeta, "kit/matriz.md", "Puntuá cada proceso.")
    assert prompts.cargar("kit/matriz.md").version == prompts.cargar("kit/matriz.md").version


def test_lee_texto_tal_cual(carpeta):
    escribir(carpeta, "kit/matriz.md", "Hola\r\nmundo\n")
    assert prompts.cargar("kit/matriz.md").texto == "Hola\r\nmundo\n"


def test_una_coma_cambia_la_version(carpeta):
    escribir(carpeta, "kit/matriz.md", "Hola mundo")
    antes = prompts.cargar("kit/matriz.md").version
    escribir(carpeta, "kit/matriz.md", "Hola, mundo")
    assert prompts.cargar("kit/matriz.md").version != antes


def test_un_espacio_al_final_cambia_la_version(carpeta):
    escribir(carpeta, "kit/matriz.md", "Hola mundo")
    antes = prompts.cargar("kit/matriz.md").version
    escribir(carpeta, "kit/matriz.md", "Hola mundo ")
    assert prompts.cargar("kit/matriz.md").version != antes


def test_version_son_8_hexadecimales_de_la_huella(carpeta):
    escribir(carpeta, "kit/matriz.md", "Puntuá cada proceso.")
    version = prompts.cargar("kit/matriz.md").version
    assert len(version) == 8
    assert all(c in string.hexdigits.lower() for c in version)
    assert version == hashlib.sha256("Puntuá cada proceso.".encode("utf-8")).hexdigest()[:8]


def test_ruta_relativa_con_barras_normales(carpeta):
    escribir(carpeta, "kit/matriz.md", "Hola")
    assert prompts.cargar("kit/matriz.md").ruta == "kit/matriz.md"


def test_ruta_se_normaliza(carpeta):
    # Rodeos dentro de prompts/ y Path en vez de texto dan la misma ruta
    escribir(carpeta, "kit/matriz.md", "Hola")
    assert prompts.cargar("kit/../kit/matriz.md").ruta == "kit/matriz.md"
    assert prompts.cargar(Path("kit") / "matriz.md").ruta == "kit/matriz.md"


def test_archivo_inexistente(carpeta):
    with pytest.raises(prompts.PromptInexistente):
        prompts.cargar("kit/no_existe.md")


def test_archivo_vacio(carpeta):
    escribir(carpeta, "kit/vacio.md", "")
    with pytest.raises(prompts.PromptVacio):
        prompts.cargar("kit/vacio.md")


def test_archivo_solo_espacios_cuenta_como_vacio(carpeta):
    escribir(carpeta, "kit/espacios.md", "  \n\t\n ")
    with pytest.raises(prompts.PromptVacio):
        prompts.cargar("kit/espacios.md")


def test_archivo_no_utf8(carpeta):
    (carpeta / "kit/latin1.md").write_bytes("Puntuá".encode("latin-1"))
    with pytest.raises(prompts.PromptNoUtf8):
        prompts.cargar("kit/latin1.md")


def test_ruta_con_puntos_sale_de_prompts(carpeta):
    escribir(carpeta.parent, "afuera.md", "secreto")
    with pytest.raises(prompts.RutaFueraDePrompts):
        prompts.cargar("../afuera.md")


def test_ruta_absoluta_sale_de_prompts(carpeta):
    escribir(carpeta.parent, "afuera.md", "secreto")
    with pytest.raises(prompts.RutaFueraDePrompts):
        prompts.cargar(str(carpeta.parent / "afuera.md"))


def test_errores_heredan_de_error_de_prompt(carpeta):
    with pytest.raises(prompts.ErrorDePrompt):
        prompts.cargar("kit/no_existe.md")


def test_prompt_es_inmutable(carpeta):
    escribir(carpeta, "kit/matriz.md", "Hola")
    p = prompts.cargar("kit/matriz.md")
    with pytest.raises(FrozenInstanceError):
        p.texto = "otro"
