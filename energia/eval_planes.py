# Evaluación de los planes de la fase 1 con el set evals/energia/planes_fase_1.json (core.evaluacion).
# Cada caso arma su propia v1 en una carpeta temporal con linea_base.calcular() sobre los precios que
# nombra (la copia de tests/energia/datos/linea_base/), con un cambio sintético de precios o de
# flexibilidad si el caso lo pide, corre planes.calcular() y comprueba la respuesta correcta.
# Uso: .venv/bin/python -m energia.eval_planes
import csv
import io
import tempfile
from functools import lru_cache
from pathlib import Path

import yaml

from core.evaluacion import evaluar
from energia import linea_base, planes
from energia.calendario import RAIZ

SET = "planes_fase_1"
PLANTA = RAIZ / "plantas" / "referencia"


@lru_cache(maxsize=None)
def _archivos_v1(precios):
    archivos, _ = linea_base.calcular(RAIZ / precios)
    return tuple(archivos.items())


def armar_v1(precios, destino, omie_sintetico=None):
    """Escribe en destino los archivos de una linea_base_v1. omie_sintetico cambia el OMIE de un tramo.

    omie_sintetico = {"dia": "AAAA-MM-DD", "desde": "HH:MM", "hasta": "HH:MM", "eur_mwh": número}: en las
    dos curvas se reemplaza eur_mwh_omie y se recalculan eur_mwh_total, mercado_eur y total_eur.
    """
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, contenido in _archivos_v1(precios):
        if omie_sintetico and nombre.startswith("curva_"):
            contenido = _cambiar_omie(contenido, omie_sintetico)
        (destino / nombre).write_text(contenido, encoding="utf-8")
    return destino


def _cambiar_omie(texto_csv, cambio):
    filas = list(csv.DictReader(io.StringIO(texto_csv)))
    f = "{:.6f}".format
    for fila in filas:
        dia, hora = fila["inicio"][:10], fila["inicio"][11:16]
        if dia == cambio["dia"] and cambio["desde"] <= hora < cambio["hasta"]:
            omie = float(cambio["eur_mwh"])
            kwh = float(fila["kwh"])
            peaje, cargo = float(fila["peaje_eur_kwh"]), float(fila["cargo_eur_kwh"])
            fila["eur_mwh_omie"] = f(omie)
            fila["eur_mwh_total"] = f(omie + (peaje + cargo) * 1000)
            fila["mercado_eur"] = f(kwh * omie / 1000)
            fila["total_eur"] = f(kwh * omie / 1000 + float(fila["peaje_eur"]) + float(fila["cargo_eur"]))
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, fieldnames=list(filas[0]), lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(filas)
    return salida.getvalue()


def armar_flexibilidad(destino, cambios):
    """Copia de flexibilidad.yaml con cambios {"equipo.campo": valor}; las notas quedan como están."""
    datos = yaml.safe_load((PLANTA / planes.FLEXIBILIDAD).read_text(encoding="utf-8"))
    for ruta, valor in cambios.items():
        equipo, campo = ruta.split(".")
        datos["equipos"][equipo][campo] = valor
    destino = Path(destino) / planes.FLEXIBILIDAD
    destino.write_text(yaml.safe_dump(datos, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return destino


def _filas(texto_csv):
    return list(csv.DictReader(io.StringIO(texto_csv)))


# --- comprobaciones: cada una devuelve (cumple, detalle) ---------------------

def precios_negativos(entrada, archivos, informe, v1):
    dia, ref = entrada["omie_sintetico"]["dia"], entrada["dia_referencia"]
    movs = _filas(archivos["movimientos.csv"])
    rech = _filas(archivos["rechazados.csv"])
    detalle = []
    for escenario in informe["resumen"]:
        curva = _filas((v1 / f"curva_{escenario}.csv").read_text(encoding="utf-8"))
        negativos = [f["inicio"] for f in curva if f["inicio"].startswith(dia) and float(f["eur_mwh_total"]) < 0]
        if not negativos:
            return False, f"{escenario}: el {dia} no tiene ningún cuarto con precio total negativo"
        for equipo in ("camara_recepcion_carne", "camara_masas", "camara_frescos"):
            n_dia = sum(1 for m in movs if m["escenario"] == escenario and m["equipo"] == equipo and m["dia"] == dia)
            n_ref = sum(1 for m in movs if m["escenario"] == escenario and m["equipo"] == equipo and m["dia"] == ref)
            r_dia = sorted((r["regla"], r["candidatos"]) for r in rech
                           if r["escenario"] == escenario and r["equipo"] == equipo and r["dia"] == dia)
            r_ref = sorted((r["regla"], r["candidatos"]) for r in rech
                           if r["escenario"] == escenario and r["equipo"] == equipo and r["dia"] == ref)
            if n_dia == 0 or n_dia != n_ref or r_dia != r_ref:
                return False, f"{escenario}, {equipo}: {n_dia} movimientos el {dia} y {n_ref} el {ref}"
        en_negativo = [m for m in movs if m["escenario"] == escenario and m["dia"] == dia
                       and float(m["costo_plan_eur"]) < 0 and float(m["ahorro_eur"]) > float(m["costo_v1_eur"])]
        if not en_negativo:
            return False, f"{escenario}: ningún movimiento del {dia} tiene costo negativo en sus cuartos"
        detalle.append(f"{escenario}: {len(negativos)} cuartos negativos, {len(en_negativo)} movimientos con "
                       "costo negativo y ahorro mayor que el costo de la v1 en sus cuartos")
    return True, "; ".join(detalle)


def camara_sin_margen(entrada, archivos, informe, v1):
    equipo = entrada["equipo"]
    for escenario, por_carga in informe["por_carga"].items():
        dias = por_carga[equipo]
        if any(d["validos"] for d in dias.values()):
            return False, f"{escenario}: {equipo} tiene movimientos válidos"
        for dia, d in dias.items():
            if set(d["rechazos"]) - {"R1", entrada["regla"]}:
                return False, f"{escenario}, {dia}: {equipo} tiene rechazos {d['rechazos']}"
        otras = [n for n, v in por_carga.items() if n != equipo and n.startswith("camara_")
                 and not any(d["validos"] for d in v.values())]
        if otras:
            return False, f"{escenario}: también quedan sin movimientos {otras}"
    if any(equipo in p["movimientos"] for p in _filas(archivos["planes.csv"])):
        return False, f"algún plan nombra a {equipo}"
    if not any(equipo in a and entrada["aviso"] in a for a in informe["avisos"]):
        return False, f"falta el aviso «{entrada['aviso']}»"
    return True, f"{equipo}: 0 movimientos válidos; rechazados por {entrada['regla']} (y por R1 los menores de 1 h)"


def fin_de_semana_camaras(entrada, archivos, informe, v1):
    sabado, laborable = entrada["dia"], entrada["dia_laborable"]
    movs = _filas(archivos["movimientos.csv"])
    for escenario, por_carga in informe["por_carga"].items():
        for equipo, dias in por_carga.items():
            if not equipo.startswith("camara_"):
                continue
            a, b = dias[sabado], dias[laborable]
            if (a["candidatos"], a["validos"], a["rechazos"]) != (b["candidatos"], b["validos"], b["rechazos"]):
                return False, f"{escenario}, {equipo}: el {sabado} y el {laborable} no tienen los mismos cortes"
        del_sabado = [m for m in movs if m["escenario"] == escenario and m["dia"] == sabado
                      and m["equipo"].startswith("camara_")]
        for m in del_sabado:
            pen = float(m["kwh_penalizacion"])
            if float(m["ahorro_peaje_eur"]) > 0 or float(m["ahorro_cargo_eur"]) > 0 or pen <= 0:
                return False, f"{escenario}, {m['movimiento']}: peaje o cargo ahorran en un día todo P6"
        if not any(a.startswith(f"{escenario}: {sabado}: todo P6") for a in informe["avisos"]):
            return False, f"{escenario}: falta el aviso del {sabado} todo P6"
    return True, f"el {sabado} tiene los mismos cortes de cámara que el {laborable}; peaje y cargo solo restan"


def plomo_sin_eleccion(entrada, archivos, informe, v1):
    equipo = entrada["equipo"]
    for escenario, por_carga in informe["por_carga"].items():
        for dia, d in por_carga[equipo].items():
            if d["ventanas"] != entrada["ventanas"] or d["mejor_ahorro_eur"] != 0.0:
                return False, f"{escenario}, {dia}: {d['ventanas']} ventanas y ahorro {d['mejor_ahorro_eur']}"
    if any(p["plan"] == f"solo_{equipo}" or equipo in p["movimientos"] for p in _filas(archivos["planes.csv"])):
        return False, f"algún plan mueve a {equipo}"
    avisos = [a for a in informe["avisos"] if f"{equipo}: 1 ventana" in a]
    if len(avisos) != len(informe["resumen"]) or not all(entrada["fuente"] in a for a in avisos):
        return False, f"falta el aviso de una ventana con la fuente «{entrada['fuente']}»"
    return True, f"{equipo}: 1 ventana por noche, ahorro 0 exacto, aviso con la fuente"


def repeticion(entrada, archivos, informe, v1, otra=None):
    distintos = [n for n in archivos if archivos[n].encode("utf-8") != otra[n].encode("utf-8")]
    return not distintos, "iguales byte a byte" if not distintos else f"distintos: {distintos}"


COMPROBACIONES = {
    "precios_negativos": precios_negativos,
    "camara_sin_margen": camara_sin_margen,
    "fin_de_semana_camaras": fin_de_semana_camaras,
    "plomo_sin_eleccion": plomo_sin_eleccion,
    "repeticion": repeticion,
}


def correr_caso(entrada):
    """Arma la entrada del caso, corre los planes y devuelve {cumple, detalle, ahorro_eur}."""
    with tempfile.TemporaryDirectory() as tmp:
        v1 = armar_v1(entrada["precios"], Path(tmp) / "linea_base_v1", entrada.get("omie_sintetico"))
        flex = armar_flexibilidad(tmp, entrada["flexibilidad"]) if entrada.get("flexibilidad") else None
        en_turno = entrada.get("cortes_en_turno", False)           # true: sin R14
        archivos, informe = planes.calcular(v1, flexibilidad=flex, cortes_en_turno=en_turno)
        extra = {}
        if entrada["comprobar"] == "repeticion":
            extra["otra"], _ = planes.calcular(v1, flexibilidad=flex, cortes_en_turno=en_turno)
        cumple, detalle = COMPROBACIONES[entrada["comprobar"]](entrada, archivos, informe, v1, **extra)
    return {"cumple": cumple, "detalle": detalle,
            "ahorro_eur": informe["resumen"]["lunes_a_viernes"]["ahorro_eur"]}


def caso(corrida, entrada):
    """Función de core.evaluacion: no usa la ejecución abierta, porque no llama a ningún modelo."""
    return correr_caso(entrada)


def main():
    informe = evaluar("energia", SET, caso)
    print(f"{informe['carpeta']}: {informe['veredicto']}")


if __name__ == "__main__":
    main()
