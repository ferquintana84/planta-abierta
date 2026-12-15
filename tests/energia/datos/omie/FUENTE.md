# Fuente de los datos de prueba de OMIE

Fuente: OMIE (omie.es), "Precios horarios del mercado diario en España" (ficheros marginalpdbc). Descargados el 27 nov 2026 y copiados byte a byte, sin cambios.

| Fichero | URL | sha256 | Para qué |
|---|---|---|---|
| marginalpdbc_20261118.1 | https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_20261118.1 | 426a7115c81deb641e4d624ef113ef00c44294b10ca779c007dc7a5746eb6be4 | día normal de la semana objetivo (96 periodos) |
| marginalpdbc_20261119.1 | https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_20261119.1 | 3a78bc974c79899bed093cae311153c4f4023526227bd039b794e73e90b6ce99 | precios negativos reales (16 periodos) |
| marginalpdbc_20251001.1 | https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_20251001.1 | 6f0b0a5c4f86a4c34eb68c528bc5f9b58987183d80d90ce5fa18458921c3bd0b | Portugal y España difieren en los periodos 40 y 73: prueba qué columna se lee |
| marginalpdbc_20261025.1 | https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_20261025.1 | 763aebcdccc9ed1b94aba4be4de4d73ac76376a2c8660f87424b1dee1dd0f79e | cambio de hora de otoño (100 periodos) |
| marginalpdbc_20260329.1 | https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_20260329.1 | 9159169cd6b18c158ee7c3a0cc1c9c588dc42282617ce697dc9f3c670c1b8f95 | cambio de hora de primavera (92 periodos) |

`listado_sintetico.html`: listado sintético, escrito por el proyecto para las pruebas. Tiene la estructura del listado público de OMIE que lee `energia.omie.versiones_en_listado`: un enlace `filename=marginalpdbc_AAAAMMDD.V` por fichero (https://www.omie.es/es/file-access-list?parents=/Mercado%20Diario/1.%20Precios&dir=Precios%20horarios%20del%20mercado%20diario%20en%20Espa%C3%B1a&realdir=marginalpdbc). No tiene texto, estilos ni marcado copiados de omie.es. Trae los días del 16 al 22 nov 2026 en versión .1, las republicaciones marginalpdbc_20251127.2 y marginalpdbc_20251030.3 y un zip anual, los mismos casos que figuraban en el listado el 27 nov 2026. Es sintético porque el aviso legal de OMIE cubre el uso de la información que publica, no la copia de su página web.

Condiciones de uso, del Aviso legal de OMIE (https://www.omie.es/es/aviso-legal): «la Información de carácter público y gratuito puede ser utilizada libremente, siempre que se respete íntegramente su contenido original» y «En caso de que se utilice la información de la página Web de OMIE en su formato original, se debe citar la fuente.»
