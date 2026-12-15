# Pruebas de core.documentador, sin API y con carpetas temporales.
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone

import pytest

from core import documentador, gasto
from core.documentador import Corrida
from core.prompts import Prompt


@pytest.fixture
def runs(tmp_path, monkeypatch):
    """Apunta documentador.CARPETA a una carpeta temporal."""
    carpeta = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", carpeta)
    return carpeta


def leer_run(corrida):
    return json.loads((corrida.carpeta / "run.json").read_text(encoding="utf-8"))


def leer_pasos(corrida):
    texto = (corrida.carpeta / "pasos.jsonl").read_text(encoding="utf-8")
    return [json.loads(linea) for linea in texto.splitlines()]


def paso_modelo(corrida, paso, modelo, sistema, costo, entrada, salida_tokens, lectura=0):
    corrida._registrar_modelo(
        paso, modelo=modelo, sistema=sistema, salida={"ok": True}, costo=costo,
        tokens_entrada=entrada, tokens_salida=salida_tokens, cache_lectura=lectura,
        esfuerzo="low", stop_reason="end_turn",
    )


def test_estructura_de_la_carpeta(runs):
    with Corrida("kit", "matriz", {"caso": "panaderia"}) as c:
        pass
    assert c.carpeta.parent == runs / "kit"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_matriz", c.carpeta.name)
    assert sorted(p.name for p in c.carpeta.iterdir()) == ["pasos.jsonl", "resumen.md", "run.json"]
    run = leer_run(c)
    assert run["estado"] == "terminada"
    assert run["entrada"] == {"caso": "panaderia"}


def test_carpeta_es_relativa_a_la_raiz(runs):
    with Corrida("kit", "matriz", {}) as c:
        pass
    carpeta = leer_run(c)["carpeta"]
    assert carpeta == f"runs/kit/{c.carpeta.name}"
    assert not carpeta.startswith("/")
    assert str(runs) not in (c.carpeta / "run.json").read_text(encoding="utf-8")


def test_run_en_curso_mientras_esta_abierta(runs):
    with Corrida("kit", "matriz", {}) as c:
        assert leer_run(c)["estado"] == "en curso"
        assert leer_run(c)["fin"] is None


def test_pasos_en_disco_antes_de_cerrar(runs):
    with Corrida("kit", "matriz", {}) as c:
        c.registrar("validar", "hecho", salida={"procesos": 10})
        pasos = leer_pasos(c)
        assert len(pasos) == 1
        assert pasos[0]["numero"] == 1
        assert pasos[0]["tipo"] == "codigo"
        assert pasos[0]["salida"] == {"procesos": 10}
        assert pasos[0]["fin"]


def test_excepcion_deja_fallida_con_pasos_y_sube(runs):
    with pytest.raises(RuntimeError, match="se cayó"):
        with Corrida("kit", "matriz", {}) as c:
            c.registrar("validar", "hecho", salida=1)
            raise RuntimeError("se cayó")
    run = leer_run(c)
    assert run["estado"] == "fallida"
    assert "RuntimeError: se cayó" in run["error"]
    assert run["fin"] is not None
    assert len(leer_pasos(c)) == 1
    assert "fallida" in (c.carpeta / "resumen.md").read_text(encoding="utf-8")


def test_error_no_deja_rutas_absolutas(runs):
    with pytest.raises(FileNotFoundError):
        with Corrida("kit", "matriz", {}) as c:
            raise FileNotFoundError(f"no está {documentador.RAIZ}/prompts/kit/x.md")
    texto = (c.carpeta / "run.json").read_text(encoding="utf-8")
    assert str(documentador.RAIZ) not in texto
    assert "<repo>/prompts/kit/x.md" in texto


def test_totales_y_versiones_con_dos_pasos_de_modelo(runs):
    matriz = Prompt(ruta="kit/matriz.md", texto="x", version="aaaa1111")
    revision = Prompt(ruta="kit/revision.md", texto="y", version="bbbb2222")
    with Corrida("kit", "matriz", {}) as c:
        paso_modelo(c, "proponer", "claude-haiku-5-5", matriz, 0.001, 1000, 200, lectura=500)
        paso_modelo(c, "revisar", "claude-sonnet-5-5", revision, 0.02, 3000, 400)
        c._registrar_modelo("charla", modelo="claude-haiku-5-5", sistema="sé breve",
                            salida="hola", costo=0.0005, tokens_entrada=100, tokens_salida=10)
        c.registrar("validar", "hecho", salida=None)
        c.decision("Matriz propuesta")
    run = leer_run(c)
    assert run["tokens"] == {"entrada": 4100, "salida": 610, "cache_lectura": 500,
                             "cache_escritura_5m": 0, "cache_escritura_1h": 0}
    assert run["costo_total"] == pytest.approx(0.0215)
    assert run["modelos"] == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    assert run["prompts"] == {"kit/matriz.md": ["aaaa1111"], "kit/revision.md": ["bbbb2222"]}
    assert run["decision"] == "Matriz propuesta"
    assert run["pasos"] == 4
    assert leer_pasos(c)[2]["prompt"] == "texto suelto"
    resumen = (c.carpeta / "resumen.md").read_text(encoding="utf-8")
    assert "kit/matriz.md (aaaa1111)" in resumen
    assert "Matriz propuesta" in resumen


def test_prompt_que_cambia_de_version_dentro_de_la_corrida(runs):
    v1 = Prompt(ruta="kit/matriz.md", texto="x", version="aaaa1111")
    v2 = Prompt(ruta="kit/matriz.md", texto="x,", version="cccc3333")
    with Corrida("kit", "matriz", {}) as c:
        paso_modelo(c, "uno", "claude-haiku-5-5", v1, 0.001, 10, 1)
        paso_modelo(c, "dos", "claude-haiku-5-5", v2, 0.001, 10, 1)
        paso_modelo(c, "tres", "claude-haiku-5-5", v1, 0.001, 10, 1)
    assert leer_run(c)["prompts"] == {"kit/matriz.md": ["aaaa1111", "cccc3333"]}


def test_costo_chico_no_se_muestra_como_cero_en_resumen(runs):
    with Corrida("kit", "matriz", {}) as c:
        c._registrar_modelo("proponer", modelo="claude-haiku-5-5", sistema=None,
                            salida="ok", costo=0.0000295)
    resumen = (c.carpeta / "resumen.md").read_text(encoding="utf-8")
    esperado = "US$ " + f"{0.0000295:.6f}".replace(".", ",")
    assert esperado in resumen
    assert "US$ 0,000000" not in resumen


def test_paso_de_modelo_fallido(runs):
    with Corrida("kit", "matriz", {}) as c:
        c._registrar_modelo("proponer", modelo="claude-haiku-5-5", sistema=None,
                            salida="texto que no cumple el esquema", costo=0.001,
                            estado="fallido")
    paso = leer_pasos(c)[0]
    assert paso["estado"] == "fallido"
    assert paso["prompt"] is None


@pytest.mark.parametrize("malo", ["Kit", "../x", "kit/x", "", "matriz final", "/tmp"])
def test_linea_o_nombre_invalidos(runs, malo):
    with pytest.raises(documentador.NombreInvalido):
        Corrida(malo, "matriz", {})
    with pytest.raises(documentador.NombreInvalido):
        Corrida("kit", malo, {})
    assert not runs.exists()


def test_dos_corridas_en_el_mismo_segundo_no_se_pisan(runs, monkeypatch):
    fijo = datetime(2026, 11, 11, 17, 15, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(documentador, "_ahora", lambda: fijo)
    with Corrida("kit", "matriz", {"n": 1}) as a:
        pass
    with Corrida("kit", "matriz", {"n": 2}) as b:
        pass
    assert a.carpeta != b.carpeta
    assert b.carpeta.name == "2026-11-11_17-15-30-2_matriz"
    assert leer_run(a)["entrada"] == {"n": 1}
    assert leer_run(b)["entrada"] == {"n": 2}


def test_salida_no_serializable_se_guarda_como_texto(runs):
    class Raro:
        def __str__(self):
            return "objeto raro"
    with Corrida("kit", "matriz", {}) as c:
        c.registrar("raro", "hecho", salida={"dato": Raro()})
        c.registrar("claves", "hecho", salida={(1, 2): "tupla"})
    pasos = leer_pasos(c)
    assert pasos[0]["salida"] == {"dato": "objeto raro"}
    assert isinstance(pasos[1]["salida"], str)
    assert leer_run(c)["estado"] == "terminada"


def test_registrar_fuera_del_with_da_error(runs):
    c = Corrida("kit", "matriz", {})
    with pytest.raises(documentador.CorridaNoAbierta):
        c.registrar("x", "hecho", salida=1)


def test_estado_de_paso_invalido(runs):
    with Corrida("kit", "matriz", {}) as c:
        with pytest.raises(ValueError):
            c.registrar("x", "ok", salida=1)


# --- P1: versión del código, huella de la entrada, tope e índice ---


@pytest.fixture
def git_falso(monkeypatch):
    """Reemplaza documentador._git y guarda los comandos pedidos."""
    pedidos = []

    def instalar(commit="a" * 40, porcelana="", error=None):
        def falso(*argumentos):
            pedidos.append(argumentos)
            if error:
                raise error
            return commit + "\n" if argumentos[0] == "rev-parse" else porcelana
        monkeypatch.setattr(documentador, "_git", falso)
        return pedidos
    return instalar


def leer_indice(runs, linea="kit"):
    texto = (runs / linea / "indice.jsonl").read_text(encoding="utf-8")
    return [json.loads(l) for l in texto.splitlines()]


def test_version_codigo_limpia(runs, git_falso):
    pedidos = git_falso()
    with Corrida("kit", "m", {}) as c:
        pass
    run = leer_run(c)
    assert run["version_codigo"] == {"commit": "a" * 40, "cambios_sin_commitear": False}
    assert run["avisos"] == []
    assert pedidos == [("rev-parse", "HEAD"), ("status", "--porcelain")]  # solo lectura
    assert "Código: aaaaaaaa" in (c.carpeta / "resumen.md").read_text(encoding="utf-8")


def test_version_codigo_con_cambios_sin_guardar_la_lista(runs, git_falso):
    git_falso(porcelana=" M core/llm.py\n")
    with Corrida("kit", "m", {}) as c:
        pass
    assert leer_run(c)["version_codigo"]["cambios_sin_commitear"] is True
    assert "core/llm.py" not in (c.carpeta / "run.json").read_text(encoding="utf-8")
    assert "con cambios sin commitear" in (c.carpeta / "resumen.md").read_text(encoding="utf-8")


def test_archivo_sin_seguimiento_cuenta_como_cambio(runs, git_falso):
    git_falso(porcelana="?? nuevo.py\n")
    with Corrida("kit", "m", {}) as c:
        pass
    assert leer_run(c)["version_codigo"]["cambios_sin_commitear"] is True


@pytest.mark.parametrize("error", [
    FileNotFoundError(2, "No such file or directory: 'git'"),
    subprocess.CalledProcessError(128, ["git", "rev-parse", "HEAD"]),
    subprocess.TimeoutExpired(["git"], 5),
])
def test_git_no_disponible_no_rompe_la_corrida(runs, git_falso, error):
    git_falso(error=error)
    with Corrida("kit", "m", {}) as c:
        c.registrar("x", "hecho", salida=1)
    run = leer_run(c)
    assert run["estado"] == "terminada"
    assert run["version_codigo"] is None
    assert len(run["avisos"]) == 1 and "git" in run["avisos"][0]
    assert leer_indice(runs)[0]["version_codigo"] is None


def test_git_se_llama_sin_locks_y_con_timeout(monkeypatch):
    visto = {}

    def falso(argv, **opciones):
        visto.update(argv=argv, **opciones)
        return subprocess.CompletedProcess(argv, 0, stdout="ok\n")
    monkeypatch.setattr(documentador.subprocess, "run", falso)
    assert documentador._git("status", "--porcelain") == "ok\n"
    assert visto["argv"] == ["git", "--no-optional-locks", "status", "--porcelain"]
    assert visto["timeout"] == documentador.GIT_TIEMPO_MAXIMO
    assert visto["cwd"] == documentador.RAIZ
    assert visto["check"] is True


def test_huella_no_depende_del_orden_de_claves(runs):
    with Corrida("kit", "m", {"a": 1, "b": [1, 2]}) as x:
        pass
    with Corrida("kit", "m", {"b": [1, 2], "a": 1}) as y:
        pass
    with Corrida("kit", "m", {"a": 1, "b": [2, 1]}) as z:
        pass
    hx, hy, hz = (leer_run(c)["huella_entrada"] for c in (x, y, z))
    assert re.fullmatch(r"[0-9a-f]{8}", hx)
    assert hx == hy and hx != hz  # el orden de las listas sí importa


def test_huella_se_recalcula_desde_run_json(runs):
    with Corrida("kit", "m", {"caso": "panadería", "n": 3}) as c:
        pass
    run = leer_run(c)
    texto = json.dumps(run["entrada"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert run["huella_entrada"] == hashlib.sha256(texto.encode("utf-8")).hexdigest()[:8]


def test_huella_con_entrada_rara_no_rompe(runs):
    with Corrida("kit", "m", {(1, 2): "tupla", 3: "número"}) as c:
        pass
    assert re.fullmatch(r"[0-9a-f]{8}", leer_run(c)["huella_entrada"])


def test_tope_queda_en_run_json_y_resumen(runs):
    with Corrida("kit", "m", {}) as sin:
        pass
    with Corrida("kit", "m", {}, tope_usd=0.5) as con:
        pass
    assert leer_run(sin)["tope_usd"] is None
    assert leer_run(con)["tope_usd"] == 0.5
    assert "Tope: US$ 0,500000" in (con.carpeta / "resumen.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("malo", [0, -1, "1", True, float("nan")])
def test_tope_invalido(runs, malo):
    with pytest.raises(ValueError, match="tope_usd"):
        Corrida("kit", "m", {}, tope_usd=malo)
    assert not runs.exists()


def test_costo_es_publico_y_de_solo_lectura(runs):
    with Corrida("kit", "m", {}) as c:
        assert c.costo == 0
        paso_modelo(c, "p", "claude-haiku-5-5", None, 0.01, 10, 1)
        c.registrar("validar", "hecho", salida=1)
        assert c.costo == pytest.approx(0.01)
        with pytest.raises(AttributeError):
            c.costo = 0


def test_indice_una_linea_por_corrida_terminada_o_fallida(runs, git_falso):
    git_falso()
    with Corrida("kit", "uno", {"n": 1}) as a:
        paso_modelo(a, "p", "claude-haiku-5-5", None, 0.01, 10, 1)
    with pytest.raises(RuntimeError):
        with Corrida("kit", "dos", {"n": 2}):
            raise RuntimeError("se cayó")
    uno, dos = leer_indice(runs)
    assert set(uno) == {"inicio", "nombre", "carpeta", "estado", "costo", "duracion_s",
                        "pasos", "version_codigo", "huella_entrada"}
    assert (uno["nombre"], uno["estado"], uno["pasos"]) == ("uno", "terminada", 1)
    assert uno["costo"] == pytest.approx(0.01)
    assert uno["carpeta"] == f"runs/kit/{a.carpeta.name}"
    assert uno["huella_entrada"] == leer_run(a)["huella_entrada"]
    assert uno["version_codigo"] == {"commit": "a" * 40, "cambios_sin_commitear": False}
    assert (dos["nombre"], dos["estado"]) == ("dos", "fallida")


def test_indice_no_aparece_dentro_de_la_carpeta_de_la_corrida(runs):
    with Corrida("kit", "m", {}) as c:
        pass
    assert (runs / "kit" / "indice.jsonl").is_file()
    assert sorted(p.name for p in c.carpeta.iterdir()) == ["pasos.jsonl", "resumen.md", "run.json"]


def test_indice_duracion_en_segundos(runs, monkeypatch):
    t0 = datetime(2026, 11, 18, 10, 0, 0, tzinfo=timezone.utc)
    horas = iter([t0, t0.replace(minute=1, second=30)])
    monkeypatch.setattr(documentador, "_ahora", lambda: next(horas))
    with Corrida("kit", "m", {}):
        pass
    assert leer_indice(runs)[0]["duracion_s"] == 90.0


def test_falla_del_indice_no_tapa_la_excepcion_ni_rompe(runs, monkeypatch):
    original = documentador._agregar_linea

    def falso(ruta, texto):
        if ruta.name == "indice.jsonl":
            raise OSError("disco lleno")
        return original(ruta, texto)
    monkeypatch.setattr(documentador, "_agregar_linea", falso)
    with pytest.raises(RuntimeError, match="original"):
        with Corrida("kit", "m", {}) as c:
            raise RuntimeError("original")
    run = leer_run(c)
    assert run["estado"] == "fallida"
    assert any("índice" in a for a in run["avisos"])


def test_corrida_sin_cerrar_no_entra_al_indice_pero_gasto_la_cuenta(runs, monkeypatch):
    fijo = datetime(2026, 11, 11, 17, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(documentador, "_ahora", lambda: fijo)
    c = Corrida("kit", "caida", {})
    c.__enter__()
    paso_modelo(c, "proponer", "claude-haiku-5-5", None, 0.04, 100, 20)
    # Sin __exit__: así queda una corrida cuyo proceso murió
    assert not (runs / "kit" / "indice.jsonl").exists()
    assert leer_run(c)["estado"] == "en curso"
    assert gasto.calcular("2026-11").lineas["kit"].costo == pytest.approx(0.04)


# --- P2: archivos extra en la carpeta de la corrida ---


def test_guardar_archivo_extra_atomico(runs):
    with Corrida("kit", "m", {}) as c:
        c.guardar("informe.md", "# hola\n")
        c.guardar("informe.md", "# chau\n")
    assert (c.carpeta / "informe.md").read_text(encoding="utf-8") == "# chau\n"
    assert not list(c.carpeta.glob("*.tmp"))


def test_guardar_acepta_svg(runs):
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="600"></svg>\n'
    with Corrida("kit", "m", {}) as c:
        c.guardar("grafico-celular.svg", svg)
    assert (c.carpeta / "grafico-celular.svg").read_text(encoding="utf-8") == svg


def test_titulo_del_resumen_dice_ejecucion(runs):
    with Corrida("kit", "m", {}) as c:
        pass
    assert (c.carpeta / "resumen.md").read_text(encoding="utf-8").startswith("# Ejecución kit / m\n")


@pytest.mark.parametrize("malo", ["run.json", "pasos.jsonl", "resumen.md", "../x.md",
                                  "a/b.md", "Informe.md", "informe", "informe.py"])
def test_guardar_nombre_invalido_o_reservado(runs, malo):
    with Corrida("kit", "m", {}) as c:
        with pytest.raises(documentador.NombreInvalido):
            c.guardar(malo, "x")


def test_guardar_fuera_del_with(runs):
    with pytest.raises(documentador.CorridaNoAbierta):
        Corrida("kit", "m", {}).guardar("informe.md", "x")
