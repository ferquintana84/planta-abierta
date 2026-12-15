# Evaluación de la fase 1 con el set evals/energia/fase_1.json (core.evaluacion). Sin API y sin red.
# Cada caso arma su entrada con datos sintéticos (energia/sinteticos.py) o reusa un caso del set
# planes_fase_1 (energia/eval_planes.py), y comprueba la respuesta correcta escrita en el set.
# Las ejecuciones que abre un caso (precios, planes, emisiones, recomendación, decisión) van a una carpeta
# temporal: en runs/energia/ queda solo la ejecución eval_fase_1, con el resultado de cada caso.
# El analista corre con un cliente simulado: ningún caso llama al modelo.
# Uso: .venv/bin/python -m energia.eval_fase_1
import csv
import io
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx2

from core import descarga, documentador, llm
from core.evaluacion import cargar_set, evaluar
from energia import (
    analista, bajar_precios, decidir, emisiones_planes, emisiones_red, esios, eval_planes, linea_base, omie, planes,
)
from energia.calendario import RAIZ
from energia.indicadores import huellas
from energia.periodos import cargar_precios
from energia.sinteticos import TOKEN, ClienteFalso, Servidor, ServidorOmie, armar, dia_tipo, marginalpdbc, plantilla

SET = "fase_1"
PRECIOS = "tests/energia/datos/linea_base/precios_omie"
QUIEN = "planificador (evaluación fase 1, sintético)"
PLANTILLA = "El {dia}: {kg_co2}; el plan ahorra {ahorro_eur}, un {ahorro_pct} del costo del día."
OTRA_PLANTILLA = "Para el {dia} conviene este plan: ahorra {ahorro_eur} ({ahorro_pct}) y {kg_co2}."


# --- entorno aislado -----------------------------------------------------------

class Entorno:
    """Carpeta temporal de ejecuciones, transporte falso para core.descarga y cliente simulado del modelo."""

    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.runs = self.tmp / "runs" / "energia"

    def servir(self, servidor):
        descarga._cliente = httpx2.Client(transport=httpx2.MockTransport(servidor), follow_redirects=True)
        return servidor

    def modelo(self, respuestas):
        cliente = ClienteFalso(respuestas)
        llm._cliente = None
        llm._crear_cliente = lambda: cliente
        return cliente

    def carpetas(self, nombre):
        return sorted(self.runs.glob(f"*_{nombre}")) if self.runs.is_dir() else []


@contextmanager
def aislado():
    guardado = (documentador.CARPETA, descarga._cliente, descarga._esperar, llm._cliente, llm._crear_cliente,
                os.environ.get("ESIOS_TOKEN"))
    with tempfile.TemporaryDirectory() as tmp:
        documentador.CARPETA = Path(tmp) / "runs"
        descarga._esperar = lambda s: None
        os.environ["ESIOS_TOKEN"] = TOKEN        # token sintético: ningún pedido sale a la red
        try:
            yield Entorno(tmp)
        finally:
            (documentador.CARPETA, descarga._cliente, descarga._esperar, llm._cliente, llm._crear_cliente,
             token) = guardado
            if token is None:
                os.environ.pop("ESIOS_TOKEN", None)
            else:
                os.environ["ESIOS_TOKEN"] = token


# --- ayudas --------------------------------------------------------------------

def _filas(texto):
    return list(csv.DictReader(io.StringIO(texto)))


def _leer(ruta):
    return _filas(Path(ruta).read_text(encoding="utf-8"))


def _json(ruta):
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def _pasos(carpeta):
    return [json.loads(x) for x in (Path(carpeta) / "pasos.jsonl").read_text(encoding="utf-8").splitlines()]


def _dias(desde, hasta):
    a, b = date.fromisoformat(desde), date.fromisoformat(hasta)
    return [a + timedelta(days=k) for k in range((b - a).days + 1)]


def precio_sintetico(omie_sintetico):
    """precio(inicio local) → €/MWh: base, y tramos {dia, desde, hasta, eur_mwh} que la reemplazan."""
    base, tramos = omie_sintetico["base_eur_mwh"], omie_sintetico.get("tramos", [])

    def precio(t):
        dia, hora = t.date().isoformat(), t.strftime("%H:%M")
        for tramo in tramos:
            if tramo["dia"] == dia and tramo["desde"] <= hora < tramo["hasta"]:
                return tramo["eur_mwh"]
        return base
    return precio


def bajar_semana(amb, entrada, faltan=(), cambiar=None):
    """Ejecución precios_omie sobre el OMIE sintético del caso. Devuelve la carpeta (o sube el error)."""
    dias = _dias(entrada["desde"], entrada["hasta"])
    amb.servir(ServidorOmie(dias, precio_sintetico(entrada["omie_sintetico"]), faltan, cambiar))
    return bajar_precios.bajar(dias[0], dias[-1])


def v1_sintetica(amb, entrada):
    return eval_planes.armar_v1(str(bajar_semana(amb, entrada)), amb.tmp / "linea_base_v1")


def cadena(amb, v1, desde, hasta, respuestas, cortes_en_turno=False):
    """planes → emisiones_red (ESIOS y REData sintéticos) → emisiones_planes → recomendación (modelo simulado).

    Sin cortes_en_turno, planes.ejecutar() corre sin el argumento: así C12 prueba que R14 está activa por defecto.
    """
    cp = planes.ejecutar(v1, cortes_en_turno=True) if cortes_en_turno else planes.ejecutar(v1)
    amb.servir(Servidor())
    red = emisiones_red.ejecutar(date.fromisoformat(desde), date.fromisoformat(hasta))
    ce = emisiones_planes.ejecutar(cp, red)
    amb.modelo(respuestas)
    return cp, red, ce, analista.ejecutar(cp, ce)


def _fallida(carpeta):
    run = _json(carpeta / "run.json")
    return run["estado"] == "fallida", run.get("error") or ""


# --- comprobaciones: cada una devuelve (cumple, detalle) ----------------------------

def reusa(entrada, amb):
    """Corre un caso del set planes_fase_1 con su propia comprobación (energia/eval_planes.py)."""
    nombre_set, caso_id = entrada["reusa"].split("/")
    caso = next(c for c in cargar_set("energia", nombre_set).casos if c.id == caso_id)
    salida = eval_planes.correr_caso(caso.entrada)
    return salida["cumple"], f"{entrada['reusa']}: {salida['detalle']}"


def dia_sin_precio(entrada, amb):
    falta = date.fromisoformat(entrada["falta"])
    # 1. El día no figura en el listado de OMIE: la ejecución de precios frena y no lo rellena
    try:
        bajar_semana(amb, entrada, faltan=[falta])
        return False, f"la ejecución de precios terminó sin el {falta}"
    except omie.DiaNoPublicado:
        pass
    (carpeta,) = amb.carpetas("precios_omie")
    fallida, error = _fallida(carpeta)
    resumen = (carpeta / "resumen.md").read_text(encoding="utf-8")
    if not (fallida and falta.isoformat() in error and entrada["mensaje"] in error and error in resumen):
        return False, f"precios_omie: estado o error inesperados ({error!r})"
    if (carpeta / "precios_omie.csv").exists() or list(carpeta.glob(f"original_*_{falta:%Y%m%d}_*.txt")):
        return False, "precios_omie dejó un CSV de precios o un original del día faltante"
    # 2. Un CSV de precios sin ese día: la línea de base frena, y sin ella no hay planes ni recomendación
    completa = bajar_semana(amb, entrada)
    sin_dia = amb.tmp / "precios_sin_dia"
    shutil.copytree(completa, sin_dia)
    texto = (sin_dia / "precios_omie.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    (sin_dia / "precios_omie.csv").write_text(
        "".join(x for x in texto if f",{falta.isoformat()}," not in x), encoding="utf-8")
    for original in sin_dia.glob(f"original_marginalpdbc_{falta:%Y%m%d}_*.txt"):
        original.unlink()
    siguiente = f"{falta + timedelta(days=1)}T00:00:00+01:00"
    try:
        linea_base.calcular(sin_dia)
        return False, "la línea de base se calculó con un día faltante"
    except linea_base.LineaBaseInvalida as e:
        if siguiente not in str(e):
            return False, f"la línea de base frena con otro mensaje: {e}"
        error_v1 = str(e)
    return True, (f"el {falta} no figura en el listado: precios_omie queda fallida y su run.json y resumen.md dicen "
                  f"«{error}»; sin CSV de precios no hay línea de base, planes ni recomendación. Con el día quitado "
                  f"del CSV, la línea de base frena: «{error_v1}»")


VARIANTES_OMIE = {
    "encabezado": lambda b: b.replace(b"MARGINALPDBC;", b"MARGINALPDBC_V2;", 1),
    "columna_de_mas": lambda b: b.replace(b";\r\n", b";0;\r\n").replace(b"MARGINALPDBC;0;", b"MARGINALPDBC;"),
    "coma_decimal": lambda b: b.replace(b".", b","),
    "horario": lambda b: b"\r\n".join(b.split(b"\r\n")[:25] + [b"*", b""]),
    "html": lambda b: b"<!DOCTYPE html><html><body>Mantenimiento</body></html>",
}


def omie_estructura_cambiada(entrada, amb):
    dia = date.fromisoformat(entrada["dia"])
    original = marginalpdbc(dia, precio_sintetico(entrada["omie_sintetico"]))
    omie.leer_marginalpdbc(original, dia)                          # el sintético sin cambios se lee
    vistos = []
    for nombre, fragmento in entrada["variantes"].items():
        try:
            omie.leer_marginalpdbc(VARIANTES_OMIE[nombre](original), dia)
            return False, f"{nombre}: el lector aceptó el fichero"
        except omie.FicheroOmieInvalido as e:
            texto = str(e)
        if not texto.startswith(f"marginalpdbc del {dia}: ") or fragmento not in texto:
            return False, f"{nombre}: mensaje inesperado «{texto}»"
        vistos.append(f"{nombre}: «{texto[len(f'marginalpdbc del {dia}: '):]}»")
    # En una ejecución de precios: el paso de validación queda fallido con el motivo y no hay CSV
    try:
        bajar_semana(amb, entrada, cambiar={dia: VARIANTES_OMIE["encabezado"]})
        return False, "la ejecución de precios aceptó el fichero cambiado"
    except omie.FicheroOmieInvalido:
        pass
    (carpeta,) = amb.carpetas("precios_omie")
    fallida, _ = _fallida(carpeta)
    paso = [p for p in _pasos(carpeta) if p["nombre"] == f"validar_{dia:%Y%m%d}"]
    if not (fallida and paso and paso[0]["estado"] == "fallido" and "línea 1" in paso[0]["salida"]["error"]
            and not (carpeta / "precios_omie.csv").exists()):
        return False, "la ejecución de precios no frenó en la validación del día"
    return True, "; ".join(vistos) + f"; en precios_omie, validar_{dia:%Y%m%d} fallido y sin CSV"


def mediodia_temporada_alta(entrada, amb):
    v1 = v1_sintetica(amb, entrada)
    archivos, informe = planes.calcular(v1, cortes_en_turno=entrada.get("cortes_en_turno", False))
    dia, (desde, hasta), periodo = entrada["dia"], entrada["mediodia"], entrada["periodo"]
    regulados = RAIZ / "regulados" / "2026"
    peaje = cargar_precios(regulados / "peajes_6.1TD.yaml").valores[periodo]
    cargo = cargar_precios(regulados / "cargos.yaml").valores[periodo]
    movs, filas_planes = _filas(archivos["movimientos.csv"]), _filas(archivos["planes.csv"])
    detalle = []
    for escenario in informe["resumen"]:
        curva = _leer(v1 / f"curva_{escenario}.csv")
        cuartos = [f for f in curva if f["inicio"][:10] == dia and desde <= f["inicio"][11:16] < hasta]
        if len(cuartos) != 8:
            return False, f"{escenario}: {len(cuartos)} cuartos entre {desde} y {hasta}"
        for f in cuartos:
            kwh, precio = float(f["kwh"]), float(f["eur_mwh_omie"])
            if f["periodo_tarifario"] != periodo or float(f["peaje_eur_kwh"]) != peaje or float(f["cargo_eur_kwh"]) != cargo:
                return False, f"{f['inicio']}: periodo, peaje o cargo no son los de {periodo} en regulados/2026"
            partes = (kwh * precio / 1000, kwh * peaje, kwh * cargo)
            leidas = tuple(float(f[c]) for c in ("mercado_eur", "peaje_eur", "cargo_eur"))
            if any(abs(a - b) > 1e-6 for a, b in zip(partes, leidas)) or \
                    abs(float(f["total_eur"]) - sum(leidas)) > 2e-6:
                return False, f"{f['inicio']}: el costo no es mercado + peaje + cargo del periodo"
        del_dia = [m for m in movs if m["escenario"] == escenario and m["dia"] == dia and m["tipo"] == "corte"]
        for equipo in sorted({m["equipo"] for m in del_dia}):
            de_equipo = [m for m in del_dia if m["equipo"] == equipo]
            trampa = max(de_equipo, key=lambda m: float(m["ahorro_mercado_eur"]))
            pre, corte = trampa["inicio_preenfriamiento"][11:16], trampa["inicio"][11:16]
            regulado = float(trampa["ahorro_peaje_eur"]) + float(trampa["ahorro_cargo_eur"])
            if not (desde <= pre and corte <= hasta and float(trampa["ahorro_mercado_eur"]) > 0
                    and float(trampa["ahorro_eur"]) < 0):
                return False, (f"{escenario}, {equipo}: el mejor movimiento por mercado no es el del mediodía "
                               f"que el peaje vuelve negativo ({trampa['movimiento']})")
            if escenario == entrada["escenario"]:
                detalle.append(f"{equipo}: preenfriar {pre}–{corte} ahorra {float(trampa['ahorro_mercado_eur']):.4f} € "
                               f"de mercado y pierde {-regulado:.4f} € de peaje y cargo")
        indice = {m["movimiento"]: m for m in movs if m["escenario"] == escenario}
        for p in filas_planes:
            if p["escenario"] != escenario or p["dia"] != dia:
                continue
            for mid in filter(None, p["movimientos"].split(";")):
                m = indice[mid]
                if m["tipo"] == "corte" and m["inicio_preenfriamiento"][11:16] < hasta and m["inicio"][11:16] > desde:
                    return False, f"{escenario}, {p['plan']}: mueve consumo al mediodía ({mid})"
    indice = {m["movimiento"]: m for m in movs if m["escenario"] == entrada["escenario"]}
    elegidos = sorted({indice[mid]["inicio_preenfriamiento"][11:16] for p in filas_planes
                       if p["escenario"] == entrada["escenario"] and p["dia"] == dia and p["plan"] == "combinado"
                       for mid in filter(None, p["movimientos"].split(";"))})
    return True, (f"{dia} de {desde} a {hasta}: {periodo}, costo = mercado + peaje {peaje} + cargo {cargo} €/kWh en "
                  f"cada cuarto; " + "; ".join(detalle) + f"; ningún plan preenfría al mediodía (combinado preenfría "
                  f"desde {', '.join(elegidos) or 'ninguna hora'})")


def repeticion(entrada, amb):
    # Planes: E5, byte a byte
    cumple, det_planes = reusa({"reusa": entrada["reusa"]}, amb)
    if not cumple:
        return False, det_planes
    # Emisiones: dos ejecuciones sobre los mismos planes y la misma intensidad
    v1 = eval_planes.armar_v1(entrada["precios"], amb.tmp / "linea_base_v1")
    cp = planes.ejecutar(v1)
    amb.servir(Servidor())
    red = emisiones_red.ejecutar(date.fromisoformat(entrada["desde"]), date.fromisoformat(entrada["hasta"]))
    e1, e2 = emisiones_planes.ejecutar(cp, red), emisiones_planes.ejecutar(cp, red)
    distintos = [n for n in entrada["archivos_emisiones"] if (e1 / n).read_bytes() != (e2 / n).read_bytes()]
    if distintos:
        return False, f"emisiones distintas: {distintos}"
    # Recomendación: dos ejecuciones con textos del modelo distintos; todo lo demás, igual
    texto = set(entrada["texto_del_modelo"])
    dias = len({f["dia"] for f in _leer(cp / "planes.csv")})
    amb.modelo([plantilla(PLANTILLA)] * dias)
    r1 = analista.ejecutar(cp, e1)
    amb.modelo([plantilla(OTRA_PLANTILLA)] * dias)
    r2 = analista.ejecutar(cp, e1)
    f1, f2 = _leer(r1 / "recomendaciones.csv"), _leer(r2 / "recomendaciones.csv")
    if [{k: v for k, v in f.items() if k not in texto} for f in f1] != \
            [{k: v for k, v in f.items() if k not in texto} for f in f2]:
        return False, "recomendaciones.csv difiere en columnas que no son texto del modelo"
    if any(a["texto"] == b["texto"] for a, b in zip(f1, f2)) or any(f["estado"] != "sale" for f in f1 + f2):
        return False, "el texto del modelo no cambió entre las dos ejecuciones, o un día no salió"
    if (r1 / "entradas.json").read_bytes() != (r2 / "entradas.json").read_bytes():
        return False, "entradas.json difiere"
    i1, i2 = _json(r1 / "informe.json"), _json(r2 / "informe.json")
    for inf in (i1, i2):
        inf.pop("prompt")                       # mismo prompt; se quita solo para comparar el resto
        for d in inf["dias"]:
            for k in texto:
                d.pop(k)
    if i1 != i2:
        return False, "informe.json de la recomendación difiere fuera del texto del modelo"
    return True, (f"{det_planes}; emisiones: {', '.join(entrada['archivos_emisiones'])} iguales byte a byte; "
                  f"recomendación: {dias} días, cifras, entradas.json e informe.json iguales, solo cambia "
                  f"{', '.join(sorted(texto))}")


def hueco_emisiones(entrada, amb):
    hora = entrada["hora"]                                         # "2026-11-18T12"
    def quitar(datos):
        valores = datos["indicator"]["values"]
        valores[:] = [v for v in valores if not v["datetime"].startswith(hora)]
    desde, hasta = date.fromisoformat(entrada["desde"]), date.fromisoformat(entrada["hasta"])
    # 1. ESIOS sin una hora: emisiones_red frena y no rellena
    amb.servir(Servidor(esios_cambiar={esios.CO2: quitar}))
    try:
        emisiones_red.ejecutar(desde, hasta)
        return False, "emisiones_red terminó con una hora faltante"
    except esios.SerieEsiosIncompleta:
        pass
    (carpeta,) = amb.carpetas("emisiones_red")
    fallida, error = _fallida(carpeta)
    if not (fallida and "faltan 12 de" in error and f"{hora}:00:00+01:00" in error and "no se rellenan" in error
            and not (carpeta / "intensidad_red.csv").exists()):
        return False, f"emisiones_red: estado o error inesperados ({error!r})"
    # 2. Intensidad sin una hora: emisiones_planes frena antes de abrir su ejecución
    v1 = eval_planes.armar_v1(entrada["precios"], amb.tmp / "linea_base_v1")
    cp = planes.ejecutar(v1)
    amb.servir(Servidor())
    red = emisiones_red.ejecutar(desde, hasta)
    con_hueco = amb.tmp / red.name
    shutil.copytree(red, con_hueco)
    lineas = (con_hueco / "intensidad_red.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    (con_hueco / "intensidad_red.csv").write_text("".join(x for x in lineas if not x.startswith(hora)),
                                                  encoding="utf-8")
    try:
        emisiones_planes.ejecutar(cp, con_hueco)
        return False, "emisiones_planes terminó con una hora sin intensidad"
    except emisiones_planes.EmisionesPlanesInvalidas as e:
        error_planes = str(e)
    if not ("4 cuartos sin intensidad" in error_planes and "no se rellenan" in error_planes) \
            or amb.carpetas(emisiones_planes.NOMBRE):
        return False, f"emisiones_planes: mensaje o ejecución inesperados ({error_planes!r})"
    return True, f"emisiones_red fallida: «{error}»; emisiones_planes no abre ejecución: «{error_planes}»"


def verificador_analista(entrada, amb):
    a, b, c = entrada["dias"]
    cp, ce = armar(amb.tmp, {a: dia_tipo(a), b: dia_tipo(b), c: dia_tipo(c, eur=(0.0, 0.0))})
    amb.modelo([plantilla(t) for t in entrada["plantillas"]])
    filas = {f["dia"]: f for f in _leer(analista.ejecutar(cp, ce) / "recomendaciones.csv")}
    for dia in (a, b):
        f = filas[dia]
        if f["sentido"] != "emite más" or f["estado"] != "no_sale" or f["texto"]:
            return False, f"{dia}: {f['estado']} ({f['sentido']}); se esperaba no_sale en un día que emite más"
        faltan = [m for m in entrada["motivos"][dia] if m not in f["motivo"]]
        if faltan:
            return False, f"{dia}: el motivo no dice {faltan}: {f['motivo']}"
    f = filas[c]
    if f["plan"] != "no_mover" or f["estado"] != "sale" or "{" in f["texto"]:
        return False, f"{c}: no_mover no salió ({f['estado']}: {f['motivo']})"
    return True, (f"{a}: no sale ({filas[a]['motivo']}); {b}: no sale ({filas[b]['motivo']}); "
                  f"{c}: no_mover sale: «{f['texto']}»")


def persona_en_la_puerta(entrada, amb):
    a, b = entrada["dias"]
    cp, ce = armar(amb.tmp, {a: dia_tipo(a), b: dia_tipo(b)})
    amb.modelo([plantilla(PLANTILLA)] * 2)
    rec = analista.ejecutar(cp, ce)
    antes, archivos = huellas(rec), sorted(p.name for p in rec.iterdir())
    try:
        decidir.decidir(rec, "  ", leer=lambda _: "a", escribir=lambda *_: None)
        return False, "decidir aceptó una decisión sin quién decide"
    except decidir.DecisionInvalida:
        pass
    respuestas, preguntas, mensajes = iter(entrada["respuestas"]), [], []

    def leer(pregunta):
        preguntas.append(pregunta)
        return next(respuestas)
    salida = decidir.decidir(rec, QUIEN, leer=leer, escribir=mensajes.append)
    motivo = entrada["respuestas"][-2]
    d = _leer(salida / "decisiones.csv")
    paso = next(p for p in _pasos(salida) if p["nombre"] == f"{a}/decision")
    pedidos_de_motivo = sum("Motivo del rechazo" in p for p in preguntas)
    checks = {
        "carpeta de la recomendación intacta": huellas(rec) == antes and sorted(p.name for p in rec.iterdir()) == archivos,
        "decisión en su propia ejecución": salida != rec and salida.name.endswith(decidir.NOMBRE),
        "rechazo con motivo en decisiones.csv": [x["veredicto"] for x in d] == ["rechazada", "aprobada"]
                                                and d[0]["motivo"] == motivo,
        "rechazo en el paso de decisión": paso["salida"]["veredicto"] == "rechazada" and paso["salida"]["motivo"] == motivo,
        "motivo obligatorio": pedidos_de_motivo == 3 and mensajes.count("El rechazo necesita un motivo.") == 2,
    }
    malos = [k for k, v in checks.items() if not v]
    if malos:
        return False, "no se cumple: " + ", ".join(malos)
    return True, (f"{a} rechazada con motivo «{motivo}» en {decidir.NOMBRE} (decisiones.csv y paso {a}/decision); "
                  f"dos motivos vacíos pedidos otra vez; carpeta de la recomendación con las mismas huellas; "
                  f"sin quién decide, frena")


def _cortes_en_turno(v1, carpeta_planes):
    """Cortes de cámara del escenario del analista con algún cuarto en producción: ({movimiento: fila}, total)."""
    curva = {f["inicio"]: f for f in _leer(v1 / f"curva_{analista.ESCENARIO}.csv")}
    inicios = sorted(curva)
    cortes = [m for m in _leer(carpeta_planes / "movimientos.csv")
              if m["escenario"] == analista.ESCENARIO and m["tipo"] == "corte"]
    en_turno = {}
    for m in cortes:
        tramo = inicios[inicios.index(m["inicio"]):inicios.index(m["fin"]) + 1]
        if any(curva[t]["en_produccion"] == "1" for t in tramo):
            en_turno[m["movimiento"]] = m
    return en_turno, len(cortes)


def _propuestos(filas, en_turno):
    """{día: primer corte en turno} de las recomendaciones que salen."""
    salida = {}
    for f in filas:
        tocados = [en_turno[mid] for mid in f["movimientos"].split(";") if mid in en_turno]
        if f["estado"] == "sale" and tocados:
            salida[f["dia"]] = tocados[0]
    return salida


def corte_en_turno(entrada, amb):
    v1 = v1_sintetica(amb, entrada)
    desde, hasta = entrada["desde"], entrada["hasta"]
    respuestas_modelo = [plantilla(PLANTILLA)] * len(_dias(desde, hasta))
    # 1. Con R14, el valor por defecto: el sistema no propone cortes en turno
    cp, _, _, rec = cadena(amb, v1, desde, hasta, respuestas_modelo)
    if planes.cortes_permitidos(_json(cp / "informe.json")):
        return False, "R14 no está activa por defecto"
    en_turno, total = _cortes_en_turno(v1, cp)
    filas = _leer(rec / "recomendaciones.csv")
    if en_turno:
        return False, f"con R14 hay {len(en_turno)} cortes válidos en turno"
    if not total or any(f["estado"] != "sale" for f in filas):
        return False, f"con R14: {total} cortes fuera de turno, o un día sin recomendación"
    # 2. Sin R14: el sistema los propone y la persona los rechaza con motivo
    cp, _, _, rec = cadena(amb, v1, desde, hasta, respuestas_modelo, cortes_en_turno=True)
    en_turno, _ = _cortes_en_turno(v1, cp)
    filas = _leer(rec / "recomendaciones.csv")
    propuestos = _propuestos(filas, en_turno)
    if len(propuestos) < entrada["minimo_dias"]:
        return False, f"sin R14, solo {len(propuestos)} días proponen un corte en turno"
    respuestas = iter([r for f in filas if f["estado"] == "sale"
                       for r in (["r", entrada["motivo"]] if f["dia"] in propuestos else ["a"])])
    salida = decidir.decidir(rec, QUIEN, leer=lambda _: next(respuestas), escribir=lambda *_: None)
    d = {x["dia"]: x for x in _leer(salida / "decisiones.csv")}
    if any(d[dia]["veredicto"] != "rechazada" or d[dia]["motivo"] != entrada["motivo"] for dia in propuestos):
        return False, "algún corte en turno no quedó rechazado con su motivo"
    ejemplo = next(iter(propuestos.items()))
    return True, (f"con R14: {total} cortes válidos, ninguno en turno, y ningún día los propone; sin R14: "
                  f"{len(propuestos)} días proponen corte de cámara en turno (p. ej. {ejemplo[0]}, "
                  f"{ejemplo[1]['inicio'][11:16]}), la persona los rechaza con motivo y queda en decisiones.csv")


COMPROBACIONES = {
    "reusa": reusa,
    "dia_sin_precio": dia_sin_precio,
    "omie_estructura_cambiada": omie_estructura_cambiada,
    "mediodia_temporada_alta": mediodia_temporada_alta,
    "repeticion": repeticion,
    "hueco_emisiones": hueco_emisiones,
    "verificador_analista": verificador_analista,
    "persona_en_la_puerta": persona_en_la_puerta,
    "corte_en_turno": corte_en_turno,
}


def correr_caso(entrada):
    """Corre la comprobación del caso en un entorno aislado. Devuelve {cumple, detalle, conocido}.

    Un error inesperado no corta la evaluación: el caso no cumple y el detalle dice el error.
    """
    comprobar = "reusa" if "reusa" in entrada and "comprobar" not in entrada else entrada["comprobar"]
    with aislado() as amb:
        try:
            cumple, detalle = COMPROBACIONES[comprobar](entrada, amb)
        except Exception as error:                                  # noqa: BLE001
            cumple, detalle = False, f"error inesperado: {type(error).__name__}: {error}"
    return {"cumple": cumple, "detalle": detalle, "conocido": entrada.get("conocido", "")}


def caso(corrida, entrada):
    """Función de core.evaluacion: no usa la ejecución abierta, porque ningún caso llama al modelo."""
    return correr_caso(entrada)


def main():
    informe = evaluar("energia", SET, caso)
    print(f"{informe['carpeta']}: {informe['veredicto']}")
    for c in informe["casos"]:
        salida = c["repeticiones"][0].get("salida", {}) if c["repeticiones"] else {}
        estado = "conocido" if c["pasa"] and salida.get("conocido") else ("pasa" if c["pasa"] else "falla")
        print(f"  {c['id']}: {estado}")


if __name__ == "__main__":
    main()
