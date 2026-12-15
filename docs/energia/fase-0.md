# Fase 0 · Fundamentos

Cerrada el 1 dic 2026.

## Qué problema resuelve

Antes de recomendarle algo a una planta hay que saber contra qué se mide el ahorro. La fase 0 fija esa vara: quién usa el sistema y qué decide cada día, una planta de referencia armada con datos públicos, las fuentes de datos y sus condiciones de uso, y la línea de base, que es el consumo de siempre de la planta, cuarto de hora por cuarto de hora, con su costo. Sin esa vara, cualquier cifra de ahorro sería una opinión.

## Cómo funciona

1. El lector de OMIE baja los precios del mercado diario de una semana real (16 al 22 nov 2026, 672 cuartos de hora), guarda los ficheros originales y frena si el formato cambia.
2. La planta entra por su contrato de entrada: tres archivos (contrato, calendario y equipos) que una planta real puede llenar con sus datos. Cada cifra lleva su fuente o queda marcada como supuesto.
3. La línea de base suma el consumo de cada equipo según los turnos, más el resto sin asignar, y le pone precio a cada cuarto de hora: mercado más peaje y cargo del periodo, leídos de archivos regulados.
4. Los indicadores y los gráficos salen de esa ejecución, con cada cifra comprobada por código.

Resultado de lunes a viernes: 57,2 MWh y 5.920,09 € en la semana. Lo que se puede mover sin tocar la producción es el 13,45 % de la energía y el 12,83 % del costo.

```
OMIE ──> lector ──> precios guardados ─┐
                                       ├──> línea de base v1 ──> indicadores ──> gráficos
planta (3 archivos) ──> validación ────┘          (una vez por versión, no se recalcula)
regulados 2026 (peajes, cargos, periodos) ──┘
```

## Qué decidí y qué descarté

- Decidí medir contra una línea de base fija y versionada. Descarté recalcularla cuando mejora el inventario: si el sistema pudiera mover su propia vara, se premiaría a sí mismo (incentivos).
- Decidí que el costo sume mercado, peaje y cargo. Descarté mirar solo el precio del mercado: el jueves 19 el cuarto más barato del mercado (12:15, −0,30 €/MWh) le costaba a la planta 26,42 €/MWh por el peaje de P2, y el más barato para la planta fue el de las 04:15 (costo de oportunidad).
- Decidí declarar el resto sin asignar (un tercio del total) en vez de repartirlo a ojo entre los equipos (margen de seguridad).
- Decidí que en la fase 1 solo se muevan las cámaras con límite legal verificado y las carretillas. Descarté mover los secaderos hasta que alguien del sector valide cómo hacerlo sin afectar el producto (cuello de botella y margen de seguridad).
- Dejé fuera del costo, y lo declaro siempre, los servicios de ajuste, los pagos por capacidad y las pérdidas (entran en la fase 2), y lo que no depende de la hora.

## Cómo sé que está terminada

- El documento de diseño del proyecto (no incluido en el repo) tiene sus nueve secciones; la de modelos mentales, provisoria hasta el catálogo de Metis, otro proyecto público del autor.
- La línea de base v1 está calculada con precios reales, con los dos calendarios, y su control anual cierra: la semana por 52 da 2.973,45 MWh contra 2.970 de calibración (+0,12 %), explicado por el calendario.
- Hay 292 pruebas automáticas en verde, sin llamar a ningún modelo, y cada ejecución es reproducible y tiene una copia de respaldo fuera del repo.
- El primer gráfico reproducible existe y el Cuaderno 01 cuenta la fase con cada cifra contrastada.

Paso del harness: fija la línea de base y la trazabilidad por ejecución antes de cualquier modelo (baseline, tracing, reproducibility).
