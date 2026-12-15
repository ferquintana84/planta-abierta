# Documentador de corridas: guarda en runs/ qué se hizo, con qué prompts y cuánto costó.
import hashlib
import itertools
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from core.prompts import Prompt

RAIZ = Path(__file__).resolve().parent.parent
# Carpeta de corridas: se calcula desde este archivo; las pruebas la redirigen
CARPETA = RAIZ / "runs"

# Solo minúsculas, números, guion y guion bajo: así nadie arma una ruta que salga de runs/
PATRON_NOMBRE = re.compile(r"[a-z0-9_-]+")
ESTADOS_PASO = ("hecho", "fallido")
CLAVES_TOKENS = ("entrada", "salida", "cache_lectura", "cache_escritura_5m", "cache_escritura_1h")
# Archivos extra de guardar(): nombre simple con extensión de texto, sin carpetas
PATRON_ARCHIVO = re.compile(r"[a-z0-9_-]+\.(json|md|txt|csv|svg)")
# Los escribe la propia Corrida: guardar() no los puede pisar
ARCHIVOS_RESERVADOS = ("run.json", "pasos.jsonl", "resumen.md")
# Segundos que se espera a git; si tarda más, la corrida sigue sin versión
GIT_TIEMPO_MAXIMO = 5


class NombreInvalido(ValueError):
    """linea o nombre con caracteres no permitidos."""


class CorridaNoAbierta(RuntimeError):
    """Se intentó registrar un paso fuera del with."""


def _ahora():
    # Hora local con zona horaria; las pruebas la reemplazan
    return datetime.now().astimezone()


def _json(dato, sangria=None):
    # Lo que no se puede pasar a JSON se guarda como texto, sin romper la corrida
    try:
        return json.dumps(dato, ensure_ascii=False, indent=sangria, default=str)
    except (TypeError, ValueError):
        return json.dumps(str(dato), ensure_ascii=False, indent=sangria)


def _apto_json(dato):
    # Devuelve una copia que seguro se puede pasar a JSON (lo que no, queda como texto)
    return json.loads(_json(dato))


def _sin_rutas(texto):
    # Saca rutas absolutas de la Mac de los mensajes de error
    return texto.replace(str(RAIZ), "<repo>").replace(str(Path.home()), "~")


def _duracion(segundos):
    minutos, segundos = divmod(int(segundos), 60)
    return f"{minutos} min {segundos} s" if minutos else f"{segundos} s"


def _usd(valor):
    return f"US$ {valor:.6f}".replace(".", ",")


def _celda(valor, largo=60):
    # Texto apto para una celda de tabla en markdown
    texto = valor if isinstance(valor, str) else _json(valor)
    texto = texto.replace("|", "\\|").replace("\n", " ")
    return texto if len(texto) <= largo else texto[: largo - 1] + "…"


def _git(*argumentos):
    # Comando de git de solo lectura en la raíz; --no-optional-locks: no toca .git ni su índice
    resultado = subprocess.run(
        ["git", "--no-optional-locks", *argumentos], cwd=RAIZ,
        capture_output=True, text=True, timeout=GIT_TIEMPO_MAXIMO, check=True,
    )
    return resultado.stdout


def _version_codigo():
    """Devuelve (version, aviso): commit y si hay cambios sin commitear, o None y el motivo."""
    try:
        commit = _git("rev-parse", "HEAD").strip()
        # Los archivos sin seguimiento (??) también cuentan como cambio
        cambios = _git("status", "--porcelain").strip() != ""
    except (OSError, subprocess.SubprocessError) as error:
        # Sin git, fuera de un repo, sin commits o colgado: la corrida sigue igual
        return None, f"version_codigo en null: git no respondió ({type(error).__name__})"
    return {"commit": commit, "cambios_sin_commitear": cambios}, None


def _huella(dato):
    # 8 caracteres de sha256 del JSON tal como queda en run.json, claves ordenadas y sin espacios
    texto = json.dumps(_apto_json(dato), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:8]


def _agregar_linea(ruta, texto):
    # Una sola escritura en modo append y forzada a disco: dos procesos no se pisan
    datos = (texto + "\n").encode("utf-8")
    descriptor = os.open(ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        if os.write(descriptor, datos) != len(datos):
            raise OSError(f"escritura incompleta en {ruta.name}")
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class Corrida:
    def __init__(self, linea, nombre, entrada=None, tope_usd=None):
        for campo, valor in (("linea", linea), ("nombre", nombre)):
            if not isinstance(valor, str) or not PATRON_NOMBRE.fullmatch(valor):
                raise NombreInvalido(
                    f"{campo} solo admite minúsculas, números, - y _: {valor!r}"
                )
        # bool es int en Python: se descarta a mano; NaN no pasa el > 0
        if tope_usd is not None and (isinstance(tope_usd, bool)
                                     or not isinstance(tope_usd, (int, float))
                                     or not tope_usd > 0):
            raise ValueError(f"tope_usd debe ser un número mayor que 0, o None: {tope_usd!r}")
        self.linea = linea
        self.nombre = nombre
        self.entrada = entrada
        self.tope_usd = tope_usd
        self.carpeta = None
        self._pasos = []
        self._decision = None
        self._inicio = None
        self._abierta = False
        self._version = None
        self._huella_entrada = None
        self._avisos = []

    @property
    def costo(self):
        """Costo en USD de los pasos de modelo registrados hasta ahora. Solo lectura."""
        return self._totales()[1]

    # --- with ---

    def __enter__(self):
        self._inicio = _ahora()
        self._version, aviso = _version_codigo()
        if aviso:
            self._avisos.append(aviso)
        self._huella_entrada = _huella(self.entrada)
        self.carpeta = self._crear_carpeta()
        (self.carpeta / "pasos.jsonl").touch()
        self._abierta = True
        self._escribir_run("en curso")
        return self

    def __exit__(self, tipo, error, traza):
        self._abierta = False
        fin = _ahora()
        estado = "fallida" if tipo else "terminada"
        texto_error = _sin_rutas(f"{tipo.__name__}: {error}") if tipo else None
        self._escribir_run(estado, fin, texto_error)
        self._escribir_resumen(estado, fin, texto_error)
        try:
            self._agregar_al_indice(estado, fin)
        except OSError as falla:
            # El índice es un atajo: si falla, se avisa en run.json y la corrida cierra igual
            self._avisos.append(_sin_rutas(f"No se pudo agregar al índice: {falla}"))
            self._escribir_run(estado, fin, texto_error)
        return False  # si hubo excepción, sigue subiendo

    # --- contrato ---

    def registrar(self, paso, estado, salida, entrada=None):
        """Registra un paso de código (sin modelo, sin tokens ni costo)."""
        self._agregar_paso({
            "nombre": paso, "tipo": "codigo", "estado": estado,
            "entrada": entrada, "salida": salida,
        })

    def decision(self, texto):
        """Guarda la decisión final de la corrida."""
        self._decision = texto

    def guardar(self, archivo, texto):
        """Guarda un archivo extra en la carpeta de la corrida, con escritura atómica."""
        if not self._abierta:
            raise CorridaNoAbierta("guardar() se usa dentro del with de la Corrida.")
        if (not isinstance(archivo, str) or not PATRON_ARCHIVO.fullmatch(archivo)
                or archivo in ARCHIVOS_RESERVADOS):
            raise NombreInvalido(
                "archivo: minúsculas, números, - y _, con extensión .json, .md, .txt, .csv o .svg, "
                f"y distinto de run.json, pasos.jsonl y resumen.md: {archivo!r}"
            )
        if not isinstance(texto, str):
            raise TypeError(f"texto tiene que ser str: {type(texto).__name__}")
        self._escribir(archivo, texto)

    # --- uso interno de core.llm (no es parte del contrato) ---

    def _registrar_modelo(self, paso, *, modelo, sistema, salida, costo,
                          estado="hecho", tokens_entrada=0, tokens_salida=0,
                          cache_lectura=0, cache_escritura_5m=0, cache_escritura_1h=0,
                          esfuerzo=None, stop_reason=None, error=None):
        """Registra un paso de modelo. Lo llama core.llm; energia no lo usa."""
        if isinstance(sistema, Prompt):
            prompt = {"ruta": sistema.ruta, "version": sistema.version}
        elif sistema is None:
            prompt = None
        else:
            prompt = "texto suelto"  # se registra sin versión, y sin su texto
        self._agregar_paso({
            "nombre": paso, "tipo": "modelo", "estado": estado,
            "modelo": modelo, "prompt": prompt, "esfuerzo": esfuerzo,
            "stop_reason": stop_reason,
            "tokens": {
                "entrada": tokens_entrada, "salida": tokens_salida,
                "cache_lectura": cache_lectura,
                "cache_escritura_5m": cache_escritura_5m,
                "cache_escritura_1h": cache_escritura_1h,
            },
            "costo": costo, "salida": salida,
            "error": error,  # motivo si el paso no llegó a la API (por ejemplo, tope alcanzado)
        })

    # --- escritura ---

    def _crear_carpeta(self):
        base = CARPETA / self.linea
        base.mkdir(parents=True, exist_ok=True)
        sello = self._inicio.strftime("%Y-%m-%d_%H-%M-%S")
        # mkdir sin exist_ok falla si ya existe: así dos corridas del mismo segundo no se pisan
        for n in itertools.count(1):
            sufijo = "" if n == 1 else f"-{n}"
            carpeta = base / f"{sello}{sufijo}_{self.nombre}"
            try:
                carpeta.mkdir()
                return carpeta
            except FileExistsError:
                continue

    def _agregar_paso(self, paso):
        if not self._abierta:
            raise CorridaNoAbierta("Los pasos se registran dentro del with de la Corrida.")
        if paso["estado"] not in ESTADOS_PASO:
            raise ValueError(f"estado debe ser 'hecho' o 'fallido': {paso['estado']!r}")
        # Salida y entrada se convierten por separado: si una falla, el resto del paso queda intacto
        for clave in ("salida", "entrada"):
            if clave in paso:
                paso[clave] = _apto_json(paso[clave])
        paso = {"numero": len(self._pasos) + 1, **paso,
                "fin": _ahora().isoformat(timespec="seconds")}
        linea = _json(paso)
        # Se agrega y se fuerza a disco ya: una caída deja guardado lo hecho
        _agregar_linea(self.carpeta / "pasos.jsonl", linea)
        # En memoria queda lo mismo que en disco
        self._pasos.append(json.loads(linea))

    def _escribir(self, nombre, texto):
        # Escritura atómica: o queda el archivo viejo entero o el nuevo entero
        destino = self.carpeta / nombre
        temporal = destino.with_name(destino.name + ".tmp")
        temporal.write_text(texto, encoding="utf-8")
        os.replace(temporal, destino)

    def _agregar_al_indice(self, estado, fin):
        # Una línea por corrida cerrada en runs/<linea>/indice.jsonl
        registro = {
            "inicio": self._inicio.isoformat(timespec="seconds"),
            "nombre": self.nombre,
            "carpeta": f"runs/{self.linea}/{self.carpeta.name}",
            "estado": estado,
            "costo": self.costo,
            "duracion_s": round((fin - self._inicio).total_seconds(), 1),
            "pasos": len(self._pasos),
            "version_codigo": self._version,
            "huella_entrada": self._huella_entrada,
        }
        _agregar_linea(CARPETA / self.linea / "indice.jsonl", _json(registro))

    def _totales(self):
        tokens = dict.fromkeys(CLAVES_TOKENS, 0)
        costo, modelos, prompts = 0.0, [], {}
        for paso in self._pasos:
            if paso["tipo"] != "modelo":
                continue
            for clave in CLAVES_TOKENS:
                tokens[clave] += paso["tokens"][clave]
            costo += paso["costo"]
            if paso["modelo"] not in modelos:
                modelos.append(paso["modelo"])
            if isinstance(paso["prompt"], dict):
                # Cada ruta guarda sus versiones distintas, en orden de aparición
                versiones = prompts.setdefault(paso["prompt"]["ruta"], [])
                if paso["prompt"]["version"] not in versiones:
                    versiones.append(paso["prompt"]["version"])
        return tokens, costo, modelos, prompts

    def _escribir_run(self, estado, fin=None, error=None):
        tokens, costo, modelos, prompts = self._totales()
        datos = {
            "linea": self.linea,
            "nombre": self.nombre,
            # Relativa a la raíz del repo, nunca absoluta
            "carpeta": f"runs/{self.linea}/{self.carpeta.name}",
            "version_codigo": self._version,
            "inicio": self._inicio.isoformat(timespec="seconds"),
            "fin": fin.isoformat(timespec="seconds") if fin else None,
            "estado": estado,
            "entrada": _apto_json(self.entrada),
            "huella_entrada": self._huella_entrada,
            "tope_usd": self.tope_usd,
            "prompts": prompts,
            "modelos": modelos,
            "tokens": tokens,
            "costo_total": costo,
            "pasos": len(self._pasos),
            "decision": self._decision,
            "error": error,
            "avisos": self._avisos,
        }
        self._escribir("run.json", _json(datos, sangria=2) + "\n")

    def _escribir_resumen(self, estado, fin, error):
        _, costo, _, prompts = self._totales()
        lista_prompts = ", ".join(
            f"{ruta} ({', '.join(versiones)})" for ruta, versiones in prompts.items()
        ) or "ninguno"
        renglones = [
            f"# Ejecución {self.linea} / {self.nombre}",
            "",
            f"- Estado: {estado}",
            f"- Inicio: {self._inicio:%Y-%m-%d %H:%M:%S}",
            f"- Duración: {_duracion((fin - self._inicio).total_seconds())}",
            f"- Costo: {_usd(costo)}",
        ]
        if self.tope_usd is not None:
            renglones.append(f"- Tope: {_usd(self.tope_usd)}")
        if self._version:
            sucio = " (con cambios sin commitear)" if self._version["cambios_sin_commitear"] else ""
            renglones.append(f"- Código: {self._version['commit'][:8]}{sucio}")
        renglones += [
            f"- Decisión: {self._decision or 'sin decisión'}",
            f"- Prompts: {lista_prompts}",
        ]
        if error:
            renglones.append(f"- Error: {error}")
        for aviso in self._avisos:
            renglones.append(f"- Aviso: {aviso}")
        # Pasos frenados por el tope: se listan aparte para que no queden escondidos en la tabla
        for p in self._pasos:
            if p["tipo"] == "modelo" and p.get("error"):
                renglones.append(f"- Paso {p['numero']} ({p['nombre']}): {p['error']}")
        renglones += [
            "",
            "| # | Paso | Tipo | Estado | Modelo | Prompt | Tokens ent/sal | Costo | Salida |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for p in self._pasos:
            if p["tipo"] == "modelo":
                prompt = p["prompt"]
                if isinstance(prompt, dict):
                    prompt = f"{prompt['ruta']} ({prompt['version']})"
                datos = (p["modelo"], prompt or "-",
                         f"{p['tokens']['entrada']}/{p['tokens']['salida']}", _usd(p["costo"]))
            else:
                datos = ("-", "-", "-", "-")
            renglones.append(
                f"| {p['numero']} | {_celda(p['nombre'])} | {p['tipo']} | {p['estado']} | "
                + " | ".join(_celda(d) for d in datos)
                + f" | {_celda(p['salida'])} |"
            )
        self._escribir("resumen.md", "\n".join(renglones) + "\n")
