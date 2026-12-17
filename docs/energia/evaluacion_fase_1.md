# Evaluación de la fase 1

Un set único, `evals/energia/fase_1.json`, con doce casos de toda la fase: precios, línea de base, planes, emisiones, analista y persona en la puerta. Cada caso trae su respuesta correcta en `metadatos.respuesta`. Ejecutor: `energia/eval_fase_1.py`, sobre `core.evaluacion`.

```
.venv/bin/python -m energia.eval_fase_1
```

- **Sin API y sin red.** El analista corre con un cliente simulado. OMIE, ESIOS y REData salen de `energia/sinteticos.py`, con la forma de las respuestas reales; ninguna serie real.
- **Ejecuciones de cada caso, en una carpeta temporal.** Precios, planes, emisiones, recomendación y decisión se abren en una carpeta que se borra al terminar el caso. En `runs/energia/` queda solo la ejecución `eval_fase_1`, con `informe.json` e `informe.md`: resultado por caso, el detalle de lo comprobado y la diferencia contra la ejecución anterior del set.
- **Un error inesperado no corta la evaluación:** el caso no cumple y el detalle dice el error.
- **Una repetición por caso.** La repetición se prueba adentro de C8.
- La salida por consola dice, caso por caso, pasa, falla o conocido.

## Casos

| Caso | Qué comprueba | Cómo |
|---|---|---|
| C1 | precios negativos al mediodía, válidos y sin recortar a 0 | reusa E1 de `planes_fase_1` |
| C2 | día sin precio publicado: ni plan ni recomendación con el precio de otro día | OMIE sintético sin el 19 nov en el listado; después, un CSV de precios sin ese día |
| C3 | fichero de OMIE con la estructura cambiada: el lector frena con un error claro | cinco cambios sobre un marginalpdbc sintético, y uno en una ejecución de precios |
| C4 | cámara sin margen para el corte: no hay plan de corte | reusa E2 |
| C5 | mediodía de un laborable de temporada alta (P1): mercado + peaje + cargo, y no se mueve consumo al mediodía cuando el peaje se come la diferencia del mercado | sin R14; semana sintética del 14 al 20 dic 2026 con los peajes y cargos de `regulados/2026` |
| C6 | fin de semana: mismos cortes de cámara y ahorro solo del mercado | reusa E3 |
| C7 | carretillas con plomo: una ventana, ahorro 0 y aviso con la fuente | reusa E4 |
| C8 | repetición byte a byte en planes, emisiones y recomendación, salvo el texto del modelo | reusa E5 y suma dos ejecuciones de emisiones y dos de recomendación |
| C9 | hora con hueco en la serie de emisiones: se declara y frena, sin rellenar | ESIOS sintético sin una hora; después, una intensidad sin esos cuatro cuartos |
| C10 | verificador del analista | un dígito, una cifra en palabras y un día que emite más sin `{ahorro_eur}` o sin `{kg_co2}` no salen; `no_mover` sale |
| C11 | persona en la puerta | el rechazo pide motivo y queda en la ejecución de decisión, sin tocar la carpeta de la recomendación |
| C12 | corte de cámara en horario de producción: con R14 no se propone; sin R14, la persona lo rechaza | ver abajo |

Los casos que reusan uno de `planes_fase_1` corren su misma comprobación (`energia.eval_planes.correr_caso`). En ese set, E1 y E3 corren sin R14.

## C12: corte en turno

Sale de los rechazos del 10 dic 2026 (`runs/energia/2026-12-10_10-52-17_decision_recomendacion_fase_1`): cinco laborables con un corte de cámara en turno, rechazados con el motivo «corte en horario de producción: con puertas abriéndose, la subida de 1 °C/h no está validada; sin dato de inercia en turno no lo apruebo».

Con la semana sintética de C5 y la cadena completa, comprueba dos partes:

- **Con R14, el valor por defecto** (`planes.ejecutar()` sin el argumento): quedan cortes válidos fuera de turno, ninguno cae en horario de producción y ninguna recomendación propone uno.
- **Con R14 desactivada** (`cortes_en_turno=True`): el sistema los propone y la persona los rechaza con motivo, que queda en `decisiones.csv`.

Hasta que se agregó R14, el caso se llamaba `C12_corte_en_turno_conocido_fase_2` y figuraba como conocido: el sistema proponía el corte y la persona lo frenaba. El campo informativo `conocido` sigue en el set, hoy vacío en los doce casos. R14 está en `docs/energia/planes.md`.

## La rotura a propósito

Un caso que no falla cuando se rompe lo que protege no protege nada. Para cada caso, `energia/eval_roturas.py` hace uno o más cambios mínimos en el código, cada uno en una copia temporal del árbol y nunca en el repo, corre `energia.eval_fase_1` en la copia y comprueba que ese caso falla. Antes corre un control sin rotura: en la copia tienen que pasar los doce.

```
.venv/bin/python -m energia.eval_roturas
```

Tarda unos 30 s. No usa claves ni red. Deja su ejecución `eval_roturas_fase_1` en `runs/energia/`: `roturas.csv` con la tabla, un paso por el control y otro por cada rotura, y la versión del código. Lo que corre dentro de cada copia queda en la copia. Copia el árbol de trabajo tal como está, también lo que no tiene commit, sin `.git`, `.venv`, `runs/` ni el archivo de claves. Sale con error si el control no pasa o si algún caso no falla con su rotura.

Resultado del 15 dic 2026, con Python 3.14:

| Caso | Qué se rompe | Dónde | Falla el caso | Fallan además |
|---|---|---|---|---|
| C1 | el costo recorta a 0 los precios negativos | `energia/linea_base.py` | sí | ninguno |
| C2 | un día que no figura en el listado de OMIE se salta en silencio | `energia/bajar_precios.py` | sí | ninguno |
| C3 | el lector acepta un encabezado distinto de 'MARGINALPDBC;' | `energia/omie.py` | sí | ninguno |
| C4 | el techo de temperatura (R3) no descuenta la holgura | `energia/planes.py` | sí | C5 |
| C5 | el plan del día elige y filtra los movimientos por el ahorro de mercado, sin peaje ni cargo | `energia/planes.py` | sí | C12 |
| C6 | el sábado se trata como laborable en los periodos tarifarios | `energia/periodos.py` | sí | ninguno |
| C7 | la espera máxima de la carga (R13) admite un cuarto de más | `energia/planes.py` | sí | ninguno |
| C8 | informe.json de los planes lleva la hora del cálculo | `energia/planes.py` | sí | C9, C12 |
| C9 | ESIOS rellena los valores de 5 minutos que faltan con el anterior | `energia/esios.py` | sí | ninguno |
| C10 | el verificador deja pasar números en palabras | `energia/analista.py` | sí | ninguno |
| C11 | el rechazo acepta un motivo vacío | `energia/decidir.py` | sí | ninguno |
| C12 | R14 mira solo el primer cuarto del corte | `energia/planes.py` | sí | ninguno |
| C12 | planes.ejecutar() corre sin R14 por defecto | `energia/planes.py` | sí | ninguno |

- **Cada caso falla por su propia comprobación,** no por un error inesperado: el detalle de cada uno dice lo que el caso vigila (por ejemplo, C2: «la ejecución de precios terminó sin el 2026-11-19»).
- **«Fallan además»** son otros casos que la misma rotura alcanza. C8 arrastra a C9 y C12 porque `energia.emisiones_planes` rearma los planes y frena si su `informe.json` no coincide como texto.
- **C5 tiene otra barrera antes.** Si los planes calculan el ahorro sin peaje ni cargo, la verificación R11 de `energia.planes` frena primero y C5 no llega a comprobar nada. Por eso su rotura cambia la elección del plan del día, que pasa R9 a R11.
- **C2 protege también la línea de base:** con una línea de base que no frena por un hueco en los precios, C2 falla («la línea de base se calculó con un día faltante»).
- **El valor por defecto de R14 lo protege C12.** Hasta el 15 dic 2026, C12 llamaba a `planes.ejecutar()` con `cortes_en_turno=False` explícito, y con el valor por defecto cambiado a sin R14 pasaban los doce casos y las pruebas. Desde entonces la parte con R14 llama sin el argumento, y esa rotura, la segunda de C12, la hace fallar.

## Pendientes de la fase 5

C2 alcanza para la fase 1: nunca se recomienda con el precio de otro día. Hoy, como la fase 1 corre por lotes sobre una semana cerrada, un día sin precio frena la semana entera.

- **Con la ejecución diaria, un día sin precio frena solo ese día.** Los otros días siguen con sus propios precios.
- **Control de la hora real de publicación de OMIE.** Hoy la regla de precios supone que el mercado diario se publica hacia las 13:00 del día anterior, y no se controla a qué hora se publicó de verdad.

## Pruebas

`tests/energia/test_eval_fase_1.py` valida el set y corre los casos propios (C2, C3, C5 y C8 a C12) con la misma función. C1, C4, C6 y C7 ya se corren en `tests/energia/test_planes.py`. `tests/energia/test_eval_roturas.py` comprueba que la tabla de roturas sigue aplicando: al menos una por caso, y cada texto a romper una sola vez en su archivo. También que la ejecución guarda su tabla y que sale con error cuando corresponde, con los resultados simulados.
