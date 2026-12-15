#!/usr/bin/env python3
# Hook de Planta Abierta: frena cualquier herramienta que nombre el .env o una variante,
# y los comandos env y printenv (muestran las variables de la terminal).
# Deja pasar .env.example (plantilla sin secretos).
# Salir con 2 = bloquear; el mensaje de stderr lo lee Claude.
# Compatible con Python 3.9 (el de macOS en /usr/bin/python3).
import json
import re
import sys

# ".env" suelto o con sufijo (.env.local, .env.prod), no pegado a otra palabra:
# no toca .venv, .envrc, config.env ni python-dotenv
PATRON = re.compile(r"(?<![\w.-])\.env(?:\.[\w-]+)*(?![\w-])")

# env o printenv al principio del comando o después de ;, &&, ||, | o salto de línea,
# solos o con argumentos
PATRON_COMANDO = re.compile(r"(?:^|;|&&|\|\|?|\n)\s*(env|printenv)(?=\s|$|;|&|\|)")

# Variantes permitidas: solo plantillas sin secretos
PERMITIDOS = {".env.example"}

# Campos con rutas o comandos, según la herramienta.
# "pattern" de Grep no va: es el texto buscado, no una ruta.
CAMPOS = ("file_path", "notebook_path", "path", "glob", "command")


def nombra_env(texto):
    # Devuelve la primera variante prohibida que aparezca, o None
    for hallazgo in PATRON.finditer(texto):
        if hallazgo.group(0) not in PERMITIDOS:
            return hallazgo.group(0)
    return None


def bloquear(motivo):
    print(
        f"Bloqueado por el hook de Planta Abierta: {motivo}. "
        "El .env y las variables de entorno los maneja la persona responsable del repo; "
        "Claude Code no los lee.",
        file=sys.stderr,
    )
    sys.exit(2)


def main():
    datos = json.load(sys.stdin)
    herramienta = datos.get("tool_name")
    entrada = datos.get("tool_input") or {}
    for campo in CAMPOS:
        valor = entrada.get(campo)
        if not isinstance(valor, str):
            continue
        prohibido = nombra_env(valor)
        if prohibido:
            bloquear(f"{herramienta} nombra '{prohibido}'")
        if campo == "command":
            comando = PATRON_COMANDO.search(valor)
            if comando:
                bloquear(f"el comando usa '{comando.group(1)}'")
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as error:
        # Si el hook falla, bloquea: mejor un falso bloqueo que una filtración
        print(f"El hook del .env falló ({error}); se bloquea por las dudas.", file=sys.stderr)
        sys.exit(2)
