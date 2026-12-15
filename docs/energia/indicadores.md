# Indicadores de la línea de base v1

Toda cifra del Cuaderno 01 sale de una ejecución `indicadores_linea_base_v1`. Código: `energia/indicadores.py`.

```
.venv/bin/python -m energia.indicadores runs/energia/2026-11-27_11-29-11_linea_base_v1
```

## Qué lee

- **La carpeta de la v1:** `informe.json` y las dos curvas. No escribe nada en ella. Toma las huellas de todos sus archivos antes y después, frena si cambian y las deja en el informe.
- **La planta que nombra la v1:** de ahí sale qué equipos se pueden mover (campo `se_mueve` de `equipos.yaml`). Si la planta cambió desde la v1 (otras huellas), **frena**: la curva de la v1 se calculó con esa planta, y mezclar versiones da una cifra que no es de ninguna.
  - Excepción: un cambio de solo texto registrado en `cambios_texto.yaml` de la carpeta de la planta (ver `docs/energia/planta.md`). Se acepta si la huella nueva es la del registro para la huella de la v1 y si el código comprueba que la huella de valores coincide; si no, frena igual. El informe lo deja en `planta.cambios_texto`, y `igual_a_la_linea_base` pasa a querer decir «iguales en valores».
  - Para probar un cambio, por ejemplo de `se_mueve`, está `--planta-distinta CARPETA`. El informe queda marcado `"publicable": false` y `"marca": "no publicable: planta distinta de la línea de base"`, y la decisión empieza con esa marca.
- **Peajes y cargos** de los archivos que nombra la v1. Se cruzan con las columnas `peaje_eur_kwh` y `cargo_eur_kwh` de la curva, y si no coinciden es error.
- **El umbral de valor**, de `evals/energia/criterios_fase_1.yaml`: `umbral_valor_pct: 2`, con la fuente «documento fundacional, sección 7.3, decidido el 26 nov 2026», que remite al documento de diseño del proyecto, no incluido en el repo. Su estado es "provisional, criterio propio del proyecto".

## Cómo se calcula

- **Costo por equipo:** en cada cuarto, la energía del equipo × (OMIE / 1000 + peaje + cargo), separado en mercado, peaje y cargo. Como el costo es lineal en la energía, la suma de los equipos y el resto da el total de la v1, con una diferencia menor a 1e-3 por los 6 decimales de los CSV.
- **Se mueve / no se mueve:** "se mueve" son los equipos con `se_mueve: true`. "No se mueve" es el resto de los equipos más el resto sin asignar, que no es un equipo.
- **Por periodo:** siempre las seis filas, P1 a P6, aunque alguna dé 0. En noviembre no hay P1, P4 ni P5.
- **Peaje + cargo por periodo,** en €/MWh, y su diferencia con P6.
- **Costo de oportunidad:** por día, el **cuarto de hora** con OMIE más bajo y el de precio total (con peaje y cargo) más bajo. Si hay empate, se toma el primero en el tiempo. `coinciden` dice si son el mismo cuarto. Los precios son iguales en los dos escenarios.
- **Umbral:** `umbral_eur = umbral_valor_pct / 100 × costo de la semana`. `ahorro_necesario_pct = umbral_eur / costo de lo que se mueve × 100`: el porcentaje de su propio costo que tendrían que ahorrar las cargas que se pueden mover.

## Columnas de los CSV, para rehacer los gráficos

Los números van con 6 decimales y los porcentajes, sobre el total de la semana del mismo escenario.

| Archivo | Una fila por | Columnas |
|---|---|---|
| `equipos.csv` | escenario × equipo, más el resto | escenario, equipo, se_mueve (sí / no / no es equipo), energia_kwh, energia_pct, mercado_eur, peaje_eur, cargo_eur, costo_eur, costo_pct |
| `movible.csv` | escenario × grupo | escenario, grupo (se mueve / no se mueve), energia_kwh, energia_pct, mercado_eur, peaje_eur, cargo_eur, costo_eur, costo_pct |
| `periodos.csv` | escenario × periodo | escenario, periodo (P1..P6), energia_kwh, energia_pct, mercado_eur, peaje_eur, cargo_eur, costo_eur, costo_pct |
| `peaje_cargo.csv` | periodo | periodo, peaje_eur_mwh, cargo_eur_mwh, peaje_mas_cargo_eur_mwh, diferencia_con_p6_eur_mwh |
| `oportunidad.csv` | día | dia, inicio_min_omie, omie_eur_mwh, total_eur_mwh, periodo, inicio_min_total, omie_eur_mwh_2, total_eur_mwh_2, periodo_2, coinciden |
| `umbral.csv` | escenario | escenario, costo_semana_eur, umbral_pct, umbral_eur, costo_movible_eur, ahorro_necesario_pct |

`informe.json` trae lo mismo que los CSV, más la carpeta y las huellas de la v1, la planta, los regulados, el criterio del umbral, la regla de oportunidad y la marca de publicable.
