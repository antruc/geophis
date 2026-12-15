# geophis: índice de la API pública

**Versión:** 2.4.0 | todas las funciones de `__all__`

Índice para buscar por nombre. Cada fila es una línea y el enlace lleva a la entrada completa en `GEOPHIS.md`, donde están la firma, lo que devuelve y la trampa que la rodea. **Este archivo no documenta: apunta.** Cada fila dice solo para qué sirve la función; parámetros, valores devueltos, avisos y fallos van en `GEOPHIS.md`. Si algo de aquí contradice a `GEOPHIS.md`, manda `GEOPHIS.md`.

```python
import geophis as geo
```

## [archivo.py: E/S de capas](../src/geophis/GEOPHIS.md#archivopy-es-de-capas)

| Función | Qué hace |
|---|---|
| [`cargar`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Lee una capa vectorial (.shp, .gpkg, .geojson, .kml, .gpx, .dxf...) |
| [`cargar_puntos`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Puntos desde un CSV o Excel con columnas de coordenadas |
| [`convertir`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Pasa un archivo de un formato a otro |
| [`convertir_todo`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Pasa todas las capas de un archivo, una salida por tipo de geometría |
| [`guardar`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Escribe la capa en el formato de la extensión |
| [`comprobar_nombres_shp`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Dice qué nombres de campo no sobreviven a un .shp |
| [`exportar_tabla`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Escribe la tabla de atributos en .csv o .xlsx |
| [`cargar_waypoints`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Lee los waypoints de un GPX |
| [`cargar_gpx`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Lee un GPX, de puntos o de líneas |
| [`cargar_tracks`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Lee los tracks de un GPX como líneas |
| [`detectar_utm`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Código EPSG de la zona UTM de la capa |
| [`detectar_cota`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Encuentra el campo de cota y la equidistancia de unas curvas de nivel |
| [`detectar_campo`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Encuentra el campo que contiene ciertos valores |
| [`listar_capas`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Nombres de las capas de un archivo |
| [`leer_cabecera`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Qué trae un archivo, sin cargar sus entidades |
| [`describir`](../src/geophis/GEOPHIS.md#archivopy-es-de-capas) | Resumen de una capa: tipos, CRS, campos, vacías e inválidas |

## [tabla.py: la tabla de atributos](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos)

| Función | Qué hace |
|---|---|
| [`seleccionar_por_atributo`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Seleccionar por atributo*: filtra las entidades con una consulta |
| [`seleccionar_por_ubicacion`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Seleccionar por ubicación*: filtra las entidades por su relación con otra capa |
| [`estadisticas_de_resumen`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Estadísticas de resumen*: conteo y estadísticos por grupo |
| [`unir_campo`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Unir campo*: pega una tabla a la capa por una clave común |
| [`atributos_a_mayusculas`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Pasa a mayúsculas los nombres de campo y los textos |
| [`atributos_a_minusculas`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Pasa a minúsculas los nombres de campo y los textos |
| [`listar_campos`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Campos de una capa, con tipo, nulos y ejemplo |
| [`agregar_campo`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Agregar campo*: crea un campo nuevo |
| [`calcular_campo`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Calculadora de campos*: llena un campo con una expresión |
| [`renombrar_campos`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Cambia nombres de campo |
| [`eliminar_campos`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | *Eliminar campo*: quita campos |
| [`conservar_campos`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Deja solo los campos indicados |
| [`ordenar_campos`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Pone primero los campos indicados |
| [`cambiar_tipo`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Convierte un campo a texto, entero, decimal o fecha |
| [`reemplazar_valores`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Cambia unos valores de un campo por otros |
| [`calcular_fecha_hora`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Fecha y hora local desde el tiempo UTC del GPS |
| [`ordenar_filas`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Ordena las entidades por uno o más campos |
| [`crear_capa`](../src/geophis/GEOPHIS.md#tablapy-la-tabla-de-atributos) | Crea una capa desde geometrías sueltas |

## [proyeccion.py: CRS](../src/geophis/GEOPHIS.md#proyeccionpy-crs)

| Función | Qué hace |
|---|---|
| [`reproyectar`](../src/geophis/GEOPHIS.md#proyeccionpy-crs) | Pasa la capa a otro sistema de coordenadas |

## [geometria.py: vector](../src/geophis/GEOPHIS.md#geometriapy-vector)

| Función | Qué hace |
|---|---|
| [`recortar`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Recortar* (Clip): deja lo que cae dentro de otra capa |
| [`disolver`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Une todas las entidades en una |
| [`disolver_por_grupo`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Disolver* (Dissolve): una entidad por cada valor de un campo |
| [`separar_multipartes`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *De multiparte a parte simple*: una fila por pieza |
| [`zona_de_influencia`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Zona de influencia* (Buffer) |
| [`borrar`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Borrar* (Erase): quita lo que pisa otra capa |
| [`resolver_por_prioridad`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Junta capas encimadas: en cada sitio gana la de mayor prioridad |
| [`repartir_por_cercania`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Reparte el solape entre dos capas: cada pedazo va a la más cercana |
| [`fusionar`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Fusionar* (Merge): junta varias capas en una |
| [`puntos_a_linea`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Une puntos en una línea |
| [`puntos_a_poligono`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Une puntos en un polígono, por orden o por su envolvente |
| [`linea_a_poligono`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Cierra líneas como polígonos |
| [`poligono_a_linea`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Contorno de los polígonos como líneas |
| [`crear_cuadro`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Rectángulo que envuelve la capa, con margen |
| [`cuadros_mde`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Los cuadros de recorte y de salida que pide `interpolar_mde` |
| [`limpiar_vacias`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Quita las entidades sin geometría |
| [`reparar_geometrias`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Corrige las geometrías inválidas |
| [`calcular_superficie`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Añade un campo con la superficie de cada entidad |
| [`superficie_total_ha`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Superficie total de la capa, en hectáreas |
| [`superficie_total`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Superficie total de la capa, en la unidad pedida |
| [`comprobar_particion`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Comprueba que unas capas cubren la zona sin huecos ni encimados |
| [`longitud_total_m`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Longitud total de la capa, en metros |
| [`longitud_total`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Longitud total de la capa, en la unidad pedida |
| [`concordancia_lineas`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Compara una red de líneas con otra: precisión y cobertura |
| [`bloques_ajedrez`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Cuadros alternados para separar datos de ajuste y de prueba |
| [`pendiente_sostenida`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Pendiente máxima que la cartografía puede sostener en la zona |
| [`ancho_banda`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Ancho medido de las bandas de la clase de pendiente más alta |
| [`SinBanda`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Excepción: la clase más alta no existe en la zona |
| [`sostenimiento_por_clase`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Separación entre curvas que la cartografía sostiene en cada clase |
| [`separacion_media`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Separación media entre curvas de nivel |
| [`auditar_rangos`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Contrasta cada rango de pendiente con lo que la cartografía sostiene |
| [`intersecar`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Intersecar* (Intersect): las partes comunes de dos capas |
| [`union_espacial`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Unión espacial* (Spatial Join): pega atributos por ubicación |
| [`entidad_a_punto`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *De entidad a punto*: un punto por entidad |
| [`vertices_a_puntos`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *De vértices a puntos*: un punto por vértice |
| [`cercano`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Cercano* (Near): la entidad más próxima y su distancia |
| [`puntos_sobre_linea`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Puntos a intervalo fijo a lo largo de una línea (cadenamiento) |
| [`identidad`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Identidad* (Identity): parte una capa donde la pisa otra |
| [`union`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Unión* (Union): dos capas partidas en sus cruces |
| [`thiessen`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Polígonos de Thiessen (Voronoi) dentro de una zona |
| [`partir_por_linea`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Parte polígonos con líneas |
| [`calcular_longitud`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Añade un campo con la longitud de cada entidad |
| [`calcular_coordenadas`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Añade las coordenadas de cada punto como campos |
| [`medir_geodesico`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Superficie y longitud sobre el elipsoide, para comparar con el plano |
| [`simplificar`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Quita vértices sin abrir huecos entre vecinos |
| [`cerrar_microhuecos`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Cierra rendijas entre polígonos vecinos |
| [`rellenar_huecos`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Quita los huecos interiores de los polígonos |
| [`subdividir_por_area`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Parte los polígonos que pasan de una superficie |
| [`eliminar_menores`](../src/geophis/GEOPHIS.md#geometriapy-vector) | *Eliminar* (Eliminate): absorbe los polígonos chicos en un vecino |
| [`ruta_red`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Ruta más rápida por una red de caminos |
| [`isocronas`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Lo que se alcanza por la red en cierto tiempo |
| [`nombre_campo_libre`](../src/geophis/GEOPHIS.md#geometriapy-vector) | Nombre de campo que no choca con los de la capa |

## [raster.py: arrays 2D numpy + transform/crs](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs)

| Función | Qué hace |
|---|---|
| [`cargar_raster`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Lee un ráster de una banda |
| [`cargar_bandas`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Lee varias bandas de un ráster |
| [`guardar_raster`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Escribe un arreglo como GeoTIFF |
| [`recortar_raster`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Lee de un ráster solo lo que cae en una zona |
| [`mosaico`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Junta varios rásters en uno |
| [`rellenar_nodata`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Rellena las celdas sin dato con la más cercana |
| [`mascara_relleno`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Marca las celdas que el relleno de NoData contamina |
| [`remuestrear`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Cambia el tamaño de celda |
| [`suavizar_raster`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Suaviza un MDE con ruido antes de trazar curvas |
| [`reproyectar_raster`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Pasa un ráster a otro sistema de coordenadas |
| [`indice_vegetacion`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Índices de vegetación (NDVI y otros) desde las bandas |
| [`interpolar_mde`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | MDE desde curvas de nivel |
| [`planos_de_curva`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Marca las mesetas falsas que deja interpolar curvas |
| [`cotas_por_cruce`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Da cota a los cauces por sus cruces con las curvas |
| [`validar_mde`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Error de `interpolar_mde`, medido con puntos apartados |
| [`rasterizar`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Pasa una capa vectorial a máscara |
| [`extraer_valores`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Valor del ráster en cada punto |
| [`combinar_categorias`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Cruza dos rásters de clases en uno |
| [`poligonizar`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Pasa un ráster de clases a polígonos |
| [`limpiar_moteado`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Absorbe las manchas chicas de un ráster de clases |
| [`resumen_raster`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Estadísticas de control de un ráster |
| [`sombreado`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | *Sombreado* (Hillshade) de un MDE |
| [`estadisticas_zonales`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | *Estadísticas zonales*: resume un ráster por polígono |
| [`alinear_rasters`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Lleva varios rásters a la misma malla |
| [`curvas_de_nivel`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Curvas de nivel desde un MDE |
| [`vista_previa`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | PNG en grises para revisar un ráster o una capa |
| [`calcular_orientacion`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | *Orientación* (Aspect) de la ladera |
| [`calcular_pendiente`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | *Pendiente* (Slope) por celda |
| [`ruta_a_pie`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Ruta a pie más rápida sobre un MDE |
| [`ruta_costo_minimo`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | Ruta de menor costo sobre un ráster de costo |
| [`reclasificar_rangos`](../src/geophis/GEOPHIS.md#rasterpy-arrays-2d-numpy--transformcrs) | *Reclasificar* (Reclassify): pasa un ráster continuo a códigos por rangos |

## [hidrologia.py: flujo (pysheds)](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds)

| Función | Qué hace |
|---|---|
| [`quemar_cauces`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Hunde los cauces en el MDE para guiar el flujo |
| [`acondicionar_mde`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Prepara el MDE para calcular el flujo |
| [`acumulacion_flujo`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | *Acumulación de flujo*: celdas que drenan a cada una |
| [`rellenar_sumideros`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | *Rellenar* (Fill): quita los sumideros del MDE |
| [`altura_sobre_cauce`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Altura de cada celda sobre su cauce (HAND) |
| [`etiquetar_laderas`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Numera las laderas que separan los cauces |
| [`red_drenaje`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Red de drenaje como líneas |
| [`orden_cauces`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Orden de los cauces, en ráster |
| [`delimitar_cuenca`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Cuenca que drena a un punto |
| [`microcuencas`](../src/geophis/GEOPHIS.md#hidrologiapy-flujo-pysheds) | Divide la zona en microcuencas |

## [satelite.py: Sentinel-2 por Earth Search, sin cuenta ni token](../src/geophis/GEOPHIS.md#satelitepy-sentinel-2-por-earth-search-sin-cuenta-ni-token)

| Función | Qué hace |
|---|---|
| [`buscar_sentinel2`](../src/geophis/GEOPHIS.md#satelitepy-sentinel-2-por-earth-search-sin-cuenta-ni-token) | Busca escenas Sentinel-2 del predio por fecha y nubes |
| [`imagen_sentinel2`](../src/geophis/GEOPHIS.md#satelitepy-sentinel-2-por-earth-search-sin-cuenta-ni-token) | Descarga las bandas de la fecha más limpia |

## [metrologia.py: las reglas, aritmética pura (nada mide)](../src/geophis/GEOPHIS.md#metrologiapy-las-reglas-aritmética-pura-nada-mide)

| Función | Qué hace |
|---|---|
| [`min_pixeles_umm`](../src/geophis/GEOPHIS.md#metrologiapy-las-reglas-aritmética-pura-nada-mide) | Celdas que caben en la unidad mínima cartografiable |
| [`umbral_celdas`](../src/geophis/GEOPHIS.md#metrologiapy-las-reglas-aritmética-pura-nada-mide) | Celdas que equivalen a un área aportadora |
| [`tolerancia_rasterizacion_ha`](../src/geophis/GEOPHIS.md#metrologiapy-las-reglas-aritmética-pura-nada-mide) | Diferencia de superficie esperable al rasterizar un polígono |
| [`margen_borde_celdas`](../src/geophis/GEOPHIS.md#metrologiapy-las-reglas-aritmética-pura-nada-mide) | Margen que necesita el MDE alrededor del predio, en celdas |
| [`resolucion_regla`](../src/geophis/GEOPHIS.md#metrologiapy-las-reglas-aritmética-pura-nada-mide) | Tamaño de celda para un MDE de pendientes |

## [zonas.py: ráster continuo a polígonos por rangos](../src/geophis/GEOPHIS.md#zonaspy-ráster-continuo-a-polígonos-por-rangos)

| Función | Qué hace |
|---|---|
| [`zonificar`](../src/geophis/GEOPHIS.md#zonaspy-ráster-continuo-a-polígonos-por-rangos) | Ráster continuo a polígonos por rangos |

## [lamina.py: PNG de revisión con color, leyenda, escala y cita](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita)

| Función | Qué hace |
|---|---|
| [`panel_rgb`](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita) | Panel en color natural |
| [`panel_continuo`](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita) | Panel de un ráster continuo, con barra de color |
| [`panel_clases`](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita) | Panel de un ráster de clases, con leyenda |
| [`lamina`](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita) | Junta paneles en un PNG con título, escala, norte y cita |
| [`rotulo_escenas`](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita) | Texto con las fechas de las escenas usadas |
| [`cita_sentinel2`](../src/geophis/GEOPHIS.md#laminapy-png-de-revisión-con-color-leyenda-escala-y-cita) | Cita de Copernicus para las imágenes usadas |

## [barridos.py: lo que MIDE sobre el MDE y la carta (ninguna decide: reportan)](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan)

| Función | Qué hace |
|---|---|
| [`barrer_resolucion`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Prueba varios tamaños de celda y compara la clase más alta |
| [`barrer_vecinos`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Encuentra cuántos vecinos necesita la interpolación |
| [`raster_distancia`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Distancia de cada celda a la curva de nivel más cercana |
| [`separaciones`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Distribución de las separaciones entre curvas |
| [`juzgar_clasificaciones`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Compara clasificaciones de un predio contra la carta y recomienda una |
| [`histograma_fase`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Dice si el MDE refleja el terreno o solo las curvas |
| [`amplitud_rizo`](../src/geophis/GEOPHIS.md#barridospy-lo-que-mide-sobre-el-mde-y-la-carta-ninguna-decide-reportan) | Amplitud mínima del rizo que deja el interpolador |

## [parametros.py: parámetros con PROCEDENCIA](../src/geophis/GEOPHIS.md#parametrospy-parámetros-con-procedencia)

| Función | Qué hace |
|---|---|
| [`derivar_parametros`](../src/geophis/GEOPHIS.md#parametrospy-parámetros-con-procedencia) | Mide y calcula los parámetros del MDE, cada uno con su procedencia |
| [`sin_medir`](../src/geophis/GEOPHIS.md#parametrospy-parámetros-con-procedencia) | Los parámetros que quedaron por defecto |
| [`tabla_procedencia`](../src/geophis/GEOPHIS.md#parametrospy-parámetros-con-procedencia) | Imprime los parámetros con su valor y su fuente |
| [`comprobar_cifras_firmes`](../src/geophis/GEOPHIS.md#parametrospy-parámetros-con-procedencia) | Falla si lo medido no reproduce las cifras firmes del predio |

---

Índice derivado de `GEOPHIS.md`. `tests/test_docs.py` comprueba que todas las funciones de `__all__` estén aquí, así que una función nueva sin fila hace fallar la suite.