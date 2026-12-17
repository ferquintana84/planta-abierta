# Gráficos de los Cuadernos 01 y 02

Son borradores de trabajo: tienen que ser correctos, legibles y reproducibles, y la pieza publicada se maqueta aparte, con otra herramienta. Código: `energia/graficos_cuaderno.py` y, para las piezas nuevas del Cuaderno 02, `energia/graficos_cuaderno_02b.py`. El sistema visual (paleta, fuentes, formato de números) vive en `energia/estilo_graficos.py`. El Cuaderno 02 está al final.

## Cuaderno 01

```
.venv/bin/python -m energia.graficos_cuaderno runs/energia/2026-11-27_11-29-11_linea_base_v1 runs/energia/2026-11-27_17-34-31_indicadores_linea_base_v1
```

La ejecución `graficos_cuaderno_01` lee las dos carpetas sin escribir en ellas. Toma sus huellas antes y después y frena si cambian, si los indicadores no son publicables o si son de otra v1.

Por cada gráfico deja cuatro archivos:

- `nombre.svg` (escritorio, 800 de ancho);
- `nombre-celular.svg` (600 de ancho, 900 de alto como máximo);
- `nombre.csv`, con los datos dibujados;
- `nombre-pie.txt`, con un pie propuesto.

Además deja un `informe.json` con las entradas, sus huellas y, por gráfico, el pie, las cifras que usa y sus fuentes.

## Reglas

- **Ninguna cifra a mano.** Cada número de un texto, una etiqueta, el `<desc>` o el pie sale de los CSV o de los informes, formateado en español con signo menos «−». En el código solo hay números de maqueta (posiciones, tamaños, escalas).
- **Un solo dorado por gráfico, que marca una sola idea.** Todo lo dorado va en un único grupo `<g>`, muestra de la leyenda incluida. Lo demás va en los grises de la paleta, y para distinguir sin color se usa línea llena o punteada, o el grosor y el tono del gris.
- **Tipografía y accesibilidad.** Fondo `#222222` como primer elemento, `role="img"`, `<title>` y `<desc>`. Texto de 18 como mínimo en escritorio y de 28 en celular. Rótulos de los ejes en Source Code Pro en mayúsculas con `.08em`; los números de los ejes, en Source Code Pro sin espaciado (en `semana-precios-linea-base`; en `dos-minimos` todavía llevan `.08em`). Etiquetas en Source Sans 3 y anotaciones en Source Serif 4.
- **Nombres de los equipos:** salen de `plantas/<planta>/etiquetas.yaml`, archivo opcional de presentación (ver `planta.md`).

## Los cinco gráficos

| Gráfico | Qué demuestra | Dorado | De dónde salen las cifras |
|---|---|---|---|
| `semana-precios-linea-base` | la línea de base sigue a los turnos y no al precio | la línea de base | v1: `curva_lunes_a_viernes.csv` e `informe.json` |
| `donde-va-el-costo` | el techo del ahorro es lo que se puede mover | las cuatro cargas que se mueven | indicadores: `equipos.csv` y `movible.csv` |
| `dos-minimos` | el cuarto más barato del mercado no siempre es el más barato para la planta | el cuarto más barato con peaje y cargo | v1: curva; indicadores: `oportunidad.csv` |
| `que-entra-en-el-costo` | qué componentes entran en el costo y cuáles no | peaje + cargo | v1: `informe.json`; `regulados/componentes_precio.yaml` |
| `escalera-regulada` | cuánto más cuesta P2 que P6 solo por peaje y cargo | el excedente de P2 sobre P6 | indicadores: `peaje_cargo.csv`; `regulados/<año>/periodos_peninsula.yaml` |

`semana-precios-linea-base` sale de `energia/grafico_linea_base.py` en estilo «publicacion». La protagonista del panel de precio es la banda entre las dos series, la diferencia que ponen el peaje y el cargo: relleno en el color del texto con opacidad `.2`. Las dos series van en escalón y llenas: OMIE en gris neutro de 1,5 y el precio con peaje y cargo en gris secundario de 2. La leyenda llama a la banda «Diferencia: peaje y cargo». El dorado (la línea de base) sigue siendo lo único dorado y el trazo más brillante. Los números de los ejes van sin espaciado y el margen izquierdo es 12 px de borde, más el número más ancho, más 8 px hasta el panel. El rótulo del panel de kW queda a 24 px o más del «0» del precio en escritorio y a 40 o más en celular, que sigue en 900 de alto.

El estilo «trabajo» es el de `grafico.svg` y `grafico-celular.svg` en la ejecución de la línea de base, y no cambia. Los SVG guardados en la ejecución de la v1 se reproducen con la versión del código que registra su `run.json` (`cb10560`), no con la actual. Las pruebas fijan las huellas del estilo «trabajo» actual.

La nota de periodos de la escalera sale del calendario regulado y del mes de la semana, no de los datos de la semana: "En noviembre (temporada media alta), los laborables tienen P2, P3 y P6; fines de semana y festivos, P6."

## Columnas de cada CSV

| Archivo | Una fila por | Columnas |
|---|---|---|
| `semana-precios-linea-base.csv` | cuarto de hora (672) | inicio, eur_mwh_omie, eur_mwh_total, total_kw, en_produccion |
| `donde-va-el-costo.csv` | equipo, más el resto (12) | equipo, etiqueta, se_mueve, costo_eur, costo_pct |
| `dos-minimos.csv` | cuarto de hora de los dos días (192) | dia, inicio, eur_mwh_omie, eur_mwh_total, periodo_tarifario, min_omie, min_total |
| `que-entra-en-el-costo.csv` | componente incluido (3) | componente, costo_eur, costo_pct |
| `escalera-regulada.csv` | periodo (6) | periodo, peaje_mas_cargo_eur_mwh, diferencia_con_p6_eur_mwh |

Los números van con 6 decimales; los porcentajes son sobre el costo de la semana (lunes a viernes).

## Cuaderno 02

```
.venv/bin/python -m energia.graficos_cuaderno --cuaderno 02 \
  runs/energia/2026-12-14_12-54-27_sensibilidad_fase_1 \
  runs/energia/2026-12-10_10-47-55_recomendacion_fase_1 \
  runs/energia/2026-12-10_10-52-17_decision_recomendacion_fase_1 \
  runs/energia/2026-12-09_18-57-40_emisiones_red \
  runs/energia/2026-12-09_18-59-21_emisiones_planes_fase_1
```

La ejecución `graficos_cuaderno_02` sigue las reglas de arriba y deja dos gráficos y una tabla. De las ejecuciones saca también los planes y la línea de base que declaran.

| Pieza | Qué muestra | Dorado |
|---|---|---|
| `sensibilidad-horas-de-corte` | escenarios: cuánto valdría la semana según las horas de corte validadas, con y sin cortes en turno, y el umbral | lo que le falta a la mejor curva sin cortes en turno |
| `la-persona-en-la-puerta` | por día, el ahorro calculado del plan propuesto y la decisión | lo aprobado |
| `red-y-cortes` (CSV y pie, sin gráfico) | por día, la intensidad de la red durante el preenfriamiento y durante el corte, y los kg de CO₂ | no lleva |

- **Cuatro curvas sin un segundo dorado:** dos bandas que se distinguen por tono, grosor y relleno. El borde de abajo son las cámaras solas; el de arriba, las cámaras con litio.
- **Las curvas con litio van sin la carga de la ventana recortada** (`ahorro_sin_ventana_recortada_eur`): es la serie que cruza en las 4,25 h que se publican. Por eso su máximo sin cortes en turno es 71,38 €, y no los 88,29 € que da `sensibilidad.md` contando esa carga. El pie explica la diferencia.
- **Por qué la red va en una tabla:** el efecto de los cortes es del 0,03 % de los kg de la semana y no se vería sobre la curva de la red.
- **Fechas de Red Eléctrica:** REData publica su última actualización. ESIOS no publica una para la semana, así que el pie da la fecha de consulta (ver `emisiones.md`).

### Cuándo frena

- Una ejecución no está terminada, no es de la misma cadena o cambió una huella, o la sensibilidad se hizo con cambios sin commitear.
- Los datos dejan de cumplir algo que afirma un pie. Cada «ninguna», «la mejor», «el mismo motivo» o «tres emiten más» se comprueba contando los casos.
- Un texto sale del lienzo o toca otro texto, una línea, una curva, un relleno, una barra o un círculo (`choques`, en `estilo_graficos.py`). Usa anchos de texto estimados por arriba; antes de publicar se contrasta con capturas en Chromium y las fuentes reales.

### Columnas de cada CSV

| Archivo | Una fila por | Columnas |
|---|---|---|
| `sensibilidad-horas-de-corte.csv` | curva y horas (116) | cortes_en_turno, cargas, horas_de_corte_h, escenario_eur, umbral_eur, distancia_umbral_eur, alcanza_umbral |
| `la-persona-en-la-puerta.csv` | día (7) | dia, plan, propuesto_eur, veredicto, aprobado_eur, cuartos_de_corte, cuartos_de_corte_en_turno, motivo |
| `red-y-cortes.csv` | día (7) | dia, preenfriamiento, corte, red_preenfriamiento_kg_co2_mwh, red_corte_kg_co2_mwh, ahorro_eur, kg_co2_contra_linea_de_base, aprobado |

Las intensidades de `red-y-cortes.csv` son promedios ponderados por la energía que se mueve en cada cuarto. En `kg_co2_contra_linea_de_base`, un valor positivo es más CO₂ que la línea de base.

## Cuaderno 02, piezas nuevas

```
.venv/bin/python -m energia.graficos_cuaderno_02b \
  --sensibilidad runs/energia/2026-12-14_12-54-27_sensibilidad_fase_1 \
  --recomendacion runs/energia/2026-12-10_10-47-55_recomendacion_fase_1 \
  --decision runs/energia/2026-12-10_10-52-17_decision_recomendacion_fase_1 \
  --emisiones-red runs/energia/2026-12-09_18-57-40_emisiones_red \
  --emisiones-planes runs/energia/2026-12-09_18-59-21_emisiones_planes_fase_1 \
  --evaluacion runs/energia/2026-12-16_16-10-46_eval_fase_1 \
  --graficos-02 runs/energia/2026-12-14_17-05-28_graficos_cuaderno_02 \
  --linea-base-repeticion runs/energia/2026-12-17_11-20-03_linea_base_v1_repeticion \
  --sensibilidad-previa runs/energia/2026-12-14_12-41-01_sensibilidad_fase_1 \
  --graficos-02-previa runs/energia/2026-12-14_16-00-47_graficos_cuaderno_02 \
  --evaluacion-previa runs/energia/2026-12-15_11-42-57_eval_fase_1 \
  --roturas runs/energia/2026-12-17_11-20-03_eval_roturas_fase_1
```

La ejecución `graficos_cuaderno_02b` sigue las mismas reglas y no toca las piezas publicadas: comprueba que salen de la misma cadena y que `red-y-cortes.csv` es la misma. Cuenta las pruebas sin API con pytest, sin correrlas, para la cifra de `arquitectura`.

| Pieza | Tipo | Qué muestra | Dorado |
|---|---|---|---|
| `embudo-de-restricciones` | gráfico | cuántos cortes de las cámaras quedan después de cada restricción | los que ahorran |
| `mapa-de-cortes` | gráfico | el ahorro de cada hora de inicio posible, por día | los inicios que no tocan el turno |
| `precio-y-red` | gráfico | precio e intensidad de la red, del preenfriamiento al corte, por día | los días en que el plan emite más |
| `arquitectura` | diagrama | las partes del sistema en la fase 1 | la fase 4, por venir |
| `herramientas-por-fase` | diagrama | dónde entra cada herramienta | la fase 4 |
| `flujo-fase-1` | diagrama | quién hace cada paso de un día | la persona |
| `verificador` | diagrama | qué controla el código en la línea del modelo | el día que sale sin recomendación |
| `evaluacion-y-roturas` | tabla | los doce casos y las trece roturas | no lleva |
| `anatomia-de-la-ejecucion` | tabla | qué deja guardado una semana de recomendaciones | no lleva |
| `herramientas` | tabla | qué herramienta se usa, cuál se evaluó y cuándo entraría | no lleva |
| `reproducibilidad` | tabla | qué se corrió dos veces y qué salió igual | no lleva |

- **Cada gráfico** deja sus dos SVG, el CSV y el pie. **Cada diagrama,** los dos SVG y el pie. **Cada tabla,** el CSV y el pie; los nombres visibles de sus columnas están en `informe.json`.
- **`arquitectura` y `herramientas-por-fase` son una sola idea en dos piezas:** juntas no entraban en 900 de alto en celular.
- **En el embudo, cada candidato cuenta en la primera regla que no cumple** (R1, R3 o R4, R5, R14). El reparto depende de ese orden; el total que queda, no.
- **Un inicio del mapa es una hora de comienzo válida para las tres cámaras a la vez.** Toca el turno si algún cuarto del corte cae en horario de producción.
- **Los textos de `herramientas` son de Planta,** verificados en sus fuentes. El código comprueba solo lo que dicen del repo: una llamada por día, el SDK, el modelo, el tope y las versiones de Python.
- **Cajas y flechas.** `caja()` y `flecha()` están en `estilo_graficos.py`. `choques` exige que el texto quede entero adentro o entero afuera de una caja, con aire, que dos cajas no se pisen y que ninguna flecha entre en una.

Frena, además, si deja de cumplirse alguna afirmación de un pie: las cuentas del embudo contra los planes y la sensibilidad, «tres de cada cuatro», «casi todos», que los días con la red más limpia en el corte sean justo los que emiten más, «al primer intento», los cuatro rechazos de la evaluación, las trece roturas o la igualdad byte a byte de cada repetición. En `flujo-fase-1` y `verificador`, el pie termina diciendo qué es lo dorado, y frena si la caja dorada de alguno de los dos SVG es otra.

| Archivo | Una fila por | Columnas |
|---|---|---|
| `embudo-de-restricciones.csv` | paso (6) | paso, reglas, descarta, quedan |
| `mapa-de-cortes.csv` | día y hora de inicio válida (616) | dia, inicio, ahorro_eur, ahorra, toca_el_turno |
| `precio-y-red.csv` | día (7) | dia, precio_preenfriamiento_eur_mwh, precio_corte_eur_mwh, red_preenfriamiento_kg_co2_mwh, red_corte_kg_co2_mwh, emite_mas |
| `evaluacion-y-roturas.csv` | rotura (13) | caso, que_comprueba, que_rompi, que_mas_fallo |
| `anatomia-de-la-ejecucion.csv` | parte (8) | parte, quien, cuanto, que_queda |
| `herramientas.csv` | herramienta (6) | herramienta, que_resuelve, en_la_fase_1, cuando_entraria |
| `reproducibilidad.csv` | repetición (4) | que_se_repitio, primera, segunda, resultado, salvedad |
