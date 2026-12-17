# Planta Abierta

El código calcula y verifica, el modelo explica, la persona decide.

[![pruebas](https://github.com/ferquintana84/planta-abierta/actions/workflows/pruebas.yml/badge.svg)](https://github.com/ferquintana84/planta-abierta/actions/workflows/pruebas.yml)

## In English

Planta Abierta is a decision-support pipeline for shifting flexible electricity loads in an industrial plant, built on Spanish open data: OMIE day-ahead prices, Red Eléctrica grid emissions and CNMC/BOE network tariffs. Code computes a fixed baseline, every valid load-shifting plan and its cost with network charges included, and picks the day's plan by a fixed rule. A language model only writes the one-line explanation, using placeholders that code fills with verified figures; a verifier rejects any number the model writes. A person approves or rejects each day, with a mandatory reason for rejections. Nothing controls equipment, and the reference plant is built from public data. To check it: the tests run with no API keys and no network (`pytest -m "not api"`), and the baseline curves published with Notebook 01 reproduce byte for byte from a fresh clone (see `docs/energia/procedencia.md`). Documentation is in Spanish.

## El problema

Una planta industrial puede mover parte de su consumo de hora: cortar un rato el frío de una cámara que tiene margen de temperatura, o cargar las carretillas más tarde. La señal obvia es el precio del mercado diario, pero la planta no paga solo el mercado: paga además un peaje y un cargo que cambian con el periodo tarifario. En la semana de referencia, el jueves 19 nov 2026 el cuarto de hora más barato del mercado (12:15, −0,30 €/MWh) le costaba a la planta 26,42 €/MWh con peaje y cargo; el más barato para la planta fue el de las 04:15 (2,59 €/MWh). Cuando lo que se mueve es el frío de una cámara de alimentos, una cifra mal hecha cuesta más de lo que ahorra. Por eso acá ninguna cifra la escribe el modelo y ninguna recomendación sale sin que una persona la apruebe.

## Cómo funciona

El flujo de un día:

1. Datos abiertos. Precios del mercado diario de OMIE por cuarto de hora, guardados byte a byte; intensidad de CO₂ de la red peninsular de ESIOS, contrastada con REData; peajes, cargos, periodos y festivos en `regulados/`, cada valor con su fuente.
2. Línea de base (baseline, el consumo de siempre). El consumo de la planta sin ninguna recomendación, cuarto por cuarto, con su costo: mercado más peaje más cargo. Se calcula una vez por versión y no se recalcula.
3. Planes válidos, por código. Cortes de frío con preenfriamiento y corrimiento de la carga de las carretillas, filtrados por 14 restricciones: techo de temperatura con límite legal y holgura, energía que cierra, solo precios ya publicados al momento de decidir y ningún corte en horario de producción (R14), entre otras. Cada plan trae su ahorro en euros y en kg de CO₂.
4. Elección y explicación. El código elige el plan del día con una regla fija: el de mayor ahorro; con empate o sin ahorro, no mover. El modelo escribe una línea para el planificador con marcadores (`{ahorro_eur}`, `{kg_co2}`, `{hora_corte}`…) que el código reemplaza con las cifras de origen.
5. Verificador. Rechaza la línea si trae un dígito, un número en palabras o un marcador que no corresponde. Hay un reintento; si vuelve a fallar, ese día queda sin recomendación.
6. Persona en la puerta (human in the loop). `energia.decidir` muestra cada día con sus cifras y pide aprobar o rechazar; el rechazo exige motivo y queda registrado.

Desde la fase 4, el modelo también elige entre planes válidos, siempre dentro de lo que el código ya verificó.

```mermaid
flowchart TD
    omie["OMIE: precios del mercado diario"] --> lb
    planta["plantas/referencia: contrato, calendario y equipos"] --> lb
    reg["regulados/2026: peajes, cargos, periodos y festivos"] --> lb
    lb["Línea de base v1 (fija, no se recalcula)"] --> planes["Planes válidos (código, 14 restricciones)"]
    esios["ESIOS: intensidad de CO₂ de la red (contraste con REData)"] --> co2["kg de CO₂ de cada plan (código)"]
    planes --> co2
    planes --> sens["Sensibilidad a las horas de corte validadas (código)"]
    esios --> sens
    co2 --> elige["Elección del plan del día (código, regla fija)"]
    elige --> modelo["Una línea con marcadores (modelo)"]
    modelo --> verif["Verificador (código)"]
    verif -- "rechaza: un reintento" --> modelo
    verif -- "pasa: el código pone las cifras" --> persona["Persona: aprueba o rechaza, con motivo"]
```

Cada paso es una ejecución en `runs/energia/` con su `run.json` (versión del código, huellas de entrada, tokens y costo), `pasos.jsonl` y sus archivos de salida. Detalle de cada pieza en [`docs/energia/`](docs/energia/).

## Ejemplo de salida

Lunes 16 nov 2026, de la ejecución `runs/energia/2026-12-10_10-47-55_recomendacion_fase_1` (`recomendaciones.csv`). Lo que escribió el modelo, con marcadores:

```
{dia}: el plan combinado corta el frío de Cámara recepción carne, Cámara masas y Cámara frescos a las {hora_corte} por {duracion_corte}, con preenfriamiento desde las {hora_preenfriamiento}; ahorra {ahorro_eur} ({ahorro_pct} del costo de {costo_dia}), pero {kg_co2}.
```

La línea final, con las cifras que puso el código:

```
lunes 16 nov: el plan combinado corta el frío de Cámara recepción carne, Cámara masas y Cámara frescos a las 06:00 por 1 h, con preenfriamiento desde las 04:45; ahorra 1,69 € (0,13 % del costo de 1.281,44 €), pero emite 0,238 kg CO₂ más que la línea de base.
```

La decisión de ese día, en `decisiones.csv` de `runs/energia/2026-12-10_10-52-17_decision_recomendacion_fase_1`:

| Día | Plan | Decisión | Motivo |
|---|---|---|---|
| 2026-11-16 | combinado | rechazada | corte en horario de producción: con puertas abriéndose, la subida de 1 °C/h no está validada; sin dato de inercia en turno no lo apruebo |

## Decisiones de diseño

- La línea de base se fija antes que cualquier prompt, y el código se niega a recalcularla. `energia.linea_base` no corre si ya hay una v1 terminada, y todo lo que viene después frena si cambia una huella de la v1 o de la planta. Si el sistema pudiera mover su propia vara, se premiaría a sí mismo.
- Reglas y cifras en código; el modelo no escribe números. El modelo recibe un mensaje sin cifras y devuelve una plantilla; las cifras se copian de las filas de origen. Una alucinación no puede convertirse en un ahorro.
- Verificador como segunda barrera. El esquema JSON asegura la forma, no el contenido. El verificador busca cualquier carácter numérico de Unicode y una lista cerrada de números escritos en palabras.
- Una persona en la puerta. El sistema recomienda y no ejecuta. El motivo del rechazo es obligatorio porque es un dato: los rechazos del 10 dic 2026 (corte de frío en horario de producción) se convirtieron en un caso de evaluación y en una restricción de los planes (R14: sin cortes en turno).
- Huellas sha256 y ejecuciones reproducibles. Cada ejecución registra las huellas de lo que lee, antes y después, y frena si cambian; los originales externos se guardan byte a byte; `--repetir` compara byte a byte. Una cifra publicada se puede seguir hasta los bytes que la produjeron.
- Tope de costo y trazas (tracing) por ejecución. Cada ejecución con modelo lleva un tope en dólares que `core.llm` aplica antes de llamar a la API, y cada paso queda en `pasos.jsonl` con sus tokens y su costo.
- El criterio de valor, antes de construir. El umbral de la fase 1 (ahorrar al menos el 2 % del costo que depende de la hora) se fijó el 26 nov 2026, antes de escribir los planes, en `evals/energia/criterios_fase_1.yaml`. «No alcanza el umbral» es un resultado válido.
- La planta entra por archivos. Contrato, calendario y equipos en YAML con validación estricta; cada valor numérico lleva su fuente o queda marcado como supuesto. El código recibe la carpeta de la planta; la opción para elegirla desde la terminal llega en la fase 2.

## Estado y hoja de ruta

Construido en este repo:

- Fase 0, fundamentos: planta de referencia, lector de OMIE, datos regulados de 2026, línea de base v1 (semana del 16 al 22 nov 2026), indicadores y gráficos. Ver [`docs/energia/fase-0.md`](docs/energia/fase-0.md).
- Fase 1, rebanada fina (thin slice, una recomendación diaria de punta a punta): planes válidos, emisiones, analista, persona en la puerta, sensibilidad y un set de evaluación de doce casos. Cerrada el 15 dic 2026. Ver [`docs/energia/fase-1.md`](docs/energia/fase-1.md).

Lo que sigue, según la [página del proyecto](https://fernandoquintanaaguero.com/proyectos/laboratorio/planta-abierta/):

- Fase 2, planta completa: todas las líneas y turnos, lotes dentro del turno, batería como escenario e indicadores por unidad producida.
- Fase 3, pronóstico y anomalías: pronóstico del día siguiente (precio y sol) y anomalías por equipo.
- Fase 4, agente analista: modelos mentales del dominio como reglas que se pueden probar y evaluación completa, sin ninguna cifra sin verificar por código.
- Fase 5, producción: ejecución diaria programada, con trazas, tope de gasto y botón de apagado.
- Despliegue en la planta: el sistema corre dentro de la planta, sin que salgan datos de operación.
- Revisión externa: un profesional del sector revisa el método antes de publicar la producción.

La fase 0 está contada en el [Cuaderno 01, «La hora barata no es la del mercado»](https://fernandoquintanaaguero.com/proyectos/laboratorio/planta-abierta/cuadernos/01-la-hora-barata-no-es-la-del-mercado/). La fase 1, en el [Cuaderno 02, «Cuánto aguanta una cámara sin frío»](https://fernandoquintanaaguero.com/proyectos/laboratorio/planta-abierta/cuadernos/02-cuanto-aguanta-una-camara-sin-frio/).

## Empezar

Requisitos: Python 3.12, 3.13 o 3.14 y git. Las pruebas pasan con las tres en macOS, y la integración continua las corre con las tres en Linux en cada push y pull request a `main`. Las dependencias están fijadas en `requirements.txt`.

```
git clone https://github.com/ferquintana84/planta-abierta.git
cd planta-abierta
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -m "not api" -q
```

Las pruebas no necesitan claves ni red. En un clon recién hecho pasan 559 y se saltan 6, que leen ejecuciones reales de `runs/` (fuera de git); las 4 marcadas `api` llaman al modelo y quedan fuera.

Claves. Copiá `.env.example` a `.env` y cargá ahí las que vayas a usar:

- `ANTHROPIC_API_KEY`: solo para el analista y las pruebas `api`.
- `ESIOS_TOKEN`: solo para la primera descarga de emisiones (token personal de Red Eléctrica). Una repetición sobre días ya guardados no consulta la API.

Todo lo demás corre sin claves.

Comandos, en orden. Cada uno crea una carpeta `runs/energia/<fecha>_<nombre>/` con `run.json`, `pasos.jsonl`, `resumen.md` y lo que se indica.

| Paso | Comando (`.venv/bin/python -m …`) | Deja, además | Clave |
|---|---|---|---|
| Bajar precios | `energia.bajar_precios 2026-11-16 2026-11-22` | originales de OMIE byte a byte, `precios_omie.csv`, `fuente.md` | no |
| Línea de base | `energia.linea_base runs/energia/<precios_omie>` | `curva_lunes_a_viernes.csv`, `curva_lunes_a_sabado.csv`, `informe.json`, dos SVG | no |
| Indicadores | `energia.indicadores runs/energia/<linea_base_v1>` | `equipos.csv`, `movible.csv`, `periodos.csv`, `peaje_cargo.csv`, `oportunidad.csv`, `umbral.csv`, `informe.json` | no |
| Planes | `energia.planes runs/energia/<linea_base_v1>` | `movimientos.csv`, `planes.csv`, `rechazados.csv`, `informe.json` | no |
| Emisiones de la red | `energia.emisiones_red 2026-11-16 2026-11-22` | `intensidad_red.csv`, `contraste_redata.csv`, originales de ESIOS y REData, `fuente.md`, `informe.json` | `ESIOS_TOKEN` |
| Emisiones de los planes | `energia.emisiones_planes runs/energia/<planes_fase_1> runs/energia/<emisiones_red>` | `emisiones_planes.csv`, `emisiones_movimientos.csv`, `informe.json` | no |
| Sensibilidad | `energia.sensibilidad runs/energia/<planes_fase_1> runs/energia/<emisiones_red>` | `escenarios.csv`, `curva_horas.csv`, `cruce.csv`, `informe.json`; tarda unos dos minutos | no |
| Analista | `energia.analista runs/energia/<planes_fase_1> runs/energia/<emisiones_planes_fase_1>` | `recomendaciones.csv`, `entradas.json`, `informe.json`, `informe.md` | `ANTHROPIC_API_KEY` |
| Decidir | `energia.decidir runs/energia/<recomendacion_fase_1> --quien "planificador (Nombre, fase 1)"` | `decisiones.csv`, `informe.md`; no escribe en la carpeta de la recomendación | no |

`energia.decidir` es interactivo y lo corre una persona. La evaluación de la fase 1 corre sin claves y sin red, con datos sintéticos y un modelo simulado: `.venv/bin/python -m energia.eval_fase_1`.

Costo del modelo. La única ejecución con modelo registrada, `recomendacion_fase_1` del 10 dic 2026 (siete días, `claude-haiku-5-5`, 10.832 tokens de entrada y 981 de salida), registra en su `run.json` un costo de US$ 0,0016, con un tope de US$ 0,05 por ejecución. Es el costo que calcula el código con la tarifa publicada (`core/config.py`), no una factura.

## Reproducir y verificar

- `--repetir`. `energia.linea_base <precios> --repetir` crea otra ejecución sin pisar la v1 y compara byte a byte los datos: las dos curvas e `informe.json`. El resultado queda en `comparacion.json`.
- Huellas. Cada `informe.json` registra el sha256 de los archivos que leyó: completo para las carpetas de ejecuciones y los precios, los primeros 8 caracteres para la planta y los regulados. Se comprueban con `shasum -a 256 <archivo>`.
- El anexo del Cuaderno 01. Desde un clon, sin red y sin claves:

  ```
  .venv/bin/python -m energia.linea_base tests/energia/datos/linea_base/precios_omie
  shasum -a 256 runs/energia/*_linea_base_v1/curva_*.csv
  ```

  Las dos huellas tienen que ser las que el anexo registra en `indicadores/informe.json`, en `linea_base.huellas`: `2d58d0da…` (lunes a viernes) y `702ce5ea…` (lunes a sábado). El `informe.json` nuevo difiere del anexo en dos valores, que se explican: la huella de `equipos.yaml` (un cambio de solo texto registrado en `plantas/referencia/cambios_texto.yaml`) y la ruta de la carpeta de precios.

Los hashes de commit que citan el anexo y `runs/` son del repo de desarrollo y no están en este. Cómo se verifica sin ellos, y qué cambió en el código desde cada uno: [`docs/energia/procedencia.md`](docs/energia/procedencia.md).

Algunos archivos con huella registrada (`plantas/referencia/*.yaml`, `regulados/2026/*.yaml`) citan el «documento fundacional»: es el documento de diseño del proyecto, que no está en el repo. Esos textos no se cambian porque cambiarlos cambia sus huellas.

## Evaluación

Un set de doce casos de toda la fase 1, en `evals/energia/fase_1.json`, que corre sin claves y sin red, con datos sintéticos y un modelo simulado ([`docs/energia/evaluacion_fase_1.md`](docs/energia/evaluacion_fase_1.md)):

```
.venv/bin/python -m energia.eval_fase_1
```

Resultado en la ejecución del 14 dic 2026 (`runs/energia/2026-12-14_11-57-36_eval_fase_1`): 12 de 12.

| Caso | Qué prueba | 14 dic |
|---|---|---|
| C1 | precios negativos, válidos y sin recortar a 0 | pasa |
| C2 | un día sin precio publicado frena, sin usar el precio de otro día | pasa |
| C3 | un fichero de OMIE con la estructura cambiada frena con un error claro | pasa |
| C4 | una cámara sin margen no tiene plan de corte | pasa |
| C5 | mediodía de temporada alta (P1): el peaje se come la diferencia del mercado | pasa |
| C6 | fin de semana: mismos cortes y ahorro solo del mercado | pasa |
| C7 | carretillas con plomo: una ventana, ahorro 0 y aviso | pasa |
| C8 | repetición byte a byte, salvo el texto del modelo | pasa |
| C9 | un hueco en la serie de emisiones frena, sin rellenar | pasa |
| C10 | el verificador frena dígitos, números en palabras y marcadores que faltan | pasa |
| C11 | el rechazo exige motivo y queda registrado | pasa |
| C12 | con R14 no se propone un corte en turno; sin R14, la persona lo rechaza | pasa |

Los doce casos se rompieron a propósito: son trece roturas, una o dos por caso, cada una un cambio mínimo en el código, en una copia temporal del árbol, y cada una hace fallar su propio caso (`.venv/bin/python -m energia.eval_roturas`; tabla en [`docs/energia/evaluacion_fase_1.md`](docs/energia/evaluacion_fase_1.md#la-rotura-a-propósito)).

## Limitaciones

- Una sola semana: del 16 al 22 nov 2026, sin ningún cuarto de hora en P1, el periodo más caro.
- La inercia de las cámaras no está medida. La subida de 1 °C por hora de corte es un supuesto conservador; la sensibilidad muestra cuánto cambia el resultado con otros valores.
- Una sola planta, la de referencia, armada con datos públicos del sector.
- Datos regulados de 2026 y tarifa 6.1TD, nada más.
- El costo no incluye los servicios de ajuste, los pagos por capacidad ni las pérdidas (pendientes de la fase 2), ni lo que no depende de la hora: término de potencia, impuesto eléctrico, IVA y margen de la comercializadora.
- En la fase 1, la persona en la puerta fue el autor, haciendo de planificador.

## Usar otra planta

Una planta es una carpeta en `plantas/` con tres archivos, que son su contrato de entrada ([`docs/energia/planta.md`](docs/energia/planta.md)):

- `contrato.yaml`: tipo de contrato (hoy, indexado al mercado diario), tarifa (hoy, 6.1TD) y cuánto del consumo anual puede quedar sin asignar a un equipo.
- `calendario.yaml`: turnos por escenario y festivos de producción.
- `equipos.yaml`: la calibración anual (energía, producción e intensidad) y el inventario. Por equipo: potencia y factor de uso; las cámaras, además, superficie, densidad de potencia, consigna, límite legal, holgura y horas máximas de corte; las carretillas, trabajo diario, capacidad útil, cargador y rendimiento de carga.

Para mover cargas hace falta además `flexibilidad.yaml` (cuánto sube la temperatura por hora de corte, piso de preenfriamiento, penalización de energía, espera máxima de la carga). Cada valor numérico lleva su fuente o queda marcado como supuesto, y una clave desconocida es error. Los escenarios de la sensibilidad van en `sensibilidad.yaml`, con la misma regla: cuánto valdría cada hora de corte validada ([`docs/energia/sensibilidad.md`](docs/energia/sensibilidad.md)). La planta de referencia, en `plantas/referencia/`, sirve de plantilla.

Hoy la línea de comandos usa `plantas/referencia`; otra carpeta se pasa por parámetro a `energia.linea_base.calcular()` y `ejecutar()`. Los datos regulados cubren 2026 y la tarifa 6.1TD.

## Fuentes de datos y condiciones de uso

| Fuente | Qué se usa | Condiciones | Página |
|---|---|---|---|
| OMIE | precios del mercado diario, España, por cuarto de hora | aviso legal de OMIE: uso libre respetando el contenido original y citando la fuente | [`omie.md`](docs/energia/omie.md) |
| Red Eléctrica, ESIOS | intensidad de CO₂ y generación en tiempo real, cada 5 minutos | token personal; aviso legal de Red Eléctrica (citar la fuente y la fecha, sin fin comercial) | [`emisiones.md`](docs/energia/emisiones.md) |
| Red Eléctrica, REData | emisiones y generación diarias, para contraste | aviso legal de Red Eléctrica | [`emisiones.md`](docs/energia/emisiones.md) |
| CNMC y BOE | peajes (Resolución de la CNMC de 18 dic 2025), cargos (Orden TED/1524/2025), periodos (Circular 3/2020 de la CNMC) | normas publicadas | `regulados/2026/` |

Qué trae el repo y qué no. Trae doce ficheros originales de OMIE de diez días, byte a byte y con su `FUENTE.md`, porque el aviso de OMIE permite usarlos citando la fuente: los siete de la semana de la v1, sin los que la línea de base no se reproduce sin red, y cinco para las pruebas del lector (los dos cambios de hora de 2026, un día con España y Portugal distintos, y dos días de la semana, uno normal y otro con precios negativos). Trae los datos regulados, que son normas publicadas. No trae ninguna serie de Red Eléctrica: su aviso legal pide autorización para reutilizar los datos fuera de fines informativos, y el token de ESIOS se pidió para uso personal con almacén propio; por eso las pruebas usan respuestas sintéticas con la forma de las reales (`energia/sinteticos.py`) y los originales quedan en `runs/`, fuera de git.

## Cómo se construyó

Con un agente de código (Claude Code) bajo las reglas de [`CLAUDE.md`](CLAUDE.md): primero lectura y plan, cada cambio como diff aprobado por una persona, y el git que escribe en manos de una persona. Dos hooks (comandos que el agente corre antes o después de cada acción) lo hacen cumplir: uno bloquea cualquier acceso al archivo de claves y otro corre las pruebas sin API al terminar cada respuesta.

## Qué no es

- No controla equipos. Recomienda; nada se ejecuta sobre una cámara, una carretilla ni la celda de paletizado, que es un equipo robótico modelado.
- La planta es de referencia, armada con datos públicos del sector; no es ninguna empresa real.
- Las recomendaciones las aprueba o rechaza una persona. No es asesoría energética ni regulatoria.

## Licencia y cómo citar

Apache 2.0: ver [`LICENSE`](LICENSE). Quien redistribuya una obra derivada tiene que conservar el aviso de [`NOTICE`](NOTICE).

Para citarlo, los datos están en [`CITATION.cff`](CITATION.cff) (GitHub los muestra en «Cite this repository»):

> Quintana Agüero, F. (2026). Planta Abierta [software]. https://github.com/ferquintana84/planta-abierta. Licencia Apache 2.0.
