# Gasto del mes por línea, sumado desde los pasos registrados en runs/.
# Se corre con: python -m core.gasto  (o con --mes 2026-10 para otro mes)
import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime

from core import config, documentador

PATRON_MES = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


@dataclass
class TotalLinea:
    linea: str
    corridas: int = 0
    llamadas: int = 0       # pasos de modelo, hechos o fallidos
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo: float = 0.0


@dataclass
class Gasto:
    mes: str
    lineas: dict = field(default_factory=dict)   # linea -> TotalLinea
    avisos: list = field(default_factory=list)   # líneas de pasos.jsonl que no se pudieron leer

    @property
    def total(self):
        return sum(t.costo for t in self.lineas.values())

    @property
    def porcentaje_tope(self):
        return self.total / config.TOPE_MENSUAL_USD * 100


def _pasos(archivo, nombre_relativo, avisos):
    # Devuelve los pasos legibles; avisa y saltea los cortados o que no son JSON
    with open(archivo, encoding="utf-8") as f:
        for numero, linea in enumerate(f, start=1):
            if not linea.strip():
                continue
            try:
                paso = json.loads(linea)
            except json.JSONDecodeError:
                avisos.append(f"{nombre_relativo}, línea {numero}: cortada o no es JSON; no se cuenta.")
                continue
            if not isinstance(paso, dict) or not isinstance(paso.get("fin"), str):
                avisos.append(f"{nombre_relativo}, línea {numero}: paso sin hora de fin; no se cuenta.")
                continue
            yield paso


def calcular(mes):
    """Totales del mes (AAAA-MM) por línea, desde runs/<linea>/*/pasos.jsonl."""
    gasto = Gasto(mes=mes)
    base = documentador.CARPETA  # se lee en cada llamada: las pruebas la redirigen
    if not base.is_dir():
        return gasto
    for carpeta_linea in sorted(p for p in base.iterdir() if p.is_dir()):
        for carpeta_corrida in sorted(p for p in carpeta_linea.iterdir() if p.is_dir()):
            archivo = carpeta_corrida / "pasos.jsonl"
            if not archivo.is_file():
                continue
            relativo = f"runs/{carpeta_linea.name}/{carpeta_corrida.name}/pasos.jsonl"
            pasos_del_mes = [p for p in _pasos(archivo, relativo, gasto.avisos)
                             if p["fin"][:7] == mes]
            if not pasos_del_mes:
                continue
            total = gasto.lineas.setdefault(carpeta_linea.name, TotalLinea(carpeta_linea.name))
            total.corridas += 1
            for paso in pasos_del_mes:
                if paso.get("tipo") != "modelo":
                    continue  # los pasos de código no tienen costo
                tokens = paso.get("tokens") or {}
                total.llamadas += 1
                total.tokens_entrada += tokens.get("entrada", 0)
                total.tokens_salida += tokens.get("salida", 0)
                total.costo += paso.get("costo") or 0.0
    return gasto


def _miles(n):
    return f"{n:,}".replace(",", ".")


def _usd(valor):
    return f"{valor:.6f}".replace(".", ",")


def formatear(gasto):
    """Texto del informe, listo para imprimir."""
    if not gasto.lineas:
        return f"No hay corridas registradas en {gasto.mes}."
    filas = [("Línea", "Corridas", "Llamadas", "Tokens entrada", "Tokens salida", "Costo USD")]
    for t in gasto.lineas.values():
        filas.append((t.linea, str(t.corridas), str(t.llamadas),
                      _miles(t.tokens_entrada), _miles(t.tokens_salida), _usd(t.costo)))
    anchos = [max(len(fila[i]) for fila in filas) for i in range(6)]
    renglones = [f"Gasto de {gasto.mes}", ""]
    for fila in filas:
        # La primera columna a la izquierda, los números a la derecha
        renglones.append("  ".join(
            celda.ljust(anchos[i]) if i == 0 else celda.rjust(anchos[i])
            for i, celda in enumerate(fila)))
    tope = f"{config.TOPE_MENSUAL_USD:.2f}".replace(".", ",")
    porcentaje = f"{gasto.porcentaje_tope:.2f}".replace(".", ",")
    renglones += [
        "",
        f"Total del mes: US$ {_usd(gasto.total)}",
        f"Tope del espacio en la consola: US$ {tope}; usado: {porcentaje} %",
        "",
        "Solo cuenta lo registrado en runs/: llamadas hechas por fuera (por ejemplo, core.prueba) no aparecen.",
    ]
    return "\n".join(renglones)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Gasto del mes por línea, desde runs/.")
    parser.add_argument("--mes", help="mes en formato AAAA-MM; por defecto, el actual")
    args = parser.parse_args(argv)
    mes = args.mes or datetime.now().strftime("%Y-%m")
    if not PATRON_MES.fullmatch(mes):
        parser.error(f"--mes debe tener el formato AAAA-MM, por ejemplo 2026-10: {mes!r}")
    gasto = calcular(mes)
    for aviso in gasto.avisos:
        print(f"Aviso: {aviso}", file=sys.stderr)
    print(formatear(gasto))
    return 0


if __name__ == "__main__":
    sys.exit(main())
