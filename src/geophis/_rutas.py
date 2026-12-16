"""Rutas de archivo: comprobarlas antes de abrir o escribir, y los errores de GDAL en español.

Aquí y no en archivo.py porque raster.py también abre y escribe archivos, y
las dos están en la misma capa: no pueden importarse entre sí.
"""

import difflib
import errno
import os
import re
import shutil
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from os import PathLike
from typing import Any

import geopandas as gpd
from pyogrio.errors import DataLayerError, DataSourceError  # ya viene con geopandas


_DISCO_LLENO = (
    "no queda espacio en el disco para escribir '{ruta}': libera espacio o "
    "guarda en otra unidad"
)

_SIN_PERMISO = (
    "sin permiso sobre '{ruta}': la carpeta es de solo lectura o el archivo "
    "está abierto en otro programa; ciérralo y repite"
)

# OSError de Python por NÚMERO y no por texto: en Windows un [WinError 112]
# llega en el idioma del sistema y el texto no se encuentra; el errno es el
# mismo en Windows, Linux y macOS. Un solo argumento al reemitir: con
# OSError(errno, texto) el mensaje empieza con [Errno 28] y _prefijar no lo toca.
_ERRNO_ES = {
    errno.ENOSPC: _DISCO_LLENO,
    # un archivo abierto en otro programa da [WinError 32] en el idioma de
    # Windows, sin "Permission denied" en el texto; el errno sí es EACCES
    errno.EACCES: _SIN_PERMISO,
    # Linux y macOS, que montan de solo lectura los USB en NTFS (Windows da EACCES)
    errno.EROFS: "'{ruta}' está en una unidad de solo lectura: guarda en otra carpeta",
}

_DANADO = (
    "'{ruta}' no se puede leer entero, casi siempre porque está dañado o incompleto: "
    "expórtalo o descárgalo de nuevo"
)

_ENTERO_GRANDE = (
    "'{ruta}': un campo trae enteros de 19 cifras o más, que no caben en el "
    "formato: pásalo a texto.\n"
    "   Haz: cambiar_tipo(gdf, campo, 'texto')"
)

_LARGA = (
    "la ruta de '{ruta}' es demasiado larga para Windows (260 caracteres al "
    "leer, unos 250 al guardar): usa una carpeta más corta, p. ej. C:\\SIG"
)

# Errores de GDAL (pyogrio y rasterio, en inglés): fragmento -> (tipo, texto ES).
# Se buscan por TEXTO y no por clase: la clase cambia según el motor (pyogrio,
# fiona, rasterio) y el texto es de GDAL, el mismo debajo de los tres.
_ERRORES_ES = {
    "not recognized as being in a supported file format": (
        ValueError,
        "'{ruta}' no es un formato que se pueda leer, o el archivo está dañado "
        "o incompleto (un .shp necesita su .shx y su .dbf al lado)",
    ),
    "Ungridded dataset": (
        ValueError,
        "'{ruta}' no es una malla: los puntos no están a paso fijo, fila por fila. "
        "Es una nube de puntos suelta, y geophis no la convierte en MDE.\n"
        "   Haz: genera antes el ráster de terreno en tu SIG, o usa el .xyz en "
        "malla del proveedor",
    ),
    "Permission denied": (PermissionError, _SIN_PERMISO),
    "Attempt to write non-": (
        ValueError,
        "'{ruta}' admite un solo tipo de geometría y la capa los mezcla: separa "
        "cada tipo en su archivo o guarda en .gpkg.\n"
        "   Haz: separar_multipartes(gdf), si mezcla puntos y multipuntos",
    ),
    "point array must contain": (
        ValueError,
        "'{ruta}' tiene una línea de un solo punto y no se puede leer.\n"
        "   Haz: en un GPX, cargar_gpx(ruta, capa='tracks'), que omite solo ese tramo",
    ),
    "No such file or directory": (FileNotFoundError, "no existe el archivo '{ruta}'"),
    # ponytail: un GeoTIFF que llena el disco da "Write error at scanline" de
    # libtiff, sin errno ni este texto, y sale tal cual
    "No space left on device": (OSError, _DISCO_LLENO),
    "database or disk is full": (OSError, _DISCO_LLENO),  # SQLite, en un .gpkg
    # LIBKML: sin esto el error vuelca la entidad entera, cientos de caracteres
    "Cannot translate feature": (
        ValueError,
        "'{ruta}': el formato no pudo escribir una geometría, casi siempre un "
        "polígono inválido (que se cruza a sí mismo o casi sin ancho); corrígelo "
        "en el SIG o guarda en .gpkg.\n"
        "   Haz: reparar_geometrias(gdf) antes de guardar",
    ),
    "UNIQUE constraint failed": (
        ValueError,
        "'{ruta}': la columna 'fid' (o 'FID') tiene valores repetidos y un .gpkg la usa como "
        "identificador único de cada fila: cámbiale el nombre.\n"
        "   Haz: renombrar_campos(gdf, {{'fid': 'ID'}})",
    ),
    "Error adding field": (
        ValueError,
        "'{ruta}' no admite el campo '{campo}': un .gpkg no distingue mayúsculas en "
        "los nombres ('x' y 'X' chocan), reserva 'geom' y solo acepta 'fid' con "
        "enteros sin huecos; cámbiale el nombre. En un .shp caben 255 campos.\n"
        "   Haz: renombrar_campos(gdf, {{'{campo}': '{campo}_1'}})",
    ),
    "Geometry extent outside": (  # GeoJSON, que va siempre en grados
        ValueError,
        "'{ruta}': hay coordenadas fuera del rango de longitud y latitud: la capa "
        "tiene mal asignado el CRS",
    ),
    "non-finite values": (
        ValueError,
        "'{ruta}': hay coordenadas infinitas o que no son un número: corrígelas en "
        "el archivo de origen",
    ),
    "failed on DBF file": (ValueError, _DANADO),
    "disk image is malformed": (ValueError, _DANADO),  # SQLite, en un .gpkg
    # UnicodeDecodeError ES un ValueError: una interfaz lo mostraría en inglés
    "codec can't decode": (
        ValueError,
        "'{ruta}' tiene texto que no está en la codificación que declara (en un .shp, "
        "la de su .cpg), o está dañado: ábrelo en el SIG con la codificación correcta, "
        "casi siempre windows-1252, y expórtalo de nuevo",
    ),
    "field type is not supported": (
        ValueError,
        "'{ruta}': un campo es de un tipo que el formato no guarda (una duración, "
        "p. ej.): pásalo a texto o a número.\n"
        "   Haz: cambiar_tipo(gdf, campo, 'texto')",
    ),
    "int too big to convert": (ValueError, _ENTERO_GRANDE),
    # el mismo error de Python en Linux, donde el entero de C mide distinto
    "int too large to convert": (ValueError, _ENTERO_GRANDE),
    "cannot contain duplicated column names": (
        ValueError,
        "'{ruta}': la capa tiene dos campos con el mismo nombre: cámbiale el nombre "
        "a uno.\n"
        "   Haz: gdf.columns = [...], con un nombre distinto para cada campo",
    ),
}


@contextmanager
def _traducir_errores(ruta: Any, aparte: bool = False) -> Iterator[None]:
    """Reemite en español los errores conocidos de GDAL; el resto pasa tal cual.

    `aparte`: la escritura va por `_escribir_aparte` (ver `_es_larga`).
    """
    try:
        yield
    except Exception as e:
        texto = str(e)
        if isinstance(e, OSError) and e.errno in _ERRNO_ES:
            raise type(e)(_ERRNO_ES[e.errno].format(ruta=ruta)) from e
        if _es_larga(ruta, aparte) and (
            isinstance(e, FileNotFoundError) or "No such file or directory" in texto
        ):
            raise FileNotFoundError(_LARGA.format(ruta=ruta)) from e
        for clave, (tipo, es) in _ERRORES_ES.items():
            if clave in texto:
                campo = re.search(r"field '(.*)' to layer", texto)
                nombre = campo[1] if campo else ""
                raise tipo(es.format(ruta=ruta, campo=nombre)) from e
        # pyogrio pide la primera capa de un archivo que no tiene ninguna (KML vacío)
        if isinstance(e, IndexError) and "index 0 is out of" in texto and not aparte:
            raise ValueError(
                f"'{ruta}' no tiene ninguna capa: está vacío o no trae datos geográficos"
            ) from e
        # al leer, GDAL reconoce el formato pero no abre el archivo. Sin `Haz:` (el
        # arreglo no es código) y sin el texto en inglés, que queda en `e.original`
        if isinstance(e, DataSourceError) and not aparte:
            raise ValueError(
                f"'{ruta}' no se pudo abrir, casi siempre porque está dañado o "
                "incompleto: expórtalo o descárgalo de nuevo"
            ) from e
        # uno desconocido de pyogrio sale en español; el detalle de GDAL al final
        if isinstance(e, DataLayerError):  # FeatureError hereda de esta
            raise ValueError(f"GDAL no pudo con '{ruta}': {texto}") from e
        raise


# Archivos que forman un mismo dato: al reemplazarlo se va el juego entero, si
# no un .tif.aux.xml viejo da estadísticas de otro raster. ArcGIS (.sbn, .fix,
# .atx...) y QGIS (.qix, .qmd) dejan índices junto al .shp: con un .sbn
# desfasado ArcGIS oculta entidades, y un .prj viejo daría CRS a una capa que
# no lo tiene. Fuera el *.sr.lock: es ArcGIS abierto.
_JUEGO = {
    ".shp": {
        ".shp",
        ".shx",
        ".dbf",
        ".prj",
        ".cpg",
        ".qix",
        ".sbn",
        ".sbx",
        ".fbn",
        ".fbx",
        ".fix",
        ".atx",
        ".ain",
        ".aih",
        ".idm",
        ".ind",
        ".ixs",
        ".mxs",
        ".qmd",
        ".shp.xml",
    },
    ".tab": {".tab", ".dat", ".map", ".id", ".ind"},
    ".gml": {".gml", ".xsd", ".gfs"},
    ".tif": {".tif", ".tif.aux.xml", ".tif.ovr", ".tfw"},
    ".tiff": {".tiff", ".tiff.aux.xml", ".tiff.ovr", ".tfw"},
    ".png": {".png", ".png.aux.xml"},
}

# GDAL añade la capa a lo que ya hay: `guardar` sobre un .gpkg deja las demás
# capas. Se copia el anterior al temporal para no perderlas.
_MULTICAPA = {".gpkg", ".kml"}


def _gemelos(carpeta: str, base: str, ext: str) -> list[str]:
    """Otros archivos que solo difieren de `base` + `ext` en las mayúsculas de la extensión.

    En Linux `predio.KML` y `predio.kml` son dos archivos. Se le pregunta al disco
    y no al sistema: una USB en Linux y casi todo macOS no los distinguen.
    """
    nombres = os.listdir(carpeta)
    pedido = base + ext
    if pedido not in nombres and os.path.exists(os.path.join(carpeta, pedido)):
        return []  # existe con otras mayúsculas: este disco no distingue
    # GDAL escribe `.shp` aunque se pida `.SHP`: también es el archivo pedido
    propios = {pedido, base + ".shp"}
    return [
        n
        for n in nombres
        if n not in propios
        and n.startswith(base)
        and n[len(base) :].lower() == ext.lower()
    ]


def _exigir_sin_gemelos(carpeta: str, base: str, ext: str) -> None:
    """Falla si `CAPA.SHP` está junto a la `CAPA.shp` que se va a escribir.

    Compartirían .dbf y .prj: reemplazarlos dañaría la otra capa. Un formato de un
    solo archivo no comparte nada y los dos caben en la carpeta.
    """
    if ext.lower() in _JUEGO and (otros := _gemelos(carpeta, base, ext)):
        raise FileExistsError(
            f"ya existe '{otros[0]}' en '{carpeta}' y '{base}{ext}' usaría sus mismos "
            "archivos auxiliares: guarda con otro nombre o en otra carpeta"
        )


def _juego(carpeta: str, base: str, ext: str) -> list[str]:
    """Nombres en `carpeta` que forman el dato `base` + `ext`.

    El nombre se compara como lo hace el sistema (`normcase`): en Linux
    `RIOS.tif` es otro archivo que `rios.tif` y no se toca. La extensión de los
    compañeros, sin mayúsculas: GDAL toma `CAPA.SHX` como el de `CAPA.shp` en
    todos. La principal sí las distingue si el disco lo hace (`_gemelos`).
    """
    ajenos = _gemelos(carpeta, base, ext)
    ext = ext.lower()
    sufijos = _JUEGO.get(ext, {ext})
    nombres = []
    for nombre in os.listdir(carpeta):
        if os.path.normcase(nombre[: len(base)]) != os.path.normcase(base):
            continue
        resto = nombre[len(base) :].lower()
        if not resto.startswith("."):
            continue
        # .atx de ArcGIS va por campo: capa.CAMPO.atx
        atx = ext == ".shp" and resto.endswith(".atx") and resto.count(".") == 2
        if (resto in sufijos or atx) and nombre not in ajenos:
            nombres.append(nombre)
    return nombres


def _reemplazar(nuevo: str, carpeta: str, viejos: list[str]) -> None:
    """Pone en `carpeta` los archivos de `nuevo` en lugar de `viejos`.

    `nuevo` está en la misma unidad que `carpeta`: todo son renombres, que no
    piden espacio libre. Los viejos se apartan primero dentro de `nuevo` (que
    después se borra con todo) y, si algo falla a medio camino (un .dbf
    abierto en ArcGIS), cada archivo vuelve a su sitio (`_deshacer`): no queda
    un dato a medias ni el .shp nuevo con el .dbf viejo.
    """
    archivos = os.listdir(nuevo)
    apartado = os.path.join(nuevo, "~anterior")
    os.mkdir(apartado)
    apartados: list[str] = []
    puestos: list[str] = []
    try:
        for nombre in viejos:
            os.replace(os.path.join(carpeta, nombre), os.path.join(apartado, nombre))
            apartados.append(nombre)
        for nombre in archivos:
            os.replace(os.path.join(nuevo, nombre), os.path.join(carpeta, nombre))
            puestos.append(nombre)
    except OSError:
        _deshacer(nuevo, carpeta, apartados, puestos)
        raise


def _deshacer(nuevo: str, carpeta: str, apartados: list[str], puestos: list[str]) -> None:
    """Devuelve los anteriores a `carpeta` y quita los nuevos que ya estaban puestos.

    Un archivo a la vez y sin cortarse: si uno no vuelve (Defender analiza el
    nuevo que tendría que pisar), los demás sí. Los anteriores van primero y
    pisan a los nuevos del mismo nombre. Lo que no volvió sale de `nuevo`,
    que se borra al terminar, y un aviso dice dónde quedó.
    """
    apartado = os.path.join(nuevo, "~anterior")
    sin_volver = []
    for nombre in apartados:
        try:
            os.replace(os.path.join(apartado, nombre), os.path.join(carpeta, nombre))
        except OSError:
            sin_volver.append(nombre)
    # un nuevo cuyo anterior no volvió también se retira: mejor un dato que se
    # ve roto (sin .shp) que el .shp nuevo con el .dbf viejo, que abre sin error
    vueltos = {os.path.normcase(n) for n in apartados if n not in sin_volver}
    sobran = []
    for nombre in puestos:
        if os.path.normcase(nombre) in vueltos:
            continue  # ya lo pisó el anterior
        try:
            os.replace(os.path.join(carpeta, nombre), os.path.join(nuevo, nombre))
        except OSError:
            sobran.append(nombre)
    if sin_volver:
        rescate = nuevo + "-anterior"
        os.replace(apartado, rescate)
        print(
            f"Aviso: no se pudo devolver {sin_volver} a '{carpeta}'; el anterior "
            f"está en '{rescate}': cópialo de ahí"
        )
    if sobran:
        print(f"Aviso: en '{carpeta}' quedaron {sobran} del archivo nuevo: bórralos")


@contextmanager
def _escribir_aparte(ruta: Any) -> Iterator[str]:
    """Ruta donde escribir `ruta` sin tocar la anterior hasta el final.

        with _escribir_aparte(ruta) as tmp:
            gdf.to_file(tmp)

    Se escribe en una carpeta temporal dentro de la carpeta destino, con el
    mismo nombre (GDAL nombra la capa por él). Solo si la escritura termina, el
    archivo nuevo y sus compañeros toman el lugar de los anteriores. Si el
    disco se llena o el archivo está abierto en otro programa, el anterior
    queda como estaba. Los errores salen en español (`_traducir_errores`).

    No en %TEMP%: en otra unidad el último paso sería una copia que puede
    llenar el disco a medias; en la misma son renombres, que no piden espacio.
    Un .gpkg o .kml que ya existe se copia antes, y la copia sí pide espacio
    para los dos.
    """
    if _es_remota(ruta):
        with _traducir_errores(ruta):
            yield str(ruta)
        return
    carpeta, nombre = os.path.split(os.path.abspath(str(ruta)))
    base, ext = os.path.splitext(nombre)
    with _traducir_errores(ruta, aparte=True):
        temporal = tempfile.TemporaryDirectory(
            prefix="~", dir=carpeta, ignore_cleanup_errors=True
        )
        try:
            with temporal as tmp:
                _exigir_sin_gemelos(carpeta, base, ext)
                destino = os.path.join(tmp, nombre)
                if ext.lower() in _MULTICAPA and os.path.exists(ruta):
                    _exigir_cerrado(ruta)
                    shutil.copy2(ruta, destino)
                yield destino
                _reemplazar(tmp, carpeta, _juego(carpeta, base, ext))
        finally:
            # un archivo que otro programa (Defender, OneDrive) tenía abierto:
            # dentro puede ir el anterior, así que se dice y no se deja oculto
            if os.path.exists(temporal.name):
                print(
                    f"Aviso: no se pudo borrar la carpeta temporal '{temporal.name}': bórrala"
                )


def _exigir_cerrado(ruta: Any) -> None:
    """Falla si un .gpkg tiene su -wal o -journal al lado: está abierto (QGIS) o a medias.

    Esos archivos guardan cambios que aún no están en el .gpkg y la copia no los
    lleva. En Windows el renombre ya fallaría; en Linux y macOS no, y el -wal
    viejo quedaría junto al .gpkg nuevo, al que SQLite podría aplicarlo.
    """
    for sufijo in ("-wal", "-journal"):
        if os.path.exists(f"{ruta}{sufijo}"):
            raise PermissionError(
                f"'{ruta}' está abierto en otro programa o se cerró a medias (hay "
                f"un '{os.path.basename(str(ruta))}{sufijo}' al lado): ciérralo en "
                "QGIS o ArcGIS, o ábrelo y ciérralo una vez, y repite"
            )


def _es_remota(ruta: Any) -> bool:
    """URL o ruta virtual de GDAL (/vsis3/, /vsizip/...): no está en el disco."""
    return "://" in str(ruta) or str(ruta).startswith("/vsi")


_WINDOWS = os.name == "nt"


def _largas_activas() -> bool:
    """True si este proceso de Windows abre rutas de 260 caracteres o más (LongPathsEnabled)."""
    try:
        import ctypes

        f = ctypes.windll.ntdll.RtlAreLongPathsEnabled
        f.restype = ctypes.c_ubyte  # BOOLEAN de un byte: con int se leen bytes basura
        return bool(f())
    except (AttributeError, OSError):  # Windows anterior a 10 versión 1607
        return False


def _es_larga(ruta: Any, aparte: bool = False) -> bool:
    """True si Windows no puede abrir `ruta` por larga.

    Sin LongPathsEnabled, Windows no abre rutas de 260 caracteres o más y lo
    reporta como ENOENT, igual que un archivo que no existe. Linux y macOS
    tienen su propio error (ENAMETOOLONG), que no se confunde.

    `aparte`: se escribe por `_escribir_aparte`, que pone `\\~xxxxxxxx` (10
    caracteres) entre carpeta y nombre, y una carpeta nueva no pasa de 248.
    """
    if not _WINDOWS or _es_remota(ruta):
        return False
    absoluta = os.path.abspath(str(ruta))
    if aparte:
        larga = len(absoluta) + 10 >= 260 or len(os.path.dirname(absoluta)) + 10 >= 248
    else:
        larga = len(absoluta) >= 260
    return larga and not _largas_activas()


def _exigir_tipo_ruta(ruta: Any, que: str) -> None:
    """Falla claro si `ruta` no es texto: el error de os.path no dice qué falta."""
    if isinstance(ruta, (str, PathLike)):
        return
    pista = ""
    if isinstance(ruta, gpd.GeoDataFrame):
        pista = ": es una capa ya cargada, pásala directo a la función que la usa"
    elif type(ruta).__name__ == "Affine":
        pista = ": es el transform, revisa el orden de los argumentos"
    raise ValueError(f"{que} debe ser texto; llegó {type(ruta).__name__}{pista}")


def _exigir_archivo(ruta: Any, carpeta_ok: bool = False) -> None:
    """Falla en español si `ruta` no es un archivo que exista.

    `carpeta_ok` deja pasar una carpeta (una File Geodatabase .gdb es una). Si el
    archivo no está, propone los nombres parecidos de esa carpeta: la causa más
    común es una errata o la extensión, y la segunda una ruta relativa que se
    busca desde otra carpeta, por eso se muestra la ruta absoluta.
    """
    _exigir_tipo_ruta(ruta, "la ruta")
    if not str(ruta).strip():
        raise ValueError("ruta vacía: falta el nombre del archivo")
    if _es_remota(ruta):
        return
    if os.path.isdir(ruta):
        if carpeta_ok:
            _exigir_carpeta_con_capas(ruta)
            return
        raise IsADirectoryError(
            f"'{ruta}' es una carpeta: pasa el archivo de dentro, p. ej. "
            f"os.path.join(r'{ruta}', 'capa.shp')"
        )
    if os.path.exists(ruta):
        return
    if _es_larga(ruta):
        raise FileNotFoundError(_LARGA.format(ruta=ruta))
    absoluta = os.path.abspath(ruta)
    carpeta, nombre = os.path.split(absoluta)
    if not os.path.isdir(carpeta):
        raise FileNotFoundError(
            f"no existe el archivo '{ruta}': no existe la carpeta '{carpeta}'"
        )
    parecidos = difflib.get_close_matches(nombre, os.listdir(carpeta), n=3, cutoff=0.6)
    donde = "" if os.path.isabs(ruta) else f" (se buscó en '{absoluta}')"
    detalle = f"; ¿quisiste decir {parecidos}?" if parecidos else ""
    raise FileNotFoundError(f"no existe el archivo '{ruta}'{donde}{detalle}")


def _exigir_carpeta_con_capas(ruta: Any) -> None:
    """Una carpeta se lee como capas (sus .shp, o una .gdb); sin capas sanas, falla claro.

    GDAL abre una carpeta sin .shp como si no hubiera permiso ("Permission
    denied" en Windows), y una con un .shp roto da un IndexError de pyogrio.
    """
    if str(ruta).rstrip("\\/").lower().endswith(".gdb"):
        return
    try:
        sanas = [
            n
            for n in os.listdir(ruta)
            if n.lower().endswith(".shp")
            and os.path.getsize(os.path.join(ruta, n)) >= 100
        ]
    except OSError:
        sanas = []
    if not sanas:
        raise ValueError(
            f"'{ruta}' es una carpeta sin shapefiles que se puedan leer.\n"
            f"   Haz: pasa el archivo de dentro, p. ej. os.path.join(r'{ruta}', 'capa.shp')"
        )


def _exigir_salida(ruta: Any, extensiones: Iterable[str], que: str = "el archivo") -> str:
    """Comprueba la ruta donde se va a escribir y devuelve su extensión.

    Sin esto, una ruta vacía, una carpeta o una extensión desconocida no fallan
    claro: GDAL crea una CARPETA con un .shp dentro, o un GeoTIFF llamado .png,
    o archivos sin nombre ('.shp') en la carpeta actual.
    """
    _exigir_tipo_ruta(ruta, "la ruta de salida")
    extensiones = sorted(extensiones)
    ejemplo = f"'{que}{extensiones[0]}'"
    texto = str(ruta)
    if not texto.strip():
        raise ValueError(
            f"ruta de salida vacía: falta el nombre del archivo, p. ej. {ejemplo}"
        )
    nombre = os.path.basename(texto.rstrip("/\\"))
    if os.path.isdir(texto) or texto.endswith(("/", "\\")):
        raise IsADirectoryError(
            f"'{ruta}' es una carpeta: añade el nombre del archivo, p. ej. "
            f"os.path.join(r'{ruta}', {ejemplo})"
        )
    raiz, ext = os.path.splitext(nombre)
    ext = ext.lower()
    if not raiz:
        raise ValueError(f"'{ruta}' no tiene nombre de archivo, p. ej. {ejemplo}")
    if ext not in extensiones:
        raise ValueError(
            f"'{ruta}': la extensión '{ext or '(ninguna)'}' no es de {que}; usa una de {extensiones}"
        )
    return ext
