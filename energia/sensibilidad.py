# Sensibilidad de la fase 1: cuánto vale cada hora de corte validada y qué haría falta para alcanzar el umbral.
# Sin modelo de lenguaje y sin cálculo propio de costos: aplica en memoria los cambios de cada escenario de
# plantas/<planta>/sensibilidad.yaml y usa energia.planes (euros, con R9 a R11 verificadas en cada plan) y
# energia.emisiones_planes (kg de CO₂). Ver docs/energia/sensibilidad.md.
# Uso: .venv/bin/python -m energia.sensibilidad runs/energia/<planes_fase_1> runs/energia/<emisiones_red>
import argparse
import json
from dataclasses import dataclass, replace
from pathlib import Path

from core.documentador import Corrida
from energia import emisiones_planes, planes, yaml_estricto
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos, claves, diccionario, numero, texto, trazabilidad
from energia.estilo_graficos import numero_es
from energia.huella_planta import huella as huella8
from energia.indicadores import _redondear, huellas, relativa, tabla_csv
from energia.linea_base import COMPONENTES, leer_componentes

NOMBRE = "sensibilidad_fase_1"
ESCENARIOS = "sensibilidad.yaml"
BASE, LITIO = "base", "litio"
CUARTO_H = planes.CUARTO_H
TOL = 1e-9
CAMBIOS = {"camaras": ("subida_corte_c_h", "horas_max_corte_h"), "carretillas": ("horas_max_espera_carga_h",)}
BARRIDO = tuple(h * CUARTO_H for h in range(4, 33))          # de 1 a 8 h, de a 15 minutos
ESTADOS_R14 = ((False, "activa"), (True, "inactiva"))        # (cortes_en_turno, estado de R14)
CARGAS = ("camaras", "camaras_y_litio")
NOMBRES_CARGAS = {"camaras": "cámaras", "camaras_y_litio": "cámaras y carretillas de litio"}
LIMITE_POTENCIA = ("el preenfriamiento a plena potencia podría subir el término de potencia, que está excluido del "
                   "costo: el ahorro no lo descuenta")


class SensibilidadInvalida(DatosInvalidos):
    """sensibilidad.yaml no cumple su esquema, o un escenario no da lo que declara."""


# --- escenarios ---------------------------------------------------------------

@dataclass(frozen=True)
class Escenario:
    nombre: str
    descripcion: str
    camaras: dict                # {} si no cambian
    carretillas: dict
    horas_esperadas_h: object    # None si las cámaras no cambian
    supuesto: dict
    fuente: dict


def _escenario(nombre, datos, donde):
    E = SensibilidadInvalida
    if nombre == BASE:
        claves(datos, donde, ("descripcion",), error=E)      # base no admite cambios
        return Escenario(nombre, texto(datos, "descripcion", donde, error=E), {}, {}, None, {}, {})
    claves(datos, donde, ("descripcion",), (*CAMBIOS, "horas_esperadas_h", "supuesto", "fuente"), error=E)
    texto(datos, "descripcion", donde, error=E)
    cambios = {}
    for grupo, campos in CAMBIOS.items():
        if grupo in datos:
            claves(datos[grupo], f"{donde}.{grupo}", campos, error=E)     # los de las cámaras van juntos
            cambios[grupo] = dict(datos[grupo])
    if not cambios:
        raise E(f"{donde}: no cambia nada; para eso está {BASE}")
    if ("camaras" in cambios) != ("horas_esperadas_h" in datos):
        raise E(f"{donde}: horas_esperadas_h va si, y solo si, cambian las cámaras")
    if "camaras" in cambios:
        for campo in CAMBIOS["camaras"]:
            numero(cambios["camaras"], campo, f"{donde}.camaras", minimo=0, minimo_excluido=True, error=E)
        horas = numero(datos, "horas_esperadas_h", donde, minimo=1, maximo=24, error=E)
        if abs(horas / CUARTO_H - round(horas / CUARTO_H)) > TOL:
            raise E(f"{donde}.horas_esperadas_h: {horas} no es un múltiplo de un cuarto de hora")
    if "carretillas" in cambios:
        numero(cambios["carretillas"], "horas_max_espera_carga_h", f"{donde}.carretillas", minimo=0, maximo=24, error=E)
    # trazabilidad() trabaja sobre un bloque plano: cada número, con su supuesto o su fuente
    plano = {k: v for grupo in cambios.values() for k, v in grupo.items()}
    plano |= {k: datos[k] for k in ("horas_esperadas_h", "supuesto", "fuente") if k in datos}
    trazabilidad(plano, donde, nombre, error=E)
    return Escenario(nombre, datos["descripcion"], cambios.get("camaras", {}), cambios.get("carretillas", {}),
                     datos.get("horas_esperadas_h"), dict(datos.get("supuesto", {})), dict(datos.get("fuente", {})))


def leer_escenarios(ruta, ruta_flex):
    """Valida sensibilidad.yaml: {nombre: Escenario}, en el orden del archivo."""
    ruta, E = Path(ruta), SensibilidadInvalida
    try:
        datos = yaml_estricto.leer(ruta)
    except DatosInvalidos as problema:
        raise E(str(problema)) from None
    donde = ruta.name
    claves(datos, donde, ("version", "base", "escenarios"), error=E)
    numero(datos, "version", donde, minimo=1, maximo=1, entero=True, error=E)
    claves(datos["base"], f"{donde}.base", ("flexibilidad", "huella"), error=E)
    texto(datos["base"], "flexibilidad", f"{donde}.base", opciones=(Path(ruta_flex).name,), error=E)
    texto(datos["base"], "huella", f"{donde}.base", error=E)
    actual = huella8(ruta_flex)
    if datos["base"]["huella"] != actual:
        raise E(f"{donde}.base.huella: declara {datos['base']['huella']} y {Path(ruta_flex).name} tiene {actual}; "
                "los escenarios se pensaron sobre otra flexibilidad")
    bloques = diccionario(datos["escenarios"], f"{donde}.escenarios", E)
    faltan = [n for n in (BASE, LITIO) if n not in bloques]
    if faltan:
        raise E(f"{donde}.escenarios: faltan {faltan}")
    escenarios = {n: _escenario(n, b, f"{donde}.escenarios.{n}") for n, b in bloques.items()}
    if escenarios[LITIO].camaras:
        raise E(f"{donde}.escenarios.{LITIO}: solo puede cambiar las carretillas; el barrido lo suma a las cámaras")
    return escenarios


# --- cambios en memoria -------------------------------------------------------

def _movibles(planta, tipo):
    return [n for n, eq in planta.equipos.equipos.items() if eq["se_mueve"] and eq["tipo"] == tipo]


def aplicar(prep, camaras, carretillas):
    """(planta, flexibilidad) con los cambios, sobre copias. camaras: {cámara: {campo: valor}}."""
    equipos = {n: dict(eq) for n, eq in prep.planta.equipos.equipos.items()}
    parametros = {n: dict(p) for n, p in prep.flex["parametros"].items()}
    for nombre, cambios in camaras.items():
        equipos[nombre]["horas_max_corte_h"] = cambios["horas_max_corte_h"]
        parametros[nombre]["subida_corte_c_h"] = cambios["subida_corte_c_h"]
    for nombre in _movibles(prep.planta, "carretillas"):
        parametros[nombre].update(carretillas)
    planta = replace(prep.planta, equipos=replace(prep.planta.equipos, equipos=equipos))
    return planta, {**prep.flex, "parametros": parametros}


def margenes(prep):
    """°C que puede moverse cada cámara: lo que limite primero entre el techo (R3) y el piso (R4)."""
    salida = {}
    for n in _movibles(prep.planta, "camara"):
        eq = prep.planta.equipos.equipos[n]
        salida[n] = min(eq["limite_legal_c"] - eq["holgura_c"] - eq["consigna_c"],
                        eq["consigna_c"] - prep.flex["parametros"][n]["temperatura_minima_c"])
    return salida


def _resolver(prep, calendario, cambiados, cortes_en_turno):
    costo = prep.informe_v1["escenarios"][calendario]["costo_eur"]["total"]
    return planes.calcular_escenario(prep.curvas[calendario], *cambiados, costo, prep.criterio, cortes_en_turno)


def horas_de_corte(res, camaras):
    """Horas del corte válido más largo de cada cámara (0 si no tiene ninguno)."""
    return {c: max((m.fin - m.inicio for m in res["movimientos"][c]), default=0) * CUARTO_H for c in camaras}


def comprobar_horas(escenario, horas):
    """Sin R14, cada cámara tiene que llegar a las horas que declara el escenario, ni más ni menos."""
    mal = {c: h for c, h in horas.items() if abs(h - escenario.horas_esperadas_h) > TOL}
    if mal:
        raise SensibilidadInvalida(f"{ESCENARIOS}.escenarios.{escenario.nombre}: se esperaban "
                                   f"{numero_es(escenario.horas_esperadas_h, 2)} h de corte y salen {mal}")


def elegidos(curva, res):
    """Los movimientos del plan combinado de cada día, elegidos por planes.planes_del_dia()."""
    lista = []
    for dia in sorted(curva.rangos):
        del_dia = {n: [m for m in v if m.dia == dia] for n, v in res["movimientos"].items()}
        lista += planes.planes_del_dia(del_dia)[-1][1]
    return lista


def recortadas(plan):
    """Cargas del plan cuya ventana termina con la semana: el turno siguiente cae fuera de los precios de la v1."""
    return [m for m in plan if m.tipo == "carga" and m.recortada]


def _horas(h):
    return f"{h:g}".replace(".", ",")


# --- tablas -------------------------------------------------------------------

def _fila_escenario(prep, calendario, escenario, estado, res, kg, ambito):
    curva, r = prep.curvas[calendario], res["resumen"]
    camaras = _movibles(prep.planta, "camara")
    plan = elegidos(curva, res)
    cortes = [m for m in plan if m.tipo == "corte"]
    recortado = sum(m.ahorro_eur for m in recortadas(plan))
    return {
        "escenario": escenario.nombre, "calendario": calendario, "r14": estado,
        "horas_corte_h": max(horas_de_corte(res, camaras).values()),
        "ahorro_eur": r["ahorro_eur"], "ahorro_mercado_eur": r["ahorro_mercado_eur"],
        "ahorro_peaje_eur": r["ahorro_peaje_eur"], "ahorro_cargo_eur": r["ahorro_cargo_eur"],
        "costo_semana_v1_eur": r["costo_semana_v1_eur"], "ahorro_pct": r["ahorro_pct"],
        "umbral_eur": r["umbral_eur"], "distancia_umbral_eur": r["ahorro_eur"] - r["umbral_eur"],
        "alcanza_umbral": r["alcanza_umbral"], "ahorro_kg_co2": kg["ahorro_kg"],
        "cortes": len(cortes),
        "cortes_en_turno": sum(any(curva.produce[i] for i in range(m.inicio, m.fin)) for m in cortes),
        "cargas_corridas": len(plan) - len(cortes),
        "dia_ventana_recortada": ";".join(m.dia.isoformat() for m in recortadas(plan)),
        "ahorro_ventana_recortada_eur": recortado,
        "ahorro_sin_ventana_recortada_eur": r["ahorro_eur"] - recortado,
        "supuestos": ";".join(escenario.supuesto), "ambito": ambito,
    }


def _curva_horas(prep, margen, litio, barrido):
    """Una fila por calendario × R14 × cargas × horas. Cada punto se calcula entero, con R9 a R11."""
    filas, verificados = [], 0
    for calendario in prep.curvas:
        for cortes_en_turno, estado in ESTADOS_R14:
            for cargas in CARGAS:
                for h in barrido:
                    camaras = {c: {"subida_corte_c_h": m / h, "horas_max_corte_h": h} for c, m in margen.items()}
                    cambiados = aplicar(prep, camaras, litio.carretillas if cargas == "camaras_y_litio" else {})
                    res = _resolver(prep, calendario, cambiados, cortes_en_turno)
                    verificados += res["verificados"]
                    r = res["resumen"]
                    recortado = sum(m.ahorro_eur for m in recortadas(elegidos(prep.curvas[calendario], res)))
                    filas.append({
                        "calendario": calendario, "r14": estado, "cargas": cargas, "horas_validadas_h": h,
                        "ahorro_eur": r["ahorro_eur"], "ahorro_pct": r["ahorro_pct"], "umbral_eur": r["umbral_eur"],
                        "distancia_umbral_eur": r["ahorro_eur"] - r["umbral_eur"],
                        "alcanza_umbral": r["alcanza_umbral"], "ahorro_ventana_recortada_eur": recortado,
                        "ahorro_sin_ventana_recortada_eur": r["ahorro_eur"] - recortado})
    return filas, verificados


def cruces(filas):
    """Por calendario × R14 × cargas: el primer punto del barrido que alcanza el umbral, o el máximo."""
    grupos = {}
    for f in filas:
        grupos.setdefault((f["calendario"], f["r14"], f["cargas"]), []).append(f)
    salida = []
    for (calendario, estado, cargas), puntos in grupos.items():
        puntos = sorted(puntos, key=lambda f: f["horas_validadas_h"])
        desde, hasta = puntos[0]["horas_validadas_h"], puntos[-1]["horas_validadas_h"]
        i = next((i for i, f in enumerate(puntos) if f["alcanza_umbral"]), None)
        sin = next((f["horas_validadas_h"] for f in puntos
                    if f["ahorro_sin_ventana_recortada_eur"] >= f["umbral_eur"]), "")
        tope = max(f["ahorro_eur"] for f in puntos)
        maximo = next(f for f in puntos if f["ahorro_eur"] >= tope - TOL)
        umbral = numero_es(puntos[0]["umbral_eur"], 2)
        quien = f"{calendario}, {NOMBRES_CARGAS[cargas]}, R14 {estado}"
        if i is None:
            frase = (f"{quien}: no alcanza el umbral de {umbral} € con ninguna duración de {_horas(desde)} a "
                     f"{_horas(hasta)} h; el máximo es {numero_es(tope, 2)} €, desde "
                     f"{_horas(maximo['horas_validadas_h'])} h")
        else:
            frase = (f"{quien}: alcanza el umbral de {umbral} € con {_horas(puntos[i]['horas_validadas_h'])} h "
                     f"validadas, con {numero_es(puntos[i]['ahorro_eur'], 2)} €")
            if sin != puntos[i]["horas_validadas_h"]:
                frase += (f"; sin contar la carga con la ventana recortada, con {_horas(sin)} h" if sin != "" else
                          "; sin contar la carga con la ventana recortada, no lo alcanza en el barrido")
        salida.append({
            "calendario": calendario, "r14": estado, "cargas": cargas, "umbral_eur": puntos[0]["umbral_eur"],
            "alcanza_umbral": i is not None,
            "horas_cruce_h": puntos[i]["horas_validadas_h"] if i is not None else "",
            "ahorro_cruce_eur": puntos[i]["ahorro_eur"] if i is not None else "",
            "ahorro_punto_anterior_eur": puntos[i - 1]["ahorro_eur"] if i else "",
            "horas_cruce_sin_ventana_recortada_h": sin,
            "ahorro_maximo_eur": tope, "horas_maximo_h": maximo["horas_validadas_h"],
            "barrido_desde_h": desde, "barrido_hasta_h": hasta, "texto": frase})
    return salida


# --- cálculo ------------------------------------------------------------------

def _limites(curvas):
    dias = sorted({d for c in curvas.values() for d in c.dias})
    semana = f"una sola semana, del {dias[0].isoformat()} al {dias[-1].isoformat()}"
    if not any("P1" in c.periodo for c in curvas.values()):
        semana += ", sin ningún cuarto de hora en P1 (temporada alta)"
    return [semana, LIMITE_POTENCIA]


def calcular(carpeta_planes, carpeta_red, escenarios=None, barrido=BARRIDO):
    """Todo el cálculo, sin escribir nada. Devuelve ({archivo: texto}, informe)."""
    carpeta_planes, carpeta_red = Path(carpeta_planes), Path(carpeta_red)
    antes_planes, antes_red = huellas(carpeta_planes), huellas(carpeta_red)
    carpeta_v1, antes_v1, publicado_en_turno, _, publicados = emisiones_planes.rearmar_planes(carpeta_planes)
    prep = planes.preparar(carpeta_v1)
    ruta = Path(escenarios) if escenarios else prep.carpeta_planta / ESCENARIOS
    entradas = [*(prep.carpeta_planta / n for n in prep.huellas_planta), prep.ruta_flex, ruta, COMPONENTES,
                *prep.regulados.values()]
    antes_entradas = {relativa(r): huella8(r) for r in entradas}
    lista = leer_escenarios(ruta, prep.ruta_flex)
    informe_red, intensidad = emisiones_planes.leer_red(carpeta_red)
    nota = informe_red["texto_kg"]
    camaras = _movibles(prep.planta, "camara")
    dias = sorted({d for c in prep.curvas.values() for d in c.dias})
    ambitos = {c: (f"planta {relativa(prep.carpeta_planta)}; semana del {dias[0].isoformat()} al "
                   f"{dias[-1].isoformat()}; calendario {c}; nivel A; contra la línea de base "
                   f"{planes.VERSION_LINEA_BASE}") for c in prep.curvas}

    filas, horas, verificados = [], {}, 0
    for nombre, esc in lista.items():
        cambiados = aplicar(prep, {c: esc.camaras for c in camaras} if esc.camaras else {}, esc.carretillas)
        for calendario, curva in prep.curvas.items():
            for cortes_en_turno, estado in ESTADOS_R14:
                res = _resolver(prep, calendario, cambiados, cortes_en_turno)
                verificados += res["verificados"]
                if cortes_en_turno:
                    horas[nombre] = horas_de_corte(res, camaras)
                    if esc.camaras:
                        comprobar_horas(esc, horas[nombre])
                if nombre == BASE and cortes_en_turno == publicado_en_turno \
                        and res["resumen"] != publicados[calendario]["resumen"]:
                    raise SensibilidadInvalida(f"{BASE}, {calendario}: no reproduce los planes de "
                                               f"{relativa(carpeta_planes)}")
                _, _, kg = emisiones_planes.calcular_escenario(curva, res, intensidad, nota)
                filas.append(_fila_escenario(prep, calendario, esc, estado, res, kg, ambitos[calendario]))
    margen = margenes(prep)
    puntos, verificados_barrido = _curva_horas(prep, margen, lista[LITIO], barrido)
    tabla_cruces = cruces(puntos)

    archivos = {"escenarios.csv": tabla_csv(filas), "curva_horas.csv": tabla_csv(puntos),
                "cruce.csv": tabla_csv(tabla_cruces)}
    informe = _redondear({
        "sensibilidad": NOMBRE,
        "pregunta": "cuánto vale cada hora de corte validada y cuántas harían falta para alcanzar el umbral",
        "ambito": ambitos,
        "componentes": leer_componentes(),
        "criterio_umbral": dict(prep.criterio),
        "limites": _limites(prep.curvas),
        "planes": {"carpeta": relativa(carpeta_planes), "huellas": antes_planes,
                   "r14": "inactiva" if publicado_en_turno else "activa", "base_reproduce_los_planes": True},
        "linea_base": {"carpeta": relativa(carpeta_v1), "huellas": antes_v1},
        "emisiones_red": {"carpeta": relativa(carpeta_red), "huellas": antes_red},
        "entradas": antes_entradas,
        "escenarios": {n: {"descripcion": e.descripcion, "camaras": e.camaras, "carretillas": e.carretillas,
                           "horas_esperadas_h": e.horas_esperadas_h, "horas_obtenidas_sin_r14_h": horas[n],
                           "supuesto": e.supuesto, "fuente": e.fuente} for n, e in lista.items()},
        "margen_c": margen,
        "barrido": {"desde_h": min(barrido), "hasta_h": max(barrido), "puntos": len(barrido),
                    "metodo": "en cada punto, subida_corte_c_h = margen de la cámara / horas y horas_max_corte_h = "
                              "horas; con litio, además, los cambios del escenario litio"},
        "reglas_de_plan": {"reglas": list(planes.REGLAS_PLAN), "planes_verificados": verificados + verificados_barrido,
                           "fallidas": 0},           # una falla frena con PlanesInvalidos
        "resultados": [{k: v for k, v in f.items() if k != "ambito"} for f in filas],
        "cruce": tabla_cruces,
        "texto_kg": nota,
        "avisos": [informe_red["carbon"]["aviso"], informe_red["supuesto_no_verificado"]],
        "condiciones_de_uso": informe_red["condiciones_de_uso"],
    })
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    comprobar_entradas(informe)
    return archivos, informe


def comprobar_entradas(informe):
    """Frena si cambió algo de lo leído: las tres ejecuciones, la planta, los escenarios o los regulados."""
    for clave in ("planes", "linea_base", "emisiones_red"):
        if huellas(RAIZ / informe[clave]["carpeta"]) != informe[clave]["huellas"]:
            raise SensibilidadInvalida(f"{informe[clave]['carpeta']} cambió durante el cálculo")
    for ruta, esperada in informe["entradas"].items():
        if huella8(RAIZ / ruta) != esperada:
            raise SensibilidadInvalida(f"{ruta} cambió durante el cálculo")


# --- ejecución ----------------------------------------------------------------

def ejecutar(carpeta_planes, carpeta_red, escenarios=None, barrido=BARRIDO):
    archivos, informe = calcular(carpeta_planes, carpeta_red, escenarios, barrido)
    entrada = {"planes": informe["planes"]["carpeta"], "emisiones_red": informe["emisiones_red"]["carpeta"],
               "escenarios": list(informe["escenarios"])}
    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada) as corrida:
        corrida.registrar("rearmar_planes", "hecho", salida={
            "carpeta": informe["planes"]["carpeta"], "base_reproduce_los_planes": True})
        corrida.registrar("calcular_escenarios", "hecho", salida={
            n: e["horas_obtenidas_sin_r14_h"] for n, e in informe["escenarios"].items()})
        corrida.registrar("barrer_horas", "hecho", salida=informe["barrido"])
        corrida.registrar("verificar_planes", "hecho", salida=informe["reglas_de_plan"])
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        comprobar_entradas(informe)
        corrida.registrar("verificar_entradas_intactas", "hecho", salida={"huellas_iguales": True})
        corrida.decision("Sensibilidad de la fase 1. " + "; ".join(c["texto"] for c in informe["cruce"]) + ".")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Sensibilidad de la fase 1 a las horas de corte validadas.")
    lector.add_argument("planes", type=Path, help="carpeta de la ejecución planes_fase_1")
    lector.add_argument("emisiones_red", type=Path, help="carpeta de la ejecución emisiones_red")
    args = lector.parse_args(argumentos)
    try:
        print(ejecutar(args.planes, args.emisiones_red))
    except DatosInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
