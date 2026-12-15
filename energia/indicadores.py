# Indicadores de la línea de base v1 para el Cuaderno 01.
# Solo lee la ejecución de la v1 (nada se escribe en ella) y calcula; toda cifra del Cuaderno sale de acá.
# Uso: .venv/bin/python -m energia.indicadores runs/energia/<linea_base_v1> [--planta-distinta CARPETA]
import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from core.documentador import Corrida
from energia import yaml_estricto
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos, claves, numero, texto
from energia.grafico_linea_base import numero_es
from energia.huella_planta import REGISTRO as REGISTRO_TEXTO
from energia.huella_planta import comparar as comparar_planta
from energia.periodos import PERIODOS, cargar_precios
from energia.planta import cargar_planta

NOMBRE = "indicadores_linea_base_v1"
VERSION_LINEA_BASE = "v1"
CRITERIOS = RAIZ / "evals" / "energia" / "criterios_fase_1.yaml"
CUARTO_H = 0.25
RESTO = "resto_sin_asignar"
REGLA_OPORTUNIDAD = "cuarto de hora: mínimo del día; si hay empate, el primero en el tiempo"
NO_PUBLICABLE = "no publicable: planta distinta de la línea de base"


class IndicadoresInvalidos(DatosInvalidos):
    """La entrada de los indicadores no es la esperada."""


# --- entradas ---------------------------------------------------------------

def _sha(ruta):
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def relativa(ruta):
    ruta = Path(ruta).resolve()
    try:
        return ruta.relative_to(RAIZ).as_posix()
    except ValueError:
        return ruta.as_posix()


def huellas(carpeta):
    """sha256 de cada archivo de la carpeta (sin subcarpetas)."""
    return {p.name: _sha(p) for p in sorted(Path(carpeta).iterdir()) if p.is_file()}


def leer_criterios(ruta=CRITERIOS):
    datos = yaml_estricto.leer(ruta)
    donde = Path(ruta).name
    claves(datos, donde, ("version", "umbral_valor"), error=IndicadoresInvalidos)
    numero(datos, "version", donde, minimo=1, entero=True, error=IndicadoresInvalidos)
    umbral = datos["umbral_valor"]
    lugar = f"{donde}.umbral_valor"
    claves(umbral, lugar, ("umbral_valor_pct", "fuente", "estado"), error=IndicadoresInvalidos)
    numero(umbral, "umbral_valor_pct", lugar, minimo=0, maximo=100, minimo_excluido=True,
           error=IndicadoresInvalidos)
    texto(umbral, "fuente", lugar, error=IndicadoresInvalidos)
    texto(umbral, "estado", lugar, error=IndicadoresInvalidos)
    return dict(umbral)


def leer_v1(carpeta):
    """informe.json y las curvas de la v1, validados."""
    carpeta = Path(carpeta)
    try:
        informe = json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise IndicadoresInvalidos(f"{relativa(carpeta)}: no tiene informe.json") from None
    if informe.get("linea_base") != VERSION_LINEA_BASE:
        raise IndicadoresInvalidos(
            f"{relativa(carpeta)}: se esperaba la línea de base {VERSION_LINEA_BASE} "
            f"y es {informe.get('linea_base')!r}")
    curvas = {}
    for escenario in informe["escenarios"]:
        texto_csv = (carpeta / f"curva_{escenario}.csv").read_text(encoding="utf-8")
        filas = list(csv.DictReader(io.StringIO(texto_csv)))
        if not filas:
            raise IndicadoresInvalidos(f"curva_{escenario}.csv está vacía")
        curvas[escenario] = filas
    return informe, curvas


# --- indicadores ------------------------------------------------------------

def _equipos_de(filas):
    return [c[:-3] for c in filas[0] if c.endswith("_kw") and c != "total_kw"]


def _costos(filas, columna):
    """(kWh, mercado, peaje, cargo) de una columna de potencia de la curva."""
    kwh = mercado = peaje = cargo = 0.0
    for f in filas:
        e = float(f[columna]) * CUARTO_H
        kwh += e
        mercado += e * float(f["eur_mwh_omie"]) / 1000
        peaje += e * float(f["peaje_eur_kwh"])
        cargo += e * float(f["cargo_eur_kwh"])
    return kwh, mercado, peaje, cargo


def _fila(base, kwh, mercado, peaje, cargo, total_kwh, total_eur):
    costo = mercado + peaje + cargo
    return {**base, "energia_kwh": kwh, "energia_pct": kwh / total_kwh * 100,
            "mercado_eur": mercado, "peaje_eur": peaje, "cargo_eur": cargo,
            "costo_eur": costo, "costo_pct": costo / total_eur * 100}


def por_equipo(escenario, filas, movibles):
    datos = {e: _costos(filas, f"{e}_kw") for e in _equipos_de(filas)}
    total_kwh = sum(d[0] for d in datos.values())
    total_eur = sum(sum(d[1:]) for d in datos.values())
    salida = []
    for equipo, (kwh, m, p, c) in datos.items():
        mueve = "no es equipo" if equipo == RESTO else ("sí" if equipo in movibles else "no")
        salida.append(_fila({"escenario": escenario, "equipo": equipo, "se_mueve": mueve},
                            kwh, m, p, c, total_kwh, total_eur))
    return salida


def movible(escenario, filas_equipo):
    total_kwh = sum(f["energia_kwh"] for f in filas_equipo)
    total_eur = sum(f["costo_eur"] for f in filas_equipo)
    salida = []
    for grupo, cumple in (("se mueve", lambda f: f["se_mueve"] == "sí"),
                          ("no se mueve", lambda f: f["se_mueve"] != "sí")):
        elegidas = [f for f in filas_equipo if cumple(f)]
        salida.append(_fila({"escenario": escenario, "grupo": grupo},
                            sum(f["energia_kwh"] for f in elegidas),
                            sum(f["mercado_eur"] for f in elegidas),
                            sum(f["peaje_eur"] for f in elegidas),
                            sum(f["cargo_eur"] for f in elegidas), total_kwh, total_eur))
    return salida


def por_periodo(escenario, filas):
    acumulado = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for f in filas:
        a = acumulado[f["periodo_tarifario"]]
        a[0] += float(f["kwh"])
        a[1] += float(f["mercado_eur"])
        a[2] += float(f["peaje_eur"])
        a[3] += float(f["cargo_eur"])
    raros = set(acumulado) - set(PERIODOS)
    if raros:
        raise IndicadoresInvalidos(f"curva_{escenario}.csv trae periodos desconocidos: {sorted(raros)}")
    total_kwh = sum(a[0] for a in acumulado.values())
    total_eur = sum(sum(a[1:]) for a in acumulado.values())
    return [_fila({"escenario": escenario, "periodo": p}, *acumulado[p], total_kwh, total_eur)
            for p in PERIODOS]


def peaje_cargo(peajes, cargos):
    p6 = (peajes.valores["P6"] + cargos.valores["P6"]) * 1000
    return [{"periodo": p, "peaje_eur_mwh": peajes.valores[p] * 1000,
             "cargo_eur_mwh": cargos.valores[p] * 1000,
             "peaje_mas_cargo_eur_mwh": (peajes.valores[p] + cargos.valores[p]) * 1000,
             "diferencia_con_p6_eur_mwh": (peajes.valores[p] + cargos.valores[p]) * 1000 - p6}
            for p in PERIODOS]


def oportunidad(filas):
    """Por día: el cuarto de hora con OMIE más bajo y el de precio total más bajo (empate: el primero)."""
    dias = defaultdict(list)
    for f in filas:
        dias[datetime.fromisoformat(f["inicio"]).date()].append(f)
    salida = []
    for dia, lista in sorted(dias.items()):
        a = min(lista, key=lambda f: float(f["eur_mwh_omie"]))       # min() se queda con el primero
        b = min(lista, key=lambda f: float(f["eur_mwh_total"]))
        salida.append({
            "dia": dia.isoformat(),
            "inicio_min_omie": a["inicio"], "omie_eur_mwh": float(a["eur_mwh_omie"]),
            "total_eur_mwh": float(a["eur_mwh_total"]), "periodo": a["periodo_tarifario"],
            "inicio_min_total": b["inicio"], "omie_eur_mwh_2": float(b["eur_mwh_omie"]),
            "total_eur_mwh_2": float(b["eur_mwh_total"]), "periodo_2": b["periodo_tarifario"],
            "coinciden": a["inicio"] == b["inicio"],
        })
    return salida


def umbral(escenario, costo_semana, costo_movible, criterio):
    pct = criterio["umbral_valor_pct"]
    eur = costo_semana * pct / 100
    return {"escenario": escenario, "costo_semana_eur": costo_semana, "umbral_pct": pct,
            "umbral_eur": eur, "costo_movible_eur": costo_movible,
            "ahorro_necesario_pct": eur / costo_movible * 100}


# --- salidas ----------------------------------------------------------------

def _valor(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:.6f}"
    return v


def tabla_csv(filas):
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(list(filas[0]))
    for f in filas:
        escritor.writerow([_valor(v) for v in f.values()])
    return salida.getvalue()


def _redondear(x):
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, dict):
        return {k: _redondear(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_redondear(v) for v in x]
    return x


def calcular(carpeta_v1, planta_distinta=None):
    """Todo el cálculo, sin escribir nada. Devuelve ({archivo: texto}, informe)."""
    carpeta_v1 = Path(carpeta_v1)
    antes = huellas(carpeta_v1)
    informe_v1, curvas = leer_v1(carpeta_v1)

    planta_v1 = RAIZ / informe_v1["planta"]["carpeta"]
    carpeta_planta = Path(planta_distinta) if planta_distinta else planta_v1
    actuales, cambios_texto, misma_planta = comparar_planta(carpeta_planta, informe_v1["planta"]["huellas"])
    if not misma_planta and not planta_distinta:
        raise IndicadoresInvalidos(
            f"la planta {relativa(carpeta_planta)} no es la de la línea de base {VERSION_LINEA_BASE} "
            f"(huellas {actuales} contra {informe_v1['planta']['huellas']}, y el cambio no es uno de "
            f"solo texto registrado en {REGISTRO_TEXTO}). La curva de la v1 se "
            "calculó con esa planta: mezclar versiones da una cifra que no es de ninguna. Para probar "
            "un cambio, usá --planta-distinta; el informe queda marcado como no publicable."
        )
    planta = cargar_planta(carpeta_planta)
    movibles = [n for n, eq in planta.equipos.equipos.items() if eq["se_mueve"]]

    rutas = {Path(r).name: RAIZ / r for r in informe_v1["regulados"]}
    peajes, cargos = cargar_precios(rutas["peajes_6.1TD.yaml"]), cargar_precios(rutas["cargos.yaml"])
    for escenario, filas in curvas.items():
        for f in filas:
            p = f["periodo_tarifario"]
            if (abs(float(f["peaje_eur_kwh"]) - peajes.valores[p]) > 1e-9
                    or abs(float(f["cargo_eur_kwh"]) - cargos.valores[p]) > 1e-9):
                raise IndicadoresInvalidos(
                    f"curva_{escenario}.csv, {f['inicio']}: peaje o cargo no coinciden con regulados")
    criterio = leer_criterios()

    equipos, grupos, periodos, umbrales = [], [], [], []
    for escenario, filas in curvas.items():
        filas_equipo = por_equipo(escenario, filas, movibles)
        filas_grupo = movible(escenario, filas_equipo)
        equipos += filas_equipo
        grupos += filas_grupo
        periodos += por_periodo(escenario, filas)
        umbrales.append(umbral(escenario, sum(f["costo_eur"] for f in filas_equipo),
                               filas_grupo[0]["costo_eur"], criterio))
    primera = next(iter(curvas.values()))
    if any([f["eur_mwh_omie"], f["eur_mwh_total"]] != [g["eur_mwh_omie"], g["eur_mwh_total"]]
           for filas in curvas.values() for f, g in zip(filas, primera)):
        raise IndicadoresInvalidos("los precios de las curvas de la v1 no son iguales entre escenarios")
    oportunidades = oportunidad(primera)
    tabla_pc = peaje_cargo(peajes, cargos)

    archivos = {
        "equipos.csv": tabla_csv(equipos),
        "movible.csv": tabla_csv(grupos),
        "periodos.csv": tabla_csv(periodos),
        "peaje_cargo.csv": tabla_csv(tabla_pc),
        "oportunidad.csv": tabla_csv(oportunidades),
        "umbral.csv": tabla_csv(umbrales),
    }
    informe = _redondear({
        "indicadores": NOMBRE,
        "publicable": misma_planta,
        "marca": None if misma_planta else NO_PUBLICABLE,
        "linea_base": {"version": VERSION_LINEA_BASE, "carpeta": relativa(carpeta_v1), "huellas": antes},
        "planta": {"carpeta": relativa(carpeta_planta), "huellas": actuales,
                   "igual_a_la_linea_base": misma_planta, "cambios_texto": cambios_texto},
        "se_mueven": {"equipos": movibles, "fuente": f"{relativa(carpeta_planta)}/equipos.yaml, campo se_mueve"},
        "regulados": {relativa(r): _sha(r)[:8] for r in rutas.values()},
        "criterio_umbral": {**criterio, "archivo": relativa(CRITERIOS)},
        "regla_oportunidad": REGLA_OPORTUNIDAD,
        "por_equipo": equipos,
        "movible": grupos,
        "por_periodo": periodos,
        "peaje_cargo": tabla_pc,
        "oportunidad": oportunidades,
        "umbral": umbrales,
    })
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    if huellas(carpeta_v1) != antes:
        raise IndicadoresInvalidos(f"{relativa(carpeta_v1)} cambió durante el cálculo")
    return archivos, informe


def decision(informe):
    g = informe["movible"][0]
    u = informe["umbral"][0]
    texto_decision = (
        f"Indicadores de la línea de base {VERSION_LINEA_BASE}: se mueve el {numero_es(g['energia_pct'], 2)} % "
        f"de la energía ({numero_es(g['costo_pct'], 2)} % del costo); umbral "
        f"{numero_es(u['umbral_pct'])} % = {numero_es(u['umbral_eur'], 2)} € ({u['escenario']})"
    )
    return texto_decision if informe["publicable"] else f"{NO_PUBLICABLE.upper()}. {texto_decision}"


def ejecutar(carpeta_v1, planta_distinta=None):
    archivos, informe = calcular(carpeta_v1, planta_distinta)
    entrada = {"linea_base": informe["linea_base"]["carpeta"], "planta": informe["planta"]["carpeta"],
               "publicable": informe["publicable"]}
    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada) as corrida:
        corrida.registrar("leer_linea_base", "hecho", salida={
            "carpeta": informe["linea_base"]["carpeta"], "archivos": len(informe["linea_base"]["huellas"])})
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        if huellas(Path(carpeta_v1)) != informe["linea_base"]["huellas"]:
            raise IndicadoresInvalidos("la carpeta de la línea de base cambió")
        corrida.registrar("verificar_linea_base_intacta", "hecho", salida={"huellas_iguales": True})
        corrida.decision(decision(informe))
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Indicadores de la línea de base v1.")
    lector.add_argument("linea_base", type=Path, help="carpeta de la ejecución linea_base_v1")
    lector.add_argument("--planta-distinta", type=Path, default=None,
                        help="planta distinta de la de la v1; el informe queda marcado como no publicable")
    args = lector.parse_args(argumentos)
    try:
        print(ejecutar(args.linea_base, args.planta_distinta))
    except IndicadoresInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
