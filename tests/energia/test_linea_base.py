# Pruebas de energia.linea_base sin red y sin API, con la planta y los regulados reales y una copia
# de la ejecución de precios del 27 nov 2026 (tests/energia/datos/linea_base/, ver FUENTE.md).
import json
import shutil
import subprocess
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import pytest

from core import documentador
from energia import huella_planta, linea_base
from energia.calendario import horas_escenario
from energia.linea_base import (
    LineaBaseInvalida, calcular, costo_cuarto, curva, leer_componentes, leer_precios,
)
from energia.periodos import cargar_periodos, cargar_precios
from energia.planta import cargar_planta, energia_regla, reglas_escenario

RAIZ = Path(__file__).resolve().parents[2]
PRECIOS = Path(__file__).resolve().parent / "datos" / "linea_base" / "precios_omie"
REGULADOS = RAIZ / "regulados" / "2026"
ESCENARIOS = ("lunes_a_viernes", "lunes_a_sabado")


@lru_cache(maxsize=None)
def entradas():
    planta = cargar_planta(RAIZ / "plantas" / "referencia")
    cal = cargar_periodos(REGULADOS / "periodos_peninsula.yaml")
    peajes = cargar_precios(REGULADOS / "peajes_6.1TD.yaml")
    cargos = cargar_precios(REGULADOS / "cargos.yaml")
    precios, _ = leer_precios(PRECIOS / "precios_omie.csv")
    return planta, cal, peajes, cargos, precios


@lru_cache(maxsize=None)
def cuartos(escenario):
    planta, cal, peajes, cargos, precios = entradas()
    return tuple(curva(planta, escenario, precios, cal, peajes, cargos))


def test_noviembre_media_alta():
    miercoles = [c for c in cuartos("lunes_a_viernes") if c.inicio.date() == date(2026, 11, 18)]
    por_hora = [miercoles[h * 4].periodo for h in range(24)]
    assert por_hora == ["P6"] * 8 + ["P3"] + ["P2"] * 5 + ["P3"] * 4 + ["P2"] * 4 + ["P3"] * 2
    # Los cuatro cuartos de cada hora tienen el mismo periodo
    assert all(miercoles[i].periodo == miercoles[i - i % 4].periodo for i in range(96))
    for dia in (date(2026, 11, 21), date(2026, 11, 22)):
        assert {c.periodo for c in cuartos("lunes_a_viernes") if c.inicio.date() == dia} == {"P6"}


@pytest.mark.parametrize("escenario", ESCENARIOS)
def test_equipos_mas_resto_es_el_total(escenario):
    for c in cuartos(escenario):
        assert sum(c.kw.values()) + c.resto_kw == pytest.approx(c.total_kw, abs=1e-9)
        assert c.kwh == pytest.approx(c.total_kw * 0.25, abs=1e-12)


@pytest.mark.parametrize("escenario", ESCENARIOS)
def test_costo_es_suma_de_componentes(escenario):
    for c in cuartos(escenario):
        assert c.mercado_eur + c.peaje_eur + c.cargo_eur == pytest.approx(c.total_eur, abs=1e-12)
    total = sum(c.total_eur for c in cuartos(escenario))
    partes = sum(c.mercado_eur + c.peaje_eur + c.cargo_eur for c in cuartos(escenario))
    assert total == pytest.approx(partes, abs=1e-9)


def test_unidades_a_mano_sintetico():
    # 100 kWh a 50 €/MWh son 5 €, no 5.000 €; peaje y cargo P2 de noviembre, en €/kWh
    mercado, peaje, cargo = costo_cuarto(100, 50, 0.012281, 0.014436)
    assert mercado == pytest.approx(5.0)
    assert peaje == pytest.approx(1.2281)
    assert cargo == pytest.approx(1.4436)


def test_unidades_a_mano_real():
    # Mié 18 nov 00:00, lunes a viernes, P6, OMIE 12,17 €/MWh.
    # Potencia: frío 168,6 + resto 117,054596 + celda en reposo 0,2 + cargas fijas fuera 3
    # + carretillas cargando 32 = 320,854596 kW → 80,213649 kWh
    c = cuartos("lunes_a_viernes")[2 * 96]
    assert c.inicio.isoformat() == "2026-11-18T00:00:00+01:00"
    assert c.periodo == "P6" and c.eur_mwh == 12.17
    assert c.total_kw == pytest.approx(320.854596, abs=1e-6)
    assert c.kwh == pytest.approx(80.213649, abs=1e-6)
    assert c.mercado_eur == pytest.approx(0.976200, abs=1e-6)     # 80,213649 × 12,17 / 1000
    assert c.peaje_eur == pytest.approx(0.002326, abs=1e-6)       # × 0,000029
    assert c.cargo_eur == pytest.approx(0.125053, abs=1e-6)       # × 0,001559
    assert c.total_eur == pytest.approx(1.103579, abs=1e-6)


def _semana(escenario):
    planta = entradas()[0]
    esc = planta.calendario.escenarios[escenario]
    dias = sum(1 for i in range(7) if (date(2026, 11, 16) + timedelta(days=i)).weekday() in esc.dias)
    horas_dia = sum(t.fin_h - t.inicio_h for t in esc.turnos)
    return dias, dias * horas_dia, 168 - dias * horas_dia


@pytest.mark.parametrize("escenario", ESCENARIOS)
def test_energia_semanal_coherente_con_balance(escenario):
    planta = entradas()[0]
    reglas, _, _ = reglas_escenario(planta.equipos, planta.calendario, escenario, planta.festivos_produccion)
    dias, hp, hf = _semana(escenario)
    for nombre, regla in reglas.items():
        semana = sum(c.kw[nombre] for c in cuartos(escenario)) * 0.25
        assert semana == pytest.approx(energia_regla(regla, hp, hf, dias), abs=1e-6), nombre


@pytest.mark.parametrize("escenario", ESCENARIOS)
def test_control_anual_explicado(escenario):
    # Calibración = días de producción × energía de un día de producción + el resto de días × energía
    # de un día sin producción. La semana tipo no tiene festivos y 52 semanas son 364 días.
    planta = entradas()[0]
    cal = planta.calendario
    reglas, _, horas = reglas_escenario(planta.equipos, cal, escenario, planta.festivos_produccion)
    resto_kw = planta.balances[escenario].resto_kwh / horas.horas_anio
    horas_dia = sum(t.fin_h - t.inicio_h for t in cal.escenarios[escenario].turnos)
    dia_prod = sum(r.produccion_kw * horas_dia + r.fuera_kw * (24 - horas_dia) + r.carga_diaria_kwh
                   for r in reglas.values()) + resto_kw * 24
    dia_no = sum(r.fuera_kw * 24 for r in reglas.values()) + resto_kw * 24
    dias_semana, _, _ = _semana(escenario)
    semana = sum(c.kwh for c in cuartos(escenario))
    de_mas = 52 * dias_semana - horas.dias_produccion          # festivos contados como producción
    dias_anio = horas.horas_anio / 24
    assert dias_anio - 364 == 1 and date(2026, 1, 1) in planta.festivos_produccion
    explicado = 52 * semana + dia_no - de_mas * (dia_prod - dia_no)
    assert explicado == pytest.approx(planta.equipos.calibracion["energia_anual_mwh"] * 1000, abs=1e-3)
    assert de_mas == {"lunes_a_viernes": 6, "lunes_a_sabado": 7}[escenario]


def test_carretillas_de_siempre():
    lv = {c.inicio: c.kw["carretillas"] for c in cuartos("lunes_a_viernes")}
    zona = entradas()[0].calendario.zona

    def kw(dia, hora, minuto=0):
        return lv[datetime(2026, 11, dia, hora, minuto, tzinfo=zona)]

    assert all(kw(16, h) == 0 for h in range(6))                     # el domingo no se produce
    assert kw(16, 22) == pytest.approx(32)
    assert kw(17, 4, 0) == pytest.approx(32)
    # Por noche: 4 × 44 / 0,85 = 207,0588 kWh; 25 cuartos llenos a 32 kW son 200 kWh;
    # el cuarto de las 04:15 lleva los 7,0588 kWh que faltan → 28,2353 kW de media
    assert kw(17, 4, 15) == pytest.approx((4 * 44 / 0.85 - 25 * 32 * 0.25) / 0.25, abs=1e-9)
    assert kw(17, 4, 15) == pytest.approx(28.2353, abs=1e-4)
    assert kw(17, 4, 30) == 0
    semana = sum(lv.values()) * 0.25
    assert semana == pytest.approx(5 * 4 * 44 / 0.85, abs=1e-6)


def _csv_con(cambio):
    lineas = (PRECIOS / "precios_omie.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    return "".join(cambio(lineas))


CSV_MALOS = {
    "cabecera distinta": lambda l: ["inicio,minutos,precio,dia,periodo,fichero\n"] + l[1:],
    "minutos distinto de 15": lambda l: [l[0], l[1].replace(",15,", ",60,", 1)] + l[2:],
    "falta un cuarto": lambda l: l[:5] + l[6:],
    "precio no numérico": lambda l: [l[0], l[1].replace(",145.0,", ",n/d,", 1)] + l[2:],
}


@pytest.mark.parametrize("caso", sorted(CSV_MALOS))
def test_precios_csv_invalido(tmp_path, caso):
    ruta = tmp_path / "precios_omie.csv"
    ruta.write_text(_csv_con(CSV_MALOS[caso]), encoding="utf-8")
    with pytest.raises(LineaBaseInvalida):
        leer_precios(ruta)


def test_componentes(tmp_path):
    componentes = leer_componentes()
    assert componentes["incluidos"] == linea_base.INCLUIDOS
    assert "IVA" in componentes["excluidos_no_horarios"]
    assert "pagos por capacidad" in componentes["excluidos_pendientes_fase_2"]
    malo = tmp_path / "componentes.yaml"
    malo.write_text((RAIZ / "regulados" / "componentes_precio.yaml").read_text(encoding="utf-8")
                    + "incluidos: [algo]\n", encoding="utf-8")
    with pytest.raises(LineaBaseInvalida, match="claves desconocidas"):
        leer_componentes(malo)


@lru_cache(maxsize=None)
def calculo():
    return calcular(PRECIOS)


def test_informe_trae_supuestos_pendientes_y_verificacion():
    _, datos = calculo()
    planta = entradas()[0]
    assert datos["linea_base"] == "v1"
    assert set(planta.supuestos) <= set(datos["supuestos"])
    assert "linea_base.hora_oficial_europe_madrid" in datos["supuestos"]
    assert set(planta.pendientes) <= set(datos["pendientes"])
    assert any(p.startswith("linea_base.energia_por_pale") for p in datos["pendientes"])
    assert datos["carretillas_sin_fuente"] == [
        "equipos.carretillas.capacidad_util_kwh", "equipos.carretillas.cargador_kw",
        "equipos.carretillas.rendimiento_carga",
    ]
    assert datos["precios"]["cambios_sin_commitear_en_origen"] is True
    assert datos["precios"]["reproducido_sin_red"] is True
    assert datos["precios"]["lector_igual_a_5d5f2e8"] is True
    assert datos["semana"] == {
        "desde": "2026-11-16", "hasta": "2026-11-22", "cuartos": 672, "zona": "Europe/Madrid",
        "cambio_de_hora": False, "festivos_produccion": [], "festivos_tarifarios": [],
    }
    lv = datos["escenarios"]["lunes_a_viernes"]
    assert "costo_medio_eur_mwh" in lv and "precio_medio_eur_mwh" not in lv
    assert lv["control_anual"]["reescalado"] is False


def test_misma_entrada_misma_salida():
    primero, _ = calcular(PRECIOS)
    segundo, _ = calcular(PRECIOS)
    assert list(primero) == ["curva_lunes_a_viernes.csv", "curva_lunes_a_sabado.csv", "informe.json",
                             "grafico.svg", "grafico-celular.svg"]
    for nombre in primero:
        assert primero[nombre].encode("utf-8") == segundo[nombre].encode("utf-8"), nombre


def test_una_vez_por_version(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", runs)
    carpeta = linea_base.ejecutar(PRECIOS, runs=runs)
    assert json.loads((carpeta / "informe.json").read_text(encoding="utf-8"))["linea_base"] == "v1"
    with pytest.raises(SystemExit, match="Ya existe linea_base_v1"):
        linea_base.ejecutar(PRECIOS, runs=runs)
    repeticion = linea_base.ejecutar(PRECIOS, repetir=True, runs=runs)
    assert repeticion != carpeta
    comparacion = json.loads((repeticion / "comparacion.json").read_text(encoding="utf-8"))
    assert comparacion["coincide"] is True
    # La original no se tocó
    assert sorted(p.name for p in carpeta.iterdir()) == sorted(
        ["run.json", "pasos.jsonl", "resumen.md", "curva_lunes_a_viernes.csv",
         "curva_lunes_a_sabado.csv", "informe.json", "grafico.svg", "grafico-celular.svg"])


def test_repetir_sin_v1_falla(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", runs)
    with pytest.raises(SystemExit, match="necesita una linea_base_v1"):
        linea_base.ejecutar(PRECIOS, repetir=True, runs=runs)


def _copia_del_lector(tmp_path):
    """Copia de los dos archivos del lector en tmp_path/energia/: los reales no se tocan."""
    for ruta in linea_base.LECTOR_5D5F2E8:
        (tmp_path / ruta).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RAIZ / ruta, tmp_path / ruta)
    return tmp_path


def test_lector_igual_con_los_archivos_actuales(tmp_path):
    assert linea_base.lector_igual() is True
    assert linea_base.lector_igual(_copia_del_lector(tmp_path)) is True


@pytest.mark.parametrize("ruta", ["energia/omie.py", "energia/bajar_precios.py"])
def test_lector_distinto_si_un_archivo_cambia_o_falta(tmp_path, ruta):
    raiz = _copia_del_lector(tmp_path)
    with open(raiz / ruta, "a", encoding="utf-8") as archivo:
        archivo.write("\n")                      # un byte de más ya es otro lector
    assert linea_base.lector_igual(raiz) is False
    (raiz / ruta).unlink()
    assert linea_base.lector_igual(raiz) is False


def test_lector_igual_no_llama_a_git(monkeypatch):
    def prohibido(*args, **kwargs):
        raise AssertionError(f"se llamó a un proceso: {args}")
    monkeypatch.setattr(subprocess, "run", prohibido)
    monkeypatch.setattr(subprocess, "Popen", prohibido)
    assert linea_base.lector_igual() is True
    assert linea_base.verificar_precios(PRECIOS)["lector_igual_a_5d5f2e8"] is True
    assert not hasattr(linea_base, "subprocess")


def test_decision_en_formato_espanol():
    _, datos = calculo()
    assert linea_base.decision(datos) == (
        "Línea de base v1 guardada: 57,2 MWh y 5.920,09 € en la semana (lunes_a_viernes)")


def test_repetir_compara_solo_los_datos(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", runs)
    carpeta = linea_base.ejecutar(PRECIOS, runs=runs)
    # Cambia la maqueta del gráfico guardado: la repetición sigue coincidiendo en los datos
    (carpeta / "grafico.svg").write_text("<svg>otra maqueta</svg>\n", encoding="utf-8")
    repeticion = linea_base.ejecutar(PRECIOS, repetir=True, runs=runs)
    comparacion = json.loads((repeticion / "comparacion.json").read_text(encoding="utf-8"))
    assert comparacion["coincide"] is True
    assert sorted(comparacion["archivos"]) == [
        "curva_lunes_a_sabado.csv", "curva_lunes_a_viernes.csv", "informe.json"]
    assert comparacion["sin_comparar"] == ["grafico-celular.svg", "grafico.svg"]


def _repeticion_con_texto_cambiado(tmp_path, monkeypatch, registrar, valor=None):
    """v1 con una copia de la planta, cambio de texto en equipos.yaml y repetición."""
    runs = tmp_path / "runs"
    monkeypatch.setattr(documentador, "CARPETA", runs)
    planta = tmp_path / "planta"
    shutil.copytree(RAIZ / "plantas" / "referencia", planta)
    (planta / huella_planta.REGISTRO).unlink(missing_ok=True)
    equipos = planta / "equipos.yaml"
    vieja, valores = huella_planta.huella(equipos), huella_planta.huella_valores(equipos)
    linea_base.ejecutar(PRECIOS, runs=runs, carpeta_planta=planta)
    campo = 'produccion_anual_t: "planta de referencia'
    texto = equipos.read_text(encoding="utf-8")
    texto = texto.replace(campo, campo.replace("planta de", "otra planta de"))
    if valor:
        texto = texto.replace(*valor)
    equipos.write_text(texto, encoding="utf-8")
    nueva = huella_planta.huella(equipos)
    if registrar:
        (planta / huella_planta.REGISTRO).write_text(
            "version: 1\ncambios:\n"
            f'  - archivo: equipos.yaml\n    huella_vieja: "{vieja}"\n    huella_nueva: "{nueva}"\n'
            f'    huella_valores: "{valores}"\n    fecha: 2026-12-09\n'
            "    campos: [calibracion.fuente.produccion_anual_t]\n    porque: prueba\n", encoding="utf-8")
    carpeta = linea_base.ejecutar(PRECIOS, repetir=True, runs=runs, carpeta_planta=planta)
    comparacion = json.loads((carpeta / "comparacion.json").read_text(encoding="utf-8"))
    decision = json.loads((carpeta / "run.json").read_text(encoding="utf-8"))["decision"]
    return comparacion, decision, vieja, nueva


def test_repetir_acepta_un_cambio_de_texto_registrado_y_lo_dice(tmp_path, monkeypatch):
    comparacion, decision, vieja, nueva = _repeticion_con_texto_cambiado(tmp_path, monkeypatch, registrar=True)
    assert comparacion["coincide"] is True
    assert comparacion["archivos"]["informe.json"] is False      # no se da por igual byte a byte
    assert [(c["huella_vieja"], c["huella_nueva"]) for c in comparacion["cambios_texto"]] == [(vieja, nueva)]
    assert (f"planta con cambio de texto registrado {vieja} → {nueva} (equipos.yaml), valores idénticos"
            in decision)


def test_repetir_sin_registro_no_coincide(tmp_path, monkeypatch):
    comparacion, decision, _, _ = _repeticion_con_texto_cambiado(tmp_path, monkeypatch, registrar=False)
    assert comparacion["coincide"] is False and comparacion["cambios_texto"] == []
    assert "NO coinciden" in decision


def test_repetir_con_un_valor_cambiado_no_coincide_aunque_este_registrado(tmp_path, monkeypatch):
    # consigna_c no mueve las curvas: lo frena la huella de valores, no la comparación de curvas
    comparacion, decision, _, _ = _repeticion_con_texto_cambiado(
        tmp_path, monkeypatch, registrar=True, valor=("    consigna_c: 10\n", "    consigna_c: 9\n"))
    assert all(v for n, v in comparacion["archivos"].items() if n != "informe.json")
    assert comparacion["coincide"] is False and comparacion["cambios_texto"] == []
    assert "NO coinciden" in decision
