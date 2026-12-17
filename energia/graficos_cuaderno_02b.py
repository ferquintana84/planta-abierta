# Piezas nuevas del Cuaderno 02: tres gráficos de datos, cuatro diagramas técnicos y cuatro tablas. Las dos piezas
# y la tabla ya publicadas salen de energia/graficos_cuaderno.py y acá no se tocan.
# Ninguna cifra a mano: cada afirmación de un pie se comprueba contra las ejecuciones y, si no se cumple, frena.
# Ver docs/energia/graficos_cuaderno.md.
# Uso: .venv/bin/python -m energia.graficos_cuaderno_02b --sensibilidad CARPETA --recomendacion CARPETA ...
#      (una opción por cada entrada de ENTRADAS; con --help se listan)
import argparse
import ast
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from core.config import MODELO_BARATO
from core.documentador import Corrida
from energia import analista, decidir, emisiones_planes, eval_roturas, planes, yaml_estricto
from energia import graficos_cuaderno as g
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos
from energia.estilo_graficos import (
    ANCHO, FUENTES, PALETA, TEXTO_MINIMO, abrir_svg, ancho_texto, caja, coord, flecha, grupo_dorado, numero_es, texto,
)
from energia.graficos_cuaderno import ESCENARIO, GraficosInvalidos, _exigir, _leer_csv, _leer_json, _tabla

NOMBRE = "graficos_cuaderno_02b"
CAMARAS = ("R1", "R3", "R4", "R5", "R14")          # las reglas que descartan cortes de cámara, en el orden del embudo
FLUJO_PYTHON = RAIZ / ".github" / "workflows" / "pruebas.yml"
BASE = ("config", "documentador", "llm", "prompts", "descarga")   # módulos de core/ que usa la fase 1 para recomendar
MODULOS_FASE_1 = ("bajar_precios", "linea_base", "planes", "emisiones_red", "emisiones_planes", "analista", "decidir",
                  "sensibilidad")
CAMBIO_V1 = {"/planta/huellas/equipos.yaml"}       # lo único que cambia en informe.json al repetir la línea de base
CAMBIOS_EVAL = {"/carpeta", "/diferencia/anterior"}
PROPIOS = ("run.json", "pasos.jsonl", "resumen.md")               # llevan la hora: nunca son iguales
MESES = g.MESES_CORTOS


def _fecha_hora(iso):
    t = datetime.fromisoformat(iso)
    return f"{t.day} {MESES[t.month - 1]}, {t:%H:%M}"


def _dia_corto(iso):
    d = date.fromisoformat(iso)
    return f"{g.DIAS[d.weekday()][:3]} {d.day}"


# --- maqueta ------------------------------------------------------------------

def _renglones(frase, tipo, tam, ancho):
    """Parte una frase para que cada renglón entre en el ancho, con el ancho estimado por arriba."""
    salida, actual = [], ""
    for palabra in frase.split():
        prueba = f"{actual} {palabra}".strip()
        if actual and ancho_texto(prueba, FUENTES[tipo], tam) > ancho:
            salida.append(actual)
            prueba = palabra
        actual = prueba
    return salida + [actual]


class Lienzo:
    """Junta las partes de un SVG; lo dorado va aparte, en un solo grupo."""

    def __init__(self, formato, titulo, desc):
        self.formato, self.titulo, self.desc = formato, titulo, desc
        self.e = formato == "escritorio"
        self.T, self.W = TEXTO_MINIMO[formato], ANCHO[formato]
        self.partes, self.dorados = [], []
        self.margen = 24 if self.e else 20

    def rotulo(self, x, y, frase, color="secundario", ancla="start"):
        self.partes.append(texto(x, y, frase, self.T, "eje", PALETA[color], ancla, mayusculas=True))

    def etiqueta(self, x, y, frase, color="texto", ancla="start"):
        self.partes.append(texto(x, y, frase, self.T, "etiqueta", PALETA[color], ancla))

    def nota(self, y, frase, color="texto"):
        """Anotación al ancho del lienzo. Devuelve la y del renglón que sigue."""
        for renglon in _renglones(frase, "anotacion", self.T, self.W - 2 * self.margen):
            self.partes.append(texto(self.margen, y, renglon, self.T, "anotacion", PALETA[color]))
            y += self.T * 1.35
        return y

    def bloque(self, x, y, ancho, rotulo, frases, oro=False, hecho=True):
        """Caja con su rótulo y sus frases. Devuelve la y del borde de abajo."""
        T, aire = self.T, 16 if self.e else 14
        renglones = [r for f in frases for r in _renglones(f, "etiqueta", T, ancho - 2 * aire)]
        alto = self.alto(len(renglones))
        if oro:
            self.dorados.append(caja(x, y, ancho, alto))
        else:
            self.partes.append(caja(x, y, ancho, alto, PALETA["secundario" if hecho else "grilla"]))
        yt = y + T * 1.15
        self.rotulo(x + aire, yt, rotulo)
        for k, renglon in enumerate(renglones, start=1):
            self.etiqueta(x + aire, yt + k * T * 1.22, renglon, "texto" if hecho else "secundario")
        return y + alto

    def alto(self, renglones):
        return self.T * (1.15 + 1.22 * renglones + 0.55)

    def flecha(self, *puntos):
        self.partes += flecha(puntos, PALETA["neutra"], 7 if self.e else 9)

    def cerrar(self, alto, nombre):
        oro, resto = grupo_dorado(self.dorados), self.partes
        # una caja dorada va debajo de su texto, para no apagarlo; una barra o un trazo, encima de la grilla
        dibujo = oro + resto if any("data-caja" in d for d in self.dorados) else resto + oro
        partes = abrir_svg(self.W, round(alto), self.titulo, self.desc) + dibujo + ["</svg>"]
        return g._svg_controlado(partes, f"{nombre} ({self.formato})")


def _dos_formatos(dibujar):
    return {"escritorio": dibujar("escritorio"), "celular": dibujar("celular")}


def _texto_dorado(svg):
    """Lo que dice la única caja dorada de un diagrama: su rótulo y sus frases, en minúsculas."""
    raiz = ET.fromstring(svg)
    cajas = [e for g_ in raiz if g_.get("fill") == PALETA["dorado"] for e in g_]
    _exigir(len(cajas) == 1 and cajas[0].get("data-caja") is not None, "el diagrama tiene una sola caja dorada")
    x, y, ancho, alto = (float(cajas[0].get(k)) for k in ("x", "y", "width", "height"))
    return " ".join(e.text for e in raiz if e.tag.endswith("}text")
                    and x <= float(e.get("x")) <= x + ancho and y <= float(e.get("y")) <= y + alto).lower()


def _con_dorado(pieza, clave):
    """La misma pieza, si el pie termina diciendo qué es lo dorado y la caja dorada de cada SVG es esa."""
    final = pieza["pie"].rsplit(". ", 1)[-1]
    _exigir(final.startswith("En dorado, ") and clave in final, f"el pie termina diciendo qué es lo dorado ({clave})")
    for formato in ("escritorio", "celular"):
        _exigir(clave in _texto_dorado(pieza[formato]), f"en {formato}, la caja dorada es la que nombra el pie ({clave})")
    return pieza


# --- 1. embudo-de-restricciones -------------------------------------------------

def embudo(sin, con, ahorro_con_r14, informe_planes):
    """sin y con: resultados de planes.calcular_escenario sin R14 y con R14, sobre la misma curva."""
    ids = [n for n, v in con["movimientos"].items() if n != "carretillas"]
    _exigir(len(ids) == 3 and "carretillas" in con["movimientos"], "son tres cámaras y las carretillas")

    def cuenta(res):
        total = sum(sum(res["candidatos"][n].values()) for n in ids)
        rechazos = Counter()
        for n in ids:
            for (_, regla), k in res["rechazos"][n].items():
                rechazos[regla] += k
        return total, rechazos, [m for n in ids for m in res["movimientos"][n]]

    total, rechazos, validos = cuenta(con)
    total_sin, rechazos_sin, validos_sin = cuenta(sin)
    _exigir(set(rechazos) <= set(CAMARAS) and rechazos_sin == Counter({r: k for r, k in rechazos.items() if r != "R14"}),
            "R14 es la única diferencia entre los dos cálculos")
    _exigir(total == total_sin and total - sum(rechazos.values()) == len(validos)
            and len(validos_sin) - rechazos["R14"] == len(validos), "el embudo cierra")
    oficial = informe_planes["por_carga"][ESCENARIO]
    _exigir(sum(d["candidatos"] for n in ids for d in oficial[n].values()) == total
            and sum(d["validos"] for n in ids for d in oficial[n].values()) == len(validos_sin),
            "candidatos y válidos son los de la ejecución de planes")
    _exigir("cortes_en_turno" not in informe_planes, "los planes del cuaderno se calcularon sin la restricción de turno")
    _exigir(abs(con["resumen"]["ahorro_eur"] - ahorro_con_r14) < 1e-5,
            "con la restricción de turno, la semana ahorra lo que dice la sensibilidad")
    ahorran = sum(m.ahorro_eur > 0 for m in validos)
    carretillas = con["movimientos"]["carretillas"]
    _exigir(carretillas and all(m.ahorro_eur == 0 for m in carretillas), "las carretillas no ahorran")

    quedan, pasos = total, [("Cortes posibles", "", 0, total)]
    for nombre, reglas in (("Duran 1 h o más", ("R1",)), ("Cumplen la temperatura", ("R3", "R4")),
                           ("Entran en el día", ("R5",)), ("Fuera de turno", ("R14",))):
        fuera = sum(rechazos[r] for r in reglas)
        _exigir(fuera > 0, f"{' y '.join(reglas)} descarta algún corte")
        quedan -= fuera
        pasos.append((nombre, " y ".join(reglas), fuera, quedan))
    cumplen = pasos[3][3]
    _exigir(quedan == len(validos) and cumplen == len(validos_sin), "cada paso del embudo cierra con los planes")
    pasos.append(("Ahorran", "", quedan - ahorran, ahorran))
    _exigir(0 < ahorran < quedan, "solo una parte de los cortes válidos ahorra")
    filas = [{"paso": n, "reglas": r, "descarta": d, "quedan": q} for n, r, d, q in pasos]
    cifras = {"candidatos": numero_es(total), "cumplen": numero_es(cumplen), "fuera_de_turno": numero_es(quedan),
              "ahorran": numero_es(ahorran)}
    pie = (f"De {cifras['candidatos']} cortes posibles en la semana en las tres cámaras, {cifras['cumplen']} duran al menos "
           f"una hora, cumplen las reglas de temperatura y entran en el día; {cifras['fuera_de_turno']} caen además fuera de "
           f"turno, y solo {cifras['ahorran']} ahorran. Cada candidato cuenta en la primera regla que no cumple, así que el "
           "reparto depende del orden; el total que queda, no. La restricción de turno se sumó después de los rechazos: "
           "los planes que vio la persona se eligieron sin ella.")
    titulo = "Cuántos cortes de frío quedan después de cada restricción"
    desc = ("Barras horizontales, de arriba abajo: " + "; ".join(f"{f['paso'].lower()}, {numero_es(f['quedan'])}" for f in filas)
            + ". En dorado, los que ahorran.")

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        T, e = s.T, s.e
        xb, xm, y0, paso, hb = (236, 640, 70, 52, 28) if e else (s.margen, 430, 108, 118, 34)
        s.rotulo(s.margen, 36 if e else 44, "Cortes que quedan en cada paso")
        for i, f in enumerate(filas):
            y, largo = y0 + i * paso + (0 if e else 34), max((xm - xb) * f["quedan"] / total, 2)
            yt = y + hb / 2 + T * 0.33
            if e:
                s.etiqueta(xb - 12, yt, f["paso"], ancla="end")
            else:
                s.etiqueta(xb, y - 12, f["paso"])
            barra = f'<rect x="{coord(xb)}" y="{coord(y)}" width="{coord(largo)}" height="{hb}"'
            if i == len(filas) - 1:
                s.dorados.append(barra + "/>")
            else:
                s.partes.append(barra + f' fill="{PALETA["neutra"]}"/>')
            s.etiqueta(xb + largo + 10, yt, numero_es(f["quedan"]), "secundario" if i < len(filas) - 1 else "texto")
        return s.cerrar(y0 + len(filas) * paso + (6 if e else 10), "embudo-de-restricciones")

    return {**_dos_formatos(svg), "csv": _tabla(filas), "pie": pie, "cifras": cifras}


# --- 2. mapa-de-cortes ----------------------------------------------------------

def mapa(sin, curva):
    """Cada hora de inicio posible de un corte de una hora, con el ahorro de las tres cámaras juntas."""
    inicios = {}
    for nombre, lista in sin["movimientos"].items():
        for m in lista if nombre != "carretillas" else ():
            _exigir((m.fin - m.inicio) * planes.CUARTO_H == 1, "todos los cortes válidos duran una hora")
            inicios.setdefault((m.dia, m.inicio), []).append(m)
    _exigir(all(len(v) == 3 for v in inicios.values()), "cada inicio vale para las tres cámaras")
    _exigir(all(len({m.ahorro_eur > 0 for m in v}) == 1 for v in inicios.values()),
            "en cada inicio, las tres cámaras ahorran o ninguna")
    filas = []
    for (dia, inicio), v in sorted(inicios.items()):
        eur = sum(m.ahorro_eur for m in v)
        filas.append({"dia": dia.isoformat(), "inicio": curva.filas[inicio]["inicio"][11:16], "ahorro_eur": eur,
                      "ahorra": eur > 0, "toca_el_turno": any(curva.produce[i] for i in range(inicio, v[0].fin))})
    si = [f for f in filas if f["ahorra"]]
    quedan = [f for f in si if not f["toca_el_turno"]]
    finde = [f for f in quedan if date.fromisoformat(f["dia"]).weekday() >= 5]
    parte = 1 - len(quedan) / len(si)
    _exigir(0.73 <= parte <= 0.77, f"tres de cada cuatro inicios que ahorran tocan el turno (son el {parte:.0%})")
    _exigir(0.8 <= len(finde) / len(quedan) < 1, "casi todos los que quedan son del fin de semana")
    dias = sorted({f["dia"] for f in filas})
    _exigir([date.fromisoformat(d).weekday() for d in dias] == list(range(7)), "hay cortes los siete días, de lunes a domingo")
    cifras = {"ahorran": numero_es(len(si)), "quedan": numero_es(len(quedan)), "fin_de_semana": numero_es(len(finde))}
    pie = ("A qué hora se podría cortar el frío una hora en las tres cámaras, cada cuarto de hora de la semana, y cuánto "
           "ahorraría. Tres de cada cuatro inicios que ahorran tocan el horario de producción: de "
           f"{cifras['ahorran']}, la restricción de turno deja {cifras['quedan']}, casi todos del fin de semana "
           f"({cifras['fin_de_semana']}). La altura es el ahorro calculado, no medido; donde no hay barra, cortar no ahorra; la banda gris es "
           "el horario de producción.")
    mayor = max(si, key=lambda f: f["ahorro_eur"])
    _exigir(not mayor["toca_el_turno"], "el inicio que más ahorra cae fuera de turno")
    titulo = "A qué hora ahorra un corte de frío de una hora, por día"
    desc = (f"Siete filas, una por día, con una barra por cada hora de inicio que ahorra. {cifras['ahorran']} ahorran; en "
            f"dorado, las {cifras['quedan']} que no tocan el turno, {cifras['fin_de_semana']} de ellas del fin de semana. La "
            f"más alta es la del {_dia_corto(mayor['dia'])} a las {mayor['inicio']}, "
            f"{numero_es(mayor['ahorro_eur'], 2)} €. La banda gris es el horario de producción.")

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        T, e = s.T, s.e
        x0, x1, y0, paso, alto_fila = (90, 776, 138, 62, 50) if e else (124, 580, 206, 84, 66)
        largo_h = (x1 - x0) / 24

        def x(hhmm):
            h, m = map(int, hhmm.split(":"))
            return x0 + (h + m / 60) * largo_h

        s.rotulo(s.margen, 36 if e else 44, "Ahorro según la hora de inicio" if e else "Ahorro por hora de inicio")
        # leyenda: dos muestras y la escala de la barra más alta
        lado = T * 0.7
        for k, (frase, oro) in enumerate((("Fuera de turno", True), ("Toca el turno", False))):
            xl = s.margen + k * (190 if e else 280)
            yl = 72 if e else 92
            muestra = f'<rect x="{coord(xl)}" y="{coord(yl - lado)}" width="{coord(lado)}" height="{coord(lado)}"'
            (s.dorados if oro else s.partes).append(muestra + ("/>" if oro else f' fill="{PALETA["secundario"]}"/>'))
            s.etiqueta(xl + lado + 8, yl, frase)
        escala = f"Barra más alta: {numero_es(mayor['ahorro_eur'], 2)} €, {_dia_corto(mayor['dia'])} a las {mayor['inicio']}"
        s.etiqueta(s.margen, 100 if e else 134, escala, "secundario")
        ancho = largo_h / 4 - (1.2 if e else 1)
        for k, d in enumerate(dias):
            base = y0 + k * paso + alto_fila
            turno = [f["inicio"] for f in curva.filas if f["inicio"].startswith(d) and f["en_produccion"] == "1"]
            if turno:
                desde, hasta = x(turno[0][11:16]), x(turno[-1][11:16]) + largo_h / 4
                s.partes.append(f'<rect x="{coord(desde)}" y="{coord(base - alto_fila)}" width="{coord(hasta - desde)}" '
                                f'height="{alto_fila}" fill="{PALETA["grilla"]}" fill-opacity=".6"/>')
            s.partes.append(g._linea(x0, base, x1, base, PALETA["neutra"]))
            s.etiqueta(x0 - 12, base - 4, _dia_corto(d), ancla="end")
            for f in si:
                if f["dia"] != d:
                    continue
                h = max(f["ahorro_eur"] / mayor["ahorro_eur"] * (alto_fila - 4), 1.5)
                barra = (f'<rect x="{coord(x(f["inicio"]))}" y="{coord(base - h)}" width="{coord(ancho)}" '
                         f'height="{coord(h)}" stroke-width="0"')
                if f["toca_el_turno"]:
                    s.partes.append(barra + f' fill="{PALETA["secundario"]}"/>')
                else:
                    s.dorados.append(barra + "/>")
        y = y0 + len(dias) * paso + T * 0.9
        for h in (0, 6, 12, 18, 24):
            s.partes.append(texto(x0 + h * largo_h, y, f"{h} h" if e else str(h), T, "eje", PALETA["secundario"],
                                  "start" if h == 0 else "end" if h == 24 else "middle", espaciado=False))
        return s.cerrar(y + T, "mapa-de-cortes")

    return {**_dos_formatos(svg), "csv": _tabla(filas), "pie": pie, "cifras": cifras}


# --- 3. precio-y-red ------------------------------------------------------------

def precio_y_red(recomendaciones, elegidos, curva, red, fechas):
    """red: las filas de red-y-cortes (energia.graficos_cuaderno.red_y_cortes), para que las dos piezas digan lo mismo."""
    filas = []
    for r, q in zip(recomendaciones, red, strict=True):
        sumas = {"pre": [0.0, 0.0], "corte": [0.0, 0.0]}
        for m in elegidos[r["dia"]]:
            for i, kw in zip(m.indices, m.kw):
                kwh = abs(kw - curva.kw[m.equipo][i]) * planes.CUARTO_H
                suma = sumas["pre" if i < m.inicio else "corte"]
                suma[0] += kwh
                suma[1] += kwh * (curva.omie[i] / 1000 + curva.peaje[i] + curva.cargo[i])
        _exigir(q["dia"] == r["dia"] and abs(sumas["corte"][1] - sumas["pre"][1] - float(r["ahorro_eur"])) < 1e-5,
                f"el precio y los kWh del {r['dia']} dan su ahorro")
        filas.append({"dia": r["dia"], "precio_preenfriamiento_eur_mwh": sumas["pre"][1] / sumas["pre"][0] * 1000,
                      "precio_corte_eur_mwh": sumas["corte"][1] / sumas["corte"][0] * 1000,
                      "red_preenfriamiento_kg_co2_mwh": float(q["red_preenfriamiento_kg_co2_mwh"]),
                      "red_corte_kg_co2_mwh": float(q["red_corte_kg_co2_mwh"]),
                      "emite_mas": float(q["kg_co2_contra_linea_de_base"]) > 0})
    _exigir(all(f["precio_corte_eur_mwh"] > f["precio_preenfriamiento_eur_mwh"] for f in filas),
            "el corte siempre esquiva una hora más cara que la del preenfriamiento")
    limpia = [f["dia"] for f in filas if f["red_corte_kg_co2_mwh"] < f["red_preenfriamiento_kg_co2_mwh"]]
    emiten = [f["dia"] for f in filas if f["emite_mas"]]
    _exigir(limpia == emiten, f"los días con la red más limpia en el corte ({limpia}) son los planes que emiten más ({emiten})")
    _exigir(1 < len(emiten) < len(filas), "hay varios planes que emiten más, pero no todos")
    numeros = [str(date.fromisoformat(d).day) for d in emiten]
    consulta = g._fecha(fechas["esios_consulta"]).split()
    cifras = {**{f"dia_{d}": d for d in numeros}, "consulta_dia": consulta[0], "consulta_anio": consulta[2]}
    cuantos = g.CARDINALES[len(emiten)]
    pie = ("El corte siempre esquiva una hora más cara que la del preenfriamiento, pero no siempre una más sucia: "
           f"{g._lista_es([f'el {d}' for d in numeros])} la red estaba más limpia durante el corte, así que la energía se "
           f"movió a una hora más sucia y esos {cuantos} planes emiten más. El precio incluye mercado diario, peaje y cargo "
           "de energía. Fuentes: OMIE, mercado diario; ESIOS, Red Eléctrica, intensidad media en tiempo real, consultado el "
           f"{' '.join(consulta)}, sin fecha de actualización publicada.")
    titulo = "Precio y red: del preenfriamiento al corte, por día"
    desc = ("Dos paneles con un trazo por día, del preenfriamiento al corte. Arriba, el precio sube los "
            f"{g.CARDINALES[len(filas)]} días. Abajo, la intensidad de CO₂ de la red: en dorado, los días en que baja: "
            + "; ".join(f"{_dia_corto(f['dia'])}, de {numero_es(f['red_preenfriamiento_kg_co2_mwh'], 1)} a "
                        f"{numero_es(f['red_corte_kg_co2_mwh'], 1)} kg CO₂/MWh" for f in filas if f["emite_mas"]) + ".")

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        T, e = s.T, s.e
        x0, x1 = (66, 776) if e else (84, 580)
        col = (x1 - x0) / len(filas)
        paneles = (("Precio con peaje y cargo, €/MWh", "precio", False, (92, 272) if e else (134, 400)),
                   ("CO₂ de la red, kg/MWh", "red", True, (352, 532) if e else (522, 760)))
        s.etiqueta(s.margen, 30 if e else 38, "Cada trazo va del preenfriamiento al corte (el punto)" if e
                   else "Del preenfriamiento al corte (punto)", "secundario")
        for rotulo, clave, con_oro, (arriba, abajo) in paneles:
            a, b = (("precio_preenfriamiento_eur_mwh", "precio_corte_eur_mwh") if clave == "precio" else
                    ("red_preenfriamiento_kg_co2_mwh", "red_corte_kg_co2_mwh"))
            mayor = max(f[c] for f in filas for c in (a, b))
            marca = next(m for m in (5, 10, 20, 25, 50, 100, 200) if mayor / m <= 4.5)
            tope = marca * -(-mayor // marca)

            def y(v):
                return abajo - v / tope * (abajo - arriba)

            s.etiqueta(s.margen, arriba - T * 1.1, rotulo)
            for k in range(round(tope / marca) + 1):
                v = k * marca
                s.partes.append(g._linea(x0, y(v), x1, y(v), PALETA["neutra" if k == 0 else "grilla"]))
                s.partes.append(texto(x0 - 10, y(v) + T * 0.33, numero_es(v), T, "eje", PALETA["secundario"], "end",
                                      espaciado=False))
            for k, f in enumerate(filas):
                xa, xb = x0 + (k + 0.25) * col, x0 + (k + 0.75) * col
                oro = con_oro and f["emite_mas"]
                destino = s.dorados if oro else s.partes
                color = "" if oro else f' stroke="{PALETA["texto"]}"'
                relleno = "" if oro else f' fill="{PALETA["texto"]}"'
                destino.append(f'<line x1="{coord(xa)}" y1="{coord(y(f[a]))}" x2="{coord(xb)}" y2="{coord(y(f[b]))}"{color} '
                               f'stroke-width="{2.5 if e else 4}"/>')
                destino.append(f'<circle cx="{coord(xb)}" cy="{coord(y(f[b]))}" r="{5 if e else 8}"{relleno} '
                               'stroke-width="0"/>')
        pie_panel = paneles[1][3][1]
        for k, f in enumerate(filas):
            nombre = _dia_corto(f["dia"]).split()
            xc = x0 + (k + 0.5) * col
            if e:
                s.etiqueta(xc, pie_panel + T * 1.5, " ".join(nombre), ancla="middle")
            else:
                s.etiqueta(xc, pie_panel + T * 1.3, nombre[0], ancla="middle")
                s.etiqueta(xc, pie_panel + T * 2.5, nombre[1], "secundario", "middle")
        y = pie_panel + T * (3.2 if e else 3.9)
        y = s.nota(y, "En dorado, los días en que el plan emite más." if e else "En dorado, el plan emite más.")
        return s.cerrar(y - T * 0.6, "precio-y-red")

    return {**_dos_formatos(svg), "csv": _tabla(filas), "pie": pie, "cifras": cifras}


# --- 4. flujo-fase-1 ------------------------------------------------------------

def flujo(filas_planes, informe_planes, recomendaciones, decisiones, pasos):
    n_planes = sum(1 for _ in _planes_de_la_semana(filas_planes))
    llamadas = [p for p in pasos if p["tipo"] == "modelo"]
    salen = [r for r in recomendaciones if r["estado"] == "sale"]
    _exigir(len(salen) == len(recomendaciones) == len(decisiones) and all(r["intentos"] == "1" for r in salen)
            and len(llamadas) == len(salen), "todas las líneas salieron al primer intento, con una llamada por día")
    votos = Counter(d["veredicto"] for d in decisiones)
    si, no = votos[decidir.APRUEBA], votos[decidir.RECHAZA]
    _exigir(si + no == len(decisiones) and all(d["motivo"] for d in decisiones if d["veredicto"] == decidir.RECHAZA),
            "cada rechazo tiene su motivo")
    _exigir("cortes_en_turno" not in informe_planes, "los planes de la semana son anteriores a la regla de turno")
    _exigir(len(planes.REGLAS) == 14 and list(planes.REGLAS)[-1] == "R14", "la de turno es la restricción catorce")
    _exigir(any(r[0] == "C12" for r in eval_roturas.ROTURAS) and "R14" in planes.REGLAS_CAMARA,
            "el motivo volvió como restricción y como caso de evaluación")
    cifras = {"planes": str(n_planes), "lineas": str(len(salen)), "aprobados": str(si), "rechazados": str(no)}
    pie = ("El flujo de un día en la fase 1: el código arma los planes, elige y verifica; el modelo solo escribe la línea, "
           "sin cifras; la persona decide, y su motivo vuelve al sistema como restricción y como caso de evaluación. En "
           "dorado, la persona que decide.")
    titulo = "El flujo de un día en la fase 1: quién hace cada paso"
    desc = (f"De arriba abajo: datos abiertos; el código arma {n_planes} planes en la semana y elige uno por día; el modelo "
            f"escribe la línea sin cifras; el código la verifica, {len(salen)} de {len(salen)} al primer intento; la persona, "
            f"en dorado, aprueba {si} y rechaza {no}. El motivo del rechazo vuelve a los planes como restricción y a la "
            "evaluación como caso.")
    cuerpo = {
        "escritorio": [
            ("Datos abiertos", ["Precios de OMIE, intensidad de CO₂ de la red, peajes y cargos"]),
            ("Código · planes", ["Arma los cortes y descarta los que no cumplen las reglas.", f"En la semana, {n_planes} planes, antes de la regla de turno"]),
            ("Código · elección", ["El de mayor ahorro del día. Si ninguno ahorra, no mover nada"]),
            ("Modelo · explicación", ["Escribe una línea con marcadores, sin ninguna cifra. No elige"]),
            ("Código · verificador", [f"Controla la línea y pone las cifras. {len(salen)} de {len(salen)} al primer intento"]),
            ("Persona", [f"Aprueba o rechaza con motivo: {si} aprobados y {no} rechazados.", "Nada se ejecuta solo"])],
        "celular": [
            ("Datos abiertos", ["OMIE, red, peajes y cargos"]),
            ("Código · planes", [f"{n_planes} planes en la semana,", "antes de la regla de turno"]),
            ("Código · elección", ["El de mayor ahorro del día"]),
            ("Modelo · explicación", ["Una línea, sin cifras. No elige"]),
            ("Código · verificador", [f"{len(salen)} de {len(salen)} al primer intento"]),
            ("Persona", [f"{si} aprobados, {no} rechazados"])]}

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        e, x = s.e, s.margen
        ancho, hueco, y = (520, 30, 24) if e else (500, 22, 20)
        bordes = []
        for rotulo, frases in cuerpo[formato]:
            if bordes:
                s.flecha((x + ancho / 2, bordes[-1][1] + 3), (x + ancho / 2, y - 3))
            fin = s.bloque(x, y, ancho, rotulo, frases, oro=rotulo == "Persona")
            bordes.append((y, fin))
            y = fin + hueco
        arriba, persona = sum(bordes[1]) / 2, sum(bordes[-1]) / 2
        if e:      # el motivo, en una caja a la derecha, entre la persona y los planes
            xc, ac = x + ancho + 32, s.W - s.margen - (x + ancho + 32)
            renglones = sum(len(_renglones(f, "etiqueta", s.T, ac - 32)) for f in VUELVE)
            yc = (arriba + persona - s.alto(renglones)) / 2
            fin = s.bloque(xc, yc, ac, "El motivo", list(VUELVE))
            s.flecha((x + ancho + 3, persona), (xc + ac / 2, persona), (xc + ac / 2, fin + 3))
            s.flecha((xc + ac / 2, yc - 3), (xc + ac / 2, arriba), (x + ancho + 3, arriba))
        else:
            xr = x + ancho + 40
            s.flecha((x + ancho + 3, persona), (xr, persona), (xr, arriba), (x + ancho + 3, arriba))
            y = s.nota(y + s.T * 0.5, "El motivo del rechazo vuelve como regla y como caso de evaluación.") - s.T * 0.3
        return s.cerrar(y, "flujo-fase-1")

    return _con_dorado({**_dos_formatos(svg), "pie": pie, "cifras": cifras}, "persona")


VUELVE = ("Vuelve como restricción, la catorce: no cortar en turno.", "Y como caso de evaluación, el doce.")


def _planes_de_la_semana(filas_planes):
    return (f for f in filas_planes if f["escenario"] == ESCENARIO)


# --- 5. verificador -------------------------------------------------------------

def rechazos_c10(informe_eval):
    """Los cuatro rechazos del caso C10, leídos del detalle que dejó la evaluación."""
    caso = next(c for c in informe_eval["casos"] if c["id"].startswith("C10_"))
    _exigir(caso["pasa"], "el caso C10 pasa")
    detalle = caso["repeticiones"][0]["salida"]["detalle"]
    motivos = re.findall(r"intento \d: (.+?)(?= \| |\))", detalle)
    patrones = (r"cifra escrita por el modelo: ([\d ]+)$", r"número en palabras: (\w+)$",
                r"falta el marcador \{(kg_co2)\}", r"falta el marcador \{(ahorro_eur)\}")
    hallados = [next((m.group(1) for x in motivos if (m := re.search(p, x))), None) for p in patrones]
    _exigir(len(motivos) == 4 and None not in hallados, "la evaluación tiene cuatro rechazos, uno de cada clase")
    return hallados


def verificador(informe_eval, recomendaciones, pasos):
    cifra, palabra, *_ = rechazos_c10(informe_eval)
    controles = [p for p in pasos if "/verificar_" in p["nombre"]]
    _exigir(len(controles) == len(recomendaciones) == 7 and all(p["salida"]["rechazos"] == [] for p in controles)
            and all(r["intentos"] == "1" and r["estado"] == "sale" for r in recomendaciones),
            "en la semana pasaron las siete al primer intento")
    _exigir(analista.INTENTOS == 2, "hay un solo reintento")
    _exigir(analista.verificar("{dia}: corta otra cámara, {ahorro_eur}", ("dia", "ahorro_eur")) == [],
            "el verificador no revisa el resto de la prosa")
    cifras = {}
    pie = ("Qué revisa el código antes de que una línea llegue a la persona. En la semana pasaron las siete al primer "
           "intento: los cuatro rechazos del dibujo salen de la evaluación, con un modelo simulado. El control es de cifras "
           "y marcadores, no del resto de la prosa: una línea que nombrara mal una cámara pasaría. En dorado, el día que "
           "sale sin recomendación.")
    titulo = "Qué controla el verificador y qué pasa con cada resultado"
    desc = ("La plantilla del modelo pasa por cuatro controles. Rechazos de la evaluación, con un modelo simulado: un dígito "
            f"({cifra}), un número en palabras ({palabra}) y la falta de cada uno de los dos marcadores obligatorios cuando el "
            "plan emite más. Si pasa, el código pone las cifras y la línea va a la persona. Si no, se pide otra una vez; si "
            "vuelve a fallar, en dorado, ese día sale sin recomendación.")
    reglas = (("Solo marcadores que el plan tiene", "Solo marcadores del plan", None),
              ("Ningún dígito", "Ningún dígito", f"«{cifra}»"),
              ("Ningún número en palabras", "Ningún número en letras", f"«{palabra}»"),
              ("Si el plan emite más, dice cuánto CO₂ y cuánto ahorra", "Si emite más, CO₂ y ahorro", "falta uno u otro"))

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        e, T, x = s.e, s.T, s.margen
        ancho, hueco = s.W - 2 * x, 30 if e else 24
        fin = s.bloque(x, 24 if e else 20, ancho, "Modelo", ["Una plantilla con marcadores, sin cifras"])
        y = fin + hueco
        s.flecha((s.W / 2, fin + 3), (s.W / 2, y - 3))
        # los controles, en una sola caja: a la derecha (o abajo, en celular), lo que se rechazó en la evaluación
        lineas = len(reglas) if e else sum(2 if r else 1 for *_, r in reglas) + 1
        alto = T * (1.15 + 1.5 * lineas + 0.65)
        s.partes.append(caja(x, y, ancho, alto, PALETA["secundario"]))
        aire = 16 if e else 14
        s.rotulo(x + aire, y + T * 1.15, "Código · verificador")
        yt = y + T * (1.15 if e else 1.15 + 1.5)
        s.etiqueta(x + ancho - aire if e else x + aire, yt, "Rechazado en la evaluación" if e else "En gris, lo que rechazó",
                   "secundario", "end" if e else "start")
        yt += T * 1.5
        for larga, corta, rechazo in reglas:
            s.etiqueta(x + aire, yt, larga if e else corta)
            if rechazo and e:
                s.etiqueta(x + ancho - aire, yt, rechazo, "secundario", "end")
            elif rechazo:
                yt += T * 1.3
                s.etiqueta(x + aire + T, yt, rechazo, "secundario")
            yt += T * (1.5 if e or not rechazo else 1.7)
        fin, y = y + alto, y + alto + hueco
        if e:
            col = (ancho - 2 * 32) / 3
            salidas = (("Pasa", ["El código pone las cifras y la línea va a la persona"], False),
                       ("Falla", ["Se le pide otra al modelo, una sola vez"], False),
                       ("Vuelve a fallar", ["Ese día sale sin recomendación"], True))
            finales = []
            for k, (rotulo, frases, oro) in enumerate(salidas):
                xc = x + k * (col + 32)
                finales.append(s.bloque(xc, y, col, rotulo, frases, oro=oro))
                if oro:      # solo se llega desde la segunda falla
                    s.flecha((xc - 29, (y + finales[0]) / 2), (xc - 3, (y + finales[0]) / 2))
                else:
                    s.flecha((xc + col / 2, fin + 3), (xc + col / 2, y - 3))
            return s.cerrar(max(finales) + 24, "verificador")
        s.flecha((s.W / 2, fin + 3), (s.W / 2, y - 3))
        for rotulo, frase, oro in (("Pasa", "Con las cifras, a la persona", False),
                                   ("Falla dos veces", "Ese día, sin recomendación", True)):
            y = s.bloque(x, y, ancho, rotulo, [frase], oro=oro) + 12
        return s.cerrar(y + 8, "verificador")

    return _con_dorado({**_dos_formatos(svg), "pie": pie, "cifras": cifras}, "sin recomendación")


# --- 9. arquitectura-y-herramientas: dos diagramas ------------------------------

def _modulos_importados(nombre, vistos=None):
    """Módulos de core/ y energia/ que importa un archivo, directa o indirectamente, leídos del código."""
    vistos = set() if vistos is None else vistos
    ruta = RAIZ / f"{nombre.replace('.', '/')}.py"
    if nombre in vistos or not ruta.is_file():
        return vistos
    vistos.add(nombre)
    for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.ImportFrom) and nodo.module:
            hijos = [nodo.module, *(f"{nodo.module}.{a.name}" for a in nodo.names)]
        elif isinstance(nodo, ast.Import):
            hijos = [a.name for a in nodo.names]
        else:
            continue
        for hijo in hijos:
            if hijo.split(".")[0] in ("core", "energia"):
                _modulos_importados(hijo, vistos)
    return vistos


def hechos_del_repo(pruebas):
    """Lo que los diagramas y la tabla de herramientas dicen del repo, leído del repo. pruebas: cuántas hay sin API."""
    usados = set().union(*(_modulos_importados(f"energia.{m}") for m in MODULOS_FASE_1))
    base = {m.removeprefix("core.") for m in usados if m.startswith("core.")}
    _exigir(base == set(BASE), f"la fase 1 usa estos módulos de la base común: {sorted(base)}")
    trabajo = yaml_estricto.leer(FLUJO_PYTHON)["jobs"]["pruebas"]
    versiones = trabajo["strategy"]["matrix"]["python"]
    menores = [int(v.split(".")[1]) for v in versiones]
    _exigir(menores == list(range(menores[0], menores[-1] + 1)) and all(v.startswith("3.") for v in versiones),
            "las versiones de Python son seguidas")
    requisitos = (RAIZ / "requirements.txt").read_text(encoding="utf-8")
    _exigir(re.search(r"^anthropic==", requisitos, re.M) is not None, "el SDK de Anthropic está en requirements.txt")
    _exigir(not re.search(r"^(langchain|langgraph|langfuse|ragas|opentelemetry)", requisitos, re.M | re.I),
            "ninguna de las herramientas por venir está instalada")
    _exigir(MODELO_BARATO.startswith("claude-haiku") and analista.MODELO == MODELO_BARATO, "el modelo es Claude Haiku")
    documentos = {n: yaml_estricto.leer(RAIZ / "regulados" / "2026" / f"{n}.yaml")["fuente"]["documento"]
                  for n in ("peajes_6.1TD", "cargos", "periodos_peninsula")}
    _exigir("CNMC" in documentos["peajes_6.1TD"] and documentos["cargos"].startswith("Orden TED/"),
            "los peajes son de la CNMC y los cargos, de una orden ministerial")
    entrada = [f"{n}.yaml" for n in ("contrato", "calendario", "equipos", "flexibilidad", "sensibilidad", "etiquetas")]
    _exigir(all((RAIZ / "plantas" / "referencia" / f).is_file() for f in entrada), "están los seis archivos de la planta")
    return {"python": (versiones[0], versiones[-1]), "tope": numero_es(analista.TOPE_USD, 2), "pruebas": str(pruebas),
            "documentos": documentos, "entrada": entrada, "roturas": len(eval_roturas.ROTURAS)}


def arquitectura(hechos, informe_eval):
    casos = informe_eval["comparadores"][0]["casos"]
    _exigir(len(planes.REGLAS) == 14, "son catorce restricciones")
    _exigir(casos == 12 and informe_eval["comparadores"][0]["pasaron"] == casos, "pasan los doce casos")
    desde, hasta = hechos["python"]
    d = hechos["documentos"]
    cifras = {}
    pie = ("Las piezas del sistema en la fase 1: qué entra, qué calcula el código, dónde está el modelo, quién decide y qué "
           "queda registrado. Todo lo que está en gris ya corre. En dorado, la fase donde entran las herramientas del mercado, "
           "que todavía no existe en el sistema.")
    titulo = "Arquitectura del sistema en la fase 1"
    desc = (f"Cajas por capa. Fuentes abiertas: OMIE, ESIOS y los datos regulados. La planta, en {len(hechos['entrada'])} archivos "
            f"YAML. El código del proyecto, en energia/. El modelo, Claude Haiku, con tope de {hechos['tope']} dólares por "
            f"ejecución. La persona, que decide. La base común, en core/. El registro, en runs/. La calidad: {hechos['pruebas']} "
            f"pruebas sin API, {casos} casos y {hechos['roturas']} roturas. En dorado, por venir: la fase 4.")

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        x, total, lado = s.margen, s.W - 2 * s.margen, s.T * 0.7
        y = 40 if s.e else 42
        for k, (frase, oro) in enumerate((("Hecho: corre hoy", False), ("Por venir", True))):
            xl = x + k * (210 if s.e else 300)
            (s.dorados if oro else s.partes).append(
                caja(xl, y - lado, lado, lado, None if oro else PALETA["secundario"]).replace('rx="10"', 'rx="3"'))
            s.etiqueta(xl + lado + 10, y, frase)
        y += 18 if s.e else 16
        if not s.e:
            for rotulo, frase, oro in (
                    ("Fuentes abiertas", "OMIE, ESIOS, peajes y cargos", False),
                    ("La planta, en YAML", "contrato, equipos, calendario…", False),
                    ("Código del proyecto", "energia/: planes, analista…", False),
                    ("Modelo", f"Claude Haiku, tope US$ {hechos['tope']}", False),
                    ("Persona", "aprueba o rechaza con motivo", False),
                    ("Base común, congelada", "core/: " + ", ".join(BASE[:2]) + "…", False),
                    ("Registro", "runs/: pasos y huellas sha256", False),
                    ("Calidad", f"{hechos['pruebas']} pruebas, {casos} casos, {hechos['roturas']} roturas", False),
                    ("Por venir · fase 4", "las herramientas del mercado", True)):
                y = s.bloque(x, y, total, rotulo, [frase], oro=oro) + 7
            return s.cerrar(y + 6, "arquitectura")
        col, hueco = (total - 24) / 2, 30

        def fila(y, *bloques):
            """Dos cajas a la par, del mismo alto."""
            n = max(len([r for f in b[1] for r in _renglones(f, "etiqueta", s.T, col - 32)]) for b in bloques)
            for k, (rotulo, frases) in enumerate(bloques):
                faltan = n - sum(len(_renglones(f, "etiqueta", s.T, col - 32)) for f in frases)
                _exigir(faltan == 0, f"las cajas de una fila tienen los mismos renglones ({rotulo}: faltan {faltan})")
                s.bloque(x + k * (col + 24), y, col, rotulo, frases)
            return y + s.alto(n)

        medios = (x + col / 2, x + col + 24 + col / 2)
        fin = fila(y, ("Fuentes abiertas", ["OMIE: precios del mercado diario", "ESIOS: intensidad de CO₂ de la red",
                                             "Peajes: resolución de la CNMC", f"Cargos: {d['cargos']}"]),
                   ("La planta, en YAML", ["contrato, calendario, equipos", "flexibilidad: cuánto se puede mover",
                                           "sensibilidad: escenarios", "etiquetas: los nombres"]))
        y = fin + hueco
        for xm in medios:
            s.flecha((xm, fin + 3), (xm, y - 3))
        fin = s.bloque(x, y, total, "Código del proyecto", [
            "energia/: línea de base, planes con catorce restricciones, emisiones,", "analista con su verificador, decisión, sensibilidad y gráficos"])
        y = fin + hueco
        for xm in medios:
            s.flecha((xm, fin + 3), (xm, y - 3))
        fin = fila(y, ("Modelo", ["Claude Haiku, por el SDK de Anthropic", f"Tope por ejecución: US$ {hechos['tope']}"]),
                   ("Persona", ["Aprueba o rechaza con motivo", "Nada se ejecuta sobre un equipo"]))
        fin = fila(fin + 16, ("Registro", ["runs/: run.json y pasos.jsonl", "Huella sha256 de cada entrada"]),
                   ("Calidad", [f"{hechos['pruebas']} pruebas sin API, Python {desde} a {hasta}",
                                f"{casos} casos y {hechos['roturas']} roturas a propósito"]))
        fin = s.bloque(x, fin + 16, total, "Base común, copia congelada", ["core/: " + g._lista_es(list(BASE))])
        fin = s.bloque(x, fin + 16, total, "Por venir · fase 4", ["Las herramientas del mercado: trazas, juicios y, si hace falta, "
                                                                 "un agente con estado"], oro=True, hecho=False)
        return s.cerrar(fin + 24, "arquitectura")

    return {**_dos_formatos(svg), "pie": pie, "cifras": cifras}


def herramientas_por_fase(hechos):
    desde, hasta = hechos["python"]
    pie = ("Dónde entra cada herramienta del mercado. Lo que está en gris apagado y en dorado todavía no existe: entra en la "
           "fase que lo pida, no antes. Candidata quiere decir que se evalúa en esa fase y puede no entrar.")
    titulo = "Las herramientas, por fase"
    desc = ("Cuatro cajas. Hecho, en la fase 1: el SDK de Anthropic con Claude Haiku, pytest y GitHub Actions con Python "
            f"{desde} a {hasta}, y trazas propias. Por venir, en dorado, fase 4: LangFuse; RAGAS o un juez propio, candidata; "
            "LangGraph, solo si hace falta un agente con estado; convenciones de OpenTelemetry, candidatas. Fase 5: ejecución "
            "programada en un entorno alojado. Sin fecha: despliegue dentro de la planta.")
    cuerpo = {
        "escritorio": [
            ("Hecho · fase 1", ["SDK de Anthropic con Claude Haiku: una llamada por día, con tope de gasto",
                                f"pytest y GitHub Actions: pruebas sin API, con Python {desde} a {hasta}",
                                "Trazas propias: run.json y pasos.jsonl en cada ejecución"]),
            ("Por venir · fase 4", ["LangFuse: trazas de cada llamada y evaluación de los juicios",
                                    "RAGAS o un juez con rúbrica propia: calidad de la explicación (candidata)",
                                    "LangGraph: solo si hace falta un agente con estado; se evalúa contra el SDK",
                                    "OpenTelemetry para IA generativa: formato de las trazas (candidato)"]),
            ("Por venir · fase 5", ["Ejecución programada, en un entorno alojado"]),
            ("Por venir · sin fecha", ["Despliegue dentro de la planta"])],
        "celular": [
            ("Hecho · fase 1", ["SDK de Anthropic, Claude Haiku", "pytest y GitHub Actions", "Trazas propias por ejecución"]),
            ("Por venir · fase 4", ["LangFuse: trazas y juicios", "RAGAS o juez propio (candidata)",
                                    "LangGraph, si hace falta estado", "OpenTelemetry (candidato)"]),
            ("Por venir · fase 5", ["Ejecución diaria, alojada"]),
            ("Por venir · sin fecha", ["Despliegue dentro de la planta"])]}

    def svg(formato):
        s = Lienzo(formato, titulo, desc)
        y, fin, hueco = 24 if s.e else 20, None, 30 if s.e else 28
        for rotulo, frases in cuerpo[formato]:
            if fin is not None:
                s.flecha((s.W / 2, fin + 3), (s.W / 2, y - 3))
            fin = s.bloque(s.margen, y, s.W - 2 * s.margen, rotulo, frases, oro="fase 4" in rotulo, hecho=rotulo.startswith("Hecho"))
            y = fin + hueco
        return s.cerrar(fin + (24 if s.e else 20), "herramientas-por-fase")

    return {**_dos_formatos(svg), "pie": pie, "cifras": {}}


# --- 10. herramientas (tabla) ---------------------------------------------------

def herramientas(hechos, recomendaciones, pasos):
    """Textos de Planta, verificados en sus fuentes oficiales. Acá se comprueba solo lo que dicen del repo."""
    _exigir(hechos["python"] == ("3.12", "3.14"), "Python de 3.12 a 3.14")
    _exigir(sum(p["tipo"] == "modelo" for p in pasos) == len(recomendaciones), "una llamada por día")
    columnas = ("herramienta", "que_resuelve", "en_la_fase_1", "cuando_entraria")
    filas = [dict(zip(columnas, f)) for f in (
        ("SDK de Anthropic con Claude Haiku", "Llamar al modelo", "En uso: una llamada por día, con tope de gasto", "Sigue"),
        ("pytest y GitHub Actions", "Pruebas sin API en cada cambio", "En uso, con Python de 3.12 a 3.14", "Sigue"),
        ("LangFuse", "Trazas de cada llamada al modelo y evaluación de sus juicios; se puede alojar en infraestructura propia",
         "No hace falta: cada ejecución guarda sus propias trazas (run.json, pasos.jsonl)",
         "Fase 4, decidida, con el costo de alojarla aprobado antes; alojada dentro de la planta en el despliegue"),
        ("RAGAS", "Evaluación de aplicaciones de IA, con métricas para agentes y uso de herramientas",
         "No hace falta: cada caso tiene respuesta exacta comprobada por código",
         "Candidata en la fase 4, para juzgar la calidad de la explicación, junto a un juez con rúbrica propia"),
        ("LangChain y LangGraph", "Estructura para armar agentes; LangGraph, orquestación con estado",
         "Descartadas: suman una capa entre el código y la llamada que hace más difícil auditar, y el SDK alcanza",
         "LangGraph se evalúa contra el SDK solo si la fase 4 pide un agente con estado"),
        ("Convenciones de OpenTelemetry para IA generativa",
         "Un formato común de trazas que no ata a una herramienta, con convenciones propias para Anthropic", "No se usan",
         "Candidatas para el formato de las trazas desde la fase 4; hoy están en desarrollo, no son estables"))]
    pie = ("Qué herramienta del mercado resuelve qué, por qué no entró en la fase 1 y en qué fase entraría. El criterio es el "
           "mismo para todas: entra cuando una fase lo pide.")
    return {"csv": _tabla(filas), "pie": pie, "cifras": {}}


# --- 6. evaluacion-y-roturas (tabla) --------------------------------------------

COMPRUEBA = {
    "C1": "Precios negativos al mediodía: válidos, sin recortar a cero",
    "C2": "Un día sin precio publicado no se rellena con otro día",
    "C3": "Un fichero de OMIE con la estructura cambiada frena con un error claro",
    "C4": "Una cámara sin margen de temperatura no tiene plan de corte",
    "C5": "Al mediodía de temporada alta, el peaje y el cargo pesan en la decisión",
    "C6": "El fin de semana, el ahorro de las cámaras sale solo del mercado",
    "C7": "Las carretillas de plomo no corren su carga",
    "C8": "La misma entrada da la misma salida, byte a byte",
    "C9": "Un hueco en los datos de emisiones frena, no se rellena",
    "C10": "El verificador rechaza cifras del modelo y exige los marcadores obligatorios",
    "C11": "El rechazo de la persona exige motivo y queda registrado",
    "C12": "Ningún corte en turno; sin esa regla, la persona lo rechaza",
}


def evaluacion(informe_eval, roturas):
    pasan = {c["id"].split("_")[0]: c["pasa"] for c in informe_eval["casos"]}
    _exigir(list(pasan) == list(COMPRUEBA) and all(pasan.values()), "los doce casos pasan")
    _exigir([(r["caso"], r["que_se_rompe"], r["archivo"]) for r in roturas]
            == [(r[0], r[4], r[1]) for r in eval_roturas.ROTURAS], "las roturas son las de energia.eval_roturas")
    _exigir(len(roturas) == 13 and all(r["falla_el_caso"] == "true" for r in roturas),
            "son trece roturas y cada una hace fallar el caso que la vigila")
    filas = [{"caso": r["caso"], "que_comprueba": COMPRUEBA[r["caso"]], "que_rompi": r["que_se_rompe"],
              "que_mas_fallo": r["fallan_ademas"].replace(" ", ", ") or "ninguno"} for r in roturas]
    pie = ("Doce casos, que pasan todos, y trece roturas a propósito: cada una hace fallar el caso que la vigila. El caso doce "
           "lleva dos, porque la segunda mostró un hueco: nadie comprobaba que la restricción de turno viniera activada.")
    _exigir([r["caso"] for r in roturas].count("C12") == 2 and "por defecto" in roturas[-1]["que_se_rompe"],
            "el caso doce lleva dos roturas y la segunda es la del valor por defecto")
    return {"csv": _tabla(filas), "pie": pie, "cifras": {}}


# --- 7. anatomia-de-la-ejecucion (tabla) ----------------------------------------

def anatomia(run, pasos, entradas, tamanos):
    """tamanos: {archivo: bytes} de la carpeta de la recomendación."""
    modelo = [p for p in pasos if p["tipo"] == "modelo"]
    revisiones = [p for p in pasos if "/verificar_" in p["nombre"]]
    resultados = [p for p in pasos if p["nombre"].endswith("/resultado")]
    otros = [p["nombre"] for p in pasos if p not in modelo + revisiones + resultados]
    _exigir(otros == ["verificar_origen", "elegir", "verificar_origen_intacto"], "los pasos de código son los que nombra la tabla")
    _exigir(len(pasos) == run["pasos"] and len(modelo) == len(revisiones) == len(resultados) == len(entradas) == 7,
            "cada día lleva una llamada, una revisión y un resultado")
    tokens = run["tokens"]
    _exigir(sum(p["tokens"]["entrada"] for p in modelo) == tokens["entrada"]
            and sum(p["tokens"]["salida"] for p in modelo) == tokens["salida"]
            and abs(sum(p["costo"] for p in modelo) - run["costo_total"]) < 1e-9, "los tokens y el costo son la suma de las llamadas")
    _exigir(all(e["mensaje"] for e in entradas.values()) and all(p["salida"]["plantilla"] for p in modelo),
            "el mensaje y la respuesta de cada día quedan guardados")
    rechazos = sum(bool(p["salida"]["rechazos"]) for p in revisiones)
    segundos = round((datetime.fromisoformat(run["fin"]) - datetime.fromisoformat(run["inicio"])).total_seconds())
    _exigir(run["tope_usd"] == analista.TOPE_USD and run["costo_total"] < run["tope_usd"], "el costo queda bajo el tope")
    cifras = {"pasos": str(len(pasos)), "llamadas": str(len(modelo)), "segundos": str(segundos),
              "costo": numero_es(run["costo_total"], 4)}
    tope, parte = numero_es(run["tope_usd"], 2), numero_es(run["costo_total"] / run["tope_usd"] * 100, 1)
    filas = [dict(zip(("parte", "quien", "cuanto", "que_queda"), f)) for f in (
        ("Comprobar el origen y elegir el plan", "Código", "2 pasos", "La regla y el plan elegido cada día"),
        ("Escribir la línea", "Modelo", f"{len(modelo)} llamadas, {numero_es(tokens['entrada'])} tokens de entrada y "
                                        f"{numero_es(tokens['salida'])} de salida", "El mensaje, la plantilla, los tokens y el costo"),
        ("Revisar la línea", "Código", f"{len(revisiones)} revisiones, {rechazos} rechazos", "La plantilla y los motivos de rechazo"),
        ("Poner las cifras", "Código", f"{len(resultados)} líneas", "El texto final de cada día"),
        ("Comprobar que nada cambió", "Código", "1 paso", "Las huellas de las entradas, iguales antes y después"),
        ("Costo", "Código", f"US$ {cifras['costo']} de un tope de {tope} ({parte} %)", "run.json"),
        ("Duración", "Código", f"{segundos} segundos", "run.json"),
        ("Archivos", "Código", f"{len(tamanos)} archivos, {numero_es(sum(tamanos.values()) / 1000)} KB", "runs/energia/"))]
    pie = (f"Una semana de recomendaciones: {cifras['pasos']} pasos, {cifras['llamadas']} llamadas al modelo, "
           f"{cifras['segundos']} segundos y {cifras['costo']} dólares. El mensaje que recibió el modelo cada día y lo que "
           "respondió quedan guardados.")
    return {"csv": _tabla(filas), "pie": pie, "cifras": cifras}


# --- 8. reproducibilidad (tabla) ------------------------------------------------

def _plano(dato, ruta=""):
    if isinstance(dato, dict):
        return {k: v for clave, x in dato.items() for k, v in _plano(x, f"{ruta}/{clave}").items()}
    if isinstance(dato, list):
        return {k: v for i, x in enumerate(dato) for k, v in _plano(x, f"{ruta}/{i}").items()}
    return {ruta: dato}


def _cambios(a, b):
    """Claves de informe.json que difieren entre dos ejecuciones."""
    x, y = (_plano(_leer_json(Path(c) / "informe.json")) for c in (a, b))
    return {k for k in x.keys() | y.keys() if x.get(k, _plano) != y.get(k, _plano)}


def _iguales(a, b, archivos):
    for nombre in archivos:
        _exigir((Path(a) / nombre).read_bytes() == (Path(b) / nombre).read_bytes(),
                f"{nombre} sale igual byte a byte en {Path(a).name} y {Path(b).name}")
    return len(archivos)


def reproducibilidad(pares):
    """pares: {linea_base, sensibilidad, graficos_02, evaluacion: (primera, segunda)}."""
    runs = {k: [_leer_json(Path(c) / "run.json") for c in par] for k, par in pares.items()}
    for k, (a, b) in runs.items():
        _exigir(a["inicio"] < b["inicio"], f"{k}: la segunda ejecución es posterior a la primera")

    def datos(carpeta):
        return sorted(p.name for p in Path(carpeta).iterdir() if p.is_file() and p.name not in PROPIOS)

    def salvedad(clave, extra=""):
        cuales = [n for n, r in zip(("la primera", "la segunda"), runs[clave]) if r["version_codigo"]["cambios_sin_commitear"]]
        partes = [extra] if extra else []
        if cuales:
            partes.append(f"{' y '.join(cuales)}, antes de guardar el código")
        frase = "; ".join(partes) or "ninguna"
        return frase[0].upper() + frase[1:]

    filas = []

    def fila(clave, que, resultado, aparte):
        a, b = runs[clave]
        filas.append({"que_se_repitio": que, "primera": _fecha_hora(a["inicio"]), "segunda": _fecha_hora(b["inicio"]),
                      "resultado": resultado, "salvedad": aparte})

    a, b = pares["linea_base"]
    curvas = [n for n in datos(a) if n.startswith("curva_")]
    _exigir(_cambios(a, b) == CAMBIO_V1, "el informe de la línea de base cambia solo en la huella de equipos.yaml")
    fila("linea_base", "Línea de base", f"Las {_iguales(a, b, curvas)} curvas, iguales byte a byte",
         salvedad("linea_base", "el informe cambia en una huella, por una corrección de texto en equipos.yaml"))
    for clave, que in (("sensibilidad", "Sensibilidad"), ("graficos_02", "Gráficos publicados")):
        a, b = pares[clave]
        _exigir(datos(a) == datos(b), f"{clave}: los mismos archivos en las dos ejecuciones")
        fila(clave, que, f"Los {_iguales(a, b, datos(a))} archivos, iguales byte a byte", salvedad(clave))
    a, b = pares["evaluacion"]
    _exigir(_cambios(a, b) <= CAMBIOS_EVAL, "el informe de la evaluación cambia solo en los nombres de carpeta")
    casos = [_leer_json(Path(c) / "informe.json")["comparadores"][0] for c in (a, b)]
    _exigir(all(c["pasaron"] == c["casos"] == 12 for c in casos), "pasan los doce casos las dos veces")
    fila("evaluacion", "Evaluación", "Los 12 casos, con el mismo resultado y el mismo detalle",
         salvedad("evaluacion", "el informe cambia en los nombres de carpeta"))
    pie = ("Qué se corrió dos veces, qué salió igual byte a byte y qué cambió. El registro de cada ejecución lleva su hora, "
           "así que queda fuera de la comparación.")
    return {"csv": _tabla(filas), "pie": pie, "cifras": {}}


# --- cálculo y ejecución ----------------------------------------------------------

# Nombre visible de cada columna de las tablas, para el encabezado y para cada celda apilada en celular
COLUMNAS = {
    "evaluacion-y-roturas": ("Caso", "Qué comprueba", "Qué rompí", "Qué más falló"),
    "anatomia-de-la-ejecucion": ("Parte", "Quién", "Cuánto", "Qué queda guardado"),
    "herramientas": ("Herramienta", "Qué resuelve", "En la fase 1", "Cuándo entraría"),
    "reproducibilidad": ("Qué se repitió", "Primera", "Segunda", "Resultado", "Salvedad"),
}
ENTRADAS = {**g.ENTRADAS_02, "evaluacion": "eval_fase_1", "roturas": eval_roturas.NOMBRE, "graficos_02": g.NOMBRE_02,
            "linea_base_repeticion": "linea_base_v1_repeticion", "sensibilidad_previa": g.sens.NOMBRE,
            "graficos_02_previa": g.NOMBRE_02, "evaluacion_previa": "eval_fase_1"}


def contar_pruebas():
    """Cuántas pruebas sin API hay hoy, contadas por pytest sin correrlas."""
    salida = subprocess.run([sys.executable, "-m", "pytest", "-m", "not api", "--collect-only", "-q", "-p", "no:cacheprovider"],
                            cwd=RAIZ, capture_output=True, text=True, timeout=120)
    cuenta = re.search(r"^(\d+)(?:/\d+)? tests? collected", salida.stdout, re.M)
    if salida.returncode or not cuenta:
        raise GraficosInvalidos(f"pytest no pudo contar las pruebas: {salida.stdout[-300:]}{salida.stderr[-300:]}")
    return int(cuenta.group(1))


def calcular(carpetas, pruebas):
    """Los archivos de las piezas nuevas y su informe, sin escribir nada. carpetas: las claves de ENTRADAS."""
    carpetas = {k: Path(carpetas[k]) for k in ENTRADAS}
    cadena, inf = g.leer_cadena({k: carpetas[k] for k in g.ENTRADAS_02})
    for k in (k for k in ENTRADAS if k not in g.ENTRADAS_02):      # en orden: una resta de claves no lo garantiza
        analista.terminada(carpetas[k], ENTRADAS[k])
        cadena[k] = {"carpeta": g.relativa(carpetas[k]), "huellas": g.huellas(carpetas[k])}
    publicada = _leer_json(carpetas["graficos_02"] / "informe.json")["entradas"]
    _exigir(all(publicada[k] == cadena[k] for k in publicada), "las piezas publicadas salen de la misma cadena")
    planes_, v1 = (RAIZ / cadena[k]["carpeta"] for k in ("planes", "linea_base"))
    _, _, _, curvas, resultados = emisiones_planes.rearmar_planes(planes_)
    _, _, _, con_r14 = planes.calcular_con_movimientos(v1)
    curva, sin, con = curvas[ESCENARIO], resultados[ESCENARIO], con_r14[ESCENARIO]
    base = [f for f in _leer_csv(carpetas["sensibilidad"] / "escenarios.csv")
            if (f["escenario"], f["calendario"], f["r14"]) == ("base", ESCENARIO, "activa")]
    _exigir(len(base) == 1, "la sensibilidad trae el caso base con la restricción de turno")
    _, intensidad = emisiones_planes.leer_red(carpetas["emisiones_red"])
    rec = carpetas["recomendacion"]
    recs, decs = _leer_csv(rec / "recomendaciones.csv"), _leer_csv(carpetas["decision"] / "decisiones.csv")
    pasos = [json.loads(x) for x in (rec / "pasos.jsonl").read_text(encoding="utf-8").splitlines()]
    elegidos, fechas = g.movimientos_elegidos(recs, curva, sin), g.fechas_red(carpetas["emisiones_red"])
    aprobados = [f["dia"] for f in decs if f["veredicto"] == decidir.APRUEBA]
    red = g.red_y_cortes(recs, elegidos, curva, intensidad, inf["emisiones_planes"], aprobados, fechas)
    _exigir((carpetas["graficos_02"] / "red-y-cortes.csv").read_text(encoding="utf-8") == red["csv"],
            "la tabla publicada de la red es la misma")
    filas_red = [dict(zip(red["csv"].splitlines()[0].split(","), f.split(","))) for f in red["csv"].splitlines()[1:]]
    ev = _leer_json(carpetas["evaluacion"] / "informe.json")
    hechos = hechos_del_repo(pruebas)
    r = {k: c["carpeta"] for k, c in cadena.items()}
    piezas = {
        "embudo-de-restricciones": (embudo(sin, con, float(base[0]["ahorro_eur"]), _leer_json(planes_ / "informe.json")),
                                    [f"{r['planes']}/informe.json", f"{r['linea_base']}/curva_{ESCENARIO}.csv",
                                     f"{r['sensibilidad']}/escenarios.csv"]),
        "mapa-de-cortes": (mapa(sin, curva), [f"{r['planes']}/movimientos.csv", f"{r['linea_base']}/curva_{ESCENARIO}.csv"]),
        "precio-y-red": (precio_y_red(recs, elegidos, curva, filas_red, fechas),
                         [f"{r['linea_base']}/curva_{ESCENARIO}.csv", f"{r['emisiones_red']}/intensidad_red.csv",
                          f"{r['graficos_02']}/red-y-cortes.csv", f"{r['recomendacion']}/recomendaciones.csv"]),
        "arquitectura": (arquitectura(hechos, ev), ["energia/", "core/", "regulados/2026/", "plantas/referencia/",
                                                    g.relativa(FLUJO_PYTHON), f"{r['evaluacion']}/informe.json"]),
        "herramientas-por-fase": (herramientas_por_fase(hechos), ["requirements.txt", g.relativa(FLUJO_PYTHON)]),
        "flujo-fase-1": (flujo(_leer_csv(planes_ / "planes.csv"), _leer_json(planes_ / "informe.json"), recs, decs, pasos),
                         [f"{r['planes']}/planes.csv", f"{r['planes']}/informe.json", f"{r['recomendacion']}/recomendaciones.csv",
                          f"{r['decision']}/decisiones.csv"]),
        "verificador": (verificador(ev, recs, pasos), [f"{r['evaluacion']}/informe.json", f"{r['recomendacion']}/pasos.jsonl",
                                                       "energia/analista.py"]),
        "evaluacion-y-roturas": (evaluacion(ev, _leer_csv(carpetas["roturas"] / "roturas.csv")),
                                 [f"{r['evaluacion']}/informe.json", f"{r['roturas']}/roturas.csv"]),
        "anatomia-de-la-ejecucion": (
            anatomia(_leer_json(rec / "run.json"), pasos, _leer_json(rec / "entradas.json"),
                     {p.name: p.stat().st_size for p in rec.iterdir() if p.is_file()}),
            [f"{r['recomendacion']}/run.json", f"{r['recomendacion']}/pasos.jsonl", f"{r['recomendacion']}/entradas.json"]),
        "herramientas": (herramientas(hechos, recs, pasos), ["textos de Planta", "requirements.txt", g.relativa(FLUJO_PYTHON)]),
        "reproducibilidad": (reproducibilidad({
            "linea_base": (v1, carpetas["linea_base_repeticion"]),
            "sensibilidad": (carpetas["sensibilidad_previa"], carpetas["sensibilidad"]),
            "graficos_02": (carpetas["graficos_02_previa"], carpetas["graficos_02"]),
            "evaluacion": (carpetas["evaluacion_previa"], carpetas["evaluacion"])}),
            [r[k] for k in ("linea_base", "linea_base_repeticion", "sensibilidad_previa", "sensibilidad", "graficos_02_previa",
                            "graficos_02", "evaluacion_previa", "evaluacion")]),
    }
    archivos, lista = {}, {}
    for nombre, (p, fuentes) in piezas.items():
        if "escritorio" in p:
            archivos[f"{nombre}.svg"] = p["escritorio"]
            archivos[f"{nombre}-celular.svg"] = p["celular"]
        if "csv" in p:
            archivos[f"{nombre}.csv"] = p["csv"]
        archivos[f"{nombre}-pie.txt"] = p["pie"] + "\n"
        tipo = "tabla" if "escritorio" not in p else "gráfico" if "csv" in p else "diagrama"
        lista[nombre] = {"tipo": tipo, "pie": p["pie"], "cifras": p["cifras"], "fuentes": fuentes}
        if tipo == "tabla":
            lista[nombre]["columnas"] = list(COLUMNAS[nombre])
    informe = {"graficos": NOMBRE, "entradas": cadena, "pruebas_sin_api": pruebas, "lista": lista}
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    g.comprobar_intactas(informe)
    return archivos, informe


def ejecutar(carpetas):
    archivos, informe = calcular(carpetas, contar_pruebas())
    with Corrida(linea="energia", nombre=NOMBRE,
                 entrada={k: e["carpeta"] for k, e in informe["entradas"].items()}) as corrida:
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        g.comprobar_intactas(informe)
        corrida.registrar("verificar_entradas_intactas", "hecho", salida={"intactas": True})
        tipos = Counter(p["tipo"] for p in informe["lista"].values())
        corrida.decision(f"Piezas nuevas del Cuaderno 02: {tipos['gráfico']} gráficos, {tipos['diagrama']} diagramas y "
                         f"{tipos['tabla']} tablas; cada afirmación de los pies, comprobada contra los datos")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Piezas nuevas del Cuaderno 02.")
    for clave, nombre in ENTRADAS.items():
        lector.add_argument(f"--{clave.replace('_', '-')}", type=Path, required=True, metavar="CARPETA",
                            help=f"ejecución {nombre}")
    args = vars(lector.parse_args(argumentos))
    try:
        print(ejecutar(args))
    except DatosInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
