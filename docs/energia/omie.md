# Precios del mercado diario de OMIE

Lector: `energia/omie.py`. Script de descarga: `python -m energia.bajar_precios AAAA-MM-DD AAAA-MM-DD`. Todo lo de esta página está verificado en omie.es el 27 nov 2026.

## Dónde se publica

- **Listado:** página "Precios horarios del mercado diario en España" (Mercado Diario > 1. Precios, `realdir=marginalpdbc`): https://www.omie.es/es/file-access-list?parents=/Mercado%20Diario/1.%20Precios&dir=Precios%20horarios%20del%20mercado%20diario%20en%20Espa%C3%B1a&realdir=marginalpdbc
- **Un día:** `https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_AAAAMMDD.V`.
- Un día no publicado da HTTP 404 con una página HTML.

## Versiones

`V` es la versión del fichero. Cuando OMIE republica un día, solo sirve la última versión y las anteriores dan 404: `marginalpdbc_20251127.1` da 404 y `.2` da 200; `marginalpdbc_20251030.1` y `.2` dan 404 y `.3` da 200.

El lector baja el listado una vez y toma de cada día la versión más alta. Si el listado no trae ningún fichero reconocible, frena con `ListadoOmieInvalido`. Si un día no figura en el listado, frena con `DiaNoPublicado` y no lo rellena con otro.

## Formato

```
MARGINALPDBC;
2026;11;18;1;12.17;12.17;
…
2026;11;18;96;57.07;57.07;
*
```

- ASCII con fin de línea CRLF.
- Encabezado `MARGINALPDBC;` y cierre `*`.
- Separador `;`, también al final de cada línea.
- Columnas: año; mes; día; periodo; precio Portugal; precio España, en EUR/MWh.
- Punto decimal. Los enteros van sin decimales y los negativos, con signo (`-0.01`).
- Desde el 1 oct 2025 son 96 periodos de 15 minutos; el fichero del 30 sep 2025 tiene 24 filas horarias. El lector solo acepta cuartos de hora.

**La columna 6 es España.** El fichero no trae nombres de columna. Lo verifiqué con el 1 oct 2025, cuando los precios difieren:

- `marginalpdbc_20251001.1` tiene `…;40;60.87;60;` y `…;73;60;59.07;`;
- el resultado con etiquetas de omie.es del mismo día (`INT_PBC_EV_H_1_01_10_2025_01_10_2025.TXT`) da, para el "sistema español", H10Q4 = 60,00 y H19Q1 = 59,07, y para el "sistema portugués", 60,87 y 60,00.

El lector solo lee España.

## Zona horaria: Europe/Madrid

- OMIE escribe en la página "Precio del mercado diario": "el periodo 1 H1Q1, desde las 00 horas a las 00:15 horas CET".
- Los ficheros de los días de cambio de hora traen **92** periodos (29 mar 2026) y **100** (26 oct 2025 y 25 oct 2026), numerados de corrido, sin marca. El resultado con etiquetas también va de corrido: H1Q1…H23Q4 y H1Q1…H25Q4.
- Un día con hora fija de CET (UTC+1) tendría siempre 96 periodos. 92 y 100 solo cuadran con la hora oficial peninsular con cambio de hora, que es Europe/Madrid. "CET" se lee entonces como la hora de Europa central en vigor: CET en invierno y CEST en verano.

Cálculo: el inicio del periodo n es la medianoche local en Europe/Madrid, pasada a UTC, más 15 × (n − 1) minutos. La cantidad esperada de periodos sale de la duración real del día en esa zona. Así, el 25 oct 2026 el periodo 9 empieza a las 02:00+02:00 y el 13, a las 02:00+01:00.

## Condiciones de uso (Aviso legal de OMIE)

De https://www.omie.es/es/aviso-legal:

- «la Información de carácter público y gratuito puede ser utilizada libremente, siempre que se respete íntegramente su contenido original»;
- «En caso de que se utilice la información de la página Web de OMIE en su formato original, se debe citar la fuente»;
- OMIE «no se encuentra obligado a notificar previamente cualquier cambio» en la estructura.

Por eso:

- cada ejecución guarda los originales byte a byte (`original_marginalpdbc_AAAAMMDD_V.txt`) y una `fuente.md` con la cita;
- el lector valida la estructura en cada fichero;
- los datos de prueba citan su fuente en `tests/energia/datos/omie/FUENTE.md`.

## Pendiente (fase 1)

- **Límites de casación.** El lector no pone techo ni piso de precio. Antes de usar una cota, hay que verificar en fuente oficial los límites de casación vigentes del mercado diario.
