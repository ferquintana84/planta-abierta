# Baja los precios del mercado diario de OMIE (zona España) de un rango de días y los guarda
# normalizados en la carpeta de la ejecución, junto con los originales y la cita de la fuente.
# Uso: .venv/bin/python -m energia.bajar_precios 2026-11-16 2026-11-22
import argparse
import csv
import hashlib
import io
from datetime import date, timedelta

from core.documentador import Corrida
from energia.omie import (
    URL_DESCARGA, URL_LISTADO, PARAMS_LISTADO, bajar_dia, versiones_publicadas,
)

AVISO_LEGAL = (
    "«En caso de que se utilice la información de la página Web de OMIE en su formato original, "
    "se debe citar la fuente.» La información pública y gratuita «puede ser utilizada libremente, "
    "siempre que se respete íntegramente su contenido original». Aviso legal de OMIE, "
    "https://www.omie.es/es/aviso-legal (consultado el 27 nov 2026)."
)


def _csv(filas):
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(["inicio", "minutos", "eur_mwh", "dia", "periodo", "fichero"])
    escritor.writerows(filas)
    return salida.getvalue()


def _fuente(ficheros):
    lineas = [
        "# Fuente de los precios",
        "",
        "Fuente: OMIE (omie.es), Precios horarios del mercado diario en España, ficheros marginalpdbc.",
        "Columna usada: precio marginal del sistema español (columna 6). Hora: Europe/Madrid.",
        "",
        f"Listado: {URL_LISTADO} con {PARAMS_LISTADO}",
        "",
        "| Día | Fichero | URL | Huella (sha256, 8) |",
        "|---|---|---|---|",
    ]
    for dia, nombre, huella in ficheros:
        url = f"{URL_DESCARGA}?parents=marginalpdbc&filename={nombre}"
        lineas.append(f"| {dia.isoformat()} | {nombre} | {url} | {huella} |")
    lineas += ["", AVISO_LEGAL, ""]
    return "\n".join(lineas)


def bajar(desde, hasta):
    """Baja los días de desde a hasta y devuelve la carpeta de la ejecución."""
    entrada = {"fuente": "omie", "fichero": "marginalpdbc", "zona": "ES",
               "desde": desde.isoformat(), "hasta": hasta.isoformat()}
    with Corrida(linea="energia", nombre="precios_omie", entrada=entrada) as corrida:
        versiones = versiones_publicadas(corrida)
        filas, ficheros = [], []
        dia = desde
        while dia <= hasta:
            precios, nombre, original = bajar_dia(corrida, dia, versiones)
            # El original es ASCII validado: como texto queda igual byte a byte
            corrida.guardar(f"original_{nombre.replace('.', '_')}.txt", original.decode("ascii"))
            ficheros.append((dia, nombre, hashlib.sha256(original).hexdigest()[:8]))
            for p in precios:
                filas.append([p.inicio.isoformat(), p.minutos, repr(p.eur_mwh), dia.isoformat(),
                              p.periodo, nombre])
            dia += timedelta(days=1)
        corrida.guardar("precios_omie.csv", _csv(filas))
        corrida.guardar("fuente.md", _fuente(ficheros))
        corrida.decision(
            f"{len(filas)} cuartos de hora del {desde.isoformat()} al {hasta.isoformat()}, "
            "zona España; entrada del gráfico del paso 03"
        )
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(
        description="Baja los precios del mercado diario de OMIE (España) de un rango de días.")
    lector.add_argument("desde", type=date.fromisoformat)
    lector.add_argument("hasta", type=date.fromisoformat)
    args = lector.parse_args(argumentos)
    if args.hasta < args.desde:
        lector.error("hasta no puede ser anterior a desde")
    carpeta = bajar(args.desde, args.hasta)
    print(carpeta)


if __name__ == "__main__":
    main()
