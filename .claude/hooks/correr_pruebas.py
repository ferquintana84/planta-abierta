#!/usr/bin/env python3
# Hook Stop de Planta Abierta: al terminar cada respuesta corre las pruebas sin API.
# Pasan: sale con 0 y no dice nada.
# Fallan: sale con 2 y manda a stderr el final del resultado; Claude lo lee y sigue.
# Si ya se está continuando por un Stop (stop_hook_active), no insiste: avisa y sale con 0.
# Si el propio hook falla, avisa a la persona responsable del repo y sale con 0: no traba el trabajo.
# Compatible con Python 3.9 (el de macOS en /usr/bin/python3).
import json
import subprocess
import sys
from pathlib import Path

# Raíz del repo: este archivo está en .claude/hooks/
RAIZ = Path(__file__).resolve().parents[2]
PYTHON = RAIZ / ".venv" / "bin" / "python"
COMANDO = [str(PYTHON), "-m", "pytest", "-m", "not api", "-q"]
TOPE_SEGUNDOS = 80
LINEAS_FINALES = 15

# Códigos de pytest: 0 = pasaron, 5 = no había pruebas para correr
PASARON = {0, 5}
# 1 = fallaron pruebas, 2 = error al juntarlas (por ejemplo, un import roto)
FALLARON = {1, 2}


def avisar(mensaje):
    # Aviso para la persona responsable, sin trabar: systemMessage se muestra al usuario
    print(json.dumps({"systemMessage": f"Hook de pruebas: {mensaje}"}))
    sys.exit(0)


def main():
    datos = json.load(sys.stdin)
    if not PYTHON.exists():
        avisar(f"no encuentro {PYTHON}; no corrí las pruebas.")

    try:
        resultado = subprocess.run(
            COMANDO, cwd=RAIZ, capture_output=True, text=True, timeout=TOPE_SEGUNDOS
        )
    except subprocess.TimeoutExpired:
        avisar(f"pytest tardó más de {TOPE_SEGUNDOS} s y lo corté.")

    codigo = resultado.returncode
    if codigo in PASARON:
        sys.exit(0)

    # Solo las últimas líneas: el resumen que dice qué falló
    lineas = (resultado.stdout + resultado.stderr).strip().splitlines()
    final = "\n".join(lineas[-LINEAS_FINALES:])

    if codigo not in FALLARON:
        avisar(f"pytest terminó con código {codigo} (problema de pytest, no de las pruebas).\n{final}")
    if datos.get("stop_hook_active"):
        # Antibucle: ya hubo un intento de arreglo; no se insiste
        avisar(f"las pruebas siguen fallando después de un intento de arreglo:\n{final}")

    print(f"Fallan las pruebas sin API. Arreglalas antes de terminar:\n{final}", file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as error:
        # A diferencia del hook del archivo de claves, este no es una baranda: si falla, no traba
        avisar(f"falló ({error}); no se corrieron las pruebas.")
