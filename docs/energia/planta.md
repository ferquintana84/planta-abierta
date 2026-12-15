# Contrato de entrada de una planta

Esta página resume el contrato de entrada tal como lo valida el código (`energia/planta.py`). La especificación completa está en el documento de diseño del proyecto (no incluido en el repo).

## Archivos

Una planta es una carpeta en `plantas/` con tres archivos:

- `contrato.yaml`: versión, tipo (`horario`, indexado al mercado diario), tarifa (`6.1TD`) y `tope_resto_sin_asignar`, la fracción del total anual que el inventario puede dejar sin asignar.
- `calendario.yaml`: año, zona horaria, escenarios (días y turnos), `escenario_base` y la referencia a la lista de festivos de producción (`regulados/<año>/festivos.yaml#produccion`).
- `equipos.yaml`: calibración anual (energía, producción e intensidad), fracción de marcha del frío, perfil del resto sin asignar y el inventario de equipos.

Esos tres archivos son el contrato de entrada: los valida `cargar_planta` y sus huellas quedan en cada línea de base.

**Archivo opcional de presentación: `etiquetas.yaml`.** Mapa `id → nombre para mostrar` (por ejemplo `camara_recepcion_carne: Cámara recepción carne`), que usan los gráficos y los informes.

- No forma parte del contrato de entrada ni de sus huellas: cambiarlo no cambia la línea de base ni frena los indicadores.
- Si falta el archivo o falta un nombre, se usa el id.
- Cuando está, se valida estricto: claves `version` y `etiquetas`, nombres de texto no vacío, y cada id tiene que ser un equipo de la planta o `resto_sin_asignar`.

**Registro de cambios de solo texto: `cambios_texto.yaml`.** Cuando después de una línea de base cambia solo el texto de una nota de `fuente` o `supuesto`, la huella del archivo cambia y la línea de base no se recalcula. El cambio se anota con `archivo`, `huella_vieja`, `huella_nueva`, `huella_valores`, `fecha`, `campos` y `porque` (código: `energia/huella_planta.py`).

- `huella_valores` es el sha256 (8 caracteres) del contenido sin el texto de esas notas: quedan los valores, qué campos tienen fuente o supuesto, `pendiente` y `nota`. Se calcula sobre el archivo viejo antes del cambio.
- La comparación con la línea de base acepta el archivo solo si la huella actual es la `huella_nueva` del paso que sale de la huella registrada y si su huella de valores es la del registro. Un valor, un `pendiente` o un campo de más o de menos frenan como antes.
- Un paso por vez: no se encadenan cambios. No forma parte del contrato de entrada ni de sus huellas.

**Flexibilidad de las cargas que se mueven: `flexibilidad.yaml`.** Son los supuestos que usan los planes de la fase 1 (`energia/planes.py`, ver `docs/energia/planes.md`).

- No forma parte del contrato de entrada ni de las huellas de la línea de base, como `etiquetas.yaml`: cambiarlo no cambia la v1 ni frena su comparación. Su huella queda en el informe de cada ejecución de planes.
- Claves `version` y `equipos`, con un bloque por cada equipo con `se_mueve: true` en `equipos.yaml`, ni uno más ni uno menos.
- Cámara:
  - `subida_corte_c_h`: °C por hora de corte, mayor que 0;
  - `temperatura_minima_c`: piso del preenfriamiento, por debajo de la consigna;
  - `fraccion_preenfriamiento` y `fraccion_corte`: fracciones de `potencia_kw`, con `fraccion_corte < fraccion_marcha del frío < fraccion_preenfriamiento`;
  - `penalizacion_energia_pct`: de 0 a 100.
- Carretillas: `horas_max_espera_carga_h`, de 0 a 24.
- Se valida estricto, con las mismas reglas que `equipos.yaml`: una clave desconocida es error, cada campo numérico está en `supuesto` o en `fuente`, y lo que nombran `supuesto`, `fuente` y `pendiente` existe en el bloque.

**Escenarios de la sensibilidad: `sensibilidad.yaml`.** Los usa `energia/sensibilidad.py` (ver `docs/energia/sensibilidad.md`). No forma parte del contrato de entrada ni de las huellas de la línea de base, y declara la huella de la `flexibilidad.yaml` sobre la que se pensó: si cambia, frena.

Los datos regulados viven en `regulados/<año>/`, nunca en el código:

- `peajes_6.1TD.yaml` y `cargos.yaml`: €/kWh por periodo, P1 a P6, con su fuente.
- `periodos_peninsula.yaml`: temporadas por mes y franjas horarias de los días laborables (Circular 3/2020 de la CNMC, artículo 7).
- `festivos.yaml`: dos listas, una para los periodos tarifarios y otra para la producción.

## Reglas de validación

- Una clave desconocida es error, y también una clave repetida.
- La unidad va en el nombre de la clave (`_kw`, `_kwh`, `_mwh`, `_m2`, `_w_m2`, `_c`, `_h`, `_t`, `_kwh_t`, `_kwh_h`).
- Las horas van entre comillas ("06:00"): sin comillas, YAML lee 14:00 como el número 840. Las fechas también van entre comillas ("2026-01-06").
- Los booleanos son `true` o `false`.
- Cada campo numérico está en `supuesto` (un mapa campo → nota) o en `fuente` (campo → texto), o en los dos. Lo que nombran `supuesto`, `fuente` y `pendiente` tiene que existir en el bloque.
- Cámaras:
  - una cámara con `se_mueve: true` y sin `limite_legal_c` es error;
  - con límite, hacen falta `holgura_c` y `horas_max_corte_h`, y la consigna tiene que quedar por debajo de `T_max = limite_legal_c − holgura_c`;
  - `potencia_kw` tiene que coincidir con `superficie_m2 × densidad_w_m2`, con una tolerancia del 0,5 %.
- Carretillas, en cada escenario:
  - el trabajo diario por carretilla no puede pasar de `capacidad_util_kwh`;
  - las horas de carga (trabajo / `rendimiento_carga` / `cargador_kw`, con el cargador medido como potencia tomada de la red) tienen que entrar entre el fin del último turno y el comienzo del primero.
- La calibración tiene que ser coherente: `intensidad_kwh_t × produccion_anual_t / 1000 = energia_anual_mwh`.

## Energía por escenario

- Frío (cámaras y secaderos): potencia × fracción de marcha × horas del año. No depende del escenario.
- Cargas que siguen a la producción: la energía anual se fija con el escenario base y cada escenario la reparte en sus propias horas o días de producción.
  - proceso: juegos × potencia de placa × factor de uso × horas de producción;
  - aire comprimido: intensidad (kWh/t) × producción anual. El factor de carga lo calcula el código;
  - carretillas: trabajo / rendimiento de carga;
  - celda de paletizado: solo la parte en turno.
- Reposo de la celda y cargas fijas: siguen al turno del escenario evaluado.
- Resto sin asignar: calibración − inventario, con perfil plano.

Los festivos de producción solo cuentan si caen en días del escenario: en 2026, el 15 ago (sábado) cuenta en el escenario de lunes a sábado y no en el de lunes a viernes.

Si en algún escenario el inventario supera la calibración, la carga frena con `InventarioSobreCalibracion`. Si el resto pasa el tope del contrato, frena con `RestoSobreTope`.

## Qué devuelve

`cargar_planta(carpeta)` devuelve una `Planta` con:

- el contrato, el calendario y los equipos validados;
- los festivos de producción;
- un balance por escenario (energía por equipo, inventario, resto, fracción y cifras derivadas);
- `supuestos` y `pendientes`, como rutas completas (por ejemplo `equipos.carretillas.cargador_kw`).

`energia.periodos.periodo(momento, calendario)` devuelve el periodo tarifario (P1 a P6) de un instante con zona horaria, según la hora oficial local.
