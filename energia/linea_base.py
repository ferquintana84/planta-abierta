# Línea de base: el consumo de siempre de la planta, cuarto de hora por cuarto de hora, con su costo.
# Se calcula una vez por versión y se guarda; todo ahorro futuro se mide contra ella.
# Reglas de consumo: energia.planta.reglas_escenario (las mismas del balance anual).
# Uso: .venv/bin/python -m energia.linea_base runs/energia/<ejecucion_de_precios> [--repetir]
import argparse
import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.documentador import Corrida
from energia import grafico_linea_base, yaml_estricto
from energia.grafico_linea_base import numero_es
from energia.bajar_precios import _csv as csv_precios   # mismo formato que la ejecución de precios
from energia.calendario import RAIZ, es_produccion
from energia.campos import DatosInvalidos, claves, texto
from energia.huella_planta import comparar as comparar_planta
from energia.omie import leer_marginalpdbc
from energia.periodos import cargar_periodos, cargar_precios, periodo
from energia.planta import cargar_planta, reglas_escenario

VERSION = "v1"
NOMBRE = f"linea_base_{VERSION}"
MINUTOS = 15
CUARTO_H = MINUTOS / 60
CABECERA_PRECIOS = ["inicio", "minutos", "eur_mwh", "dia", "periodo", "fichero"]
COMPONENTES = RAIZ / "regulados" / "componentes_precio.yaml"
# Los tres términos que calcula costo_cuarto(); los excluidos viven en COMPONENTES
INCLUIDOS = [
    "mercado diario de OMIE",
    "peaje de energía por periodo",
    "cargo de energía por periodo",
]
SUPUESTOS = [
    "linea_base.hora_oficial_europe_madrid",
    "linea_base.camaras_consigna_fija_sin_preenfriamiento_ni_cortes",
    "linea_base.carretillas_cargan_al_terminar_el_ultimo_turno",
    "linea_base.resto_sin_asignar_plano",
]
PENDIENTES = ["linea_base.energia_por_pale: el inventario no tiene palés"]
# sha256 de los dos archivos del lector de OMIE tal como quedaron en el commit 5d5f2e8 del repo de desarrollo,
# el que los versionó (sacados el 11 dic 2026). Ese commit no está en el repo público: ver docs/energia/procedencia.md.
# Se compara por huella y sin git; la clave del informe conserva el nombre lector_igual_a_5d5f2e8.
LECTOR_5D5F2E8 = {
    "energia/omie.py": "18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32",
    "energia/bajar_precios.py": "f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a",
}
CARRETILLAS_SIN_FUENTE = ("capacidad_util_kwh", "cargador_kw", "rendimiento_carga")


class LineaBaseInvalida(DatosInvalidos):
    """Una entrada de la línea de base no tiene la forma esperada."""


@dataclass(frozen=True)
class PrecioCuarto:
    inicio: datetime        # con zona
    eur_mwh: float


@dataclass(frozen=True)
class Cuarto:
    inicio: datetime                # Europe/Madrid
    en_produccion: bool
    periodo: str                    # P1..P6, de energia.periodos.periodo
    eur_mwh: float                  # OMIE
    peaje_eur_kwh: float
    cargo_eur_kwh: float
    kw: dict                        # por equipo, en el orden de equipos.yaml
    resto_kw: float
    total_kw: float
    kwh: float
    mercado_eur: float
    peaje_eur: float
    cargo_eur: float
    total_eur: float


# --- entradas ---------------------------------------------------------------

def huella(ruta):
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def relativa(ruta):
    ruta = Path(ruta).resolve()
    try:
        return ruta.relative_to(RAIZ).as_posix()
    except ValueError:
        return ruta.as_posix()


def leer_precios(ruta):
    """Lee el CSV normalizado de precios. Nunca usa la columna "periodo" (es el cuarto de hora de OMIE)."""
    ruta = Path(ruta)
    texto_csv = ruta.read_text(encoding="utf-8")
    filas = list(csv.reader(io.StringIO(texto_csv)))
    if not filas or filas[0] != CABECERA_PRECIOS:
        raise LineaBaseInvalida(f"{ruta.name}: la cabecera tiene que ser {CABECERA_PRECIOS}")
    precios = []
    for numero, fila in enumerate(filas[1:], start=2):
        if len(fila) != len(CABECERA_PRECIOS):
            raise LineaBaseInvalida(f"{ruta.name}, línea {numero}: se esperaban 6 columnas")
        inicio_txt, minutos, eur_mwh = fila[0], fila[1], fila[2]
        if minutos != str(MINUTOS):
            raise LineaBaseInvalida(f"{ruta.name}, línea {numero}: minutos tiene que ser 15 y es {minutos!r}")
        try:
            inicio = datetime.fromisoformat(inicio_txt)
            valor = float(eur_mwh)
        except ValueError:
            raise LineaBaseInvalida(f"{ruta.name}, línea {numero}: inicio o eur_mwh inválidos") from None
        if inicio.tzinfo is None:
            raise LineaBaseInvalida(f"{ruta.name}, línea {numero}: inicio sin zona horaria")
        if precios and inicio - precios[-1].inicio != timedelta(minutes=MINUTOS):
            raise LineaBaseInvalida(f"{ruta.name}, línea {numero}: falta un cuarto de hora antes de {inicio_txt}")
        precios.append(PrecioCuarto(inicio, valor))
    if not precios:
        raise LineaBaseInvalida(f"{ruta.name}: no trae precios")
    return precios, huella(ruta)


def leer_componentes(ruta=COMPONENTES):
    datos = yaml_estricto.leer(ruta)
    donde = Path(ruta).name
    claves(datos, donde, ("version", "excluidos_pendientes_fase_2", "excluidos_no_horarios"),
           error=LineaBaseInvalida)
    resultado = {"incluidos": list(INCLUIDOS)}
    for clave in ("excluidos_pendientes_fase_2", "excluidos_no_horarios"):
        lista = datos[clave]
        if not isinstance(lista, list) or not lista:
            raise LineaBaseInvalida(f"{donde}.{clave}: se esperaba una lista no vacía")
        for i, _ in enumerate(lista):
            texto(lista, i, f"{donde}.{clave}", error=LineaBaseInvalida)
        if len(set(lista)) != len(lista):
            raise LineaBaseInvalida(f"{donde}.{clave}: hay elementos repetidos")
        resultado[clave] = list(lista)
    return resultado


def verificar_precios(carpeta):
    """Regenera sin red el CSV de precios desde los originales de su ejecución y dice si coincide."""
    carpeta = Path(carpeta)
    run = json.loads((carpeta / "run.json").read_text(encoding="utf-8"))
    if run.get("estado") != "terminada":
        raise LineaBaseInvalida(f"{relativa(carpeta)}: la ejecución de precios no está terminada")
    filas = []
    for original in sorted(carpeta.glob("original_marginalpdbc_*_*.txt")):
        _, _, fecha, version = original.stem.split("_")
        dia = datetime.strptime(fecha, "%Y%m%d").date()
        nombre = f"marginalpdbc_{fecha}.{version}"
        for p in leer_marginalpdbc(original.read_bytes(), dia):
            filas.append([p.inicio.isoformat(), p.minutos, repr(p.eur_mwh), dia.isoformat(),
                          p.periodo, nombre])
    regenerado = csv_precios(filas)
    guardado = (carpeta / "precios_omie.csv").read_text(encoding="utf-8")
    version = run.get("version_codigo") or {}
    return {
        "ejecucion": relativa(carpeta),
        "archivo": "precios_omie.csv",
        "sha256": hashlib.sha256(guardado.encode("utf-8")).hexdigest(),
        "commit_en_origen": version.get("commit"),
        "cambios_sin_commitear_en_origen": version.get("cambios_sin_commitear"),
        "reproducido_sin_red": regenerado == guardado,
        "lector_igual_a_5d5f2e8": lector_igual(),
    }


def lector_igual(raiz=RAIZ):
    """True si los archivos del lector de OMIE son byte a byte los de 5d5f2e8 (por sha256); si no, False."""
    try:
        return all(huella(raiz / ruta) == sha for ruta, sha in LECTOR_5D5F2E8.items())
    except OSError:
        return False  # un archivo que falta no es el mismo lector


# --- cálculo ----------------------------------------------------------------

def costo_cuarto(kwh, eur_mwh, peaje_eur_kwh, cargo_eur_kwh):
    """(mercado, peaje, cargo) en euros. El precio de OMIE viene en €/MWh; peaje y cargo, en €/kWh."""
    return kwh * eur_mwh / 1000, kwh * peaje_eur_kwh, kwh * cargo_eur_kwh


def _cargas(regla, escenario, calendario, festivos, desde, hasta):
    """kWh por inicio de cuarto (UTC) de una carga que se repone al terminar el último turno."""
    fin_h = escenario.turnos[-1].fin_h
    cargas = {}
    dia = desde - timedelta(days=1)
    while dia <= hasta:
        if dia.weekday() in escenario.dias and dia not in festivos:
            hora, minuto = int(fin_h), round((fin_h % 1) * 60)
            local = datetime(dia.year, dia.month, dia.day, tzinfo=calendario.zona) + timedelta(hours=hora, minutes=minuto)
            t = local.astimezone(timezone.utc)
            falta = regla.carga_diaria_kwh
            while falta > 1e-12:
                kwh = min(regla.carga_kw * CUARTO_H, falta)
                cargas[t] = cargas.get(t, 0.0) + kwh
                falta -= kwh
                t += timedelta(minutes=MINUTOS)
        dia += timedelta(days=1)
    return cargas


def curva(planta, escenario, precios, cal_periodos, peajes, cargos):
    """Curva de 15 minutos de la línea de base de un escenario, con su costo."""
    calendario = planta.calendario
    festivos = planta.festivos_produccion
    esc = calendario.escenarios[escenario]
    for turno in esc.turnos:
        for borde in (turno.inicio_h, turno.fin_h):
            if (borde * 60) % MINUTOS:
                raise LineaBaseInvalida(f"{escenario}: un turno empieza o termina fuera de un cuarto de hora")
    reglas, _, horas = reglas_escenario(planta.equipos, calendario, escenario, festivos)
    resto_kw = planta.balances[escenario].resto_kwh / horas.horas_anio
    desde = precios[0].inicio.astimezone(calendario.zona).date()
    hasta = precios[-1].inicio.astimezone(calendario.zona).date()
    cargas = {n: _cargas(r, esc, calendario, festivos, desde, hasta)
              for n, r in reglas.items() if r.carga_diaria_kwh}

    cuartos = []
    for p in precios:
        inicio = p.inicio.astimezone(calendario.zona)
        clave = inicio.astimezone(timezone.utc)
        produce = es_produccion(inicio, calendario, escenario, festivos)
        kw = {}
        for nombre, regla in reglas.items():
            base = regla.produccion_kw if produce else regla.fuera_kw
            kw[nombre] = base + cargas.get(nombre, {}).get(clave, 0.0) / CUARTO_H
        total_kw = sum(kw.values()) + resto_kw
        kwh = total_kw * CUARTO_H
        tramo = periodo(inicio, cal_periodos)
        peaje, cargo = peajes.valores[tramo], cargos.valores[tramo]
        mercado_eur, peaje_eur, cargo_eur = costo_cuarto(kwh, p.eur_mwh, peaje, cargo)
        cuartos.append(Cuarto(
            inicio=inicio, en_produccion=produce, periodo=tramo, eur_mwh=p.eur_mwh,
            peaje_eur_kwh=peaje, cargo_eur_kwh=cargo, kw=kw, resto_kw=resto_kw,
            total_kw=total_kw, kwh=kwh, mercado_eur=mercado_eur, peaje_eur=peaje_eur,
            cargo_eur=cargo_eur, total_eur=mercado_eur + peaje_eur + cargo_eur,
        ))
    return cuartos


# --- salidas ----------------------------------------------------------------

def _r(x):
    return round(x, 6)


def curva_csv(cuartos):
    equipos = list(cuartos[0].kw)
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(
        ["inicio", "en_produccion", "periodo_tarifario", "eur_mwh_omie", "peaje_eur_kwh",
         "cargo_eur_kwh", "eur_mwh_total"]
        + [f"{e}_kw" for e in equipos]
        + ["resto_sin_asignar_kw", "total_kw", "kwh", "mercado_eur", "peaje_eur", "cargo_eur", "total_eur"]
    )
    f = "{:.6f}".format
    for c in cuartos:
        total_mwh = c.eur_mwh + (c.peaje_eur_kwh + c.cargo_eur_kwh) * 1000
        escritor.writerow(
            [c.inicio.isoformat(), int(c.en_produccion), c.periodo, f(c.eur_mwh), f(c.peaje_eur_kwh),
             f(c.cargo_eur_kwh), f(total_mwh)]
            + [f(c.kw[e]) for e in equipos]
            + [f(c.resto_kw), f(c.total_kw), f(c.kwh), f(c.mercado_eur), f(c.peaje_eur),
               f(c.cargo_eur), f(c.total_eur)]
        )
    return salida.getvalue()


def resumen(planta, escenario, cuartos):
    energia = {e: sum(c.kw[e] for c in cuartos) * CUARTO_H for e in cuartos[0].kw}
    energia["resto_sin_asignar"] = sum(c.resto_kw for c in cuartos) * CUARTO_H
    total_kwh = sum(c.kwh for c in cuartos)
    energia["total"] = total_kwh
    costo = {
        "mercado": sum(c.mercado_eur for c in cuartos),
        "peaje": sum(c.peaje_eur for c in cuartos),
        "cargo": sum(c.cargo_eur for c in cuartos),
    }
    costo["total"] = costo["mercado"] + costo["peaje"] + costo["cargo"]
    calibracion_mwh = planta.equipos.calibracion["energia_anual_mwh"]
    x52 = total_kwh * 52 / 1000
    return {
        "energia_kwh": {k: _r(v) for k, v in energia.items()},
        "costo_eur": {k: _r(v) for k, v in costo.items()},
        "costo_medio_eur_mwh": _r(costo["total"] / total_kwh * 1000),
        "potencia_kw": {"maxima": _r(max(c.total_kw for c in cuartos)),
                        "minima": _r(min(c.total_kw for c in cuartos))},
        "control_anual": {
            "semana_x52_mwh": _r(x52),
            "calibracion_mwh": calibracion_mwh,
            "diferencia_mwh": _r(x52 - calibracion_mwh),
            "diferencia_pct": _r((x52 - calibracion_mwh) / calibracion_mwh * 100),
            "reescalado": False,
        },
    }


def _semana(planta, cuartos, cal_periodos):
    zona = planta.calendario.zona
    dias = sorted({c.inicio.date() for c in cuartos})
    por_dia = {d: sum(1 for c in cuartos if c.inicio.date() == d) for d in dias}
    return {
        "desde": dias[0].isoformat(),
        "hasta": dias[-1].isoformat(),
        "cuartos": len(cuartos),
        "zona": str(zona.key),
        "cambio_de_hora": any(n != 96 for n in por_dia.values()),
        "festivos_produccion": [d.isoformat() for d in dias if d in planta.festivos_produccion],
        "festivos_tarifarios": [d.isoformat() for d in dias if d in cal_periodos.festivos],
    }


def informe(planta, carpeta_planta, cuartos_por_escenario, precios_ref, regulados, componentes, cal_periodos):
    primera = next(iter(cuartos_por_escenario.values()))
    carpeta_planta = Path(carpeta_planta)
    sin_fuente = [f"equipos.{n}.{c}" for n, eq in planta.equipos.equipos.items()
                  if eq["tipo"] == "carretillas" for c in CARRETILLAS_SIN_FUENTE]
    return {
        "linea_base": VERSION,
        "semana": _semana(planta, primera, cal_periodos),
        "planta": {
            "carpeta": relativa(carpeta_planta),
            "huellas": {n: huella(carpeta_planta / n)[:8]
                        for n in ("contrato.yaml", "calendario.yaml", "equipos.yaml")},
        },
        "precios": precios_ref,
        "regulados": {relativa(r): huella(r)[:8] for r in regulados},
        "escenarios": {e: resumen(planta, e, c) for e, c in cuartos_por_escenario.items()},
        "componentes": componentes,
        "supuestos": list(planta.supuestos) + SUPUESTOS,
        "carretillas_sin_fuente": sin_fuente,
        "pendientes": list(planta.pendientes) + PENDIENTES,
    }


def informe_json(datos):
    return json.dumps(datos, ensure_ascii=False, indent=2) + "\n"


def calcular(carpeta_precios, carpeta_planta=RAIZ / "plantas" / "referencia"):
    """Todo el cálculo, sin escribir nada. Devuelve {nombre de archivo: texto} y el informe."""
    carpeta_precios = Path(carpeta_precios)
    planta = cargar_planta(carpeta_planta)
    regulados_dir = RAIZ / "regulados" / str(planta.calendario.anio)
    rutas = [regulados_dir / "peajes_6.1TD.yaml", regulados_dir / "cargos.yaml",
             regulados_dir / "periodos_peninsula.yaml", regulados_dir / "festivos.yaml", COMPONENTES]
    cal_periodos = cargar_periodos(rutas[2])
    peajes, cargos = cargar_precios(rutas[0]), cargar_precios(rutas[1])
    precios, _ = leer_precios(carpeta_precios / "precios_omie.csv")
    componentes = leer_componentes()
    cuartos = {e: curva(planta, e, precios, cal_periodos, peajes, cargos)
               for e in planta.calendario.escenarios}
    datos = informe(planta, carpeta_planta, cuartos, verificar_precios(carpeta_precios),
                    rutas, componentes, cal_periodos)
    archivos = {f"curva_{e}.csv": curva_csv(c) for e, c in cuartos.items()}
    archivos["informe.json"] = informe_json(datos)
    grafico = grafico_linea_base.datos_desde_textos(
        archivos[f"curva_{planta.calendario.escenario_base}.csv"], datos, planta.calendario.escenario_base)
    for formato, nombre in grafico_linea_base.ARCHIVOS.items():
        archivos[nombre] = grafico_linea_base.svg(grafico, formato)
    return archivos, datos


# --- ejecución --------------------------------------------------------------

def existente(runs):
    """Carpeta de la linea_base de esta versión ya terminada, según runs/energia/indice.jsonl, o None."""
    indice = Path(runs) / "energia" / "indice.jsonl"
    if not indice.exists():
        return None
    for linea in indice.read_text(encoding="utf-8").splitlines():
        if linea.strip():
            registro = json.loads(linea)
            if registro.get("nombre") == NOMBRE and registro.get("estado") == "terminada":
                return Path(runs).parent / registro["carpeta"]   # carpeta es "runs/energia/…"
    return None


GRAFICOS = frozenset(grafico_linea_base.ARCHIVOS.values())


def cambios_de_texto(texto_anterior, texto_nuevo):
    """Cambios de solo texto registrados que explican la diferencia entre dos informe.json, o [].

    Se aceptan solo si la planta es la misma carpeta, si energia.huella_planta acepta las huellas
    actuales contra las del informe anterior, y si el informe nuevo, con las huellas de la planta del
    anterior, queda byte a byte igual al anterior. Cualquier otra diferencia devuelve [].
    """
    anterior, nuevo = json.loads(texto_anterior), json.loads(texto_nuevo)
    if anterior["planta"]["carpeta"] != nuevo["planta"]["carpeta"]:
        return []
    actuales, cambios, misma = comparar_planta(RAIZ / nuevo["planta"]["carpeta"], anterior["planta"]["huellas"])
    if not misma or not cambios or actuales != nuevo["planta"]["huellas"]:
        return []
    nuevo["planta"]["huellas"] = anterior["planta"]["huellas"]
    return cambios if informe_json(nuevo) == texto_anterior else []


def texto_cambios(cambios):
    """«planta con cambio de texto registrado 8ebaec4a → 89b6ae34 (equipos.yaml), valores idénticos»."""
    pasos = ", ".join(f"{c['huella_vieja']} → {c['huella_nueva']} ({c['archivo']})" for c in cambios)
    return f"planta con cambio de texto registrado {pasos}, valores idénticos"


def decision(datos):
    """Texto de la decisión, en formato español: «57,2 MWh y 5.920,09 €»."""
    escenario = next(iter(datos["escenarios"]))
    r = datos["escenarios"][escenario]
    return (f"Línea de base {VERSION} guardada: {numero_es(r['energia_kwh']['total'] / 1000, 1)} MWh y "
            f"{numero_es(r['costo_eur']['total'], 2)} € en la semana ({escenario})")


def ejecutar(carpeta_precios, repetir=False, runs=RAIZ / "runs", carpeta_planta=RAIZ / "plantas" / "referencia"):
    """Corre la línea de base una vez por versión. Con repetir, crea otra ejecución y compara."""
    anterior = existente(runs)
    if anterior and not repetir:
        raise SystemExit(
            f"Ya existe {NOMBRE} en {relativa(anterior)}; no se recalcula. "
            "Para verificar la reproducción, --repetir crea otra ejecución y la compara."
        )
    if repetir and not anterior:
        raise SystemExit(f"--repetir necesita una {NOMBRE} terminada y no hay ninguna.")
    archivos, datos = calcular(carpeta_precios, carpeta_planta)
    nombre = f"{NOMBRE}_repeticion" if repetir else NOMBRE
    entrada = {"version": VERSION, "planta": datos["planta"]["carpeta"],
               "precios": datos["precios"]["ejecucion"], "desde": datos["semana"]["desde"],
               "hasta": datos["semana"]["hasta"]}
    with Corrida(linea="energia", nombre=nombre, entrada=entrada) as corrida:
        corrida.registrar("verificar_precios", "hecho" if datos["precios"]["reproducido_sin_red"] else "fallido",
                          salida=datos["precios"])
        for escenario, r in datos["escenarios"].items():
            corrida.registrar(f"curva_{escenario}", "hecho", salida={
                "energia_kwh": r["energia_kwh"]["total"], "costo_eur": r["costo_eur"]["total"],
                "costo_medio_eur_mwh": r["costo_medio_eur_mwh"]})
        for nombre_archivo, contenido in archivos.items():
            corrida.guardar(nombre_archivo, contenido)
        if repetir:
            # Se comparan solo los datos (curvas e informe); el gráfico es pieza de trabajo y su
            # maqueta puede cambiar sin que cambie la línea de base
            comparacion = {n: (anterior / n).exists() and (anterior / n).read_text(encoding="utf-8") == t
                           for n, t in archivos.items() if n not in GRAFICOS}
            # Un cambio de solo texto registrado en la planta cambia su huella en informe.json: se
            # acepta, sin dar el archivo por igual byte a byte, y la salida lo dice
            cambios = []
            if not comparacion.get("informe.json", True) and all(
                    v for n, v in comparacion.items() if n != "informe.json") and (anterior / "informe.json").exists():
                cambios = cambios_de_texto((anterior / "informe.json").read_text(encoding="utf-8"),
                                           archivos["informe.json"])
            coincide = all(comparacion.values()) or bool(cambios)
            corrida.registrar("comparar_con_v1", "hecho" if coincide else "fallido",
                              salida={"contra": relativa(anterior), "archivos": comparacion,
                                      "cambios_texto": cambios})
            corrida.guardar("comparacion.json", informe_json(
                {"contra": relativa(anterior), "coincide": coincide, "archivos": comparacion,
                 "cambios_texto": cambios, "sin_comparar": sorted(GRAFICOS)}))
            if cambios:
                corrida.decision(f"Repetición de {NOMBRE}: los datos coinciden con {relativa(anterior)}; "
                                 f"{texto_cambios(cambios)}. informe.json difiere solo en esa huella")
            else:
                corrida.decision(f"Repetición de {NOMBRE}: los datos {'coinciden' if coincide else 'NO coinciden'} "
                                 f"byte a byte con {relativa(anterior)}")
        else:
            corrida.decision(decision(datos))
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Línea de base v1 de la planta de referencia.")
    lector.add_argument("precios", type=Path, help="carpeta de la ejecución de precios de OMIE")
    lector.add_argument("--repetir", action="store_true",
                        help="crea otra ejecución y la compara byte a byte con la existente")
    args = lector.parse_args(argumentos)
    print(ejecutar(args.precios, repetir=args.repetir))


if __name__ == "__main__":
    main()
