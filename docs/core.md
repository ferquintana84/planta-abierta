# core: interfaz de la base común

> Copia congelada de una base común anterior, escrita para otro proyecto del autor y copiada a este repo el 26 nov 2026, en la versión 10 de su contrato. Dueño: Planta Abierta.

Dueño: Planta Abierta. La usa energia/, su único consumidor. Esta copia no se sincroniza con la base de origen.
Estado: versión 10-planta.1 del 27 nov 2026 (guardar() acepta .svg). La 10-planta, del 26 nov 2026, es copia de la versión 10 del 19 nov (contrato acordado el 8 nov 2026). Las versiones 1 a 10 se hicieron en la base de origen; desde la 10-planta, los cambios se hacen acá.

## Qué ofrece

Seis módulos, uno por responsabilidad. Ninguno sabe nada de la energía: la línea (por ejemplo "energia") es solo un dato.

- core.config: lee .env. Expone la clave y tres modelos: MODELO_BARATO (Haiku, por defecto), MODELO_MEDIO (Sonnet) y MODELO_FUERTE (Opus), con su precio por millón de tokens. Los precios se copian de la página oficial de Anthropic y se revisan cuando cambia un modelo.
- core.prompts: cargar("ruta/del/prompt.md") devuelve un Prompt con tres datos: .texto, .version (los primeros 8 caracteres de la huella del contenido) y .ruta (relativa a prompts/). Si el prompt cambia una coma, cambia la versión.
- core.documentador: Corrida(linea, nombre, entrada, tope_usd=None) abre una ejecución. Al abrir anota la versión del código (commit y si había cambios sin commitear) y la huella de la entrada. Cada paso se escribe apenas termina, así una caída deja guardado lo hecho. Al cerrar escribe el resumen y agrega la ejecución al índice de su línea. tope_usd es opcional: un número mayor que 0 que limita lo que puede gastar la ejecución (ver core.llm). corrida.costo, de solo lectura, dice cuánto lleva gastado la ejecución en USD. Además, corrida.registrar(paso, estado, salida, entrada=None) registra un paso sin modelo (una validación por código, una consulta a Europe PMC, la verificación de una cita), con nombre, estado y salida, sin tokens ni costo. corrida.guardar(archivo, texto) guarda un archivo extra en la carpeta de la ejecución (por ejemplo, un informe), con escritura atómica: o queda el archivo viejo entero o el nuevo entero. El nombre va en minúsculas, números, - y _, con extensión .json, .md, .txt, .csv o .svg, sin carpetas; no puede pisar run.json, pasos.jsonl ni resumen.md, y solo se usa dentro del with.
- core.llm: llamar(corrida, paso, mensajes, sistema=None, modelo=MODELO_BARATO, max_tokens=4096, esfuerzo=None, herramientas=None, esquema=None) hace una llamada a Claude con reintentos ante errores pasajeros, la registra como paso en la ejecución y devuelve una Respuesta con: texto, bloques (todos los de la respuesta, incluidos los pedidos de herramienta), stop_reason, objeto (si se pasó esquema), tokens de entrada y de salida, y costo.
  - sistema: un Prompt (queda registrada su versión) o un texto suelto, que se registra sin versión.
  - esfuerzo: low, medium, high, xhigh o max. Regula cuánto razona el modelo antes de responder, no el azar. Si es None, se usa el valor por defecto del modelo. Queda registrado en el paso. Si el modelo no acepta el valor, el paso queda fallido y llamar() avisa con un error; nunca se cambia por otro valor sin avisar.
  - herramientas: definiciones en el formato del SDK. llamar() no ejecuta herramientas: devuelve los pedidos, y el bucle (pedir, ejecutar, devolver el resultado) lo maneja quien llama.
  - esquema: un JSON Schema (objetos anidados, listas, enumerados, enteros con mínimo y máximo). La respuesta se valida contra el esquema y objeto trae el dato ya leído. Si no lo cumple, el paso queda fallido con la salida cruda registrada y llamar() avisa con un error.
  - tope: si la ejecución tiene tope_usd, antes de cada llamada se suma lo gastado más una reserva de salida (max_tokens por el precio de salida del modelo de esa llamada; en Haiku, el del tramo largo). Si esa suma pasa el tope, llamar() no llama a la API: registra el paso de modelo como fallido, con costo 0 y el error "tope alcanzado", que también se ve en resumen.md, y avisa con TopeDeCostoAlcanzado (un ErrorDeLlm). La salida queda cubierta por la reserva; lo único que puede pasar del tope es la entrada de la última llamada permitida, que no se conoce antes de llamar.
- core.evaluacion: evaluar(linea, nombre_set, funcion, tope_usd=None) corre un set de evaluación y devuelve el informe. core no sabe qué evalúa: los campos son texto y la lógica del proyecto entra como funcion.
  - nombre_set: el nombre de evals/<linea>/<nombre_set>.json (formato abajo). cargar_set(linea, nombre_set) lo lee y lo valida sin correr nada. Si el formato está mal, avisa con SetInvalido y un mensaje que dice qué y dónde, y no se abre ninguna ejecución. La versión del set son los primeros 8 caracteres del sha256 del archivo, igual que en los prompts.
  - funcion(corrida, entrada) recibe la ejecución abierta y la entrada del caso, y devuelve un dict. Los campos se nombran con puntos para entrar en dicts anidados ("novedad.ya_publicada"). Si no devuelve un dict, evaluar() avisa con SalidaInvalida.
  - Abre una Corrida llamada eval_<nombre_set>, con entrada {set, ruta, version, repeticiones}, y corre cada caso N veces. Cada repetición queda como paso de código <caso_id>/rep_<n>, con entrada {"caso": id} y la salida devuelta.
  - Una repetición que termina en ErrorDeLlm queda fallida; las demás se corren igual, pero el caso no pasa ningún comparador y el informe la lista aparte. TopeDeCostoAlcanzado corta la evaluación: el caso en curso queda "cortado", los que faltan "no corrido", y un set cortado nunca pasa. La ejecución cierra terminada, con informe. Cualquier otra excepción sube y la ejecución queda fallida, sin informe.
  - Comparadores por repetición (el caso pasa solo si pasan todas): igual (el campo es igual a un valor de esperado; true no es igual a 1), rango (número entre un mínimo y un máximo de esperado, inclusive) y contiene (el texto contiene el texto esperado, o la lista contiene el elemento esperado). Entre repeticiones: variacion_maxima (máximo menos mínimo menor o igual a variacion) y mayoria_igual (el valor más frecuente es mayoría estricta, más de la mitad de las repeticiones, e igual al esperado; un empate no pasa).
  - Un comparador pasa a nivel del set si la fracción de casos que lo pasan llega a su umbral. El set pasa solo si todos los comparadores llegan y no hubo corte.
  - Informe: se guarda en la carpeta de la ejecución como informe.json e informe.md, y la decisión de la ejecución dice si el set pasó.
  - Diferencia: compara contra la última ejecución anterior del mismo set que tenga informe, buscándola en runs/<linea>/indice.jsonl. Lista caso por caso qué comparadores pasaron de pasar a no pasar y al revés, los casos nuevos y quitados, y avisa si cambió la versión del set.
- core.descarga: descargar(corrida, paso, url, params=None, encabezados=None, formato="json", secretos=(), tiempo_maximo=30, reintentos=4) baja una URL por GET y devuelve una Descarga con: contenido (el JSON ya leído, el texto o los bytes, según formato sea "json", "texto" o "bytes"), estado (HTTP), intentos y huella (primeros 8 caracteres del sha256 de los bytes tal como llegaron). core no sabe de ninguna fuente: la url, los params y los encabezados los arma cada proyecto. Los params se suman a los que ya traiga la url.
  - Reintentos: ante fallas de conexión, tiempos agotados, 429 y 5xx, hasta reintentos veces más (con 4, hasta 5 intentos). Espera 1, 2, 4, 8… segundos, cada una entre la mitad y una vez y media, sin pasar de 60 s. Si el servidor manda Retry-After (en segundos o como fecha), espera eso; si pide más de 60 s, no espera y avisa enseguida con EsperaDemasiadoLarga, que dice cuántos segundos pidió. Un 4xx que no sea 429 no se reintenta.
  - Registro: cada descarga es un solo paso de código, con entrada {url, formato} y salida {estado_http, bytes, intentos, duracion_s, huella, resumen}; si falla, error en lugar de resumen. El resumen es corto (la forma del JSON, el comienzo del texto o la cantidad de bytes), nunca el cuerpo completo. Para guardar el cuerpo se usa corrida.guardar().
  - Secretos: los encabezados nunca se registran. Los parámetros nombrados en secretos (por ejemplo ("token",)) quedan como *** en el registro y en todo mensaje de error, incluido el pedazo de cuerpo. Una clave va en encabezados o en un parámetro nombrado en secretos.
  - Errores, todos ErrorDeDescarga con estado e intentos: ReintentosAgotados, EsperaDemasiadoLarga (con los segundos pedidos), PedidoRechazado (un 4xx que no es 429, u otro estado no 2xx), RespuestaNoEsJson (con el estado y un pedazo corto del cuerpo) y ParametroInvalido (antes de salir a la red, sin registrar paso). En los cuatro primeros el paso queda fallido.
  - Se identifica con un User-Agent fijo, planta-abierta/1.0 (core.descarga), sin datos personales. Sigue redirecciones.

Y un comando: python -m core.gasto muestra el gasto del mes, separado por línea.

## Formato de cada ejecución

runs/<linea>/<fecha-hora>_<nombre>/
- run.json: línea, nombre, carpeta (relativa a la raíz del repo, por ejemplo runs/energia/...), version_codigo, inicio, fin, estado (en curso, terminada o fallida), entrada, huella_entrada, tope_usd, la lista de versiones de cada prompt usado (por ruta, en orden de aparición), modelos, tokens totales, costo total, cantidad de pasos, la decisión final, si falla, el error, y avisos (lista; vacía si no hubo).
  - version_codigo: {"commit": hash completo, "cambios_sin_commitear": true o false}, leído con git en modo solo lectura (rev-parse y status --porcelain). Los archivos sin seguimiento cuentan como cambio. No se guarda la lista de archivos. Si git no está o falla, queda en null y avisos dice por qué; la ejecución sigue.
  - huella_entrada: primeros 8 caracteres del sha256 de la entrada tal como figura en run.json, pasada a JSON con claves ordenadas, sin espacios (separadores "," y ":") y en UTF-8. Dos entradas iguales con las claves en otro orden dan la misma huella.
  - tope_usd: el tope pedido, o null.
- pasos.jsonl: una línea por paso, escrita al terminar el paso: número, nombre, estado (hecho o fallido), hora de fin, modelo, versión del prompt, tokens, costo y la salida. Cada paso suma su tipo (modelo o código) y, si es de modelo, el stop_reason y el esfuerzo. Los tokens de los pasos de modelo se separan en entrada, salida, lectura de caché y escritura de caché de 5 minutos y de 1 hora. Los pasos de modelo suman error: null, o el motivo si el paso no llegó a la API (por ejemplo, "tope alcanzado").
- resumen.md: lo mismo, para leer sin abrir código.

runs/<linea>/indice.jsonl: una línea por ejecución cerrada (terminada o fallida), agregada al cerrar con una sola escritura: inicio, nombre, carpeta, estado, costo, duracion_s, pasos, version_codigo y huella_entrada. Una ejecución cuyo proceso muere sin cerrar no entra al índice y su run.json queda "en curso"; su gasto igual se cuenta, porque core.gasto suma desde pasos.jsonl. El índice sirve para listar ejecuciones; para el gasto manda pasos.jsonl.

## Formato de un set de evaluación

evals/<linea>/<nombre>.json, versionado con git. Cada proyecto es dueño de su subcarpeta.

```json
{
  "nombre": "novedad",
  "repeticiones": 3,
  "comparadores": [
    {"tipo": "igual", "campo": "novedad.ya_publicada", "esperado": "ya_publicada", "umbral": 1.0},
    {"tipo": "rango", "campo": "puntaje", "minimo": "puntaje_min", "maximo": "puntaje_max", "umbral": 0.8},
    {"tipo": "contiene", "campo": "genes", "esperado": "gen", "umbral": 1.0},
    {"tipo": "variacion_maxima", "campo": "puntaje", "variacion": 1, "umbral": 0.9},
    {"tipo": "mayoria_igual", "campo": "veredicto", "esperado": "veredicto", "umbral": 0.9}
  ],
  "informativos": ["novedad.explicacion"],
  "casos": [
    {"id": "c1", "entrada": {"hipotesis": "..."}, "esperado": {"ya_publicada": false, "puntaje_min": 3, "puntaje_max": 5, "gen": "TP53", "veredicto": "sigue"}, "metadatos": {"fuente": "revisión manual"}}
  ]
}
```

- nombre: igual al nombre del archivo. repeticiones: entero mayor o igual a 1.
- comparadores: al menos uno. umbral es la fracción de casos que tienen que pasar (mayor que 0 y hasta 1). esperado, minimo y maximo nombran un campo de esperado de cada caso, no traen el valor. variacion es un número mayor o igual a 0. Cada comparador se identifica como tipo(campo); no puede haber dos iguales.
- informativos: campos que se muestran, esperado contra obtenido, sin decidir nada.
- casos: al menos uno, con id único, entrada (lo que recibe funcion), esperado (con todo lo que piden los comparadores) y metadatos opcionales, que no se usan para decidir.
- Una clave desconocida es error: así un error de tipeo no pasa en silencio.

informe.json: set (nombre, linea, ruta, version, repeticiones), carpeta, estado (completa o cortada por tope), corte (el motivo, o null), veredicto (pasa o no pasa), comparadores (por cada uno: id, pasaron, casos, fraccion, umbral, alcanza), repeticiones_fallidas, casos (por cada uno: id, estado, pasa, comparadores con pasa y motivo, informativos, metadatos y repeticiones), costo, tope_usd y diferencia. informe.md: lo mismo, para leer.

## Ejemplo de uso

```python
from core.documentador import Corrida
from core.prompts import cargar
from core.llm import llamar

with Corrida(linea="energia", nombre="ejemplo", entrada={"caso": "planta_1"}) as corrida:
    sistema = cargar("energia/ejemplo.md")
    r = llamar(corrida, "proponer", mensajes=[...], sistema=sistema)
    corrida.registrar("validar", "hecho", salida={"filas": 10})
    corrida.decision("Propuesta lista; la revisa una persona")
```

## Reglas

- energia/ usa solo lo que figura acá. Lo que falte se agrega a la base en un commit con prefijo core: y se anota abajo.
- Un cambio que rompe esta interfaz lo decide la persona responsable del repo y se anota abajo con fecha.
- Nunca se registran claves, encabezados HTTP ni el contenido de .env.
- Previsto: retomar una ejecución cortada desde el último paso hecho. Se construye cuando energia/ la necesite.

## Cambios

- 8 nov 2026: versión inicial.
- 9 nov 2026: versión 2. llamar() suma max_tokens, temperatura, herramientas y esquema, y devuelve bloques, stop_reason y objeto. Corrida suma registrar() para pasos sin modelo. Pedido de Fenotipo Reversible, otro proyecto público del autor que usaba la misma base, del 8 nov.
- 11 nov 2026: versión 3. llamar() cambia temperatura por esfuerzo, porque la API rechaza temperature en los modelos que usamos. La estabilidad entre ejecuciones sale del prompt, de la salida estructurada y de la regla de que el modelo puntúa y el código decide. pasos.jsonl registra el esfuerzo de cada paso de modelo.
- 11 nov 2026: versión 4. Prompt suma .ruta, relativa a prompts/, para que run.json diga qué prompt tiene qué versión. No rompe nada de la versión 3.
- 11 nov 2026: versión 5. run.json suma carpeta, cantidad de pasos y error, y guarda la lista de versiones de cada prompt; pasos.jsonl suma la hora de fin y separa los tokens de caché. Detalle que surgió al construir el documentador; no rompe nada de la versión 4.
- 11 nov 2026: versión 6. max_tokens por defecto sube de 1024 a 4096, porque el razonamiento de los modelos cuenta dentro de max_tokens y con 1024 una respuesta con esquema se puede cortar. Es un techo: solo se paga lo generado. Si la respuesta se corta, llamar() lo dice explícitamente.
- 18 nov 2026: versión 7. Suma Planta Abierta (energia/) como consumidor de la base. No cambia la interfaz.
- 18 nov 2026: versión 8 (ejecución reproducible y con tope). Corrida suma tope_usd opcional y corrida.costo de solo lectura; llamar() suma TopeDeCostoAlcanzado y no llama a la API si lo gastado más la reserva de salida pasa el tope. run.json suma version_codigo, huella_entrada, tope_usd y avisos; los pasos de modelo suman error. Cada línea suma runs/<linea>/indice.jsonl. Para Fenotipo y Planta Abierta. Todo lo nuevo es opcional o se agrega: no rompe nada de la versión 7.
- 19 nov 2026: versión 9 (evaluación). Suma core.evaluacion: evaluar(), cargar_set(), los sets en evals/<linea>/, cinco comparadores con umbral por set, informe.json e informe.md, y la diferencia contra la ejecución anterior del mismo set. Corrida suma guardar() para archivos extra con escritura atómica. Para Fenotipo y Planta Abierta. Todo lo nuevo se agrega: no rompe nada de la versión 8.
- 19 nov 2026: versión 10 (descarga). Suma core.descarga: descargar() con reintentos ante fallas pasajeras, Retry-After con techo de 60 s (si pide más, falla enseguida con EsperaDemasiadoLarga), registro como paso de código sin encabezados ni cuerpo, secretos tapados y errores propios. httpx2 pasa a figurar en requirements.txt. Corrige en core.evaluacion el mensaje de contiene cuando el obtenido es texto y el esperado no. Para Fenotipo y Planta Abierta. Todo lo nuevo se agrega: no rompe nada de la versión 9.
- 26 nov 2026: versión 10-planta. Copia para Planta Abierta; cambia el User-Agent. No cambia la interfaz.
- 27 nov 2026: texto, «corrida» pasa a «ejecución» en la prosa; no cambia la interfaz.
- 27 nov 2026: versión 10-planta.1. guardar() acepta también .svg, para guardar gráficos en la carpeta de la ejecución (pedido de energia/, para sus gráficos). El título de resumen.md pasa de «Corrida» a «Ejecución»; la clase Corrida y runs/ no cambian. Se agrega: no rompe nada de la versión 10-planta.
