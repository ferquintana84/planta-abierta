# Prueba mínima: una llamada al modelo barato para verificar clave y conexión.
# Se corre con: python -m core.prueba
import anthropic

from core.config import MODELO_BARATO, obtener_clave


def main() -> None:
    cliente = anthropic.Anthropic(api_key=obtener_clave())

    respuesta = cliente.messages.create(
        model=MODELO_BARATO,
        max_tokens=100,
        messages=[{"role": "user", "content": "Decí hola en una frase"}],
    )

    # Junta el texto de todos los bloques de la respuesta
    texto = "".join(b.text for b in respuesta.content if b.type == "text")

    # Modelo que confirma la API (no el que pedimos)
    print(f"Modelo: {respuesta.model}")
    print(f"Respuesta: {texto}")
    print(f"Tokens de entrada: {respuesta.usage.input_tokens}")
    print(f"Tokens de salida: {respuesta.usage.output_tokens}")


if __name__ == "__main__":
    main()
