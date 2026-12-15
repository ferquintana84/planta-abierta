# Línea de base

La línea de base es el consumo de siempre de la planta de referencia, cuarto de hora por cuarto de hora, sin ninguna recomendación aplicada, con su costo. Todo ahorro futuro se mide contra ella. Se calcula una vez por versión, se guarda y nunca se recalcula a favor de una recomendación.

- Código: `energia/linea_base.py` (cálculo y ejecución) y `energia/grafico_linea_base.py` (gráfico).
- Reglas de consumo: `energia.planta.reglas_escenario`, las mismas del balance anual.
- Versión actual: **v1**, semana del 16 al 22 nov 2026.

## Cómo se corre

```
.venv/bin/python -m energia.linea_base runs/energia/2026-11-27_10-41-59_precios_omie
```

- Si `runs/energia/indice.jsonl` ya tiene una `linea_base_v1` terminada, se niega a correr.
- `--repetir` no pisa nada: crea otra ejecución (`linea_base_v1_repeticion`) y compara byte a byte **solo los datos** (las dos curvas e `informe.json`) contra la existente. El resultado queda en su `comparacion.json` y en la decisión de la ejecución.
- Si la planta tiene un cambio de solo texto registrado en `cambios_texto.yaml` (ver `docs/energia/planta.md`), `informe.json` difiere en la huella de ese archivo. `--repetir` lo acepta solo si, con las huellas de la planta de la v1, el informe queda igual byte a byte y `energia/huella_planta.py` acepta el cambio. `comparacion.json` sigue marcando `informe.json` como distinto, suma `cambios_texto` y la decisión lo dice: «planta con cambio de texto registrado 8ebaec4a → 89b6ae34 (equipos.yaml), valores idénticos».
- **El gráfico es pieza de trabajo**, no parte de la línea de base: su maqueta puede cambiar sin que cambien los datos, y por eso `--repetir` no lo compara. `python -m energia.grafico_linea_base <carpeta> --comprobar` lo regenera con la maqueta actual.
  - Los SVG de la v1 (`runs/energia/2026-11-27_11-29-11_linea_base_v1`) se hicieron con una maqueta anterior, así que `--comprobar` sobre la v1 da DISTINTO en los dos. En escritorio cambió el margen de la anotación. En los dos formatos, el signo menos pasó de guion a «−» (U+2212); en el celular solo cambia la línea de `<desc>`. Los datos de la v1 se siguen reproduciendo idénticos.
  - La versión vigente del gráfico de la semana sale en la ejecución `graficos_cuaderno_01` (`semana-precios-linea-base.svg`).
- Una versión nueva obliga a cambiar `VERSION` en el código.

La ejecución guarda:

- `curva_lunes_a_viernes.csv` y `curva_lunes_a_sabado.csv`;
- `informe.json`;
- `grafico.svg` (escritorio, 800 × 664) y `grafico-celular.svg` (600 × 900).

## Qué es "de siempre"

- **Cámaras:** consigna fija todo el día, sin preenfriamiento ni cortes. Frío constante: potencia × fracción de marcha.
- **Carretillas:** se enchufan al terminar el último turno de cada día de producción y cargan a `cargador_kw` hasta reponer el trabajo del día dividido por `rendimiento_carga`. El último cuarto queda parcial. `capacidad_util_kwh`, `cargador_kw` y `rendimiento_carga` no tienen fuente, y el informe los lista.
- **Cargas que siguen a la producción** (proceso, aire, parte en turno de la celda): su energía anual se reparte en las horas de producción del escenario.
- **Reposo de la celda y cargas fijas:** siguen al turno del escenario.
- **Resto sin asignar:** plano todo el año.
- **Hora:** oficial, Europe/Madrid. Es un supuesto declarado en el informe. La semana v1 no tiene cambio de hora ni festivos, y el informe lo comprueba.

## Costo de cada cuarto de hora

```
costo (€) = energía (kWh) × (precio OMIE (€/MWh) / 1000 + peaje del periodo (€/kWh) + cargo del periodo (€/kWh))
```

- El periodo (P1 a P6) sale de `energia.periodos.periodo`. Nunca se usa la columna `periodo` del CSV de precios, que es el número de cuarto de hora de OMIE.
- Peajes y cargos se leen de `regulados/<año>/`.
- El informe da el costo separado en mercado, peaje y cargo, y el **costo medio con peaje y cargo** (`costo_medio_eur_mwh`). No es el precio de mercado.

### Componentes

- **Incluidos** (los declara el código, porque son los que calcula): mercado diario de OMIE, peaje de energía por periodo y cargo de energía por periodo.
- **Excluidos**, leídos de `regulados/componentes_precio.yaml`:
  - pendientes para la fase 2: servicios de ajuste, pagos por capacidad y coeficientes de pérdidas;
  - no dependen de la hora: término de potencia, impuesto eléctrico, IVA y margen de la comercializadora.

## Control anual

El total de la semana × 52 se pone al lado de la calibración (2.970 MWh), sin reescalar nada. En v1 da +3,45 MWh en lunes a viernes. La diferencia se explica entera por el calendario:

- 52 semanas son 364 días: falta el 1 ene, festivo, con sus cargas que no dependen de la producción (−6,93 MWh);
- la semana tipo no tiene festivos, y por eso cuenta como días de producción 6 festivos de lunes a viernes (+10,38 MWh).

La prueba `test_control_anual_explicado` verifica esa identidad exacta.

**Pendiente:** la energía por palé. El inventario no tiene palés y no se inventa el dato.

## Columnas del gráfico, para rehacerlo

El gráfico del repo es de trabajo y de verificación, no la pieza publicada, que se rehace aparte, con otra herramienta, a partir de `curva_lunes_a_viernes.csv`, una fila por cuarto de hora:

| Serie | Columna | Unidad | Cómo se dibuja en el gráfico de trabajo |
|---|---|---|---|
| Eje de horas | `inicio` (inicio del cuarto, ISO 8601 con desfase, Europe/Madrid) | — | común a los dos paneles |
| Precio OMIE | `eur_mwh_omie` | €/MWh | panel de arriba, línea llena gris |
| Precio total con peaje y cargo | `eur_mwh_total` (= `eur_mwh_omie` + (`peaje_eur_kwh` + `cargo_eur_kwh`) × 1000) | €/MWh | panel de arriba, escalón punteado gris |
| Línea de base | `total_kw` | kW | panel de abajo, escalón dorado |
| Turnos | `en_produccion` (1 en turno, 0 fuera) | — | panel de abajo, bandas en los tramos seguidos con 1 |

Las cifras de la anotación salen de `informe.json`, en `escenarios.lunes_a_viernes`:

- `energia_kwh.total`;
- `costo_eur.total`;
- `costo_medio_eur_mwh`.

El desglose por equipo está en las columnas `<equipo>_kw` y `resto_sin_asignar_kw`, y el costo de cada cuarto, en `mercado_eur`, `peaje_eur`, `cargo_eur` y `total_eur`.
