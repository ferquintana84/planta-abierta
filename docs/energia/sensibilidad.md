# Sensibilidad de la fase 1

Responde dos preguntas: **cuánto vale cada hora de corte validada** y **cuántas harían falta para alcanzar el umbral** del 2 % del costo de la semana. La fase 1 no lo alcanza con sus supuestos conservadores. Esta ejecución muestra qué habría que medir para cambiarlo.

```
.venv/bin/python -m energia.sensibilidad runs/energia/<planes_fase_1> runs/energia/<emisiones_red>
```

Tarda unos dos minutos. No usa modelo de lenguaje, claves ni red. Código: `energia/sensibilidad.py`.

## Escenarios

Están en `plantas/referencia/sensibilidad.yaml`. No describen la planta ni la cambian: se aplican en memoria.

| Escenario | Qué cambia |
|---|---|
| `base` | nada: es la fase 1 |
| `corte_2h`, `corte_3h`, `corte_4h`, `corte_5h` | `subida_corte_c_h` (0,5; 0,33; 0,25 y 0,2 °C/h) y `horas_max_corte_h`, juntos |
| `litio` | `horas_max_espera_carga_h` de las carretillas, de 0 a 24 |
| `corte_4h_litio` | los dos cambios |

**Hora de corte validada:** si se mide que una cámara tarda *h* horas en subir 1 °C con el frío cortado, el corte puede durar *h* horas. El margen que manda es 1 °C en las tres cámaras: el piso en recepción de carne y el techo en masas y frescos. Bajar solo la subida no alcanza, porque el tope de la planta es de 2 h.

Cada escenario corre con los dos calendarios, y con y sin R14 (sin cortes en turno, ver `docs/energia/planes.md`).

## Qué es supuesto

- **Todas las horas de corte.** La evidencia que cita `flexibilidad.yaml` es de almacenes frigoríficos y solo asegura menos de 0,5 °C/h de promedio. No hay dato para cámaras de carne refrigerada.
- **Las 24 h de espera del litio.** Toyota Material Handling Europe dice que se puede recargar en cualquier momento y nivel, sin dar horas. El límite lo ponen el turno siguiente y los precios publicados. No cambia el rendimiento de carga, no hay carga de oportunidad y no se cuenta el costo de las baterías.

## Cómo calcula

- Los euros los calcula `energia.planes`, que verifica R9 a R11 en cada plan. Los kg, `energia.emisiones_planes`.
- Rearma los planes publicados y frena si no coinciden, o si `base` no los reproduce.
- Sin R14, cada cámara tiene que dar las `horas_esperadas_h` del escenario. Si no, frena.
- **Barrido:** de 1 a 8 h, de a 15 minutos, para las cámaras solas y con litio. En cada punto, la subida es el margen de la cámara dividido por las horas.
- Frena si cambia algún archivo de entrada, o si `flexibilidad.yaml` no tiene la huella que declara el archivo de escenarios.

## Qué guarda

| Archivo | Una fila por | Para leerlo |
|---|---|---|
| `escenarios.csv` | escenario × calendario × R14 | ahorro en euros por componente, % del costo, kg de CO₂, cortes y cortes en turno |
| `curva_horas.csv` | calendario × R14 × cargas × horas | ahorro en cada punto del barrido |
| `cruce.csv` | calendario × R14 × cargas | horas en que se alcanza el umbral, o el máximo si no se alcanza |
| `informe.json` | | ámbito, componentes incluidos y excluidos, supuestos, fuentes, límites y huellas |

- `distancia_umbral_eur` es el ahorro menos el umbral: negativa si falta.
- `cortes` cuenta cortes por cámara: tres cámaras en un día son tres.
- **Ventana recortada:** la última carga de la semana puede correrse hasta donde llegan los precios de la v1, porque el turno siguiente cae fuera. Su ahorro va aparte (`ahorro_ventana_recortada_eur`), y `cruce.csv` da también el cruce sin contarlo.

## Resultado: horas para alcanzar el umbral

Semana del 16 al 22 nov 2026, contra la línea de base v1. El umbral es de 118,40 € de lunes a viernes y de 119,21 € de lunes a sábado.

| Cargas | Lunes a viernes | Lunes a sábado |
|---|---|---|
| Cámaras, con cortes en turno | 5 h | 5,25 h |
| Cámaras y litio, con cortes en turno | **4,25 h** | **4 h** |
| Cámaras, sin cortes en turno (R14) | no alcanza: máximo 52,57 € | no alcanza: máximo 42,58 € |
| Cámaras y litio, sin cortes en turno (R14) | no alcanza: máximo 71,38 € sin la carga del viernes con la ventana recortada (88,29 € contándola) | no alcanza: máximo 70,68 € sin la carga del sábado con la ventana recortada (81,43 € contándola) |

**El cruce con litio que se publica es 4,25 h** (lunes a viernes), que no cuenta la carga con la ventana recortada. **Contándola son 3,5 h, y esa cifra va siempre con esta advertencia:** depende de que la carga del viernes se corra al sábado, porque la semana de la v1 termina ahí. Ese corrimiento aporta 16,91 € y no está probado con los precios de la semana siguiente. De lunes a sábado pasa lo mismo con la carga del sábado: 4 h sin contarla y 3,5 h contándola.

«No alcanza» vale para el barrido, de 1 a 8 h.

## Límites

- Es una sola semana, sin P1.
- El preenfriamiento a plena potencia podría subir el término de potencia, que está excluido del costo.
- El modelo supone una subida lineal y un preenfriamiento simétrico, de 1,18 h por hora de corte. La medición tendría que cubrir las dos cosas.
- Los kg usan la intensidad media de la red, no la marginal (ver `docs/energia/emisiones.md`).
