# Evaluación de sets: corre cada caso N veces, compara contra lo esperado y escribe un informe.
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from core import documentador
from core.documentador import PATRON_NOMBRE, Corrida, NombreInvalido, _celda, _json, _usd
from core.llm import ErrorDeLlm, TopeDeCostoAlcanzado

RAIZ = Path(__file__).resolve().parent.parent
# Carpeta de sets: se calcula desde este archivo; las pruebas la redirigen
CARPETA = RAIZ / "evals"

POR_REPETICION = ("igual", "rango", "contiene")
# Claves propias de cada tipo, además de tipo, campo y umbral
CLAVES_TIPO = {
    "igual": ("esperado",),
    "rango": ("minimo", "maximo"),
    "contiene": ("esperado",),
    "variacion_maxima": ("variacion",),
    "mayoria_igual": ("esperado",),
}
CLAVES_SET = ("nombre", "repeticiones", "comparadores", "informativos", "casos")
CLAVES_CASO = ("id", "entrada", "esperado", "metadatos")
# Margen para restas y productos de decimales (1.1 - 1.0 no da 0.1 exacto)
MARGEN = 1e-9
_FALTA = object()  # marca de campo ausente, distinta de None


class ErrorDeEvaluacion(Exception):
    """Problema al evaluar un set."""


class SetInvalido(ErrorDeEvaluacion, ValueError):
    """El archivo del set no existe o no tiene el formato esperado."""


class SalidaInvalida(ErrorDeEvaluacion, TypeError):
    """La función del proyecto no devolvió un dict."""


@dataclass(frozen=True)
class Comparador:
    tipo: str
    campo: str
    umbral: float     # fracción de casos que tienen que pasar
    parametros: dict  # esperado, minimo y maximo, o variacion, según el tipo

    @property
    def id(self):
        return f"{self.tipo}({self.campo})"


@dataclass(frozen=True)
class Caso:
    id: str
    entrada: object
    esperado: dict
    metadatos: dict   # no se usan para decidir


@dataclass(frozen=True)
class SetDeEvaluacion:
    nombre: str
    linea: str
    ruta: str         # relativa a la raíz: evals/<linea>/<nombre>.json
    version: str      # primeros 8 caracteres del sha256 del archivo
    repeticiones: int
    comparadores: tuple
    informativos: tuple
    casos: tuple


# --- valores ---

def _valor(dato, campo):
    # Busca "a.b.c" en dicts anidados; devuelve _FALTA si algún tramo no está
    for parte in campo.split("."):
        if not isinstance(dato, dict) or parte not in dato:
            return _FALTA
        dato = dato[parte]
    return dato


def _es_numero(valor):
    # bool es int en Python: se descarta a mano
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _iguales(a, b):
    # True no es igual a 1: los bool se comparan solo con bool
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return a == b


def _corto(valor, largo=60):
    texto = "(falta)" if valor is _FALTA else _json(valor)
    return texto if len(texto) <= largo else texto[: largo - 1] + "…"


def _clave(valor):
    # Clave comparable para contar valores, aunque sean listas o dicts
    if valor is _FALTA:
        return "(falta)"
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)


def _sin_falta(valor):
    return None if valor is _FALTA else valor


# --- carga y validación ---

def cargar_set(linea, nombre_set):
    """Lee evals/<linea>/<nombre_set>.json, valida el formato y devuelve el set con su versión."""
    for etiqueta, valor in (("linea", linea), ("nombre_set", nombre_set)):
        if not isinstance(valor, str) or not PATRON_NOMBRE.fullmatch(valor):
            raise NombreInvalido(f"{etiqueta} solo admite minúsculas, números, - y _: {valor!r}")
    ruta = f"evals/{linea}/{nombre_set}.json"
    archivo = CARPETA / linea / f"{nombre_set}.json"
    if not archivo.is_file():
        raise SetInvalido(f"No existe el set: {ruta}")
    crudo = archivo.read_bytes()
    try:
        datos = json.loads(crudo.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise SetInvalido(f"{ruta}: no está en UTF-8") from error
    except json.JSONDecodeError as error:
        raise SetInvalido(
            f"{ruta}: no es JSON válido (renglón {error.lineno}, columna {error.colno})"
        ) from error
    # La versión sale de los bytes exactos, igual que en los prompts
    version = hashlib.sha256(crudo).hexdigest()[:8]
    return _validar(datos, linea, nombre_set, ruta, version)


def _claves(dato, obligatorias, permitidas, donde, falla):
    faltan = [c for c in obligatorias if c not in dato]
    sobran = sorted(c for c in dato if c not in permitidas)
    if faltan:
        raise falla(f"{donde}faltan claves: {', '.join(faltan)}")
    if sobran:
        raise falla(f"{donde}claves desconocidas: {', '.join(sobran)}")


def _validar(datos, linea, nombre_set, ruta, version):
    def falla(texto):
        return SetInvalido(f"{ruta}: {texto}")

    if not isinstance(datos, dict):
        raise falla("tiene que ser un objeto JSON")
    _claves(datos, CLAVES_SET, CLAVES_SET, "", falla)
    if datos["nombre"] != nombre_set:
        raise falla(f"nombre {datos['nombre']!r} no coincide con el archivo ({nombre_set!r})")
    n = datos["repeticiones"]
    if not _es_numero(n) or not isinstance(n, int) or n < 1:
        raise falla(f"repeticiones tiene que ser un entero mayor o igual a 1: {n!r}")

    if not isinstance(datos["comparadores"], list) or not datos["comparadores"]:
        raise falla("comparadores tiene que ser una lista con al menos uno")
    comparadores = [_validar_comparador(c, i, falla)
                    for i, c in enumerate(datos["comparadores"], 1)]
    ids = [c.id for c in comparadores]
    repetidos = [i for i in dict.fromkeys(ids) if ids.count(i) > 1]
    if repetidos:
        raise falla(f"comparadores repetidos: {', '.join(repetidos)}")

    informativos = datos["informativos"]
    if not isinstance(informativos, list) or not all(isinstance(c, str) and c for c in informativos):
        raise falla("informativos tiene que ser una lista de nombres de campo")

    if not isinstance(datos["casos"], list) or not datos["casos"]:
        raise falla("casos tiene que ser una lista con al menos uno")
    casos, vistos = [], []
    for i, crudo in enumerate(datos["casos"], 1):
        caso = _validar_caso(crudo, i, comparadores, falla)
        if caso.id in vistos:
            raise falla(f"caso {i}: id repetido {caso.id!r}")
        vistos.append(caso.id)
        casos.append(caso)

    return SetDeEvaluacion(nombre_set, linea, ruta, version, n, tuple(comparadores),
                           tuple(informativos), tuple(casos))


def _validar_comparador(c, i, falla):
    if not isinstance(c, dict):
        raise falla(f"comparador {i}: tiene que ser un objeto")
    tipo = c.get("tipo")
    if tipo not in CLAVES_TIPO:
        raise falla(f"comparador {i}: tipo {tipo!r} desconocido; usá {', '.join(CLAVES_TIPO)}")
    donde = f"comparador {i} ({tipo}): "
    claves = ("tipo", "campo", "umbral", *CLAVES_TIPO[tipo])
    _claves(c, claves, claves, donde, falla)
    if not isinstance(c["campo"], str) or not c["campo"]:
        raise falla(f"{donde}campo tiene que ser un texto no vacío")
    umbral = c["umbral"]
    # NaN no pasa 0 < u: queda afuera solo
    if not _es_numero(umbral) or not 0 < umbral <= 1:
        raise falla(f"{donde}umbral es la fracción de casos que tienen que pasar, "
                    f"mayor que 0 y hasta 1: {umbral!r}")
    if tipo == "variacion_maxima":
        if not _es_numero(c["variacion"]) or not c["variacion"] >= 0:
            raise falla(f"{donde}variacion tiene que ser un número mayor o igual a 0: "
                        f"{c['variacion']!r}")
    else:
        for clave in CLAVES_TIPO[tipo]:
            if not isinstance(c[clave], str) or not c[clave]:
                raise falla(f"{donde}{clave} es el nombre de un campo de esperado: {c[clave]!r}")
    return Comparador(tipo, c["campo"], umbral, {k: c[k] for k in CLAVES_TIPO[tipo]})


def _validar_caso(caso, i, comparadores, falla):
    if not isinstance(caso, dict):
        raise falla(f"caso {i}: tiene que ser un objeto")
    _claves(caso, ("id", "entrada", "esperado"), CLAVES_CASO, f"caso {i}: ", falla)
    if not isinstance(caso["id"], str) or not caso["id"].strip():
        raise falla(f"caso {i}: id tiene que ser un texto no vacío")
    donde = f"caso {caso['id']!r}: "
    if not isinstance(caso["esperado"], dict):
        raise falla(f"{donde}esperado tiene que ser un objeto")
    metadatos = caso.get("metadatos", {})
    if not isinstance(metadatos, dict):
        raise falla(f"{donde}metadatos tiene que ser un objeto")
    # Todo lo que piden los comparadores tiene que estar en esperado
    for comp in comparadores:
        for clave in ("esperado", "minimo", "maximo"):
            if clave in comp.parametros and _valor(caso["esperado"], comp.parametros[clave]) is _FALTA:
                raise falla(f"{donde}falta {comp.parametros[clave]!r} en esperado (lo pide {comp.id})")
        if comp.tipo == "rango":
            minimo = _valor(caso["esperado"], comp.parametros["minimo"])
            maximo = _valor(caso["esperado"], comp.parametros["maximo"])
            if not (_es_numero(minimo) and _es_numero(maximo)) or not minimo <= maximo:
                raise falla(f"{donde}{comp.id} necesita mínimo y máximo numéricos, "
                            f"con mínimo <= máximo")
    return Caso(caso["id"], caso["entrada"], caso["esperado"], metadatos)


# --- comparadores: devuelven None si pasa, o el motivo si no ---

def _comparar_repeticion(comp, salida, esperado):
    obtenido = _valor(salida, comp.campo)
    if obtenido is _FALTA:
        return f"falta el campo {comp.campo}"
    if comp.tipo == "igual":
        meta = _valor(esperado, comp.parametros["esperado"])
        return None if _iguales(obtenido, meta) else f"{_corto(obtenido)} ≠ {_corto(meta)}"
    if comp.tipo == "rango":
        minimo = _valor(esperado, comp.parametros["minimo"])
        maximo = _valor(esperado, comp.parametros["maximo"])
        if not _es_numero(obtenido):
            return f"{_corto(obtenido)} no es un número"
        return None if minimo <= obtenido <= maximo else f"{obtenido} fuera de [{minimo}, {maximo}]"
    # contiene: subtexto en un texto, o elemento en una lista
    meta = _valor(esperado, comp.parametros["esperado"])
    if isinstance(obtenido, str):
        # El obtenido está bien: lo que falla es el esperado del set
        if not isinstance(meta, str):
            return f"el esperado tiene que ser texto para buscar en un texto; llegó {type(meta).__name__}"
        return None if meta in obtenido else f"no contiene {_corto(meta)}"
    if isinstance(obtenido, list):
        return None if any(_iguales(x, meta) for x in obtenido) else f"no contiene {_corto(meta)}"
    return f"contiene necesita texto o lista; llegó {type(obtenido).__name__}"


def _comparar_entre(comp, salidas, esperado):
    valores = [_valor(s, comp.campo) for s in salidas]
    if comp.tipo == "variacion_maxima":
        if not all(_es_numero(v) for v in valores):
            return f"{comp.campo} falta o no es número en alguna repetición"
        diferencia = max(valores) - min(valores)
        tolerancia = comp.parametros["variacion"]
        if diferencia <= tolerancia + MARGEN:
            return None
        return f"variación {diferencia:g} > {tolerancia:g}"
    # mayoria_igual: el más frecuente tiene que ser mayoría estricta e igual al esperado
    meta = _valor(esperado, comp.parametros["esperado"])
    claves = [_clave(v) for v in valores]
    clave, veces = Counter(claves).most_common(1)[0]
    if veces * 2 <= len(valores):
        return f"sin mayoría estricta ({veces} de {len(valores)})"
    mayoritario = valores[claves.index(clave)]
    if not _iguales(mayoritario, meta):
        return f"mayoría {_corto(mayoritario)} ({veces} de {len(valores)}) ≠ {_corto(meta)}"
    return None


# --- evaluación ---

def evaluar(linea, nombre_set, funcion, tope_usd=None):
    """Corre cada caso del set N veces con funcion(corrida, entrada) y devuelve el informe."""
    datos = cargar_set(linea, nombre_set)  # si el set es inválido, no se abre ninguna ejecución
    entrada = {"set": datos.nombre, "ruta": datos.ruta, "version": datos.version,
               "repeticiones": datos.repeticiones}
    with Corrida(linea, f"eval_{datos.nombre}", entrada, tope_usd=tope_usd) as corrida:
        resultados, corte = _correr(corrida, datos, funcion)
        informe = _armar_informe(corrida, datos, resultados, corte)
        informe["diferencia"] = _diferencia(linea, corrida.nombre, informe)
        corrida.guardar("informe.json", _json(informe, sangria=2) + "\n")
        corrida.guardar("informe.md", _informe_md(informe))
        corrida.decision(_decision(informe))
    return informe


def _correr(corrida, datos, funcion):
    """Devuelve ({caso_id: [repeticiones]}, motivo del corte o None)."""
    resultados = {}
    for caso in datos.casos:
        reps = resultados[caso.id] = []
        for n in range(1, datos.repeticiones + 1):
            paso = f"{caso.id}/rep_{n}"
            # Solo el id: la entrada completa está en el set, versionada por su huella
            referencia = {"caso": caso.id}
            try:
                salida = funcion(corrida, caso.entrada)
            except TopeDeCostoAlcanzado as error:
                texto = f"TopeDeCostoAlcanzado: {error}"
                corrida.registrar(paso, "fallido", salida=texto, entrada=referencia)
                # tope: marca que distingue el corte de un ErrorDeLlm común
                reps.append({"n": n, "estado": "fallido", "error": texto, "tope": True})
                return resultados, texto  # corta toda la evaluación
            except ErrorDeLlm as error:
                texto = f"{type(error).__name__}: {error}"
                corrida.registrar(paso, "fallido", salida=texto, entrada=referencia)
                reps.append({"n": n, "estado": "fallido", "error": texto})
                continue  # las demás repeticiones se corren igual
            if not isinstance(salida, dict):
                corrida.registrar(paso, "fallido", salida=salida, entrada=referencia)
                raise SalidaInvalida(f"{paso}: la función tiene que devolver un dict, "
                                     f"devolvió {type(salida).__name__}")
            corrida.registrar(paso, "hecho", salida=salida, entrada=referencia)
            reps.append({"n": n, "estado": "hecho", "salida": salida})
    return resultados, None


def _evaluar_caso(datos, caso, reps):
    if not reps:
        estado = "no corrido"
    elif len(reps) < datos.repeticiones or any(r.get("tope") for r in reps):
        # También si el tope cayó justo en la última repetición
        estado = "cortado"
    elif any(r["estado"] == "fallido" for r in reps):
        estado = "con repeticiones fallidas"
    else:
        estado = "completo"
    salidas = [r["salida"] for r in reps if r["estado"] == "hecho"]

    comparadores = {}
    for comp in datos.comparadores:
        if estado != "completo":
            # Un caso incompleto no pasa ningún comparador
            comparadores[comp.id] = {"pasa": False, "motivo": f"caso {estado}"}
            continue
        if comp.tipo in POR_REPETICION:
            fallas = [f"rep_{r['n']}: {m}" for r in reps
                      if (m := _comparar_repeticion(comp, r["salida"], caso.esperado))]
            motivo = "; ".join(fallas) or None
        else:
            motivo = _comparar_entre(comp, salidas, caso.esperado)
        comparadores[comp.id] = {"pasa": motivo is None, "motivo": motivo}

    # Informativos: esperado contra obtenido, sin decidir nada
    informativos = {
        campo: {"esperado": _sin_falta(_valor(caso.esperado, campo)),
                "obtenido": [_sin_falta(_valor(s, campo)) for s in salidas]}
        for campo in datos.informativos
    }
    return {"id": caso.id, "estado": estado,
            "pasa": all(c["pasa"] for c in comparadores.values()),
            "comparadores": comparadores, "informativos": informativos,
            "metadatos": caso.metadatos, "repeticiones": reps}


def _armar_informe(corrida, datos, resultados, corte):
    casos = [_evaluar_caso(datos, caso, resultados.get(caso.id, [])) for caso in datos.casos]
    total = len(casos)
    resumen = []
    for comp in datos.comparadores:
        pasaron = sum(1 for c in casos if c["comparadores"][comp.id]["pasa"])
        resumen.append({
            "id": comp.id, "tipo": comp.tipo, "campo": comp.campo,
            "pasaron": pasaron, "casos": total, "fraccion": round(pasaron / total, 4),
            "umbral": comp.umbral, "alcanza": pasaron >= comp.umbral * total - MARGEN,
        })
    fallidas = [{"caso": c["id"], "rep": r["n"], "error": r["error"]}
                for c in casos for r in c["repeticiones"] if r["estado"] == "fallido"]
    return {
        "set": {"nombre": datos.nombre, "linea": datos.linea, "ruta": datos.ruta,
                "version": datos.version, "repeticiones": datos.repeticiones},
        "carpeta": f"runs/{corrida.linea}/{corrida.carpeta.name}",
        "estado": "cortada por tope" if corte else "completa",
        "corte": corte,
        # Un set cortado nunca pasa, aunque lo contado alcance los umbrales
        "veredicto": "pasa" if not corte and all(r["alcanza"] for r in resumen) else "no pasa",
        "comparadores": resumen,
        "repeticiones_fallidas": fallidas,
        "casos": casos,
        "costo": corrida.costo,
        "tope_usd": corrida.tope_usd,
    }


# --- diferencia contra la ejecución anterior ---

def _informe_anterior(linea, nombre_corrida):
    # La última ejecución cerrada del mismo set que dejó informe.json, según el índice
    indice = documentador.CARPETA / linea / "indice.jsonl"
    if not indice.is_file():
        return None
    registros = []
    for renglon in indice.read_text(encoding="utf-8").splitlines():
        try:
            registro = json.loads(renglon)
        except json.JSONDecodeError:
            continue  # un renglón roto no frena la evaluación
        if isinstance(registro, dict) and registro.get("nombre") == nombre_corrida:
            registros.append(registro)
    for registro in reversed(registros):
        carpeta = Path(str(registro.get("carpeta", ""))).name
        if not PATRON_NOMBRE.fullmatch(carpeta):
            continue
        try:
            return json.loads((documentador.CARPETA / linea / carpeta / "informe.json")
                              .read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # ejecución fallida o sin informe: se busca la anterior
    return None


def _diferencia(linea, nombre_corrida, informe):
    anterior = _informe_anterior(linea, nombre_corrida)
    if anterior is None:
        return {"anterior": None}
    previos = {c["id"]: c.get("comparadores", {}) for c in anterior.get("casos", [])}
    empeoraron, mejoraron = [], []
    for caso in informe["casos"]:
        antes = previos.get(caso["id"])
        if antes is None:
            continue
        for comp_id, ahora in caso["comparadores"].items():
            if comp_id not in antes:
                continue
            cambio = {"caso": caso["id"], "comparador": comp_id}
            if antes[comp_id].get("pasa") and not ahora["pasa"]:
                empeoraron.append(cambio)
            elif not antes[comp_id].get("pasa") and ahora["pasa"]:
                mejoraron.append(cambio)
    actuales = [c["id"] for c in informe["casos"]]
    version_anterior = anterior.get("set", {}).get("version")
    return {
        "anterior": anterior.get("carpeta"),
        "veredicto_anterior": anterior.get("veredicto"),
        "version_anterior": version_anterior,
        "version_cambio": version_anterior != informe["set"]["version"],
        "empeoraron": empeoraron,
        "mejoraron": mejoraron,
        "casos_nuevos": [i for i in actuales if i not in previos],
        "casos_quitados": [i for i in previos if i not in actuales],
    }


# --- textos ---

def _decision(informe):
    s = informe["set"]
    alcanzan = sum(1 for c in informe["comparadores"] if c["alcanza"])
    texto = (f"Set {s['nombre']} versión {s['version']}: {informe['veredicto']} "
             f"({alcanzan} de {len(informe['comparadores'])} comparadores alcanzan su umbral)")
    return texto + ("; cortada por tope" if informe["corte"] else "")


def _diferencia_md(d, version):
    if d["anterior"] is None:
        return ["- Primera ejecución de este set: no hay con qué comparar."]
    r = [f"- Anterior: {d['anterior']} (veredicto: {d['veredicto_anterior']})"]
    if d["version_cambio"]:
        r.append(f"- **La versión del set cambió**: {d['version_anterior']} → {version}. "
                 "Se compara caso por caso, solo en lo que coincide.")
    r += [f"- Empeoró: {x['caso']} · {x['comparador']} (pasaba, ahora no)" for x in d["empeoraron"]]
    r += [f"- Mejoró: {x['caso']} · {x['comparador']} (no pasaba, ahora sí)" for x in d["mejoraron"]]
    if not d["empeoraron"] and not d["mejoraron"]:
        r.append("- Ningún comparador cambió de resultado.")
    if d["casos_nuevos"]:
        r.append(f"- Casos nuevos: {', '.join(d['casos_nuevos'])}")
    if d["casos_quitados"]:
        r.append(f"- Casos quitados: {', '.join(d['casos_quitados'])}")
    return r


def _informe_md(inf):
    s = inf["set"]
    tope = (f" de un tope de {_usd(inf['tope_usd'])}" if inf["tope_usd"] is not None
            else " (sin tope)")
    r = [f"# Evaluación {s['linea']} / {s['nombre']}", "",
         f"- Veredicto: **{inf['veredicto']}**",
         f"- Set: {s['ruta']} (versión {s['version']}), {len(inf['casos'])} casos, "
         f"{s['repeticiones']} repeticiones por caso",
         f"- Estado: {inf['estado']}",
         f"- Costo: {_usd(inf['costo'])}{tope}"]
    if inf["corte"]:
        r.append(f"- Corte: {inf['corte']}")

    r += ["", "## Comparadores", "",
          "| Comparador | Pasaron | Fracción | Umbral | Alcanza |", "|---|---|---|---|---|"]
    for c in inf["comparadores"]:
        r.append(f"| {c['id']} | {c['pasaron']} de {c['casos']} | {c['fraccion']:.0%} | "
                 f"{c['umbral']:.0%} | {'sí' if c['alcanza'] else 'no'} |")

    if inf["repeticiones_fallidas"]:
        r += ["", "## Repeticiones fallidas", ""]
        r += [f"- {f['caso']} / rep_{f['rep']}: {f['error']}" for f in inf["repeticiones_fallidas"]]

    r += ["", "## Diferencia contra la ejecución anterior", ""]
    r += _diferencia_md(inf["diferencia"], s["version"])

    ids = [c["id"] for c in inf["comparadores"]]
    r += ["", "## Casos", "", "| Caso | Estado | " + " | ".join(ids) + " |",
          "|---|---|" + "---|" * len(ids)]
    for caso in inf["casos"]:
        marcas = " | ".join("✓" if caso["comparadores"][i]["pasa"] else "✗" for i in ids)
        r.append(f"| {_celda(caso['id'])} | {caso['estado']} | {marcas} |")
    motivos = [f"- {caso['id']} · {i}: {m['motivo']}" for caso in inf["casos"]
               for i, m in caso["comparadores"].items() if not m["pasa"]]
    if motivos:
        r += ["", "### Por qué no pasaron", ""] + motivos

    filas = [(caso["id"], campo, v) for caso in inf["casos"]
             for campo, v in caso["informativos"].items()]
    if filas:
        r += ["", "## Campos informativos (no deciden)", "",
              "| Caso | Campo | Esperado | Obtenido |", "|---|---|---|---|"]
        r += [f"| {_celda(i)} | {_celda(campo)} | {_celda(v['esperado'])} | {_celda(v['obtenido'])} |"
              for i, campo, v in filas]
    return "\n".join(r) + "\n"
