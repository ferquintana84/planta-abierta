# Persona en la puerta: aprueba o rechaza, día por día, una ejecución recomendacion_fase_1.
# Abre su propia ejecución y no escribe nada en la carpeta de la recomendación. La corre una persona, no Claude Code.
# Ver docs/energia/analista.md.
# Uso: .venv/bin/python -m energia.decidir runs/energia/<recomendacion_fase_1> --quien "planificador (Nombre, fase 1)"
import argparse
from datetime import datetime
from pathlib import Path

from core.documentador import Corrida
from energia import analista
from energia.campos import DatosInvalidos
from energia.indicadores import huellas, relativa, tabla_csv

NOMBRE = "decision_recomendacion_fase_1"
APRUEBA, RECHAZA, SIN = "aprobada", "rechazada", "sin recomendación"


class DecisionInvalida(DatosInvalidos):
    """La entrada de la decisión no es la esperada."""


def leer_recomendacion(carpeta):
    carpeta = Path(carpeta)
    analista.terminada(carpeta, analista.NOMBRE)
    return analista.leer_json(carpeta / "informe.json"), analista.leer_csv(carpeta / "recomendaciones.csv")


def mostrar(fila, informe):
    renglones = [
        "", f"{fila['dia']} · plan {fila['plan']} ({fila['motivo_eleccion']})",
        f"  Explicación: {fila['texto']}",
        f"  Origen: ahorro_eur {fila['ahorro_eur']}, ahorro_pct_dia {fila['ahorro_pct_dia']}, "
        f"costo_v1_dia_eur {fila['costo_v1_dia_eur']}, ahorro_kg {fila['ahorro_kg']} ({fila['sentido']})",
        f"  Nota kg: {fila['nota_kg']}",
    ]
    return "\n".join(renglones)


def _preguntar(leer, escribir):
    while True:
        respuesta = leer("¿Aprobás? [a = aprueba, r = rechaza]: ").strip().lower()
        if respuesta in ("a", "r"):
            break
        escribir("Respondé a o r.")
    if respuesta == "a":
        return APRUEBA, ""
    while True:
        motivo = leer("Motivo del rechazo (obligatorio): ").strip()
        if motivo:
            return RECHAZA, motivo
        escribir("El rechazo necesita un motivo.")


def informe_md(rel, quien, informe, decisiones):
    renglones = [
        "# Decisión sobre la recomendación fase 1", "",
        f"- Recomendación: `{rel}` (huellas verificadas antes y después)",
        f"- Quién decide: {quien}",
        f"- {informe['no_orden']}", "",
        "| Día | Plan | Explicación | Decisión | Motivo | Hora |", "|---|---|---|---|---|---|",
    ]
    for d in decisiones:
        renglones.append(f"| {d['dia']} | {d['plan']} | {d['texto'] or '—'} | {d['veredicto']} | "
                         f"{d['motivo'] or '—'} | {d['hora']} |")
    renglones += ["", f"**Semana (código):** {informe['resumen_semana']['texto']}.", "",
                  f"Nota sobre las cifras en kg: {informe['texto_kg']}.", ""]
    return "\n".join(renglones)


def decidir(carpeta, quien, leer=input, escribir=print):
    quien = (quien or "").strip()
    if not quien:
        raise DecisionInvalida("falta quién decide, con su rol, por ejemplo «planificador (Nombre, fase 1)»")
    carpeta = Path(carpeta)
    informe, filas = leer_recomendacion(carpeta)
    antes = huellas(carpeta)
    rel = relativa(carpeta)
    with Corrida(linea="energia", nombre=NOMBRE,
                 entrada={"recomendacion": rel, "huellas_recomendacion": antes, "quien": quien}) as corrida:
        decisiones = []
        for f in filas:
            if f["estado"] == "sale":
                escribir(mostrar(f, informe))
                veredicto, motivo = _preguntar(leer, escribir)
            else:
                escribir(f"\n{f['dia']} · {f['estado']}: {f['motivo']}. Sin recomendación, no hay qué aprobar.")
                veredicto, motivo = SIN, f["motivo"]
            d = {"dia": f["dia"], "plan": f["plan"], "estado_recomendacion": f["estado"], "texto": f["texto"],
                 "veredicto": veredicto, "motivo": motivo, "quien": quien,
                 "hora": datetime.now().astimezone().isoformat(timespec="seconds")}
            # Cada decisión queda escrita apenas se toma
            corrida.registrar(f"{f['dia']}/decision", "hecho", entrada={"dia": f["dia"], "plan": f["plan"]},
                              salida=d)
            decisiones.append(d)
        if huellas(carpeta) != antes:
            raise DecisionInvalida(f"{rel} cambió durante la decisión")
        corrida.registrar("verificar_recomendacion_intacta", "hecho", salida={"huellas_iguales": True})
        corrida.guardar("decisiones.csv", tabla_csv(decisiones))
        corrida.guardar("informe.md", informe_md(rel, quien, informe, decisiones))
        cuenta = {v: sum(d["veredicto"] == v for d in decisiones) for v in (APRUEBA, RECHAZA, SIN)}
        corrida.decision(f"Decisión sobre {rel}, por {quien}: {cuenta[APRUEBA]} aprobadas, "
                         f"{cuenta[RECHAZA]} rechazadas, {cuenta[SIN]} sin recomendación.")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Aprobar o rechazar, día por día, una recomendación de la fase 1.")
    lector.add_argument("recomendacion", type=Path, help="carpeta de la ejecución recomendacion_fase_1")
    lector.add_argument("--quien", required=True, help="quién decide, con su rol: «planificador (Nombre, fase 1)»")
    args = lector.parse_args(argumentos)
    try:
        print(decidir(args.recomendacion, args.quien))
    except DatosInvalidos as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
