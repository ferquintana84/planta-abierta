# Emisiones de CO₂ de la red y de los planes de la fase 1

El criterio de la fase 1 pide informar el ahorro en kilos de CO₂ contra la línea de base. Las emisiones de cada cuarto de hora son la energía del cuarto por la intensidad de carbono **media** de la red peninsular en ese cuarto, **no la marginal**.

Son dos ejecuciones, sin modelo de lenguaje:

```
.venv/bin/python -m energia.emisiones_red 2026-11-16 2026-11-22
.venv/bin/python -m energia.emisiones_planes runs/energia/2026-12-09_18-10-21_planes_fase_1 runs/energia/<emisiones_red>
```

Código: `energia/esios.py`, `energia/redata.py`, `energia/emisiones_red.py` y `energia/emisiones_planes.py`. Todo lo de esta página se verificó el 9 dic 2026.

## Fuente: ESIOS (Red Eléctrica)

API: `https://api.esios.ree.es/indicators/<id>`, solo GET.

- **Token:** va en la cabecera `x-api-key`, con `Accept: application/json; application/vnd.esios-api-v1+json` (documentación pública de la API de ESIOS).
- **Cómo se obtiene:** `ESIOS_TOKEN` en el archivo de claves de la raíz. `core.config` lo carga al importarse, igual que la clave de Anthropic.
- **Registro:** el token no se imprime ni se escribe. `core.descarga` no registra cabeceras.

| id | Nombre en ESIOS | Magnitud | Uso |
|---|---|---|---|
| 10355 | CO2 Asociado Generación T.Real | «tCO2/MW» | intensidad |
| 10351 | Generación T.Real renovable (Península) | Potencia (MW) | ponderación |
| 10352 | Generación T.Real no renovable (Península) | Potencia (MW) | ponderación |
| 547 | Generación T.Real carbón | Potencia (MW) | solo control del carbón |

Los cuatro vienen cada 5 minutos («Cinco minutos»), con geo 8741 «Península». La descripción de 10355 en el catálogo dice: «CO2 asociado a la generación medida en tiempo real. Publicación: cada 10 minutos con la información de las tres últimas horas del día D-1 hasta la hora actual del día D.»

Cada valor trae `value`, `datetime` (con zona), `datetime_utc`, `tz_time`, `geo_id` y `geo_name`. Un día normal tiene 288 valores. Los días de cambio de hora tienen 276 o 300, según la duración real del día en Europe/Madrid.

El lector frena con `RespuestaEsiosInvalida` si cambia:

- el id, el nombre, la magnitud, el tiempo o el geo;
- un valor no numérico o negativo;
- una fecha sin zona;
- un instante repetido o fuera del rango;
- una respuesta que no es JSON o es una página HTML.

Si falta un valor de 5 minutos, frena con `SerieEsiosIncompleta`. **Nunca rellena ni interpola.**

### Método

Intensidad de cada cuarto: el promedio de los tres valores de 5 minutos de 10355, ponderado por la generación 10351 + 10352 de cada valor, en kg CO₂/MWh. Queda alineada con los cuartos de la curva de la v1.

La media diaria se pondera igual. La media simple no sirve: en la semana del 16 al 22 nov da hasta 4 kg/MWh más que la ponderada.

**Supuesto no verificado:** ESIOS no documenta sobre qué generación calcula 10355. Se supone que es la generación T.Real de la península (10351 + 10352), la misma con la que se pondera. El informe lo declara.

## Contraste: REData (Red Eléctrica)

API: `https://apidatos.ree.es/es/datos/<widget>`, solo GET, sin clave. Widgets diarios de la península:

- `generacion/no-renovables-detalle-emisiones-CO2`;
- `generacion/estructura-generacion`.

Ambos con `geo_limit=peninsular` y `geo_ids=8741`. Con `time_trunc=hour`, REData contesta HTTP 400: «El parámetro geo_limit peninsular no admite el parámetro time_trunc hour para este widget». Por eso REData sirve para contrastar y no como fuente horaria.

- `tCO2 eq./MWh` = `Total tCO2 eq.` ÷ `Generación total`, del mismo día. El lector lo verifica, igual que que el total sea la suma de sus series (tolerancia relativa 1e-6). Si no cierra, frena con `SerieRedataIncoherente`.
- REData omite puntos en lugar de traerlos en cero. A las series obligatorias (`Total tCO2 eq.`, `tCO2 eq./MWh` y `Generación total`) no les puede faltar ningún día: si falta, `SerieRedataIncompleta`.
- El informe trae, día por día, la intensidad media de ESIOS, el factor de REData y la diferencia en %. **No hay margen que frene.**
- Toda cifra en kg lleva este texto fijo, generado por código: «intensidad media en tiempo real de ESIOS (Red Eléctrica); la serie consolidada de REData difiere entre X % y Y % por día en esta semana», con X e Y calculados.

## Carbón

En la semana del 16 al 22 nov, ESIOS en tiempo real (547) da 0 MW. REData trae generación de carbón del 19 al 22 sin emisiones de carbón, y su total de emisiones no la incluye.

El informe lo dice en un aviso fijo con las dos cifras: el mínimo y el máximo de ESIOS en MW, y el mínimo y el máximo diario de REData en MWh. No se rellena nada.

## Almacén

- Cada ejecución `emisiones_red` guarda byte a byte los originales que usa, en `runs/` (fuera de git): `original_esios_<id>_<desde>_<hasta>.json` y `original_redata_<emisiones|generacion>_<desde>_<hasta>.json`. Cada uno con su huella en `fuente.md` y en el informe.
- **Pide solo lo que falta.** Para cada serie y cada día, toma el original más nuevo de una ejecución `emisiones_red` terminada que cubre ese día. Lo vuelve a validar y lo copia a la carpeta nueva. Los días que faltan los baja en un solo pedido, del primero al último que falta. Una repetición idéntica no hace ninguna consulta y no necesita el token.
- Consecuencia: si Red Eléctrica revisa un día ya guardado, la revisión no entra sola (ver pendientes).

## emisiones_planes_fase_1

Se apoya en una ejecución `planes_fase_1` ya publicada y no escribe ninguna cifra en euros.

- **Rearma los planes** con `energia.planes.calcular_con_movimientos`. Si `movimientos.csv`, `planes.csv`, `rechazados.csv` o `informe.json` rearmados no coinciden como texto con los publicados, frena.
- **R14 (no cortar en turno):** rearma con el mismo estado que la ejecución de planes, leído de `cortes_en_turno` en su informe. Si la clave falta, como en las ejecuciones anteriores a R14, la toma como inactiva y no frena.
- **Huellas:** toma las de la carpeta de planes, la de la v1 y la de `emisiones_red` antes y después.
- **Cobertura:** cada cuarto de la curva de la v1 tiene que tener intensidad. Si falta uno, frena.
- **Cálculo:** emisiones de un cuarto = kWh / 1000 × intensidad. El ahorro en kg de un movimiento es la diferencia en los cuartos que toca. El ahorro de un plan es la suma de sus movimientos y se atribuye al día del plan, como en los euros. La curva completa del combinado de la semana tiene que cerrar con la suma de sus movimientos.
- **Archivos:**
  - `emisiones_planes.csv`: escenario, dia, plan, movimientos, kg_v1_dia, kg_plan_dia, ahorro_kg, ahorro_pct_dia, sentido, texto y nota_kg;
  - `emisiones_movimientos.csv`: escenario, dia, equipo, movimiento, kg_v1, kg_plan, ahorro_kg, sentido y nota_kg;
  - `informe.json`: el resumen de la semana por escenario.
- **Ahorro negativo:** puede pasar (el plan emite más que la línea de base) y se dice: `sentido` = «emite más» y el texto «emite X kg CO₂ más que la línea de base».

## Condiciones de uso

**Red Eléctrica** (https://www.ree.es/es/aviso-legal, punto 5.1): se puede publicar o «crear materiales corporativos o académicos siempre que sea con fines informativos y no con finalidad comercial», con estas condiciones:

- «I. Mencionar de forma clara y explícita a la Sociedad como fuente de la información y de los datos.»
- «II. No alterar ni desnaturalizar el sentido de la información ni de los datos.»
- «III. Mencionar la fecha de la última actualización de la información y los datos.»
- «IV. En ningún caso se autoriza la utilización de logotipos …»

Fuera de esos supuestos, el aviso prohíbe «la reproducción, … extracción, reutilización …» sin autorización escrita.

**ESIOS:** no se encontró un aviso legal propio. Se buscó en la web, y las páginas esios.ree.es/es/aviso-legal y esios.ree.es/es/pagina/api se arman con JavaScript y no muestran texto. Se aplican las condiciones con que se pidió el token (uso personal, datos en almacén propio, consultas responsables), anotadas en el documento de diseño del proyecto (no incluido en el repo), y el aviso legal de Red Eléctrica.

Por eso:

- los originales quedan solo en `runs/`;
- las pruebas (`tests/energia/test_emisiones.py`) y la evaluación de la fase 1 usan respuestas sintéticas con la forma de las reales (`energia/sinteticos.py`), y ninguna serie real va al repo;
- los informes citan a Red Eléctrica, ESIOS y REData con la fecha de última actualización. REData publica `last-update`; ESIOS no publica una, así que vale la fecha de la ejecución.

## Pendientes

- **Respaldo con factores por tecnología**, derivados de REData para cada día (nunca la tabla de la metodología de 2021): sin implementar. ESIOS no publica la cogeneración peninsular en tiempo real; solo la de los sistemas no peninsulares (1755).
- **Consulta a Red Eléctrica sobre el carbón** de la semana del 16 al 22 nov.
- **Verificar sobre qué generación se calcula 10355** y si incluye intercambios internacionales.
- **Volver a pedir días revisados (fase 5):** cómo hacer entrar una revisión de Red Eléctrica sobre días ya guardados en el almacén.
