# geophis: decisiones y evidencia

Este documento explica **por qué** geophis hace las cosas como las hace. Cada regla de la librería salió de un error real o de una medición, y aquí está contado ese origen: qué pasaba antes, qué se midió, qué se decidió y qué alternativas se probaron y se descartaron.

## Para quién es

- **Para quien mantiene la librería.** Antes de cambiar una regla que parece rara o excesiva, busca aquí por qué existe. Casi todas protegen contra un defecto que ya pasó y que no avisaba.
- **Para quien tiene que defender una cifra.** Si en una memoria técnica te preguntan por qué la clase de pendiente más alta no pasa por el filtro de manchas, o por qué se usó un TIN y no un spline, la medición que lo respalda está aquí.
- **Para no repetir pruebas.** La última sección resume lo que ya se probó y no sirvió.

La versión anterior de este documento, con el detalle función por función, está en el historial de git (`git show f21d5c3:docs/DECISIONES.md`).

No es una guía de uso. Para escribir un script, la referencia es `GEOPHIS.md`, que tiene las firmas de las funciones, las recetas y las reglas en forma corta. Este documento no se carga en el Proyecto de Claude: duplicaría el peso sin ayudar a escribir scripts.

**Sobre las cifras.** "Un predio real" es un predio de trabajo de la región, medido con la cartografía estatal de curvas de nivel (equidistancia de 20 m) y la red hidrográfica estatal. Los predios van de 1 665 a 9 094 ha. Las cifras se dan para que se entienda el tamaño del efecto, no como constantes.

## Glosario mínimo

- **Equidistancia (e):** el salto de cota entre dos curvas de nivel, 20 m en la cartografía de trabajo.
- **Separación (λ):** la distancia horizontal media entre curvas vecinas. Manda sobre casi todo: el tamaño de píxel útil, cuánto ondula un spline, cuánto muestrear.
- **UMM:** unidad mínima de mapeo, la mancha más chica que se entrega. Sale de la escala: 2 mm en el papel, o sea 2 500 m² a 1:25 000.
- **h:** el tamaño de píxel del modelo digital de elevación (MDE).
- **Techo y piso de h:** un techo es un valor que `h` no debe superar (si no, la clase no se ve); un piso, uno que no debe bajar (si no, aparecen pendientes falsas).
- **w:** el ancho real de la franja de pendiente más alta (la "cinta" del escarpe), medido sobre la carta.
- **Sieve:** el filtro que absorbe las manchas menores a la UMM en su vecina más grande.
- **La carta:** las curvas de nivel originales. Es el juez externo: lo que dicen las curvas no depende de cómo se interpoló el MDE.
- **TIN, spline, malla:** los tres interpoladores. El TIN une puntos de las curvas con triángulos planos; el spline ajusta una superficie suave alrededor de cada celda; la malla ajusta una sola superficie suave para todo el predio.

## 1. Ningún número sin procedencia

### Qué se decidió

Un script no escribe a mano ninguna cantidad que se pueda medir. Las mide `derivar_parametros`, que devuelve cada valor con su **fuente** (declarado, medido, derivado, convención o default) y su **origen**. La guarda es `sin_medir`, la lista de lo que nadie eligió: el script se detiene si no está vacía. `derivar_parametros` imprime la procedencia completa en consola al terminar, para revisarla; no va al entregable.

### Por qué

Al pasar un cálculo de un script a otro se perdieron cuatro decisiones que nadie había escrito, y la misma clase de pendiente pasó de **14.86 ha a 4.35 ha** sin que nada avisara. Con `h` puesto a ojo bajó a 1.68 ha. Las cuatro decisiones eran:

1. La UMM derivada de la escala, y no puesta a ojo.
2. El tamaño de píxel calculado con el ancho **medido** de la cinta (`w` = 15.5 m) y no con el geométrico (20 m): `h` pasaba de 5.17 a 6.67 m.
3. El número de vecinos del spline medido, y no el 48 por defecto.
4. La clase más alta exenta del filtro de manchas.

Un `48` escrito a mano y un `48` medido se ven igual en el código, en la consola y en el mapa. La única forma de distinguirlos es que el número lleve su procedencia.

### Detalles que costaron

- **El default de vecinos (48) se llevó el 12 % de la clase alta.** No estaba escrito en ninguna parte del script que lo usó. Con la rodilla medida (90), ese 12 % desapareció: era terraceo, no terreno.
- **Convertir un valor a `int` o `float` borra su procedencia.** Una segunda llamada recibía el `48` ya convertido y lo marcaba como medido: la tabla de procedencia decía "48 medido" sin que nadie hubiera medido nada. Por eso un valor que ya trae procedencia se respeta tal cual.
- **Convención y default se separan.** Las convenciones de oficio (2 mm de lado mínimo, 4 píxeles por UMM, 3 celdas para trazar, cuantil 90) son iguales en todos los predios y no hay medición que las sustituya. Si salieran en la lista de "sin medir", esa lista tendría cinco nombres en cada corrida y se dejaría de mirar.
- **Lo medido depende de sobre QUÉ capa se midió.** La misma carta recortada al predio da un blanco de 10.28 ha, y recortada al cuadro de trabajo da 16.14. Por eso la tabla guarda la huella de las capas (entidades, CRS, extensión).
- **Medir cuesta, y se repetía.** Cada llamada a `derivar_parametros` volvía a medir la separación, el zigzag y el ancho de la cinta: entre 145 y 192 s. Con dos métodos y la segunda pasada eran cuatro llamadas. Ahora una llamada puede reusar lo medido por otra (`medidos=`): 0.7 s, y falla si las capas no son las mismas.

### Cifras firmes de un predio

Una vez que la primera corrida de un predio se revisa a mano, sus cifras se fijan en el script y cualquier cambio posterior que las mueva levanta un error. Con eso, la caída de 14.86 a 4.35 ha habría salido como error y no como una tabla nueva igual de creíble. Pero una cifra firme también puede ser un defecto que nadie miró: un faltante de **0.22 ha** se citó durante ocho versiones como "redondeo" y era el hueco del filtro de manchas (sección 3).

## 2. Superficies que cuadran

### El área se calcula al final

La superficie de cada polígono se calcula después del último paso que mueve la geometría, no solo después de recortar y reproyectar. `borrar` y `resolver_por_prioridad` recortan al final de la cadena y dejaban la columna de área desactualizada. Con la longitud pasó lo mismo en hidrología: calcular la longitud y luego recortar dejaba la columna diciendo **71.0 km sobre una geometría de 60.7 km** (14 % de más). `guardar` ahora avisa cuando la columna no cuadra.

### La comprobación de partición mide tres cosas por separado

Comprobar que las clases cubren el predio exige medir aparte el hueco (predio sin cubrir), el exceso (lo que se sale) y el doble conteo (lo que está en dos clases). Una cifra neta compensa: 0.5 ha sin cubrir dentro y 0.5 ha fuera dan cero. En un predio real el cierre neto daba **0.04 ha** mientras la superficie realmente no cubierta era **1.30 ha**. Y en el predio de referencia el doble conteo valía 0.0000 ha exactas mientras el hueco valía 0.22: una guarda que solo mirara el solape habría dado la capa por buena.

La tolerancia no tiene valor por defecto. Una tolerancia de 1 ha, heredada de un ejemplo, dejó pasar el hueco de 0.22 ha durante ocho versiones.

### Cuando la capa viene de un ráster

Una capa que pasó por una malla de celdas tiene el borde en escalera, y discrepa de su polígono hasta media celda a cada lado. La tolerancia correcta es el perímetro por media celda (`tolerancia_rasterizacion_ha`), que depende de lo dentado del contorno y no del área. **Recortar contra el polígono no arregla el cierre, lo empeora** (de 0.04 a 1.30 ha en un predio real): quita lo que sobra pero no puede añadir lo que la malla nunca cubrió.

### Otras decisiones de geometría

- **Máscaras con todas las celdas tocadas.** Si una máscara solo pinta las celdas cuyo centro cae dentro, la celda mordida por el lindero no se poligoniza nunca y la capa cierra con menos superficie que el predio. La fuga es de perímetro por píxel entre 8.
- **Simplificar polígonos como cobertura.** Simplificando cada polígono por su cuenta salían **40.03 ha de hueco y 29.81 ha de solape** en un predio real. Simplificar la cobertura completa resuelve eso, pero fallaba sobre la salida de la poligonización (330 polígonos rechazados en un predio y 154 en otro): rasterio no pone vértice en las juntas en T. `coverage_clean` de shapely 2.2 pone ese vértice sin mover superficie; un solape real sigue siendo error.
- **Cerrar rendijas por la unión, no por polígono.** Un cierre morfológico polígono por polígono invadía al vecino: 261 ha de solape.
- **La cadena del índice de vegetación sin cerrar rendijas.** Junto con el simplificado de entonces metía **303.74 ha de doble conteo** sin avisar. `simplificar` por cobertura volvió a la cadena: solape 0 en un predio real.
- **Reparar geometrías con `make_valid`, no con `buffer(0)`**: en un polígono en forma de moño, `buffer(0)` se queda con media superficie.
- **El más cercano, sin duplicar.** El join al más cercano devuelve una fila por empate, y una capa pasó de **61 a 2 413 filas** sin avisar. `cercano` deja una fila por entidad y cuenta los empates.
- **Seleccionar por ubicación no es un join.** El join espacial duplica la fila si dos entidades la tocan; para filtrar, inflaba el total en silencio.
- **`separar_multipartes` envuelve dos argumentos de `explode`.** `index_parts=False` evita la columna de índice de parte y `reset_index(drop=True)` deshace el MultiIndex que `explode` deja puesto. Sin los dos, el `iloc[[k]]` o el `.loc` de la línea siguiente se comporta de otra forma, y ese es el patrón que sigue (elegir la pieza mayor, recorrerlas por índice).
- **`fusionar` comprueba también el nombre de la columna de geometría.** Con nombres distintos (`geometry` y `geom`), `concat` alinea por nombre y saca una capa con dos columnas de geometría, cada una medio llena de nulos: la mitad de las entidades queda fuera de la columna activa y `superficie_total_ha` devuelve la de media capa. Es el mismo modo de fallo que escribir el literal `"geometry"` en vez de `gdf.geometry.name`.
- **El default `superficie_ha` no se acorta** aunque no sobreviva a un .shp: el nombre largo es el correcto en GeoPackage y en `exportar_tabla`, que es donde el default se lee.
- **`superficie_total_ha` y `longitud_total_m` miden en plano y no se funden con `superficie_total` y `longitud_total`.** Las guardas que las usan (`comprobar_particion`) las restan del `.area` de shapely, que es plana; una medida geodésica de un solo lado daría un hueco falso.
- **`margen_salida` de `cuadros_mde` sigue en 0** aunque para pendiente haga falta `2 * resolucion`: cambiar el default movería el extent, y con él las cifras, de todo lo que ya llama sin el argumento.
- **`partir_por_linea` parte con líneas, no poligonizando.** Poligonizar bordes y líneas juntos pierde los atributos y obliga a recuperarlos en un paso aparte.

## 3. Clases de pendiente

### La clase más alta es una cinta, no una mancha

La pendiente más empinada (más de 100 %) aparece en los escarpes como una franja angosta y larga. Sobre una banda de 15.5 m de ancho, alcanzar una UMM de 0.25 ha exige 162 m continuos. Aplicar la UMM por superficie borraba entre el **47 y el 55 % del escarpe**, que es terreno real. Por eso esa clase queda exenta del filtro de manchas y la UMM se aplica como ancho mínimo: la cifra que se entrega es un piso defendible, y esa salvedad va pegada a la cifra.

### Una sola pasada del filtro

La receta anterior pasaba el filtro de manchas a todas las clases, luego a ninguna, y se quedaba con la clase alta de la versión sin filtrar. No era una partición: el filtro no borra, **reasigna** cada mancha chica a su vecina mayor, y así metía en la clase alta píxeles que en la versión sin filtrar eran de otra clase. Esos píxeles no estaban en ninguna de las dos capas y desaparecían. En el segundo predio en que se aplicó dejó **43.21 ha de hueco** (0.9 % del predio). En el primero el hueco era casi cero y la receta pasó por buena.

La solución es una sola pasada con la clase alta exenta: ni absorbe ni es absorbida, sale idéntica píxel a píxel y no hay hueco ni doble conteo.

### El ancho de la cinta se mide

Sin medirlo, el ancho de la clase alta se calcula como equidistancia entre pendiente (20 m para 100 %). Medido sobre la carta, reconstruyendo la banda donde las curvas están más juntas que esa separación, dio **15.5 m**, y con eso el tamaño de píxel bajó de 6.67 a 5.17 m. La medición también da el área que la carta sostiene en esa clase: el **blanco cartográfico** contra el que se compara el MDE. La medición es externa al MDE a propósito: la clase alta del MDE se juzga contra la cartografía, no contra un derivado del mismo ráster que la produjo. En el predio de referencia, usar el ancho medido en vez del geométrico mueve `h` un 30 %.

`ancho_banda` recorta las curvas por dentro a la zona engordada con el corte mayor. Es exacto (más allá de ese alcance ninguna geometría cambia el resultado) y es lo que la hace usable con cartografía estatal: sin ese recorte, el buffer se aplica a la multilínea completa de cada nivel, agota la memoria y el sistema mata el proceso sin traza.

Dos cuidados: el zigzag del trazo se cancela en el ancho pero manda en el área (pasar zigzag 1.0 por descuido infla el blanco por el factor entero), y el largo de los tramos de la banda es largo de trazo, que hay que dividir entre el zigzag (con zigzag 1.408, olvidarlo son 40 puntos porcentuales de "escarpe visto"). Y la escalera de cotas se toma de las curvas completas, antes del recorte: si no, dos niveles separados 2e quedan como contiguos y aparece una banda que no existe.

### Un predio sin la clase alta la entrega en 0 ha

Cuando la carta no tiene ninguna banda de la clase alta dentro del predio, eso es una medición: el blanco es **0 ha**, fuente `medido`. Antes, el ancho de la cinta quedaba como `default` y la guarda de "sin medir" detenía la receta, aunque nadie hubiera dejado de elegir nada. Con la ladera uniforme al 20 % (curvas cada 100 m, equidistancia 20 m) y rangos hasta `>100`, la receta del spline no podía terminar. Ahora termina: `sin_medir` sale vacío, el ancho geométrico (20 m) entra como `derivado` porque solo acota el píxel, la resolución sale de 50 m (manda el piso antialias) y todo el predio cae en 15-45. Con una ladera fuerte (curvas cada 15 m, 133 %) no cambia nada.

- **Se separa en `ancho_banda`, no en quien la llama.** "Sin banda" y "`zona` y `curvas` no se pisan" daban el mismo mensaje, y solo el primero es un resultado. Quien llama no puede distinguirlos cuando el zigzag llega dado a mano o reusado; `ancho_banda` sí, porque ve si hay curvas dentro de `zona`. El primero levanta `SinBanda` y el segundo un `ValueError` llano.
- **Los vecinos se declaran en 90.** La rodilla se mide sobre la clase alta y aquí no hay qué medir. Es el mismo caso que los rangos bajos de la cascada (§5).
- **Las piezas de la clase alta que saque el MDE se reportan, no se reclasifican.** Pueden salir por rizo o por curvatura cerca del umbral. La cifra que se entrega es la de la carta; reclasificar cambiaría una cifra sin medición que lo respalde.
- **El juez entre métodos no aplica.** Con blanco 0 el porcentaje del blanco divide entre cero y no hay escarpe que ver: `juzgar_clasificaciones` levanta `SinBanda` y manda a la receta del spline.

### Cuántos píxeles mide la UMM

`min_pixeles` se redondea hacia arriba porque la UMM es un mínimo (redondear dejaría pasar manchas de 361 m² con UMM de 400). Es un entero que salta de golpe al cambiar `h`, y como el filtro absorbe en vez de borrar, endurecerlo puede **agrandar** una clase: a `h` = 19 m, la clase alta medía 1 491.89 ha con 1 píxel mínimo y 1 733.38 con 2.

### Qué corte se puede entregar

`sostenimiento_por_clase` mide, para cada corte acumulado (≥ 35, ≥ 45...), la separación que sostienen las curvas dentro de esa clase. Un corte se entrega si el píxel cabe en el objeto y además no está bajo el piso de pendiente falsa. Dos hallazgos:

- **La separación sostenida es estable al 1 % frente a `h`** (dos predios, tres cortes, `h` de 20 a 52 m): el ancho del objeto es del terreno, no del píxel. Basta una interpolación.
- **El piso se calcula con la separación de ESA clase, no con la global.** En un predio mayormente suave, el piso global describe el llano: 37.0 m contra 15.5 m locales, un factor de 2.4, y con el global se condenaba una clase que sí era resoluble.

La condición es necesaria y no suficiente: un MDE externo de 15 m cumplía `9.6 ≤ 15 ≤ 19.2` y perdía el 90 % de la banda.

### El escarpe visto

Para comparar métodos se mide qué fracción del largo del escarpe de la carta cae dentro de la clase alta del MDE. Se citó así en un predio: "el MDE ve el 56 % del escarpe (10 436 m efectivos)". Comparar áreas premiaría al método que dibuja la cinta más ancha.

## 4. Del vector al MDE

Esta sección aplica cuando la carta de curvas es la única fuente de altura. Con un MDE medido (LiDAR, dron, oficial) se parte de él.

### Curvas desde un MDE ya hecho

`curvas_de_nivel` no suaviza; la receta M1 pasa antes el MDE por `suavizar_raster`. Al principio no hubo filtro: en una superficie sintética, engrosar la celda limpiaba casi igual. Con un MDE real se vio la diferencia. Medido en dos hojas de terreno de INEGI (E13A19A1 y A3, fotogrametría, píxel de 5 m), en un recorte de 4 x 4 km y con curvas cada 5 m:

| Hoja | Método | Curvas | De menos de 50 m | Cambio de cota (RMS) | Desplazamiento mediano |
|---|---|---|---|---|---|
| A1 | sin tratar | 1 815 | 1 482 | 0 | 0 |
| A1 | `remuestrear` a 10 m | 350 | 164 | 0.16 m | 1.3 m |
| A1 | `suavizar_raster`, 5 m | 336 | 143 | 0.13 m | 1.1 m |
| A3 | sin tratar | 349 | 170 | 0 | 0 |
| A3 | `remuestrear` a 10 m | 197 | 31 | 0.22 m | 0.8 m |
| A3 | `suavizar_raster`, 5 m | 187 | 21 | 0.17 m | 0.6 m |

El filtro limpia algo más y mueve menos el terreno, a cambio de unas dos veces más vértices. `sigma` va en metros y no en píxeles para que el valor no cambie de sentido con la resolución. No se aplica solo: en un MDE interpolado de curvas con cotas de -177 m, el filtro dejó las curvas más limpias e igual de falsas.

Aligerar con `simplificar` es peor: trata cada línea por su cuenta. Con curvas cada 1 m, 129 cruces entre cotas distintas con tolerancia de 5 m, y ninguno con 1 y 2 m.

### El norte arriba se fija al leer

Los .xyz de INEGI vienen de sur a norte y sin CRS. `remuestrear` devolvía todo NaN sin avisar, y la orientación y el sombreado, que dan por hecho que la fila 0 es el norte, habrían cambiado norte por sur. Se voltea en los lectores (`cargar_raster`, `cargar_bandas`, `recortar_raster`, `mosaico`) y no en cada función, para que ninguna tenga que acordarse. El CRS se declara con `crs=`, como en `cargar`.

### Leer una banda de varias se avisa

`cargar_raster`, `recortar_raster` y `mosaico` leían la banda 1 de un archivo multibanda sin decirlo. Al pedir un NDVI recortado a un predio, la IA no encontró cómo recortar dos bandas y cargó la imagen entera. No se resolvió con una receta: `recortar_raster` recibe `bandas=` y las tres avisan si el archivo trae más bandas de las que se leyeron. Sin `bandas=` se sigue leyendo la 1, para no cambiar los scripts que ya existen; pasar `bandas=1` calla el aviso.

### La separación entre curvas se mide por G'(0)

La separación media se calculaba como área entre longitud de curvas. El zigzag del trazo la sesga a la baja: 59.36 m contra **74.93 m** medidos por la derivada en cero de la escalera de buffers, un 26 % menos, y con el valor sesgado la clase de más de 100 % daba 7.16 ha en vez de 4.37. La separación así medida es una media armónica dominada por lo empinado, y subestima los llanos.

### Separación sobre el extent, zigzag sobre el predio

Son dos mediciones con dominios distintos. La separación gobierna cómo ondula el spline, que se construye sobre todo el extent del MDE; el zigzag convierte un muestreo de terreno en uno de trazo y debe describir las curvas del predio. Sacarlas de la misma pasada deja una en el dominio equivocado: la separación da 76.15 m sobre el polígono, 74.90 sobre su rectángulo y 68.34 sobre el rectángulo más 1 500 m; el zigzag, 1.413 sobre el polígono y 1.26 sobre el rectángulo (10 % en el muestreo, 12 % en el blanco).

### El tamaño de píxel: techos y piso

`resolucion_regla` junta tres techos (que la UMM quepa en 4 píxeles, detectar la cinta, trazarla con 3 celdas cruzando su ancho) y un piso que solo aplica al spline. Las decisiones:

- **El piso existe porque el spline ondula.** Entre curvas, la superficie forma un rizo con la longitud de onda de la separación. La pendiente se calcula con una ventana de 3 × 3 celdas (2h de ancho), y ese rizo entra como pendiente falsa `A·sin(2πh/λ)/h`, máxima cuando `h` ≈ λ/4. Con λ = 38 m, `h` = 10 m inventaba **57 % de pendiente** sobre 53 % real; `h` = 20 m la bajaba a ~5 %. El piso es λ/2.
- **Cuando el piso supera al techo, gana el piso.** No hay `h` que cumpla los dos. Con `h` en el piso, la clase alta no se puede trazar a la UMM pedida, y eso se reporta. Con `h` en el techo, el rizo fabrica superficie en esa misma clase y se cita como terreno. Las pérdidas no son simétricas.
- **Con la amplitud del rizo medida, el piso deja de mandar.** El piso es un sustituto para cuando no se conoce `A`. Con `A` medida se calcula la pendiente falsa y se compara contra la mitad del ancho de la clase más estrecha. En dos predios: uno con `A` = 0.00 m da 0.00 % y pasa; otro con `A` = 16.67 m da 245.73 % y no pasa. Sin `A`, el piso gritaba "infactible" en los dos.
- **El criterio tampoco es suficiente.** Con la misma pendiente falsa de 4.07 %, los píxeles que cambian de clase van de 0.00 % (si la pendiente real está lejos del límite) a 52.81 % (si está sobre él).
- **`h` se redondea a un valor limpio, en la dirección segura.** Un techo hacia abajo (5.17 → 5 m) y un piso hacia arriba (18.95 → 20 m). Al más cercano, un piso de 22 caería a 20, debajo de sí mismo. Con la escalera rala el techo redondeado también puede caer bajo el piso (techo 9.5 → 5 con piso 9): ahí `h` sube al piso redondeado si cabe bajo el techo, y si no, queda en el techo sin redondear. Son las decisiones que se venían tomando a mano en cada predio.
- **El intervalo de muestreo no se redondea**: la escalera de valores limpios salta de 50 a 100 con el corte en 75.0, y una separación de 74.93 decidiría el muestreo por centímetros.

### Los vecinos del spline se miden

El spline ajusta una superficie con los `n` puntos más cercanos a cada celda. Pocos vecinos aterrazan la superficie contra las curvas; más vecinos lo quitan hasta que la clase alta deja de moverse. La fórmula de tamaño solo da el orden de magnitud (14, 120 o 141 en la misma zona según qué separación se le meta). Se mide con un barrido que para en cuanto dos `n` seguidos dan la misma cifra (la "rodilla"): en un predio a 20 m tardó 8 min y la rodilla fue 64; en otro a 5 m, 50 min y 90.

Si el barrido no converge, o si la clase alta mide 0 ha a esa resolución, no hay rodilla y `vecinos` queda marcado como no medido. Una rodilla sin convergencia es "nadie lo eligió" con otro nombre.

El álgebra lineal del spline corre a un hilo a propósito: con varios hilos, `n` = 122 costaba 6 veces `n` = 90.

### Los cuadros del MDE

Las curvas se recortan a un cuadro más amplio que el predio, para que las celdas del borde se interpolen con datos a los dos lados. El margen sale del vecindario del spline (`ceil(sqrt(n·i·s/π)/h)+2`, con la separación del VACÍO, el doble del cuantil 90, no la mediana: con la mediana salían 40 m donde iban 400). La receta pide el MDE de salida dos celdas más ancho que el predio (`margen_salida=2 * h`): la ventana de 3 × 3 deja sin dato la celda del borde, y sin ese margen la capa perdía un anillo (0.80 de 2.16 ha en la ladera de prueba). El default de `cuadros_mde` sigue en 0: cambiarlo movería el extent, y con él las cifras, de todo lo que ya lo llama sin el argumento.

### El sin dato no se tapa

Fuera de la envolvente de las curvas el interpolador devuelve sin dato. Rellenarlo copia el vecino más cercano y deja una meseta al 0 % sin marcar: superficie inventada que sale en la tabla como terreno llano. Por eso el aviso de "sin dato" se imprime siempre, aunque se apaguen los reportes, y `zonificar` entrega ese hueco como clase `SIN DATO` (188 ha en una costa sin curvas, que antes rompían la comprobación de partición).

### Curvas mal capturadas

Una sola curva con cota errónea hace un pico falso. En la carta estatal hay una de 3 302 m entre curvas de 1 180 m, y en hidrología produjo alturas sobre cauce de hasta 2 982 m. `detectar_cota` avisa siempre de cotas fuera de escalera. También tuvo que aprender a no elegir una columna a medias: en una costa, una columna de texto vacía en el 56 % de las curvas ganaba a la buena, y se habría descartado la mitad de las curvas.

### Por qué la validación por reserva no elige método

`validar_mde` aparta puntos de las curvas, interpola sin ellos y mide el error. Mide la isolínea, no el terreno entre curvas, que es donde se decide la pendiente. Tampoco sirve para comparar resoluciones (mide el centro de celda más cercano, y ese error crece con el píxel: de 10 a 20 m el RMS subió de 7.16 a 11.59 con la misma superficie) ni para ajustar el suavizado (suavizar es dejar de pasar por los puntos reservados). Sí sirve para cazar cotas mal capturadas, agrupando el error por curva. Un defecto viejo: los puntos de fuera del ráster tomaban la cota del borde y entraban como error real.

## 5. Qué interpolador para qué

### El método no se elige por receta

Medido en cinco predios contra la carta:

- **TIN con cauces como líneas de quiebre** para la clase alta. Mide la pendiente media entre dos curvas, que es lo mismo que mide la carta. En un predio vio el 45.7 % del escarpe contra 34.6 % del spline.
- **Pero el TIN deja mesetas falsas.** Un triángulo con sus tres vértices en la misma curva es plano. En un predio a 5 m: **535 ha (11.4 %) al 0 % exacto**, 778.35 ha contando su borde contaminado, el 80 % a media ladera, 353 ha en laderas de más de 15 % y el 47 % a más de 100 m de un cauce (las líneas de quiebre no las quitan). Del 5 al 19 % del extent según el predio. Por eso el TIN nunca da los rangos bajos ni la exposición.
- **En otro predio el TIN dio 28 % menos clase alta que el spline** y 76 ha más de 0-5 %. Por eso hay un juez y no una regla fija.
- **Las líneas de quiebre** dan cota a los cauces por sus cruces con las curvas y quitan los triángulos planos del fondo de las vaguadas: la clase alta pasó de 229.17 a 234.73 ha.

### La cascada: clase alta del TIN, rangos bajos de otra superficie

Cuando gana el TIN, la tabla completa se arma en cascada: la clase alta del TIN, los rangos bajos del spline (o de la malla) y lo que sobre, con la clase del TIN. En un predio real: 233.61 ha de clase alta del TIN, 4 426.26 ha de rangos bajos del spline y 51.89 ha de residuo.

**Los rangos bajos van sin filtro de manchas.** Medido contra la carta en cuatro predios, el corte ≥ 60 % pasa de entre −2.6 y +0.8 % sin filtro a entre +16.7 y +45.3 % con él. No depende de a quién se reparte la mancha: al vecino mayor, al píxel más cercano o a la clase contigua da casi lo mismo (+11 a +42 %). Las manchas chicas son terraceo del spline (pendiente baja junto a cada curva) que compensa lo que la superficie suave se empina a media ladera; quitarlas deja solo lo empinado. Promediar la pendiente antes del filtro fue lo menos malo (+4 a +18 % en ≥ 45) y aun así peor. El costo es que los rangos bajos quedan con miles de piezas bajo la UMM (entre 4 337 y 37 964 según el predio), y eso va como salvedad.

Los vecinos de ese spline se declaran en 90: la rodilla medida (64) se mide sobre la clase alta, que aquí no sale de él, y con 64 la exposición sacaba 3.52 ha sin orientación que con 90 no aparecen.

### La malla, para cuando el spline queda muy grueso

El piso del spline es λ/2. Si λ es grande, el spline queda muy por encima del tamaño de píxel del TIN y aplana las laderas. La señal es el cociente entre el `h` del spline y el techo de trazado:

| Factor | Rangos bajos del spline (≥60 / ≥45 / ≥35) | Rangos bajos de la malla a 5 m |
|---|---|---|
| 4.0 | −1.1 / +1.5 / +4.0 % | +8.3 / +2.5 / +2.6 % |
| 4.8 | −3.8 / +0.0 / +1.1 % | +7.4 / +3.4 / +2.5 % |
| 9.7 | **−40.1 / −23.3 / −14.6 %** | **+7.2 / +10.1 / +6.3 %** |

Dos predios más dan factor 4.0. El umbral se fijó en **9.5**, con margen sobre el único predio de factor alto (9.71): con 9.7 exacto, un techo un 0.3 % más ancho lo dejaba fuera. Entre 4.8 y 9.5 no hay mediciones.

La malla es una placa delgada resuelta como un solo sistema para todo el MDE (el núcleo del método de Hutchinson, sin imponer el drenaje). No deja mesetas, pero **sobreestima el corte ≥ 60 % de 7 a 8 % de forma estable**, porque una superficie suave se empina a media ladera por encima de la pendiente media entre curvas. No es cuestión de ajuste: el peso de la suavidad, barrido de 1e-3 a 1, solo lo bajó a +6.5 %. Por eso no es fuente de la clase alta. Pide más relleno de sumideros que el TIN, cuesta unos 860 bytes por celda (1.6 GB para 1.9 millones de celdas) y no necesita vecinos.

El prototipo resolvía por teselas con factorización directa y las costuras metían hasta 1.9 m de error junto al borde de cada tesela (62.7 ha cambiaban de clase). Con gradiente conjugado y multimalla se resuelve todo de una vez, sin costuras.

### Cuando el spline no ve la clase alta

Con λ grande, a su `h` (50 m en un predio real) el spline ve 0 ha de clase alta. El barrido de vecinos no tiene qué medir y no hay rodilla. No es un fallo: el spline no es candidato para la clase alta en ese predio, y la receta lo saca de las candidatas. Antes, la receta se detenía en ese punto.

## 6. Hidrología

### Dos MDE distintos

Quemar los cauces (bajar el terreno sobre ellos) y acondicionar el MDE (rellenar depresiones y dar micro-pendiente a los llanos) son correctos para calcular el flujo y dañinos para la pendiente: el quemado mete un escalón falso en cada orilla y llena la clase más alta de cauces que no existen. Por eso el MDE de pendiente se guarda antes de quemar.

### Rellenar antes de quemar

Una celda de cauce sobre sin dato da "sin dato menos profundidad", que sigue siendo sin dato. El relleno posterior copia el vecino válido más cercano, que está sin quemar: el lecho sube ahí y queda una presa dentro del cauce, con un MDE perfectamente válido y la red cortada. `quemar_cauces` avisa cuando pasa.

### El quemado fuerza la pendiente aguas abajo

Bajar el cauce una profundidad fija no basta: en un predio real, 16 km de cauce sobre una meseta del TIN quedaban como 1 613 celdas llanas que el acondicionado no drenaba. Ahora un tramo llano recibe micro-pendiente y uno que sube se rellena hasta su derrame. Avisa de las celdas de cauce que quedan por encima del terreno (en un predio real, 2 128 celdas más de 1 m, hasta 15.5 m): ahí la línea de la carta sube cuesta arriba.

### El MDE acondicionado no se guarda en disco

El acondicionado sale en precisión doble porque su micro-pendiente es del orden de 1e-5 m, y a 1 620 m de cota la precisión simple solo distingue 1.2e-4 m. Guardarlo y releerlo borra la micro-pendiente: los sumideros pasaron de 55 a **11 872** en un predio y de 60 a **373 595** en el TIN de otro.

### Los sumideros se avisan y no se reparan solos

`acumulacion_flujo` avisa cuando el flujo muere dentro del ráster: en un predio real, 55 celdas interiores sin salida, la mayor recogiendo el **21 % del ráster**. Son de una celda y con derrame de milímetros: residuo numérico del relleno de pysheds. Se descartó midiendo que fueran por precisión (en doble salen los mismos 55), por el orden de las operaciones o por el parámetro de micro-pendiente (subirlo solo reparte el daño: con 1e-1 salen 5 059 sumideros con el 4 % en el mayor).

La reparación es una función aparte, `rellenar_sumideros`, porque una endorreica real se taparía igual sin avisar. Sube cada sumidero hasta su derrame: el TIN liso convergió en una ronda subiendo 1.6 mm, el TIN con quiebres en cuatro subiendo 2.3 mm, y el ráster dejó de varar el 22.8 % de sus celdas. Cada ronda vuelve a acondicionar: sin eso, subir una celda la deja igual a su vecina, fabrica un llano nuevo y la iteración entra en un ciclo (8 y 9 sumideros alternando). Si se quemó, hay que pasarle los cauces: rellenar sobre la zanja la des-quema (1 612 celdas de cauce subidas más de 4.9 m en un predio real).

### Altura sobre el cauce

Las cotas salen del MDE base, sin quemar, y la máscara de cauce es la misma del quemado. Con otra máscara salían 163 ha de altura negativa en un predio real; con esta, 12 ha (depresiones del MDE base).

### El umbral de cauce va en celdas, y no es portable

Un cauce es una celda que drena más de `k` celdas. A 5 m de píxel eso es dieciséis veces más celdas que a 20 m, así que el mismo umbral da muchos más cauces. Se declara la superficie aportadora (ha) y la librería la convierte. La comparación es estricta, así que la celda que drena exactamente esa superficie queda fuera (0.2 %): se deja así y se escribe, en vez de esconder un "−1".

### Una cuenca que toca el borde está cortada

La cuenca completa cierra en su parteaguas, dentro del ráster. Si llega al borde, puede venir más agua de fuera. Medido en un círculo de 600 m de radio sobre un MDE de INEGI: 98 ha con 40 m de margen (1 056 m de contacto), 151 con 500, 299 con 1 500 y 401 con 2 400, la primera sin contacto. `delimitar_cuenca` avisa con esa señal, que no necesita umbral ni repetir la corrida para comparar. No amplía el margen sola: tendría que releer el MDE, y la hoja puede acabarse antes.

### La cuenca de un punto se ajusta al cauce

Un desagüe casi nunca cae exactamente sobre una celda de cauce, y a una celda de distancia la cuenca que sale es de unas pocas hectáreas, perfectamente formada y sin aviso. Por eso el punto se ajusta al cauce más cercano y se reporta cuánto se movió. Cuando el desagüe es una zona (el predio), un predio que drena por dos sitios devuelve la cuenca mayor: en un predio real, 737.82 ha de 1 765.15.

### Microcuencas: una partición por construcción

La forma obvia, la cuenca de cada desagüe, dejaba **1 115.45 ha (63 %) sin cubrir y 6 504 celdas solapadas** en un predio real, porque la cuenca de un desagüe contiene a otro aguas arriba. La solución es etiquetar cada celda por el desagüe por el que sale: cada celda tiene uno solo, así que no hay solape ni huérfanas. No se filtra por tamaño: de 1 737 piezas, 85 cubren el 97 %, pero un mínimo sería un número inventado. Una columna marca los desagües que son sumideros interiores: en un predio real, 13 con 1 063.38 ha, el 60 % del predio, que no drenan a ningún sitio.

### Un juez no puede ser insumo

La hidrografía que entra como línea de quiebre no puede juzgar la red que sale de ese MDE: se le parece por construcción. Pasó con la red estatal, que era el insumo de un cálculo y el "juez externo" del otro. Para juzgar hace falta campo, LiDAR, o reservar una parte de los cauces (`bloques_ajedrez`, en cuadros alternados y no en tramos sueltos, que quedarían contaminados por sus vecinos impuestos).

## 7. Carga de capas y sistemas de coordenadas

### Leer solo la ventana de trabajo

La cartografía de trabajo es estatal: la red hidrográfica tiene 384 554 tramos y 133 MB, las curvas 1 GB. Leer solo las entidades que tocan una ventana alrededor del predio bajó la carga de **33.1 s y 763 MB a 7.1 s y 164 MB**. No es un recorte: devuelve entidades enteras, y el recorte sigue haciendo falta.

La regla R4 lo pone antes que cualquier cálculo cuando el resultado es de una zona más chica que la capa. Hizo falta escribirla: la receta de caminos hacía el buffer de toda la red, y las de rodales y clasificación cargaban las capas enteras, justo los patrones de los que la IA copia. El margen de la ventana importa en los buffers: `ejemplos/hidrologia.py` recortaba los cauces al ejido antes del buffer y perdía la franja de los que corren justo fuera del lindero. Con las corrientes de una carta 1:50 000 y 30 predios al azar, la diferencia fue de 0.85 % con 500 m de lado y 0.08 % con 3 km; con un cauce perenne a 1 m del lindero, 0 ha contra 1.9 por km.

Ese ejemplo detectaba la columna de condición con `detectar_campo`, que pide ver las dos categorías, y se detenía en cualquier predio sin perennes (en esa carta, 29 de 2 882 tramos lo son). Ahora la columna se declara y una categoría sin cauces se salta.

`recortar` no avisa cuando conserva una parte mínima de la capa: el aviso llegaría con el tiempo ya gastado, no vería un buffer disuelto antes de recortar (queda una sola entidad) y saldría en falso al recortar varios predios de una capa cargada una vez. La cifra mala, medida antes de recortar, ya la avisa `guardar`.

### Pero no para lo que infiere una propiedad de la capa

`detectar_cota` decide la equidistancia por la forma de la columna completa. Con una ventana grande entró una sola curva mala (3 302 m entre curvas de 1 180) y bastó para que una detección por regularidad eligiera una columna de identificadores con equidistancia 1 m. Ampliar la ventana movía la equidistancia, y de ella cuelga todo lo demás. La regla: declarar un dominio estable, cargar con esa ventana y detectar una sola vez sobre él. Por eso también `detectar_cota` prefiere el paso más grueso que cumple la regularidad.

### Quién se reproyecta

`recortar`, `intersecar`, `borrar` y la unión espacial mueven siempre el segundo argumento al sistema del primero: la capa que se procesa no se mueve. `fusionar` no alinea, a propósito: concatenar dos sistemas da una capa mal ubicada en silencio. `quemar_cauces` recibe la transformación del ráster y no un sistema de coordenadas, así que no puede alinear: recortar los cauces y quemarlos sin reproyectar dio **0 píxeles quemados** con la red estatal en cónica conforme sobre un MDE en UTM.

La capa estatal no tiene código EPSG (viene como WKT suelto), así que pedir su código devuelve vacío y rompe la reproyección. Se pasa el sistema completo. Las funciones que miden en metros sin decirlo fallan con coordenadas en grados: antes, una pendiente calculada en grados salía en millones de por ciento sin error.

### El cambio de datum

Cambiar de proyección no cuesta nada, pero cambiar de datum puede: de NAD27 a UTM 13N en la zona de trabajo hay **12 m** de error sin que la reproyección diga nada. `reproyectar` avisa cuando la mejor transformación pasa de 1 m o falta la rejilla.

### Atributos

- **El join de tablas falla si no casa ninguna clave.** Un join que no casa devuelve la capa entera con nulos y el error sale cuatro pasos después como un mapa en blanco. Casi siempre es el tipo (`'007'` del CSV contra `7` del shapefile), y la conversión va del lado que conserva el dato (entero a texto, porque al revés se pierden los ceros).
- **`007` de un CSV o Excel es texto.** pandas lo leía como 7 y los ceros se perdían sin aviso, así que unir con una capa que sí los tenía fallaba. Basta un valor con cero y otro dígito para dejar la columna entera como texto, el mismo criterio que ya tenía la tabla de ArcGIS en los KMZ. El costo: una capa con la clave entera (`7`) ya no une sola con ese CSV, pero falla con el mensaje que dice cómo convertir. Esas columnas se siguen ordenando como números: como texto, `100` iría antes que `11` y una línea saldría cruzada.
- **Las claves de 16 cifras o más también son texto.** Un decimal guarda 15 exactas: dos claves de 23 cifras que cambian en la última volvían iguales de un Excel, y dos de 17 también de un CSV con alguna celda vacía. La regla es la misma que la de `007` (`_es_clave`) y vale para las tablas y para los KMZ de ArcGIS. El costo es que un solo valor largo pasa toda la columna a texto, y pandas no falla al sumar textos: los pega (`5` y `7` daban `57`). Por eso `estadisticas_de_resumen` se detiene ahí.
- **Los nombres de columna del shapefile** se cortan a 10 caracteres y pueden chocar. Se avisa antes de la corrida, no se renombra: las dos veces que pasó, el arreglo bueno fue elegir un nombre corto con sentido (`SUP`).
- **El ancho de los campos del .dbf** se fija reescribiendo la cabecera, porque la librería de escritura no lo expone y la alternativa no instala en Python 3.14 en Windows. El texto cuenta bytes: una letra acentuada ocupa 2.
- **Ordenar es estable (2.2.0).** Con un solo campo pandas ordena con quicksort, y en un empate cambia el orden de las filas: con 20 puntos y una clave que se repite, el orden salió distinto del del archivo. Antes de `puntos_a_linea` eso mueve los vértices sin aviso. `ordenar_filas` y `cargar_puntos(orden=)` conservan el orden del archivo en los empates, y un campo que mezcla números y texto (una celda de Excel de cada tipo) falla en español en vez de con el error de pandas. Lo destapó Nahual, que tenía su propio `ordenar` por las dos razones.
- **`recortar` conserva el orden de las filas.** `gpd.clip` las devuelve en el del índice espacial: un recorrido GPS recortado y unido con `puntos_a_linea` medía 1 762 m en vez de 194, sin aviso.
- **Una fecha que empieza por el año se lee año-mes-día.** Con `dayfirst=True` pandas lee `2026-02-03` como 2 de marzo, y en ese orden escribe GDAL las fechas con hora de un .shp. Lo demás sigue con el día primero, también en `calcular_fecha_hora`, que leía `03/02/2026` con el mes primero.
- **Una clave vacía no une con nada.** pandas une nulo con nulo: cada entidad sin clave tomaba los datos de las filas en blanco de la tabla. Por lo mismo, los puntos sin valor en el `campo` de `puntos_a_linea` se omiten con aviso: unirlos entre sí inventaría una línea. Si no lo tiene ninguno, falla: salía una capa vacía y Nahual la daba por buena.
- **Los IDs no cambian al pasar de tipo.** Un entero con algún nulo llega como decimal: a texto salía `7.0` y ya no unía con `7`. De texto a entero, con nulos, un ID de 16 cifras o más cambiaba la última.
- **La elevación pasa de puntos a línea y al revés, y a `<ele>` en los waypoints.** Se perdía sin aviso. Los waypoints la llevan también en la Z al cargarlos: solo en la columna `ELEVATION`, unirlos en línea la perdía. Si falta en algún punto, la línea sale en 2D con aviso, el criterio que ya tenían los tracks: no hay un valor honesto que poner.
- **Curvas cada 1 m, por el nombre.** Enteros consecutivos son también un índice o los códigos 1, 2, 3 y los valores no los distinguen, así que `detectar_cota` los rechazaba siempre, incluso los de `curvas_de_nivel`. Ahora los acepta si la columna se llama como una cota.

### Leer una tabla sin adivinar

- **Una fila con un campo más que el encabezado corría las columnas.** pandas toma entonces la primera como índice: `1,500000,2270000,15` con encabezado `id,este,norte` daba `POINT (2270000 15)` sin aviso. Ahora una coma final de sobra se ignora y un dato de sobra falla.
- **X/Y sin reconocer son None.** Antes se sugería la primera columna libre, que suele ser `id`, y quien no lo corregía obtenía `POINT (1 500000)`. `E` y `N` solo valen juntas, porque `N` sola suele ser un conteo. Primero se miran las que `guardar` añade al final: una capa con campos `x`, `y` sale con `x, y, X, Y` (o `LAT, LON`), y sugerir los primeros movía los puntos a los atributos viejos sin aviso.
- **Un CSV con columna `WKT` y sin X/Y es una capa también en `leer_cabecera`.** `cargar` ya lo leía así, pero la cabecera lo describía como puntos y sin extensión, y una interfaz no podía saber que un polígono estaba en grados: con la zona UTM de por medio, uno de -104, 20 caía en -109.5, 0. Basta que falte una de las dos (`id, este, WKT`). Si no se lee ninguna geometría vuelve a ser tabla. GDAL le presta al CSV el `.prj` del mismo nombre, y si al lado hay un .shp ese `.prj` es suyo: se ignora, o convertir dos veces en la misma carpeta se quedaba con el CRS de la primera. Y se le dice a GDAL la codificación, la misma que deduce `_leer_csv`: si no, usa la del sistema, y un CSV en UTF-8 salía en Windows con `PeÃ±a` sin aviso, mientras uno de Excel en cp1252 fallaba en Linux.
- **El decimal sale de los datos, si no dejan duda.** `500000,5` solo puede ser decimal; `1,234` puede ser de miles. Lo ambiguo conserva la regla del separador (`;` es coma decimal) y en otro caso no se lee. El separador de miles no se admite.
- **Una coordenada ilegible no detiene el archivo.** Queda nula y avisa con una muestra, como la celda vacía; si no se lee ninguna, falla. La columna conserva el texto original.
- **Se lee dos veces.** La primera lectura ya perdió los ceros y los `NA`; la segunda trae el texto tal cual.

### Formatos de salida: que el archivo abra en cualquier programa

Se revisó cada formato que escribe `guardar` contra el estándar y contra lo que reportan Garmin, Esri y los visores web. Lo que salió mal en la prueba se corrigió en `guardar`; lo demás quedó como está.

- **GeoJSON siempre en EPSG:4326 (cambia el comportamiento).** El RFC 7946 (2016) quitó el miembro `crs`: un GeoJSON es lon/lat WGS84 o no es GeoJSON. Antes, una capa en UTM salía con coordenadas UTM y el `crs` viejo, y los visores web la pintaban en otro sitio o no la pintaban. Ahora reproyecta como GPX y KML. Para intercambiar en UTM, `.gpkg`.
- **KMZ con un solo `doc.kml`.** GDAL dejaba en `doc.kml` solo un enlace a `layers/<capa>.kml`. Google Earth lo sigue; los visores web y ArcGIS no, y mostraban el KMZ vacío.
- **`<name>` en cada elemento de GPX y KML.** Sin él, la lista del GPS o de Google Earth sale en blanco, y hay apps que no importan un track sin nombre. Sale de NOMBRE, CLAVE o ID si son únicos (el `Id = 0` de ESRI no distingue nada) o del nombre del archivo.
- **Nombres de campo que el formato no admite, renombrados con aviso.** Es la excepción a "no se renombra" de arriba, y por la gravedad: `<ogr:SUP (ha)>` no es XML, y ese GPX no abría en NINGÚN programa; ArcGIS rechaza espacios y paréntesis en un .shp. Se pasa a ASCII porque qué acepta cada GPS fuera de él no está documentado.
- **Coordenadas a 6 decimales en GPX, KML y GeoJSON** (~10 cm). GDAL escribía 15: nanómetros que nadie midió, el archivo un 50 % más pesado. En el GPX de Cuyutlán los 94 vértices quedaron idénticos a los de Global Mapper.
- **Avisos, sin quitar nada:** texto de más de 254 bytes en .shp, y tracks de más de 10 000 puntos, rutas de más de 200 o más de 500 waypoints (límites de importación de Garmin).
- **DXF con la cota en la elevación.** DXF no guarda atributos, y unas curvas sin cota no sirven en CAD. `guardar(curvas, "curvas.dxf", z="cota")` la pasa a la Z y, si no hay columna `Layer`, pone una capa por cota. Se pide y no se adivina: nada en la capa dice qué columna es la elevación.
- **.csv y .xlsx son la tabla, con X/Y si son puntos (2.2.0).** Antes `guardar` mandaba el .csv al driver de GDAL, que fallaba con cualquier geometría ("Could not set geometry"); el .xlsx ni se aceptaba. Ahora escribe con `exportar_tabla` y, si la capa es de puntos, añade sus coordenadas con `calcular_coordenadas`. Un multipunto sale en una fila por punto, porque una fila lleva una sola coordenada. Las filas sin geometría se conservan con la coordenada vacía: partir multipuntos con `explode` las tiraba, y una fila sin coordenada de un CSV desaparecía de la tabla sin aviso. De líneas o polígonos solo van los atributos, con aviso: no hay una coordenada que poner, y elegir una es `entidad_a_punto`. Para que `guardar` (capa 1) pueda llamar a `calcular_coordenadas`, esta pasó de `geometria` a `proyeccion` (capa 0); no dependía de nada de `geometria`.

### Convertir elige el lector (2.2.0)

`convertir` decide cómo leer, no `cargar`: con `x`/`y`, la tabla va por `cargar_puntos` (con `crs` como su EPSG); un .gpx, por `cargar_gpx`; el resto, por `cargar`. `transformar(gdf) -> gdf` va entre leer y guardar. Así Nahual borró su copia de la misma lógica y llama a `geo.convertir` tal cual.

Se decide por `x`/`y`, no por la extensión: `cargar("wkt.csv", crs=...)` ya abre un CSV con columna WKT, y mandar todo .csv a `cargar_puntos` lo rompería. `transformar` es una función y no un nombre (`geometria="puntos_a_linea"`) para que geophis no tenga que conocer el menú de nadie.

### Convertir todo, un archivo por tipo (2.5.0)

Un GPX de Gaia GPS con 1 waypoint y 1000 tracks se convertía a un .shp de 1 punto, sin aviso. El mismo dato en KML fallaba por mezclar tipos, y otro KML con 107 carpetas daba un .shp vacío porque la primera no traía nada.

- **`convertir_todo` aparte, no un cambio en `convertir`.** `convertir` devuelve una ruta y hay quien la usa; ahora avisa de las capas que deja fuera.
- **Por tipo de geometría, no por capa.** Por capa, el KML de 107 carpetas daba 85 archivos; por tipo da 3. La capa de origen va en `CAPA`.
- **Un track cerrado sigue siendo línea.** Gaia exporta las áreas a GPX como tracks, pero un recorrido que vuelve a su inicio se ve igual.
- **El KML se lee una vez, con un VRT que une las carpetas.** LIBKML interpreta el archivo entero en cada apertura: carpeta por carpeta eran 88 s, unido menos de 1 s.
- **Un GPX mixto se escribe entero.** GDAL escribe un solo tipo por archivo y no añade a un GPX que ya existe: se escriben dos y se juntan los elementos. Así lo hacen Gaia y togpx.
- **Un tramo o ruta de un solo punto se omite con aviso.** Antes bloqueaba el archivo entero. toGeoJSON también lo omite, pero callado. No se pasa a waypoint: sería un punto que nadie marcó.
- **De GPX a GPX se copia el archivo, no se convierte.** Una tabla no tiene dónde llevar la hora de cada punto: un GPX de Gaia con 13 697 horas y 18 488 elevaciones salía sin ninguna.
- **La elevación de rutas y tracks va en la Z, solo si la traen todos los puntos de la línea.** Con uno sin dato habría que inventarlo. Un .shp pone 0 a las líneas sin Z si otras la tienen; se avisa.
- **`leer_cabecera` lista las capas de un GPX solo si hay más de una con datos.** Antes siempre daba `[]`, y Nahual no tenía cómo saber que había tracks además de waypoints. En KML y KMZ, igual: un KML de Gaia listaba 107 carpetas y 22 estaban vacías. En GeoPackage no se filtra: una tabla vacía puede interesar.
- **`leer_cabecera` da los campos de un GPX como salen al convertir.** Daba los de GDAL (`name`, `ele`) y `cargar_gpx` los renombra: en Nahual fallaban 21 de las 23 opciones para agrupar u ordenar waypoints. Son fijos, así que van declarados; leer la capa para saberlos sumaba 3 s en un GPX de 4.3 MB.
- **KML y KMZ escriben las geometrías defectuosas, con aviso.** LIBKML en modo estricto rechaza el archivo entero por un polígono inválido, y 5 de 11 exportaciones reales de Gaia traen alguno: ni un KML de Gaia se podía volver a guardar en KML. El modo estricto se apaga (`LIBKML_STRICT_COMPLIANCE`) solo en esa escritura y solo si hay uno. No se reparan: puede cambiar una superficie. El aviso separa las que vienen defectuosas de origen de las que causa redondear. Ese modo también rechaza coordenadas imposibles, así que `guardar` lo comprueba aparte.
- **El mismo aviso de defectuosas en los demás formatos.** .shp, .gpkg, .geojson, .fgb, .gml, .tab y .dxf las guardaban calladas. En GPX no: un polígono sale como su contorno, sin superficie que pueda salir mal.
- **Si `convertir_todo` falla a la mitad, el error nombra los archivos ya escritos.** No se borran: pudieron reemplazar a otros anteriores, que ya no se recuperan.
- **`crs` va solo a las capas que no traen el suyo.** Con una capa en la zona 13 y otra sin CRS de la zona 14 no había valor que sirviera. Si todas lo traen, un `crs` distinto sigue siendo un error.
- **Capas sin CRS, unas en grados y otras en metros: error y no aviso.** A todas les tocaba el mismo `crs`, y un punto en (-104, 20) salía en (-109.49, 0.0002) sin decir nada. Se mira el rango, como en `leer_cabecera`; dos zonas UTM no se distinguen así.
- **Un `crs` que no encaja con las coordenadas avisa, en `cargar` y `cargar_puntos`.** Asignar UTM a un punto en (-104, 20) lo mandaba a (-109.49, 0.0002) sin decir nada. Es aviso y no error: una malla local en metros junto al origen también cabe en el rango de grados.
- **Las capas de un GPX se cuentan en una pasada de `ElementTree`.** GDAL interpreta el archivo entero en cada apertura y contar pedía cuatro. Si el archivo está dañado, no es un GPX o es remoto, cuenta GDAL.
- **El contorno se calcula solo a los polígonos.** Con `boundary` a toda la capa, una línea cerrada quedaba vacía y se perdía.
- **Un .shp con tipos mezclados falla antes de escribir.** GDAL solo fallaba según el orden: con una línea primero, escribía los polígonos como su contorno sin decir nada.

### Errores en español en toda la API (2.2.1)

Un sondeo llamó a las 150 funciones públicas con entradas malas pero comunes (capa vacía, fila sin coordenada, polígono en moño, CRS que no existe, campo que no está, NaN, ráster 1D, "10" donde va 10) y encontró 800 combinaciones que salían en inglés, en 112 funciones (contando las de un argumento del tipo equivocado); después del arreglo, ninguna: `TypeError` de pandas, `GEOSException` de shapely, `CRSError` de pyproj, `KeyError` sin texto. Una era peor que inglés: la fila sin coordenada que deja `cargar_puntos` rompía el propio mensaje en español de `puntos_a_linea` (`sorted` de un tipo nulo contra texto), y en Nahual salía como fallo interno.

- **Se arregla en un solo punto.** `__init__` envuelve cada función pública (`_errores._publica`). La envoltura no hace nada mientras la función funciona; cuando escapa una excepción que no salió de un `raise` de geophis, busca la causa en los argumentos (contra la firma) y en la clase del error, y la relanza como `ValueError` con la función delante. Validar caso por caso eran cerca de cien guardas repartidas, y la siguiente función nueva habría nacido sin ellas.
- **Solo al fallar**, salvo el NaN. La llamada que funciona no paga nada, y el mensaje propio de cada función, más preciso, sigue saliendo primero. El NaN se revisa antes porque muchas veces no truena: un buffer de NaN da una geometría vacía y nada avisa.
- **La consola no muestra el original en inglés.** Con `raise ... from e` Python imprime primero `GEOSException: TopologyException...` y después el español: el usuario leía inglés antes. La envoltura corta esa cadena, en lo que traduce ella y en lo que traducen las funciones (12 `from e` repartidos; el `ImportError` de una dependencia rota conserva el suyo, que es para reinstalar), y guarda el original en `e.original` para quien depura. La palabra `ValueError:` sí queda: es el nombre de la clase y Python la escribe en todo traceback.
- **Dos lectores, dos estilos (lo pidió Nahual).** Un error de los datos puede llegar a la ventana de quien no programa: su primera línea dice "la capa", "la zona", "las curvas de nivel", nunca `gdf`, y el parámetro va solo en `Haz:`. Con dos capas no basta "la capa": Nahual borra el `Haz:` y se perdería cuál falló, así que cada parámetro tiene su sustantivo (`_COSAS`). Un error de la llamada lo lee quien programa y nombra el parámetro. Todo error empieza por `función: `, y lo pone la envoltura y no cada `raise`: los ayudantes compartidos no saben desde qué función se les llamó, y antes salían tres estilos en cuatro funciones hermanas.
- **Lo que no se reconoce sale tal cual.** Convertir cualquier excepción en `ValueError` escondería los defectos de geophis detrás de un "error del usuario". Un error en inglés que quede es un defecto y se corrige donde nace.
- **Lo de GDAL se traduce por su texto, en `_ERRORES_ES` de `_rutas.py`.** Un sondeo de `guardar` con campos raros en los 12 formatos encontró seis errores que aún salían en inglés: `fid` repetido o que no es entero, nombres que un .gpkg no admite (`x` y `X`, `geom`), duraciones, enteros de 19 cifras, nombres repetidos y nombres que no son texto. Los cinco primeros van en la tabla; el último se corrige donde nace, pasando los nombres a texto. No se renombra ningún campo: falla y dice cuál.
- **Segundo sondeo, con más tipos de entrada mala.** 8 519 llamadas a 150 funciones, y 2 227 conversiones por la ruta de Nahual con archivos dañados. Quedaban 204 combinaciones en inglés: listas con elementos de otro tipo, infinitos, capas mezcladas o con nulos, campos de texto donde van números. Se arreglaron en `_errores` (`_valor_malo`, `_TEXTOS_ES` y `_por_capa`, que mira los datos al final), no función por función. Lo de archivos va en `_ERRORES_ES`: el .csv abierto en Excel, el .dbf cortado, el texto que no está en la codificación de su .cpg. Este último importa más de lo que parece: `UnicodeDecodeError` es un `ValueError`, y una interfaz lo enseña tal cual. `MemoryError` se traduce pero conserva su clase: no es culpa de los datos, y quien lo atrapa puede seguir de otra forma, como los barridos, que pasan a ir en serie.
- **El mensaje no repite la función ni lleva el detalle en inglés.** La envoltura ya pone `función: `, así que `thiessen: thiessen espera puntos` sobraba. El detalle de pandas en `calcular_campo` y `seleccionar_por_atributo` queda en `e.original`.
- **Los `TypeError` propios pasan a `ValueError`.** Eran en español, pero la promesa (y Nahual, que atrapa `ValueError`) dice `ValueError`. Los de archivo siguen siendo `OSError` y los de red `RuntimeError`.
- **Lo que la envoltura no puede saber va en la función**: geometrías nulas (`_nulas`, con `Haz: limpiar_vacias`), capa vacía (`_no_vacia`), carpeta sin shapefiles (GDAL decía "Permission denied"), clases enteras en `limpiar_moteado` y `combinar_categorias`, y ceros que dividen.
- **Los errores del sistema se reconocen por errno, no por texto.** Disco lleno (ENOSPC), solo lectura (EROFS) y archivo abierto (EACCES): un `[WinError 32]` o `[WinError 112]` llega en el idioma de Windows, sin "Permission denied" en el texto. Una ruta de 260 caracteres o más en Windows sin rutas largas decía "no existe el archivo" aunque la carpeta existiera; ahora dice "demasiado larga", solo si `RtlAreLongPathsEnabled` está apagado. Un GeoTIFF que llena el disco sigue saliendo tal cual: libtiff no trae errno ni el texto del sistema.

### Sobrescribir sin perder el anterior

Al guardar sobre un archivo existente, el anterior se borraba o se vaciaba antes de escribir el nuevo: si la USB se llenaba a medio camino se perdían los dos.

- **Se escribe aparte y se reemplaza con renombres.** La carpeta temporal va dentro de la carpeta destino, no en %TEMP%: en otra unidad el último paso es una copia que puede llenar el disco a medias (así fallaban shp y kmz en una USB); en la misma son renombres, que no piden espacio. Si un renombre falla (un .dbf abierto en ArcGIS), cada archivo vuelve a su sitio uno por uno; lo que no puede volver queda en `~...-anterior` con aviso, en vez de borrarse.
- **Se reemplaza el juego entero**: auxiliares del .shp, .dat/.map/.id del .tab, .xsd/.gfs del .gml, .tif.aux.xml del ráster. Un .aux.xml viejo daría estadísticas de otro ráster. El nombre se compara con `os.path.normcase`, como el sistema: en Linux `RIOS.tif` y `rios.tif` son dos archivos y guardar uno borraba el otro. La extensión de los compañeros, sin mayúsculas: GDAL toma `CAPA.SHX` como el de `CAPA.shp`.
- **La extensión principal distingue mayúsculas si el disco lo hace.** En Linux, convertir `predio.KML` a `predio.kml` borraba la entrada. Ahora quedan los dos, y en los formatos con compañeros (`CAPA.SHP` junto a `CAPA.shp`) falla antes de escribir, porque compartirían el .dbf. Se le pregunta al disco y no a `normcase`: una USB en Linux y casi todo macOS no distinguen.
- **.gpkg y .kml conservan sus otras capas**: el anterior se copia al temporal primero, y ahí el disco necesita espacio para los dos. Un .gpkg con su `-wal` o `-journal` al lado falla antes de copiarlo: la copia no lleva esos cambios, y en Linux y macOS el `-wal` viejo quedaba junto al .gpkg nuevo.
- **Costo:** el temporal alarga la ruta 10 caracteres, por eso al guardar el límite de Windows sin rutas largas es unos 250 y no 260.

## 8. Rutas

- **A pie, el costo es por paso y con dirección.** Con una pendiente por píxel, caminar a media ladera se cobra como subir de frente (unas 4 veces de más en una ladera de 45 %). Con la pendiente de cada paso, en un predio real la ruta tardó entre 9 y 22 % menos y se separó hasta 1.3 km. Velocidad de Tobler; fuera de camino, 3/5. Ocupa unos 550 bytes por píxel.
- **En una red de calles, las velocidades deciden la ruta, no solo los minutos**: bajar las calles residenciales de 25 a 20 km/h cambió el 93 % del trazado en una ciudad real. Hay que calibrarlas con un trayecto medido.
- **Las capas de calles de las cartas urbanas son contornos de dibujo**, no ejes: ninguna línea toca a otra y no hay red. Hay que usar ejes de calle.
- **Las isócronas como polígonos** necesitan un ancho de servicio (hasta dónde se llega a pie desde la calle), que es un supuesto que se declara; no se usa una envolvente cóncava porque su parámetro no sale de ningún dato.

## 9. Imagen satelital

- **Solo Sentinel-2 por Earth Search.** Los mapas base comerciales prohíben guardar o analizar la imagen; otro servicio pide cuenta y token. La licencia de Copernicus exige citar "Contains modified Copernicus Sentinel data" con el año.
- **Escala y desfase del archivo.** Sin aplicarlos, una escena de línea base reciente daba un NDVI de 0.51 donde el correcto era 0.82.
- **La búsqueda pagina hasta el final**: con el límite lleno el servicio corta en silencio, y así se perdieron tres semanas de febrero. Hay días con dos pasadas de órbitas distintas, y una puede cubrir media franja.
- **La máscara de nubes de la escena es pobre**: confunde suelo brillante con nube y deja pasar sombras. La probabilidad de nube no la sustituye: en un predio de bosque la mitad de los píxeles marcados como nube tenía probabilidad menor a 26, y bajar el umbral "recuperaba" bordes de nube.
- **El relleno con otras fechas toma la más cercana, no la más limpia**, para no mezclar estaciones; mezclar fechas puede tapar un desmonte o una quema, y se declara.
- **El "antes" de un evento**: estirar las fechas hacia atrás hace que la fecha limpia de fuera sea la principal. El relleno de fuera se pasa aparte y nunca es la principal.
- **Bandas en enteros sin signo** hacen que rojo menos infrarrojo dé la vuelta (10 − 200 = 66) y el índice salga con el signo cambiado. Se leen en flotante.
- Medido en secas de 2026: 30 de 43 fechas salieron 100 % limpias según la máscara, pero un "antes" al 100 % traía una nube y su sombra visibles.
- **Las láminas** usan una fuente empaquetada (la de la librería de imágenes dibuja la ñ y la é como cajas) y comparten el estirado entre paneles comparables, o el antes y el después no se comparan. Dos imágenes pedidas por separado no salen en la misma malla y se alinean antes de restar.

## 10. Rendimiento

| Cambio | Antes | Después |
|---|---|---|
| Muestrear puntos sobre las curvas (búsqueda binaria en vez de recorrer la línea por cada punto) | 131.5 s | 0.6 s |
| Máscara de la envolvente sin crear un punto por celda (5.4 M celdas) | 20.3 s | 2.4 s |
| Barridos de resolución en paralelo, un proceso por `h` | 823 s | 293 s |
| Reusar lo medido entre llamadas a `derivar_parametros` | 145 a 192 s | 0.7 s |
| Barrido de vecinos con 3 procesos, sin volver a medir la separación (20 s) y con solo `n` tareas en vuelo (antes esperaba a las `n` grandes al converger) | 82 s | 15 s |
| El mismo barrido en serie cuando la malla es chica: arrancar procesos costaba más que las filas | 15 s | 3.9 s |
| `import geophis` sin cargar lo ráster (carga diferida, 1.7.2) | 4.3 a 4.8 s | 2.1 a 2.2 s |

### Carga diferida de lo ráster (1.7.2)

`import geophis` cargaba rasterio, scipy, scikit-image, contourpy, pillow y threadpoolctl aunque el script solo tocara vectores. Eso cuesta unos 2 s y, en una app empaquetada, ~280 MB que no se podían quitar: `geometria`, que sí se necesita para vectores, los importaba en la cabecera. Lo destapó Nahual, una app de escritorio que solo convierte vectores y cuyo instalador no bajaba de ~510 MB.

- **Qué se hizo.** `geometria` importa rasterio, scipy y `.raster` dentro de las funciones que los usan (`repartir_por_cercania`, `ruta_red`, `isocronas`). `__init__.py` importa al arrancar solo `archivo`, `tabla`, `proyeccion`, `geometria` y `metrologia`; el resto (`raster`, `hidrologia`, `satelite`, `zonas`, `lamina`, `barridos`, `parametros`) se carga la primera vez que se pide uno de sus nombres, con `__getattr__` de módulo (PEP 562). La API no cambia y las dependencias siguen siendo obligatorias.
- **Qué cuesta.** La primera función ráster tarda 1.8 a 2.2 s más: es lo que antes se pagaba al importar. Cada función pública nueva de un módulo diferido se escribe dos veces: en `_DIFERIDAS` y en el bloque `TYPE_CHECKING`, que es el que ven el IDE y mypy. `test_carga_diferida.py` avisa si no coinciden.
- **La trampa de `lamina`.** Es módulo y función a la vez. Importar `geophis.lamina` deja el módulo en `geo.lamina`, encima de la función. Por eso `__getattr__` copia todos los nombres del módulo que importa, no solo el pedido.
- **Dependencia rota.** Si rasterio no carga (lo típico: conda y pip mezclados en Windows, con dos GDAL), el error ya no sale al importar sino en la primera función ráster. Para que no confunda, dice qué falta y cómo reinstalarlo, y encadena el error original.

Los procesos del barrido corren con prioridad baja y dejan un núcleo libre, para que el equipo siga respondiendo. Se lanzan solo los que caben en el 80 % de la memoria libre (medido: el spline ocupa unos 2 KB por celda, la malla 860 B, el TIN 130 B, y cada proceso arranca con 300 MB; la guarda redondea hacia arriba, a 2 KB, 1 KB y 256 B). Un script no necesita la guarda `if __name__ == "__main__":` porque mientras arrancan los procesos se le esconde al script su ruta.

Con hilos en vez de procesos el spline iba más lento (0.77x): scipy recorre cada vecindario en un bucle de Python que retiene el intérprete.

## 11. Lo que se probó y se descartó

| Idea | Por qué no |
|---|---|
| Elegir el tamaño de píxel como lo hacen los programas de escritorio (lado del recuadro entre 250) | No mira el terreno: un predio de 3 km sale a 12 m y uno de 10 km a 40 m con cualquier equidistancia |
| Interpolar con todos los puntos (IDW global) | Memoria de puntos por celdas, inviable; y el IDW aplana cimas y fondos |
| TIN como método por defecto | Mesetas falsas del 5 al 19 % del extent |
| TIN sobre los vértices tal cual, sin remuestrear | Solo serviría para cotejar con otro programa; el muestreo a intervalo fijo evita el sesgo de densidad |
| Triangulación con aristas forzadas | Con las curvas densificadas, las aristas que saltan una curva son 0.35 % a 40 m de muestreo y 0.04 % a 5 m; y forzarlas no quita las mesetas |
| Reproducir el método completo de Hutchinson (con drenaje impuesto) | Código cerrado, impone el drenaje modificando el terreno y su salida depende de detalles internos; sí se reprodujo su núcleo (la malla) |
| Subir el peso de la suavidad de la malla para quitarle el sesgo | De +7.4 a +6.5 % como mucho: el sesgo es estructural |
| Superficie de "pendiente media entre curvas" (equidistancia entre la suma de distancias a las dos curvas) | Sobreestima de 8 a 11 % en cinco predios, y la carta usa la misma definición, así que no es un juez independiente |
| Cumplir la UMM en los rangos bajos de la cascada (filtro, vecino cercano, clase contigua, promedio previo) | Todas alejan el corte ≥ 60 % de la carta más que no filtrar |
| El spline en paralelo con hilos | 0.77x: más lento |
| Lo ráster como extra opcional (`pip install geophis[raster]`) para aligerar las apps que solo usan vectores | Rompe a quien ya instala `geophis` y espera todo, y el usuario no técnico no sabe qué extra pedir. La carga diferida da lo mismo sin cambiar la instalación |
| Resolver la malla por teselas con factorización directa | Costuras de hasta 1.9 m |
| Que `acondicionar_mde` repare solo los sumideros | Taparía endorreicas reales; la reparación se pide aparte, después de leer el aviso |
| Una sola cuenca por desagüe para partir un predio | Deja el 63 % sin cubrir y solapa |
| Un "PLANO" en la exposición | El plano exacto del TIN es artefacto; se llama "SIN ORIENTACIÓN" y un plano con umbral sale de la pendiente |
| Que `cargar` elija el lector por extensión (GPX a `cargar_gpx`) | Recursión infinita: `cargar_gpx` llama a `cargar` cuando ninguna capa trae datos. Y cambia lo que devuelve hoy `cargar(gpx, capa="tracks")`. Se queda en `convertir` |
| Componer las rutas sumando texto (`SALIDAS + r"\PENDIENTES.shp"`) | Solo funciona en Windows. En Linux la misma línea escribió `.gpkg`, `.gpx`, `.tif`, `.xlsx`, `.csv` y `.png` fuera de la carpeta, con `\` en el nombre y sin aviso; `.kmz` falló y solo `.shp` acertó. Las rutas son `Path` y se componen con `/`: todas las funciones que leen o escriben lo aceptan |
