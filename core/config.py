# Configuración de la base: clave de la API, modelos y precios.
import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Carga el archivo de claves de la raíz (lo busca subiendo desde esta carpeta).
# override=True: pisa las variables de la terminal, así se usa siempre
# la clave del .env, con el tope de gasto de su espacio en la consola de Anthropic.
load_dotenv(override=True)

# Modelos de Planta Abierta
MODELO_BARATO = "claude-haiku-5-5"
MODELO_MEDIO = "claude-sonnet-5-5"
MODELO_FUERTE = "claude-opus-5-5"

# Tope de gasto mensual del espacio de la consola de Anthropic al que pertenece la clave, en USD
TOPE_MENSUAL_USD = 25.0


class FaltaClave(RuntimeError):
    """No está cargada la clave de la API."""


def obtener_clave() -> str:
    """Devuelve la clave de la API. Nunca se imprime ni se registra."""
    clave = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not clave:
        raise FaltaClave(
            "Falta ANTHROPIC_API_KEY. Cargala en el archivo de claves "
            "de la raíz del repo."
        )
    return clave


# Precios en USD por millón de tokens.
# Fuente: página oficial de precios de Anthropic
# (https://platform.claude.com/docs/en/about-claude/pricing), verificados el 11 nov 2026.

@dataclass(frozen=True)
class Tarifa:
    entrada: float
    salida: float
    cache_escritura_5m: float
    cache_escritura_1h: float
    cache_lectura: float


@dataclass(frozen=True)
class Precio:
    normal: Tarifa
    # Tramo caro: si el prompt (entrada + caché) pasa el umbral,
    # todo el pedido se cobra con esta tarifa
    umbral: int | None = None
    largo: Tarifa | None = None


PRECIOS = {
    MODELO_BARATO: Precio(
        normal=Tarifa(entrada=0.10, salida=0.50, cache_escritura_5m=0.125,
                      cache_escritura_1h=0.20, cache_lectura=0.01),
        umbral=100_000,
        largo=Tarifa(entrada=0.50, salida=2.50, cache_escritura_5m=0.625,
                     cache_escritura_1h=1.00, cache_lectura=0.05),
    ),
    MODELO_MEDIO: Precio(
        normal=Tarifa(entrada=2.00, salida=10.00, cache_escritura_5m=2.50,
                      cache_escritura_1h=4.00, cache_lectura=0.10),
    ),
    MODELO_FUERTE: Precio(
        normal=Tarifa(entrada=4.00, salida=20.00, cache_escritura_5m=5.00,
                      cache_escritura_1h=8.00, cache_lectura=0.20),
    ),
}

MILLON = 1_000_000


def tarifa_para(modelo: str, entrada: int, cache_lectura: int = 0,
                cache_escritura_5m: int = 0, cache_escritura_1h: int = 0) -> Tarifa:
    """Elige el tramo de precio según el tamaño del prompt."""
    if modelo not in PRECIOS:
        raise ValueError(f"Modelo sin precio cargado: {modelo}")
    precio = PRECIOS[modelo]
    prompt = entrada + cache_lectura + cache_escritura_5m + cache_escritura_1h
    if precio.umbral is not None and prompt > precio.umbral:
        return precio.largo
    return precio.normal


def costo(modelo: str, entrada: int, salida: int, cache_lectura: int = 0,
          cache_escritura_5m: int = 0, cache_escritura_1h: int = 0) -> float:
    """Costo en USD de una llamada."""
    t = tarifa_para(modelo, entrada, cache_lectura,
                    cache_escritura_5m, cache_escritura_1h)
    total = (
        entrada * t.entrada
        + salida * t.salida
        + cache_escritura_5m * t.cache_escritura_5m
        + cache_escritura_1h * t.cache_escritura_1h
        + cache_lectura * t.cache_lectura
    )
    return total / MILLON
