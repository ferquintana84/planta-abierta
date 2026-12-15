# Recomendación diaria de la fase 1. El código elige el plan de cada día con una regla fija y el modelo lo
# explica en una línea con marcadores, sin escribir cifras; el código verifica la plantilla y reemplaza los
# marcadores por las cifras de las ejecuciones de origen. Una persona aprueba o rechaza con energia.decidir.
# Ver docs/energia/analista.md.
# Uso: .venv/bin/python -m energia.analista runs/energia/<planes_fase_1> runs/energia/<emisiones_planes_fase_1>
import argparse
import csv
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from core.config import MODELO_BARATO
from core.documentador import Corrida
from core.llm import ErrorDeLlm, TopeDeCostoAlcanzado, llamar
from core.prompts import cargar
from energia import emisiones_planes, planes, yaml_estricto
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos
from energia.estilo_graficos import numero_es
from energia.indicadores import huellas, relativa, tabla_csv

NOMBRE = "recomendacion_fase_1"
ESCENARIO = "lunes_a_viernes"
PROMPT = "energia/analista_sistema.md"
MODELO = MODELO_BARATO
ESFUERZO = "low"
MAX_TOKENS = 2048
INTENTOS = 2
TOPE_USD = 0.05
LARGO_MAXIMO = 300
TOL_EUR = 1e-5
TOL_KG = 1e-5
REGLA = ("el plan de mayor ahorro en euros del día; con empate, no_mover; si ningún plan ahorra, no_mover. "
         "Dos planes con los mismos movimientos son el mismo plan y no cuentan como empate")
NO_ORDEN = "Recomendación, no orden: nada se ejecuta sobre un equipo; cada día lo aprueba o lo rechaza una persona."
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["plantilla"],
    "properties": {
        "plantilla": {"type": "string", "minLength": 10, "maxLength": LARGO_MAXIMO, "pattern": "^[^\\n\\r]*$"},
    },
}

# Todos los marcadores que existen; cada día ofrece los que tiene el plan elegido
MARCADORES = ("dia", "ahorro_eur", "ahorro_pct", "costo_dia", "kg_co2",
              "hora_corte", "duracion_corte", "hora_preenfriamiento", "hora_carga")
PATRON_MARCADOR = re.compile(r"\{([a-z][a-z0-9_]*)\}")
# Fichas con dígitos que no son cifras
LISTA_BLANCA = ("CO₂", "CO2")
# Números en palabras que hacen rechazar. Se aceptan un, una, uno, medio, media, cuarto, primero y segundo,
# porque en español son artículos o tienen otro sentido («intensidad media», «cuarto de hora»).
NUMERALES = frozenset("""
cero dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince
veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa cien ciento cientos centenar centenares
quinientos quinientas setecientos setecientas novecientos novecientas
mil miles millon millones billon billones
doble dobles triple triples cuadruple mitad mitades tercio tercios decena decenas docena docenas
""".split())
PREFIJOS_NUMERALES = ("dieci", "veinti")
SUFIJOS_NUMERALES = ("cientos", "cientas")

COLUMNAS_PLANES = ("movimientos", "costo_v1_dia_eur", "ahorro_eur", "ahorro_pct_dia")
COLUMNAS_EMISIONES = ("kg_v1_dia", "ahorro_kg", "sentido", "texto", "nota_kg")


class RecomendacionInvalida(DatosInvalidos):
    """La entrada no es la esperada, o una verificación del código no se cumple."""


class FallaEnDia(RuntimeError):
    """Falla que no es del modelo (por ejemplo, la API después de los reintentos de core.llm): la ejecución
    queda fallida, no «no sale», y el error dice en qué día pasó."""


# --- origen ------------------------------------------------------------------

@dataclass
class Plan:
    plan: str
    fila_planes: dict
    fila_emisiones: dict
    movimientos: list          # filas de movimientos.csv, en el orden del plan


@dataclass
class Origen:
    carpeta_planes: Path
    carpeta_emisiones: Path
    huellas_planes: dict
    huellas_emisiones: dict
    resumen_planes: dict       # resumen del escenario en el informe de planes
    resumen_emisiones: dict    # resumen del escenario en el informe de emisiones
    texto_kg: str
    etiquetas: dict
    dias: dict = field(default_factory=dict)   # dia (texto ISO) → [Plan], en el orden de planes.csv


def leer_json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RecomendacionInvalida(f"{relativa(ruta)}: no se puede leer ({error})") from None


def leer_csv(ruta):
    try:
        return list(csv.DictReader(io.StringIO(Path(ruta).read_text(encoding="utf-8"))))
    except OSError as error:
        raise RecomendacionInvalida(f"{relativa(ruta)}: no se puede leer ({error})") from None


def terminada(carpeta, nombre):
    run = leer_json(Path(carpeta) / "run.json")
    if run.get("nombre") != nombre or run.get("estado") != "terminada":
        raise RecomendacionInvalida(f"{relativa(carpeta)} no es una ejecución {nombre} terminada")


def _etiquetas(carpeta_planta):
    """Nombres para mostrar (etiquetas.yaml, opcional y fuera del contrato de entrada); si falta, el id."""
    ruta = RAIZ / carpeta_planta / "etiquetas.yaml"
    if not ruta.is_file():
        return {}
    datos = yaml_estricto.leer(ruta)
    etiquetas = datos.get("etiquetas") if isinstance(datos, dict) else None
    if not isinstance(etiquetas, dict):
        raise RecomendacionInvalida(f"{relativa(ruta)}: se esperaba un mapa etiquetas: id → nombre")
    return {str(k): str(v) for k, v in etiquetas.items()}


def leer_origen(carpeta_planes, carpeta_emisiones, escenario=ESCENARIO):
    """Lee las dos ejecuciones de origen y verifica que las emisiones son de esos mismos planes."""
    cp, ce = Path(carpeta_planes), Path(carpeta_emisiones)
    terminada(cp, planes.NOMBRE)
    terminada(ce, emisiones_planes.NOMBRE)
    hp, he = huellas(cp), huellas(ce)
    inf_p, inf_e = leer_json(cp / "informe.json"), leer_json(ce / "informe.json")
    if not inf_p.get("publicable"):
        raise RecomendacionInvalida(f"{relativa(cp)} no es publicable: no se recomienda sobre ella")
    # Cadena: las emisiones se calcularon sobre esta carpeta de planes, tal como está ahora
    if inf_e.get("planes", {}).get("carpeta") != relativa(cp):
        raise RecomendacionInvalida(f"{relativa(ce)} no se calculó sobre {relativa(cp)}")
    if inf_e["planes"].get("huellas") != hp:
        raise RecomendacionInvalida(f"{relativa(cp)} cambió desde que se calcularon sus emisiones en "
                                    f"{relativa(ce)}: no se recomienda")
    if escenario not in inf_p.get("resumen", {}) or escenario not in inf_e.get("resumen", {}):
        raise RecomendacionInvalida(f"el escenario {escenario} no está en los informes de origen")

    filas_p = [f for f in leer_csv(cp / "planes.csv") if f["escenario"] == escenario]
    filas_e = {(f["dia"], f["plan"]): f for f in leer_csv(ce / "emisiones_planes.csv") if f["escenario"] == escenario}
    movs = {f["movimiento"]: f for f in leer_csv(cp / "movimientos.csv") if f["escenario"] == escenario}
    if not filas_p:
        raise RecomendacionInvalida(f"planes.csv no tiene filas de {escenario}")
    if len(filas_e) != len(filas_p) or {(f["dia"], f["plan"]) for f in filas_p} != set(filas_e):
        raise RecomendacionInvalida("planes.csv y emisiones_planes.csv no tienen los mismos días y planes")

    origen = Origen(cp, ce, hp, he, inf_p["resumen"][escenario], inf_e["resumen"][escenario],
                    inf_e["texto_kg"], _etiquetas(inf_p.get("planta", {}).get("carpeta", "")))
    for fp in filas_p:
        fe = filas_e[(fp["dia"], fp["plan"])]
        if fe["movimientos"] != fp["movimientos"]:
            raise RecomendacionInvalida(f"{fp['dia']} {fp['plan']}: movimientos distintos en planes y emisiones")
        if fp["verificado"] != "true":
            raise RecomendacionInvalida(f"{fp['dia']} {fp['plan']}: el plan no está verificado")
        ids = [m for m in fp["movimientos"].split(";") if m]
        faltan = [m for m in ids if m not in movs]
        if faltan:
            raise RecomendacionInvalida(f"{fp['dia']} {fp['plan']}: {faltan[0]} no está en movimientos.csv")
        origen.dias.setdefault(fp["dia"], []).append(Plan(fp["plan"], fp, fe, [movs[m] for m in ids]))
    for dia, lista in origen.dias.items():
        if "no_mover" not in [p.plan for p in lista]:
            raise RecomendacionInvalida(f"{dia}: falta el plan no_mover")
    return origen


# --- elección (código) -------------------------------------------------------

def elegir(lista):
    """(Plan, motivo) con la regla fija: mayor ahorro en euros; empate o ningún ahorro, no_mover."""
    no_mover = next(p for p in lista if p.plan == "no_mover")
    # Dos planes con los mismos movimientos (combinado con una sola carga y su solo_) son el mismo plan:
    # queda el primero en el orden de planes.csv
    distintos = {}
    for p in lista:
        distintos.setdefault(p.fila_planes["movimientos"], p)
    candidatos = [p for p in distintos.values() if p.plan != "no_mover"]
    if not candidatos:
        return no_mover, "ningún plan ahorra en euros frente a la línea de base"
    mejor = max(float(p.fila_planes["ahorro_eur"]) for p in candidatos)
    if mejor <= 0:
        return no_mover, "ningún plan ahorra en euros frente a la línea de base"
    primeros = [p for p in candidatos if float(p.fila_planes["ahorro_eur"]) == mejor]
    if len(primeros) > 1:
        return no_mover, "empate en el mayor ahorro entre " + ", ".join(p.plan for p in primeros)
    return primeros[0], "es el plan de mayor ahorro en euros del día"


# --- marcadores y mensaje ----------------------------------------------------

def _hora(texto_iso):
    return datetime.fromisoformat(texto_iso).strftime("%H:%M")


def _horas(texto):
    return numero_es(float(texto), 2).rstrip("0").rstrip(",") + " h"


def nombre_dia(dia):
    d = date.fromisoformat(dia)
    return f"{DIAS[d.weekday()]} {d.day} {MESES[d.month - 1]}"


def marcadores(dia, plan):
    """Valor de cada marcador disponible para el plan elegido. Cada cifra sale de las filas de origen."""
    fp, fe = plan.fila_planes, plan.fila_emisiones
    valores = {
        "dia": nombre_dia(dia),
        "ahorro_eur": f"{numero_es(float(fp['ahorro_eur']), 2)} €",
        "ahorro_pct": f"{numero_es(float(fp['ahorro_pct_dia']), 2)} %",
        "costo_dia": f"{numero_es(float(fp['costo_v1_dia_eur']), 2)} €",
        "kg_co2": fe["texto"],
    }
    cortes = [m for m in plan.movimientos if m["tipo"] == "corte"]
    cargas = [m for m in plan.movimientos if m["tipo"] == "carga"]
    if cortes:
        unico = lambda clave, f: {f(m[clave]) for m in cortes}  # noqa: E731
        if len(inicio := unico("inicio", _hora)) == 1:
            valores["hora_corte"] = inicio.pop()
        if len(duracion := unico("duracion_h", _horas)) == 1:
            valores["duracion_corte"] = duracion.pop()
        if len(pre := unico("inicio_preenfriamiento", _hora)) == 1:
            valores["hora_preenfriamiento"] = pre.pop()
    if len({m["inicio"] for m in cargas}) == 1:
        valores["hora_carga"] = _hora(cargas[0]["inicio"])
    return valores


def exigidos(plan):
    """Marcadores que la plantilla tiene que usar: si el plan emite más CO₂, el choque se dice con la
    diferencia en euros y en kg."""
    return ("ahorro_eur", "kg_co2") if plan.fila_emisiones["sentido"] == "emite más" else ()


def _lista(nombres):
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def mensaje(dia, plan, motivo, lista, etiquetas, disponibles):
    """Mensaje del día para el modelo: hechos en palabras y marcadores disponibles, sin ninguna cifra."""
    nombres = lambda movs: _lista([etiquetas.get(m["equipo"], m["equipo"]) for m in movs])  # noqa: E731
    cortes = [m for m in plan.movimientos if m["tipo"] == "corte"]
    cargas = [m for m in plan.movimientos if m["tipo"] == "carga"]
    partes = []
    if cortes:
        partes.append(f"corta el frío de {nombres(cortes)} y antes lo repone con preenfriamiento")
    if cargas:
        partes.append(f"cambia la hora de carga de {nombres(cargas)}")
    hace = "; ".join(partes) if partes else "no mueve nada: todo queda como en la línea de base"
    sentido = plan.fila_emisiones["sentido"]
    co2 = {"emite más": "el plan emite más CO₂ que la línea de base. La línea tiene que decirlo, con {ahorro_eur} "
                        "y {kg_co2}.",
           "ahorra": "el plan también emite menos CO₂ que la línea de base.",
           "igual": "el plan emite lo mismo que la línea de base."}[sentido]
    otros = [p.plan for p in lista if p.plan != plan.plan]
    renglones = [
        f"Día: {DIAS[date.fromisoformat(dia).weekday()]} (marcador {{dia}}).",
        f"Plan elegido por el código: {plan.plan}.",
        f"Por qué lo eligió el código: {motivo}.",
        f"Qué hace: {hace}.",
        f"CO₂: {co2}",
        f"Otros planes válidos del día: {', '.join(otros) if otros else 'ninguno'}.",
        "Marcadores disponibles para este plan: " + ", ".join(f"{{{m}}}" for m in disponibles) + ".",
        "Escribí la línea para el planificador.",
    ]
    return "\n".join(renglones)


# --- verificador (código) ----------------------------------------------------

def _sin_tildes(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _es_numeral(palabra):
    return (palabra in NUMERALES or palabra.startswith(PREFIJOS_NUMERALES)
            or palabra.endswith(SUFIJOS_NUMERALES))


def verificar(plantilla, disponibles, exige=()):
    """Motivos de rechazo de la plantilla del modelo (lista vacía si pasa)."""
    motivos = []
    usados = PATRON_MARCADOR.findall(plantilla)
    for nombre in dict.fromkeys(usados):
        if nombre not in MARCADORES:
            motivos.append(f"marcador desconocido: {{{nombre}}}")
        elif nombre not in disponibles:
            motivos.append(f"marcador no disponible para este plan: {{{nombre}}}")
    resto = PATRON_MARCADOR.sub(" ", plantilla)
    if "{" in resto or "}" in resto:
        motivos.append("llave suelta: un marcador mal escrito")
    for ficha in LISTA_BLANCA:
        resto = resto.replace(ficha, " ")
    # Todo carácter numérico de Unicode (dígitos, ½, ², dígitos de otras escrituras) es una cifra escrita
    cifras = sorted({c for c in resto if unicodedata.category(c).startswith("N")})
    if cifras:
        motivos.append("cifra escrita por el modelo: " + " ".join(cifras))
    palabras = re.findall(r"[^\W\d_]+", _sin_tildes(resto.lower()))
    numerales = sorted({p for p in palabras if _es_numeral(p)})
    if numerales:
        motivos.append("número en palabras: " + ", ".join(numerales))
    for nombre in exige:
        if nombre not in usados:
            motivos.append(f"falta el marcador {{{nombre}}}: el plan emite más CO₂ que la línea de base")
    return motivos


def reemplazar(plantilla, valores):
    return PATRON_MARCADOR.sub(lambda m: valores[m.group(1)], plantilla)


# --- resumen semanal (código) ------------------------------------------------

def resumen_semana(origen, elegidos):
    """Ahorro de la semana con los planes que elige el código, contra el umbral. No pasa por el modelo."""
    rp, re_ = origen.resumen_planes, origen.resumen_emisiones
    ahorro = sum(float(p.fila_planes["ahorro_eur"]) for p in elegidos.values())
    kg = sum(float(p.fila_emisiones["ahorro_kg"]) for p in elegidos.values())
    # Ningún conjunto de planes ahorra más euros que el combinado de la semana
    if ahorro > rp["ahorro_eur"] + TOL_EUR:
        raise RecomendacionInvalida("el ahorro de los planes elegidos pasa el del combinado de la semana")
    # Si se eligió el combinado todos los días, euros y kg tienen que cerrar con los resúmenes de origen
    if all(p.plan == "combinado" for p in elegidos.values()) and len(elegidos) == len(origen.dias):
        if abs(ahorro - rp["ahorro_eur"]) > TOL_EUR or abs(kg - re_["ahorro_kg"]) > TOL_KG:
            raise RecomendacionInvalida("los combinados de cada día no suman el combinado de la semana")
    r = {"ahorro_eur": ahorro, "ahorro_pct": ahorro / rp["costo_semana_v1_eur"] * 100,
         "umbral_pct": rp["umbral_pct"], "umbral_eur": rp["umbral_eur"],
         "alcanza_umbral": ahorro >= rp["umbral_eur"]}
    r["costo_semana_v1_eur"] = rp["costo_semana_v1_eur"]
    r["ahorro_kg"] = kg
    r["texto"] = (f"planes elegidos por el código, los {len(elegidos)} días: {planes.texto_umbral(r)}; CO₂: "
                  f"{emisiones_planes.texto_ahorro(kg, 2)} en la semana")
    return r


# --- un día con el modelo ----------------------------------------------------

def recomendar_dia(corrida, sistema, dia, entrada):
    """Pide la plantilla, la verifica y reemplaza. Un reintento; después, «no sale». Devuelve el resultado."""
    motivos = []
    for n in range(1, INTENTOS + 1):
        try:
            r = llamar(corrida, f"{dia}/intento_{n}", [{"role": "user", "content": entrada["mensaje"]}],
                       sistema=sistema, modelo=MODELO, max_tokens=MAX_TOKENS, esfuerzo=ESFUERZO, esquema=ESQUEMA)
        except TopeDeCostoAlcanzado:
            raise
        except ErrorDeLlm as error:
            motivos.append(f"intento {n}: {type(error).__name__}: {error}")
            continue
        plantilla = r.objeto["plantilla"]
        rechazos = verificar(plantilla, entrada["disponibles"], entrada["exige"])
        corrida.registrar(f"{dia}/verificar_{n}", "fallido" if rechazos else "hecho",
                          entrada={"plantilla": plantilla}, salida={"rechazos": rechazos})
        if not rechazos:
            return {"estado": "sale", "intentos": n, "motivo": "", "plantilla": plantilla,
                    "texto": reemplazar(plantilla, entrada["valores"])}
        motivos.append(f"intento {n}: " + "; ".join(rechazos))
    return {"estado": "no_sale", "intentos": INTENTOS, "motivo": " | ".join(motivos), "plantilla": "", "texto": ""}


# --- cálculo y ejecución -----------------------------------------------------

def preparar(origen, dias=None):
    """Elección y mensaje de cada día, sin modelo: {dia: entrada}."""
    entradas = {}
    for dia, lista in origen.dias.items():
        if dias is not None and dia not in dias:
            continue
        plan, motivo = elegir(lista)
        valores = marcadores(dia, plan)
        disponibles = [m for m in MARCADORES if m in valores]
        entradas[dia] = {
            "plan": plan, "motivo_eleccion": motivo, "valores": valores, "disponibles": disponibles,
            "exige": list(exigidos(plan)),
            "mensaje": mensaje(dia, plan, motivo, lista, origen.etiquetas, disponibles),
        }
    if dias is not None and set(dias) - set(entradas):
        raise RecomendacionInvalida(f"días sin planes en {ESCENARIO}: {sorted(set(dias) - set(entradas))}")
    return entradas


def _fila(dia, entrada, resultado):
    p = entrada["plan"]
    fila = {"escenario": ESCENARIO, "dia": dia, "plan": p.plan, "motivo_eleccion": entrada["motivo_eleccion"],
            "estado": resultado["estado"], "intentos": resultado["intentos"], "motivo": resultado["motivo"],
            "texto": resultado["texto"], "plantilla": resultado["plantilla"]}
    # Cifras de origen, copiadas como texto: nada se recalcula
    fila.update({c: p.fila_planes[c] for c in COLUMNAS_PLANES})
    fila.update({("texto_co2" if c == "texto" else c): p.fila_emisiones[c] for c in COLUMNAS_EMISIONES})
    return fila


def informe_md(informe, filas):
    r = informe["resumen_semana"]
    renglones = [
        f"# Recomendación fase 1 ({informe['escenario']})", "",
        f"{informe['no_orden']}", "",
        f"- Planes: `{informe['origen']['planes']['carpeta']}`",
        f"- Emisiones: `{informe['origen']['emisiones_planes']['carpeta']}`",
        f"- Regla del código: {informe['regla']}",
        f"- Prompt: `{informe['prompt']['ruta']}`, versión {informe['prompt']['version']}; modelo "
        f"{informe['modelo']}, esfuerzo {informe['esfuerzo']}; tope US$ {numero_es(informe['tope_usd'], 2)}",
        f"- Decisión de la persona: {informe['decision_persona']}", "",
        "| Día | Plan | Estado | Explicación | Motivo si no sale |", "|---|---|---|---|---|",
    ]
    for f in filas:
        renglones.append(f"| {f['dia']} | {f['plan']} | {f['estado']} | {f['texto'] or '—'} | {f['motivo'] or '—'} |")
    renglones += ["", f"**Semana (código):** {r['texto']}.", "", f"Nota sobre las cifras en kg: {informe['texto_kg']}.",
                  ""]
    return "\n".join(renglones)


def ejecutar(carpeta_planes, carpeta_emisiones, dias=None, tope_usd=TOPE_USD):
    origen = leer_origen(carpeta_planes, carpeta_emisiones)
    entradas = preparar(origen, dias)
    elegidos = {d: e["plan"] for d, e in entradas.items()}
    semana = resumen_semana(origen, elegidos)
    sistema = cargar(PROMPT)
    rel_p, rel_e = relativa(origen.carpeta_planes), relativa(origen.carpeta_emisiones)
    entrada = {"planes": rel_p, "emisiones_planes": rel_e, "escenario": ESCENARIO, "dias": sorted(entradas),
               "huellas_planes": origen.huellas_planes, "huellas_emisiones": origen.huellas_emisiones}
    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada, tope_usd=tope_usd) as corrida:
        corrida.registrar("verificar_origen", "hecho", salida={
            "cadena": f"{rel_e} se calculó sobre {rel_p}, con sus mismas huellas", "dias": len(entradas)})
        corrida.registrar("elegir", "hecho", salida={
            "regla": REGLA, "planes": {d: [e["plan"].plan, e["motivo_eleccion"]] for d, e in entradas.items()}})
        resultados, corte = {}, None
        for dia, e in entradas.items():
            if corte is not None:
                resultados[dia] = {"estado": "no_corrido", "intentos": 0, "motivo": corte, "plantilla": "",
                                   "texto": ""}
                continue
            try:
                resultados[dia] = recomendar_dia(corrida, sistema, dia, e)
            except TopeDeCostoAlcanzado as error:
                corte = f"tope alcanzado: {error}"
                resultados[dia] = {"estado": "cortado", "intentos": 0, "motivo": corte, "plantilla": "", "texto": ""}
            except Exception as error:
                # La API falló después de los reintentos de core.llm, u otra falla que no es del modelo
                motivo = f"{type(error).__name__}: {error}"
                corrida.registrar(f"{dia}/resultado", "fallido", salida={"estado": "falla", "motivo": motivo})
                raise FallaEnDia(f"{dia}: {motivo}; la ejecución queda fallida") from error
            corrida.registrar(f"{dia}/resultado", "hecho", salida={
                k: resultados[dia][k] for k in ("estado", "intentos", "motivo", "texto")})
        if (huellas(origen.carpeta_planes), huellas(origen.carpeta_emisiones)) != (
                origen.huellas_planes, origen.huellas_emisiones):
            raise RecomendacionInvalida("una carpeta de origen cambió durante la ejecución")
        corrida.registrar("verificar_origen_intacto", "hecho", salida={"huellas_iguales": True})

        filas = [_fila(d, entradas[d], resultados[d]) for d in entradas]
        informe = {
            "recomendacion": NOMBRE, "escenario": ESCENARIO,
            "origen": {"planes": {"carpeta": rel_p, "huellas": origen.huellas_planes},
                       "emisiones_planes": {"carpeta": rel_e, "huellas": origen.huellas_emisiones}},
            "regla": REGLA, "prompt": {"ruta": sistema.ruta, "version": sistema.version},
            "modelo": MODELO, "esfuerzo": ESFUERZO, "max_tokens": MAX_TOKENS, "intentos_por_dia": INTENTOS,
            "tope_usd": tope_usd, "costo_usd": round(corrida.costo, 6), "corte": corte,
            "dias": filas, "resumen_semana": {k: (round(v, 6) if isinstance(v, float) else v)
                                              for k, v in semana.items()},
            "texto_kg": origen.texto_kg, "no_orden": NO_ORDEN, "decision_persona": "pendiente (energia.decidir)",
        }
        corrida.guardar("recomendaciones.csv", tabla_csv(filas))
        corrida.guardar("entradas.json", json.dumps(
            {d: {"plan": e["plan"].plan, "mensaje": e["mensaje"], "marcadores": e["valores"],
                 "exige": e["exige"]} for d, e in entradas.items()}, ensure_ascii=False, indent=2) + "\n")
        corrida.guardar("informe.json", json.dumps(informe, ensure_ascii=False, indent=2) + "\n")
        corrida.guardar("informe.md", informe_md(informe, filas))
        salen = sum(f["estado"] == "sale" for f in filas)
        corrida.decision(
            f"Recomendación fase 1 ({ESCENARIO}): {len(filas)} días, {salen} salen, {len(filas) - salen} no"
            + ("; cortada por tope" if corte else "") + f". Semana: {semana['texto']}. "
            "Decisión de la persona: pendiente (energia.decidir).")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Recomendación diaria de la fase 1: el código elige, el modelo "
                                                 "explica y una persona decide.")
    lector.add_argument("planes", type=Path, help="carpeta de la ejecución planes_fase_1")
    lector.add_argument("emisiones_planes", type=Path, help="carpeta de la ejecución emisiones_planes_fase_1")
    args = lector.parse_args(argumentos)
    try:
        print(ejecutar(args.planes, args.emisiones_planes))
    except (DatosInvalidos, FallaEnDia) as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
