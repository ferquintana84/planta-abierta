# Planes de la fase 1 (nivel A)

Para cada día de la semana de la v1 y con los dos calendarios, el código arma los planes válidos de las cargas con `se_mueve: true` y calcula su ahorro contra la línea de base, cuarto por cuarto, con mercado, peaje y cargo. No hay modelo de lenguaje. Código: `energia/planes.py`.

```
.venv/bin/python -m energia.planes runs/energia/2026-11-27_11-29-11_linea_base_v1
```

Por defecto no hay cortes de cámara en horario de producción (R14). `--permitir-cortes-en-turno` desactiva esa regla.

## Qué lee

- **La carpeta de la v1:** `informe.json` y las dos curvas. No escribe nada en ella y no la recalcula. Toma las huellas de todos sus archivos antes y después, frena si cambian y las deja en el informe.
- **La planta que nombra la v1:** la compara con `energia/huella_planta.comparar`, igual que los indicadores. Si es otra planta, frena. `--planta-distinta CARPETA` corre igual y marca el informe «no publicable».
- **`flexibilidad.yaml`** de la carpeta de la planta: los supuestos de cada carga que se mueve (ver `docs/energia/planta.md`). No forma parte de las huellas de la v1. Su huella queda en el informe.
- **Peajes y cargos** de los archivos que nombra la v1, cruzados con las columnas de la curva.
- **El umbral de valor** de `evals/energia/criterios_fase_1.yaml`.

Los precios y la potencia de cada equipo salen de las columnas de la curva de la v1. La curva de un plan es la de la v1 con solo las columnas de los equipos movidos reemplazadas.

## Movimientos

**Cámara.** Un corte por cámara y por día.

- El corte dura de 1 h a `horas_max_corte_h`, en la grilla de 15 min, a `fraccion_corte × potencia_kw`.
- Lo precede un preenfriamiento pegado, a `fraccion_preenfriamiento × potencia_kw`, hasta reponer la energía del corte más `penalizacion_energia_pct`. El primer cuarto del preenfriamiento queda parcial.
- Preenfriamiento y corte, dentro del día local.

**Carretillas.** La flota como un bloque, como en la v1. El bloque es el perfil de carga de la v1, corrido a otro inicio entre el fin del último turno y el turno siguiente. Un movimiento toca la ventana original y la nueva: la carga de la v1 se borra donde no se repite, así que la energía no cambia (R10). Hasta el paso que agregó R14, un movimiento corrido no borraba la carga original. No afectó a la fase 1, porque con espera 0 la carga no se corre.

## Restricciones

Cada candidato pasa las reglas en orden y el primer rechazo cuenta en `rechazados.csv`.

| Regla | Qué verifica |
|---|---|
| R1 | corte de 1 h a `horas_max_corte_h` |
| R2 | preenfriamiento pegado antes del corte, que repone la energía del corte con su penalización |
| R3 | techo: `consigna_c + subida_corte_c_h × horas ≤ limite_legal_c − holgura_c`, sin crédito por el preenfriamiento |
| R4 | piso: `consigna_c − subida_corte_c_h × horas ≥ temperatura_minima_c` (preenfriamiento simétrico) |
| R5 | preenfriamiento y corte dentro del día local |
| R6 | carretillas llenas al empezar el turno siguiente |
| R7 | carga continua, con el perfil de la v1 (plomo) |
| R8 | la carga empieza en o después del fin del último turno |
| R12 | precios publicados (ver abajo) |
| R13 | la carga empieza a más tardar `horas_max_espera_carga_h` después del fin del turno |
| R14 | ningún cuarto del corte cae en horario de producción, salvo que haya inercia medida en turno |

Sobre cada plan emitido, el código arma la curva completa de 672 cuartos y verifica:

- **R9:** todo lo que no se mueve queda igual a la v1, como texto;
- **R10:** la energía cierra (carretillas igual; cámaras, más su penalización);
- **R11:** la aditividad. El costo de la curva del plan menos el de la v1 es la suma de los ahorros de sus movimientos, por componente.

Si una falla, la ejecución frena.

**Restricción de turno (R14).** Está activa por defecto y es la última regla de las cámaras.

- Mira solo los cuartos del corte (`en_produccion` de la curva). El preenfriamiento puede caer en turno.
- Origen: el 10 dic 2026 la persona rechazó los cinco laborables de la semana porque el corte caía en turno. Con puertas abriéndose, la subida de 1 °C/h no está validada.
- Hoy no hay inercia medida en turno. El código no la lee de ningún archivo: la excepción se pide a mano, con `--permitir-cortes-en-turno` o con `cortes_en_turno=True` en `calcular_con_movimientos`.
- Los laborables conservan los cortes de noche.
- **Registro:** `entrada.cortes_en_turno` en `run.json` dice siempre «prohibidos» o «permitidos». En `informe.json`, la clave `cortes_en_turno` («prohibidos») y R14 en `restricciones` están solo si la regla estuvo activa.
- **Si la clave falta, R14 no se aplicó.** Es el caso de las ejecuciones anteriores a la regla. Por eso, con `--permitir-cortes-en-turno` la ejecución `2026-12-09_18-10-21_planes_fase_1` se reproduce byte a byte.

**Regla de precios (R12).** Es una regla, no un supuesto: solo se usan precios publicados al momento de decidir.

- El mercado diario se publica hacia las 13:00 del día anterior.
- Un corte de cámara usa solo precios de su día.
- La carga de una noche se decide ese día a las 13:00, con los precios de esa noche y de la madrugada siguiente.

## Planes

Por día y escenario:

- `no_mover`: siempre, con ahorro 0;
- `solo_<equipo>`: el mejor movimiento de esa carga, si ahorra más que 0. Si hay empate, el que empieza antes y después el más corto;
- `combinado`: todos esos juntos. Sin ninguno, queda vacío y con ahorro 0.

No hay combinatoria: en la fase 1 el costo es lineal y no hay ninguna restricción que acople las cargas, así que el mejor plan es el mejor movimiento de cada carga. R11 lo verifica.

El ahorro de la carga de una noche se atribuye al día de producción que repone.

## Qué guarda

| Archivo | Una fila por | Columnas |
|---|---|---|
| `movimientos.csv` | movimiento válido | escenario, dia, equipo, movimiento, tipo (corte / carga), inicio_preenfriamiento, inicio, fin (inicio del último cuarto), duracion_h, kwh_movidos, kwh_penalizacion, t_alta_c, t_baja_c, ventana_recortada_por_horizonte, costo_v1_eur y costo_plan_eur (en los cuartos que toca), ahorro_mercado_eur, ahorro_peaje_eur, ahorro_cargo_eur, ahorro_eur |
| `planes.csv` | escenario × día × plan | escenario, dia, plan, movimientos (separados por «;»), kwh_penalizacion, ahorro_mercado_eur, ahorro_peaje_eur, ahorro_cargo_eur, ahorro_eur, costo_v1_dia_eur, ahorro_pct_dia, verificado |
| `rechazados.csv` | escenario × día × equipo × regla | escenario, dia, equipo, regla, candidatos |

`informe.json` tiene:

- las huellas de la v1, la planta (con sus cambios de solo texto) y la flexibilidad con sus parámetros;
- los regulados, el criterio del umbral y la regla de precios;
- `resumen` por escenario: ahorro de la semana (total y por componente), porcentaje del costo de la semana, umbral, `alcanza_umbral` y `texto_umbral`. «No alcanza el umbral» es un resultado válido;
- `por_carga`, por escenario, equipo y día: candidatos, válidos, rechazos por regla y mejor ahorro. Las cámaras suman las duraciones válidas; las carretillas, las ventanas, la holgura y si la ventana quedó recortada por el horizonte de la semana;
- `cortes_en_turno`: «prohibidos», solo con R14 activa;
- `restricciones`: R1 a R14 (R14, solo si está activa), con evaluadas y rechazos, o verificadas y fallidas;
- `avisos`: frases fijas, generadas por regla. Las que afirman algo, como «todo P6» o «iguales en todos los escenarios», se verifican antes de escribirse;
- los supuestos y pendientes de la planta y de la flexibilidad.

## Evaluación

El set `evals/energia/planes_fase_1.json` tiene cinco casos con su respuesta correcta en `metadatos.respuesta`:

- E1: precios negativos;
- E2: cámara sin margen;
- E3: fin de semana y cámaras;
- E4: plomo sin elección;
- E5: repetición byte a byte.

E1 y E3 corren sin R14, porque comparan días que con ella tienen distintos cortes posibles. Cada caso arma su v1 sobre la copia de precios de `tests/energia/datos/linea_base/`. Se corre así:

```
.venv/bin/python -m energia.eval_planes
```

Las mismas comprobaciones están en `tests/energia/test_planes.py`. El set de toda la fase, `evals/energia/fase_1.json`, reusa E1 a E5 (ver `docs/energia/evaluacion_fase_1.md`).

## Pendientes de la fase 2

- **Inercia medida en turno.** R14 impide los cortes en turno. Falta el dato que permita levantarla por cámara, y dónde se declara.
- **Una semana de diciembre** (temporada alta, con P1 en los laborables). La v1 es la semana del 16 al 22 nov, temporada media alta, sin P1. Hay que decidir cómo convive una segunda semana con la línea de base v1: si es otra versión, una línea de base aparte por semana, o una ampliación. Hasta entonces, P1 solo se prueba con datos sintéticos (caso C5).
