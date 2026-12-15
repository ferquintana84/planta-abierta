# Fuente de los datos de prueba de la línea de base

`precios_omie/` es una copia sin cambios de una parte de la ejecución de precios `runs/energia/2026-11-27_10-41-59_precios_omie`: `run.json`, `precios_omie.csv` y los siete `original_marginalpdbc_*.txt`. La carpeta `runs/` está fuera de git; esta copia permite probar la línea de base sin red.

Los originales son ficheros de OMIE, "Precios horarios del mercado diario en España" (marginalpdbc), del 16 al 22 nov 2026, descargados el 27 nov 2026 de https://www.omie.es/es/file-download?parents=marginalpdbc&filename=marginalpdbc_AAAAMMDD.1 y guardados byte a byte. `precios_omie.csv` es su versión normalizada (columna España, Europe/Madrid).

| Archivo | sha256 |
|---|---|
| original_marginalpdbc_20261116_1.txt | 29ade885118d17f29aaf1fe165269e454f6b74bb302eb1a5ac1e3becec702cbf |
| original_marginalpdbc_20261117_1.txt | 8bed559c224556928cef5560094749613544374f680a5008d2efae4317178b6f |
| original_marginalpdbc_20261118_1.txt | 426a7115c81deb641e4d624ef113ef00c44294b10ca779c007dc7a5746eb6be4 |
| original_marginalpdbc_20261119_1.txt | 3a78bc974c79899bed093cae311153c4f4023526227bd039b794e73e90b6ce99 |
| original_marginalpdbc_20261120_1.txt | 1c9bca6d09a5260a6d826db2b94e53ccbcdd556bad9ddee7c4f3cff37eb1b762 |
| original_marginalpdbc_20261121_1.txt | dc6219b9645612d482b2f0d9152264e0f5155bdf6e89c8cb39f5f28cf4444298 |
| original_marginalpdbc_20261122_1.txt | 50e44250b8ffb178bd75db98fe63bf0a20a4314fc32f5fd589dbf388fb502f2c |
| precios_omie.csv | b1ce04b98a8bbfd153a2c34a099b140336256a273c9d5cf5a5849bb9edc474ac |
| run.json | 51ba7e7500134b690a51c3dfcdc8d40037020efc6cc442edcd60c3ca46fe7b2e |

Condiciones de uso, del Aviso legal de OMIE (https://www.omie.es/es/aviso-legal): «la Información de carácter público y gratuito puede ser utilizada libremente, siempre que se respete íntegramente su contenido original» y «En caso de que se utilice la información de la página Web de OMIE en su formato original, se debe citar la fuente.»

`precios_omie.csv` es un derivado de los siete originales (columna España, hora Europe/Madrid), no el contenido original de OMIE. La responsabilidad por esa transformación es de Planta Abierta, no de OMIE.
