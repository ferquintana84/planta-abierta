# Fase 1 · Rebanada fina

Cerrada el 15 dic 2026.

## Qué problema resuelve

La fase 0 dejó la vara: cuánto consume y cuánto cuesta la planta cuarto de hora por cuarto de hora. La fase 1 recorre una vez el camino entero, de los datos abiertos a la decisión de una persona, con una sola recomendación por día: qué cámara cortar, a qué hora y cuánto se ahorra, en euros y en kg de CO₂. La pregunta no era solo si ahorra, sino si se puede confiar en cada cifra que llega al planificador y si el planificador puede frenar lo que no le cierra.

## Cómo funciona

1. Planes válidos, por código. Sobre la línea de base v1 se arman los cortes de frío de las tres cámaras, con su preenfriamiento, y el corrimiento de la carga de las carretillas. Cada plan pasa por catorce restricciones, de R1 a R14: techo y piso de temperatura con límite legal y holgura, energía que cierra, solo precios ya publicados al momento de decidir y, desde R14, ningún corte en horario de producción.
2. Emisiones de la red. La intensidad de CO₂ de la red peninsular sale de ESIOS cuarto a cuarto y se contrasta con REData; cada plan suma sus kg de CO₂ frente a la línea de base. Un hueco en la serie frena la ejecución, no se rellena.
3. Elección, por código. El plan del día es el de mayor ahorro en euros; con empate o sin ahorro, no se mueve nada.
4. Analista con marcadores. El modelo escribe una línea para el planificador con marcadores (`{ahorro_eur}`, `{kg_co2}`, `{hora_corte}`…) y el código los reemplaza con las cifras de origen.
5. Verificador. Rechaza la línea si trae un dígito, un número en palabras o un marcador que no corresponde. Hay un reintento; si vuelve a fallar, ese día sale sin recomendación.
6. Persona en la puerta. `energia.decidir` muestra cada día y pide aprobar o rechazar; el rechazo exige motivo y queda en su propia ejecución, sin tocar la de la recomendación.
7. Sensibilidad. Una ejecución aparte calcula cuánto valdría cada hora de corte validada y cuántas harían falta para el umbral, con y sin R14.
8. Set de evaluación. Doce casos que recorren toda la fase, sin API y sin red.

```
línea de base v1 ──> planes válidos (14 restricciones) ──> kg de CO₂ (ESIOS, contraste con REData)
                              │                                   │
                              └──> sensibilidad                   v
                                                    elección (código, regla fija)
                                                                  v
                                       una línea con marcadores (modelo) ──> verificador (código)
                                                                  v
                                       persona: aprueba o rechaza, con motivo ──> decisiones.csv
```

Lo que salió, en la semana del 16 al 22 nov 2026 con el calendario de lunes a viernes:

- Los planes que eligió el código los siete días ahorran 14,46 €, el 0,24 % del costo de la semana, y 0,93 kg de CO₂ (`runs/energia/2026-12-10_10-47-55_recomendacion_fase_1`).
- La persona aprobó los dos días del fin de semana, que suman 5,00 €, y rechazó los cinco laborables, todos por el mismo motivo: «corte en horario de producción: con puertas abriéndose, la subida de 1 °C/h no está validada; sin dato de inercia en turno no lo apruebo» (`runs/energia/2026-12-10_10-52-17_decision_recomendacion_fase_1`).
- Con R14, la restricción que salió de esos rechazos, el mismo caso base ahorra 6,05 € (`runs/energia/2026-12-14_12-54-27_sensibilidad_fase_1`, escenario `base`).
- La sensibilidad, en la misma ejecución y con el mismo calendario: con R14 no alcanza el umbral con ninguna duración de corte de 1 a 8 h: el máximo es 52,57 € con las cámaras y, sumando las carretillas de litio, 71,38 € sin la carga del viernes con la ventana recortada (88,29 € contándola). Sin R14, las cámaras solas lo alcanzan con 5 h validadas (118,47 €, siete céntimos por encima del umbral), y con las carretillas de litio, con 4,25 h sin contar la carga del día con la ventana recortada. Son escenarios con supuestos, no ahorro.

## Qué decidí y qué descarté

- Decidí que el código elija el plan con una regla fija y que el modelo solo escriba la línea, con marcadores. Descarté que el modelo elija o que escriba una cifra: una alucinación no puede convertirse en un ahorro (margen de seguridad).
- Decidí un verificador con un solo reintento. Descarté reintentar hasta que pase: un día sin recomendación es mejor que una línea que pasó por insistencia (margen de seguridad).
- Decidí que el motivo del rechazo sea obligatorio. Los cinco rechazos del 10 dic se convirtieron en un caso de evaluación (C12) y en una restricción (R14), y el sistema dejó de proponer lo que la persona ya había frenado (ciclos de realimentación).
- Decidí dejar R14 activa por defecto aunque baje el ahorro de 14,46 € a 6,05 €. Lo que se pierde es lo que la persona no iba a aprobar sin un dato de inercia en turno (costo de oportunidad).
- Decidí no bajar la subida de 1 °C por hora sin medirla. En su lugar, la sensibilidad dice cuánto valdría cada hora validada: el dato que falta es la inercia de las cámaras, y es lo primero que hay que medir (cuello de botella).
- Decidí fijar el umbral del 2 % el 26 nov 2026, antes de escribir los planes, y no moverlo después de ver el 0,24 %. «No alcanza el umbral» es un resultado válido (incentivos).

## Cómo sé que está terminada

- El criterio estaba escrito antes: ahorrar el 2 % del costo de la semana, 118,40 €, en `evals/energia/criterios_fase_1.yaml`. Contra él, 14,46 € (0,24 %) no alcanza, y lo declaro así.
- Los doce casos del set pasan en la ejecución `runs/energia/2026-12-14_11-57-36_eval_fase_1`, 12 de 12, sin API y sin red.
- La reproducción byte a byte está probada: C8 repite planes, emisiones y recomendación (salvo el texto del modelo), y los gráficos del Cuaderno 02 salieron iguales byte a byte en dos ejecuciones (`2026-12-14_16-00-47` y `2026-12-14_17-05-28`).
- La decisión de la persona quedó registrada, día por día y con su motivo, en `runs/energia/2026-12-10_10-52-17_decision_recomendacion_fase_1`.

Paso del harness: reglas en código y verificador antes de que una cifra llegue a una persona (guardrails), una persona que aprueba o rechaza con motivo (human in the loop), trazas por ejecución (tracing) y un set de doce casos que se corre sin API (eval sets).
