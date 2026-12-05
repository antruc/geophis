"""Rutas de archivo: comprobarlas antes de abrir o escribir, y los errores de GDAL en español.

Aquí y no en archivo.py porque raster.py también abre y escribe archivos, y
las dos están en la misma capa: no pueden importarse entre sí.
"""

import difflib
import errno
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from os import PathLike
from typing import Any

import geopandas as gpd
from pyogrio.errors import DataLayerError  # ya viene con geopandas


_DISCO_LLENO = (
    "no queda espacio en el disco para escribir '{ruta}': libera espacio o "
    "guarda en otra unidad"
)

# OSError de Python por NÚMERO y no por texto: en Windows un [WinError 112]
# llega en el idioma del sistema y el texto no se encuentra; el errno es el
# mismo en Windows, Linux y macOS. Un solo argumento al reemitir: con
# OSError(errno, texto) el mensaje empieza con [Errno 28] y _prefijar no lo toca.
_ERRNO_ES = {
    errno.ENOSPC: _DISCO_LLENO,
    # Windows da EACCES (ya cubierto por "Permission denied"); esto es Linux y
    # macOS, que monta de solo lectura los USB en NTFS
    errno.EROFS: "'{ruta}' está en una unidad de solo lectura: guarda en otra carpeta",
}

_LARGA = (
    "la ruta de '{ruta}' es demasiado larga para Windows (260 caracteres o "
    "más): usa una carpeta más corta, p. ej. C:\\SIG"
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
    "Permission denied": (
        PermissionError,
        "sin permiso sobre '{ruta}': la carpeta es de solo lectura o el archivo "
        "está abierto en otro programa; ciérralo y repite",
    ),
    "Attempt to write non-": (
        ValueError,
        "'{ruta}' admite un solo tipo de geometría y la capa los mezcla: separa "
        "cada tipo en su archivo o guarda en .gpkg.\n"
        "   Haz: gdf[gdf.geom_type == 'Polygon']",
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
}


@contextmanager
def _traducir_errores(ruta: Any) -> Iterator[None]:
    """Reemite en español los errores conocidos de GDAL; el resto pasa tal cual."""
    try:
        yield
    except Exception as e:
        texto = str(e)
        if isinstance(e, OSError) and e.errno in _ERRNO_ES:
            raise type(e)(_ERRNO_ES[e.errno].format(ruta=ruta)) from e
        if _es_larga(ruta) and (
            isinstance(e, FileNotFoundError) or "No such file or directory" in texto
        ):
            raise FileNotFoundError(_LARGA.format(ruta=ruta)) from e
        for clave, (tipo, es) in _ERRORES_ES.items():
            if clave in texto:
                raise tipo(es.format(ruta=ruta)) from e
        # uno desconocido de pyogrio sale en español; el detalle de GDAL al final
        if isinstance(e, DataLayerError):  # FeatureError hereda de esta
            raise ValueError(f"GDAL no pudo con '{ruta}': {texto}") from e
        raise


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


def _es_larga(ruta: Any) -> bool:
    """True si Windows no puede abrir `ruta` por larga.

    Sin LongPathsEnabled, Windows no abre rutas de 260 caracteres o más y lo
    reporta como ENOENT, igual que un archivo que no existe. Linux y macOS
    tienen su propio error (ENAMETOOLONG), que no se confunde.
    """
    return (
        _WINDOWS
        and not _es_remota(ruta)
        and len(os.path.abspath(str(ruta))) >= 260
        and not _largas_activas()
    )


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
            n for n in os.listdir(ruta)
            if n.lower().endswith(".shp") and os.path.getsize(os.path.join(ruta, n)) >= 100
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
