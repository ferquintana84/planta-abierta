# Datos sintéticos con la forma de las fuentes reales, para las pruebas y para la evaluación de la fase 1.
# Ninguna serie real: OMIE, ESIOS y REData se generan acá con la forma que documentan docs/energia/omie.md y
# docs/energia/emisiones.md. Lo usan tests/energia/ y energia/eval_fase_1.py; nada de esto entra en una
# ejecución real.
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
from anthropic.types import Message

from energia import emisiones_planes, esios, omie, planes, redata
from energia.indicadores import huellas, relativa, tabla_csv

MADRID = esios.MADRID
D16 = date(2026, 11, 16)
TOKEN = "token-sintetico-de-prueba-7f3a"
NOTA = "intensidad media en tiempo real de ESIOS (Red Eléctrica); nota sintética de prueba"


# --- OMIE --------------------------------------------------------------------

def _precio_omie(valor):
    """Como en los ficheros de OMIE: punto decimal, enteros sin decimales y negativos con signo."""
    texto = f"{valor:.2f}".rstrip("0").rstrip(".")
    return "0" if texto == "-0" else texto


def marginalpdbc(dia, precio):
    """Bytes de un marginalpdbc sintético del día: precio(inicio local) → €/MWh, igual en España y Portugal."""
    base = omie._medianoche_utc(dia)
    lineas = ["MARGINALPDBC;"]
    for n in range(1, omie.periodos_esperados(dia) + 1):
        inicio = (base + timedelta(minutes=omie.MINUTOS * (n - 1))).astimezone(omie.MADRID)
        p = _precio_omie(precio(inicio))
        lineas.append(f"{dia:%Y;%m;%d};{n};{p};{p};")
    lineas.append("*")
    return ("\r\n".join(lineas) + "\r\n").encode("ascii")


def listado_omie(dias):
    """Página del listado con un enlace por día, versión 1."""
    filas = "".join(f'<tr><td><a href="/es/file-download?parents=marginalpdbc&amp;filename='
                    f'{omie.nombre_fichero(d, 1)}">{omie.nombre_fichero(d, 1)}</a></td></tr>' for d in dias)
    return f"<html><body><table>{filas}</table></body></html>"


class ServidorOmie:
    """Transporte falso para core.descarga: sirve el listado y los marginalpdbc sintéticos de unos días.

    faltan: días que no figuran en el listado (y que dan 404, como en omie.es).
    cambiar: {día: función(bytes) → bytes}, para servir un fichero con la estructura cambiada.
    """

    def __init__(self, dias, precio, faltan=(), cambiar=None):
        self.dias, self.precio = list(dias), precio
        self.faltan, self.cambiar = set(faltan), cambiar or {}
        self.pedidos = []

    def __call__(self, pedido):
        url = urlsplit(str(pedido.url))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.pedidos.append((url.path, q))
        if url.path.endswith("file-access-list"):
            return httpx2.Response(200, text=listado_omie([d for d in self.dias if d not in self.faltan]))
        if url.path.endswith("file-download"):
            dia = datetime.strptime(q["filename"].split("_")[1][:8], "%Y%m%d").date()
            if dia in self.faltan or dia not in self.dias:
                return httpx2.Response(404, text="<html>No encontrado</html>")
            contenido = marginalpdbc(dia, self.precio)
            if dia in self.cambiar:
                contenido = self.cambiar[dia](contenido)
            return httpx2.Response(200, content=contenido)
        return httpx2.Response(404)


# --- ESIOS y REData ----------------------------------------------------------

def intensidad_variable(t):
    hora = t.astimezone(MADRID).hour
    return 0.03 + 0.04 * abs(12 - hora) / 12          # menor al mediodía, mayor de noche


def esios_json(indicador, desde, hasta, valor=None, cambiar=None):
    nombre, magnitud = esios.INDICADORES[indicador]
    if valor is None:
        valor = {esios.CO2: intensidad_variable, esios.RENOVABLE: lambda t: 20000.0 + t.hour * 100,
                 esios.NO_RENOVABLE: lambda t: 9000.0, esios.CARBON: lambda t: 0.0}[indicador]
    valores = [{"value": valor(t), "datetime": t.astimezone(MADRID).isoformat(timespec="milliseconds"),
                "datetime_utc": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "tz_time": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "geo_id": 8741, "geo_name": "Península"} for t in esios.instantes(desde, hasta)]
    datos = {"indicator": {"name": nombre, "short_name": "x", "id": indicador, "composited": True,
                           "step_type": "linear", "disaggregated": False,
                           "magnitud": [{"name": magnitud, "id": 1}], "tiempo": [{"name": "Cinco minutos", "id": 219}],
                           "geos": [{"geo_id": 8741, "geo_name": "Península"}], "values": valores}}
    if cambiar:
        cambiar(datos)
    return json.dumps(datos, ensure_ascii=False).encode("utf-8")


def _dias(desde, hasta):
    return [desde + timedelta(days=k) for k in range((hasta - desde).days + 1)]


def _medianoche(d):
    return datetime(d.year, d.month, d.day, tzinfo=MADRID).isoformat(timespec="milliseconds")


def redata_json(clave, desde, hasta, carbon_gen=None, cambiar=None):
    """Emisiones o generación diarias que cierran entre sí: total = suma, factor × generación = total."""
    series = {}
    for k, d in enumerate(_dias(desde, hasta)):
        gen = 700000.0 + 1000 * (d - D16).days
        cc, cog = 20000.0 + 100 * (d - D16).days, 8000.0
        total = cc + cog
        if clave == "emisiones":
            for t, v in (("Ciclo combinado", cc), ("Cogeneración", cog), (redata.TOTAL_T, total),
                         (redata.FACTOR, total / gen)):
                series.setdefault(t, []).append((d, v))
        else:
            series.setdefault("Ciclo combinado", []).append((d, 54000.0))
            if carbon_gen and d in carbon_gen:
                series.setdefault(redata.CARBON, []).append((d, carbon_gen[d]))
            series.setdefault(redata.GEN_TOTAL, []).append((d, gen))
    datos = {"data": {"type": "x", "id": "gen", "attributes": {"title": "x", "last-update": "2026-12-04T10:17:45.000+01:00"}},
             "included": [{"type": t, "id": str(i), "attributes": {"title": t, "composite": False, "values": [
                 {"value": v, "percentage": 1, "datetime": _medianoche(d)} for d, v in vals]}}
                 for i, (t, vals) in enumerate(series.items())]}
    if cambiar:
        cambiar(datos)
    return json.dumps(datos, ensure_ascii=False).encode("utf-8")


class Servidor:
    """Transporte falso para core.descarga: sirve ESIOS y REData sintéticos y anota cada pedido."""

    def __init__(self, esios_cambiar=None, carbon_gen=None, valor_co2=None):
        self.pedidos = []
        self.esios_cambiar = esios_cambiar or {}
        self.carbon_gen = carbon_gen
        self.valor_co2 = valor_co2

    def __call__(self, pedido):
        url = urlsplit(str(pedido.url))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.pedidos.append((url.netloc, url.path, q, pedido.headers.get("x-api-key")))
        if url.netloc == "api.esios.ree.es":
            assert pedido.headers.get("x-api-key") == TOKEN
            ind = int(url.path.rsplit("/", 1)[1])
            desde = datetime.fromisoformat(q["start_date"]).date()
            hasta = datetime.fromisoformat(q["end_date"]).date()
            valor = self.valor_co2 if ind == esios.CO2 else None
            return httpx2.Response(200, content=esios_json(ind, desde, hasta, valor, self.esios_cambiar.get(ind)))
        if url.netloc == "apidatos.ree.es":
            assert "x-api-key" not in pedido.headers
            clave = "emisiones" if url.path.endswith(redata.EMISIONES) else "generacion"
            desde, hasta = date.fromisoformat(q["start_date"][:10]), date.fromisoformat(q["end_date"][:10])
            return httpx2.Response(200, content=redata_json(clave, desde, hasta, self.carbon_gen))
        return httpx2.Response(404)


# --- cliente simulado del modelo ---------------------------------------------

def respuesta(texto, entrada=1000, salida=200):
    return Message.model_validate({
        "id": "msg_falso", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": texto}], "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": entrada, "output_tokens": salida}})


def plantilla(t):
    return respuesta(json.dumps({"plantilla": t}, ensure_ascii=False))


class ClienteFalso:
    """Imita client.messages.create: devuelve las respuestas en orden y guarda los pedidos."""

    def __init__(self, respuestas):
        self.respuestas, self.pedidos = list(respuestas), []
        self.messages = self

    def create(self, **pedido):
        self.pedidos.append(pedido)
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


# --- ejecuciones de origen del analista, sintéticas --------------------------

def _mov(dia, equipo, hora="06:45", pre="05:30"):
    return f"{equipo}@{dia}T{hora}:00+01:00/1.00h", {
        "escenario": "lunes_a_viernes", "dia": dia, "equipo": equipo,
        "movimiento": f"{equipo}@{dia}T{hora}:00+01:00/1.00h", "tipo": "corte",
        "inicio_preenfriamiento": f"{dia}T{pre}:00+01:00", "inicio": f"{dia}T{hora}:00+01:00",
        "fin": f"{dia}T07:30:00+01:00", "duracion_h": "1.000000"}


def dia_tipo(dia, eur=(0.508170, 0.635213), kg=(-0.118300, -0.147874)):
    """Un día con dos cámaras: no_mover, dos solo_ y combinado (si las dos ahorran)."""
    ids, movs, filas = [], [], [("no_mover", [], 0.0, 0.0)]
    for equipo, e, k in zip(("camara_recepcion_carne", "camara_frescos"), eur, kg):
        i, m = _mov(dia, equipo)
        movs.append(m)
        if e > 0:
            ids.append((i, e, k))
            filas.append((f"solo_{equipo}", [i], e, k))
    if ids:
        filas.append(("combinado", [i for i, _, _ in ids], sum(e for _, e, _ in ids), sum(k for _, _, k in ids)))
    return filas, movs


def armar(base, dias):
    """Carpetas planes_fase_1 y emisiones_planes_fase_1 sintéticas. dias: {dia: (filas, movimientos)}."""
    base = Path(base)
    cp, ce = base / "origen_planes", base / "origen_emisiones"
    cp.mkdir(parents=True)
    ce.mkdir(parents=True)
    fp, fe, fm = [], [], []
    for dia, (filas, movs) in dias.items():
        fm += movs
        for plan, ids, eur, kg in filas:
            fp.append({"escenario": "lunes_a_viernes", "dia": dia, "plan": plan, "movimientos": ";".join(ids),
                       "costo_v1_dia_eur": "599.621148", "ahorro_eur": f"{eur:.6f}" if eur else "0",
                       "ahorro_pct_dia": f"{eur / 599.621148 * 100:.6f}", "verificado": "true"})
            fe.append({"escenario": "lunes_a_viernes", "dia": dia, "plan": plan, "movimientos": ";".join(ids),
                       "kg_v1_dia": "286.423513", "ahorro_kg": f"{kg:.6f}" if kg else "0",
                       "sentido": emisiones_planes.sentido(kg), "texto": emisiones_planes.texto_ahorro(kg),
                       "nota_kg": NOTA})
    # Una fila del otro escenario, que el analista tiene que ignorar
    fp.append({**fp[0], "escenario": "lunes_a_sabado"})
    fe.append({**fe[0], "escenario": "lunes_a_sabado"})
    combinados = [f for f in fp if f["plan"] == "combinado" and f["escenario"] == "lunes_a_viernes"]
    eur_semana = sum(float(f["ahorro_eur"]) for f in combinados)
    kg_semana = sum(float(f["ahorro_kg"]) for f in fe if f["plan"] == "combinado" and f["escenario"] == "lunes_a_viernes")
    resumen = {"costo_semana_v1_eur": 5920.092625, "ahorro_eur": eur_semana, "umbral_pct": 2,
               "umbral_eur": 118.401853}
    (cp / "planes.csv").write_text(tabla_csv(fp), encoding="utf-8")
    (cp / "movimientos.csv").write_text(tabla_csv(fm) if fm else "escenario,movimiento\n", encoding="utf-8")
    (cp / "informe.json").write_text(json.dumps({
        "publicable": True, "planta": {"carpeta": "plantas/referencia"},
        "resumen": {"lunes_a_viernes": resumen, "lunes_a_sabado": resumen}}), encoding="utf-8")
    (cp / "run.json").write_text(json.dumps({"nombre": planes.NOMBRE, "estado": "terminada"}), encoding="utf-8")
    (ce / "emisiones_planes.csv").write_text(tabla_csv(fe), encoding="utf-8")
    res_e = {"ahorro_kg": kg_semana}
    (ce / "informe.json").write_text(json.dumps({
        "planes": {"carpeta": relativa(cp), "huellas": huellas(cp)}, "texto_kg": NOTA,
        "resumen": {"lunes_a_viernes": res_e, "lunes_a_sabado": res_e}}, ensure_ascii=False), encoding="utf-8")
    (ce / "run.json").write_text(json.dumps({"nombre": emisiones_planes.NOMBRE, "estado": "terminada"}),
                                 encoding="utf-8")
    return cp, ce
