# Planes válidos del nivel A (fase 1): mover las cargas con se_mueve: true contra la línea de base v1.
# Sin modelo de lenguaje: el código enumera los movimientos, verifica cada restricción y calcula el
# ahorro cuarto por cuarto, con mercado, peaje y cargo. La v1 solo se lee; nada se escribe en ella.
# Uso: .venv/bin/python -m energia.planes runs/energia/<linea_base_v1> [--planta-distinta CARPETA]
#      [--permitir-cortes-en-turno]
import argparse
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from core.documentador import Corrida
from energia import yaml_estricto
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos, claves, diccionario, fraccion, numero, texto, trazabilidad
from energia.estilo_graficos import numero_es
from energia.huella_planta import REGISTRO as REGISTRO_TEXTO
from energia.huella_planta import comparar as comparar_planta
from energia.huella_planta import huella as huella8
from energia.indicadores import (
    NO_PUBLICABLE, _redondear, huellas, leer_criterios, leer_v1, relativa, tabla_csv,
)
from energia.linea_base import costo_cuarto
from energia.periodos import cargar_precios
from energia.planta import cargar_planta, reglas_escenario

NOMBRE = "planes_fase_1"
VERSION_LINEA_BASE = "v1"
FLEXIBILIDAD = "flexibilidad.yaml"
CUARTO_H = 0.25
TOL = 1e-9
RESTO = "resto_sin_asignar"

REGLA_PRECIOS = (
    "solo precios publicados al momento de decidir: el mercado diario se publica hacia las 13:00 del "
    "día anterior. El plan de un día usa sus propios precios, y la carga de una noche se decide ese día "
    "a las 13:00, con los precios de esa noche y de la madrugada siguiente. Ninguna ventana usa precios "
    "que todavía no estarían publicados."
)
REGLAS = {
    "R1": "corte de 1 h a horas_max_corte_h",
    "R2": "preenfriamiento pegado antes del corte, a fraccion_preenfriamiento × potencia_kw, que repone "
          "la energía del corte con su penalización",
    "R3": "techo: consigna_c + subida_corte_c_h × horas de corte ≤ limite_legal_c − holgura_c, sin crédito "
          "por el preenfriamiento",
    "R4": "piso: consigna_c − subida_corte_c_h × horas de corte ≥ temperatura_minima_c (preenfriamiento "
          "simétrico)",
    "R5": "preenfriamiento y corte dentro del día local; como máximo un corte por cámara y por día",
    "R6": "carretillas llenas al empezar el turno siguiente",
    "R7": "carga continua, con el perfil de la línea de base (batería de plomo)",
    "R8": "la carga empieza en o después del fin del último turno del día",
    "R9": "en la curva del plan, todo lo que no se mueve es igual a la línea de base, como texto",
    "R10": "energía: carretillas, igual a la línea de base; cámaras, más su penalización",
    "R11": "aditividad: costo de la curva del plan − costo de la línea de base = − suma de los ahorros de "
           "sus movimientos, por componente",
    "R12": "precios publicados: un corte usa solo precios de su día; la carga de la noche, solo los de ese "
           "día y del siguiente",
    "R13": "la carga empieza a más tardar horas_max_espera_carga_h después del fin del último turno",
    "R14": "ningún cuarto del corte cae en horario de producción, salvo que haya inercia medida en turno",
}
REGLAS_CAMARA = ("R1", "R3", "R4", "R5", "R12", "R2", "R14")  # en este orden: el primer rechazo cuenta
REGLAS_CARRETILLAS = ("R8", "R6", "R13", "R12", "R7")
REGLAS_PLAN = ("R9", "R10", "R11")
# R14 está activa salvo que se pida lo contrario. Con R14 activa, informe.json lleva cortes_en_turno =
# PROHIBIDOS. Sin ella no lleva la clave, como las ejecuciones anteriores a R14, que se rearman como texto.
PROHIBIDOS, PERMITIDOS = "prohibidos", "permitidos"
ESQUEMAS = {
    "camara": ("subida_corte_c_h", "temperatura_minima_c", "fraccion_preenfriamiento", "fraccion_corte",
               "penalizacion_energia_pct"),
    "carretillas": ("horas_max_espera_carga_h",),
}
MOTIVO_SIN_CORTE = {
    "R3": "ningún corte cumple el techo de temperatura",
    "R4": "ningún corte cumple el piso de temperatura",
    "R5": "ningún corte entra en el día",
    "R14": "ningún corte queda fuera del horario de producción",
}


class PlanesInvalidos(DatosInvalidos):
    """La entrada de los planes no es la esperada, o un plan no pasa una verificación."""


class FlexibilidadInvalida(DatosInvalidos):
    """flexibilidad.yaml no cumple su esquema o sus reglas."""


# --- flexibilidad -------------------------------------------------------------

def leer_flexibilidad(ruta, planta):
    """Valida flexibilidad.yaml contra la planta: un bloque por cada equipo con se_mueve: true."""
    ruta = Path(ruta)
    E = FlexibilidadInvalida
    try:
        datos = yaml_estricto.leer(ruta)
    except DatosInvalidos as problema:
        raise E(str(problema)) from None
    donde = ruta.name
    claves(datos, donde, ("version", "equipos"), error=E)
    numero(datos, "version", donde, minimo=1, entero=True, error=E)
    bloques = diccionario(datos["equipos"], f"{donde}.equipos", E)
    movibles = {n: eq for n, eq in planta.equipos.equipos.items() if eq["se_mueve"]}
    faltan = [n for n in movibles if n not in bloques]
    sobran = sorted(str(n) for n in bloques if n not in movibles)
    if faltan:
        raise E(f"{donde}.equipos: faltan los equipos que se mueven {faltan}")
    if sobran:
        raise E(f"{donde}.equipos: {sobran} no son equipos con se_mueve: true en la planta")
    marcha = planta.equipos.fraccion_marcha_frio
    parametros, fuentes, supuestos, pendientes = {}, {}, [], []
    for nombre, eq in movibles.items():
        bloque, lugar, tipo = bloques[nombre], f"{donde}.equipos.{nombre}", eq["tipo"]
        diccionario(bloque, lugar, E)
        if tipo not in ESQUEMAS:
            raise E(f"{lugar}: el tipo {tipo!r} no tiene movimientos en la fase 1")
        claves(bloque, lugar, ESQUEMAS[tipo], ("supuesto", "fuente", "pendiente", "nota"), error=E)
        if tipo == "camara":
            numero(bloque, "subida_corte_c_h", lugar, minimo=0, minimo_excluido=True, error=E)
            minima = numero(bloque, "temperatura_minima_c", lugar, error=E)
            if not minima < eq["consigna_c"]:
                raise E(f"{lugar}.temperatura_minima_c: vale {minima} y tiene que quedar por debajo de "
                        f"consigna_c ({eq['consigna_c']})")
            fp = fraccion(bloque, "fraccion_preenfriamiento", lugar, error=E)
            fc = numero(bloque, "fraccion_corte", lugar, minimo=0, maximo=1, error=E)
            numero(bloque, "penalizacion_energia_pct", lugar, minimo=0, maximo=100, error=E)
            if not fc < marcha < fp:
                raise E(f"{lugar}: hace falta fraccion_corte ({fc:g}) < fraccion_marcha del frío "
                        f"({marcha:g}) < fraccion_preenfriamiento ({fp:g})")
        else:
            numero(bloque, "horas_max_espera_carga_h", lugar, minimo=0, maximo=24, error=E)
        if "nota" in bloque:
            texto(bloque, "nota", lugar, error=E)
        s, p = trazabilidad(bloque, lugar, f"flexibilidad.{nombre}", error=E)
        supuestos += s
        pendientes += p
        parametros[nombre] = {k: bloque[k] for k in ESQUEMAS[tipo]}
        fuentes[nombre] = dict(bloque.get("fuente", {}))
    return {"parametros": parametros, "fuentes": fuentes, "supuestos": supuestos, "pendientes": pendientes}


# --- curva de la v1 -----------------------------------------------------------

@dataclass(frozen=True)
class Curva:
    escenario: str
    filas: list              # filas de la v1, como texto
    dias: list               # fecha local de cada cuarto
    rangos: dict             # fecha → (primer índice, último + 1)
    omie: list
    peaje: list
    cargo: list
    periodo: list
    produce: list
    kw: dict                 # columna (equipo o resto) → kW por cuarto
    columnas: tuple          # columnas de potencia, en el orden de la curva


def _curva(escenario, filas):
    columnas = tuple(c[:-3] for c in filas[0] if c.endswith("_kw") and c != "total_kw")
    dias = [datetime.fromisoformat(f["inicio"]).date() for f in filas]
    rangos = {}
    for i, d in enumerate(dias):
        primero, _ = rangos.get(d, (i, i))
        rangos[d] = (primero, i + 1)
    for d, (a, b) in rangos.items():
        if any(dias[i] != d for i in range(a, b)):
            raise PlanesInvalidos(f"curva_{escenario}.csv: el día {d} no está en cuartos seguidos")
    return Curva(
        escenario=escenario, filas=filas, dias=dias, rangos=rangos,
        omie=[float(f["eur_mwh_omie"]) for f in filas],
        peaje=[float(f["peaje_eur_kwh"]) for f in filas],
        cargo=[float(f["cargo_eur_kwh"]) for f in filas],
        periodo=[f["periodo_tarifario"] for f in filas],
        produce=[f["en_produccion"] == "1" for f in filas],
        kw={c: [float(f[f"{c}_kw"]) for f in filas] for c in columnas},
        columnas=columnas,
    )


def _costo(curva, indices, kws):
    """(mercado, peaje, cargo) en euros de una potencia dada en unos cuartos."""
    m = p = c = 0.0
    for i, k in zip(indices, kws):
        a, b, d = costo_cuarto(k * CUARTO_H, curva.omie[i], curva.peaje[i], curva.cargo[i])
        m, p, c = m + a, p + b, c + d
    return m, p, c


# --- movimientos --------------------------------------------------------------

@dataclass(frozen=True)
class Movimiento:
    escenario: str
    dia: object
    equipo: str
    tipo: str                    # corte o carga
    indices: tuple               # cuartos que toca
    kw: tuple                    # potencia nueva en esos cuartos
    inicio_pre: object           # índice del primer cuarto de preenfriamiento, o None
    inicio: int
    fin: int                     # índice del cuarto siguiente al último
    kwh_movidos: float
    kwh_penalizacion: float
    t_alta_c: object
    t_baja_c: object
    recortada: bool
    ahorro: tuple                # (mercado, peaje, cargo)
    costo_v1_eur: float          # de la v1 en los cuartos que toca
    costo_plan_eur: float

    @property
    def ahorro_eur(self):
        return sum(self.ahorro)

    def id(self, curva):
        if self.tipo == "corte":
            return f"{self.equipo}@{curva.filas[self.inicio]['inicio']}/{(self.fin - self.inicio) * CUARTO_H:.2f}h"
        return f"{self.equipo}@{curva.filas[self.inicio]['inicio']}"


def _movimiento(curva, dia, equipo, tipo, indices, kws, **resto):
    base = [curva.kw[equipo][i] for i in indices]
    v1 = _costo(curva, indices, base)
    plan = _costo(curva, indices, kws)
    return Movimiento(escenario=curva.escenario, dia=dia, equipo=equipo, tipo=tipo, indices=tuple(indices),
                      kw=tuple(kws), ahorro=tuple(a - b for a, b in zip(v1, plan)),
                      costo_v1_eur=sum(v1), costo_plan_eur=sum(plan), **resto)


def cortes(curva, nombre, eq, flex, marcha, cortes_en_turno=False):
    """Movimientos válidos de una cámara y rechazos por (día, regla). Un corte por cámara y por día.

    Con cortes_en_turno=True no se aplica R14.
    """
    P = eq["potencia_kw"]
    b = curva.kw[nombre][0]
    if any(abs(k - b) > 1e-6 for k in curva.kw[nombre]) or abs(b - P * marcha) > 1e-6:
        raise PlanesInvalidos(f"curva_{curva.escenario}.csv: {nombre}_kw no es potencia_kw × fraccion_marcha "
                              "constante, como en la línea de base")
    fp, fc = flex["fraccion_preenfriamiento"] * P, flex["fraccion_corte"] * P
    pen = flex["penalizacion_energia_pct"] / 100
    t_max = eq["limite_legal_c"] - eq["holgura_c"]
    max_q = math.floor(eq["horas_max_corte_h"] / CUARTO_H + TOL)
    validos, rechazos = [], Counter()
    for dia, (a, z) in sorted(curva.rangos.items()):
        for d in range(1, max_q + 1):
            horas = d * CUARTO_H
            t_alta = eq["consigna_c"] + flex["subida_corte_c_h"] * horas
            t_baja = eq["consigna_c"] - flex["subida_corte_c_h"] * horas
            reponer = (b - fc) * horas * (1 + pen)              # kWh que el preenfriamiento adelanta
            q_pre = reponer / ((fp - b) * CUARTO_H)             # cuartos de preenfriamiento, con fracción
            n_pre = math.ceil(q_pre - TOL)
            parcial = q_pre - (n_pre - 1)
            for s in range(a, z):
                pre = list(range(s - n_pre, s))
                corte = list(range(s, s + d))
                kws = [b + (fp - b) * parcial] + [fp] * (n_pre - 1) + [fc] * d
                indices = pre + corte
                chequeos = {
                    "R1": 1 - TOL <= horas <= eq["horas_max_corte_h"] + TOL,
                    "R3": t_alta <= t_max + TOL,
                    "R4": t_baja >= flex["temperatura_minima_c"] - TOL,
                    "R5": pre[0] >= a and corte[-1] < z,
                    "R12": lambda: all(curva.dias[i] == dia for i in indices),
                    "R2": lambda: (pre[-1] + 1 == s and all(y == x + 1 for x, y in zip(indices, indices[1:]))
                                   and abs(sum(k - b for k in kws[:n_pre]) * CUARTO_H - reponer) <= TOL),
                    # solo el corte: el preenfriamiento puede caer en turno
                    "R14": lambda: cortes_en_turno or not any(curva.produce[i] for i in corte),
                }
                motivo = _primer_rechazo(chequeos, REGLAS_CAMARA)
                if motivo:
                    rechazos[(dia, motivo)] += 1
                    continue
                validos.append(_movimiento(
                    curva, dia, nombre, "corte", indices, kws, inicio_pre=pre[0], inicio=s, fin=s + d,
                    kwh_movidos=(b - fc) * horas, kwh_penalizacion=(b - fc) * horas * pen,
                    t_alta_c=t_alta, t_baja_c=t_baja, recortada=False))
    return validos, rechazos


def cargas(curva, nombre, flex, planta):
    """Movimientos válidos de la carga de las carretillas (la flota como un bloque) y rechazos."""
    kw = curva.kw[nombre]
    regla = reglas_escenario(planta.equipos, planta.calendario, curva.escenario, planta.festivos_produccion)[0][nombre]
    espera_q = flex["horas_max_espera_carga_h"] / CUARTO_H
    n = len(kw)
    validos, rechazos, ventanas = [], Counter(), {}
    for dia, (a, z) in sorted(curva.rangos.items()):
        en_turno = [i for i in range(a, z) if curva.produce[i]]
        if not en_turno:
            continue
        e = en_turno[-1] + 1                                   # fin del último turno del día
        largo = 0
        while e + largo < n and kw[e + largo] > 0:
            largo += 1
        perfil = kw[e:e + largo]
        if not largo or (e > 0 and kw[e - 1] > 0) or abs(sum(perfil) * CUARTO_H - regla.carga_diaria_kwh) > 1e-4:
            raise PlanesInvalidos(f"curva_{curva.escenario}.csv: la carga de {nombre} del {dia} no es la de "
                                  "la línea de base (empieza al terminar el último turno y repone el día)")
        siguiente = next((i for i in range(e, n) if curva.produce[i]), None)
        tope = siguiente if siguiente is not None else n
        permitidos = {dia, dia + timedelta(days=1)}
        n_validos = 0
        for s in range(e, tope - largo + 1):
            ventana = list(range(s, s + largo))
            chequeos = {
                "R8": s >= e,
                "R6": s + largo <= tope,
                "R13": s - e <= espera_q + TOL,
                "R12": lambda: all(curva.dias[i] in permitidos for i in ventana),
                "R7": lambda: all(y == x + 1 for x, y in zip(ventana, ventana[1:])),
            }
            motivo = _primer_rechazo(chequeos, REGLAS_CARRETILLAS)
            if motivo:
                rechazos[(dia, motivo)] += 1
                continue
            n_validos += 1
            # el movimiento toca la ventana original y la nueva: la carga de la v1 se borra donde no se repite
            nueva = dict(zip(ventana, perfil))
            indices = sorted({*range(e, e + largo), *ventana})
            validos.append(_movimiento(
                curva, dia, nombre, "carga", indices, [nueva.get(i, 0.0) for i in indices],
                inicio_pre=None, inicio=s, fin=s + largo,
                kwh_movidos=sum(perfil) * CUARTO_H, kwh_penalizacion=0.0, t_alta_c=None, t_baja_c=None,
                recortada=siguiente is None))
        ventanas[dia] = n_validos
    return validos, rechazos, ventanas


def _primer_rechazo(chequeos, orden):
    for regla in orden:
        ok = chequeos[regla]
        if callable(ok):
            ok = ok()
        if not ok:
            return regla
    return None


# --- planes y verificación ----------------------------------------------------

def _mejor(movimientos):
    """Mayor ahorro; si hay empate, el que empieza antes y después el más corto."""
    return min(movimientos, key=lambda m: (-m.ahorro_eur, m.inicio, m.fin - m.inicio))


def _costo_curva(curva, kw):
    m = p = c = 0.0
    for i in range(len(curva.filas)):
        a, b, d = costo_cuarto(sum(kw[col][i] for col in curva.columnas) * CUARTO_H,
                               curva.omie[i], curva.peaje[i], curva.cargo[i])
        m, p, c = m + a, p + b, c + d
    return m, p, c


def verificar_plan(curva, movimientos, costo_v1):
    """Arma la curva completa del plan y verifica R9, R10 y R11. Devuelve las reglas verificadas."""
    movidos = {m.equipo for m in movimientos}
    nuevas = {c: list(curva.kw[c]) for c in movidos}
    for m in movimientos:
        for i, k in zip(m.indices, m.kw):
            nuevas[m.equipo][i] = k
    filas = []
    for i, f in enumerate(curva.filas):
        fila = dict(f)
        for c in movidos:
            fila[f"{c}_kw"] = repr(nuevas[c][i])
        filas.append(fila)
    # R9: todo lo que no se mueve, igual como texto
    derivadas = {"total_kw", "kwh", "mercado_eur", "peaje_eur", "cargo_eur", "total_eur"}
    fijas = [k for k in curva.filas[0] if k not in derivadas and k[:-3] not in movidos]
    if any(p[k] != v[k] for p, v in zip(filas, curva.filas) for k in fijas):
        raise PlanesInvalidos("R9: el plan cambia algo que no se mueve")
    kw = {c: (curva.kw[c] if c not in movidos else [float(f[f"{c}_kw"]) for f in filas]) for c in curva.columnas}
    # R10: energía por equipo movido
    for c in movidos:
        esperada = sum(m.kwh_penalizacion for m in movimientos if m.equipo == c)
        real = (sum(kw[c]) - sum(curva.kw[c])) * CUARTO_H
        if abs(real - esperada) > TOL:
            raise PlanesInvalidos(f"R10: la energía de {c} cambia {real} kWh y se esperaban {esperada}")
    # R11: aditividad, por componente
    plan = _costo_curva(curva, kw)
    for j, nombre in enumerate(("mercado", "peaje", "cargo")):
        diferencia = costo_v1[j] - plan[j]
        suma = sum(m.ahorro[j] for m in movimientos)
        if abs(diferencia - suma) > TOL:
            raise PlanesInvalidos(f"R11: ahorro de {nombre} de la curva {diferencia} y suma de movimientos {suma}")
    return list(REGLAS_PLAN)


def planes_del_dia(movimientos_por_equipo):
    """no_mover, solo_<equipo> (mejor movimiento con ahorro > 0) y combinado (todos esos juntos)."""
    planes = [("no_mover", [])]
    elegidos = []
    for equipo, lista in movimientos_por_equipo.items():
        if lista:
            mejor = _mejor(lista)
            if mejor.ahorro_eur > 0:
                planes.append((f"solo_{equipo}", [mejor]))
                elegidos.append(mejor)
    planes.append(("combinado", elegidos))
    return planes


# --- cálculo ------------------------------------------------------------------

def calcular_escenario(curva, planta, flex, costo_semana_v1, criterio, cortes_en_turno=False):
    """Movimientos, planes verificados (R9 a R11) y resumen de la semana de una curva de la v1."""
    marcha = planta.equipos.fraccion_marcha_frio
    movibles = [(n, eq) for n, eq in planta.equipos.equipos.items() if eq["se_mueve"]]
    movimientos, rechazos, ventanas, candidatos = {}, {}, {}, {}
    for nombre, eq in movibles:
        if eq["tipo"] == "camara":
            validos, rech = cortes(curva, nombre, eq, flex["parametros"][nombre], marcha, cortes_en_turno)
        elif eq["tipo"] == "carretillas":
            validos, rech, ventanas[nombre] = cargas(curva, nombre, flex["parametros"][nombre], planta)
        else:
            raise PlanesInvalidos(f"{nombre}: el tipo {eq['tipo']!r} no tiene movimientos en la fase 1")
        movimientos[nombre], rechazos[nombre] = validos, rech
        cuenta = Counter(m.dia for m in validos)
        for (dia, _), k in rech.items():
            cuenta[dia] += k
        candidatos[nombre] = cuenta
    costo_v1 = _costo_curva(curva, curva.kw)
    filas_planes, verificados, combinado_semana = [], 0, []
    for dia, (a, z) in sorted(curva.rangos.items()):
        costo_dia = sum(float(curva.filas[i]["total_eur"]) for i in range(a, z))
        del_dia = {n: [m for m in movimientos[n] if m.dia == dia] for n, _ in movibles}
        for plan, elegidos in planes_del_dia(del_dia):
            verificar_plan(curva, elegidos, costo_v1)
            verificados += 1
            ahorro = [sum(m.ahorro[j] for m in elegidos) for j in range(3)]
            filas_planes.append({
                "escenario": curva.escenario, "dia": dia.isoformat(), "plan": plan,
                "movimientos": ";".join(m.id(curva) for m in elegidos),
                "kwh_penalizacion": sum(m.kwh_penalizacion for m in elegidos),
                "ahorro_mercado_eur": ahorro[0], "ahorro_peaje_eur": ahorro[1], "ahorro_cargo_eur": ahorro[2],
                "ahorro_eur": sum(ahorro), "costo_v1_dia_eur": costo_dia,
                "ahorro_pct_dia": sum(ahorro) / costo_dia * 100, "verificado": True,
            })
            if plan == "combinado":
                combinado_semana += elegidos
    verificar_plan(curva, combinado_semana, costo_v1)          # todos los días juntos
    verificados += 1
    ahorro = [sum(m.ahorro[j] for m in combinado_semana) for j in range(3)]
    umbral_eur = costo_semana_v1 * criterio["umbral_valor_pct"] / 100
    resumen = {
        "costo_semana_v1_eur": costo_semana_v1,
        "ahorro_mercado_eur": ahorro[0], "ahorro_peaje_eur": ahorro[1], "ahorro_cargo_eur": ahorro[2],
        "ahorro_eur": sum(ahorro),
        "ahorro_pct": sum(ahorro) / costo_semana_v1 * 100,
        "umbral_pct": criterio["umbral_valor_pct"],
        "umbral_eur": umbral_eur,
        "alcanza_umbral": sum(ahorro) >= umbral_eur,
        "movimientos": len(combinado_semana),
    }
    resumen["texto_umbral"] = texto_umbral(resumen)
    return {"movimientos": movimientos, "rechazos": rechazos, "ventanas": ventanas, "candidatos": candidatos,
            "planes": filas_planes, "verificados": verificados, "resumen": resumen}


def texto_umbral(r):
    """«ahorro 41,20 € (0,70 % del costo de la semana); umbral 2 % = 118,40 €: no alcanza el umbral»."""
    veredicto = "alcanza el umbral" if r["alcanza_umbral"] else "no alcanza el umbral"
    return (f"ahorro {numero_es(r['ahorro_eur'], 2)} € ({numero_es(r['ahorro_pct'], 2)} % del costo de la "
            f"semana); umbral {numero_es(r['umbral_pct'])} % = {numero_es(r['umbral_eur'], 2)} €: {veredicto}")


def _por_carga(curva, planta, res):
    salida = {}
    for nombre, validos in res["movimientos"].items():
        dias = {}
        for dia in sorted(curva.rangos):
            del_dia = [m for m in validos if m.dia == dia]
            rech = {r: k for (d, r), k in sorted(res["rechazos"][nombre].items()) if d == dia}
            if not del_dia and not rech:
                continue
            info = {"candidatos": res["candidatos"][nombre][dia], "validos": len(del_dia), "rechazos": rech,
                    "mejor_ahorro_eur": _mejor(del_dia).ahorro_eur if del_dia else None}
            if planta.equipos.equipos[nombre]["tipo"] == "camara":
                info["duraciones_validas_h"] = sorted({(m.fin - m.inicio) * CUARTO_H for m in del_dia})
            else:
                info["ventanas"] = res["ventanas"][nombre][dia]
                info["holgura_h"] = (info["ventanas"] - 1) * CUARTO_H if info["ventanas"] else 0.0
                info["ventana_recortada_por_horizonte"] = any(m.recortada for m in del_dia)
            dias[dia.isoformat()] = info
        salida[nombre] = dias
    return salida


def avisos(curvas, planta, flex, resultados, cortes_en_turno=False):
    """Frases fijas, generadas por regla. Las que afirman algo, lo verifican antes."""
    lista = []
    for escenario, res in resultados.items():
        curva = curvas[escenario]
        for nombre, validos in res["movimientos"].items():
            eq = planta.equipos.equipos[nombre]
            if eq["tipo"] == "camara" and not validos:
                motivos = Counter()
                for (_, r), k in res["rechazos"][nombre].items():
                    motivos[r] += k
                principal = min(motivos, key=lambda r: (-motivos[r], r))
                lista.append(f"{escenario}: {nombre}: {MOTIVO_SIN_CORTE.get(principal, 'ningún corte válido')} "
                             f"({principal}); no hay plan con esta cámara")
            if eq["tipo"] == "carretillas":
                cuentas = sorted(set(res["ventanas"][nombre].values()))
                espera = flex["parametros"][nombre]["horas_max_espera_carga_h"]
                if cuentas == [1]:
                    lista.append(
                        f"{escenario}: {nombre}: 1 ventana de carga por noche, la de la línea de base; ahorro 0. "
                        f"horas_max_espera_carga_h = {numero_es(espera)}: "
                        f"{flex['fuentes'][nombre].get('horas_max_espera_carga_h', 'sin fuente')}")
                else:
                    lista.append(f"{escenario}: {nombre}: de {cuentas[0]} a {cuentas[-1]} ventanas de carga por noche")
        for dia, (a, z) in sorted(curva.rangos.items()):
            if any(curva.periodo[i] != "P6" for i in range(a, z)):
                continue
            del_dia = [m for n, v in res["movimientos"].items() if planta.equipos.equipos[n]["tipo"] == "camara"
                       for m in v if m.dia == dia]
            if not del_dia:
                continue
            for m in del_dia:      # en un día todo P6, peaje y cargo solo restan la energía de penalización
                i = m.indices[0]
                if (abs(m.ahorro[1] + m.kwh_penalizacion * curva.peaje[i]) > 1e-9
                        or abs(m.ahorro[2] + m.kwh_penalizacion * curva.cargo[i]) > 1e-9):
                    raise PlanesInvalidos(f"{escenario}, {dia}: un corte en un día todo P6 cambia peaje o cargo "
                                          "más allá de su penalización")
            # con R14 un laborable tiene menos cortes posibles: la comparación solo vale sin ella
            comparacion = "las cámaras tienen los mismos cortes posibles que un laborable, su ahorro"
            sujeto = comparacion if cortes_en_turno else "el ahorro de las cámaras"
            lista.append(f"{escenario}: {dia.isoformat()}: todo P6; {sujeto} sale solo del mercado, y peaje y "
                         "cargo solo restan la energía de penalización")
    if len(resultados) > 1:
        def huella_camaras(res):
            return [(n, m.dia, m.indices, m.kw, m.ahorro) for n, v in res["movimientos"].items()
                    if planta.equipos.equipos[n]["tipo"] == "camara" for m in v]
        todas = [huella_camaras(r) for r in resultados.values()]
        if all(t == todas[0] for t in todas):
            lista.append("cámaras: movimientos y ahorros iguales en todos los escenarios (el frío no depende del "
                         "escenario y los precios son los mismos)")
    return lista


def _fila_movimiento(curva, m):
    f = curva.filas
    return {
        "escenario": curva.escenario, "dia": m.dia.isoformat(), "equipo": m.equipo, "movimiento": m.id(curva),
        "tipo": m.tipo, "inicio_preenfriamiento": f[m.inicio_pre]["inicio"] if m.inicio_pre is not None else "",
        "inicio": f[m.inicio]["inicio"], "fin": f[m.fin - 1]["inicio"],
        "duracion_h": (m.fin - m.inicio) * CUARTO_H, "kwh_movidos": m.kwh_movidos,
        "kwh_penalizacion": m.kwh_penalizacion,
        "t_alta_c": m.t_alta_c if m.t_alta_c is not None else "",
        "t_baja_c": m.t_baja_c if m.t_baja_c is not None else "",
        "ventana_recortada_por_horizonte": m.recortada,
        "costo_v1_eur": m.costo_v1_eur, "costo_plan_eur": m.costo_plan_eur,
        "ahorro_mercado_eur": m.ahorro[0], "ahorro_peaje_eur": m.ahorro[1], "ahorro_cargo_eur": m.ahorro[2],
        "ahorro_eur": m.ahorro_eur,
    }


@dataclass(frozen=True)
class Preparacion:
    """Lo que se lee y se comprueba antes de calcular: la v1, la planta, la flexibilidad y los precios."""
    carpeta_v1: Path
    huellas_v1: dict
    informe_v1: dict
    carpeta_planta: Path
    huellas_planta: dict
    cambios_texto: list
    misma_planta: bool
    planta: object
    ruta_flex: Path
    flex: dict
    regulados: dict              # nombre de archivo → ruta
    curvas: dict                 # escenario → Curva
    criterio: dict


def calcular(carpeta_v1, planta_distinta=None, flexibilidad=None, cortes_en_turno=False):
    """Todo el cálculo, sin escribir nada. Devuelve ({archivo: texto}, informe)."""
    archivos, informe, _, _ = calcular_con_movimientos(carpeta_v1, planta_distinta, flexibilidad, cortes_en_turno)
    return archivos, informe


def preparar(carpeta_v1, planta_distinta=None, flexibilidad=None):
    """Lee y comprueba las entradas. Lo usan calcular_con_movimientos() y energia.sensibilidad."""
    carpeta_v1 = Path(carpeta_v1)
    antes = huellas(carpeta_v1)
    informe_v1, filas = leer_v1(carpeta_v1)

    planta_v1 = RAIZ / informe_v1["planta"]["carpeta"]
    carpeta_planta = Path(planta_distinta) if planta_distinta else planta_v1
    actuales, cambios_texto, misma = comparar_planta(carpeta_planta, informe_v1["planta"]["huellas"])
    if not misma and not planta_distinta:
        raise PlanesInvalidos(
            f"la planta {relativa(carpeta_planta)} no es la de la línea de base {VERSION_LINEA_BASE} "
            f"(huellas {actuales} contra {informe_v1['planta']['huellas']}, y el cambio no es uno de solo "
            f"texto registrado en {REGISTRO_TEXTO}). Para probar un cambio, usá --planta-distinta; el informe "
            "queda marcado como no publicable.")
    planta = cargar_planta(carpeta_planta)
    ruta_flex = Path(flexibilidad) if flexibilidad else carpeta_planta / FLEXIBILIDAD
    flex = leer_flexibilidad(ruta_flex, planta)

    rutas = {Path(r).name: RAIZ / r for r in informe_v1["regulados"]}
    peajes, cargos = cargar_precios(rutas["peajes_6.1TD.yaml"]), cargar_precios(rutas["cargos.yaml"])
    curvas = {e: _curva(e, f) for e, f in filas.items()}
    for e, curva in curvas.items():
        for i, p in enumerate(curva.periodo):
            if abs(curva.peaje[i] - peajes.valores[p]) > 1e-9 or abs(curva.cargo[i] - cargos.valores[p]) > 1e-9:
                raise PlanesInvalidos(f"curva_{e}.csv, {curva.filas[i]['inicio']}: peaje o cargo no coinciden "
                                      "con regulados")
    return Preparacion(carpeta_v1=carpeta_v1, huellas_v1=antes, informe_v1=informe_v1, carpeta_planta=carpeta_planta,
                       huellas_planta=actuales, cambios_texto=cambios_texto, misma_planta=misma, planta=planta,
                       ruta_flex=ruta_flex, flex=flex, regulados=rutas, curvas=curvas, criterio=leer_criterios())


def calcular_con_movimientos(carpeta_v1, planta_distinta=None, flexibilidad=None, cortes_en_turno=False):
    """Como calcular(), y además devuelve las curvas y los resultados por escenario, con sus movimientos.

    Lo usan los pasos que se apoyan en los planes sin recalcular sus euros (energia.emisiones_planes).
    R14 (no cortar en turno) está activa por defecto; cortes_en_turno=True la desactiva.
    """
    prep = preparar(carpeta_v1, planta_distinta, flexibilidad)
    carpeta_v1, antes, informe_v1 = prep.carpeta_v1, prep.huellas_v1, prep.informe_v1
    carpeta_planta, actuales, misma = prep.carpeta_planta, prep.huellas_planta, prep.misma_planta
    cambios_texto, planta, ruta_flex, flex = prep.cambios_texto, prep.planta, prep.ruta_flex, prep.flex
    rutas, curvas, criterio = prep.regulados, prep.curvas, prep.criterio

    resultados = {e: calcular_escenario(c, planta, flex, informe_v1["escenarios"][e]["costo_eur"]["total"], criterio,
                                       cortes_en_turno)
                  for e, c in curvas.items()}
    lista_avisos = avisos(curvas, planta, flex, resultados, cortes_en_turno)

    movimientos, planes, rechazados, restricciones = [], [], [], {}
    for regla, texto_regla in REGLAS.items():
        if regla == "R14" and cortes_en_turno:
            continue
        restricciones[regla] = ({"texto": texto_regla, "verificadas": 0, "fallidas": 0} if regla in REGLAS_PLAN
                                else {"texto": texto_regla, "evaluadas": 0, "rechazos": 0})
    for e, res in resultados.items():
        curva = curvas[e]
        for nombre, validos in res["movimientos"].items():
            orden = REGLAS_CAMARA if planta.equipos.equipos[nombre]["tipo"] == "camara" else REGLAS_CARRETILLAS
            total = sum(res["candidatos"][nombre].values())
            # cada candidato pasa las reglas en orden hasta el primer rechazo
            quedan = total
            for regla in orden:
                if regla not in restricciones:
                    continue
                rech = sum(k for (_, r), k in res["rechazos"][nombre].items() if r == regla)
                restricciones[regla]["evaluadas"] += quedan
                restricciones[regla]["rechazos"] += rech
                quedan -= rech
            movimientos += [_fila_movimiento(curva, m) for m in validos]
            rechazados += [{"escenario": e, "dia": d.isoformat(), "equipo": nombre, "regla": r, "candidatos": k}
                           for (d, r), k in sorted(res["rechazos"][nombre].items())]
        planes += res["planes"]
        for regla in REGLAS_PLAN:
            # una falla frena la ejecución con PlanesInvalidos: si se llega acá, fallidas es 0
            restricciones[regla]["verificadas"] += res["verificados"]

    archivos = {
        "movimientos.csv": tabla_csv(movimientos),
        "planes.csv": tabla_csv(planes),
        "rechazados.csv": tabla_csv(rechazados) if rechazados else "escenario,dia,equipo,regla,candidatos\n",
    }
    informe = _redondear({
        "planes": NOMBRE,
        "publicable": misma,
        "marca": None if misma else NO_PUBLICABLE,
        "linea_base": {"version": VERSION_LINEA_BASE, "carpeta": relativa(carpeta_v1), "huellas": antes},
        "planta": {"carpeta": relativa(carpeta_planta), "huellas": actuales, "igual_a_la_linea_base": misma,
                   "cambios_texto": cambios_texto},
        "flexibilidad": {"archivo": relativa(ruta_flex), "huella": huella8(ruta_flex),
                         "parametros": flex["parametros"]},
        "se_mueven": {"equipos": [n for n, eq in planta.equipos.equipos.items() if eq["se_mueve"]],
                      "fuente": f"{relativa(carpeta_planta)}/equipos.yaml, campo se_mueve"},
        "regulados": {relativa(r): huella8(r) for r in rutas.values()},
        "criterio_umbral": {**criterio, "archivo": relativa(RAIZ / "evals" / "energia" / "criterios_fase_1.yaml")},
        "regla_precios": REGLA_PRECIOS,
        **({} if cortes_en_turno else {"cortes_en_turno": PROHIBIDOS}),
        "resumen": {e: r["resumen"] for e, r in resultados.items()},
        "por_carga": {e: _por_carga(curvas[e], planta, r) for e, r in resultados.items()},
        "restricciones": restricciones,
        "avisos": lista_avisos,
        "supuestos": list(planta.supuestos) + list(flex["supuestos"]),
        "pendientes": list(planta.pendientes) + list(flex["pendientes"]),
    })
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    if huellas(carpeta_v1) != antes:
        raise PlanesInvalidos(f"{relativa(carpeta_v1)} cambió durante el cálculo")
    return archivos, informe, curvas, resultados


# --- ejecución ----------------------------------------------------------------

def cortes_permitidos(informe):
    """True si el informe de planes se calculó sin R14. Sin la clave, sin R14: así son los anteriores a ella."""
    valor = informe.get("cortes_en_turno", PERMITIDOS)
    if valor not in (PROHIBIDOS, PERMITIDOS):
        raise PlanesInvalidos(f"informe.json: cortes_en_turno vale {valor!r} y tiene que ser {PROHIBIDOS!r} o "
                              f"{PERMITIDOS!r}")
    return valor == PERMITIDOS


def decision(informe):
    partes = [f"{e}: {r['texto_umbral']}" for e, r in informe["resumen"].items()]
    estado = "inactiva: cortes en turno permitidos" if cortes_permitidos(informe) else "activa: sin cortes en turno"
    texto_decision = "Planes fase 1. " + "; ".join(partes) + f". R14 {estado}"
    return texto_decision if informe["publicable"] else f"{NO_PUBLICABLE.upper()}. {texto_decision}"


def ejecutar(carpeta_v1, planta_distinta=None, cortes_en_turno=False):
    archivos, informe = calcular(carpeta_v1, planta_distinta, cortes_en_turno=cortes_en_turno)
    entrada = {"linea_base": informe["linea_base"]["carpeta"], "planta": informe["planta"]["carpeta"],
               "flexibilidad": informe["flexibilidad"]["archivo"], "publicable": informe["publicable"],
               "cortes_en_turno": PERMITIDOS if cortes_en_turno else PROHIBIDOS}
    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada) as corrida:
        corrida.registrar("leer_linea_base", "hecho", salida={
            "carpeta": informe["linea_base"]["carpeta"], "archivos": len(informe["linea_base"]["huellas"])})
        corrida.registrar("leer_flexibilidad", "hecho", salida={
            "archivo": informe["flexibilidad"]["archivo"], "huella": informe["flexibilidad"]["huella"]})
        for escenario, por_carga in informe["por_carga"].items():
            corrida.registrar(f"enumerar_{escenario}", "hecho", salida={
                n: {"validos": sum(d["validos"] for d in dias.values()),
                    "candidatos": sum(d["candidatos"] for d in dias.values())} for n, dias in por_carga.items()})
        corrida.registrar("verificar_planes", "hecho", salida={
            r: informe["restricciones"][r] for r in REGLAS_PLAN})
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        if huellas(Path(carpeta_v1)) != informe["linea_base"]["huellas"]:
            raise PlanesInvalidos("la carpeta de la línea de base cambió")
        corrida.registrar("verificar_linea_base_intacta", "hecho", salida={"huellas_iguales": True})
        corrida.decision(decision(informe))
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Planes válidos del nivel A contra la línea de base v1.")
    lector.add_argument("linea_base", type=Path, help="carpeta de la ejecución linea_base_v1")
    lector.add_argument("--planta-distinta", type=Path, default=None,
                        help="planta distinta de la de la v1; el informe queda marcado como no publicable")
    lector.add_argument("--permitir-cortes-en-turno", action="store_true",
                        help="desactiva R14: admite cortes de cámara en horario de producción")
    args = lector.parse_args(argumentos)
    try:
        print(ejecutar(args.linea_base, args.planta_distinta, args.permitir_cortes_en_turno))
    except DatosInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
