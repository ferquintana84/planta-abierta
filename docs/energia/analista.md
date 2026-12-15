# Recomendación diaria de la fase 1: el analista

Para cada día, el código elige un plan con una regla fija, el modelo de lenguaje lo explica en una línea para el planificador, y una persona aprueba o rechaza la recomendación. El modelo no elige ni escribe cifras. Nada se ejecuta sobre un equipo.

Código: `energia/analista.py` y `energia/decidir.py`. Prompt: `prompts/energia/analista_sistema.md`.

```
.venv/bin/python -m energia.analista runs/energia/<planes_fase_1> runs/energia/<emisiones_planes_fase_1>
.venv/bin/python -m energia.decidir runs/energia/<recomendacion_fase_1> --quien "planificador (Nombre, fase 1)"
```

`energia.decidir` es interactivo y lo corre una persona, no Claude Code.

## Qué lee

- **Una ejecución `planes_fase_1` y una `emisiones_planes_fase_1`, las dos terminadas.**
- **La cadena:** el informe de emisiones tiene que nombrar esa misma carpeta de planes y sus huellas tienen que coincidir con las de ahora. Si no, frena antes de llamar al modelo.
- **No recalcula nada:** el rearmado de los planes ya lo verificó `emisiones_planes`.
- **Huellas de las dos carpetas antes y después:** si cambian, frena. Quedan en `run.json` y en el informe.
- **Escenario `lunes_a_viernes`** (el `escenario_base` de la planta), los 7 días de la semana: las cámaras funcionan todos los días. En `lunes_a_sabado` los planes tienen los mismos euros y kg; ese escenario queda solo en los informes de planes y de emisiones.

## Regla de elección (código)

El objetivo es el costo y las emisiones se informan:

- se elige el plan de mayor ahorro en euros del día;
- con empate, `no_mover`;
- si ningún plan ahorra, `no_mover`.

Dos planes con los mismos movimientos son el mismo plan y no cuentan como empate. Pasa con `combinado` cuando una sola carga ahorra: queda el `solo_` de esa carga.

## Qué recibe el modelo

**Sistema:** el prompt versionado. Tiene la tarea, la lista de marcadores con su significado y las reglas.

**Usuario, un mensaje por día y sin ninguna cifra:**

- el nombre del día;
- el plan elegido y por qué lo eligió el código;
- qué hace el plan, con los nombres de las cámaras de `etiquetas.yaml`;
- si emite más, menos o lo mismo que la línea de base;
- los otros planes del día;
- los marcadores disponibles para ese plan.

Salida pedida: `{"plantilla": "<una línea con marcadores>"}`, validada con un esquema JSON (una línea, de 10 a 300 caracteres). Modelo `MODELO_BARATO` (Haiku), esfuerzo `low`, `max_tokens` 2048.

## Marcadores

El código los reemplaza con las cifras del plan elegido, copiadas de las filas de origen:

| Marcador | Valor | Fuente |
|---|---|---|
| `{dia}` | «miércoles 18 nov» | el día |
| `{ahorro_eur}` | «1,40 €» | `planes.csv ahorro_eur`, 2 decimales |
| `{ahorro_pct}` | «0,23 %» | `planes.csv ahorro_pct_dia`, 2 decimales |
| `{costo_dia}` | «599,62 €» | `planes.csv costo_v1_dia_eur`, 2 decimales |
| `{kg_co2}` | «emite 0,325 kg CO₂ más que la línea de base» | `emisiones_planes.csv texto`, tal cual |
| `{hora_corte}`, `{duracion_corte}`, `{hora_preenfriamiento}` | «06:45», «1 h», «05:30» | `movimientos.csv`, solo si son iguales en todas las cámaras del plan |
| `{hora_carga}` | «22:00» | `movimientos.csv`, si el plan mueve una carga |

`{kg_co2}` es la frase entera que generó el código de emisiones. Así el sentido (emite más o ahorra) no depende del modelo.

## Verificación

Cada intento pasa por estos controles, en orden:

1. **El esquema** (`core.llm`).
2. **El verificador** (`verificar`). Rechaza si encuentra:
   - un marcador desconocido o no disponible para ese plan;
   - una llave suelta;
   - cualquier carácter numérico de Unicode fuera de los marcadores y de `CO₂`/`CO2` (dígitos, `½`, `²`, dígitos de otras escrituras);
   - una palabra de la lista cerrada de números en palabras (dos, tres… mil, doble, mitad, docena…). Se aceptan `un`, `una`, `uno`, `medio`, `media`, `cuarto`, `primero` y `segundo`, que en español son artículos o tienen otro sentido.
3. **Si el plan emite más CO₂ que la línea de base:** la plantilla tiene que usar `{ahorro_eur}` y `{kg_co2}`. El choque se dice con la diferencia en euros y en kg.

**Un reintento por día, por cualquier causa,** con el mismo pedido. Después, el día queda `no_sale`, con el motivo de cada intento. `TopeDeCostoAlcanzado` corta: el día en curso queda `cortado` y los que faltan, `no_corrido`, y la ejecución cierra terminada, con informe. Un error de la API después de los reintentos de `core.llm`, o cualquier otra falla que no es del modelo, deja la ejecución fallida, no «no sale». El paso `<dia>/resultado` queda fallido, y el error (`FallaEnDia`) empieza con el día en que falló.

**Tope:** US$ 0,05 por ejecución (`tope_usd` de la `Corrida`, aplicado por `core.llm`). El gasto del mes se ve con `python -m core.gasto`.

## Qué guarda

| Archivo | Contenido |
|---|---|
| `recomendaciones.csv` | escenario, dia, plan, motivo_eleccion, estado (sale / no_sale / cortado / no_corrido), intentos, motivo, texto (con las cifras ya reemplazadas), plantilla (tal como la devolvió el modelo), y las cifras de origen del plan copiadas como texto: movimientos, costo_v1_dia_eur, ahorro_eur, ahorro_pct_dia, kg_v1_dia, ahorro_kg, sentido, texto_co2, nota_kg |
| `entradas.json` | por día: el plan, el mensaje exacto que recibió el modelo, los valores de los marcadores y los exigidos |
| `informe.json` / `informe.md` | las huellas de origen, la regla, el prompt y su versión, el modelo, el esfuerzo, el tope y el costo, la tabla por día, el resumen semanal, la nota de los kg, la frase «recomendación, no orden» y la decisión de la persona: pendiente |

**Resumen semanal (código, no modelo):** el ahorro de los planes elegidos en la semana, su porcentaje del costo de la semana, el umbral de `criterios_fase_1.yaml` y «alcanza / no alcanza el umbral», más los kg CO₂. Si se elige el combinado todos los días, euros y kg tienen que cerrar con los resúmenes de las ejecuciones de origen; si no, frena.

## Persona en la puerta

`energia.decidir` abre su propia ejecución, `decision_recomendacion_fase_1`, y **no escribe nada en la carpeta de la recomendación**. Toma sus huellas antes y después.

- `--quien` es obligatorio: texto libre con el rol, por ejemplo «planificador (Nombre, fase 1)».
- Por cada día que sale, muestra la explicación y las cifras de origen, y pide `a` (aprueba) o `r` (rechaza). **El rechazo pide motivo obligatorio.**
- Los días que no salieron quedan «sin recomendación».
- Cada decisión es un paso `<dia>/decision`, escrito apenas se toma.
- Guarda `decisiones.csv` e `informe.md`, con el resumen semanal y la nota de los kg.

## Pruebas

En `tests/energia/test_analista.py`, con cliente simulado y ejecuciones de origen sintéticas:

- elección, empate y planes iguales;
- el verificador, caso por caso;
- una cifra escrita sale rechazada;
- un formato roto se reintenta y después no sale;
- `no_mover` es válido;
- falta `{kg_co2}` o `{ahorro_eur}` en un día que emite más;
- una falla de la API deja la ejecución fallida y dice el día;
- cadena rota sin llamar al modelo;
- tope;
- ninguna cifra en euros ni en kg cambia respecto del origen, también sobre las ejecuciones reales si están en `runs/`;
- `decidir`.

Dos pruebas marcadas `api` llaman al modelo con un tope de US$ 0,01.
