# geophis

**Librería de Python para SIG en español. Del shapefile y el MDE a curvas de nivel,
clases de pendiente, cuencas y superficies en hectáreas, con scripts que se leen
como la tarea y que puedes escribir tú o pedirle a una IA.**

[![PyPI](https://img.shields.io/pypi/v/geophis)](https://pypi.org/project/geophis/)
![Python 3.11 a 3.14](https://img.shields.io/badge/python-3.11%20a%203.14-3776AB?logo=python&logoColor=white)
![geopandas + rasterio](https://img.shields.io/badge/base-geopandas%20%2B%20rasterio-139C5A)
![Idioma: español](https://img.shields.io/badge/API-en%20espa%C3%B1ol-red)
[![Licencia: GPL v3+](https://img.shields.io/badge/licencia-GPL--3.0--or--later-blue)](https://github.com/antruc/geophis/blob/main/LICENSE)

![Logo de geophis](https://raw.githubusercontent.com/antruc/geophis/main/logo.svg)

## Contenido

- [Para qué sirve](#para-qué-sirve)
- [Instalación](#instalación)
- [Scripts hechos con IA](#scripts-hechos-con-ia)
- [Ejemplo básico](#ejemplo-básico)
- [Documentación](#documentación)
- [Convenciones](#convenciones)
- [Desarrollo](#desarrollo)
- [Licencia](#licencia)
- [Créditos](#créditos)

## Para qué sirve

Para automatizar el trabajo forestal y territorial que termina en un entregable: shapefiles, rásters y cifras de superficie. En vez de repetir clics en QGIS o ArcGIS, escribes un script que se lee como la tarea (`cargar`, `recortar`, `calcular_pendiente`, `curvas_de_nivel`, `guardar`) y lo vuelves a correr cuando cambia un dato. Por debajo usa geopandas y shapely (vector), rasterio (ráster), pyproj (proyecciones) y scipy (análisis espacial), sin que tengas que repetir su sintaxis.

Úsala cuando repites el mismo proceso en cada predio, o cambia un dato y hay que rehacer las curvas, la pendiente y las superficies.

**Qué cubre:**

- **Vector y tabla:** cargar, guardar y convertir entre shp, gpkg, geojson, gpx, kml, kmz, CSV y Excel (`convertir("puntos.xlsx", "puntos.kmz", x="X", y="Y", crs=32613)` en una línea); recortar, disolver, zona de influencia, superficies, uniones y edición de campos
- **Ráster y terreno:** curvas de nivel y pendiente desde un MDE de terreno, no de superficie (LiDAR, dron u oficial; .tif o el .xyz en malla de INEGI, no nubes de puntos LAS/LAZ), clases por rangos con filtro de manchas chicas, índices de vegetación y rutas sobre el terreno o una red de caminos. Si solo tienes una carta de curvas, también interpola el MDE
- **Hidrología:** flujo, red de drenaje, orden de cauces, cuencas y microcuencas
- **Sentinel-2:** una imagen limpia de la temporada sobre el predio (99 % o más; si ninguna fecha llega, combina varias), sin cuenta ni token. Aparte, la cita obligatoria y una lámina PNG de revisión
- **Recetas completas** en [`GEOPHIS.md`](https://github.com/antruc/geophis/blob/main/src/geophis/GEOPHIS.md): del MDE a las curvas de nivel, a las hectáreas por clase de pendiente o a las cuencas, con todo lo que se decide en un bloque `CONFIG`

**Lo que te ahorra frente a un script con geopandas y rasterio a secas:**

- Cartografía estatal para un predio chico: `cargar(..., bbox=predio)` y `recortar_raster` leen solo la ventana del predio, sin cargar el archivo entero
- Capas en CRS distintos: `recortar`, `intersecar`, `borrar` y `union_espacial` reproyectan la segunda capa solas
- Superficie vieja: si recortas después de calcular las hectáreas, `guardar` avisa que la columna ya no corresponde
- Huecos o doble conteo: `comprobar_particion` dice en hectáreas cuánto falta o sobra para que las clases sumen el predio
- Terreno inventado: en las clases de pendiente, donde el MDE no tiene dato no se rellena, y sale como clase `SIN DATO` con sus hectáreas. En hidrología sí se rellena, y la consola avisa cuántas hectáreas
- Errores en español que dicen qué falló y cómo arreglarlo, en vez de un error técnico de GDAL en inglés

**Cifras que se pueden defender.** Cuando el MDE se interpola desde curvas, los números que el script no decide (resolución del MDE, umbrales, superficie mínima de una mancha) se miden desde tus propios datos o se derivan de lo que tú declaras (la escala, los rangos), no se copian de otro predio. Si alguno quedó sin elegir, la comprobación que exige `GEOPHIS.md` detiene el script, y la librería imprime en consola de dónde salió cada número para revisarlo. Con un MDE ya hecho, la resolución la declaras tú en `CONFIG`, con su razón al lado.

No hace teledetección clasificada ni geocodificación, ni se conecta con SIG de escritorio. Por su cuenta solo usa internet para bajar Sentinel-2 desde Earth Search; también lee un ráster remoto si le das su URL.

**¿Necesitas una app simple para convertir archivos?** [Nahual](https://github.com/antruc/nahual) usa geophis para pasar de shp a kml, de gpx a shp, de Excel a kmz y más, en Windows y Linux, sin escribir código.

## Instalación

Requiere Python 3.11 a 3.14. Python 3.15 todavía no: pyogrio y scikit-image no tienen versión estable para 3.15.

```bash
pip install geophis
```

En Windows, si `pip` no se reconoce, usa `py -m pip install geophis`

- Comprueba la instalación: `python -c "import geophis; print(geophis.__version__)"`
- Para actualizar: `pip install -U geophis`
- Si tienes ArcGIS o QGIS, instala geophis en un Python propio (de python.org), no en el que trae ese programa: sus librerías de GDAL pueden chocar

## Scripts hechos con IA

**¿Se puede automatizar el trabajo SIG con una IA, en español?** Sí: le pides la tarea a Claude, ChatGPT u otro asistente en lenguaje normal, y te devuelve un script de geophis que corres en tu equipo con tus propios datos. Basta con darle [`GEOPHIS.md`](https://github.com/antruc/geophis/blob/main/src/geophis/GEOPHIS.md) como contexto: trae todas las funciones con su firma y sus trampas, más las reglas de trabajo.

**En un chat (Claude Desktop, ChatGPT u otro):**

1. Crea un Proyecto en Claude (o el asistente que uses) y sube [`GEOPHIS.md`](https://github.com/antruc/geophis/blob/main/src/geophis/GEOPHIS.md) como contexto del proyecto
2. Pide la tarea en lenguaje normal: "del MDE del predio, saca las curvas cada 5 m y clasifica la pendiente en 0 a 15, 15 a 30 y más de 30 %". Lo que decides tú (los rangos, la escala, la equidistancia) va en el pedido; lo que se puede medir, como la zona UTM, lo mide el script. Si falta una decisión, la IA pregunta antes de escribir código
3. Corre el script que te devuelve: `python mi_script.py`
4. Pega la salida de consola completa en la conversación. Los avisos de la librería salen por consola, y es lo que la IA necesita para corregir

**Con un agente que ejecuta código** (Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot), los pasos 3 y 4 los hace el agente: escribe el script, lo corre y lee la salida él mismo. En vez de subir `GEOPHIS.md`, instala una vez el skill [`skills/geophis`](https://github.com/antruc/geophis/tree/main/skills/geophis). El skill lee el `GEOPHIS.md` que viene dentro del paquete instalado, así que siempre corresponde a tu versión de geophis y no hay que actualizarlo con cada `pip install -U geophis`

- Con Node.js 22.20 o superior: `npx skills add antruc/geophis -g`. Eliges en qué agentes se instala, y `-g` lo deja disponible en todas tus carpetas
- A mano: copia la carpeta `skills/geophis` a `~/.claude/skills/` (Claude Code) o a `~/.agents/skills/` (Codex). Para Cursor, Gemini CLI y Copilot, a `.agents/skills/` dentro de tu carpeta de trabajo

**Normas de trabajo (opcional).** [`docs/NORMAS.md`](https://github.com/antruc/geophis/blob/main/docs/NORMAS.md) es un ejemplo de normas: dónde entregar los scripts, cómo nombrarlos y cuándo ejecutar el proceso. Para usarlo:

1. Adáptalo a tu equipo. La norma 3 remite a un archivo propio de nombres de archivo (`NOMENCLATURA_SIG.md`): créalo o borra esa norma
2. En Claude Desktop: pega el texto en el campo "Instrucciones" del Proyecto (no lo subas como archivo) y sube tu `NOMENCLATURA_SIG.md` junto a `GEOPHIS.md`
3. Con un agente: guárdalo como `AGENTS.md` en la carpeta donde trabajas, junto a tu `NOMENCLATURA_SIG.md`
4. Solo con Claude Code, si es anterior a la versión 2.1.277 o si ya hay un `CLAUDE.md` en esa carpeta o más arriba: agrega la línea `@AGENTS.md` al `CLAUDE.md` de esa carpeta (créalo si no existe). En los demás casos lee `AGENTS.md` solo

Sin IA, el mismo [`GEOPHIS.md`](https://github.com/antruc/geophis/blob/main/src/geophis/GEOPHIS.md) sirve para escribir los scripts a mano: se salta la sección "Para la IA", se parte de la receta que se parezca a la tarea y cada función se busca por nombre en [`docs/API.md`](https://github.com/antruc/geophis/blob/main/docs/API.md).

## Ejemplo básico

```python
import geophis as geo

predio = geo.cargar("predio.shp")
EPSG_UTM = geo.detectar_utm(predio)                         # la zona UTM se mide, no se teclea
predio = geo.reproyectar(predio, EPSG_UTM)                  # UTM: distancias en metros
predio = geo.calcular_superficie(predio, campo="SUP")       # hectáreas por polígono
print(geo.superficie_total_ha(predio), "ha")
geo.guardar(predio, "predio_utm.shp")
```

Scripts completos en [`ejemplos/`](https://github.com/antruc/geophis/tree/main/ejemplos).

## Documentación

| Archivo | Para qué |
|---|---|
| [`src/geophis/GEOPHIS.md`](https://github.com/antruc/geophis/blob/main/src/geophis/GEOPHIS.md) | La documentación completa, para personas y para IA: todas las funciones de `__all__` con su firma y sus trampas, las reglas y las recetas de curvas de nivel, pendientes e hidrología. La sección "Para la IA" es solo para la IA. Es también el único archivo de geophis que hay que cargar en un Proyecto de Claude |
| [`docs/DECISIONES.md`](https://github.com/antruc/geophis/blob/main/docs/DECISIONES.md) | Para personas: las mediciones que justifican cada regla y las alternativas descartadas. No se sube al Proyecto |
| [`docs/API.md`](https://github.com/antruc/geophis/blob/main/docs/API.md) | Índice para buscar una función por nombre: una línea por función, con enlace a su entrada completa en `GEOPHIS.md` |
| [`docs/NORMAS.md`](https://github.com/antruc/geophis/blob/main/docs/NORMAS.md) | Ejemplo de normas de trabajo. En Claude Desktop se pega su texto en "Instrucciones" (no se sube como archivo); con un agente se copia como `AGENTS.md` en la carpeta de trabajo |
| [`skills/geophis/`](https://github.com/antruc/geophis/tree/main/skills/geophis) | Skill para agentes que ejecutan código (Claude Code, Codex, Cursor...): les hace leer el `GEOPHIS.md` del paquete instalado |
| [`ejemplos/`](https://github.com/antruc/geophis/tree/main/ejemplos) | Scripts completos: `caminos.py` (buffer jerárquico), `hidrologia.py` (buffer por condición), `curvas.py` (MDE a curvas de nivel), `mde.py` (el inverso, si solo hay curvas) |

## Convenciones

- Una función por tarea SIG, con nombre en español. Las simples envuelven una operación de la librería base; las de MDE, pendiente, zonificación y rutas encadenan varias
- La lógica de dominio (claves de rodal, umbrales del predio) se queda en los scripts; la librería solo aporta operaciones SIG genéricas
- Distancias y márgenes en unidades del CRS activo; usar UTM para metros. `zona_de_influencia` y `crear_cuadro` fallan con un CRS en grados si la distancia o el margen no son 0. Las funciones de capa que miden en metros sin decirlo en la firma fallan con un CRS en grados o en pies. `calcular_pendiente` no puede saberlo, porque recibe el `transform` y no el CRS: reproyecta antes el MDE
- Las funciones que devuelven capa trabajan sobre una copia y no mutan la entrada. Excepción: `reproyectar` devuelve la misma capa si ya está en el CRS pedido
- `recortar`, `intersecar`, `borrar` y `union_espacial` alinean el CRS solos, reproyectando el segundo argumento. `fusionar` no lo hace, a propósito
- Avisos y reportes por consola con `print`; los errores en español con mensaje claro: `ValueError` para datos y argumentos (también los que nacen en pandas, shapely o pyproj, que geophis traduce), `OSError` (`FileNotFoundError`, `PermissionError`) para archivos y `RuntimeError` para la red

El detalle de cada convención, con la medición que la justifica, está en [`docs/DECISIONES.md`](https://github.com/antruc/geophis/blob/main/docs/DECISIONES.md).

## Desarrollo

```bash
git clone https://github.com/antruc/geophis.git
cd geophis && pip install -e ".[dev]"
pytest                 # pruebas
ruff check src tests   # linter
ruff format src tests ejemplos  # formateo
```

[`.claude/CLAUDE.md`](https://github.com/antruc/geophis/blob/main/.claude/CLAUDE.md) son las instrucciones para desarrollar la librería con Claude Code. No son para usar geophis: para eso están el skill y [`docs/NORMAS.md`](https://github.com/antruc/geophis/blob/main/docs/NORMAS.md).

| Ruta | Qué hace |
|---|---|
| [src/geophis/archivo.py](https://github.com/antruc/geophis/blob/main/src/geophis/archivo.py) | Cargar y guardar capas: shp, gpkg, geojson, gpx, kml, kmz, CSV y Excel |
| [src/geophis/geometria.py](https://github.com/antruc/geophis/blob/main/src/geophis/geometria.py) | Recortar, disolver, zona de influencia, fusionar, solapes, superficies |
| [src/geophis/tabla.py](https://github.com/antruc/geophis/blob/main/src/geophis/tabla.py) | Tabla de atributos: seleccionar, resumir, unir y editar campos |
| [src/geophis/proyeccion.py](https://github.com/antruc/geophis/blob/main/src/geophis/proyeccion.py) | CRS, reproyección, detección de la zona UTM y coordenadas de puntos |
| [src/geophis/raster.py](https://github.com/antruc/geophis/blob/main/src/geophis/raster.py) | E/S ráster, remuestreo, curvas de nivel, pendiente, rutas y MDE desde curvas |
| [src/geophis/zonas.py](https://github.com/antruc/geophis/blob/main/src/geophis/zonas.py) | De un ráster continuo a polígonos por rangos (reclasificar, sieve, poligonizar) |
| [src/geophis/hidrologia.py](https://github.com/antruc/geophis/blob/main/src/geophis/hidrologia.py) | Flujo D8, red de drenaje y cuencas (único módulo que usa pysheds) |
| [src/geophis/satelite.py](https://github.com/antruc/geophis/blob/main/src/geophis/satelite.py) | Sentinel-2 L2A por Earth Search y lectura por ventana |
| [src/geophis/parametros.py](https://github.com/antruc/geophis/blob/main/src/geophis/parametros.py), [metrologia.py](https://github.com/antruc/geophis/blob/main/src/geophis/metrologia.py) | Parámetros con procedencia y las reglas que los derivan |
| [src/geophis/barridos.py](https://github.com/antruc/geophis/blob/main/src/geophis/barridos.py) | Cadenas completas sobre el MDE y barridos de parámetros |
| [src/geophis/lamina.py](https://github.com/antruc/geophis/blob/main/src/geophis/lamina.py) | PNG de revisión de varios paneles |

## Licencia

Copyright (C) 2026 antruc.

geophis es software libre: puedes redistribuirlo y modificarlo bajo los
términos de la [Licencia Pública General de GNU](https://github.com/antruc/geophis/blob/main/LICENSE) publicada por la
Free Software Foundation, versión 3 o (a tu elección) cualquier posterior
(`GPL-3.0-or-later`). Se entrega sin garantía.

La fuente DejaVu Sans que usa `lamina` va incluida sin cambios, con su propia
licencia en [src/geophis/fuentes/LICENSE_DEJAVU.txt](https://github.com/antruc/geophis/blob/main/src/geophis/fuentes/LICENSE_DEJAVU.txt).
Las imágenes Sentinel-2 son datos Copernicus y exigen cita: `imagen_sentinel2` la
imprime en consola, `cita_sentinel2` la devuelve y `lamina` la escribe si la pasas
en `cita=`.

## Créditos

- [geopandas](https://geopandas.org) y [shapely](https://shapely.readthedocs.io): vector
- [rasterio](https://rasterio.readthedocs.io) y [pyproj](https://pyproj4.github.io/pyproj/): ráster y proyecciones
- [scipy](https://scipy.org), [scikit-image](https://scikit-image.org) y [contourpy](https://contourpy.readthedocs.io): interpolación, rutas y curvas
- [pysheds](https://github.com/mdbartos/pysheds): hidrología
- [Earth Search](https://element84.com/earth-search/) de Element 84 y [Copernicus](https://www.copernicus.eu): imágenes Sentinel-2
