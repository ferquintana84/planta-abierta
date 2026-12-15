# Intensidad de CO₂ de la red peninsular por cuarto de hora (ESIOS) y su contraste diario con REData.
# Guarda los originales byte a byte; reutiliza los de ejecuciones anteriores y pide solo los días que faltan.
# Frena ante valores faltantes, días incompletos o formato cambiado. Ver docs/energia/emisiones.md.
# Uso: .venv/bin/python -m energia.emisiones_red 2026-11-16 2026-11-22
import argparse
import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta

from core import documentador
from core.documentador import Corrida
from energia import esios, redata
from energia.campos import DatosInvalidos
from energia.estilo_graficos import numero_es
from energia.indicadores import _redondear

NOMBRE = "emisiones_red"
SERIES_ESIOS = (esios.CO2, esios.RENOVABLE, esios.NO_RENOVABLE, esios.CARBON)
SERIES_REDATA = ("emisiones", "generacion")
PATRON = re.compile(r"^original_(esios_\d+|redata_emisiones|redata_generacion)_(\d{8})_(\d{8})\.json$")

METODO = (
    "Intensidad de cada cuarto de hora: promedio de los tres valores de 5 minutos del indicador 10355 de "
    "ESIOS, ponderado por la generación 10351 + 10352 de cada valor, en kg CO₂/MWh. Es la intensidad media "
    "de la generación peninsular medida en tiempo real, no la marginal."
)
SUPUESTO = (
    "ESIOS no documenta sobre qué generación calcula el indicador 10355 (magnitud «tCO2/MW»). Se supone "
    "que es la generación T.Real de la península (10351 + 10352), la misma con la que se pondera: "
    "supuesto no verificado."
)
AVISO_REE = (
    "Aviso legal de Red Eléctrica (https://www.ree.es/es/aviso-legal, punto 5.1, consultado el 9 dic 2026): "
    "se puede publicar o «crear materiales corporativos o académicos siempre que sea con fines informativos "
    "y no con finalidad comercial», con estas condiciones: «I. Mencionar de forma clara y explícita a la "
    "Sociedad como fuente de la información y de los datos. II. No alterar ni desnaturalizar el sentido de "
    "la información ni de los datos. III. Mencionar la fecha de la última actualización de la información "
    "y los datos.»"
)
CONDICIONES_ESIOS = (
    "ESIOS: no se encontró un aviso legal propio (búsqueda web y las páginas esios.ree.es/es/aviso-legal y "
    "esios.ree.es/es/pagina/api, que se arman con JavaScript y no muestran texto; 9 dic 2026). Se aplican "
    "las condiciones con que se pidió el token (uso personal, datos en almacén propio, consultas responsables) "
    "y el aviso legal de Red Eléctrica."
)
PENDIENTES = [
    "Respaldo con factores por tecnología derivados de REData por día: sin implementar, porque ESIOS no "
    "publica la cogeneración peninsular en tiempo real (solo la de los sistemas no peninsulares, 1755).",
    "Consulta a Red Eléctrica sobre el carbón: ESIOS en tiempo real y REData no coinciden.",
    "Verificar sobre qué generación se calcula 10355 y si incluye intercambios internacionales.",
    "Los originales reutilizados no se vuelven a pedir: si Red Eléctrica revisa un día ya guardado, la "
    "revisión no entra hasta pedir ese día en una ejecución sin originales previos.",
]


class EmisionesRedInvalidas(DatosInvalidos):
    """La ejecución no puede seguir."""


@dataclass(frozen=True)
class Original:
    archivo: str
    fuente: str              # esios_10355, redata_emisiones, …
    desde: date
    hasta: date
    contenido: bytes
    origen: str              # "bajado" o la carpeta de la que se reutiliza
    huella: str              # sha256, 8


def _clave(fuente):
    return f"esios_{fuente}" if isinstance(fuente, int) else f"redata_{fuente}"


def nombre_original(clave, desde, hasta):
    return f"original_{clave}_{desde:%Y%m%d}_{hasta:%Y%m%d}.json"


def _dias(desde, hasta):
    return [desde + timedelta(days=k) for k in range((hasta - desde).days + 1)]


def _sha8(contenido):
    return hashlib.sha256(contenido).hexdigest()[:8]


def almacen():
    """clave → originales de ejecuciones emisiones_red terminadas, de la más nueva a la más vieja."""
    base = documentador.CARPETA / "energia"
    previos = {}
    if not base.is_dir():
        return previos
    for carpeta in sorted(base.glob(f"*_{NOMBRE}"), reverse=True):
        try:
            estado = json.loads((carpeta / "run.json").read_text(encoding="utf-8")).get("estado")
        except (OSError, ValueError):
            continue
        if estado != "terminada":
            continue
        for ruta in sorted(carpeta.glob("original_*.json")):
            m = PATRON.match(ruta.name)
            if not m:
                continue
            desde, hasta = (date(int(s[:4]), int(s[4:6]), int(s[6:])) for s in m.groups()[1:])
            contenido = ruta.read_bytes()
            previos.setdefault(m.group(1), []).append(
                Original(ruta.name, m.group(1), desde, hasta, contenido, carpeta.name, _sha8(contenido)))
    return previos


def _validar(corrida, fuente, original):
    paso = f"{original.fuente}_{original.desde:%Y%m%d}_{original.hasta:%Y%m%d}"
    if isinstance(fuente, int):
        return esios.validar(corrida, fuente, original.contenido, original.desde, original.hasta, paso)
    return redata.validar(corrida, fuente, original.contenido, original.desde, original.hasta, paso)


def reunir(corrida, fuente, desde, hasta, previos, token):
    """Elige para cada día el original más nuevo que lo cubre y baja de una vez el tramo que falta.

    Devuelve ({día: original}, {archivo: (original, datos validados)}).
    """
    clave = _clave(fuente)
    elegidos = {}
    for original in previos.get(clave, []):
        for d in _dias(desde, hasta):
            if original.desde <= d <= original.hasta and d not in elegidos:
                elegidos[d] = original
    faltan = [d for d in _dias(desde, hasta) if d not in elegidos]
    usados = {}
    if faltan:
        a, b = faltan[0], faltan[-1]
        if isinstance(fuente, int):
            datos, contenido, huella = esios.bajar_indicador(corrida, fuente, a, b, token())
        else:
            series, actualizado, contenido, huella = redata.bajar_widget(corrida, fuente, a, b)
            datos = (series, actualizado)
        nuevo = Original(nombre_original(clave, a, b), clave, a, b, contenido, "bajado", _sha8(contenido))
        if nuevo.huella != huella:
            raise EmisionesRedInvalidas(f"{nuevo.archivo}: la huella no coincide con la de la descarga")
        usados[nuevo.archivo] = (nuevo, datos)
        for d in _dias(a, b):
            elegidos[d] = nuevo
    for original in {o.archivo: o for o in elegidos.values()}.values():
        if original.archivo not in usados:
            usados[original.archivo] = (original, _validar(corrida, fuente, original))
            corrida.registrar(f"reutilizar_{original.archivo[:-5]}", "hecho", salida={
                "carpeta": original.origen, "huella": original.huella})
    return elegidos, usados


def _serie_esios(fuente, desde, hasta, elegidos, usados):
    serie = {}
    for d in _dias(desde, hasta):
        datos = usados[elegidos[d].archivo][1]
        for t in esios.instantes(d, d):
            serie[t] = datos[t]
    return serie


def _series_redata(desde, hasta, elegidos, usados):
    series, actualizaciones = {}, {}
    for d in _dias(desde, hasta):
        datos, actualizado = usados[elegidos[d].archivo][1]
        actualizaciones[d] = actualizado
        for titulo, valores in datos.items():
            if d in valores:
                series.setdefault(titulo, {})[d] = valores[d]
    for titulo in redata.OBLIGATORIAS["emisiones"] + redata.OBLIGATORIAS["generacion"]:
        series.setdefault(titulo, {})
    return series, actualizaciones


def _pct(x):
    """Porcentaje con signo: +7,5 o −14,3."""
    return ("+" if x > 0 and numero_es(x, 1) != "0,0" else "") + numero_es(x, 1)


def _num(x, decimales=3):
    texto = numero_es(x, decimales)
    return texto.rstrip("0").rstrip(",") if "," in texto else texto


def texto_kg(minimo, maximo):
    """El texto fijo que acompaña toda cifra en kg."""
    return ("intensidad media en tiempo real de ESIOS (Red Eléctrica); la serie consolidada de REData difiere "
            f"entre {_pct(minimo)} % y {_pct(maximo)} % por día en esta semana")


def aviso_carbon(mw, gen_redata, sin_emisiones):
    """Aviso fijo del carbón con las dos cifras, sin rellenar nada."""
    a, b = min(mw), max(mw)
    esios_txt = (f"ESIOS en tiempo real (indicador 547) da {_num(a, 1)} MW en toda la semana" if a == b
                 else f"ESIOS en tiempo real (indicador 547) da entre {_num(a, 1)} y {_num(b, 1)} MW")
    if gen_redata:
        valores = list(gen_redata.values())
        redata_txt = f"REData da entre {_num(min(valores))} y {_num(max(valores))} MWh por día"
        if len(valores) < 7:
            redata_txt += f" en los {len(valores)} días que trae"
    else:
        redata_txt = "REData no trae generación de carbón"
    texto = f"carbón: {esios_txt}; {redata_txt}"
    if sin_emisiones:
        texto += (f"; los días {', '.join(d.isoformat() for d in sin_emisiones)} REData trae generación de "
                  "carbón sin emisiones de carbón, y su total de emisiones no las incluye")
    return texto + ". No se rellena nada; la consulta a Red Eléctrica queda pendiente."


def _csv(filas):
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(list(filas[0]))
    for f in filas:
        escritor.writerow([repr(v) if isinstance(v, float) else ("true" if v is True else "false" if v is False
                                                                  else v) for v in f.values()])
    return salida.getvalue()


def _fuente_md(originales, desde, hasta):
    lineas = [
        "# Fuente de la intensidad de CO₂ de la red",
        "",
        f"Días: {desde.isoformat()} a {hasta.isoformat()}, hora oficial peninsular (Europe/Madrid).",
        "",
        "Fuente principal: Red Eléctrica de España, ESIOS (api.esios.ree.es), indicadores 10355 «CO2 Asociado "
        "Generación T.Real», 10351 «Generación T.Real renovable (Península)» y 10352 «Generación T.Real no "
        "renovable (Península)». Control del carbón: 547 «Generación T.Real carbón». Geo 8741 Península.",
        "",
        "Contraste: Red Eléctrica de España, REData (apidatos.ree.es), widgets diarios "
        f"{redata.EMISIONES} y {redata.GENERACION}, península.",
        "",
        METODO,
        "",
        SUPUESTO,
        "",
        "| Archivo | Origen | Huella (sha256, 8) | Última actualización |",
        "|---|---|---|---|",
    ]
    for o, actualizado in originales:
        lineas.append(f"| {o.archivo} | {o.origen} | {o.huella} | {actualizado or 'no la publica; vale la fecha de consulta del run.json'} |")
    lineas += ["", AVISO_REE, "", CONDICIONES_ESIOS, ""]
    return "\n".join(lineas)


def ejecutar(desde, hasta):
    if hasta < desde:
        raise EmisionesRedInvalidas("hasta no puede ser anterior a desde")
    entrada = {"fuente": "esios", "indicadores": list(SERIES_ESIOS), "geo": esios.GEO_ID,
               "contraste": "redata", "desde": desde.isoformat(), "hasta": hasta.isoformat(),
               "resolucion": "cuarto de hora"}
    previos = almacen()
    token_cache = []

    def token():
        if not token_cache:
            token_cache.append(esios.obtener_token())
        return token_cache[0]

    with Corrida(linea="energia", nombre=NOMBRE, entrada=entrada) as corrida:
        series, originales = {}, {}
        for fuente in SERIES_ESIOS:
            elegidos, usados = reunir(corrida, fuente, desde, hasta, previos, token)
            series[fuente] = _serie_esios(fuente, desde, hasta, elegidos, usados)
            originales.update({k: (o, None) for k, (o, _) in usados.items()})
        rd = {}
        for clave in SERIES_REDATA:
            elegidos, usados = reunir(corrida, clave, desde, hasta, previos, token)
            rd[clave] = _series_redata(desde, hasta, elegidos, usados)
            originales.update({k: (o, d[1]) for k, (o, d) in usados.items()})

        # Originales byte a byte en la carpeta de esta ejecución (son JSON UTF-8: como texto quedan iguales)
        for archivo, (o, _) in sorted(originales.items()):
            corrida.guardar(archivo, o.contenido.decode("utf-8"))
            if _sha8((corrida.carpeta / archivo).read_bytes()) != o.huella:
                raise EmisionesRedInvalidas(f"{archivo}: guardado no queda igual byte a byte")

        cuartos = esios.intensidad_cuartos(series[esios.CO2], series[esios.RENOVABLE], series[esios.NO_RENOVABLE])
        esperados = sum(len(esios.instantes(d, d)) // 3 for d in _dias(desde, hasta))
        if len(cuartos) != esperados:
            raise EmisionesRedInvalidas(f"{len(cuartos)} cuartos y se esperaban {esperados}")
        por_dia_esios = esios.intensidad_dia(cuartos)

        (emis, act_e), (gen, _) = rd["emisiones"], rd["generacion"]
        por_dia_redata = redata.coherencia(emis, gen, desde, hasta)
        gen_carbon, sin_emisiones = redata.carbon(emis, gen)
        mw_carbon = list(series[esios.CARBON].values())

        filas_dia = []
        for d in _dias(desde, hasta):
            kg_e, mwh_e = por_dia_esios[d]
            t_r, kg_r, mwh_r = por_dia_redata[d]
            filas_dia.append({
                "dia": d.isoformat(), "esios_kg_co2_mwh": kg_e, "redata_kg_co2_mwh": kg_r,
                "diferencia_pct": (kg_e / kg_r - 1) * 100, "esios_mwh_generacion": mwh_e,
                "redata_mwh_generacion": mwh_r, "redata_t_co2": t_r,
                "esios_carbon_mw_max": max(series[esios.CARBON][t] for t in esios.instantes(d, d)),
                "redata_carbon_mwh": gen_carbon.get(d, ""),
                "redata_carbon_sin_emisiones": d in sin_emisiones,
                "redata_last_update": act_e[d],
            })
        difs = [f["diferencia_pct"] for f in filas_dia]
        texto = texto_kg(min(difs), max(difs))
        carbon_txt = aviso_carbon(mw_carbon, gen_carbon, sin_emisiones)
        total_mwh = sum(c.mwh_generacion for c in cuartos)
        media = sum(c.kg_co2_mwh * c.mwh_generacion for c in cuartos) / total_mwh

        filas_cuartos = [{"inicio": c.inicio.isoformat(), "minutos": c.minutos, "kg_co2_mwh": c.kg_co2_mwh,
                          "mwh_generacion": c.mwh_generacion, "muestras": c.muestras} for c in cuartos]
        lista_originales = [{"archivo": o.archivo, "origen": o.origen, "huella": o.huella,
                             "last_update": actualizado} for _, (o, actualizado) in sorted(originales.items())]
        consultas = {"esios": sum(o.origen == "bajado" and o.fuente.startswith("esios")
                                  for o, _ in originales.values()),
                     "redata": sum(o.origen == "bajado" and o.fuente.startswith("redata")
                                   for o, _ in originales.values())}
        informe = _redondear({
            "emisiones_red": NOMBRE,
            "desde": desde.isoformat(), "hasta": hasta.isoformat(), "zona": "Europe/Madrid",
            "fuente": {
                "esios": {str(i): {"nombre": n, "magnitud": m} for i, (n, m) in esios.INDICADORES.items()},
                "geo": {"id": esios.GEO_ID, "nombre": esios.GEO_NOMBRE},
                "redata": {"widgets": list(redata.WIDGETS.values()), "geo_limit": "peninsular"},
            },
            "metodo": METODO,
            "supuesto_no_verificado": SUPUESTO,
            "intensidad": {"cuartos": len(cuartos), "media_ponderada_kg_co2_mwh": media,
                           "min_kg_co2_mwh": min(c.kg_co2_mwh for c in cuartos),
                           "max_kg_co2_mwh": max(c.kg_co2_mwh for c in cuartos)},
            "contraste_redata": {"por_dia": filas_dia, "diferencia_min_pct": min(difs),
                                 "diferencia_max_pct": max(difs), "frena": False},
            "texto_kg": texto,
            "carbon": {"esios_mw_min": min(mw_carbon), "esios_mw_max": max(mw_carbon),
                       "redata_mwh_dia": {d.isoformat(): v for d, v in sorted(gen_carbon.items())},
                       "redata_dias_sin_emisiones": [d.isoformat() for d in sin_emisiones],
                       "aviso": carbon_txt},
            "originales": lista_originales,
            "consultas": consultas,
            "condiciones_de_uso": [AVISO_REE, CONDICIONES_ESIOS],
            "avisos": [carbon_txt, SUPUESTO],
            "pendientes": PENDIENTES,
        })
        corrida.guardar("intensidad_red.csv", _csv(filas_cuartos))
        corrida.guardar("contraste_redata.csv", _csv(filas_dia))
        corrida.guardar("fuente.md", _fuente_md([(o, a) for _, (o, a) in sorted(originales.items())], desde, hasta))
        corrida.guardar("informe.json", json.dumps(informe, ensure_ascii=False, indent=2) + "\n")
        corrida.decision(
            f"Intensidad por cuarto de hora (ESIOS) del {desde.isoformat()} al {hasta.isoformat()}: media "
            f"{numero_es(media, 2)} kg CO₂/MWh; {texto}. Consultas: ESIOS {consultas['esios']}, REData "
            f"{consultas['redata']}.")
        return corrida.carpeta


def main(argumentos=None):
    lector = argparse.ArgumentParser(description="Intensidad de CO₂ de la red peninsular por cuarto de hora.")
    lector.add_argument("desde", type=date.fromisoformat)
    lector.add_argument("hasta", type=date.fromisoformat)
    args = lector.parse_args(argumentos)
    try:
        print(ejecutar(args.desde, args.hasta))
    except (DatosInvalidos, esios.FaltaTokenEsios) as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
