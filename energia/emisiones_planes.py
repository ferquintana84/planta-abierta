# kg de CO₂ de la línea de base v1 y de cada plan de la fase 1, con la intensidad por cuarto de hora de
# una ejecución emisiones_red. Se apoya en una ejecución planes_fase_1 ya publicada: rearma sus planes,
# frena si no coinciden como texto con lo publicado y no escribe ninguna cifra en euros.
# Ver docs/energia/emisiones.md.
# Uso: .venv/bin/python -m energia.emisiones_planes runs/energia/<planes_fase_1> runs/energia/<emisiones_red>
import argparse
import csv
import io
import json
from pathlib import Path

from core.documentador import Corrida
from energia import planes
from energia.calendario import RAIZ
from energia.campos import DatosInvalidos
from energia.emisiones_red import NOMBRE as NOMBRE_RED
from energia.estilo_graficos import numero_es
from energia.indicadores import _redondear, huellas, relativa, tabla_csv

NOMBRE = "emisiones_planes_fase_1"
CUARTO_H = planes.CUARTO_H
COMPARADOS = ("movimientos.csv", "planes.csv", "rechazados.csv", "informe.json")
TOL = 1e-9


class EmisionesPlanesInvalidas(DatosInvalidos):
    """La entrada no es la esperada, o una verificación no se cumple."""


def _json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EmisionesPlanesInvalidas(f"{relativa(ruta)}: no se puede leer ({error})") from None


def _terminada(carpeta, nombre):
    run = _json(Path(carpeta) / "run.json")
    if run.get("nombre") != nombre or run.get("estado") != "terminada":
        raise EmisionesPlanesInvalidas(f"{relativa(carpeta)} no es una ejecución {nombre} terminada")


def leer_red(carpeta):
    """informe.json e intensidad_red.csv de una ejecución emisiones_red: (informe, {inicio: kg/MWh})."""
    carpeta = Path(carpeta)
    _terminada(carpeta, NOMBRE_RED)
    informe = _json(carpeta / "informe.json")
    texto = (carpeta / "intensidad_red.csv").read_text(encoding="utf-8")
    intensidad = {}
    for fila in csv.DictReader(io.StringIO(texto)):
        if fila["inicio"] in intensidad:
            raise EmisionesPlanesInvalidas(f"intensidad_red.csv: {fila['inicio']} está repetido")
        intensidad[fila["inicio"]] = float(fila["kg_co2_mwh"])
    return informe, intensidad


def sentido(ahorro_kg):
    if ahorro_kg > TOL:
        return "ahorra"
    if ahorro_kg < -TOL:
        return "emite más"
    return "igual"


def texto_ahorro(ahorro_kg, decimales=3):
    s = sentido(ahorro_kg)
    if s == "ahorra":
        return f"ahorra {numero_es(ahorro_kg, decimales)} kg CO₂ frente a la línea de base"
    if s == "emite más":
        return f"emite {numero_es(-ahorro_kg, decimales)} kg CO₂ más que la línea de base"
    return "emite lo mismo que la línea de base"


def calcular_escenario(curva, res, intensidad, nota):
    """kg de cada movimiento y de cada plan de una curva, y resumen de la semana: (movimientos, planes, resumen)."""
    faltan = [f["inicio"] for f in curva.filas if f["inicio"] not in intensidad]
    if faltan:
        raise EmisionesPlanesInvalidas(f"curva_{curva.escenario}.csv: {len(faltan)} cuartos sin intensidad de la "
                                       f"red, el primero {faltan[0]}; no se rellenan")
    inten = [intensidad[f["inicio"]] for f in curva.filas]
    kwh_v1 = [sum(curva.kw[c][i] for c in curva.columnas) * CUARTO_H for i in range(len(curva.filas))]
    for i, f in enumerate(curva.filas):
        if abs(kwh_v1[i] - float(f["kwh"])) > 1e-5:
            raise EmisionesPlanesInvalidas(f"curva_{curva.escenario}.csv, {f['inicio']}: kwh no es la suma de "
                                           "las potencias por un cuarto de hora")
    kg_v1 = [k / 1000 * inten[i] for i, k in enumerate(kwh_v1)]

    def ahorro_kg(m):
        return sum((curva.kw[m.equipo][i] - k) * CUARTO_H / 1000 * inten[i] for i, k in zip(m.indices, m.kw))

    filas_mov = []
    for nombre, validos in res["movimientos"].items():
        for m in validos:
            v1 = sum(curva.kw[m.equipo][i] * CUARTO_H / 1000 * inten[i] for i in m.indices)
            a = ahorro_kg(m)
            filas_mov.append({"escenario": curva.escenario, "dia": m.dia.isoformat(), "equipo": nombre,
                              "movimiento": m.id(curva), "kg_v1": v1, "kg_plan": v1 - a, "ahorro_kg": a,
                              "sentido": sentido(a), "nota_kg": nota})
    filas_planes, combinado = [], []
    for dia, (a, z) in sorted(curva.rangos.items()):
        kg_dia = sum(kg_v1[a:z])
        del_dia = {n: [m for m in v if m.dia == dia] for n, v in res["movimientos"].items()}
        for plan, elegidos in planes.planes_del_dia(del_dia):
            ahorro = sum(ahorro_kg(m) for m in elegidos)
            filas_planes.append({
                "escenario": curva.escenario, "dia": dia.isoformat(), "plan": plan,
                "movimientos": ";".join(m.id(curva) for m in elegidos),
                "kg_v1_dia": kg_dia, "kg_plan_dia": kg_dia - ahorro, "ahorro_kg": ahorro,
                "ahorro_pct_dia": ahorro / kg_dia * 100, "sentido": sentido(ahorro),
                "texto": texto_ahorro(ahorro), "nota_kg": nota})
            if plan == "combinado":
                combinado += elegidos
    # Aditividad: kg de la curva completa del combinado de la semana = kg de la v1 − suma de los ahorros
    kw = {c: list(curva.kw[c]) for c in curva.columnas}
    for m in combinado:
        for i, k in zip(m.indices, m.kw):
            kw[m.equipo][i] = k
    kg_plan = sum(sum(kw[c][i] for c in curva.columnas) * CUARTO_H / 1000 * inten[i]
                  for i in range(len(curva.filas)))
    ahorro_semana = sum(ahorro_kg(m) for m in combinado)
    if abs((sum(kg_v1) - kg_plan) - ahorro_semana) > TOL * max(1.0, sum(kg_v1)):
        raise EmisionesPlanesInvalidas(f"{curva.escenario}: los kg de la curva del combinado no cierran con la "
                                       "suma de sus movimientos")
    resumen = {
        "kg_v1_semana": sum(kg_v1), "kg_combinado_semana": kg_plan, "ahorro_kg": ahorro_semana,
        "ahorro_pct": ahorro_semana / sum(kg_v1) * 100, "sentido": sentido(ahorro_semana),
        "movimientos": len(combinado),
        "texto": f"combinado: {texto_ahorro(ahorro_semana, 2)} en la semana ({numero_es(sum(kg_v1), 0)} kg CO₂ "
                 f"de la línea de base)",
        "texto_kg": nota,
    }
    return filas_mov, filas_planes, resumen


def rearmar_planes(carpeta_planes):
    """Rearma una ejecución de planes publicable y frena si no coincide como texto con lo publicado.

    Devuelve (carpeta_v1, huellas de la v1, cortes_en_turno, curvas, resultados).
    """
    carpeta_planes = Path(carpeta_planes)
    _terminada(carpeta_planes, planes.NOMBRE)
    informe_planes = _json(carpeta_planes / "informe.json")
    if not informe_planes.get("publicable"):
        raise EmisionesPlanesInvalidas(f"{relativa(carpeta_planes)} no es publicable: no se le suman emisiones")
    carpeta_v1 = RAIZ / informe_planes["linea_base"]["carpeta"]
    antes_v1 = huellas(carpeta_v1)
    if antes_v1 != informe_planes["linea_base"]["huellas"]:
        raise EmisionesPlanesInvalidas(f"{relativa(carpeta_v1)} no es la línea de base que usaron los planes")

    # R14 como en la ejecución de planes; las anteriores a R14 no tienen la clave y se rearman sin ella
    cortes_en_turno = planes.cortes_permitidos(informe_planes)
    archivos_planes, _, curvas, resultados = planes.calcular_con_movimientos(
        carpeta_v1, cortes_en_turno=cortes_en_turno)
    for nombre in COMPARADOS:
        if archivos_planes[nombre] != (carpeta_planes / nombre).read_text(encoding="utf-8"):
            raise EmisionesPlanesInvalidas(f"{nombre} rearmado no coincide como texto con el publicado en "
                                           f"{relativa(carpeta_planes)}: no se suman emisiones")
    return carpeta_v1, antes_v1, cortes_en_turno, curvas, resultados


def calcular(carpeta_planes, carpeta_red):
    """Todo el cálculo, sin escribir nada. Devuelve ({archivo: texto}, informe)."""
    carpeta_planes, carpeta_red = Path(carpeta_planes), Path(carpeta_red)
    antes_planes, antes_red = huellas(carpeta_planes), huellas(carpeta_red)
    carpeta_v1, antes_v1, cortes_en_turno, curvas, resultados = rearmar_planes(carpeta_planes)

    informe_red, intensidad = leer_red(carpeta_red)
    nota = informe_red["texto_kg"]
    movimientos, filas_planes, resumen = [], [], {}
    for escenario, curva in curvas.items():
        m, p, r = calcular_escenario(curva, resultados[escenario], intensidad, nota)
        movimientos += m
        filas_planes += p
        resumen[escenario] = r

    avisos = [informe_red["carbon"]["aviso"], informe_red["supuesto_no_verificado"]]
    for escenario in curvas:
        con = [f for f in filas_planes if f["escenario"] == escenario and f["movimientos"]]
        mas = [f for f in con if f["sentido"] == "emite más"]
        if mas:
            avisos.append(f"{escenario}: {len(mas)} de {len(con)} planes con movimientos emiten más CO₂ que la "
                          "línea de base")
    archivos = {
        "emisiones_planes.csv": tabla_csv(filas_planes),
        "emisiones_movimientos.csv": tabla_csv(movimientos),
    }
    informe = _redondear({
        "emisiones_planes": NOMBRE,
        "planes": {"carpeta": relativa(carpeta_planes), "huellas": antes_planes,
                   "rearmado_igual_al_publicado": list(COMPARADOS),
                   **({} if cortes_en_turno else {"cortes_en_turno": planes.PROHIBIDOS})},
        "linea_base": {"carpeta": relativa(carpeta_v1), "huellas": antes_v1},
        "emisiones_red": {"carpeta": relativa(carpeta_red), "huellas": antes_red,
                          "desde": informe_red["desde"], "hasta": informe_red["hasta"],
                          "intensidad": informe_red["intensidad"],
                          "contraste_redata": {k: informe_red["contraste_redata"][k]
                                               for k in ("diferencia_min_pct", "diferencia_max_pct", "frena")}},
        "metodo": informe_red["metodo"] + (" Emisiones de cada cuarto = kWh / 1000 × intensidad del cuarto. "
                                           "El ahorro de un plan es la suma de sus movimientos y se atribuye al "
                                           "día del plan, como en los euros."),
        "euros": "no se recalculan ni se escriben: el rearmado coincide como texto con la ejecución de planes",
        "texto_kg": nota,
        "resumen": resumen,
        "avisos": avisos,
        "condiciones_de_uso": informe_red["condiciones_de_uso"],
        "pendientes": informe_red["pendientes"],
    })
    archivos["informe.json"] = json.dumps(informe, ensure_ascii=False, indent=2) + "\n"
    if (huellas(carpeta_planes), huellas(carpeta_red), huellas(carpeta_v1)) != (antes_planes, antes_red, antes_v1):
        raise EmisionesPlanesInvalidas("una carpeta de entrada cambió durante el cálculo")
    return archivos, informe


def ejecutar(carpeta_planes, carpeta_red):
    archivos, informe = calcular(carpeta_planes, carpeta_red)
    entrada = {"planes": informe["planes"]["carpeta"], "emisiones_red": informe["emisiones_red"]["carpeta"]}
    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada) as corrida:
        corrida.registrar("rearmar_planes", "hecho", salida={
            "carpeta": informe["planes"]["carpeta"], "iguales_como_texto": list(COMPARADOS)})
        corrida.registrar("leer_intensidad", "hecho", salida={
            "carpeta": informe["emisiones_red"]["carpeta"], "cuartos": informe["emisiones_red"]["intensidad"]["cuartos"]})
        for nombre, contenido in archivos.items():
            corrida.guardar(nombre, contenido)
        actuales = (huellas(RAIZ / informe["planes"]["carpeta"]), huellas(RAIZ / informe["emisiones_red"]["carpeta"]))
        if actuales != (informe["planes"]["huellas"], informe["emisiones_red"]["huellas"]):
            raise EmisionesPlanesInvalidas("una carpeta de entrada cambió")
        corrida.registrar("verificar_entradas_intactas", "hecho", salida={"huellas_iguales": True})
        corrida.decision("Emisiones de los planes fase 1. " + "; ".join(
            f"{e}: {r['texto']}" for e, r in informe["resumen"].items()) + f". Nota: {informe['texto_kg']}.")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="kg de CO₂ de la línea de base y de los planes de la fase 1.")
    lector.add_argument("planes", type=Path, help="carpeta de la ejecución planes_fase_1")
    lector.add_argument("emisiones_red", type=Path, help="carpeta de la ejecución emisiones_red")
    args = lector.parse_args(argumentos)
    try:
        print(ejecutar(args.planes, args.emisiones_red))
    except DatosInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
