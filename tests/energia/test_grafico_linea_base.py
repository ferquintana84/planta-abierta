# Pruebas de energia.grafico_linea_base: estructura de los SVG y regeneración desde una ejecución.
import re
from functools import lru_cache
from pathlib import Path

import pytest

from core import documentador
from energia import grafico_linea_base as g
from energia import linea_base

PRECIOS = Path(__file__).resolve().parent / "datos" / "linea_base" / "precios_omie"


@lru_cache(maxsize=None)
def archivos():
    return linea_base.calcular(PRECIOS)[0]


@pytest.mark.parametrize("formato", ["escritorio", "celular"])
def test_estructura(formato):
    svg = archivos()[g.ARCHIVOS[formato]]
    f = g.FORMATOS[formato]
    assert svg.startswith(f'<svg xmlns="http://www.w3.org/2000/svg" width="{f["ancho"]}" height="{f["alto"]}"')
    assert 'role="img"' in svg
    assert "<title" in svg and "<desc" in svg
    # El primer elemento es el fondo
    primero = svg.split("\n")[1]
    assert primero == f'<rect width="{f["ancho"]}" height="{f["alto"]}" fill="#222222"/>'
    # Ningún texto por debajo del mínimo
    tamanos = [int(t) for t in re.findall(r'font-size="(\d+)"', svg)]
    assert tamanos and min(tamanos) >= f["texto"]
    # Un solo dorado, en la línea de base
    assert svg.count(g.PALETA["dorado"]) == 1
    # Solo colores de la paleta
    assert set(re.findall(r"#[0-9a-fA-F]{6}", svg)) <= set(g.PALETA.values())
    # Ejes en Source Code Pro con espaciado; anotación en Source Serif 4; etiquetas en Source Sans 3
    assert 'letter-spacing=".08em"' in svg
    for fuente in ("Source Code Pro", "Source Serif 4", "Source Sans 3"):
        assert fuente in svg
    # Bandas de turno con opacidad .5 y grilla solo horizontal
    assert svg.count('fill-opacity=".5"') >= 5
    for x1, y1, x2, y2 in re.findall(r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="([\d.]+)" '
                                     r'stroke="#3a3a3a"', svg):
        assert y1 == y2 and x1 != x2


def test_lineas_llena_y_punteada():
    svg = archivos()["grafico.svg"]
    omie = re.search(r'<polyline [^>]*stroke="#6b6b6b"[^>]*>', svg).group(0)
    total = re.search(r'<path [^>]*stroke="#9d9d9d"[^>]*>', svg).group(0)
    base = re.search(r'<path [^>]*stroke="#c9a84c"[^>]*>', svg).group(0)
    assert "stroke-dasharray" not in omie
    assert "stroke-dasharray" in total
    assert "stroke-dasharray" not in base


def test_texto_dice_costo_medio_con_peaje_y_cargo():
    for nombre in g.ARCHIVOS.values():
        assert "costo medio con peaje y cargo" in archivos()[nombre]
        assert "precio medio" not in archivos()[nombre]


def test_celular_entra_en_900():
    svg = archivos()["grafico-celular.svg"]
    ys = [float(y) for y in re.findall(r'<text x="[\d.]+" y="([\d.]+)"', svg)]
    assert max(ys) + 28 * 0.3 <= 900


def test_comprobar_desde_la_ejecucion(tmp_path, monkeypatch, capsys):
    runs = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", runs)
    carpeta = linea_base.ejecutar(PRECIOS, runs=runs)
    assert g.main([str(carpeta), "--comprobar"]) == 0
    salida = capsys.readouterr().out
    assert "grafico.svg: idéntico" in salida and "grafico-celular.svg: idéntico" in salida


def test_anotacion_de_escritorio_con_margen():
    # A 18 px, 60 caracteres son unos 540 px: con x = 64 queda margen antes del borde (800)
    svg = archivos()["grafico.svg"]
    textos = re.findall(r"<text [^>]*>([^<]*)</text>", svg)
    assert max(len(t) for t in textos) <= 60
    assert "57,2 MWh y 5.920 € en la semana" in textos
    assert "costo medio con peaje y cargo: 103,5 €/MWh" in textos
