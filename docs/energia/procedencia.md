# Procedencia: los hashes de commit y cómo verificar sin ellos

Los hashes de commit que aparecen en el anexo del Cuaderno 01, en los `run.json` de `runs/`, en el nombre de la constante `LECTOR_5D5F2E8` y en `docs/energia/graficos_cuaderno.md` son del repo de desarrollo, que es privado. Este repo público nace en un commit equivalente a la punta de ese repo, sin su historial. Esos hashes no se pueden consultar acá con `git show`; esta página dice cómo se verifica sin ellos y qué cambió en el código desde cada uno.

## Dónde aparecen

- Anexo del Cuaderno 01: `linea-de-base-v1/run.json` (`cb10560`), `indicadores/run.json` (`7b505fd`) y `linea-de-base-v1/informe.json`, en `precios.commit_en_origen` (`ab380d6`) y en la clave `lector_igual_a_5d5f2e8`.
- `runs/energia/` (fuera de git): `version_codigo.commit` de cada `run.json`. Entre ellas, las ejecuciones que citan por su carpeta el README, `fase-1.md` y `graficos_cuaderno.md`: la evaluación del 14 dic (`12ba1f9`) y la del 16 dic (`de144b8`), la sensibilidad (`622709f`), los gráficos del Cuaderno 02 (`f7571a4`) y la repetición de la línea de base y las roturas del 17 dic (`1c6dcd5`). También tienen su tabla las piezas nuevas del Cuaderno 02, del 17 dic (`4eb6bbc`).
- Código: `energia/linea_base.py`, constante `LECTOR_5D5F2E8` y clave `lector_igual_a_5d5f2e8` del informe.
- Documentación: `docs/energia/graficos_cuaderno.md` (`cb10560`).

## Cómo se verifica sin los hashes

Tres comprobaciones, de la entrada a la salida.

1. Las entradas, por huella sha256.

- Precios: `tests/energia/datos/linea_base/precios_omie/` es una copia sin cambios de la ejecución de precios del 27 nov 2026. Su `FUENTE.md` tiene el sha256 de cada archivo; el de `precios_omie.csv` (`b1ce04b9…`) es el que registra el `informe.json` de la v1 en `precios.sha256`. `.gitattributes` impide que git cambie un byte de esa carpeta.
- Planta y regulados: el `informe.json` de la v1 registra los primeros 8 caracteres del sha256 de cada archivo. `contrato.yaml`, `calendario.yaml` y los cinco archivos regulados coinciden con los de este repo. `equipos.yaml` tiene la huella `89b6ae34` y la v1 registra `8ebaec4a`: es un cambio de solo texto (el nombre de una empresa en una fuente), anotado en `plantas/referencia/cambios_texto.yaml` con su huella de valores, que `energia/huella_planta.py` comprueba.

2. El lector de OMIE, por huella sha256. `energia/linea_base.py` compara el sha256 de `energia/omie.py` y `energia/bajar_precios.py` con los del commit que los versionó (`LECTOR_5D5F2E8`) y deja el resultado en `informe.json`, en `precios.lector_igual_a_5d5f2e8`. No usa git, así que vale igual en un clon sin historial. La ejecución de precios del 27 nov se hizo con esos archivos todavía sin commitear (`ab380d6`, `cambios_sin_commitear: true`); por eso la comprobación es por huella y no por commit.

3. Las curvas, byte a byte.

```
.venv/bin/python -m energia.linea_base tests/energia/datos/linea_base/precios_omie
shasum -a 256 runs/energia/*_linea_base_v1/curva_*.csv
```

- `curva_lunes_a_viernes.csv`: `2d58d0da4caef7fa990842f58cce6f1b93e2d454378d176864a24c9521a4abd5`.
- `curva_lunes_a_sabado.csv`: `702ce5ea37ed9ac068a17b2fdda162922925bd4d2adfa19add02a9ef829dfb75`.

Son las huellas que registra el anexo en `indicadores/informe.json` (`linea_base.huellas`), y los archivos del anexo son byte a byte esos. El `informe.json` nuevo difiere del anexo en dos valores: la huella de `equipos.yaml` (punto 1) y `precios.ejecucion`, que nombra la carpeta de prueba en lugar de la ejecución original. En un clon sin git, `run.json` deja `version_codigo` en null, con un aviso.

Dentro de un mismo clon, `--repetir` hace la misma comparación contra la v1 que ya existe y la deja en `comparacion.json`.

Comprobado el 11 dic 2026 y de nuevo el 15 dic 2026, antes de crear este repo, sobre una copia de `git archive HEAD`, sin historial, sin red y sin claves: las dos curvas salieron idénticas a las del anexo y `informe.json` difirió solo en esos dos valores.

## Código de cada ejecución

Por cada hash citado: los archivos de código que usó la ejecución y su sha256 en ese commit, y si son iguales en este repo.

- Cómo se armó. Los archivos son los módulos de entrada y los módulos de `energia/` y `core/` que importan, directa o indirectamente, leídos del commit (`git ls-tree` y `git show`, análisis estático de los `import`), más el prompt cuando la ejecución llama al modelo. El sha256 es de los bytes del archivo en ese commit. La columna final compara con el archivo de este repo y, si difiere, da las líneas agregadas y quitadas (`git diff --numstat`).
- Tres ejecuciones con cambios sin commitear (`precios_omie` sobre `ab380d6`, `linea_base_v1_repeticion` sobre `42ae9a1` y `eval_fase_1` sobre `12ba1f9`): el commit no dice qué bytes corrieron. Para precios vale la comprobación del lector por huella (punto 2). Para la repetición y la evaluación, el resultado es el que importa: la repetición reprodujo la v1 byte a byte y la evaluación dio 12 de 12, y las dos se repiten en un clon con el código de este repo (`energia.linea_base` y `energia.eval_fase_1`, sin red ni claves).
- Tres ejecuciones más con cambios sin commitear no tienen tabla, porque no son fuente de ninguna cifra: la sensibilidad del 14 dic, 12:41 (sobre `565faa2`), los gráficos del 14 dic, 16:00 (sobre `622709f`), y la evaluación del 15 dic (sobre `3290858`). Solo se comparan con su repetición en la tabla `reproducibilidad` del Cuaderno 02.
- Que un archivo difiera no invalida la ejecución: la ejecución quedó con el código de su commit y sus salidas tienen huella. Lo que se reproduce con el código de este repo son los datos de la línea de base (punto 3).

### 5d5f2e8

Commit completo: `5d5f2e808c895c6cc53d652c62429e990c51a818`. Ejecuciones: lector de OMIE (constante LECTOR_5D5F2E8).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |

### ab380d6

Commit completo: `ab380d615288f3f11d8f611a08040c04e6b3272d`. Ejecuciones: precios_omie (27 nov 2026, con cambios sin commitear).

Sin archivos: en ese commit todavía no estaba el código de la ejecución, que corrió con cambios sin commitear. Ver el punto 2.

### cb10560

Commit completo: `cb10560247927b6d10568d095986c6ddfe8cdc7f`. Ejecuciones: linea_base_v1.

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/grafico_linea_base.py` | `d135c06bd2cd9211ec747935b1882479c484c6049e5a0a7eb53416d27712004f` | no (+107 −57 líneas) |
| `energia/linea_base.py` | `800474b463a42d50b5042b58aef8f7682f5a0bae18d6937a212c01592482b7b7` | no (+73 −22 líneas) |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### 7b505fd

Commit completo: `7b505fd881cd9ee925c648f1d2a7da43e695c239`. Ejecuciones: indicadores_linea_base_v1.

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/grafico_linea_base.py` | `43aff021c7383af35a9ec592085da3558cd2a7365cbc5a0df3817af6476a346f` | no (+95 −45 líneas) |
| `energia/indicadores.py` | `f4064de3b75f9adb9b95b93f405936bab784c8500a98464f1cc2fc48efb80ee3` | no (+6 −4 líneas) |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### 2a15807

Commit completo: `2a158071d24ec760a8bb4d0dbf1341d363c4a12b`. Ejecuciones: graficos_cuaderno_01 (27 nov 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/estilo_graficos.py` | `482961dfefb24fb1f9d85fb39f2498325a47cceb0d8c8805615e0518662fb1b9` | no (+167 −3 líneas) |
| `energia/grafico_linea_base.py` | `070522b69769ba2942f6a90c4c3f4383a89a66af24923573ad5ff760152417a0` | no (+92 −16 líneas) |
| `energia/graficos_cuaderno.py` | `ee6a4c075b02b04ad75be48e14c90e6ff2ef94207ea01f144c3c6933b2284351` | no (+488 −11 líneas) |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### a011189

Commit completo: `a011189a469b4b422109a48f92028f4f74b51834`. Ejecuciones: graficos_cuaderno_01 (6 dic 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/graficos_cuaderno.py` | `af99277b8b37da54b7315627a528500d24f11ae68cc849f0a379ffec37044843` | no (+486 −10 líneas) |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### bc49def

Commit completo: `bc49defbc13ffa02ecdd63045a4a19e4728fa166`. Ejecuciones: planes_fase_1, eval_planes_fase_1.

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/evaluacion.py` | `3f6b68fcbffe74cc30f741d209c8136174a97349cc2b7e64f5dbf257eb2dedea` | no (+6 −6 líneas) |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/eval_planes.py` | `26f273d887f7e75f0c58f97561d812e186ee06a3a9889e4363bba4b3ea27673b` | no (+3 −2 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `96a3df3168696eba875c570c49ae076928674fd05e37bf226abab6597eb48434` | no (+13 −9 líneas) |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `66ccf4402d6d7be0734b35684db6a259b586ad83cd8cd5873661fb3cc7af7e27` | no (+99 −23 líneas) |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### f5b80d0

Commit completo: `f5b80d0183c2a5fbc0057f314ae30bffb9068895`. Ejecuciones: emisiones_red, emisiones_planes_fase_1.

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/emisiones_planes.py` | `5b25d870f4db110511277ed41e9ec00230129f910e7c23b2046045cbe28575e3` | no (+23 −8 líneas) |
| `energia/emisiones_red.py` | `ba3a3506441c2b895289d63c27569df28f86887330a6bc1e0908a27d3c319b3d` | no (+2 −2 líneas) |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `96a3df3168696eba875c570c49ae076928674fd05e37bf226abab6597eb48434` | no (+13 −9 líneas) |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `2b3c5f631d97a1ba406a0549d8c2b4f4d860f42344b2fc58a57c3f0b0f1ce4cc` | no (+95 −28 líneas) |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### 3ea8851

Commit completo: `3ea8851f09b1d95314899cb78fda4e4b03e4460c`. Ejecuciones: recomendacion_fase_1, decision_recomendacion_fase_1.

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `05a3c9d720c71b358fc3e78916075eb6942dd145c42ad03873dfc47604c021f6` | no (+2 −2 líneas) |
| `energia/emisiones_planes.py` | `5b25d870f4db110511277ed41e9ec00230129f910e7c23b2046045cbe28575e3` | no (+23 −8 líneas) |
| `energia/emisiones_red.py` | `ba3a3506441c2b895289d63c27569df28f86887330a6bc1e0908a27d3c319b3d` | no (+2 −2 líneas) |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `96a3df3168696eba875c570c49ae076928674fd05e37bf226abab6597eb48434` | no (+13 −9 líneas) |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `2b3c5f631d97a1ba406a0549d8c2b4f4d860f42344b2fc58a57c3f0b0f1ce4cc` | no (+95 −28 líneas) |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |
| `prompts/energia/analista_sistema.md` | `9ee2815f9f8e0fa95f84e1379077f4590f0070cedba37b7b1ecce175e47d87d6` | sí |

### ad6bbab

Commit completo: `ad6bbababeea72dc6ee0851da3b32097d91aa33e`. Ejecuciones: eval_fase_1.

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/evaluacion.py` | `3f6b68fcbffe74cc30f741d209c8136174a97349cc2b7e64f5dbf257eb2dedea` | no (+6 −6 líneas) |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `05a3c9d720c71b358fc3e78916075eb6942dd145c42ad03873dfc47604c021f6` | no (+2 −2 líneas) |
| `energia/emisiones_planes.py` | `5b25d870f4db110511277ed41e9ec00230129f910e7c23b2046045cbe28575e3` | no (+23 −8 líneas) |
| `energia/emisiones_red.py` | `ba3a3506441c2b895289d63c27569df28f86887330a6bc1e0908a27d3c319b3d` | no (+2 −2 líneas) |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/eval_fase_1.py` | `500fae0ae49504641bf38573a39462f5863b923097d103ec7fa8190b3e22df14` | no (+51 −22 líneas) |
| `energia/eval_planes.py` | `26f273d887f7e75f0c58f97561d812e186ee06a3a9889e4363bba4b3ea27673b` | no (+3 −2 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `96a3df3168696eba875c570c49ae076928674fd05e37bf226abab6597eb48434` | no (+13 −9 líneas) |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `2b3c5f631d97a1ba406a0549d8c2b4f4d860f42344b2fc58a57c3f0b0f1ce4cc` | no (+95 −28 líneas) |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sinteticos.py` | `ecf43e2fe3513606c1de49347c3d74c80e58319d7eb33d9652e85a7a20d4d0c9` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |
| `prompts/energia/analista_sistema.md` | `9ee2815f9f8e0fa95f84e1379077f4590f0070cedba37b7b1ecce175e47d87d6` | sí |

### 42ae9a1

Commit completo: `42ae9a1d69cc95446c24550dfbc5886902232b30`. Ejecuciones: linea_base_v1_repeticion (11 dic 2026, con cambios sin commitear).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/linea_base.py` | `96a3df3168696eba875c570c49ae076928674fd05e37bf226abab6597eb48434` | no (+13 −9 líneas) |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### 12ba1f9

Commit completo: `12ba1f9468ff015fa2ddaca21e7ef18421128c31`. Ejecuciones: eval_fase_1 (14 dic 2026, con cambios sin commitear).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/evaluacion.py` | `cc21484559b07c3c3e214f3b7d544b4b5901697e85a3112cfd6379d9cabc0861` | sí |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `45fda26dd4c22cadbc96ba6c30313554dfaccdd6dc9eb224083860609eea218f` | sí |
| `energia/emisiones_planes.py` | `5b25d870f4db110511277ed41e9ec00230129f910e7c23b2046045cbe28575e3` | no (+23 −8 líneas) |
| `energia/emisiones_red.py` | `2c0496ed6f04cdb9767bf16fdb1b946f9bb5796d05943873d7199545c881717a` | sí |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/eval_fase_1.py` | `500fae0ae49504641bf38573a39462f5863b923097d103ec7fa8190b3e22df14` | no (+51 −22 líneas) |
| `energia/eval_planes.py` | `26f273d887f7e75f0c58f97561d812e186ee06a3a9889e4363bba4b3ea27673b` | no (+3 −2 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `b905bce52838182567ceb1e99b6ba445d92c76e7a768a902b65e3caf800c2125` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `2b3c5f631d97a1ba406a0549d8c2b4f4d860f42344b2fc58a57c3f0b0f1ce4cc` | no (+95 −28 líneas) |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sinteticos.py` | `ecf43e2fe3513606c1de49347c3d74c80e58319d7eb33d9652e85a7a20d4d0c9` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |
| `prompts/energia/analista_sistema.md` | `9ee2815f9f8e0fa95f84e1379077f4590f0070cedba37b7b1ecce175e47d87d6` | sí |

### 622709f

Commit completo: `622709f5d5c9b9ccff91675556a66c204458f254`. Ejecuciones: sensibilidad_fase_1 (14 dic 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/emisiones_planes.py` | `0d1a50bb52683797a44b3c1738533b8d50e00cc51721255aadd82664221470ce` | sí |
| `energia/emisiones_red.py` | `2c0496ed6f04cdb9767bf16fdb1b946f9bb5796d05943873d7199545c881717a` | sí |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `0ef9f8565aa38bbc03863f4b26bf5b7a7864e34e0678faf1b3707dc0d070230d` | no (+163 −3 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `b905bce52838182567ceb1e99b6ba445d92c76e7a768a902b65e3caf800c2125` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `fdc2c616e9c273776f3aac235810e74376521f352cae1799ec4cfec80da36488` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sensibilidad.py` | `1dc4a53c3c858a67318cc3cc667200531502ee4f2b2c508694ab198ceb823d64` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### f7571a4

Commit completo: `f7571a446e6e4a29d08acde08b40f1aa567120ee`. Ejecuciones: graficos_cuaderno_02 (14 dic 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `45fda26dd4c22cadbc96ba6c30313554dfaccdd6dc9eb224083860609eea218f` | sí |
| `energia/emisiones_planes.py` | `0d1a50bb52683797a44b3c1738533b8d50e00cc51721255aadd82664221470ce` | sí |
| `energia/emisiones_red.py` | `2c0496ed6f04cdb9767bf16fdb1b946f9bb5796d05943873d7199545c881717a` | sí |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `e5d201a44663b6d29ba621cf71b6aff32d075cf05cdeb9d282892dfc0adba13d` | no (+56 −4 líneas) |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/graficos_cuaderno.py` | `5e023556cda21a869e0a9f7fb503e60e80c6d414c75ec48338cd7c38012d248e` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `b905bce52838182567ceb1e99b6ba445d92c76e7a768a902b65e3caf800c2125` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `fdc2c616e9c273776f3aac235810e74376521f352cae1799ec4cfec80da36488` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sensibilidad.py` | `1dc4a53c3c858a67318cc3cc667200531502ee4f2b2c508694ab198ceb823d64` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |

### de144b8

Commit completo: `de144b8d25a44caa97915901992ce36f7516f462`. Ejecuciones: eval_fase_1 (16 dic 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/evaluacion.py` | `cc21484559b07c3c3e214f3b7d544b4b5901697e85a3112cfd6379d9cabc0861` | sí |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `45fda26dd4c22cadbc96ba6c30313554dfaccdd6dc9eb224083860609eea218f` | sí |
| `energia/emisiones_planes.py` | `0d1a50bb52683797a44b3c1738533b8d50e00cc51721255aadd82664221470ce` | sí |
| `energia/emisiones_red.py` | `2c0496ed6f04cdb9767bf16fdb1b946f9bb5796d05943873d7199545c881717a` | sí |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `e5d201a44663b6d29ba621cf71b6aff32d075cf05cdeb9d282892dfc0adba13d` | no (+56 −4 líneas) |
| `energia/eval_fase_1.py` | `68f30c1212d6db839d1d4cc52e8205f81672dff6dec771f1b4d191aa9384554e` | sí |
| `energia/eval_planes.py` | `63b165219392b05fa6f65051673fd6532b5c8248ca8146bda587ffe2d9ee4b77` | sí |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `b905bce52838182567ceb1e99b6ba445d92c76e7a768a902b65e3caf800c2125` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `fdc2c616e9c273776f3aac235810e74376521f352cae1799ec4cfec80da36488` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sinteticos.py` | `ecf43e2fe3513606c1de49347c3d74c80e58319d7eb33d9652e85a7a20d4d0c9` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |
| `prompts/energia/analista_sistema.md` | `9ee2815f9f8e0fa95f84e1379077f4590f0070cedba37b7b1ecce175e47d87d6` | sí |

### 1c6dcd5

Commit completo: `1c6dcd516cf0b7da9bb50c254ecaf7704627d59f`. Ejecuciones: linea_base_v1_repeticion (17 dic 2026), eval_roturas_fase_1 (17 dic 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/evaluacion.py` | `cc21484559b07c3c3e214f3b7d544b4b5901697e85a3112cfd6379d9cabc0861` | sí |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `45fda26dd4c22cadbc96ba6c30313554dfaccdd6dc9eb224083860609eea218f` | sí |
| `energia/emisiones_planes.py` | `0d1a50bb52683797a44b3c1738533b8d50e00cc51721255aadd82664221470ce` | sí |
| `energia/emisiones_red.py` | `2c0496ed6f04cdb9767bf16fdb1b946f9bb5796d05943873d7199545c881717a` | sí |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `6db521da14c1ca7c704b0bf84d8c14b4f9aa2fbf419ab3d5b979276add034914` | sí |
| `energia/eval_fase_1.py` | `68f30c1212d6db839d1d4cc52e8205f81672dff6dec771f1b4d191aa9384554e` | sí |
| `energia/eval_planes.py` | `63b165219392b05fa6f65051673fd6532b5c8248ca8146bda587ffe2d9ee4b77` | sí |
| `energia/eval_roturas.py` | `1575566b4ae64265ea1be3d5e790fef181b719d52e05ab60141167f944300083` | sí |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `b905bce52838182567ceb1e99b6ba445d92c76e7a768a902b65e3caf800c2125` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `fdc2c616e9c273776f3aac235810e74376521f352cae1799ec4cfec80da36488` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sinteticos.py` | `ecf43e2fe3513606c1de49347c3d74c80e58319d7eb33d9652e85a7a20d4d0c9` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |
| `prompts/energia/analista_sistema.md` | `9ee2815f9f8e0fa95f84e1379077f4590f0070cedba37b7b1ecce175e47d87d6` | sí |

### 4eb6bbc

Commit completo: `4eb6bbcb7a8bff04e8e4a9b90e29a04e9b317444`. Ejecuciones: graficos_cuaderno_02b (17 dic 2026).

| Archivo | sha256 en el commit | ¿Igual en este repo? |
|---|---|---|
| `core/__init__.py` | `4fcaf0ab18b578447e405c85f652d0803683711e4bc0eca4078c624714ae3551` | sí |
| `core/config.py` | `b722abf80d6ff92980e5e61ed5399c3f7bbc4dc369bd11c6fba06e3c49aa4a55` | sí |
| `core/descarga.py` | `b1ba307c41300e1ef1cee050db5c8d3d130655933f38ffc578ed516e754cb2ce` | sí |
| `core/documentador.py` | `5da76ebcb8378889c0147109ecbd27b95dca0a60b65b4429e4b2611199e483e4` | sí |
| `core/llm.py` | `195f4544a197ba306cbd684ec2108a1d100cca98ddabefdcf9d781254ec1bafc` | sí |
| `core/prompts.py` | `a60b7a4ec509d97f90ab4716424fcc9fc1621e4ca126a2cdeb7c36ccbcb2cd1b` | sí |
| `energia/__init__.py` | `bc693cdc4aca51bdfe7f4648b7f5cf40937c3deab5d068cd58882a6ea60855db` | sí |
| `energia/analista.py` | `b3e609f71dcf60ad99b6cf0fb86a366804876c77a6fd8ee14eab66cc7bd4cd7b` | sí |
| `energia/bajar_precios.py` | `f6e1ca44091a9c342fad149939844e4602ebe2b10cf82095a4f622a84d10fc3a` | sí |
| `energia/calendario.py` | `bebcb0a28b2bcba39cfa931a193a48dd7c9e397124ad40119ee9d920517ae29d` | sí |
| `energia/campos.py` | `fa588f97d3242b0342220f99c8ecb1cdf892c2c7a8685270e2c7e0161e0db936` | sí |
| `energia/decidir.py` | `45fda26dd4c22cadbc96ba6c30313554dfaccdd6dc9eb224083860609eea218f` | sí |
| `energia/emisiones_planes.py` | `0d1a50bb52683797a44b3c1738533b8d50e00cc51721255aadd82664221470ce` | sí |
| `energia/emisiones_red.py` | `2c0496ed6f04cdb9767bf16fdb1b946f9bb5796d05943873d7199545c881717a` | sí |
| `energia/esios.py` | `a334fa80b95b23d27895aac962c89b21837c633a1fdbab77054ae4c40d4650a4` | sí |
| `energia/estilo_graficos.py` | `6db521da14c1ca7c704b0bf84d8c14b4f9aa2fbf419ab3d5b979276add034914` | sí |
| `energia/eval_roturas.py` | `1575566b4ae64265ea1be3d5e790fef181b719d52e05ab60141167f944300083` | sí |
| `energia/grafico_linea_base.py` | `46b964d513a1d3620669b524b5767d4eb8f1755d9aab85c955be46be5c55fe05` | sí |
| `energia/graficos_cuaderno.py` | `5e023556cda21a869e0a9f7fb503e60e80c6d414c75ec48338cd7c38012d248e` | sí |
| `energia/graficos_cuaderno_02b.py` | `1842c566824ed369f6e00bceb4f4cdcc8fe3f4136c15b9ba913e3d065ade8344` | sí |
| `energia/huella_planta.py` | `ebadd8b6859a54771738d9fcaa362a51f427c8ac17d90254c15da9b7718c1742` | sí |
| `energia/indicadores.py` | `4b602c8f496acfe6de3117c634f441bb0930f6ae9cff8da7c335fcf6fbfbf333` | sí |
| `energia/linea_base.py` | `b905bce52838182567ceb1e99b6ba445d92c76e7a768a902b65e3caf800c2125` | sí |
| `energia/omie.py` | `18477e06da198e04b929df69bce63533ed24296f2f66584e2208e6a5f324cd32` | sí |
| `energia/periodos.py` | `de75975ec9fe55e01ab488a1dea9452fcde76ac5392ee7bcdf128ffeca5d934d` | sí |
| `energia/planes.py` | `fdc2c616e9c273776f3aac235810e74376521f352cae1799ec4cfec80da36488` | sí |
| `energia/planta.py` | `24787d6f33d9b0d5f76e5ae9d91041757fb3e2f01277be7742f9a3a115ff7b11` | sí |
| `energia/redata.py` | `4b6ad0d497c59532ee0c6968509172d818efa94947223fbbd9d1f42bcfbaa30b` | sí |
| `energia/sensibilidad.py` | `1dc4a53c3c858a67318cc3cc667200531502ee4f2b2c508694ab198ceb823d64` | sí |
| `energia/yaml_estricto.py` | `4cfd13d3ef3bb14780e37677badfe815204736e4ac5f322ae4d8336648c479bc` | sí |
