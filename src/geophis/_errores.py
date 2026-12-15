"""La promesa de errores en español, en el único punto por el que pasa toda la API.

`__init__` envuelve cada función pública con `_publica`. La envoltura no hace
nada mientras la función funciona: solo actúa cuando escapa una excepción que
geophis no lanzó, es decir, que no salió de una línea `raise` del paquete (un
`TypeError` de pandas, una `GEOSException` de shapely, un `CRSError` de pyproj).
Entonces busca la causa en este orden y la relanza como `ValueError` en español:

1. Los argumentos: uno que falta o sobra, uno del tipo equivocado según la
   firma ("10" donde va un número, una tabla donde va una capa), un NaN, un
   arreglo vacío o que no es 2D, unos `rangos` mal formados.
2. La clase o el texto del error: geometría inválida (GEOS), CRS que no existe,
   un campo que la capa no tiene, una opción que pandas o GEOS no conocen.
3. Las capas: filas sin geometría, tipos mezclados, un campo de texto donde
   van números.

Si no encuentra la causa, el error sale tal cual: es un defecto de geophis y
debe verse completo para corregirlo, no disfrazarse de error del usuario.

Revisar los argumentos solo al fallar tiene dos ventajas: la llamada que
funciona no paga nada, y los mensajes propios de cada función (más precisos que
uno genérico) siguen saliendo primero.
"""

import functools
import inspect
import linecache
import math
import os
import re
import sys
import types
import typing
from collections.abc import Callable, Iterable, Mapping
from os import PathLike
from typing import Any

import numpy as np
import pandas as pd

from .proyeccion import _cosa

_RAIZ = os.path.dirname(os.path.abspath(__file__))

# Arreglos que pueden no ser 2D: operan celda a celda y no les importa la forma.
_CUALQUIER_DIMENSION = {"reclasificar_rangos", "indice_vegetacion", "combinar_categorias"}

# Aceptan más de lo que dice su anotación (un EPSG en texto, un CRS de pyproj
# o de rasterio): su error lo traduce `_por_clase` como CRSError.
_SIN_REVISAR_TIPO = {"crs", "epsg", "destino", "crs_destino"}

# NaN con sentido: `lambda_m` y `zigzag` NaN son "sin medir" (`separacion_media` sin
# curvas) y las funciones lo remiden o lo ignoran.
_NAN_VALE = {"lambda_m", "zigzag"}


# Argumentos sin clase en la firma (`Any`, o un tipo de pysheds que solo se nombra):
# qué atributo los delata y qué se esperaba.
_SIN_CLASE = {
    "objeto": ("geometry", "una capa (GeoDataFrame) o la ruta de un archivo"),
    "capa": ("geometry", "una capa (GeoDataFrame) o la ruta de un archivo"),
    "tabla": ("columns", "una tabla (DataFrame) o la ruta de un .csv o .xlsx"),
    "grid": ("flowdir", "el `grid` que devuelve acondicionar_mde"),
    "dem": ("viewfinder", "el MDE que devuelve acondicionar_mde"),
}

# Texto de pandas, GEOS o rasterio -> español. Solo los que no dicen los argumentos.
_TEXTOS_ES = {
    r"`predicate` must be one of": (
        "`predicado` no es válido: usa 'intersects', 'within', 'contains', 'touches', "
        "'crosses', 'overlaps', 'covers' o 'covered_by'"
    ),
    r"`how` was": "`como` no es válido: usa 'left', 'inner' o 'right'",
    r"size must be an integer": "`min_pixeles` es demasiado grande",
    r"object too deep|numpy boolean subtract|output from dtype.*to dtype.*bool": (
        "un arreglo es del tipo equivocado: las distancias y cotas van en números y "
        "`mascara` en True y False"
    ),
    r"truth value of|real number, not 'Point'": (
        "un argumento recibió una tabla, una capa o un arreglo donde va un valor o una "
        "lista: revisa el orden de los argumentos"
    ),
    r"connectivity must be": "`conectividad` debe ser 4 (lados) u 8 (también diagonales)",
    r"should be a length-4": "`bbox` debe ser (xmin, ymin, xmax, ymax)",
    r"cannot convert float infinity|must be finite|At least \d+ data points": (
        "los valores no alcanzan para calcular: un parámetro en 0 o infinito, o muy "
        "pocos datos válidos. Revisa la resolución, los intervalos y la capa"
    ),
    r"Viewfinder and array|broadcast input array|boolean index did not|"
    r"Mask must have same shape|2-dimensional array-like|zero-size array": (
        "los arreglos no tienen la misma forma (filas, columnas): deben salir del "
        "mismo ráster"
    ),
    r"unhashable type": (
        "un campo trae una lista en cada fila y no un valor suelto: elige otro campo, "
        "o quítalo antes.\n   Haz: eliminar_campos(capa, campo)"
    ),
    r"used as indices must be|bitwise_and": "`mascara` debe ser un arreglo de True y False",
    r"image dtype must be": "el ráster es de un tipo que no se puede procesar aquí: "
    "conviértelo a int32.\n   Haz: arr.astype('int32')",
    r"negative dimensions": "`forma` debe ser (filas, columnas), dos enteros positivos",
    r"If using all scalar|DataFrame constructor not|Length of values|"
    r"multiple columns to the single": (
        "va un valor por entidad, en el mismo orden: una lista con tantos valores como "
        "entidades tiene la capa"
    ),
    r"Non geometry data passed": (
        "`geometrias` debe ser una lista de geometrías de shapely, p. ej. [Point(x, y)]"
    ),
}


def _es_propia(e: BaseException) -> bool:
    """True si la excepción salió de una línea `raise` de geophis."""
    tb = e.__traceback__
    if tb is None:
        return False
    while tb.tb_next is not None:
        tb = tb.tb_next
    archivo = os.path.abspath(tb.tb_frame.f_code.co_filename)
    if not archivo.startswith(_RAIZ) or archivo == os.path.abspath(__file__):
        return False
    return linecache.getline(archivo, tb.tb_lineno).lstrip().startswith("raise")


def _clases(anotacion: Any) -> list[Any] | None:
    """Las clases que admite una anotación, o None si no se puede revisar."""
    if (
        anotacion is inspect.Parameter.empty
        or anotacion is Any
        or isinstance(anotacion, str)
    ):
        return None
    origen = typing.get_origin(anotacion)
    if origen in (typing.Union, types.UnionType):
        clases: list[Any] = []
        for a in typing.get_args(anotacion):
            c = _clases(a)
            if c is None:
                return None
            clases += c
        return clases
    if origen is not None:
        return [anotacion]  # list[...], tuple[...], NDArray, Callable...
    if anotacion is type(None) or isinstance(anotacion, type):
        return [anotacion]
    return None


def _base(clase: Any) -> Any:
    """La clase de verdad: `list` de `list[int]`, `np.ndarray` de `NDArray[Any]`.

    `NDArray` de numpy es un alias de tipo (`__value__`), no una clase.
    """
    origen = typing.get_origin(clase) or clase
    while hasattr(origen, "__value__"):
        origen = typing.get_origin(origen.__value__) or origen.__value__
    return origen


def _describir(clase: Any) -> str:
    origen = _base(clase)
    nombres = {
        "GeoDataFrame": "una capa (GeoDataFrame)",
        "DataFrame": "una tabla (DataFrame)",
        "BaseGeometry": "una geometría de shapely",
        "ndarray": "un arreglo de numpy",
        "Affine": "el transform (Affine)",
        "CRS": "un CRS",
        "PathLike": "una ruta",
        "str": "texto",
        "bool": "True o False",
        "dict": "un diccionario",
        "Mapping": "un diccionario",
        "list": "una lista",
        "tuple": "una tupla",
        "Iterable": "una lista",
        "Callable": "una función",
        "NoneType": "None",
    }
    if origen in (int, float):
        return "un número"
    if (
        origen is list
        and typing.get_origin((typing.get_args(clase) or (None,))[0]) is tuple
    ):
        n = len(typing.get_args(typing.get_args(clase)[0]))
        return f"una lista de tuplas de {n} valores"
    return nombres.get(
        getattr(origen, "__name__", ""), getattr(origen, "__name__", str(origen))
    )


def _cumple(valor: Any, clase: Any) -> bool | None:
    """Si `valor` es de `clase`; None si la clase no se sabe revisar."""
    origen = _base(clase)
    if origen is type(None):
        return valor is None
    if origen in (int, float):
        return isinstance(valor, (int, float, np.number)) and not isinstance(valor, bool)
    if origen is bool:
        return isinstance(valor, (bool, np.bool_))
    if origen is tuple:
        args = typing.get_args(clase)
        if not isinstance(valor, (tuple, list)):
            return False
        if args and args[-1] is Ellipsis:  # tuple[int, ...]
            c = _clases(args[0])
            return c is None or all(any(_cumple(v, x) for x in c) for v in valor)
        if args:
            if len(valor) != len(args):
                return False
            for v, a in zip(valor, args):
                c = _clases(a)
                if c is not None and not any(_cumple(v, x) for x in c):
                    return False
        return True
    if origen is list:
        if not isinstance(valor, (list, tuple)):
            return False
        args = typing.get_args(clase)
        c = _clases(args[0]) if args else None
        return c is None or all(any(_cumple(v, x) for x in c) for v in valor)
    if origen in (Iterable, typing.Iterable):
        # un texto es iterable, pero "10" no es una lista de números
        args = typing.get_args(clase)
        if isinstance(valor, str) and args and args[0] is not str:
            return False
        if not isinstance(valor, Iterable):
            return False
        c = _clases(args[0]) if args else None
        if c is None or not isinstance(valor, (list, tuple, np.ndarray)):
            return True  # un generador ya se gastó: no se puede revisar
        return all(any(_cumple(v, x) for x in c) for v in valor)
    if origen in (Callable, typing.Callable):
        return callable(valor)
    if origen in (dict, Mapping):
        return isinstance(valor, Mapping)
    if origen is PathLike:
        return isinstance(valor, PathLike)
    if isinstance(origen, type):
        return isinstance(valor, origen)
    return None


def _pista(valor: Any, clases: list[Any]) -> str:
    """Las confusiones comunes, con su arreglo."""
    nombres = {getattr(_base(c), "__name__", "") for c in clases}
    if "GeoDataFrame" in nombres and isinstance(valor, (str, PathLike)):
        return f": ¿falta geo.cargar({str(valor)!r})?"
    if "GeoDataFrame" in nombres and isinstance(valor, pd.DataFrame):
        return ": es una tabla sin geometría; para puntos con X/Y usa cargar_puntos"
    if nombres & {"str", "PathLike"} and isinstance(valor, pd.DataFrame):
        return ": es una capa ya cargada, pásala directo a la función que la usa"
    if type(valor).__name__ == "Affine":
        return ": es el transform, revisa el orden de los argumentos"
    if isinstance(valor, str) and nombres & {"int", "float"}:
        return f": quita las comillas ({valor} en vez de {valor!r})"
    return ""


def _argumento_malo(
    nombre_fn: str, firma: inspect.Signature, args: tuple, kw: dict
) -> str | None:
    """Qué argumento no cumple la firma, en español; None si todos cumplen."""
    try:
        ligados = firma.bind(*args, **kw)
    except TypeError as e:
        texto = str(e)
        falta = re.search(
            r"missing a required (?:keyword-only )?argument: '(\w+)'", texto
        )
        sobra = re.search(r"unexpected keyword argument '(\w+)'", texto)
        doble = re.search(r"multiple values for argument '(\w+)'", texto)
        if falta:
            return f"falta el argumento `{falta.group(1)}`"
        if sobra:
            return (
                f"no tiene el argumento `{sobra.group(1)}`; los que acepta son: "
                f"{', '.join(firma.parameters)}"
            )
        if doble:
            return f"`{doble.group(1)}` llegó dos veces (por posición y por nombre)"
        return f"sobran argumentos; los que acepta son: {', '.join(firma.parameters)}"
    for nombre, valor in ligados.arguments.items():
        p = firma.parameters[nombre]
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        motivo = _valor_malo(nombre, valor, p)
        if motivo:
            return motivo
        clases = None if nombre in _SIN_REVISAR_TIPO else _clases(p.annotation)
        if clases is None:
            continue
        if valor is None and p.default is None:
            continue
        resultados = [_cumple(valor, c) for c in clases]
        if None in resultados:
            continue
        if not any(resultados):
            esperado = " o ".join(
                dict.fromkeys(_describir(c) for c in clases if c is not type(None))
            )
            return (
                f"`{nombre}` debe ser {esperado}; llegó {type(valor).__name__}"
                f"{_corto(valor)}{_pista(valor, clases)}"
            )
        if isinstance(valor, float) and math.isnan(valor) and nombre not in _NAN_VALE:
            if not (isinstance(p.default, float) and math.isnan(p.default)):
                return f"`{nombre}` es NaN (no es un número); suele venir de una celda vacía o de dividir entre 0"
        if isinstance(valor, np.ndarray) and any(_base(c) is np.ndarray for c in clases):
            if valor.size == 0:
                return f"`{nombre}` es un arreglo vacío (forma {valor.shape})"
            if valor.ndim != 2 and nombre_fn not in _CUALQUIER_DIMENSION:
                return (
                    f"`{nombre}` debe ser un ráster 2D (filas, columnas); llegó "
                    f"un arreglo de forma {valor.shape}"
                )
        if nombre == "rangos" and isinstance(valor, (list, tuple)) and not valor:
            return "`rangos` está vacío: va una lista de (etiqueta, desde, hasta)"
    return None


def _valor_malo(nombre: str, valor: Any, p: inspect.Parameter) -> str | None:
    """Lo que la clase de la firma no dice: infinitos, enteros, textos en un arreglo."""
    llego = f"llegó {type(valor).__name__}{_corto(valor)}"
    if nombre in _SIN_REVISAR_TIPO and isinstance(
        valor, (pd.DataFrame, pd.Series, np.ndarray)
    ):
        return f"`{nombre}` debe ser un código EPSG o el .crs de una capa; {llego}"
    if nombre in _SIN_CLASE and _clases(p.annotation) is None:
        atributo, esperado = _SIN_CLASE[nombre]
        ruta = isinstance(valor, (str, PathLike)) and "la ruta" in esperado
        if not ruta and (not hasattr(valor, atributo) or isinstance(valor, pd.Series)):
            return f"`{nombre}` debe ser {esperado}; {llego}"
    if nombre == "cortes" and valor is not None:
        lista = valor if isinstance(valor, (list, tuple, np.ndarray)) else [None]
        if not all(_cumple(v, float) for v in lista):
            return f"`cortes` debe ser una lista de números; {llego}"
    if nombre == "bbox" and valor is not None and not isinstance(valor, (list, tuple)):
        return f"`bbox` debe ser (xmin, ymin, xmax, ymax); {llego}"
    if nombre == "geometrias" and not isinstance(valor, Iterable):
        return f"`geometrias` debe ser una lista de geometrías de shapely; {llego}"
    if isinstance(valor, (float, np.floating)):
        if math.isinf(valor):
            return f"`{nombre}` es infinito: va un número finito"
        clases = _clases(p.annotation) or []
        if int in clases and float not in clases and valor % 1:
            return f"`{nombre}` debe ser un número entero; {llego}"
    if isinstance(valor, np.ndarray) and valor.dtype.kind in "USO":
        return f"`{nombre}` debe ser un arreglo de números; llegó uno de texto u objetos"
    return None


def _por_capa(e: BaseException, args: tuple, kw: dict, firma: Any) -> str | None:
    """La causa en los datos: lo último que se mira, porque una capa así a veces vale."""
    try:
        ligados = firma.bind(*args, **kw).arguments
    except TypeError:
        return None
    capas = [
        (n, v)
        for n, v in ligados.items()
        if isinstance(v, pd.DataFrame) and hasattr(v, "geom_type")
    ]
    texto = str(e)
    for n, v in capas:
        for parametro in ("campo", "campo_area"):
            campo = ligados.get(parametro)
            if campo is not None and campo == v.geometry.name:
                return f"'{campo}' es la geometría, no un atributo: elige otro campo"
        for campo in (ligados.get("campo"), ligados.get("campo_area")):
            if (
                isinstance(campo, str)
                and campo in v.columns
                and not pd.api.types.is_numeric_dtype(v[campo])
                and re.search(
                    r"to float|float\(\) argument|with a sequence|not supported between",
                    texto,
                )
            ):
                return (
                    f"el campo '{campo}' trae textos o listas donde van números.\n"
                    f"   Haz: cambiar_tipo({n}, '{campo}', 'decimal')"
                )

    for n, v in capas:
        cosa, pl = _cosa(n)
        nulas = int((v.geometry.isna() | v.geometry.is_empty).sum())
        if nulas:
            return (
                f"{cosa} tiene{pl} {nulas} entidad(es) sin geometría.\n"
                f"   Haz: limpiar_vacias({n}) antes"
            )
        tipos = sorted(set(v.geom_type))
        if (
            len({t.replace("Multi", "") for t in tipos}) > 1
            or "GeometryCollection" in tipos
        ):
            return (
                f"{cosa} mezcla{pl} tipos de geometría {tipos} y aquí va uno solo.\n"
                f"   Haz: separar_multipartes({n}) y luego "
                f"{n}[{n}.geom_type == 'Polygon'], o el tipo que necesites"
            )
    return None


def _corto(valor: Any) -> str:
    texto = repr(valor) if isinstance(valor, (str, int, float, tuple)) else ""
    return f" ({texto})" if texto and len(texto) <= 60 else ""


def _por_clase(e: BaseException, args: tuple, kw: dict) -> str | None:
    """El error de una dependencia que se reconoce por su clase, en español."""
    clase = type(e).__name__
    if clase == "GEOSException":
        donde = re.search(r" at (-?[\d.e+-]+) (-?[\d.e+-]+)", str(e))
        cerca = (
            f" cerca de ({donde.group(1)}, {donde.group(2).rstrip('.')})" if donde else ""
        )
        return (
            f"una geometría no es válida{cerca}: se cruza a sí misma o tiene un "
            "hueco fuera del contorno, y la operación no puede con ella.\n"
            "   Haz: reparar_geometrias(capa) antes; describir(capa) cuenta las inválidas"
        )
    if clase == "CRSError":
        return (
            "el sistema de coordenadas (CRS) no existe o falta: usa un código "
            "EPSG, p. ej. 32613 para UTM 13N o 4326 para lon/lat.\n"
            "   Haz: revisa el `crs`; vale un código EPSG o el .crs de otra capa"
        )
    if isinstance(e, KeyError) and e.args and isinstance(e.args[0], str):
        campo = e.args[0]
        for v in (*args, *kw.values()):
            if isinstance(v, pd.DataFrame) and campo not in v.columns:
                columnas = [
                    c for c in v.columns if c != getattr(v, "_geometry_column_name", None)
                ]
                return f"la capa no tiene el campo '{campo}'; campos: {columnas}"
    for patron, es in _TEXTOS_ES.items():
        if re.search(patron, str(e)):
            return es
    return None


def _publica(fn: Callable[..., Any]) -> Callable[..., Any]:
    """`fn` con la promesa de errores en español (ver el docstring del módulo)."""
    firma = inspect.signature(fn)

    @functools.wraps(fn)
    def llamada(*args: Any, **kw: Any) -> Any:
        # el NaN se revisa ANTES: muchas veces no truena y da basura callada
        # (un buffer de NaN es una geometría vacía)
        if any(isinstance(v, float) and math.isnan(v) for v in (*args, *kw.values())):
            motivo = _argumento_malo(fn.__name__, firma, args, kw)
            if motivo is not None:
                raise ValueError(f"{fn.__name__}: {motivo}")
        try:
            return fn(*args, **kw)
        except Exception as e:
            if isinstance(e, MemoryError):
                if hasattr(e, "original"):  # ya lo tradujo una función de dentro
                    raise
                # sigue siendo MemoryError: no es culpa de los datos, y quien lo
                # atrapa (los barridos) puede seguir de otra forma
                sin_memoria = MemoryError(
                    f"{fn.__name__}: no hay memoria suficiente para este cálculo: "
                    "recorta al predio, usa celdas más grandes o cierra otros programas"
                )
                sin_memoria.original = e  # type: ignore[attr-defined]
                raise sin_memoria from None
            if _es_propia(e):
                _guardar_original(e)
                _prefijar(e, fn.__name__)
                raise
            motivo = (
                _argumento_malo(fn.__name__, firma, args, kw)
                or _por_clase(e, args, kw)
                or _por_capa(e, args, kw, firma)
            )
            if motivo is None:
                raise
            traducido = ValueError(f"{fn.__name__}: {motivo}")
            traducido.original = e  # type: ignore[attr-defined]
            raise traducido from None

    return llamada


def _prefijar(e: BaseException, funcion: str) -> None:
    """Todo error lleva delante la función que llamó el usuario: `recortar: ...`.

    Así una interfaz lo quita con una sola regla. Los ayudantes compartidos
    (`_nulas`, `_exigir_crs`...) no saben desde qué función se les llamó; aquí
    sí se sabe. Si el mensaje ya empieza por una función pública (`guardar: `
    dentro de `convertir`), se deja: dice dónde falló.
    """
    if len(e.args) != 1 or not isinstance(e.args[0], str):
        return
    primera = e.args[0].split(": ", 1)[0]
    publicas = getattr(sys.modules.get("geophis"), "__all__", ())
    if primera in publicas:
        return
    e.args = (f"{funcion}: {e.args[0]}",)


def _guardar_original(e: BaseException) -> None:
    """Quita de la consola el error en inglés que causó uno en español; queda en `e.original`.

    Con `raise ... from e`, o un `raise` dentro de un `except`, Python imprime
    primero el error original (`GEOSException: TopologyException...`) y luego
    el traducido: el usuario lee inglés antes que español. Se guarda para quien
    depura, que lo necesita.
    """
    original = e.__cause__ or (None if e.__suppress_context__ else e.__context__)
    if original is None:
        return
    e.original = original  # type: ignore[attr-defined]
    e.__cause__ = None
    e.__suppress_context__ = True
