# planta-abierta

Planta Abierta: energía en una planta industrial con datos abiertos. El código calcula y verifica, el modelo explica, la persona decide.

Estas son las reglas de trabajo del proyecto para agentes de código. La persona responsable del repo da los OK, corre el git que escribe y carga los secretos. Las instrucciones personales de cada copia, si las hay, van en `CLAUDE.local.md`, fuera de git.

## Carpetas

- `core/`: base común (config, prompts, documentador, llm, gasto, evaluacion, descarga). Contrato en `docs/core.md`. Es una copia congelada de una base común anterior y no se sincroniza con nada.
- `energia/`: código del proyecto.
- `plantas/`: datos de entrada de cada planta (contrato, calendario, equipos), en YAML. Contrato de entrada en `docs/energia/planta.md`.
- `regulados/`: datos regulados por año (peajes, cargos, periodos, festivos), en YAML, cada valor con su fuente. Nunca en el código.
- `prompts/energia/`: prompts en archivos de texto, versionados.
- `tests/energia/`: pruebas del proyecto. En la raíz de `tests/`, las de la base. Los datos de prueba están en `tests/energia/datos/`: los originales externos van byte a byte, con su `FUENTE.md`, y `.gitattributes` impide que git les cambie un byte.
- `evals/energia/`: sets de evaluación en JSON (formato en `docs/core.md`).
- `docs/energia/`: páginas del proyecto. En la raíz de `docs/`, `core.md`.
- `runs/energia/`: salidas de las ejecuciones (fuera de git).

## Cómo se trabaja

- Primero solo lectura y plan. El agente no crea ni edita nada sin un OK explícito de la persona responsable.
- Cada cambio se muestra como diff antes de aplicarlo, y se aplica solo con ese OK explícito.
- El git que escribe (commit, push, ramas, checkout, merge, stash) lo corre una persona. El agente usa git solo para leer: status, diff, log, show, rev-parse y archive (este último solo para copiar HEAD a una carpeta de prueba fuera del repo).
- Los secretos los carga una persona. El agente nunca lee ni escribe `.env` (lo frena `.claude/hooks/bloquear_env.py`); `.env.example` sí se puede leer.
- Si un hook frena una acción, el agente para y le avisa a la persona responsable qué intentaba y por qué. Nunca lo rodea con otra herramienta ni reformulando el comando.
- Antes de terminar, las pruebas sin API en verde: `.venv/bin/python -m pytest -m "not api" -q` (el hook Stop las corre).
- Commits con prefijo `energia:`, o `core:` si tocan la base.
- Nada de material ni código de terceros sin licencia compatible y fuente citada.

## Cifras y verificación

- Las reglas y las cifras las calcula y las verifica el código, a partir de datos versionados con su fuente. El modelo explica; cuando elija, lo hace solo entre lo que el código ya verificó. No pone cifras propias.
- Todo se corrobora primero antes de asumir, todo se verifica antes de afirmar. Solo se declara lo que se puede afirmar y defender. Las excepciones las decide la persona responsable.
