"""Entrada y salida de capas (leer/escribir archivos vectoriales)."""

import csv
import html
import os
import re
import shutil
import tempfile
import unicodedata
import warnings
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from os import PathLike
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from pyproj import CRS
from shapely.geometry import LineString, MultiLineString, MultiPoint
from shapely.geometry.base import BaseGeometry

from .metrologia import _paso_escalera
from .proyeccion import (
    _UNIDADES_AREA,
    _UNIDADES_LONGITUD,
    _area_m2,
    _avisar_datum,
    _exigir_crs,
    _exigir_destino,
    _longitud_m,
    _no_vacia,
    calcular_coordenadas,
)
from ._rutas import (
    _es_remota,
    _escribir_aparte,
    _exigir_archivo,
    _exigir_salida,
    _traducir_errores,
)
from ._salida import _callado, _mostrar

# Formatos que exigen WGS84 lon/lat (EPSG:4326) y driver propio de GDAL.
# GPX y KML/KMZ solo hablan geográficas; GeoJSON también desde el RFC 7946
# (2016): quitó el miembro `crs`, y un GeoJSON en UTM se pinta en otro sitio
# (o en ninguno) en los visores web. Hay que reproyectar al exportar.
_DRIVERS_GEO = {
    ".gpx": "GPX",
    ".kml": "LIBKML",
    ".kmz": "LIBKML",
    ".geojson": "GeoJSON",
    ".json": "GeoJSON",
}

# Lo que `guardar` sabe escribir. Otra extensión no falla en GDAL: crea una
# CARPETA con ese nombre y un .shp dentro, así que se corta antes.
_EXT_VECTOR = {
    ".shp",
    ".gpkg",
    ".fgb",
    ".gml",
    ".dxf",
    ".tab",
}

# Lo que se abre con `cargar_raster` y no con `cargar`.
_EXT_RASTER = {".tif", ".tiff", ".xyz", ".asc", ".img"}

# Esquema fijo del driver DXF de GDAL: otra columna no se puede escribir.
_CAMPOS_DXF = {"Layer", "PaperSpace", "SubClasses", "Linetype", "EntityHandle", "Text"}

# Formatos de tabla: atributos, y en `guardar` las coordenadas si son puntos.
_EXT_TABLA = {".csv", ".xlsx"}

# Columnas que guardan área (calcular_superficie y sus recortes SHP a 10 chars).
_COLS_AREA = {
    "SUP",
    "SUPERFICIE_HA",
    "SUPERFICIE_M2",
    "SUPERFICIE_KM2",
    "SUPERFICIE",
    "AREA",
    "AREA_HA",
    # ESRI (Shape_Area en unidades del CRS) y los de uso común en capas de fuera
    "SHAPE_AREA",
    "SUP_HA",
    "HECTAREAS",
    "HAS",
}
# Las que escribe `calcular_longitud` mas las abreviadas por el SHP a 10
# caracteres, que es como llegan de vuelta al cargar la capa guardada.
_COLS_LONGITUD = {
    "LONGITUD_M",
    "LONGITUD_KM",
    "LONGITUD_K",
    "LONGITUD",
    "LARGO",
    "LARGO_M",
    "PERIMETRO",
    "SHAPE_LENG",
    "SHAPE_LENGTH",
    "LONG_M",
}
# calcular_superficie redondea a 2 decimales, así que la columna guardada puede
# diferir hasta 0.005 de la geometría viva sin estar obsoleta. Sin esta holgura
# absoluta, la tolerancia relativa (0.1%) daría aviso falso en polígonos < 5 ha.
_TOL_REDONDEO = 0.005

# Avisos de GDAL/pyogrio (en inglés) traducidos: fragmento a buscar -> texto ES.
#
# Ninguna traducción nombra un FORMATO que el aviso no nombre: los avisos de
# GDAL son genéricos, y nombrar otro formato manda a revisar el esquema de uno
# que no se está usando. El formato está en la extensión que se pidió.
_AVISOS_ES = {
    "Column names longer than 10 characters": "el formato SHP recorta los nombres de columna a 10 caracteres",
    "created as String field": "un campo de fecha/hora se guardó como texto (limitación del formato)",
    "Normalized/laundered field name": "el formato renombró un campo para ajustarlo a su esquema",
    "Ignoring invalid WKT": "una fila trae un WKT que no se puede leer y queda sin geometría",
    "NaN of Infinity value found": "hay números infinitos, que el formato no guarda: esos valores quedan vacíos",
    "Non closed ring detected": "un polígono venía sin cerrar: se cerró uniendo el último vértice con el primero",
    "Creating a 256th field": "la capa pasa de 255 campos y muchos programas no leen los demás",
    # "" = se calla: `guardar` ya avisó antes de escribir, con campo y cifra
    "has been truncated to 254 characters": "",
    # GEOS no pone dos puntos: "{}" recibe lo que sigue a la clave (las coordenadas)
    "Self-intersection at or near point": "una geometría se cruza a sí misma cerca del punto {}",
    "More than one layer found": "el archivo tiene varias capas; se leyó la predeterminada (usa capa= para elegir otra)",
    "'crs' was not provided": "la capa no tiene CRS: el archivo sale sin proyección y otros programas no sabrán dónde ubicarla",
}


# Los que llevan el dato en medio del texto: patrón -> texto ES con sus grupos.
_AVISOS_RE_ES = (
    (
        r"Value '?(.*?)'? of field (\S+) .*(?:not successfully written|parsed incompletely)",
        "el valor {0} del campo {1} no cabe o no es un número, y queda incompleto",
    ),
    (r"Invalid coord dimension", "una geometría viene sin coordenadas y queda vacía"),
    (
        r"bad application_id",
        "el archivo no se identifica como GeoPackage: puede ser otra base de datos o "
        "estar dañado",
    ),
)


@contextmanager
def _traducir_avisos() -> Iterator[None]:
    """Captura avisos de GDAL/pyogrio y los reemite en español.

    Los conocidos salen como 'Aviso: ...'; los desconocidos se reemiten tal cual
    para no ocultar nada nuevo.

    El reemitido va en `finally` y FUERA del `catch_warnings`. Fuera del
    `finally`, un cuerpo que lanza se lleva por delante los avisos
    capturados, que es justo cuando explican el fallo (`cargar_tracks` traduce
    la excepción de GDAL y el aviso que la acompaña se perdería). Y fuera
    del `catch_warnings` porque reemitir dentro volvería a capturar en la misma
    lista que se está recorriendo, o sea un bucle infinito.

    **La traducción conserva el DETALLE del aviso original**, que es lo que hay
    detrás de los dos puntos: los nombres, las capas, la cifra. Sin él, GDAL
    diciendo `Normalized/laundered field name: 'superficie_ha' to 'superfic_1'`
    saldría como "renombró un campo", sin decir cuál ni a qué, y ahí el nombre
    nuevo es todo el contenido, porque es el que hay que buscar en la tabla
    guardada. Un aviso sin la cifra no es una guarda.
    """
    capturados: list[warnings.WarningMessage] = []
    try:
        with warnings.catch_warnings(record=True) as registro:
            warnings.simplefilter("always")
            capturados = registro
            yield
    finally:
        for a in capturados:
            texto = str(a.message)
            hallado = next(
                ((m, v) for p, v in _AVISOS_RE_ES if (m := re.search(p, texto))), None
            )
            if hallado:
                print(f"Aviso GDAL: {hallado[1].format(*hallado[0].groups())}")
                continue
            k, es = next(
                ((k, v) for k, v in _AVISOS_ES.items() if k in texto), (None, None)
            )
            if es == "":
                continue
            if es and "{}" in es:
                print(f"Aviso GDAL: {es.format(texto.split(k, 1)[1].strip())}")
            elif es:
                # GDAL pone el dato detrás de los dos puntos; los avisos que no
                # llevan ninguno (el de los 10 caracteres) no pierden nada.
                detalle = texto.split(":", 1)[1].strip() if ":" in texto else ""
                print(f"Aviso GDAL: {es}" + (f": {detalle}" if detalle else ""))
            else:
                warnings.warn(a.message, a.category)


def _exigir_vectorial(ruta: str | PathLike[str]) -> None:
    """Un ráster pasado a un lector vectorial: decirlo, y no "archivo dañado"."""
    ext = os.path.splitext(str(ruta))[1].lower()
    if ext in _EXT_RASTER:
        raise ValueError(
            f"'{ruta}' es un ráster ({ext}), no una capa vectorial.\n"
            "   Haz: recortar_raster(ruta, predio), o cargar_raster(ruta) si lo quieres "
            "entero" + ("; un .xyz necesita además crs=" if ext == ".xyz" else "")
        )


def cargar(
    ruta: str | PathLike[str],
    capa: str | None = None,
    bbox: Any = None,
    crs: Any = None,
) -> gpd.GeoDataFrame:
    """Carga una capa vectorial (.shp, .gpkg, .geojson, .kml, .kmz, .gpx, .dxf...) como GeoDataFrame.

    Parámetros
    ----------
    ruta : str
        Ruta al archivo.
    capa : str, opcional
        Nombre de la capa a leer. Necesario en formatos multicapa: GPX
        (waypoints/routes/tracks) y GeoPackage con varias capas. Si es None
        lee la primera/única; si esa está vacía, la primera con datos, y avisa
        (salvo en GPX: ver `cargar_gpx`).
    bbox : capa, geometría o (minx, miny, maxx, maxy), opcional
        Lee SOLO las entidades que tocan esa ventana, usando el índice
        espacial del archivo. No es un recorte: devuelve las entidades
        enteras que la tocan, así que el `recortar` sigue haciendo falta si
        quieres la geometría cortada.

    crs : EPSG, cadena u objeto CRS, opcional
        CRS de las coordenadas del archivo cuando éste no lo trae (DXF, un
        .shp sin .prj). Se ASIGNA con `set_crs`, no se reproyecta. Si el
        archivo no trae CRS y no se pasa, falla: una capa sin CRS se cruza
        con cualquier otra sin error y cae en otro sitio.

    **DXF (CAD).** Nunca trae CRS, así que `crs=` es obligatorio. La capa de
    CAD viene en la columna `Layer`, y es por donde se filtra:
    `seleccionar_por_atributo(gdf, "Layer == 'curvas'")`. Un DXF mezcla puntos, líneas y
    polígonos en la misma tabla; si pasa, se avisa, y se separa con
    `gdf[gdf.geom_type == "LineString"]` (`seleccionar_por_atributo` no ve la geometría).

    **`bbox` es contra la MEMORIA, no comodidad.** La cartografía de trabajo
    aquí es estatal: la hidrográfica del estado son 384 554 tramos y 133 MB, y
    las curvas de nivel 1 GB. Cargarlas enteras para luego recortar a un predio
    de 1765 ha cuesta lo que se midió al escribir esto:

        sin bbox   33.1 s   763 MB RSS   384 554 filas
        con bbox    7.1 s   164 MB RSS       297 filas

    y en las curvas es peor. No es solo lento: sin recorte previo, un buffer
    sobre la multilínea completa de cada nivel agota la memoria y el sistema
    mata el proceso sin traza. `recortar` no sirve para esto porque para
    recortar hay que haber cargado.

    El CRS lo alinea GDAL: `bbox` puede venir en otro sistema que el archivo y
    la ventana se reproyecta, no las entidades.

    Devuelve
    --------
    GeoDataFrame
    """
    gdf = _leer(ruta, capa, bbox, crs)
    # Polygon con MultiPolygon es normal (un .shp no los distingue): solo se
    # avisa si se mezclan FAMILIAS, y el filtro sugerido es el de la mayoritaria
    familia = _familias(gdf).dropna()
    if familia.nunique() > 1:
        mayor = familia.value_counts().index[0]
        tipos = [mayor, "Multi" + mayor]
        print(
            f"Aviso cargar: '{ruta}' mezcla geometrías {sorted(set(gdf.geom_type.dropna()))}; "
            "separa cada tipo en su capa.\n"
            f"   Haz: gdf[gdf.geom_type.isin({tipos})]"
        )
    if _mostrar():
        print(f"cargar: '{ruta}' {len(gdf)} entidades | CRS: {_crs_corto(gdf.crs)}")
    if len(gdf) == 0:
        print(f"Aviso cargar: '{ruta}' no tiene entidades")
    return gdf


def _prj_ajeno(ruta: str | PathLike[str]) -> bool:
    """True si el .prj que está junto a un .csv es de un .shp con el mismo nombre.

    GDAL le da al CSV el CRS de ese .prj. Convertir `p.csv` a `p.shp` en la misma
    carpeta lo dejaba con el CRS elegido la primera vez, acertado o no.
    """
    base, ext = os.path.splitext(str(ruta))
    return ext.lower() == ".csv" and os.path.exists(base + ".shp")


def _es_utf16(ruta: str | PathLike[str]) -> bool:
    """True si trae el BOM de UTF-16: el "Texto Unicode" de Excel."""
    with open(ruta, "rb") as f:
        return f.read(2) in (b"\xff\xfe", b"\xfe\xff")


def _codificacion(ruta: str | PathLike[str]) -> dict[str, str]:
    """`{"encoding": ...}` para que GDAL lea un .csv; vacío en los demás formatos.

    Sin esto pyogrio usa la del sistema: un CSV en UTF-8 salía en Windows con
    `PeÃ±a`, sin aviso, y uno de Excel en cp1252 fallaba en Linux. Mismo orden
    que `_leer_csv`.
    """
    if os.path.splitext(str(ruta))[1].lower() != ".csv" or _es_remota(ruta):
        return {}
    try:
        with open(ruta, encoding="utf-8") as f:
            while f.read(1 << 20):
                pass
    except UnicodeDecodeError:
        return {"encoding": "cp1252"}
    return {"encoding": "utf-8"}


def _leer(
    ruta: str | PathLike[str], capa: str | None = None, bbox: Any = None, crs: Any = None
) -> gpd.GeoDataFrame:
    """La lectura de `cargar`, sin su reporte ni el aviso de mezcla (ver `convertir_todo`)."""
    _exigir_archivo(ruta, carpeta_ok=True)
    _exigir_vectorial(ruta)
    if crs is not None:
        _exigir_destino(crs, "crs")
    codificacion = _codificacion(ruta)
    if codificacion and _es_utf16(ruta):
        raise ValueError(
            f"'{ruta}' está en UTF-16 (\"Texto Unicode\" de Excel) y así solo se lee como "
            "tabla de puntos: si trae una columna WKT, ábrelo en Excel y guárdalo como "
            "'CSV UTF-8 (delimitado por comas)'.\n"
            "   Haz: cargar_puntos(ruta, x=, y=, epsg=), si son puntos"
        )
    if capa is not None:
        with _traducir_errores(ruta):
            capas = [str(n) for n in gpd.list_layers(ruta)["name"]]
        if capa not in capas:
            raise ValueError(f"'{ruta}' no tiene la capa '{capa}'; capas: {capas}")
    with _traducir_avisos(), _traducir_errores(ruta), _libkml_sin_campo_id():
        gdf = gpd.read_file(ruta, layer=capa, bbox=bbox, **codificacion)
    # la primera capa puede venir vacía (la carpeta raíz de un KML de Gaia). Un GPX
    # no: siempre trae cinco y de elegir se encarga `cargar_gpx`
    if (
        capa is None
        and bbox is None
        and len(gdf) == 0
        and not str(ruta).lower().endswith(".gpx")
    ):
        otra = next(iter(_capas_con_datos(ruta)), None)
        if otra is not None:
            print(
                f"Aviso cargar: la primera capa de '{ruta}' está vacía; se lee '{otra}'"
            )
            return _leer(ruta, capa=otra, crs=crs)
    # el id del Placemark ("ID_00000") no es dato; sin esto un `Id` de ESRI
    # se leía como `Id2` porque chocaba con él
    gdf = gdf.drop(columns=[_CAMPO_ID_LIBKML], errors="ignore")
    if str(ruta).lower().endswith((".kml", ".kmz")):
        gdf = _limpiar_kml(gdf)
    # Sin geometría (CSV sin columna WKT, .dbf suelto, tabla de un GPKG)
    # geopandas devuelve un DataFrame pelado y `.crs` reventaría en inglés.
    if not isinstance(gdf, gpd.GeoDataFrame):
        raise ValueError(
            f"'{ruta}' no tiene geometría, es una tabla: ábrela como puntos si "
            "tiene columnas de coordenadas, o pégala a una capa por una clave.\n"
            "   Haz: cargar_puntos(ruta, x=, y=, epsg=) o unir_campo"
        )
    # De donde salio la capa, para que `derivar_parametros` pueda reportarlo sin
    # que nadie lo teclee. Es BEST EFFORT: `.attrs` de pandas no sobrevive a
    # todas las operaciones, asi que quien lo lee no puede depender de que este.
    # La huella geometrica (n, bbox, longitud) es la parte que no se pierde.
    if _prj_ajeno(ruta):
        gdf = gdf.set_crs(None, allow_override=True)
    gdf.attrs["ruta"] = str(ruta)
    if crs is not None:
        # sin mirar el orden de los ejes: un .prj de ESRI en grados los declara al revés
        if gdf.crs is not None and not gdf.crs.equals(crs, ignore_axis_order=True):
            raise ValueError(
                f"'{ruta}' ya trae CRS {_crs_corto(gdf.crs)} y se pidió crs={crs}; "
                "crs= asigna, no reproyecta: usa reproyectar después de cargar"
            )
        asignado = gdf.crs is None
        gdf = gdf.set_crs(crs, allow_override=True)
        if asignado:
            _avisar_unidades(gdf, f"cargar: '{ruta}'")
    elif gdf.crs is None:
        raise ValueError(
            f"'{ruta}' no trae CRS (un DXF nunca lo trae, un .shp sin .prj "
            "tampoco): hay que decir en qué sistema están las coordenadas.\n"
            "   Haz: cargar(ruta, crs=32613)"
        )
    return gdf


def _en_grados(gdf: gpd.GeoDataFrame) -> bool | None:
    """True si las coordenadas caben en lon/lat; None si no hay ninguna."""
    x0, y0, x1, y1 = gdf.total_bounds
    if not np.isfinite([x0, y0, x1, y1]).all():
        return None
    return bool(max(abs(x0), abs(x1)) <= 180 and max(abs(y0), abs(y1)) <= 90)


def _avisar_unidades(gdf: gpd.GeoDataFrame, quien: str) -> None:
    """Avisa si el CRS recién asignado está en grados y las coordenadas no, o al revés.

    ponytail: solo mira el rango, como `leer_cabecera`. Aviso y no error: una malla
    local en metros junto al origen también cabe en el rango de grados.
    """
    en_grados = _en_grados(gdf)
    if en_grados is None or en_grados == gdf.crs.is_geographic:
        return
    print(
        f"Aviso {quien}: las coordenadas {'parecen' if en_grados else 'no parecen'} estar "
        f"en grados y {_crs_corto(gdf.crs)} {'no lo está' if en_grados else 'sí lo está'}: "
        "la capa puede caer en otro lugar. Revisa el CRS que pediste"
    )


def _familias(gdf: gpd.GeoDataFrame) -> pd.Series:
    """Tipo de cada geometría sin "Multi" (`Polygon` por `MultiPolygon`); nulo si no hay."""
    return gdf.geom_type.str.replace("Multi", "", regex=False)


_EXT_KML = (".kml", ".kmz")

# Columna con la capa de origen en la lectura unida de un KML
_CAMPO_CAPA = "__geophis_capa__"


def _leer_kml_unido(
    ruta: str | PathLike[str], capas: list[str], **kw: Any
) -> pd.DataFrame:
    """Todas las carpetas de un KML en una tabla, con su nombre en `_CAMPO_CAPA`.

    LIBKML interpreta el archivo entero cada vez que se abre: leer carpeta por
    carpeta un KML de Gaia con 107 tardó 88 s. Un VRT que las une sobre una sola
    apertura (`shared`) tarda menos de 1 s.
    """
    import pyogrio

    origen = escape(os.path.abspath(str(ruta)))
    partes = "".join(
        f'<OGRVRTLayer name={quoteattr(c)}><SrcDataSource shared="1">{origen}'
        f"</SrcDataSource><SrcLayer>{escape(c)}</SrcLayer></OGRVRTLayer>"
        for c in capas
    )
    with tempfile.TemporaryDirectory() as tmp:
        vrt = os.path.join(tmp, "unido.vrt")
        with open(vrt, "w", encoding="utf-8") as f:
            f.write(
                f'<OGRVRTDataSource><OGRVRTUnionLayer name="unido">{partes}'
                f"<SourceLayerFieldName>{_CAMPO_CAPA}</SourceLayerFieldName>"
                "<FieldStrategy>Union</FieldStrategy>"
                "</OGRVRTUnionLayer></OGRVRTDataSource>"
            )
        with _traducir_avisos(), _traducir_errores(ruta), _libkml_sin_campo_id():
            # sin `where` GDAL declara 0 entidades en la unión y pyogrio no lee ninguna
            return pyogrio.read_dataframe(vrt, where=f'"{_CAMPO_CAPA}" IS NOT NULL', **kw)


def _contar_gpx(ruta: str | PathLike[str]) -> dict[str, int] | None:
    """Las capas con datos de un GPX y su conteo, en una pasada; None si no se pudo.

    GDAL interpreta el GPX entero en cada apertura, y contar con él pide cuatro:
    en uno de Gaia de 6 MB eran 9 s contra 1 s. Con None cuenta GDAL, que da el
    motivo en español: archivo dañado, o que no es un GPX.
    """
    conteo = dict.fromkeys(_CAPAS_GPX.values(), 0)
    nivel, raiz = 0, None
    try:
        # abierto aquí: si `iterparse` falla con una ruta, no cierra el archivo
        with open(ruta, "rb") as f:
            for evento, e in ET.iterparse(f, events=("start", "end")):
                if evento == "start":
                    nivel += 1
                    if raiz is None:
                        raiz = e
                        if e.tag.rsplit("}", 1)[-1] != "gpx":
                            return None
                    continue
                nivel -= 1
                if nivel == 1:  # hijo directo de <gpx>
                    etiqueta = e.tag.rsplit("}", 1)[-1]
                    if etiqueta in conteo:
                        conteo[etiqueta] += 1
                    raiz.clear()  # no acumula el archivo en memoria
    except (ET.ParseError, LookupError, ValueError, OSError):  # o su codificación
        return None
    return {c: conteo[e] for c, e in _CAPAS_GPX.items() if conteo[e]}


def _capas_con_datos(ruta: str | PathLike[str]) -> dict[str, int]:
    """Capas con geometría que traen entidades, en el orden del archivo: `{nombre: n}`.

    `n` es -1 si el formato no lo sabe sin recorrer el archivo (.osm.pbf). Con
    una sola capa no cuenta nada y la da por buena. De un GPX salen solo
    waypoints, routes y tracks: las otras dos son sus vértices.
    """
    import pyogrio

    _exigir_archivo(ruta, carpeta_ok=True)
    _exigir_vectorial(ruta)
    ext = os.path.splitext(str(ruta))[1].lower()
    if ext == ".gpx" and not _es_remota(ruta):
        conteo_gpx = _contar_gpx(ruta)
        if conteo_gpx is not None:
            return conteo_gpx
    with _traducir_avisos(), _traducir_errores(ruta):
        lista = [(str(n), tipo) for n, tipo in pyogrio.list_layers(ruta)]
    if ext == ".gpx":
        lista = [c for c in lista if not c[0].endswith("_points")]
    capas = [n for n, tipo in lista if tipo is not None]  # None: tabla sin geometría
    if len(capas) <= 1:
        return dict.fromkeys(capas, -1)
    if ext in _EXT_KML and not _es_remota(ruta):
        origen = _leer_kml_unido(ruta, capas, columns=[_CAMPO_CAPA], read_geometry=False)
        conteo = origen[_CAMPO_CAPA].value_counts()
        return {c: int(conteo[c]) for c in capas if c in conteo}
    salida = {}
    for c in capas:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # solo se cuenta; al leer ya avisan
                info = pyogrio.read_info(ruta, layer=c, force_feature_count=ext == ".gpx")
            n = int(info["features"])
        except Exception:
            n = -1  # ilegible: que falle su lector, con el motivo
        if n:
            salida[c] = n
    return salida


def _crs_corto(crs: Any) -> str:
    """'EPSG:32613', o el nombre si no hay codigo: el WKT entero son 700 caracteres."""
    if crs is None:
        return "(ninguno)"
    epsg = crs.to_epsg()
    return f"EPSG:{epsg}" if epsg else f"{crs.name} (sin código EPSG)"


# Lo que pandas lee como vacío, menos `NA` y `None`: en una columna de texto son
# una clave o un nombre, y borrarlos no avisa. En una numérica sí son vacío.
_NULOS = ["", "#N/A", "#NA", "N/A", "n/a", "NaN", "nan", "NULL", "null", "<NA>"]

# `1,234` o `1.234.567`: no se sabe si es decimal o separador de miles
_MILES = r"[+-]?\d{1,3}(?:[.,]\d{3})+"


def _es_clave(t: pd.Series) -> bool:
    """True si algún texto perdería cifras como número: `007`, o 16 cifras o más.

    Un decimal guarda 15 cifras exactas: dos claves de 23 que cambian en la
    última quedaban iguales. Solo enteros: `500000.1234567890123` es un número.
    """
    return bool(t.str.match(r"\s*[+-]?(?:0\d|\d{16,}\s*$)").any())


def _a_numero(s: pd.Series) -> pd.Series:
    """Columna a número, con punto o coma decimal; lo que no se lee queda nulo.

    La coma cuenta como decimal si algún valor de la columna no puede ser de
    miles (`500000,5`). Si todos son ambiguos (`1,234`) quedan nulos: es mejor
    que adivinar una coordenada.
    """
    if pd.api.types.is_numeric_dtype(s):
        return s.where(np.isfinite(s)) if s.dtype.kind == "f" else s  # `inf` no es dato
    t = s.dropna().astype(str).str.strip()
    num = pd.to_numeric(t, errors="coerce").astype(float)
    if t.str.contains(",", regex=False).any():
        num[t.str.fullmatch(_MILES)] = np.nan  # junto a una coma, `500.000` es de miles
        coma = t.str.fullmatch(r"[+-]?\d*,\d+")
        if (coma & ~t.str.fullmatch(_MILES)).any():
            num[coma] = t[coma].str.replace(",", ".", regex=False).astype(float)
    return num.where(np.isfinite(num)).reindex(s.index)


def _leer_csv(ruta: str | PathLike[str], **kw: Any) -> pd.DataFrame:
    """CSV como lo exporta Excel: separador `,`, `;`, tabulador o `|`; UTF-8 o cp1252.

    El separador sale de la cabecera, o de la línea `sep=;` si la trae. Con `;`
    el decimal es la coma, que es lo que escribe Excel en español (`500000,5`);
    con `;` y con tabulador se acepta también el otro si los datos no dejan
    duda. La codificación: UTF-16 si trae su BOM ("Texto Unicode" de Excel),
    UTF-8 (con o sin BOM) y si no cp1252, el "CSV" a secas de Excel en Windows
    (`Peña`, `€`). Una columna con ceros a la izquierda (`007`) queda como
    texto. `kw` pasa a `pd.read_csv`.
    """
    for cod in ("utf-16",) if _es_utf16(ruta) else ("utf-8-sig", "cp1252"):
        try:
            with open(ruta, encoding=cod, newline="") as f:
                cabecera = f.readline()
            declarado = re.fullmatch(r'"?sep=(.)"?[\r\n]*', cabecera, re.IGNORECASE)
            if declarado:
                sep = declarado[1]
            else:
                try:
                    sep = csv.Sniffer().sniff(cabecera, delimiters=",;\t|").delimiter
                except csv.Error:  # una sola columna
                    sep = ","
            leer = {
                "sep": sep,
                "encoding": cod,
                "skiprows": 1 if declarado else 0,
                # sin esto, si las filas traen un campo más que la cabecera pandas
                # toma la primera columna como índice y corre todas las demás
                "index_col": False,
                **kw,
            }
            with warnings.catch_warnings():
                # con index_col=False tira los campos de más y solo avisa
                warnings.simplefilter("error", pd.errors.ParserWarning)
                df = pd.read_csv(ruta, decimal="," if sep == ";" else ".", **leer)
                # segunda lectura: el texto tal cual, que la primera ya perdió
                crudo = pd.read_csv(
                    ruta, dtype=str, keep_default_na=False, na_values=_NULOS, **leer
                )
        except UnicodeError:
            continue
        except pd.errors.EmptyDataError as e:
            raise ValueError(f"'{ruta}' está vacío: no tiene ni encabezado") from e
        except (pd.errors.ParserError, pd.errors.ParserWarning) as e:
            m = re.search(r"Expected (\d+) fields in line (\d+), saw (\d+)", str(e))
            donde = (
                f"la línea {m[2]} trae {m[3]} campos y se esperaban {m[1]}"
                if m
                else "hay filas con más campos que el encabezado, o comillas sin cerrar"
            )
            raise ValueError(
                f"'{ruta}' no se puede leer como tabla: {donde}. Revisa que la primera "
                "línea sea el encabezado y que los textos con el separador dentro "
                "vayan entre comillas"
            ) from e
        for c in df.columns:
            texto = crudo[c].dropna()
            if pd.api.types.is_bool_dtype(df[c]) or texto.empty:
                continue
            if _es_clave(texto):
                df[c] = crudo[c]
            elif not pd.api.types.is_numeric_dtype(df[c]) or df[c].isna().all():
                # Solo `;` y tabulador: con coma, `"1,2"` entre comillas es texto
                num = _a_numero(df[c]) if sep in ";\t" else None
                t = df[c].dropna().astype(str).str.strip()
                partidos = t[t.str.contains("[.,]")]
                claro = not partidos.str.fullmatch(_MILES).all()
                if num is not None and claro and num.notna().sum() == len(t):
                    df[c] = num
                else:
                    df[c] = crudo[c]
        return df
    raise ValueError(
        f"'{ruta}' no es UTF-8 ni cp1252: ábrelo en Excel y guárdalo como "
        "'CSV UTF-8 (delimitado por comas)'"
    )


def _leer_xlsx(ruta: str | PathLike[str], **kw: Any) -> pd.DataFrame:
    """Excel con el error en español si no se puede abrir. `kw` pasa a `pd.read_excel`.

    Un .xlsx dañado o que no es Excel (un CSV renombrado) da en pandas
    "Excel file format cannot be determined" o BadZipFile, en inglés.

    Las celdas de texto con números pasan a número, salvo que la columna sea una
    clave (`_es_clave`), igual que en `_leer_csv`.
    """
    with open(ruta, "rb") as f:
        # un .xlsx es un zip; con contraseña va dentro de un contenedor OLE, el
        # mismo de los .xls, y pandas pide instalar otro lector
        ole = f.read(4) == b"\xd0\xcf\x11\xe0"
    if ole:
        raise ValueError(
            f"'{ruta}' tiene contraseña, o es un .xls con la extensión cambiada: "
            "ábrelo en Excel y guárdalo como .xlsx sin contraseña"
        )
    try:
        df = pd.read_excel(
            ruta, dtype=object, keep_default_na=False, na_values=_NULOS, **kw
        )
    except OSError:
        raise
    except Exception as e:  # dañado, openpyxl da KeyError, ParseError, BadZipFile...
        raise ValueError(
            f"'{ruta}' no es un Excel que se pueda leer (dañado o de otro "
            "formato): ábrelo en Excel y guárdalo de nuevo como .xlsx"
        ) from e
    for c in df.columns:
        df[c] = df[c].infer_objects()
        if df[c].hasnans and pd.api.types.infer_dtype(df[c]) == "boolean":
            df[c] = df[c].astype(float)  # con huecos, 1/0: lo que da pandas sin dtype
            continue
        textos = df[c][df[c].map(lambda v: isinstance(v, str))]
        if textos.empty:
            continue
        if _es_clave(textos):  # `007` texto y 12 número en la misma columna: todo texto
            df[c] = df[c].map(lambda v: v if pd.isna(v) else str(v))
            continue
        sin_na = df[c].mask(df[c].isin(["NA", "None"]))
        num = pd.to_numeric(sin_na, errors="coerce")
        if num.notna().any() and num.notna().sum() == sin_na.notna().sum():
            df[c] = num
    return df


def _clave_orden(s: pd.Series) -> pd.Series:
    """`01`, `2`, `100` se ordenan como números: como texto, 100 va antes que 2.

    Solo si hay ceros a la izquierda, que es lo que los lectores dejan como
    texto (o claves muy largas); un número que el usuario pasó a texto se ordena como texto.
    """
    t = s.dropna()
    if not t.map(lambda v: isinstance(v, str)).all() or t.empty:
        return s
    if not _es_clave(t) or not t.str.fullmatch(r"\d+").all():
        return s
    # rellenar con ceros ordena igual que el número, sin redondear las largas
    return s.str.zfill(int(t.str.len().max()))


def _ordenar(
    df: pd.DataFrame, por: list[str], descendente: bool, quien: str
) -> pd.DataFrame:
    """Orden estable de `ordenar_filas` y `cargar_puntos(orden=)`.

    Estable: en un empate se respeta el orden de entrada, que es el de los
    vértices si luego se unen en línea. Un campo con números y texto da el
    TypeError de pandas en inglés; aquí sale en español y nombra el campo.
    """
    try:
        # `kind` solo aplica con un campo; con varios pandas ya es estable
        return df.sort_values(
            por, ascending=not descendente, kind="stable", key=_clave_orden
        )
    except TypeError:
        mezclados = [
            c
            for c in por
            if df[c].dropna().map(lambda v: isinstance(v, str)).nunique() > 1
        ]
        cols = ", ".join(repr(c) for c in (mezclados or por))
        cual = (
            f"la columna {cols} mezcla"
            if len(mezclados or por) == 1
            else f"las columnas {cols} mezclan"
        )
        raise ValueError(
            f"{quien}: {cual} números y texto, y no se puede ordenar.\n"
            "   Haz: cambiar_tipo(gdf, campo, 'texto') para ordenarlo como texto"
        ) from None


def _leer_tabla(ruta: str | PathLike[str], **kw: Any) -> pd.DataFrame:
    """CSV o .xlsx con el lector de `cargar_puntos`. `kw` pasa al lector de pandas."""
    ext = os.path.splitext(str(ruta))[1].lower()
    if ext == ".xls":
        raise ValueError(
            f"'{ruta}' es .xls (Excel 97-2003), que no se lee: ábrelo en Excel "
            "y guárdalo como .xlsx"
        )
    with _traducir_errores(ruta):  # lo común: el archivo abierto en Excel
        df = _leer_xlsx(ruta, **kw) if ext == ".xlsx" else _leer_csv(ruta, **kw)
    df.columns = [str(c) for c in df.columns]  # un encabezado 2026 de Excel es int
    # pandas ya numera los repetidos, salvo 2026 (número) junto a '2026' (texto)
    repetidos = df.columns[df.columns.duplicated()].unique().tolist()
    if repetidos:
        raise ValueError(
            f"'{ruta}' tiene columnas con el mismo encabezado: {repetidos}. Cámbiale el "
            "nombre a una en el archivo"
        )
    return df


def cargar_puntos(
    ruta: str | PathLike[str],
    x: str = "x",
    y: str = "y",
    epsg: int | None = None,
    orden: str | None = None,
) -> gpd.GeoDataFrame:
    """Carga un CSV o Excel con columnas de coordenadas como capa de puntos.

    Parámetros
    ----------
    x, y : str
        Nombres de las columnas con la coordenada X (este/lon) e Y (norte/lat).
    epsg : int, opcional
        CRS de esas coordenadas (p.ej. 32613 para UTM 13N, 4326 para lon/lat).
        El archivo de texto no lo trae, así que se define aquí. Sin él falla,
        igual que `cargar` y `crear_capa`: una capa sin CRS no se puede
        reproyectar ni medir.
    orden : str, opcional
        Columna de secuencia por la que ordenar las filas antes de armar la
        capa. Si es None se respeta el orden del archivo, y también en los
        empates. Solo importa si luego conviertes los puntos a línea o polígono.

    Devuelve
    --------
    GeoDataFrame de puntos con todas las columnas del archivo como atributos.
    Una fila sin coordenada, o con una que no se puede leer (`s/d`), queda con
    geometría nula y avisa; si no se puede leer ninguna, falla.
    """
    _exigir_archivo(ruta)
    if epsg is None:
        raise ValueError(
            "falta el sistema de coordenadas (CRS): un CSV o Excel no lo trae.\n"
            "   Haz: epsg=32613 para UTM 13N, epsg=4326 para lon/lat"
        )
    _exigir_destino(epsg, "epsg")
    if x == y:
        raise ValueError(
            f"x e y son la misma columna ('{x}'): deben ser "
            "columnas distintas, o los puntos caen en la diagonal"
        )
    df = _leer_tabla(ruta)
    for col in (x, y):
        if col not in df.columns:
            raise ValueError(
                f"el archivo no tiene la columna '{col}'; columnas: {list(df.columns)}"
            )
    if orden is not None:
        if orden not in df.columns:
            raise ValueError(f"el archivo no tiene la columna de orden '{orden}'")
        df = _ordenar(df, [orden], False, "cargar_puntos")
    xs, ys = _a_numero(df[x]), _a_numero(df[y])
    vacias = (df[x].isna() | df[y].isna()).to_numpy()
    ilegibles = (xs.isna() & df[x].notna()) | (ys.isna() & df[y].notna())
    ilegibles = ilegibles.to_numpy()
    if ilegibles.any():
        malos = pd.concat([df[x][xs.isna()], df[y][ys.isna()]]).dropna()
        muestra = ", ".join(repr(str(v)) for v in malos.unique()[:5])
        if (vacias | ilegibles).all():
            arreglo = (
                "La coma puede ser decimal o separar miles y aquí no se distingue: usa "
                "punto decimal y quita los separadores de miles"
                if malos.astype(str).str.contains(",", regex=False).any()
                else "Revisa que sean las columnas de coordenadas, en números"
            )
            raise ValueError(
                f"ninguna fila tiene una coordenada que se pueda leer en '{x}' y '{y}': "
                f"{muestra}. {arreglo}"
            )
    for col, num in ((x, xs), (y, ys)):
        if num.notna().sum() == df[col].notna().sum():
            df[col] = num  # con alguna ilegible se queda el texto, para verla
    if "geometry" in df.columns:
        print(
            "Aviso cargar_puntos: la columna 'geometry' del archivo se pierde: ese "
            "nombre es el de la geometría de la capa. Cámbiale el nombre en el archivo "
            "para conservarla"
        )
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(xs, ys), crs=epsg)
    # una fila sin coordenada saldria como POINT (nan nan): ni nula ni vacia, asi
    # que `limpiar_vacias` y `describir` no la verian. Nula si la ven.
    gdf.loc[vacias | ilegibles, "geometry"] = None
    if ilegibles.any():
        print(
            f"Aviso cargar_puntos: {int(ilegibles.sum())} fila(s) sin coordenada legible "
            f"en '{x}' o '{y}' ({muestra}): quedan con geometría nula. Corrígelas en "
            "el archivo, o quítalas.\n"
            "   Haz: limpiar_vacias(gdf)"
        )
    if (vacias & ~ilegibles).any():
        print(
            f"Aviso cargar_puntos: {int((vacias & ~ilegibles).sum())} fila(s) sin coordenada en "
            f"'{x}' o '{y}': quedan con geometría nula.\n"
            "   Haz: limpiar_vacias(gdf) para quitarlas"
        )
    _avisar_unidades(gdf, f"cargar_puntos: '{ruta}'")
    if _mostrar():
        print(f"cargar_puntos: '{ruta}' {len(gdf)} puntos | CRS: {_crs_corto(gdf.crs)}")
    if len(gdf) == 0:
        print(f"Aviso cargar_puntos: '{ruta}' no tiene filas")
    return gdf


def _avisar_medida_obsoleta(gdf: gpd.GeoDataFrame, quien: str) -> None:
    """Avisa si una columna de área o de longitud ya no cuadra con la geometría.

    El área guardada como columna es una instantánea, y **cualquier** operación
    posterior que toque la geometría la deja obsoleta. La regla no es "calcúlala
    después de recortar y reproyectar": es "calcúlala después del ÚLTIMO paso que
    mueve la geometría", y esos son más de los que se enumeran solos:

        recortar, reproyectar, disolver, simplificar, reparar_geometrias,
        cerrar_microhuecos, zona_de_influencia, subdividir_por_area, eliminar_menores,
        borrar y resolver_por_prioridad

    Las dos últimas son las que muerden de verdad, porque van al FINAL de la
    cadena de pendientes, después del recorte: `resolver_por_prioridad` recorta
    cada capa contra la unión de las anteriores, así que las clases que ceden
    quedan con menos geometría y el mismo `SUP`: calcular el área justo detrás
    del clip parece correcto y no lo es.

    Compara contra la medida viva en cada unidad en que se pudo guardar
    (`_UNIDADES_AREA` / `_UNIDADES_LONGITUD`), porque no sabemos en cuál se
    guardó, y solo avisa si no cuadra con ninguna. En geográficas mide sobre el
    elipsoide: una capa de ESRI en 4326 trae `Shape_Area = 0` igual, y el
    `SUPERFICIE` calculado en UTM queda dentro de la tolerancia (0.08 % en
    Cuyutlán, 20.5° N).

    Cubre las dos medidas, y la de LONGITUD no es simetría de API: en la rama
    hidrológica es la medida que SE CITA: la densidad de drenaje es km de cauce entre km² de
    cuenca, y `calcular_longitud` seguido de `recortar` la deja obsoleta.

    `.length` sirve para las dos geometrías y las dos son legítimas: en líneas
    es la longitud, en polígonos el perímetro. Por eso la de longitud no filtra
    por tipo y la de área sí.
    """
    if gdf.crs is None:
        return
    tipos = set(gdf.geom_type.dropna())
    poligonal = bool(tipos & {"Polygon", "MultiPolygon"})
    # Una capa de PUNTOS no tiene largo: ahi `LONGITUD` es la coordenada
    # geografica (el CSV de campo con LATITUD/LONGITUD), no una medida, y
    # compararla contra un largo de 0 daría aviso falso en cada `guardar`.
    # ponytail: una capa de lineas con la coordenada en `LONGITUD` sigue dando
    # aviso falso; separarlo pediria mirar el rango de valores.
    medidas = (
        []
        if tipos <= {"Point", "MultiPoint"}
        else [(_longitud_m, _COLS_LONGITUD, _UNIDADES_LONGITUD, "la longitud")]
    )
    if poligonal:
        medidas.insert(0, (_area_m2, _COLS_AREA, _UNIDADES_AREA, "el área"))

    for medir, columnas, unidades, que in medidas:
        viva = None
        for col in gdf.columns:
            if str(col).upper() not in columnas:
                continue
            guardada = pd.to_numeric(gdf[col], errors="coerce")
            if guardada.isna().all():
                continue
            # en m² / m; solo si hay columna que comparar: la geodésica recorre
            # fila a fila y una capa estatal sin columna de área no la paga
            if viva is None:
                viva = medir(gdf)
            # solo las filas con dato: NaN compara False y haría fallar .all()
            ok = guardada.notna()
            cuadra = any(
                ((guardada - viva / f).abs() <= (viva / f).abs() * 1e-3 + _TOL_REDONDEO)[
                    ok
                ].all()
                for f in unidades.values()
            )
            if not cuadra:
                # el mensaje NO nombra un culpable: esta función no sabe cuál de
                # los pasos movió la geometría, y nombrar solo el recorte mandaría
                # a revisar justo el paso inocente. Nombra solo los sospechosos que
                # van DESPUÉS del recorte, que son los que no se buscan solos; la
                # lista completa está en el docstring.
                print(
                    f"Aviso {quien}: la columna '{col}' no cuadra con la geometría "
                    "actual: algún paso la movió después de calcularla.\n"
                    f"   Haz: recalcula {que} como ÚLTIMO paso; ojo con borrar y "
                    "resolver_por_prioridad, que recortan al final de la cadena."
                )


_LARGO_CAMPO_SHP = 10


def comprobar_nombres_shp(gdf: gpd.GeoDataFrame) -> dict[str, str]:
    """Columnas que NO sobreviven a un .shp, con el motivo. Vacío = todas pasan.

    El formato shapefile corta los nombres de campo a 10 caracteres, así que dos
    columnas pueden acabar siendo la misma y GDAL desempata inventando un
    sufijo: `superficie_ha` sale como `superfic_1` si `SUPERFICIE` ya ocupaba el
    nombre corto. El dato se escribe bien; lo que se pierde es el NOMBRE, y
    quien luego cargue la capa buscando el suyo no lo encuentra.

    **Es un aviso ANTICIPADO, no un renombrador, y la diferencia es deliberada.**
    GDAL ya resuelve la colisión y `guardar` ya la traduce con los dos nombres,
    así que reimplementar el desempate sería escalón 3 al revés:
    rehacer lo que la plataforma hace. Lo que ninguno de los dos da es saberlo
    ANTES: el aviso de `guardar` llega con el archivo ya escrito, y detrás de
    una corrida de diecisiete minutos eso es volver a empezar.

    **Y renombrar automáticamente sería resolver el problema equivocado.** El
    arreglo bueno es que el llamante elija un nombre corto CON SENTIDO (`SUP`):
    un `superfic_1` nuestro no vale más que el de GDAL. Un nombre de campo
    es una decisión de quien escribe la capa, como la UMM o el umbral.

    Detecta las dos causas por separado, porque se arreglan distinto: la
    primera pide acortar, la segunda pide DESAMBIGUAR. La comparación es
    insensible a mayúsculas: `SUPERFICIE` y `superficie_ha` colisionan. La
    tercera son caracteres que ArcGIS no admite (`SUP (ha)`, `1clave`):
    `guardar` los pasa a letras, dígitos y `_`, y aquí se ve antes cómo.

    Solo mira nombres. Que el .shp además no guarde fechas ni columnas de más de
    254 caracteres es otro asunto y no se cuela aquí.
    """
    columnas = [c for c in gdf.columns if c != gdf.geometry.name]
    cortos: dict[str, list[str]] = {}
    for col in columnas:
        cortos.setdefault(col[:_LARGO_CAMPO_SHP].lower(), []).append(col)

    problemas: dict[str, str] = {}
    for corto, cols in cortos.items():
        if len(cols) > 1:
            for col in cols:
                otras = ", ".join(f"'{c}'" for c in cols if c != col)
                problemas[col] = f"choca con {otras} en '{corto}' (10 caracteres)"
        elif len(cols[0]) > _LARGO_CAMPO_SHP:
            problemas[cols[0]] = (
                f"{len(cols[0])} caracteres: se corta a '{cols[0][:_LARGO_CAMPO_SHP]}'"
            )
    for col in columnas:
        if col not in problemas and _nombre_campo(col) != col:
            problemas[col] = (
                f"ArcGIS no admite el nombre: se guarda como '{_nombre_campo(col)}'"
            )

    if _mostrar() and problemas:
        print(
            f"comprobar_nombres_shp: {len(problemas)} columna(s) no sobreviven a un .shp"
        )
        for col, motivo in problemas.items():
            print(f"   '{col}': {motivo}")
    return problemas


def _leer_dbf(ruta: str) -> tuple[bytes, list[tuple[str, str, int, int]], bytes]:
    """(cabecera de 32 bytes, [(nombre, tipo, ancho, decimales)], registros).

    El .dbf es fijo desde dBase III: 32 bytes de cabecera, un descriptor de 32
    por campo (nombre en 0-10, tipo en 11, ancho en 16, decimales en 17)
    cerrado por 0x0D, y luego un registro de ancho fijo por entidad, cada uno
    con un byte de borrado delante. Leerlo a mano evita depender de fiona.
    """
    with open(ruta, "rb") as f:
        datos = f.read()
    largo_cab = int.from_bytes(datos[8:10], "little")
    campos = []
    for i in range(32, largo_cab - 1, 32):
        d = datos[i : i + 32]
        if d[0] == 0x0D:
            break
        crudo = d[:11].split(b"\0")[0]
        # GDAL escribe UTF-8; latin-1 solo para un .dbf viejo de otro programa.
        # Con latin-1 a secas, 'AÑO' no casaba con la columna y salia sin ancho
        try:
            nombre = crudo.decode("utf-8")
        except UnicodeDecodeError:
            nombre = crudo.decode("latin-1")
        campos.append((nombre, chr(d[11]), d[16], d[17]))
    return datos[:largo_cab], campos, datos[largo_cab:]


def _anchos_dbf(ruta: str) -> dict[str, tuple[str, int, int]]:
    """{campo: (tipo, ancho, decimales)} tal como quedaron escritos en el .dbf."""
    return {n: (t, a, d) for n, t, a, d in _leer_dbf(ruta)[1]}


def _fijar_anchos_dbf(ruta: str, anchos: dict[int, tuple[int, int]]) -> None:
    """Reescribe el .dbf con `{posicion_del_campo: (ancho, decimales)}`.

    pyogrio no deja fijar el ancho (y los decimales los deja como TODO en su
    código), así que el .dbf se escribe con los de GDAL y aquí se reescribe
    registro a registro. Valida TODO antes de escribir: un texto que no cabe
    se cortaría y un número que no cabe saldría como asteriscos.
    """
    cabecera, campos, cuerpo = _leer_dbf(ruta)
    n = int.from_bytes(cabecera[4:8], "little")
    largo_reg = int.from_bytes(cabecera[10:12], "little")
    inicios, pos = [], 1  # el byte 0 de cada registro es la marca de borrado
    for _, _, ancho, _ in campos:
        inicios.append(pos)
        pos += ancho

    nuevos = {i: (campos[i][2], campos[i][3]) for i in range(len(campos))}
    nuevos.update(anchos)
    columnas: list[list[bytes]] = []
    errores, redondeados = [], 0
    for i, (nombre, tipo, ancho, _) in enumerate(campos):
        crudos = [
            cuerpo[r * largo_reg + inicios[i] : r * largo_reg + inicios[i] + ancho]
            for r in range(n)
        ]
        a, d = nuevos[i]
        if i not in anchos:
            columnas.append(crudos)
            continue
        salida, largos = [], []
        for c in crudos:
            if tipo == "C":
                v = c.rstrip(b" ")
                if len(v) > a:  # en BYTES: una letra con acento ocupa 2 en UTF-8
                    largos.append((len(v), v.decode("utf-8", "replace")))
                salida.append(v.ljust(a))
                continue
            v = c.strip()
            if not v or v.startswith(b"*"):  # nulo numerico
                salida.append(b" " * a)
                continue
            if d == 0 and v.lstrip(b"-").isdigit():
                # entero: tal cual. Por float, un ID mayor que 2**53 cambia de valor
                texto = v.decode("ascii")
            else:
                x = float(v)
                texto = f"{x:.{d}f}"
                redondeados += float(texto) != x
            if len(texto) > a:
                largos.append((len(texto), texto))
            salida.append(texto.rjust(a).encode("ascii"))
        if largos:
            errores.append(
                f"  '{nombre}': ancho {a} y hacen falta {max(n for n, _ in largos)}, "
                f"p. ej. {[v for _, v in largos[:3]]}"
            )
        columnas.append(salida)
    if errores:
        raise ValueError(
            "hay valores que no caben en el ancho pedido; se cortarían o "
            "saldrían como asteriscos. El ancho de texto cuenta BYTES: una "
            "letra con acento o una enie ocupa 2.\n" + "\n".join(errores)
        )
    if redondeados:
        print(
            f"Aviso guardar: {redondeados} valor(es) redondeados a los decimales pedidos "
            "en `anchos`"
        )

    cab = bytearray(cabecera)
    cab[10:12] = (1 + sum(a for a, _ in nuevos.values())).to_bytes(2, "little")
    for i, (a, d) in nuevos.items():
        cab[32 + 32 * i + 16] = a
        cab[32 + 32 * i + 17] = d
    registros = b"".join(
        cuerpo[r * largo_reg : r * largo_reg + 1] + b"".join(col[r] for col in columnas)
        for r in range(n)
    )
    with open(ruta, "wb") as f:
        f.write(bytes(cab) + registros + b"\x1a")


def _validar_anchos(
    gdf: gpd.GeoDataFrame, anchos: dict[str, Any], ext: str
) -> dict[int, tuple[int, int]]:
    """`{campo: 50 | (12, 4)}` -> `{posicion_en_el_dbf: (ancho, decimales)}`."""
    if ext != ".shp":
        raise ValueError(
            f"`anchos` solo aplica a .shp, no a '{ext}': los demás formatos no "
            "guardan un ancho fijo por campo"
        )
    atributos = [c for c in gdf.columns if c != gdf.geometry.name]
    faltan = [c for c in anchos if c not in atributos]
    if faltan:
        raise ValueError(
            f"`anchos` nombra columnas que la capa no tiene: {faltan}; "
            f"columnas: {atributos}"
        )
    salida = {}
    for campo, valor in anchos.items():
        a, d = (valor, 0) if isinstance(valor, int) else tuple(valor)
        if not 1 <= a <= 254 or d < 0 or (d and d > a - 2):
            raise ValueError(
                f"`anchos['{campo}'] = {valor}` no vale: el ancho va de 1 a 254 "
                "y los decimales caben dentro con el punto (12, 4 -> 1234567.1234)"
            )
        tipo = gdf[campo].dtype
        if pd.api.types.is_datetime64_any_dtype(tipo) or pd.api.types.is_bool_dtype(tipo):
            raise ValueError(f"'{campo}' es fecha o lógico: su ancho es fijo en un .shp")
        if d and not pd.api.types.is_numeric_dtype(tipo):
            raise ValueError(f"'{campo}' es texto: lleva solo ancho, sin decimales")
        salida[atributos.index(campo)] = (a, d)
    return salida


def guardar(
    gdf: gpd.GeoDataFrame,
    ruta: str | PathLike[str],
    gpx_como: str | None = None,
    anchos: dict[str, Any] | None = None,
    decimales: int | None = None,
    z: str | None = None,
) -> str | PathLike[str]:
    """Guarda un GeoDataFrame en disco.

    El formato se deduce de la extensión de `ruta`. Para .gpx/.kml/.kmz/.geojson
    reproyecta automáticamente a EPSG:4326 (esos formatos solo aceptan
    lon/lat; GeoJSON desde el RFC 7946) y usa el driver adecuado. Así, convertir es cargar + guardar:

        geo.guardar(geo.cargar("predio.shp"), "predio.kmz")          # SHP -> KMZ
        geo.guardar(geo.cargar("ruta.shp"), "ruta.gpx")              # SHP -> GPX
        geo.guardar(geo.cargar("nueva.gpx", capa="tracks"), "x.shp") # GPX -> SHP

    En .csv/.xlsx escribe la tabla de atributos con `exportar_tabla`. Si la
    capa es de puntos añade sus coordenadas (`calcular_coordenadas`: X/Y o
    LAT/LON), un multipunto en una fila por punto. De líneas o polígonos solo
    van los atributos, con aviso.

    Parámetros
    ----------
    gpx_como : None | "track" | "route"
        Normalmente no se pasa: el tipo GPX lo decide la geometría. Puntos ->
        waypoints, líneas -> track, polígonos -> su contorno como track. Una
        capa mixta va entera al mismo archivo.
        "route" escribe las líneas como rutas; úsalo solo si se piden rutas.
        Pasarlo con una capa sin líneas no hace nada y avisa.
    anchos : dict, solo .shp
        Ancho fijo por campo: `{"CLASE": 50}` para texto o entero,
        `{"SUP": (12, 4)}` para decimal (ancho total con el punto, y
        decimales). Sin él, texto 80 y entero 18 (GDAL), y cada decimal
        ancho 19 con los decimales que traen sus datos (2 tras
        `calcular_superficie`). Los campos que no se nombran quedan así. **Falla si un valor no cabe**, en
        vez de cortar el texto o escribir asteriscos, y avisa si los decimales
        pedidos redondean algún valor. Comprueba el resultado con
        `listar_campos("capa.shp")`.

            geo.guardar(capa, "PENDIENTES.shp", anchos={"PENDIENTES": 10, "SUP": (12, 4)})

    decimales : int, solo .gpx/.kml/.kmz/.geojson
        Decimales de grado de las coordenadas. Sin él, 6 (unos 10 cm): GDAL
        escribiría 15, nanómetros que nadie midió, un archivo 50 % más pesado
        y GPS que los recortan. Más de 9 avisa. Con otro formato falla: no se
        redondea en silencio una capa proyectada. Se redondea DESPUÉS de pasar
        a 4326 y solo la coordenada (no `set_precision`, que ajusta a rejilla
        y puede colapsar un polígono chico); los vértices no cambian.
    z : str, solo .dxf
        Columna numérica que se escribe como elevación (Z) de cada entidad:
        `guardar(curvas, "curvas.dxf", z="cota")`. Sin columna `Layer`, además
        pone cada valor en su capa de CAD (`cota_2350`). Sustituye la Z que
        traiga la geometría. Falla con un valor vacío o no numérico.

    Antes de escribir, avisa si una columna de área (SUP, superficie_ha...) ya
    no cuadra con la geometría: pista de que se calculó antes de recortar o
    reproyectar y quedó obsoleta.
    """
    if not isinstance(gdf, gpd.GeoDataFrame):
        raise ValueError(
            f"el primero es la capa y llegó {type(gdf).__name__}; va guardar(capa, ruta)"
        )
    ext = _exigir_salida(ruta, _EXT_VECTOR | _EXT_TABLA | set(_DRIVERS_GEO), "capa")
    if decimales is not None and ext not in _DRIVERS_GEO:
        raise ValueError(
            f"guardar: decimales= solo aplica a {sorted(_DRIVERS_GEO)} (lon/lat); "
            f"'{ext}' guarda la coordenada completa"
        )
    if z is not None and ext != ".dxf":
        raise ValueError(
            f"guardar: z= solo aplica a .dxf; '{ext}' ya guarda '{z}' como atributo"
        )
    if not all(isinstance(c, str) for c in gdf.columns):
        gdf = gdf.rename(columns=str)  # un campo 2026 (int) tumba a pyogrio
    if ext in _EXT_TABLA:
        if anchos:
            _validar_anchos(gdf, anchos, ext)  # falla: solo .shp
        return _guardar_tabla(gdf, ruta)
    if len(gdf) == 0:
        print(f"Aviso guardar: capa vacía en '{ruta}'")
    _avisar_medida_obsoleta(gdf, "guardar")
    # geom_type y no `geometry.notna()`: geopandas avisa en inglés si hay vacías
    de_origen = (gdf.geom_type.notna() & ~gdf.geometry.is_valid).to_numpy()
    if ext not in _DRIVERS_GEO:  # los otros se revisan ya en grados y redondeados
        _avisar_defectuosas(gdf, de_origen, de_origen)
    carpeta = os.path.dirname(os.path.abspath(ruta))
    os.makedirs(carpeta, exist_ok=True)

    pedidos = anchos
    if ext == ".shp":
        _exigir_una_familia(gdf, ruta)
        con_z = gdf.geometry[gdf.geom_type.notna() & ~gdf.geometry.is_empty].has_z
        if con_z.any() and not con_z.all():
            print(
                f"Aviso guardar: {int((~con_z).sum())} de {len(con_z)} entidades no traen "
                "elevación y un .shp las guarda con 0; guarda en .gpkg para distinguirlas"
            )
        _avisar_texto_largo(gdf)
        anchos = {**_decimales_dbf(gdf), **(anchos or {})}  # lo pedido manda
    if ext == ".shp" or anchos:
        posiciones = _validar_anchos(gdf, anchos or {}, ext)
        gdf = _sanear_campos(gdf)  # después: `anchos` usa los nombres de antes
        # aparte también si un valor no cabe: la ruta no queda con los anchos
        # por defecto
        with _escribir_aparte(ruta) as tmp:
            with _traducir_avisos():
                gdf.to_file(tmp)
            if posiciones:
                _fijar_anchos_dbf(os.path.splitext(tmp)[0] + ".dbf", posiciones)
        if _mostrar():
            extra = f", anchos {pedidos}" if pedidos else ""
            print(f"guardar: '{ruta}' {len(gdf)} entidades{extra}")
        return ruta

    if ext in _DRIVERS_GEO:
        gdf = _redondear_grados(_a_geografico(gdf, ext), decimales)
        opciones = {}
        estricto = True
        if ext == ".gpx":
            gdf = _partir_colecciones(gdf)
            # sin coordenada GDAL truena (punto nulo), escribe lat="nan" (punto
            # vacío) o un <trk> vacío (línea nula); mismo criterio que limpiar_vacias
            vacias = gdf.geometry.isna() | gdf.geometry.is_empty
            if vacias.any():
                print(
                    f"Aviso guardar: {int(vacias.sum())} entidad(es) sin coordenada; "
                    "GPX no las admite y se descartan"
                )
                gdf = gdf[~vacias]
            if len(gdf) == 0:
                raise ValueError(
                    f"'{ruta}': no queda ninguna entidad con coordenada y GPX no "
                    "guarda una capa vacía; guarda en .gpkg"
                )
            # GPX reserva 'fid'; un SHP sin atributos trae esa columna y revienta.
            gdf = gdf.drop(columns=[c for c in gdf.columns if c.lower() == "fid"])
            gdf = _poligono_a_borde(gdf)
            gdf = _multipunto_a_puntos(
                gdf,
                "guardar: GPX no admite multipuntos; se exporta un waypoint por punto",
            )
            hay_lineas = gdf.geom_type.isin(["LineString", "MultiLineString"]).any()
            if gpx_como is not None and not hay_lineas:
                print(
                    "Aviso guardar: gpx_como no aplica: la capa no tiene líneas "
                    "(los puntos van a waypoints)"
                )
            if gpx_como in (None, "track"):
                gdf = _lineas_a_track(gdf)
            else:
                gdf = _multilineas_a_rutas(gdf)
            _escribir_gpx(_con_nombre(gdf, ruta), ruta, gpx_como)
        elif ext in (".kml", ".kmz"):
            estricto = _revisar_kml(gdf, de_origen)
            gdf = _enteros_a_int32(_con_nombre(gdf, ruta))  # LIBKML: `name` -> <name>
            # Document > Folder > Placemark, como Google Earth y ArcGIS; sin
            # FOLDER, LIBKML anida un Document por capa dentro de otro
            base = os.path.splitext(os.path.basename(str(ruta)))[0]
            opciones = {"FOLDER": "YES", "NAME": base}
        else:
            malas = (gdf.geom_type.notna() & ~gdf.geometry.is_valid).to_numpy()
            _avisar_defectuosas(gdf, malas, de_origen)
            # RFC 7946: sin miembro `crs` (siempre 4326) y anillos antihorarios.
            # 15 cifras: con 17 (GDAL) 59.0160510337 sale 59.016051033700002
            opciones = {"RFC7946": "YES", "SIGNIFICANT_FIGURES": 15}
        with _libkml_sin_campo_id(estricto):
            if ext == ".kmz":
                _escribir_kmz(gdf, ruta, opciones)
            elif ext != ".gpx":
                with _traducir_avisos(), _escribir_aparte(ruta) as tmp:
                    gdf.to_file(tmp, driver=_DRIVERS_GEO[ext], **opciones)
    else:
        if ext == ".dxf":
            gdf = _a_esquema_dxf(gdf if z is None else _con_z(gdf, z))
        with _traducir_avisos(), _escribir_aparte(ruta) as tmp:
            gdf.to_file(tmp)

    if _mostrar():
        print(f"guardar: '{ruta}' {len(gdf)} entidades")
    return ruta


def _exigir_una_familia(gdf: gpd.GeoDataFrame, ruta: str | PathLike[str]) -> None:
    """Falla si la capa mezcla puntos, líneas o polígonos: un .shp guarda un solo tipo.

    GDAL toma el tipo de la primera entidad. Si es una línea, escribe los
    polígonos que siguen como su contorno, sin error ni aviso.
    """
    familias = _familias(gdf).replace("LinearRing", "LineString").value_counts()
    if len(familias) > 1 or "GeometryCollection" in familias:
        mayor = familias.index[0]
        pista = (
            "separar_multipartes(gdf) parte las colecciones"
            if "GeometryCollection" in familias
            else f"gdf[gdf.geom_type.isin({[mayor, 'Multi' + mayor]})]"
        )
        raise ValueError(
            f"'{ruta}' admite un solo tipo de geometría y la capa los mezcla "
            f"{sorted(familias.index)}: separa cada tipo en su archivo o guarda en .gpkg.\n"
            f"   Haz: convertir_todo(entrada, salida), o {pista}"
        )


def _guardar_tabla(
    gdf: gpd.GeoDataFrame, ruta: str | PathLike[str]
) -> str | PathLike[str]:
    """Capa a .csv o .xlsx: los puntos llevan sus coordenadas, el resto solo atributos.

    Una fila lleva una sola coordenada, así que un multipunto sale en una fila
    por punto. Las filas sin geometría no cuentan para decidir si son puntos
    (`cargar_puntos` las deja nulas) y salen con la coordenada vacía. Si algún
    punto trae elevación, va en la columna `Z`.
    """
    tipos = set(gdf.geom_type.dropna())
    if tipos and tipos <= {"Point", "MultiPoint"}:
        if "MultiPoint" in tipos:
            # `explode` (separar_multipartes) tira las filas sin geometría: se
            # parten solo las otras y el índice devuelve cada fila a su sitio
            # un multipunto vacío tampoco tiene coordenada: nulo, como las demás
            gdf = gdf.copy()
            gdf.loc[gdf.geometry.is_empty, gdf.geometry.name] = None
            con = gdf.geometry.notna()
            gdf = pd.concat([gdf[con].explode(index_parts=False), gdf[~con]])
            gdf = gdf.sort_index(kind="stable").reset_index(drop=True)
        gdf = calcular_coordenadas(gdf)
        if gdf.has_z.any():
            z = gdf.geometry.z.round(2)
            if "Z" in gdf.columns and not (
                _a_numero(gdf["Z"]).astype(float).round(2).equals(z)
            ):
                print(
                    "Aviso guardar: la columna 'Z' se reemplaza por la elevación de "
                    "los puntos, que no coincide.\n"
                    "   Haz: renombrar_campos(gdf, {'Z': 'Z_ORIGEN'}) antes, para conservarla"
                )
            gdf["Z"] = z
    elif tipos:
        print(
            f"Aviso guardar: la tabla lleva solo los atributos; la forma de "
            f"{sorted(tipos)} no se guarda.\n"
            "   Haz: entidad_a_punto(gdf) o vertices_a_puntos(gdf) para tener coordenadas"
        )
    return exportar_tabla(gdf, ruta)


# Esquema GPX 1.1 que GDAL escribe sin <extensions>: lo que lee cualquier GPS.
_CAMPOS_GPX = {
    "wpt": ("name", "cmt", "desc", "src", "sym", "type", "ele", "time"),
    "trk": ("name", "cmt", "desc", "src", "type", "number"),
}
_NS_GPX = "http://www.topografix.com/GPX/1/1"
# Nombres que traen cargar_waypoints (ELEVATION) y un KML (description).
_ALIAS_GPX = {"elevation": "ele", "description": "desc"}


def _a_esquema_gpx(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Deja solo los campos del esquema GPX 1.1, con el nombre que GDAL pide.

    Sin GPX_USE_EXTENSIONS el GPX sale como el de un GPS o Global Mapper:
    `NAME` -> <name>, `ELEVATION` -> <ele>. El resto se descarta con aviso:
    en <extensions><ogr:...> solo GDAL lo leía; BaseCamp y el GPS lo ignoran.
    """
    tipo = "wpt" if gdf.geom_type.eq("Point").all() else "trk"
    nuevos: dict[Any, str] = {}
    fuera = []
    for col in gdf.columns:
        if col == gdf.geometry.name:
            continue
        destino = _ALIAS_GPX.get(str(col).lower(), str(col).lower())
        if destino in _CAMPOS_GPX[tipo] and destino not in nuevos.values():
            nuevos[col] = destino
        else:
            fuera.append(col)
    if fuera:
        print(
            f"Aviso guardar: GPX solo guarda {', '.join(_CAMPOS_GPX[tipo])}; "
            f"se descartan {fuera}.\n"
            "   Haz: guarda en .gpkg o .kml si esos campos importan"
        )
    salida = gdf.drop(columns=fuera).rename(columns=nuevos)
    # GDAL no pasa la Z de un waypoint a <ele>; la de un track sí
    if tipo == "wpt" and "ele" not in salida.columns and gdf.has_z.any():
        salida["ele"] = gdf.geometry.z
    return salida


# Motivos de shapely.is_valid_reason (GEOS, en inglés) en español.
_MOTIVOS_ES = {
    "Self-intersection": "se cruza",
    "Ring Self-intersection": "el anillo se toca a sí mismo",
    "Hole lies outside shell": "tiene un hueco fuera del contorno",
    "Nested holes": "tiene un hueco dentro de otro",
    "Interior is disconnected": "los huecos parten el interior",
    "Nested shells": "tiene una parte dentro de otra",
    "Duplicate Rings": "repite un anillo",
    "Too few points in geometry component": "tiene una parte con menos de 3 vértices",
    "Invalid Coordinate": "tiene una coordenada no válida",
    "Ring is not closed": "un anillo no cierra",
}


def _motivo_invalido(geom: BaseGeometry) -> str:
    """Por qué `geom` no es válida, en español: 'se cruza en (-104.96872, 20.39010)'."""
    texto = shapely.is_valid_reason(geom)
    if geom.geom_type in ("LineString", "MultiLineString"):  # su único defecto posible
        x, y = shapely.get_coordinates(geom)[0]
        return f"una línea con todos sus puntos en el mismo lugar, ({x:.5f}, {y:.5f})"
    m = re.match(r"(.+?)\[([^\s\]]+) ([^\s\]]+)", texto)
    if not m:
        return _MOTIVOS_ES.get(texto, texto)
    x, y = float(m.group(2)), float(m.group(3))
    d = 5 if abs(x) <= 360 else 2  # grados (~1 m) o metros
    return f"{_MOTIVOS_ES.get(m.group(1), m.group(1))} en ({x:.{d}f}, {y:.{d}f})"


def _avisar_defectuosas(
    gdf: gpd.GeoDataFrame, malas: np.ndarray, de_origen: np.ndarray
) -> None:
    """Avisa de las geometrías inválidas que se van a escribir, que no se reparan.

    Repararlas podría cambiar una superficie sin que nadie lo decida. `de_origen`
    marca las que ya eran inválidas al llegar a `guardar`. Las demás las causó
    redondear, que puede cruzar una tira estrecha.
    """
    for cuales, causa in (
        (
            malas & de_origen,
            "vienen defectuosas de origen: ya estaban así en los datos de entrada, no es por la conversión",
        ),
        (malas & ~de_origen, "quedaron defectuosas al pasar a grados y redondear"),
    ):
        if cuales.any():
            k = int(np.flatnonzero(cuales)[0])
            print(
                f"Aviso guardar: {int(cuales.sum())} de {len(gdf)} geometrías {causa}; se "
                f"guardan sin corregir (la primera es la entidad {gdf.index[k]}: "
                f"{_motivo_invalido(gdf.geometry.iloc[k])}). Otro programa puede dibujarlas mal "
                "o dar otra superficie.\n"
                "   Haz: reparar_geometrias(gdf) antes de guardar"
                + ("" if de_origen[k] else ", o decimales=9")
            )


def _revisar_kml(gdf: gpd.GeoDataFrame, de_origen: np.ndarray) -> bool:
    """True si LIBKML puede escribir `gdf` en modo estricto. Avisa de las defectuosas.

    El modo estricto rechaza el archivo entero por un polígono inválido, y lo que
    exporta Gaia los trae. Sin él se escriben tal cual, como en los demás formatos.
    Las líneas inválidas las escribe también el estricto. `de_origen`: ver
    `_avisar_defectuosas`.
    """
    # el estricto también cuida esto, así que aquí se revisa siempre. Hasta 540
    # GDAL da la vuelta a la longitud
    xy = gdf.geometry.get_coordinates().to_numpy()
    fuera = ~((np.abs(xy[:, 0]) <= 540) & (np.abs(xy[:, 1]) <= 90 + 1e-8))
    if fuera.any():
        x, y = xy[fuera][0]
        raise ValueError(
            f"guardar: hay {int(fuera.sum())} vértice(s) fuera del rango de longitud y "
            f"latitud (el primero, {x:.6g}, {y:.6g}): la capa tiene mal asignado el CRS"
        )
    malas = (gdf.geom_type.notna() & ~gdf.geometry.is_valid).to_numpy()
    _avisar_defectuosas(gdf, malas, de_origen)
    return not malas[
        gdf.geom_type.isin(["Polygon", "MultiPolygon", "GeometryCollection"])
    ].any()


def _decimales_dbf(gdf: gpd.GeoDataFrame) -> dict[str, tuple[int, int]]:
    """`{campo: (ancho, decimales)}` para cada columna decimal, según sus datos.

    GDAL pone 24.15 a todo decimal y ArcGIS muestra 59.06 como
    59.060000000000002. Aquí lleva los decimales que traen los datos, mínimo
    2 (los de `calcular_superficie`; con `decimales=4`, 4), y ancho 19, el
    Double de ArcGIS, o más si un valor no cabe. Nunca redondea: usa la
    cifra más corta que da el mismo número. Para 0 decimales:
    `cambiar_tipo(capa, campo, "entero")`.

    ponytail: con columnas decimales el .dbf se reescribe registro a registro
    en Python; en capas de cientos de miles de filas tarda segundos.
    """
    salida = {}
    for col in gdf.columns:
        if col == gdf.geometry.name or not pd.api.types.is_float_dtype(gdf[col]):
            continue
        valores = gdf[col].dropna().astype(float)
        if valores.empty or not np.isfinite(valores).all():
            continue  # vacía o con inf: se queda como la escribe GDAL
        textos = [repr(v) for v in valores]
        # mínimo 2, el default de calcular_superficie: 1 ha sale 1.00, no 1
        d = min(
            15,
            max(
                2, *(15 if "e" in t else len(t.split(".")[1].rstrip("0")) for t in textos)
            ),
        )
        a = max(19, max(len(f"{v:.{d}f}") for v in valores))
        if a <= 254:
            salida[col] = (a, d)
    return salida


def _enteros_a_int32(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Enteros de 64 bits que caben en 32, a 32: KML solo tiene `int` de 32.

    Sin esto LIBKML declara un OBJECTID de pandas (int64) como `string`.
    """
    gdf = gdf.copy()
    for col in gdf.columns:
        s = gdf[col]
        if col == gdf.geometry.name or not pd.api.types.is_integer_dtype(s):
            continue
        if s.dropna().between(-(2**31), 2**31 - 1).all():
            gdf[col] = s.astype("Int32" if s.isna().any() else "int32")
    return gdf


_CAMPO_ID_LIBKML = "__geophis_sin_id__"

# Columnas de presentación que LIBKML añade a todo KML, y los valores que
# equivalen a no traerlas: el default de la norma KML 2.2 o "no indicado"
# (-1 en tessellate, extrude y visibility). Con solo estos valores, guardar
# de nuevo en KML da el mismo dibujo en Google Earth.
_DEFAULTS_KML = {
    "timestamp": (),
    "begin": (),
    "end": (),
    "altitudeMode": ("clampToGround",),
    "tessellate": (-1, 0),
    "extrude": (-1, 0),
    "visibility": (-1, 1),
    "drawOrder": (0,),
    "icon": ("",),
    "snippet": ("",),
}

# Fila de la tabla que ArcGIS mete en <description>: <td>CAMPO</td><td>valor</td>
_FILA_ARCGIS = re.compile(r"<tr[^>]*>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*</tr>")


def _limpiar_kml(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Quita las columnas de presentación sin dato y saca la tabla de ArcGIS.

    LIBKML devuelve timestamp, tessellate, icon... aunque el KML no los
    traiga, y llegaban vacíos al .shp. Solo se quitan si todas las filas
    tienen el default; un `relativeToGround` o una fecha se quedan.
    """
    vacias = [
        c
        for c, defaults in _DEFAULTS_KML.items()
        if c in gdf.columns and (gdf[c].isna() | gdf[c].isin(defaults)).all()
    ]
    return _atributos_de_arcgis(gdf.drop(columns=vacias))


def _atributos_de_arcgis(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """La tabla HTML de `description` (KMZ de ArcGIS) como columnas.

    ArcGIS no escribe ExtendedData: los atributos solo están en ese HTML, y
    en un .shp el .dbf lo cortaba a 254 bytes. Se convierte solo si TODAS
    las filas traen la tabla con los mismos campos; si no, `description`
    queda como está. Los números pasan a número, salvo los que llevan ceros
    a la izquierda (`007` es una clave).
    """
    if "description" not in gdf.columns or gdf["description"].isna().any():
        return gdf
    filas = [_FILA_ARCGIS.findall(str(d)) for d in gdf["description"]]
    campos = [c for c, _ in filas[0]] if filas else []
    if not campos or any([c for c, _ in f] != campos for f in filas):
        return gdf
    tabla = pd.DataFrame(
        [[_valor_arcgis(v) for _, v in f] for f in filas],
        columns=[html.unescape(c) for c in campos],
        index=gdf.index,
    )
    for c in tabla.columns:
        tabla[c] = _texto_a_numero(tabla[c])
    choques = [c for c in tabla.columns if c in gdf.columns]
    if choques:
        print(
            f"Aviso cargar: la tabla de description repite campos de la capa; "
            f"se quedan los de la capa: {choques}"
        )
    salida = gdf.drop(columns="description").join(tabla.drop(columns=choques))
    geom = salida.geometry.name
    salida = salida[[c for c in salida.columns if c != geom] + [geom]]  # al final
    if _mostrar():
        print(f"cargar: atributos sacados de la tabla de ArcGIS: {list(tabla.columns)}")
    return salida


def _valor_arcgis(v: str) -> str | None:
    """Celda de la tabla de ArcGIS a texto; `<Null>` y vacío son nulo."""
    v = html.unescape(v).strip()
    return None if v in ("", "<Null>") else v


def _texto_a_numero(s: pd.Series) -> pd.Series:
    """Texto a entero o decimal si TODOS sus valores lo son; si no, igual."""
    t = s.dropna()
    if t.empty or _es_clave(t):
        return s
    num = pd.to_numeric(t, errors="coerce")
    if num.isna().any():
        return s
    if t.str.fullmatch(r"-?\d+").all():
        return pd.to_numeric(s).astype("Int64" if s.isna().any() else "int64")
    return pd.to_numeric(s).astype(float)


@contextmanager
def _libkml_sin_campo_id(estricto: bool = True) -> Iterator[None]:
    """LIBKML toma el campo `id` (sin mayúsculas) para el id del Placemark.

    Al escribir, un `Id` de ESRI se quedaba fuera del <Schema> y dentro de
    <SimpleData>: un KML que contradice su propio esquema. Al leer, salía
    como `Id2`. Con otro nombre, `Id` es un campo más.

    `estricto=False` deja escribir polígonos inválidos (ver `_revisar_kml`).
    """
    import pyogrio

    pyogrio.set_gdal_config_options(
        {
            "LIBKML_ID_FIELD": _CAMPO_ID_LIBKML,
            "LIBKML_STRICT_COMPLIANCE": None if estricto else "FALSE",
        }
    )
    try:
        yield
    finally:
        pyogrio.set_gdal_config_options(
            {"LIBKML_ID_FIELD": None, "LIBKML_STRICT_COMPLIANCE": None}
        )


def _escribir_kmz(
    gdf: gpd.GeoDataFrame, ruta: str | PathLike[str], opciones: dict[str, Any]
) -> None:
    """KMZ con todo en un solo `doc.kml`.

    LIBKML deja en `doc.kml` solo un NetworkLink a `layers/<capa>.kml`. Google
    Earth lo sigue; los visores web y ArcGIS no, y muestran el KMZ vacío. Se
    escribe el KML aparte y se comprime con el nombre que todos buscan.
    """
    # el .kml intermedio va en %TEMP%: en la carpeta aparte se movería al destino
    with tempfile.TemporaryDirectory() as tmp:
        kml = os.path.join(tmp, os.path.splitext(os.path.basename(str(ruta)))[0] + ".kml")
        with _traducir_avisos(), _traducir_errores(ruta):
            gdf.to_file(kml, driver="LIBKML", **opciones)
        with (
            _escribir_aparte(ruta) as kmz,
            zipfile.ZipFile(kmz, "w", zipfile.ZIP_DEFLATED) as z,
        ):
            z.write(kml, "doc.kml")


def _escribir_gpx(
    gdf: gpd.GeoDataFrame, ruta: str | PathLike[str], gpx_como: str | None
) -> None:
    """GPX con los puntos como waypoints y las líneas como tracks o rutas.

    GDAL escribe un solo tipo por archivo y no añade otro a uno que ya existe. Si
    hay de los dos, cada uno va a un GPX aparte y sus elementos se juntan en el
    de los puntos: el esquema pide `wpt`, `rte` y `trk` en ese orden.
    """
    son_puntos = gdf.geom_type == "Point"
    partes = [p for p in (gdf[son_puntos], gdf[~son_puntos]) if len(p)]
    if len(partes) > 1:
        # los campos del otro tipo: sin esto avisaría que descarta columnas sin datos
        partes = [_sin_campos_vacios(p) for p in partes]
    listas = []
    for parte in partes:
        parte = _a_esquema_gpx(parte)
        _avisar_limites_gps(parte, gpx_como)
        listas.append(parte)
    with _traducir_avisos(), _escribir_aparte(ruta) as tmp:
        listas[0].to_file(tmp, driver="GPX")
        if len(listas) == 1:
            return
        with tempfile.TemporaryDirectory() as aparte:
            lineas = os.path.join(aparte, "lineas.gpx")
            listas[1].to_file(lineas, driver="GPX")
            ET.register_namespace("", _NS_GPX)
            arbol, otro = ET.parse(tmp), ET.parse(lineas)
        raiz = arbol.getroot()
        for etiqueta in ("rte", "trk"):
            raiz.extend(otro.getroot().findall(f"{{{_NS_GPX}}}{etiqueta}"))
        limites = raiz.find(f".//{{{_NS_GPX}}}bounds")
        if limites is not None:  # traía solo los de los puntos
            claves = ("minlon", "minlat", "maxlon", "maxlat")
            limites.attrib.update(zip(claves, (f"{v:.15g}" for v in gdf.total_bounds)))
        arbol.write(tmp, encoding="utf-8", xml_declaration=True)


def _con_z(gdf: gpd.GeoDataFrame, campo: str) -> gpd.GeoDataFrame:
    """Pasa `campo` a la Z de la geometría y, si no hay `Layer`, a la capa de CAD."""
    if campo not in gdf.columns or campo == gdf.geometry.name:
        raise ValueError(f"guardar: z='{campo}' no es una columna de la capa")
    valores = pd.to_numeric(gdf[campo], errors="coerce").to_numpy(dtype=float)
    malos = int((~np.isfinite(valores)).sum())
    if malos:
        raise ValueError(
            f"guardar: z='{campo}' tiene {malos} valor(es) vacíos o no numéricos, "
            "y en el DXF quedarían sin elevación"
        )
    gdf = gdf.copy()
    if "Layer" not in gdf.columns:
        gdf["Layer"] = [f"{campo}_{v:.10g}" for v in valores]
    # force_2d antes: force_3d respeta la Z que ya exista
    plana = shapely.force_2d(gdf.geometry.to_numpy())
    gdf[gdf.geometry.name] = gpd.GeoSeries(
        shapely.force_3d(plana, valores), index=gdf.index, crs=gdf.crs
    )
    return gdf if campo in _CAMPOS_DXF else gdf.drop(columns=campo)


def _a_esquema_dxf(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Deja solo las columnas que DXF admite.

    El driver DXF tiene esquema fijo: con cualquier otra columna GDAL falla con
    "Error adding field". Tampoco sobrescribe ("CreateLayer() not supported"),
    pero `_escribir_aparte` siempre le da un archivo nuevo.
    """
    fuera = [c for c in gdf.columns if c != gdf.geometry.name and c not in _CAMPOS_DXF]
    if fuera:
        print(
            f"Aviso guardar: DXF no guarda atributos; se descartan {fuera}. "
            "Lo que distinga entidades en CAD va en la columna `Layer`, y la cota "
            "en la elevación con z='columna'"
        )
        gdf = gdf.drop(columns=fuera)
    return gdf


def exportar_tabla(
    gdf: gpd.GeoDataFrame | pd.DataFrame,
    ruta: str | PathLike[str],
    hoja: str = "Hoja1",
) -> str | PathLike[str]:
    """Guarda la tabla de atributos (sin geometría) en .csv o .xlsx.

        geo.exportar_tabla(geo.cargar("predio.shp"), "atributos.xlsx")

    Avisa igual que `guardar` si una columna de área quedó obsoleta. Acepta
    también un DataFrame sin geometría (`gdf[cols]`, `estadisticas_de_resumen`),
    sin ese aviso.

    En .xlsx la deja lista para leer: `hoja` es el nombre de la pestaña, el
    encabezado queda fijo, cada columna toma el ancho de su texto más largo y
    las fechas salen DD/MM/AAAA (con hora si alguna la trae).
    """
    ext = _exigir_salida(ruta, _EXT_TABLA, "tabla")
    if ext != ".csv":
        _exigir_hoja(hoja)
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    # Sin geometría (`gdf[cols]` sin ella, o `estadisticas_de_resumen`) ya es
    # tabla: no hay nada contra qué comprobar el área ni qué quitar.
    if isinstance(gdf, gpd.GeoDataFrame):
        _avisar_medida_obsoleta(gdf, "exportar_tabla")
        tabla = pd.DataFrame(gdf.drop(columns=gdf.geometry.name))
    else:
        tabla = pd.DataFrame(gdf)
    with _escribir_aparte(ruta) as tmp:  # el caso común: el archivo abierto en Excel
        if ext == ".csv":
            # con BOM: sin el, Excel en Windows lee cp1252 y `°` sale `Â°`
            tabla.to_csv(tmp, index=False, encoding="utf-8-sig")
        else:
            _escribir_xlsx(tabla, tmp, hoja)
    if _mostrar():
        print(f"exportar_tabla: '{ruta}' {len(tabla)} filas, {len(tabla.columns)} campos")
    return ruta


def _exigir_hoja(hoja: Any) -> None:
    """Falla si Excel no admite `hoja` como pestaña: openpyxl lo dice en inglés, o no lo dice."""
    if (
        not isinstance(hoja, str)
        or not 1 <= len(hoja) <= 31
        or re.search(r"[\\*?:/\[\]]", hoja)
        or hoja[0] == "'"
        or hoja[-1] == "'"
    ):
        raise ValueError(
            f"Excel no admite {hoja!r} como nombre de pestaña: debe ser un texto de 1 a "
            "31 caracteres, sin \\ / ? * : [ ] y sin apóstrofo al inicio o al final.\n"
            '   Haz: hoja="Hoja1"'
        )


def _escribir_xlsx(tabla: pd.DataFrame, ruta: str, hoja: str) -> None:
    """`tabla` a .xlsx con encabezado fijo, anchos por contenido y fechas DD/MM/AAAA."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE  # ya es dependencia
    from openpyxl.utils import get_column_letter

    tabla = tabla.copy()
    for i, col in enumerate(tabla.columns):  # por posición: puede haber repetidos
        serie = tabla.iloc[:, i]
        if isinstance(serie.dtype, pd.DatetimeTZDtype):
            print(
                f"Aviso exportar_tabla: Excel no guarda zona horaria; '{col}' queda con "
                f"la hora de {serie.dt.tz}, sin la zona"
            )
            tabla.isetitem(i, serie.dt.tz_localize(None))
        elif not pd.api.types.is_numeric_dtype(serie):
            largos = serie.map(lambda v: isinstance(v, str) and len(v) > 32_767)
            if largos.any():
                print(
                    f"Aviso exportar_tabla: {int(largos.sum())} texto(s) de '{col}' pasan de "
                    "32 767 caracteres, lo que cabe en una celda de Excel, y salen "
                    "cortados: en .csv salen completos"
                )
            # caracteres de control: openpyxl los rechaza y cae el archivo entero
            limpia = serie.map(
                lambda v: (
                    ILLEGAL_CHARACTERS_RE.sub("", v)[:32_767] if isinstance(v, str) else v
                )
            )
            tabla.isetitem(i, limpia)
    if len(tabla) >= 1_048_576 or len(tabla.columns) > 16_384:
        raise ValueError(
            f"la tabla tiene {len(tabla)} filas y {len(tabla.columns)} campos, y en una "
            "hoja de Excel caben 1 048 575 filas y 16 384 campos: guárdala en .csv"
        )
    # en minúsculas: pandas rechaza `.XLSX`. El nombre pedido vuelve al final
    minusculas = os.path.splitext(ruta)[0] + ".xlsx"
    with pd.ExcelWriter(minusculas, engine="openpyxl") as libro:
        tabla.to_excel(libro, index=False, sheet_name=hoja, freeze_panes=(1, 0))
        ws = libro.sheets[hoja]
        for i, col in enumerate(tabla.columns, start=1):
            serie = tabla.iloc[:, i - 1]
            if serie.map(lambda v: isinstance(v, str) and v.startswith("=")).any():
                for (celda,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                    if celda.data_type == "f":  # `=1+1` es un texto, no una fórmula
                        celda.data_type = "s"
            if pd.api.types.is_datetime64_any_dtype(serie):
                con_hora = (serie.dropna() != serie.dropna().dt.normalize()).any()
                formato = "DD/MM/YYYY HH:MM:SS" if con_hora else "DD/MM/YYYY"
                for (celda,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                    celda.number_format = formato
                largo = len(formato)
            else:
                # columna toda nula: max() da NaN y int(NaN) revienta
                largo = serie.dropna().astype(str).str.len().max()
                largo = 0 if pd.isna(largo) else largo
            # ponytail: tope de 60 para que un campo de notas no tape la hoja
            ancho = min(max(len(str(col)), int(largo)) + 2, 60)
            ws.column_dimensions[get_column_letter(i)].width = ancho
    os.replace(minusculas, ruta)


def convertir(
    entrada: str | PathLike[str],
    salida: str | PathLike[str],
    capa: str | None = None,
    gpx_como: str | None = None,
    *,
    x: str | None = None,
    y: str | None = None,
    crs: Any = None,
    transformar: Callable[[gpd.GeoDataFrame], gpd.GeoDataFrame] | None = None,
) -> str | PathLike[str]:
    """Convierte un archivo vectorial de un formato a otro (cargar + guardar).

        geo.convertir("ruta.shp", "ruta.gpx")     # SHP -> GPX
        geo.convertir("nueva.gpx", "nueva.shp")   # GPX -> SHP
        geo.convertir("predio.shp", "predio.kmz") # SHP -> KMZ
        geo.convertir("p.csv", "p.kmz", x="este", y="norte", crs=32613)
        geo.convertir("p.csv", "l.shp", x="X", y="Y", crs=32613,
                      transformar=geo.puntos_a_linea)

    El lector lo elige la entrada:

    - con `x` o `y`, `cargar_puntos` (CSV o Excel con columnas de
      coordenadas); `crs` es el de esas columnas y es obligatorio. Un CSV
      sin `x`/`y` va por `cargar`, que lee una columna WKT.
    - .gpx, `cargar_gpx`: sin `capa` elige la que trae datos (un GPX de solo
      tracks leído "a secas" sale vacío porque la capa por defecto es
      waypoints).
    - el resto, `cargar` con `capa` y `crs` (el CRS que el archivo no trae).

    `transformar(gdf) -> gdf` se aplica entre cargar y guardar: cambio de
    geometría, orden, filtro. La salida .csv/.xlsx lleva X/Y si son puntos
    (ver `guardar`). `gpx_como`: ver `guardar` (normalmente no se pasa).

    Convierte UNA capa: sin `capa`, la primera con datos. Si el archivo trae
    otras con datos, avisa cuáles se quedan fuera; para llevarlas todas,
    `convertir_todo`. De .gpx a .gpx la copia sin pasar por una tabla, que no
    tiene dónde llevar la hora de cada punto.
    """
    if capa is None and not (x or y):
        con_datos = _capas_con_datos(entrada)
        if len(con_datos) > 1:
            capa, *otras = con_datos
            nombres = [f"{c} ({con_datos[c]})" if con_datos[c] > 0 else c for c in otras]
            resto = f" y {len(nombres) - 5} más" if len(nombres) > 5 else ""
            print(
                f"Aviso convertir: solo se convierte la capa '{capa}' de '{entrada}'; "
                f"quedan fuera otras con datos: {', '.join(nombres[:5])}{resto}.\n"
                "   Haz: convertir_todo(entrada, salida), o elige una con capa="
            )
    if transformar is None and gpx_como is None and _gpx_a_gpx(entrada, salida, capa):
        return _copiar_gpx(entrada, salida, capa)
    if x or y:
        gdf = cargar_puntos(entrada, x or "x", y or "y", epsg=crs)
    elif str(entrada).lower().endswith(".gpx"):
        gdf = cargar_gpx(entrada, capa)
        if len(gdf) == 0:
            raise ValueError(f"'{entrada}' no tiene puntos ni líneas que convertir")
    else:
        gdf = cargar(entrada, capa=capa, crs=crs)
    if transformar is not None:
        gdf = transformar(gdf)
    return guardar(gdf, salida, gpx_como=gpx_como)


_CAPAS_GPX = {"waypoints": "wpt", "routes": "rte", "tracks": "trk"}


def _gpx_a_gpx(entrada: Any, salida: Any, capa: str | None) -> bool:
    """True si la conversión es una copia de GPX (entera o de una de sus tres capas)."""
    ambas = all(str(r).lower().endswith(".gpx") for r in (entrada, salida))
    return ambas and (capa is None or capa in _CAPAS_GPX) and not _es_remota(entrada)


def _copiar_gpx(
    entrada: str | PathLike[str], salida: str | PathLike[str], capa: str | None
) -> str | PathLike[str]:
    """Copia un GPX, entero o solo `capa`, con todo lo que trae cada punto.

    Por una tabla se perdían la hora de cada punto, las extensiones y que una
    ruta es ruta. Con una sola capa con datos la copia es idéntica, byte a byte.
    """
    con_datos = _capas_con_datos(entrada)
    if not con_datos or (capa is not None and capa not in con_datos):
        raise ValueError(f"'{entrada}' no tiene puntos ni líneas que convertir")
    _exigir_salida(salida, [".gpx"], "capa")
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    with _escribir_aparte(salida) as tmp:
        if capa is None or len(con_datos) == 1:
            shutil.copyfile(entrada, tmp)
        else:
            for _, (prefijo, uri) in ET.iterparse(entrada, events=["start-ns"]):
                if not re.fullmatch(r"ns\d+", prefijo):  # reservados por ElementTree
                    ET.register_namespace(prefijo, uri)
            arbol = ET.parse(entrada)
            # el de GPX va sin prefijo: hay GPS que no leen <ns0:gpx>. Al final, porque
            # Gaia declara otro espacio sin prefijo dentro de <extensions>
            espacio = re.match(r"{(.*)}", arbol.getroot().tag)
            if espacio:
                ET.register_namespace("", espacio[1])
            fuera = set(_CAPAS_GPX.values()) - {_CAPAS_GPX[capa]}
            for padre in (arbol.getroot(), *arbol.getroot().findall("{*}metadata")):
                for hijo in list(padre):
                    # bounds es opcional y sería el de todas las capas
                    if hijo.tag.rsplit("}", 1)[-1] in fuera | {"bounds"}:
                        padre.remove(hijo)
            arbol.write(tmp, encoding="utf-8", xml_declaration=True)
    if _mostrar():
        print(f"convertir: '{salida}' copiado de '{entrada}' ({capa or 'todo'})")
    return salida


# Sufijo del archivo de cada tipo en `convertir_todo`.
_SUFIJOS = {"Point": "puntos", "LineString": "lineas", "Polygon": "poligonos"}


def convertir_todo(
    entrada: str | PathLike[str],
    salida: str | PathLike[str],
    capa: str | None = None,
    crs: Any = None,
) -> list[str]:
    """Convierte TODO lo que trae un archivo, en un archivo por tipo de geometría.

        geo.convertir_todo("gaia.gpx", "gaia.shp")
        # ["gaia_puntos.shp", "gaia_lineas.shp"]

    Para lo que exporta un GPS o Google Earth: un GPX con waypoints, rutas y
    tracks, o un KML con carpetas y tipos mezclados. Un .shp guarda un solo
    tipo, y `convertir` lee una sola capa.

    Une las capas con datos, separa puntos, líneas y polígonos y escribe cada
    tipo con `guardar` en `<salida>_puntos`, `_lineas` y `_poligonos`. Con un
    solo tipo, o si la salida es .gpx (que sí los mezcla), escribe un solo
    archivo, `salida`. Si se unen varias capas, la columna `CAPA` dice de cuál
    vino cada fila (`CAPA_ORIG` si ya hay una `CAPA`); los campos que una capa
    no tiene quedan vacíos. Una capa en otro CRS pasa al de la primera. Las
    tablas sin geometría de un .gpkg no se convierten.

    `capa` limita a una; `crs` es el que el archivo no trae, como en `cargar`. Con
    varias capas se asigna solo a las que no traen el suyo, y falla si unas están en
    grados y otras no: un solo `crs` no sirve para las dos.

    Una colección (`GeometryCollection`) se parte y cada pieza va a su tipo con
    los mismos atributos: puede salir más de una fila por entidad. Una entidad
    sin geometría no tiene tipo: se descarta con aviso. Un área que el GPX trae
    como track cerrado sale como línea, porque un recorrido que vuelve a su
    inicio se ve igual; para cerrarla, `linea_a_poligono`.

    Devuelve la lista de rutas escritas. Si falla después de escribir alguna, el
    error dice cuáles: quedan completas y no se borran.
    """
    _exigir_salida(salida, _EXT_VECTOR | _EXT_TABLA | set(_DRIVERS_GEO), "capa")
    if _gpx_a_gpx(entrada, salida, capa):
        return [str(_copiar_gpx(entrada, salida, capa))]
    partes = _leer_capas(entrada, capa, crs)
    if not partes:
        raise ValueError(f"'{entrada}' no tiene entidades que convertir")
    a_gpx = str(salida).lower().endswith(".gpx")
    if len(partes) > 1 and not a_gpx:  # GPX no guarda campos propios
        usados = {str(c).upper() for g in partes.values() for c in g.columns}
        campo = "CAPA_ORIG" if "CAPA" in usados else "CAPA"
        partes = {c: g.assign(**{campo: c}) for c, g in partes.items()}

    por_tipo: dict[str, list[gpd.GeoDataFrame]] = {}
    sin_geometria = 0
    for gdf in partes.values():
        gdf = _partir_colecciones(gdf)
        familias = _familias(gdf).replace("LinearRing", "LineString")
        sin_geometria += int(familias.isna().sum())
        for familia, filas in gdf.groupby(familias):
            por_tipo.setdefault(str(familia), []).append(filas)
    if sin_geometria:
        print(
            f"Aviso convertir_todo: {sin_geometria} entidad(es) de '{entrada}' sin "
            "geometría; se descartan"
        )
    raros = sorted(set(por_tipo) - set(_SUFIJOS))
    if raros or not por_tipo:
        raise ValueError(
            f"'{entrada}' trae {raros or 'solo entidades sin geometría'}; se convierten "
            "puntos, líneas y polígonos"
        )

    if a_gpx:  # GPX sí mezcla tipos: todo en un archivo
        todo = [g for grupo in por_tipo.values() for g in grupo]
        return [str(guardar(pd.concat(todo, ignore_index=True), salida))]

    base, ext = os.path.splitext(str(salida))
    rutas = []
    for familia, sufijo in _SUFIJOS.items():
        if familia not in por_tipo:
            continue
        gdf = pd.concat(por_tipo[familia], ignore_index=True)
        # un .shp tampoco mezcla Point con MultiPoint (línea y polígono sí)
        if ext.lower() == ".shp" and set(gdf.geom_type) == {"Point", "MultiPoint"}:
            gdf[gdf.geometry.name] = [
                MultiPoint([g]) if g.geom_type == "Point" else g for g in gdf.geometry
            ]
        ruta = str(salida) if len(por_tipo) == 1 else f"{base}_{sufijo}{ext}"
        try:
            guardar(gdf, ruta)
        except Exception as e:
            if rutas:
                _nombrar_escritos(e, rutas)
            raise
        rutas.append(ruta)
    return rutas


def _nombrar_escritos(e: Exception, rutas: list[str]) -> None:
    """Añade al error qué archivos ya quedaron escritos, sin cambiar su tipo.

    No se borran: pudieron reemplazar a otros anteriores, que ya no se recuperan.
    """
    dicho = f"Antes del error ya quedaron escritos: {', '.join(rutas)}"
    if isinstance(e, OSError) and e.strerror:  # OSError(errno, texto) ignora `args`
        e.strerror = f"{e.strerror}. {dicho}"
    elif (
        isinstance(e, (ValueError, OSError))
        and len(e.args) == 1
        and isinstance(e.args[0], str)
    ):
        e.args = (f"{e.args[0]}\n{dicho}",)  # en su línea: la última puede ser `Haz:`
    else:  # de una dependencia: `_publica` puede cambiarle el texto
        print(f"Aviso convertir_todo: {dicho[0].lower()}{dicho[1:]}")


def _leer_capas(
    ruta: str | PathLike[str], capa: str | None, crs: Any
) -> dict[str | None, gpd.GeoDataFrame]:
    """`{capa: GeoDataFrame}` de las que traen datos, todas en el CRS de la primera."""
    # sin ninguna se lee a secas: `_leer` dice si es una tabla (CSV con X/Y)
    capas = [capa] if capa is not None else list(_capas_con_datos(ruta)) or [None]
    ext = os.path.splitext(str(ruta))[1].lower()
    if len(capas) > 1 and ext in _EXT_KML and not _es_remota(ruta):
        unido = _leer_kml_unido(ruta, capas).drop(
            columns=_CAMPO_ID_LIBKML, errors="ignore"
        )
        grupos = dict(iter(unido.groupby(_CAMPO_CAPA)))
        partes = {}
        for c in capas:
            g = grupos[c].drop(columns=_CAMPO_CAPA).reset_index(drop=True)
            # la unión pone a cada carpeta los campos de las demás
            partes[c] = _limpiar_kml(_sin_campos_vacios(g))
    elif ext == ".gpx":
        partes = {c: _sin_campos_vacios(_callado(cargar_gpx)(ruta, c)) for c in capas}
    else:
        sin_crs = _capas_sin_crs(ruta, capas)
        if sin_crs and crs is None:
            una = len(sin_crs) == 1
            nombres = ", ".join(f"'{c}'" for c in sin_crs[:5])
            mas = f" y {len(sin_crs) - 5} más" if len(sin_crs) > 5 else ""
            raise ValueError(
                f"en '{ruta}' {'la capa' if una else 'las capas'} {nombres}{mas} no "
                f"{'trae' if una else 'traen'} CRS: hay que decir en qué sistema están "
                "sus coordenadas.\n"
                "   Haz: convertir_todo(entrada, salida, crs=32613); solo se asigna a las "
                "que no lo traen"
            )
        # si todas traen el suyo, `crs` va a todas: `_leer` falla si no coincide
        partes = {
            c: _leer(ruta, c, crs=crs if c in sin_crs or not sin_crs else None)
            for c in capas
        }
        _exigir_mismas_unidades(ruta, {c: partes[c] for c in sin_crs})
    partes = {c: g for c, g in partes.items() if len(g)}
    if not partes:
        return {}
    primera = next(iter(partes.values()))
    # `name` de las rutas y `NAME` de los tracks son el mismo campo, y un .shp no
    # distingue mayúsculas: manda la primera forma que aparezca
    formas: dict[str, str] = {}
    salida = {}
    for c, g in partes.items():
        g = g.rename_geometry("geometry") if g.geometry.name != "geometry" else g
        propias = {str(k).upper() for k in g.columns}
        if len(propias) == len(g.columns):  # si la capa ya trae `a` y `A`, se respeta
            g = g.rename(columns={k: formas.setdefault(str(k).upper(), k) for k in g})
        salida[c] = g if g.crs == primera.crs else g.to_crs(primera.crs)
    return salida


def _capas_sin_crs(ruta: str | PathLike[str], capas: list[Any]) -> list[str]:
    """Las que no traen CRS propio. Con una sola capa, ninguna: de eso se encarga `_leer`."""
    import pyogrio

    if len(capas) < 2:
        return []
    with _traducir_avisos(), _traducir_errores(ruta):
        return [c for c in capas if not pyogrio.read_info(ruta, layer=c)["crs"]]


def _exigir_mismas_unidades(
    ruta: str | PathLike[str], partes: dict[str, gpd.GeoDataFrame]
) -> None:
    """Falla si unas capas sin CRS caben en grados y otras no: les tocaría el mismo `crs`.

    ponytail: solo mira el rango, como `leer_cabecera`. No distingue dos zonas UTM, y
    toma por grados una capa en metros locales junto al origen; para esa, `capa=`.
    """
    grados, metros = [], []
    for c, g in partes.items():
        en_grados = _en_grados(g)
        if en_grados is not None:
            (grados if en_grados else metros).append(c)
    if grados and metros:
        raise ValueError(
            f"'{ruta}' trae capas sin CRS en unidades distintas: {grados} parecen estar "
            f"en grados y {metros} no. Un solo CRS no sirve para todas: convierte cada "
            "capa por separado.\n"
            f"   Haz: convertir_todo(entrada, salida, capa={grados[0]!r}, crs=4326)"
        )


def _sin_campos_vacios(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Quita los campos sin ningún dato: GPX y KML declaran su esquema entero siempre."""
    vacios = [c for c in gdf.columns if c != gdf.geometry.name and gdf[c].isna().all()]
    return gdf.drop(columns=vacios)


def _partir_colecciones(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Parte solo las GeometryCollection (también anidadas); el resto queda igual."""
    # `explode` tira las vacías sin decirlo: sin geometría, las cuenta quien llama
    vacias = (gdf.geom_type == "GeometryCollection") & gdf.geometry.is_empty
    if vacias.any():
        gdf = gdf.copy()
        gdf.loc[vacias, gdf.geometry.name] = None
    while (coleccion := gdf.geom_type == "GeometryCollection").any():
        gdf = pd.concat([gdf[~coleccion], gdf[coleccion].explode(index_parts=False)])
        gdf = gdf.sort_index(kind="stable").reset_index(drop=True)
    return gdf


def cargar_gpx(ruta: str | PathLike[str], capa: str | None = None) -> gpd.GeoDataFrame:
    """Carga un GPX con la tabla de atributos limpia, eligiendo la capa con datos.

    Un GPX lleva cinco capas (waypoints, routes, tracks, route_points,
    track_points) y `cargar` lee la primera aunque esté vacía: un GPX de solo
    tracks sale sin entidades. Aquí, sin `capa`, se lee la primera que trae
    datos (waypoints > routes > tracks). Waypoints van por `cargar_waypoints`
    y tracks por `cargar_tracks`, con fecha y hora legibles; las rutas traen todos
    sus campos. Las tres llevan la elevación en la Z. Es lo que usa
    `convertir` con un .gpx de entrada.

        pts = geo.cargar_gpx("campo.gpx")                 # la capa con datos
        trk = geo.cargar_gpx("campo.gpx", capa="tracks")

    ponytail: un GPX con waypoints Y tracks devuelve solo los waypoints; pasa
    `capa=` para el otro, o usa `convertir_todo`.
    """
    if capa is None:
        capa = next(iter(_capas_con_datos(ruta)), None)
    if capa == "waypoints":
        return cargar_waypoints(ruta)
    if capa == "routes":
        return _cargar_rutas(ruta)
    if capa == "tracks":
        return cargar_tracks(ruta)
    return cargar(ruta, capa=capa)


def _linea_gps(puntos: gpd.GeoDataFrame) -> LineString:
    """Línea de los vértices de una ruta o tramo, con su elevación si la traen TODOS.

    Con alguno sin <ele> va en 2D: no hay un valor honesto que poner ahí.
    """
    coords = puntos.geometry.get_coordinates().to_numpy()
    if "ele" in puntos.columns and puntos["ele"].notna().all():
        coords = np.column_stack([coords, puntos["ele"].to_numpy(dtype=float)])
    return LineString(coords)


def _cargar_rutas(ruta: str | PathLike[str]) -> gpd.GeoDataFrame:
    """Las rutas de un GPX con todos sus campos y la elevación de sus puntos.

    La línea se arma desde `route_points`: con la capa `routes`, GDAL no da la
    elevación y una ruta de un solo punto hace fallar el archivo entero.
    """
    _exigir_archivo(ruta)
    with _traducir_avisos(), _traducir_errores(ruta):
        meta = gpd.read_file(ruta, layer="routes", ignore_geometry=True)
        pts = gpd.read_file(ruta, layer="route_points")
    pts = pts.sort_values(["route_fid", "route_point_id"])
    lineas = {
        int(fid): _linea_gps(sub) for fid, sub in pts.groupby("route_fid") if len(sub) > 1
    }
    if len(lineas) < len(meta):
        print(
            f"Aviso cargar_gpx: {len(meta) - len(lineas)} ruta(s) con menos de dos puntos "
            f"en '{ruta}'; no son una línea y se omiten"
        )
    # `route_fid` es la posición de la ruta en la capa `routes`
    salida = gpd.GeoDataFrame(
        meta.iloc[list(lineas)].reset_index(drop=True),
        geometry=list(lineas.values()),
        crs=pts.crs,
    )
    if _mostrar():
        print(f"cargar_gpx: '{ruta}' {len(salida)} rutas")
    return salida


def _a_geografico(gdf: gpd.GeoDataFrame, ext: str) -> gpd.GeoDataFrame:
    """Reproyecta a EPSG:4326 si hace falta; GPX/KML/KMZ lo exigen."""
    _exigir_crs(gdf, "capa")
    if gdf.crs.to_epsg() != 4326:
        if _mostrar():
            print(f"guardar: reproyectando a EPSG:4326 para {ext}")
        # fuera de `_mostrar`: un cambio de datum de 12 m es un defecto, no reporte
        _avisar_datum(gdf, 4326, "capa", "guardar")
        return gdf.to_crs(epsg=4326)
    return gdf


def _redondear_grados(gdf: gpd.GeoDataFrame, decimales: int | None) -> gpd.GeoDataFrame:
    """Coordenadas en grados a `decimales` (6 si None); dice cuánto se movió."""
    n = 6 if decimales is None else decimales
    if n > 9:
        print(
            f"Aviso guardar: {n} decimales de grado son menos de 1 mm: se escribe "
            "más precisión de la que existe.\n   Haz: deja decimales=None (6, ~10 cm)"
        )
    antes = gdf.geometry.get_coordinates()
    gdf = gdf.copy()
    # include_z=None conserva la Z de los tracks; False la borraría
    gdf[gdf.geometry.name] = shapely.transform(
        gdf.geometry.values, lambda c: np.round(c, n), include_z=None
    )
    if _mostrar() and len(antes):
        d = (gdf.geometry.get_coordinates() - antes).abs()
        # grado a metros: 111.32 km en latitud, por cos(lat) en longitud
        dx = d["x"] * np.cos(np.radians(antes["y"])) * 111_320
        cm = float(np.hypot(dx, d["y"] * 111_320).max() * 100)
        print(f"guardar: coordenadas a {n} decimales (desplazamiento máximo {cm:.1f} cm)")
    return gdf


def _poligono_a_borde(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """GPX no admite polígonos; exporta su contorno como línea."""
    poligonos = gdf.geom_type.isin(["Polygon", "MultiPolygon"])
    if poligonos.any():
        print("Aviso guardar: GPX no admite polígonos; se exporta su contorno como línea")
        gdf = gdf.copy()
        # por nombre real: con el literal y la columna activa llamada distinto, se
        # añadiría una columna "geometry" y se exportaría el polígono original
        # solo a los polígonos: el contorno de una línea son sus extremos, y el de
        # una cerrada, nada
        gdf.loc[poligonos, gdf.geometry.name] = gdf.geometry[poligonos].boundary
    return gdf


def _multipunto_a_puntos(gdf: gpd.GeoDataFrame, aviso: str) -> gpd.GeoDataFrame:
    """Separa cada MultiPoint en una fila por punto, en su orden, y lo avisa.

    `aviso` va tras "Aviso " (p. ej. "guardar: GPX no admite..."). Sin
    multipuntos devuelve la misma capa, sin copia.
    """
    if (gdf.geom_type == "MultiPoint").any():
        print(f"Aviso {aviso}")
        gdf = gdf.explode(index_parts=False).reset_index(drop=True)
    return gdf


def _fmt_hora_es(dt: pd.Timestamp) -> str:
    """Formatea a 'dd/mm/aaaa hh:mm:ss a. m./p. m.' (formato local español)."""
    if pd.isna(dt):
        return ""  # ponytail: track sin tiempo -> campo vacío
    return dt.strftime("%d/%m/%Y %I:%M:%S ") + ("a. m." if dt.hour < 12 else "p. m.")


def cargar_waypoints(ruta: str | PathLike[str]) -> gpd.GeoDataFrame:
    """Carga los waypoints de un GPX en una tabla de atributos limpia.

    Columnas de salida: NAME, LAYER (constante 'Waypoint'), ELEVATION, time
    (ISO UTC tal cual, p.ej. 2026-02-21T16:09:47Z), sym. Descarta las ~18
    columnas vacías del esquema fijo de GPX (magvar, hdop, link*, cmt...).
    La elevación va también en la Z del punto, como en tracks y rutas; uno sin
    <ele> queda en 2D.
    """
    _exigir_archivo(ruta)
    with _traducir_avisos(), _traducir_errores(ruta):
        gdf = gpd.read_file(ruta, layer="waypoints")
    # ele/time pueden faltar en GPX de otras fuentes; None en vez de reventar
    ele = gdf.get("ele")
    puntos = gdf.geometry.to_numpy().copy()
    if ele is not None:
        con_ele = ele.notna().to_numpy()
        puntos[con_ele] = shapely.force_3d(
            puntos[con_ele], ele[con_ele].to_numpy(dtype=float)
        )
    t = pd.to_datetime(gdf["time"], utc=True) if "time" in gdf.columns else None
    salida = gpd.GeoDataFrame(
        {
            "NAME": gdf.get("name"),
            "LAYER": "Waypoint",  # ponytail: etiqueta de capa; no viene en el GPX
            "ELEVATION": ele.round(6) if ele is not None else None,
            "time": t.dt.strftime("%Y-%m-%dT%H:%M:%SZ") if t is not None else None,
            "sym": gdf.get("sym"),
        },
        geometry=puntos,
        crs=gdf.crs,
    )
    if _mostrar():
        print(f"cargar_waypoints: '{ruta}' {len(salida)} entidades")
    return salida


def cargar_tracks(ruta: str | PathLike[str], utc_offset: int = -6) -> gpd.GeoDataFrame:
    """Carga los tracks de un GPX en una tabla de atributos limpia, una linea por tramo.

    Una línea por tramo (<trkseg>), con la elevación en la Z si la traen todos sus
    puntos; uno de un solo punto se omite con aviso. Columnas: NAME, LAYER
    (constante 'Tracklog'), gpxx_DisplayColor (el SHP lo recorta a 'gpxx_Displ'),
    START_TIME, END_TIME. Los tiempos salen del primer/último punto del tramo,
    convertidos a hora local (`utc_offset`, por defecto -6 = UTC-6) y con
    formato español.
    """
    _exigir_archivo(ruta)
    with _traducir_avisos(), _traducir_errores(ruta):
        # sin geometría: un <trkseg> de un punto haría fallar la capa entera, y las
        # líneas se arman abajo desde los puntos
        meta = gpd.read_file(ruta, layer="tracks", ignore_geometry=True)
        pts = gpd.read_file(ruta, layer="track_points")
    pts = pts.sort_values(["track_fid", "track_seg_id", "track_seg_point_id"])
    if "time" in pts.columns:
        t_local = pd.to_datetime(pts["time"], utc=True) + pd.Timedelta(hours=utc_offset)
        t_local = t_local.dt.tz_localize(None)  # hora local, sin zona
    else:
        # GPX de otra fuente sin <time>: tiempos vacíos en vez de reventar
        t_local = pd.Series(pd.NaT, index=pts.index)
    pts = pts.assign(_t=t_local.to_numpy())

    filas = []
    cortos = 0
    for (fid, _seg), sub in pts.groupby(["track_fid", "track_seg_id"], sort=True):
        if len(sub) < 2:
            cortos += 1  # un punto no es una línea
            continue
        # `track_fid` es la POSICION de la pista en la capa `tracks`, no una
        # etiqueta, y viene de una capa distinta (`track_points`). Si las dos no
        # cuadran, `iloc` lanza un IndexError pelado que no menciona el GPX.
        i = int(fid)
        if not 0 <= i < len(meta):
            raise ValueError(
                f"'{ruta}': un tramo apunta a la pista {i} y la capa 'tracks' "
                f"tiene {len(meta)}; el GPX está inconsistente"
            )
        trk = meta.iloc[i]
        color = re.search(
            r"DisplayColor>([^<]+)<", str(trk.get("gpxx_TrackExtension", ""))
        )
        filas.append(
            {
                "NAME": trk.get("name"),
                "LAYER": "Tracklog",  # ponytail: etiqueta de capa constante
                "gpxx_DisplayColor": color.group(1) if color else None,
                "START_TIME": _fmt_hora_es(sub["_t"].iloc[0]),
                "END_TIME": _fmt_hora_es(sub["_t"].iloc[-1]),
                "geometry": _linea_gps(sub),
            }
        )
    if cortos:
        print(
            f"Aviso cargar_tracks: {cortos} tramo(s) de un solo punto en '{ruta}'; no son "
            "una línea y se omiten"
        )
    # sin tramos válidos: capa vacía CON columna geometry, para que guardar no truene
    salida = gpd.GeoDataFrame(filas if filas else {"geometry": []}, crs=pts.crs)
    if _mostrar():
        print(f"cargar_tracks: '{ruta}' {len(salida)} tramos")
    return salida


def _nombre_campo(col: Any) -> str:
    """`col` como lo admite ArcGIS en un .shp: ASCII, letras, dígitos y `_`, y letra al inicio."""
    ascii_ = unicodedata.normalize("NFKD", str(col)).encode("ascii", "ignore").decode()
    nuevo = re.sub(r"[^A-Za-z0-9_]+", "_", ascii_).strip("_") or "campo"
    return nuevo if re.match("[A-Za-z]", nuevo) else "C_" + nuevo


def _sanear_campos(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Renombra los campos que un .shp no admite, con aviso.

    Se pasa a ASCII: qué acepta cada ArcGIS fuera de ASCII no está
    documentado. Un nombre que choca con otro lleva sufijo `_2`, `_3`...
    """
    usados = {str(c) for c in gdf.columns}
    cambios: dict[str, str] = {}
    for col in gdf.columns:
        if col == gdf.geometry.name:
            continue
        nuevo = _nombre_campo(col)
        if nuevo == col:
            continue
        base, k = nuevo, 2
        while nuevo in usados:
            nuevo, k = f"{base}_{k}", k + 1
        usados.add(nuevo)
        cambios[col] = nuevo
    if not cambios:
        return gdf
    print(
        "Aviso guardar: SHP: campos renombrados (ArcGIS solo admite letras, dígitos y _): "
        + ", ".join(f"'{a}' -> '{b}'" for a, b in cambios.items())
    )
    return gdf.rename(columns=cambios)


def _avisar_texto_largo(gdf: gpd.GeoDataFrame) -> None:
    """Avisa de texto que el .dbf corta: 254 BYTES por celda (UTF-8: Ñ ocupa 2)."""
    largos = {}
    for col in gdf.columns:
        if col == gdf.geometry.name or not pd.api.types.is_string_dtype(gdf[col]):
            continue
        n = gdf[col].dropna().map(lambda v: len(str(v).encode("utf-8")))
        if len(n) and n.max() > 254:
            largos[col] = (int((n > 254).sum()), int(n.max()))
    if largos:
        print(
            "Aviso guardar: SHP corta el texto a 254 bytes: "
            + ", ".join(f"'{c}' ({k} fila(s), hasta {m})" for c, (k, m) in largos.items())
            + ".\n   Haz: guarda en .gpkg si el texto completo importa."
        )


# Columnas de las que sale <name> si la capa no trae `name`, en este orden.
_CAMPOS_NOMBRE = ("NOMBRE", "CLAVE", "ID")


def _con_nombre(gdf: gpd.GeoDataFrame, ruta: str | PathLike[str]) -> gpd.GeoDataFrame:
    """Garantiza `<name>` en cada track y waypoint.

    Hay apps y GPS que no importan un `<trk>` sin nombre, y en la lista del
    equipo todos salen en blanco. Si la capa no trae `name`, se toma de
    NOMBRE, CLAVE o ID cuando sus valores son únicos y sin nulos (un `Id` de
    ESRI en 0 no distingue nada); si no, `<archivo> 1`, `<archivo> 2`...
    """
    if any(str(c).lower() == "name" for c in gdf.columns):
        return gdf
    gdf = gdf.copy()
    por_mayus = {str(c).upper(): c for c in gdf.columns}
    for cand in _CAMPOS_NOMBRE:
        col = por_mayus.get(cand)
        if col is not None and gdf[col].notna().all() and gdf[col].is_unique:
            gdf["name"] = gdf[col].astype(str)
            return gdf
    base = os.path.splitext(os.path.basename(str(ruta)))[0]
    gdf["name"] = [f"{base} {i}" for i in range(1, len(gdf) + 1)]
    return gdf


# Límites de importación de Garmin (Explore / Connect), citados en su foro:
# un track con más puntos no se importa y una ruta se corta.
_MAX_PUNTOS_TRACK = 10_000
_MAX_PUNTOS_RUTA = 200
_MAX_WAYPOINTS = 500


def _avisar_limites_gps(gdf: gpd.GeoDataFrame, gpx_como: str | None) -> None:
    """Avisa si el GPX pasa de lo que importa un GPS Garmin. No corta nada."""
    lineas = gdf.geom_type.isin(["LineString", "MultiLineString"])
    puntos = shapely.get_num_coordinates(gdf.geometry.values[lineas.to_numpy()])
    tope, que = (
        (_MAX_PUNTOS_RUTA, "ruta")
        if gpx_como == "route"
        else (_MAX_PUNTOS_TRACK, "track")
    )
    largos = int((puntos > tope).sum())
    if largos:
        print(
            f"Aviso guardar: {largos} {que}(s) con más de {tope} puntos (el mayor, "
            f"{int(puntos.max())}): Garmin no los importa o los corta.\n"
            "   Haz: simplificar antes de guardar si va a un GPS."
        )
    n_wpt = int((~lineas).sum())
    if n_wpt > _MAX_WAYPOINTS:
        print(
            f"Aviso guardar: {n_wpt} waypoints; Garmin importa hasta "
            f"{_MAX_WAYPOINTS} por archivo.\n"
            "   Haz: parte la capa en varios GPX si va a un GPS."
        )


def _multilineas_a_rutas(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Separa cada MultiLineString en una fila por parte: un <rte> no tiene tramos.

    Sin esto GDAL escribía un track aunque se pidieran rutas, o fallaba si la
    capa traía también líneas simples.
    """
    partes = gdf.explode(index_parts=False).reset_index(drop=True)
    if len(partes) > len(gdf):
        print("Aviso guardar: una ruta GPX no tiene partes; se exporta una por parte")
    return partes


def _lineas_a_track(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Envuelve LineString como MultiLineString para que GPX las escriba como track."""

    def a_multi(g: BaseGeometry | None) -> BaseGeometry | None:
        return (
            MultiLineString([g]) if g is not None and g.geom_type == "LineString" else g
        )

    gdf = gdf.copy()
    gdf[gdf.geometry.name] = gdf.geometry.apply(a_multi)
    return gdf


def detectar_utm(gdf: gpd.GeoDataFrame) -> int:
    """Código EPSG del huso UTM (WGS84) que contiene el centroide de `gdf`.

    Evita declarar el huso a mano: lo mide del propio dato en vez de
    heredarlo de un script anterior con otro predio. Revienta si la capa
    cruza dos husos, porque ahí elegir uno es una decisión de campo y no una
    detección.
    """
    # sin CRS, el error de geopandas no dice qué capa
    _exigir_crs(gdf, "gdf")
    _no_vacia(gdf, "gdf")
    x0, _, x1, _ = gdf.to_crs(4326).total_bounds
    if int((x0 + 180) // 6) != int((x1 + 180) // 6):
        raise ValueError(
            f"la capa cruza dos husos UTM ({x0:.2f} a {x1:.2f}): elige uno a mano"
        )
    try:
        epsg = int(gdf.estimate_utm_crs().to_epsg())
    except RuntimeError:
        # el de pyproj sale en inglés y sin decir por qué
        raise ValueError(
            "la capa cae fuera de UTM (más allá de 84° N o de 80° S): no hay huso "
            "que detectar, elige un CRS a mano"
        ) from None
    if _mostrar():
        print(f"detectar_utm: EPSG:{epsg}")
    return epsg


# Nombres de una columna de cota, también los que ponen GDAL y ArcGIS
_NOMBRE_COTA = re.compile(r"cota|elev|altitud|contour|^z$", re.IGNORECASE)


def detectar_cota(
    curvas: gpd.GeoDataFrame, regularidad_min: float = 0.9
) -> tuple[str, float]:
    """Columna de cota y equidistancia de una capa de curvas de nivel.

    Una columna de cota es numérica y sus valores únicos caen en una
    ESCALERA: cada salto entre niveles es MÚLTIPLO de un mismo paso.

    No tiene por qué repetirse entre filas: una capa con una entidad
    multiparte por nivel trae exactamente una fila por cota, así que "más de
    la mitad de valores son únicos = es un ID" descarta justo la columna
    buena. La escalera es el discriminador; lo único que se rechaza a ojo es
    una corrida de enteros consecutivos (un índice, o los códigos 1, 2, 3), salvo
    que el nombre diga que es la cota: así son las curvas cada 1 m.

    Múltiplo, no igual. Un nivel que falta en un tramo llano deja un hueco de
    `2·paso` y sigue siendo escalera, así que probar `hueco == paso` falla en
    cualquier capa real. El paso tampoco se asume: cada salto observado se
    prueba como candidato y gana el MÁS GRUESO que pasa `regularidad_min`
    (`_paso_escalera`). Una curva auxiliar suelta (una de 10 m en una carta de
    20) no baja la equidistancia de la carta entera; sale como cota fuera de
    escalera. Una escalera mixta de verdad (auxiliares en más del 10 % de los
    saltos) sigue saliendo en el paso fino.

    **Cobertura, misma puerta:** la columna tiene que traer cota en al menos
    `regularidad_min` de las curvas. Una que solo llena una de las cartas
    ganaba a la completa y `interpolar_mde` descartaba el resto. Si la elegida
    tiene curvas sin cota, avisa siempre con cuántas.

    **`regularidad_min` es la PUERTA, y entre las que la pasan manda el paso
    MÁS GRUESO**, no la regularidad. Cualquier columna de enteros es una
    escalera perfecta de paso 1 (todo entero es múltiplo de 1), así que la
    regularidad sola no separa una cota de un código: una medida real trae un
    cuanto, y paso 1 sobre enteros es la respuesta degenerada. La guarda de
    "enteros consecutivos" no basta, porque una columna de IDs con huecos no es
    consecutiva y aun así puntúa 1.00 a paso 1.

    Con la regularidad mandando, UNA fila atípica en la cota basta para que
    una columna de códigos gane con **e = 1 m**. De la equidistancia cuelgan `interpolar_mde`, `resolucion_regla` y
    `margen_borde_celdas`, o sea la cadena entera con una cifra inventada.

    Si nada pasa, imprime el puntaje de cada columna: "ninguna calzó" sin los
    puntajes solo traslada la adivinanza a quien lea el traceback.

    Devuelve (campo, equidistancia). `geo.MOSTRAR` además imprime el reparto
    de saltos entre cotas: una capa con muchas curvas auxiliares da 10 donde
    se esperaba 20, y ahí se mueven todas las cifras firmes sin que nada se
    vea roto.
    """
    filas = []
    for col in curvas.columns:
        if col == curvas.geometry.name:
            continue
        v = np.sort(pd.to_numeric(curvas[col], errors="coerce").dropna().unique())
        if len(v) < 3:
            filas.append((col, 0.0, float("nan"), f"{len(v)} valores unicos"))
            continue
        d = np.round(np.diff(v), 3)
        d = d[d > 0]
        if np.allclose(d, 1.0) and not _NOMBRE_COTA.search(str(col)):
            filas.append(
                (
                    col,
                    0.0,
                    1.0,
                    f"{len(v)} enteros consecutivos: parece un índice. Si son curvas cada "
                    "1 m, llama 'cota' a la columna",
                )
            )
            continue
        mejor_paso, mejor_reg = _paso_escalera(v, regularidad_min)
        # la cota tiene que estar en casi todas las curvas: `interpolar_mde`
        # descarta las que no la traen. Una columna que solo una de las cartas
        # llena (56 % vacia en una costa real) ganaba a la completa y dejaba el
        # MDE sin la mitad de las curvas. Misma puerta que la regularidad.
        cobertura = float(pd.to_numeric(curvas[col], errors="coerce").notna().mean())
        if cobertura < regularidad_min:
            filas.append(
                (
                    col,
                    min(mejor_reg, cobertura),
                    mejor_paso,
                    f"cota solo en el {cobertura:.0%} de las curvas",
                )
            )
            continue
        filas.append(
            (
                col,
                mejor_reg,
                mejor_paso,
                "" if mejor_reg >= regularidad_min else "escalera irregular",
            )
        )

    # `regularidad_min` es la PUERTA; entre las que la pasan manda el paso MAS
    # GRUESO. Con paso 1 sobre enteros la regularidad es 1.00 SIEMPRE, asi que
    # con la regularidad mandando cualquier columna de codigos ganaria a una
    # cota con el mas minimo defecto.
    def _clave(f: tuple[str, float, float, str]) -> tuple[float, float]:
        paso = f[2] if f[2] == f[2] else 0.0
        return (-paso, -f[1])

    pasan = sorted((f for f in filas if f[1] >= regularidad_min), key=_clave)
    fallan = sorted((f for f in filas if f[1] < regularidad_min), key=lambda f: -f[1])
    filas = pasan + fallan
    if not filas or filas[0][1] < regularidad_min:
        detalle = "\n".join(
            f"      {c:>12} regularidad {r:.2f} paso {p:g} {m}" for c, r, p, m in filas
        )
        raise ValueError(f"ninguna columna con cotas en escalera:\n{detalle}")

    col, reg, paso, _ = filas[0]
    if _mostrar():
        print(f"detectar_cota: '{col}' (regularidad {reg:.2f}), equidistancia {paso:g} m")
        v = np.sort(pd.to_numeric(curvas[col], errors="coerce").dropna().unique())
        d = np.round(np.diff(v), 3)
        pasos, cuentas = np.unique(d[d > 0], return_counts=True)
        orden = np.argsort(-cuentas)[:3]
        reparto = "  ".join(
            f"{pasos[k]:g} m: {100 * cuentas[k] / cuentas.sum():.0f} %" for k in orden
        )
        print(f"   saltos entre cotas: {reparto}")
    # FUERA de `geo.MOSTRAR`: dos columnas candidatas es un defecto, no reporte
    if len(filas) > 1 and filas[1][1] >= regularidad_min:
        print(
            f"Aviso detectar_cota: '{filas[1][0]}' también pasa (regularidad {filas[1][1]:.2f}, "
            f"paso {filas[1][2]:g} m). Dos escaleras en la misma capa"
        )
    cotas = pd.to_numeric(curvas[col], errors="coerce")
    if cotas.isna().any():
        # sale siempre: son curvas que el MDE no va a ver
        print(
            f"Aviso detectar_cota: {int(cotas.isna().sum())} de {len(cotas)} curvas sin cota en "
            f"'{col}': `interpolar_mde` las descarta"
        )
    _avisar_fuera_de_escalera(cotas, col, paso)
    return col, paso


def _avisar_fuera_de_escalera(cotas: pd.Series, col: str, paso: float) -> None:
    """Avisa de cotas que no caen en la escalera o que saltan mas de 2 pasos.

    La regularidad tolera una cota mal capturada (1 salto de 124 en un predio real), y
    esa cota hace un pico falso: una carta real de curvas trae 3302 sobre 2760 con e =
    20, y el HAND llego a 2,982 m. Fuera de escalera = no esta en la fase
    dominante (`cota % paso`), asi que una carta desplazada (1105, 1125...) no
    salta. Un salto de 2 pasos es una curva que falta en un llano y no avisa.
    Sale siempre: es defecto del dato, no reporte.
    """
    v = np.sort(cotas.dropna().unique())
    resto = np.round(v % paso, 3)
    fases, n = np.unique(resto, return_counts=True)
    fuera = resto != fases[n.argmax()]
    salto = np.diff(v, prepend=v[0])
    raros = fuera | (salto > 2 * paso + 1e-3)
    if not raros.any():
        return
    lineas = [
        f"      {v[i]:g} ("
        + (f"salto {salto[i]:g} m desde {v[i - 1]:g}, " if i else "la mas baja, ")
        + f"{int((cotas == v[i]).sum())} entidad(es))"
        + ("  fuera de escalera" if fuera[i] else "")
        for i in np.nonzero(raros)[0][:5]
    ]
    print(
        f"Aviso detectar_cota: {int(raros.sum())} cota(s) de '{col}' fuera de la escalera de "
        f"{paso:g} m o con salto > 2 pasos:\n" + "\n".join(lineas) + "\n"
        "   Si no es un hueco real de la carta, es una curva mal capturada: hace un "
        "pico\n   o un escalón falso en el MDE. Corrígela o quítala antes de "
        "interpolar."
    )


def detectar_campo(gdf: gpd.GeoDataFrame, vocabulario: set[str]) -> str:
    """Columna cuyos valores contienen todo `vocabulario`.

    El nombre de columna cambia con cada capa de origen; las categorías
    legales (p. ej. `{'PERENNE', 'INTERMITENTE'}` de un cauce) no. Declarar
    el vocabulario en vez del nombre de columna es lo que sobrevive a que
    alguien renombre el campo en la siguiente entrega.
    """
    # los valores se comparan en mayúsculas; el vocabulario también
    vocabulario = {str(v).strip().upper() for v in vocabulario}
    for col in gdf.columns:
        if col == gdf.geometry.name:
            continue
        valores = set(gdf[col].astype(str).str.strip().str.upper())
        if vocabulario <= valores:
            if _mostrar():
                print(f"detectar_campo: '{col}' (contiene {sorted(vocabulario)})")
            return col
    raise ValueError(
        f"ninguna columna contiene {sorted(vocabulario)}; columnas: {list(gdf.columns)}"
    )


def listar_capas(ruta: str | PathLike[str]) -> list[str]:
    """Nombres de las capas que hay dentro de un archivo, sin cargar ninguna.

    `cargar` acepta `capa=` desde el principio y no habia forma de saber que
    poner ahi sin abrir el archivo en un SIG. Esto lo cierra: lee solo el
    catalogo, no las entidades, asi que da igual que la capa pese 1 GB.

    Util en GeoPackage (varias capas de verdad) y en GPX, que SIEMPRE lista
    cinco (waypoints, routes, tracks, route_points, track_points) aunque cuatro
    vengan vacias: por eso un GPX de solo tracks leido a secas sale vacio, y por
    eso existen `cargar_waypoints` y `cargar_tracks`.

    Devuelve la lista de nombres. Con `geo.MOSTRAR` imprime tambien el tipo de
    geometria de cada una, que es lo que distingue la capa que buscas de sus
    hermanas vacias.
    """
    _exigir_archivo(ruta, carpeta_ok=True)
    _exigir_vectorial(ruta)
    with _traducir_avisos(), _traducir_errores(ruta):
        info = gpd.list_layers(ruta)
    nombres = [str(n) for n in info["name"]]
    if _mostrar():
        print(f"listar_capas: '{ruta}' {len(nombres)} capa(s)")
        for nombre, tipo in zip(info["name"], info["geometry_type"]):
            print(f"  {nombre} ({tipo or 'sin geometría'})")
    if not nombres:
        print(f"Aviso listar_capas: '{ruta}' no declara ninguna capa")
    return nombres


# Nombres de columna de coordenadas por pares (X, Y), en orden de preferencia.
_PARES_XY = (
    (("x",), ("y",)),
    (("este", "easting"), ("norte", "northing")),
    (("lon", "lng", "long", "longitud", "longitude"), ("lat", "latitud", "latitude")),
)
# Lo que acompaña al nombre: POINT_X (ArcGIS), X_UTM, coord_x, long_dd, Este (m)
_ADORNOS_XY = re.compile(r"\(.*?\)|\[.*?\]|coordenadas?|coord|point|punto|utm|dd|[\W_]")


def _sugerir_xy(campos: list[str]) -> tuple[str | None, str | None]:
    """Columnas X e Y por su nombre; None en la que no se reconoce.

    Primero el nombre exacto y luego con adornos (`POINT_X`), siempre en
    pareja: `LON, POINT_X, POINT_Y` da las dos de ArcGIS y no una de cada una.
    `E` y `N` solas no dicen nada (`N` suele ser un conteo): solo valen juntas.

    Antes que nada, las que añade `guardar` al final: si la capa ya traía campos
    `x`, `y`, esos son atributos viejos y las coordenadas son las suyas.
    """
    cola = campos[:-1] if campos[-1:] == ["Z"] else campos
    if cola[-2:] == ["X", "Y"]:
        return "X", "Y"
    if cola[-2:] == ["LAT", "LON"]:
        return "LON", "LAT"
    exactos: dict[str, str] = {}
    limpios: dict[str, str] = {}
    for c in campos:
        exactos[c.strip().lower()] = c  # la última, por lo mismo: `x, y, X, Y, nota`
        # `N°` no es una N con adornos: es el número de fila
        if not re.fullmatch(r"[\W_]*[en][\W_]*", c.lower()):
            limpios.setdefault(_ADORNOS_XY.sub("", c.lower()), c)
    for nombres in (exactos, limpios):
        for xs, ys in (*_PARES_XY, (("e",), ("n",))):
            x = next((nombres[n] for n in xs if n in nombres), None)
            y = next((nombres[n] for n in ys if n in nombres), None)
            if x is not None and y is not None:
                return x, y
    # sin pareja, cada una por su cuenta y solo con el nombre exacto
    x = next((exactos[n] for xs, _ in _PARES_XY for n in xs if n in exactos), None)
    y = next((exactos[n] for _, ys in _PARES_XY for n in ys if n in exactos), None)
    return x, y


# Campos que dan `cargar_waypoints` y `cargar_tracks`, que renombran y quitan los de
# GDAL. Las rutas conservan los suyos.
_CAMPOS_LEIDOS_GPX = {
    "waypoints": ["NAME", "LAYER", "ELEVATION", "time", "sym"],
    "tracks": ["NAME", "LAYER", "gpxx_DisplayColor", "START_TIME", "END_TIME"],
}


def leer_cabecera(ruta: str | PathLike[str], capa: str | None = None) -> dict[str, Any]:
    """Qué hay en un archivo SIN cargar sus entidades: capas, campos, tipo, CRS y conteo.

    Lo primero que necesita una interfaz o un script que recibe archivos de
    fuera, y en una capa estatal de 1 GB cuesta lo mismo que en una de 10 KB.
    `describir` da más (`vacias`, `invalidas`) pero carga la capa entera.

        geo.leer_cabecera("predio.gpkg")
        {"capas": ["linderos", "pozos"], "capa": "linderos",
         "campos": ["CLAVE", "SUP_HA"], "tipos": ["Polygon"],
         "crs": "EPSG:32613", "epsg": 32613, "n": 14}

    - `capa`: la leída; si no se pide, la primera con datos.
    - `capas`: las del archivo si hay más de una; [] si hay una sola. En GPX
      y KML/KMZ solo cuentan las que traen datos: un GPX siempre declara cinco,
      y un KML, sus carpetas vacías. Pedir una vacía con `capa=` sí se puede.
    - `campos`: los que da el lector de cada formato (en GPX, `cargar_gpx`), sin la
      geometría.
    - `tipos`: familias sin "Multi" (`Point`, `LineString`, `Polygon`), o
      None si la capa está vacía. KML y capas mixtas no declaran el tipo y se
      leen SOLO las geometrías; un tipo sin familia (`GeometryCollection`)
      sale tal cual.
    - `crs`: texto corto (`EPSG:32613`, o el nombre si no tiene código); None
      si el archivo no trae.
    - `extension`: `(xmin, ymin, xmax, ymax)` en las unidades del archivo,
      None si está vacía. Sin CRS es la única pista: |x| <= 180 y |y| <= 90
      es "en grados", el mismo criterio que `columnas_lon`/`columnas_lat`.

    Con un .csv o .xlsx lee una muestra de 200 filas con el mismo lector que
    `cargar_puntos`, así que la cabecera y la carga no discrepan. Ahí `tipos`
    es `["Point"]`, `crs`, `epsg`, `n` y `extension` son None, y suma:

    - `xy`: columnas X e Y sugeridas por nombre (`x`, `este`, `lon`... /
      `y`, `norte`, `lat`..., también `POINT_X`, `X_UTM` o `Este (m)`); None en
      la que no se reconoce, para que la elija el usuario.
      Un .csv con columna `WKT` y sin X/Y reconocidas no es una tabla sino una
      capa, como la lee `cargar`: trae sus `tipos` y su `extension`, y NO trae
      `xy`. Si ningún WKT se puede leer, vuelve a ser tabla.
    - `columnas_lon` / `columnas_lat`: numéricas con |valor| <= 180 / <= 90
      en la muestra. "En grados" es `x in columnas_lon and y in columnas_lat`.
      ponytail: es solo un rango; una malla local de valores chicos también
      pasa. Mirar la columna contigua si llega a confundir.
    """
    _exigir_archivo(ruta, carpeta_ok=True)
    _exigir_vectorial(ruta)
    ext = os.path.splitext(str(ruta))[1].lower()
    if ext in _EXT_TABLA | {".xls"}:
        tabla = _cabecera_tabla(ruta)
        con_wkt = any(c.strip().lower() == "wkt" for c in tabla["campos"])
        if (
            ext != ".csv"
            or None not in tabla["xy"]
            or not con_wkt
            or _es_utf16(ruta)  # GDAL no lo entiende
        ):
            return _reportar_tabla(ruta, tabla)
        # sin X/Y y con columna WKT es una capa, y así la lee `cargar`: sigue abajo

    from pyogrio import read_dataframe, read_info  # ya viene con geopandas

    with _traducir_avisos(), _traducir_errores(ruta):
        nombres = [str(n) for n in gpd.list_layers(ruta)["name"]]
    # un KML remoto no: ahí contar abre el archivo una vez por carpeta
    if ext == ".gpx" or (ext in _EXT_KML and len(nombres) > 1 and not _es_remota(ruta)):
        con_datos = list(_capas_con_datos(ruta))
        capas = con_datos if len(con_datos) > 1 else []
        capa = capa or next(iter(con_datos), None)
        if capa is None and ext != ".gpx":  # todas las carpetas vacías
            capa = nombres[0]
    else:
        capas = nombres if len(nombres) > 1 else []
        if capa is None and capas:  # la primera con datos, como `cargar`
            capa = next(iter(_capas_con_datos(ruta)), None)
        capa = capa or (nombres[0] if nombres else None)
    if capa is not None and capa not in nombres:
        raise ValueError(f"'{ruta}' no tiene la capa '{capa}'; capas: {nombres}")
    with _traducir_avisos(), _traducir_errores(ruta):
        info = read_info(
            ruta,
            layer=capa,
            force_feature_count=True,
            force_total_bounds=True,
            **_codificacion(ruta),
        )
        n = int(info["features"])
        # None = tabla sin columna de geometría; KML o capa mixta dicen "Unknown"
        declarado = info["geometry_type"]
        tipos = {f for f in ("Point", "LineString", "Polygon") if f in (declarado or "")}
        if not tipos and n and declarado is not None:  # el driver no lo declara
            geoms = read_dataframe(ruta, layer=capa, columns=[], **_codificacion(ruta))
            tipos = set(geoms.geom_type.dropna().str.replace("Multi", "", regex=False))
    if ext == ".csv" and not tipos:
        # ningún WKT válido, sin filas, o con línea `sep=;`, que GDAL no salta:
        # solo queda elegir X e Y
        return _reportar_tabla(ruta, tabla)
    campos = [str(c) for c in info["fields"]]
    if ext == ".gpx":
        campos = list(_CAMPOS_LEIDOS_GPX.get(capa, campos))
    if ext in (".kml", ".kmz") and n:
        # El esquema de LIBKML trae id, timestamp, tessellate... y la tabla de
        # ArcGIS como un solo texto; los campos son los que da `cargar`.
        # LIBKML ya parsea el KML entero para read_info: leerlo cuesta igual.
        # _leer y no cargar: los tipos mezclados ya van en `tipos`, sin aviso
        geoms = _leer(ruta, capa=capa)
        campos = [str(c) for c in geoms.columns if c != geoms.geometry.name]
    crs = CRS.from_user_input(info["crs"]) if info["crs"] else None
    if _prj_ajeno(ruta):
        crs = None
    limites = info.get("total_bounds")
    extension = (
        tuple(float(v) for v in limites)
        if n and limites is not None and np.isfinite(limites).all()
        else None
    )
    cabecera = {
        "capas": capas,
        "capa": capa,
        "campos": campos,
        "tipos": sorted(tipos) or None,
        "crs": _crs_corto(crs) if crs is not None else None,
        "epsg": crs.to_epsg() if crs is not None else None,
        "n": n,
        "extension": extension,
    }
    if _mostrar():
        print(
            f"leer_cabecera: '{ruta}' capa {capa} | {n} entidades | tipos "
            f"{cabecera['tipos']} | CRS {cabecera['crs']}"
        )
    return cabecera


def _cabecera_tabla(ruta: str | PathLike[str]) -> dict[str, Any]:
    """La parte de `leer_cabecera` para .csv / .xlsx: muestra de 200 filas."""
    muestra = _leer_tabla(ruta, nrows=200)
    campos = list(muestra.columns)
    x, y = _sugerir_xy(campos)
    lon, lat = set(), set()
    for c in campos:
        v = _a_numero(muestra[c]).dropna()
        if len(v) and v.abs().max() <= 180:
            lon.add(c)
            if v.abs().max() <= 90:
                lat.add(c)
    return {
        "capas": [],
        "capa": None,
        "campos": campos,
        "tipos": ["Point"],
        "crs": None,
        "epsg": None,
        "n": None,
        "extension": None,
        "xy": (x, y),
        "columnas_lon": lon,
        "columnas_lat": lat,
    }


def _reportar_tabla(ruta: str | PathLike[str], tabla: dict[str, Any]) -> dict[str, Any]:
    """`tabla` tal cual, con el reporte de `leer_cabecera`."""
    if _mostrar():
        x, y = tabla["xy"]
        print(
            f"leer_cabecera: '{ruta}' tabla | campos {tabla['campos']} | "
            f"xy sugeridas {x}, {y}"
        )
    return tabla


def describir(objeto: Any, capa: str | None = None) -> dict[str, Any]:
    """Ficha de una capa: CRS, extension, entidades, campos, nulos y geometria rota.

    Acepta un GeoDataFrame ya cargado o la ruta de un archivo (que carga con
    `cargar`, en silencio). Es lo primero que se hace con cartografia que llega
    de fuera.

    Las tres cifras que no da `print(gdf)` y son las que muerden:

        unidades     'metro' o 'grado'. Un CRS geografico convierte cualquier
                     superficie y cualquier buffer en un numero sin sentido, y
                     el aviso llega funcion por funcion, tarde. Por eso aqui
                     sale como AVISO y no como la palabra 'degree' entre otros
                     diez campos: un adjetivo impreso no adelanta nada.
        vacias       geometrias nulas o vacias, que sobreviven a un guardado y
                     revientan tres pasos despues (ver `limpiar_vacias`).
        invalidas    auto-intersecciones; lo que `reparar_geometrias` arregla.

    Devuelve el dict con todo (`n`, `tipos`, `crs`, `epsg`, `unidades`,
    `extension`, `campos`, `nulos`, `vacias`, `invalidas`) para poder afirmarlo
    en un script; `geo.MOSTRAR` solo decide si ademas se imprime.
    """
    if isinstance(objeto, (str, PathLike)):
        gdf = _callado(cargar)(objeto, capa=capa)
        origen = str(objeto)
    else:
        gdf = objeto
        origen = str(gdf.attrs.get("ruta", "capa en memoria"))

    geom = gdf.geometry.name
    hueca = gdf.geometry.is_empty | gdf.geometry.isna()
    vacias = int(hueca.sum())
    ficha: dict[str, Any] = {
        "origen": origen,
        "n": len(gdf),
        "tipos": sorted({str(t) for t in gdf.geom_type.dropna().unique()}),
        "crs": str(gdf.crs) if gdf.crs is not None else None,
        "epsg": gdf.crs.to_epsg() if gdf.crs is not None else None,
        "unidades": gdf.crs.axis_info[0].unit_name if gdf.crs is not None else None,
        "extension": tuple(gdf.total_bounds) if len(gdf) else None,
        "campos": {c: str(gdf[c].dtype) for c in gdf.columns if c != geom},
        "nulos": {c: int(gdf[c].isna().sum()) for c in gdf.columns if c != geom},
        "vacias": vacias,
        # las huecas se excluyen del conteo de invalidas, y no es simetria: una
        # vacia se BORRA (`limpiar_vacias`) y una invalida se REPARA
        # (`reparar_geometrias`). Ademas `is_valid` no las trata igual entre si
        # (nula -> False, poligono vacio -> True), asi que restarlas al final
        # daria un conteo negativo en cuanto hay un vacio en vez de un nulo.
        "invalidas": int((~gdf.geometry.is_valid & ~hueca).sum()),
    }
    if _mostrar():
        print(f"describir: '{origen}'")
        print(f"  entidades  {ficha['n']} | tipo {', '.join(ficha['tipos']) or '(nada)'}")
        # El nombre y el codigo, NO el WKT: una capa estatal sin codigo EPSG
        # (Lambert ITRF92 en WKT suelto) son 700 caracteres en una linea que
        # entierran el unico dato accionable, que es que no tiene codigo. El WKT
        # entero sigue en ficha['crs'] para quien lo necesite.
        if gdf.crs is None:
            print(f"  CRS        (ninguno) | unidades: {ficha['unidades']}")
        else:
            codigo = f"EPSG:{ficha['epsg']}" if ficha["epsg"] else "SIN codigo EPSG"
            print(
                f"  CRS        {gdf.crs.name} ({codigo}) | unidades: {ficha['unidades']}"
            )
        if ficha["extension"] is not None:
            x0, y0, x1, y1 = ficha["extension"]
            print(f"  extensión  ({x0:.2f}, {y0:.2f}) - ({x1:.2f}, {y1:.2f})")
        print(f"  campos     {len(ficha['campos'])}")
        for col, tipo in ficha["campos"].items():
            nulos = ficha["nulos"][col]
            aviso = f"  <- {nulos} nulos" if nulos else ""
            print(f"    {col}: {tipo}{aviso}")
        if vacias or ficha["invalidas"]:
            print(
                f"Aviso describir: {vacias} geometrías vacías, {ficha['invalidas']} "
                "inválidas (limpiar_vacias / reparar_geometrias)"
            )
    if gdf.crs is None:
        print("Aviso describir: capa sin CRS; no podrás reproyectar ni medir áreas")
    elif gdf.crs.is_geographic:
        # El docstring dice que las unidades son de las tres que muerden porque
        # "el aviso llega funcion por funcion, tarde", y esta funcion existe para
        # darlo temprano. Imprimir la palabra 'degree' entre otros diez campos no
        # es darlo: un adjetivo no es un aviso.
        print(
            f"Aviso describir: CRS GEOGRÁFICO (unidades '{ficha['unidades']}'). Cualquier "
            "superficie, longitud, buffer o distancia sale en grados y NO "
            "significa nada; reproyecta a UTM antes de medir (detectar_utm)"
        )
    return ficha
