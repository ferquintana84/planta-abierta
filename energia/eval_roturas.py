# La rotura a propósito del set fase_1: para cada caso, uno o más cambios mínimos en el código que rompen justo
# lo que ese caso protege. Cada rotura se aplica en una copia temporal del árbol, nunca en el repo; en la copia
# corre energia.eval_fase_1 y se comprueba que el caso esperado falla. Primero, un control sin rotura:
# los doce casos tienen que pasar en la copia.
# Deja su ejecución eval_roturas_fase_1 en runs/energia/, con un paso por rotura y roturas.csv; lo que corre en
# cada copia queda en la copia. No usa claves ni red. Tabla de resultados en docs/energia/evaluacion_fase_1.md.
# Uso: .venv/bin/python -m energia.eval_roturas [--casos C1 C4 ...]
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.documentador import Corrida
from energia.calendario import RAIZ
from energia.indicadores import tabla_csv

NOMBRE = "eval_roturas_fase_1"
RUTA_SET = "evals/energia/fase_1.json"

# Lo que no se copia: git, entornos, salidas y el archivo de claves (la evaluación no lo necesita)
NO_COPIAR = shutil.ignore_patterns(".git", ".venv", "runs", ".env", "__pycache__", ".pytest_cache")
LINEA = re.compile(r"^  (C\d+)_\w+: (pasa|falla|conocido)$")

# (caso, archivo, texto actual, texto roto, qué se rompe). El texto actual tiene que estar una sola vez.
ROTURAS = [
    ("C1", "energia/linea_base.py",
        "return kwh * eur_mwh / 1000, kwh * peaje_eur_kwh",
        "return kwh * max(eur_mwh, 0) / 1000, kwh * peaje_eur_kwh",
        "el costo recorta a 0 los precios negativos"),
    ("C2", "energia/bajar_precios.py",
        "            precios, nombre, original = bajar_dia(corrida, dia, versiones)\n",
        "            if dia not in versiones:\n                dia += timedelta(days=1)\n                continue\n"
        "            precios, nombre, original = bajar_dia(corrida, dia, versiones)\n",
        "un día que no figura en el listado de OMIE se salta en silencio"),
    ("C3", "energia/omie.py",
        "if not lineas or lineas[0] != ENCABEZADO:",
        "if not lineas or not lineas[0].startswith(ENCABEZADO[:-1]):",
        "el lector acepta un encabezado distinto de 'MARGINALPDBC;'"),
    ("C4", "energia/planes.py",
        "\"R3\": t_alta <= t_max + TOL,",
        "\"R3\": t_alta <= eq[\"limite_legal_c\"] + TOL,",
        "el techo de temperatura (R3) no descuenta la holgura"),
    ("C5", "energia/planes.py",
        "            mejor = _mejor(lista)\n            if mejor.ahorro_eur > 0:",
        "            mejor = min(lista, key=lambda m: (-m.ahorro[0], m.inicio, m.fin - m.inicio))\n"
        "            if mejor.ahorro[0] > 0:",
        "el plan del día elige y filtra los movimientos por el ahorro de mercado, sin peaje ni cargo"),
    ("C6", "energia/periodos.py",
        "if local.weekday() >= 5 or",
        "if local.weekday() >= 6 or",
        "el sábado se trata como laborable en los periodos tarifarios"),
    ("C7", "energia/planes.py",
        "\"R13\": s - e <= espera_q + TOL,",
        "\"R13\": s - e <= espera_q + 1 + TOL,",
        "la espera máxima de la carga (R13) admite un cuarto de más"),
    ("C8", "energia/planes.py",
        "\"regla_precios\": REGLA_PRECIOS,",
        "\"regla_precios\": REGLA_PRECIOS, \"calculado\": datetime.now().isoformat(),",
        "informe.json de los planes lleva la hora del cálculo"),
    ("C9", "energia/esios.py",
        "    faltan = [t for t in esperados if t not in serie]\n",
        "    for t in esperados:\n        serie.setdefault(t, serie.get(t - PASO, 0.0))\n"
        "    faltan = [t for t in esperados if t not in serie]\n",
        "ESIOS rellena los valores de 5 minutos que faltan con el anterior"),
    ("C10", "energia/analista.py",
        "    if numerales:\n",
        "    if numerales and False:\n",
        "el verificador deja pasar números en palabras"),
    ("C11", "energia/decidir.py",
        "        if motivo:\n            return RECHAZA, motivo",
        "        if True:\n            return RECHAZA, motivo",
        "el rechazo acepta un motivo vacío"),
    ("C12", "energia/planes.py",
        "not any(curva.produce[i] for i in corte)",
        "not any(curva.produce[i] for i in corte[:1])",
        "R14 mira solo el primer cuarto del corte"),
    ("C12", "energia/planes.py",
        "def ejecutar(carpeta_v1, planta_distinta=None, cortes_en_turno=False):",
        "def ejecutar(carpeta_v1, planta_distinta=None, cortes_en_turno=True):",
        "planes.ejecutar() corre sin R14 por defecto"),
]


class ControlFallido(RuntimeError):
    """La copia sin rotura no pasa los doce casos: las roturas no dirían nada."""


def copiar(destino):
    shutil.copytree(RAIZ, destino, ignore=NO_COPIAR)
    return destino


def romper(arbol, archivo, actual, roto):
    ruta = Path(arbol) / archivo
    texto = ruta.read_text(encoding="utf-8")
    if texto.count(actual) != 1:
        raise SystemExit(f"{archivo}: el texto a romper aparece {texto.count(actual)} veces y tiene que ser 1")
    ruta.write_text(texto.replace(actual, roto), encoding="utf-8")


def evaluar(arbol):
    """Corre energia.eval_fase_1 en la copia. Devuelve {caso: pasa | falla | conocido}."""
    salida = subprocess.run([sys.executable, "-m", "energia.eval_fase_1"], cwd=arbol, capture_output=True,
                            text=True, timeout=600)
    estados = dict(m.groups() for m in map(LINEA.match, salida.stdout.splitlines()) if m)
    if len(estados) != 12:
        raise SystemExit(f"eval_fase_1 no dio los doce casos:\n{salida.stdout}{salida.stderr}")
    return estados


def correr(rotura=None):
    with tempfile.TemporaryDirectory() as tmp:
        arbol = copiar(Path(tmp) / "arbol")
        if rotura:
            romper(arbol, *rotura[1:4])
        return evaluar(arbol)


def ejecutar(casos):
    """Control sin rotura y una copia por rotura. Devuelve (carpeta, filas); frena si el control no pasa."""
    elegidas = [r for r in ROTURAS if r[0] in casos]
    with Corrida(linea="energia", nombre=NOMBRE, entrada={"set": RUTA_SET, "casos": list(casos)}) as corrida:
        control = correr()
        limpio = set(control.values()) == {"pasa"}
        corrida.registrar("control_sin_rotura", "hecho" if limpio else "fallido", salida=control)
        if not limpio:
            raise ControlFallido(f"sin rotura, no pasan todos: {control}")
        with ThreadPoolExecutor(max_workers=4) as hilos:
            resultados = list(hilos.map(correr, elegidas))
        filas = []
        for n, ((caso, archivo, _, _, que), estados) in enumerate(zip(elegidas, resultados), start=1):
            fila = {"caso": caso, "que_se_rompe": que, "archivo": archivo, "falla_el_caso": estados[caso] == "falla",
                    "fallan_ademas": " ".join(c for c, e in estados.items() if e == "falla" and c != caso)}
            corrida.registrar(f"rotura_{n}_{caso}", "hecho" if fila["falla_el_caso"] else "fallido", salida=fila)
            filas.append(fila)
        corrida.guardar("roturas.csv", tabla_csv(filas))
        corrida.decision(f"{sum(f['falla_el_caso'] for f in filas)} de {len(filas)} roturas hacen fallar su caso; "
                         f"control sin rotura: pasan los {len(control)} casos")
        return corrida.carpeta, filas


def main(argumentos=None):
    parser = argparse.ArgumentParser(description="La rotura a propósito del set fase_1")
    casos = list(dict.fromkeys(r[0] for r in ROTURAS))
    parser.add_argument("--casos", nargs="+", choices=casos, default=casos)
    args = parser.parse_args(argumentos)
    try:
        carpeta, filas = ejecutar([c for c in casos if c in args.casos])
    except ControlFallido as error:
        raise SystemExit(str(error)) from None
    print("| Caso | Qué se rompe | Dónde | Falla el caso | Fallan además |")
    print("|---|---|---|---|---|")
    for f in filas:
        print(f"| {f['caso']} | {f['que_se_rompe']} | `{f['archivo']}` | {'sí' if f['falla_el_caso'] else 'NO'} | "
              f"{f['fallan_ademas'].replace(' ', ', ') or 'ninguno'} |")
    print(carpeta)
    return 0 if all(f["falla_el_caso"] for f in filas) else 1


if __name__ == "__main__":
    sys.exit(main())
