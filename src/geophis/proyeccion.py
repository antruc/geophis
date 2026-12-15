"""Manejo de sistemas de coordenadas (CRS / proyecciones)."""

import warnings
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import CRS, Geod, Transformer
from pyproj.transformer import AreaOfInterest, TransformerGroup

# Exactitud (m) a partir de la cual el cambio de datum se avisa.
_TOL_DATUM_M = 1.0

# Unidades que se pueden pedir a las medidas, como cuántas unidades base (m² o
# m) caben en una. Aquí y no en geometria.py porque `guardar` las necesita
# también para reconocer una columna vieja, y archivo.py no importa geometria.
# Añadir una unidad es añadir una línea.
_UNIDADES_AREA = {"m2": 1.0, "ha": 1e4, "km2": 1e6}
_UNIDADES_LONGITUD = {"m": 1.0, "km": 1e3}

# Decimales con que se reportan superficies y longitudes. 2 basta para el uso
# forestal/catastral (0.01 ha = 100 m²) y evita el falso detalle de 4.
# Aquí porque `calcular_coordenadas` lo usa y `guardar` la llama.
_DECIMALES_AREA = 2


def _tipos(gdf: gpd.GeoDataFrame) -> list[str]:
    """Los tipos de geometría para un mensaje; la fila nula cuenta como 'sin geometría'.

    `sorted(set(gdf.geom_type))` truena con una nula (None contra texto), y es
    justo la fila sin coordenada que deja `cargar_puntos`.
    """
    return sorted(set(gdf.geom_type.fillna("sin geometría")))


# Lo que nombra la primera línea de un error de DATOS: la cosa, no el parámetro.
# Quien no programa no sabe qué es `gdf`; el parámetro va en la línea `Haz:`.
# Los errores de la LLAMADA (tipo equivocado) sí nombran el parámetro.
_COSAS = {
    "gdf": "la capa",
    "capa": "la capa",
    "otro": "la segunda capa",
    "puntos": "la capa de puntos",
    "curvas": "las curvas de nivel",
    "lineas": "las líneas",
    "quiebres": "las líneas de quiebre",
    "caminos": "los caminos",
    "origenes": "los orígenes",
    "zona": "la zona",
    "zonas": "las zonas",
    "predio": "el predio",
    "mascara": "la máscara",
    "referencia": "la capa de referencia",
}


def _cosa(nombre: str) -> tuple[str, str]:
    """(sujeto, "n" si es plural) para `nombre`: ("las curvas de nivel", "n")."""
    sujeto = _COSAS.get(nombre.strip("`"), "la capa")
    return sujeto, "n" if sujeto.startswith(("las ", "los ")) else ""


def _nulas(gdf: gpd.GeoDataFrame, nombre: str = "capa") -> None:
    """Falla si hay geometrías nulas o vacías, con el arreglo."""
    n = int((gdf.geometry.isna() | gdf.geometry.is_empty).sum())
    if n:
        cosa, pl = _cosa(nombre)
        raise ValueError(
            f"{cosa} tiene{pl} {n} entidad(es) sin geometría (una fila sin "
            "coordenada, o vacía tras un recorte).\n"
            f"   Haz: limpiar_vacias({nombre}) antes"
        )


def _no_vacia(gdf: gpd.GeoDataFrame, nombre: str = "capa") -> None:
    """Falla si la capa no tiene entidades: su caja es NaN y lo de después truena en inglés."""
    if len(gdf) == 0 or bool((gdf.geometry.isna() | gdf.geometry.is_empty).all()):
        cosa, pl = _cosa(nombre)
        raise ValueError(
            f"{cosa} no tiene{pl} ninguna entidad con geometría.\n"
            f"   Haz: revisa el recorte, la selección o el archivo de donde salió `{nombre}`"
        )


def _exigir_crs(gdf: gpd.GeoDataFrame, nombre: str = "capa") -> None:
    """Falla claro si no es una capa o no tiene CRS; to_crs sobre None da error feo."""
    if not hasattr(gdf, "crs"):
        pista = f": ¿falta geo.cargar({gdf!r})?" if isinstance(gdf, str) else ""
        raise ValueError(
            f"`{nombre}` debe ser una capa (GeoDataFrame); llegó {type(gdf).__name__}{pista}"
        )
    if gdf.crs is None:
        cosa, pl = _cosa(nombre)
        raise ValueError(
            f"{cosa} no tiene{pl} sistema de coordenadas (CRS) y sin él no se "
            "puede ubicar ni medir.\n"
            f"   Haz: {nombre}.set_crs(32613) con el EPSG en que se capturó (32613 = UTM 13N)"
        )


def _a_crs(gdf: gpd.GeoDataFrame, crs: Any, nombre: str = "capa") -> gpd.GeoDataFrame:
    """`gdf` en `crs`, exigiendo que tenga CRS. Sin copia si ya está en él.

    Avisa del cambio de datum como `reproyectar`: alinear unos cauces NAD27 a
    un MDE en WGS84 los mueve 12 m, y aquí no se ve.
    """
    _exigir_crs(gdf, nombre)
    if gdf.crs == crs:
        return gdf
    _avisar_datum(gdf, crs, nombre, "alinear")
    return gdf.to_crs(crs)


def _exigir_proyectado(gdf: gpd.GeoDataFrame | None, nombre: str = "capa") -> None:
    """Falla si la capa no está en un CRS proyectado en METROS.

    Para funciones que miden en metros sin decirlo en la firma. Con grados o
    pies ninguna revienta: devuelven el número con la unidad equivocada.
    """
    if gdf is None:
        return
    _exigir_crs(gdf, nombre)
    if gdf.crs.is_geographic:
        raise ValueError(
            f"la capa está en coordenadas geográficas ({gdf.crs.name}) y aquí se "
            "mide en METROS: en grados saldrían números con la unidad equivocada. "
            "Proyéctala antes a UTM.\n"
            f"   Haz: {nombre} = reproyectar({nombre}, detectar_utm({nombre}))"
        )
    # un State Plane en pies pasa el filtro de arriba y daría ft2 con nombre de m2
    unidad = gdf.crs.axis_info[0]
    if unidad.unit_conversion_factor != 1.0:
        cosa, pl = _cosa(nombre)
        raise ValueError(
            f"{cosa} está{pl} en {unidad.unit_name} ({gdf.crs.name}) y aquí se mide en "
            "METROS. Proyéctala antes a UTM.\n"
            f"   Haz: {nombre} = reproyectar({nombre}, detectar_utm({nombre}))"
        )


def _exigir_destino(destino: Any, que: str = "destino") -> None:
    """Falla claro si el destino es None; to_crs(None) da 'Must pass either
    crs or epsg', tres frames abajo y sin decir qué capa.

    También lo usan las funciones que ASIGNAN un CRS (`cargar(crs=)`,
    `cargar_puntos`, `crear_capa`): un EPSG que pyproj no conoce sale como
    CRSError en inglés, que no es ValueError. `que` nombra el argumento."""
    if destino is None:
        raise ValueError(
            "destino de reproyección es None; si viene de crs.to_epsg(), ese "
            "CRS no tiene código EPSG registrado: pasa otra_capa.crs directo"
        )
    try:
        CRS.from_user_input(destino)
    except Exception as e:  # CRSError de pyproj, en inglés
        raise ValueError(
            f"{destino!r} no es un sistema de coordenadas (CRS) válido: usa un "
            "código EPSG, p. ej. 32613 para UTM 13N o 4326 para lon/lat.\n"
            f"   Haz: revisa `{que}`; vale un código EPSG o el .crs de otra capa"
        ) from e


def _avisar_datum(
    gdf: gpd.GeoDataFrame, destino: Any, nombre: str, funcion: str = "reproyectar"
) -> None:
    """Avisa si el cambio de datum de `gdf.crs` a `destino` es inexacto.

    `to_crs` toma la operación que PROJ tenga a mano, y entre NAD27 y WGS84 /
    ITRF92 en México esa operación es de 12 m (medido: 'NAD27 to WGS 84 (18)')
    o de exactitud desconocida, sin decir nada. Se avisa si la mejor operación
    disponible tiene exactitud desconocida o de más de 1 m, o si hay una mejor
    que no se puede usar porque falta su rejilla. Mismo datum (solo cambia la
    proyección): sale sin consultar nada. No descarga rejillas ni activa
    PROJ_NETWORK: la rejilla correcta la decide el usuario. `funcion` es el
    prefijo del aviso (`Aviso guardar:`), para saber quién lo dio.
    """
    origen, dest = gdf.crs, CRS.from_user_input(destino)
    geo_o, geo_d = origen.geodetic_crs, dest.geodetic_crs
    if geo_o is None or geo_d is None or geo_o.equals(geo_d):
        return
    # El área de la capa elige la operación que aplica aquí, no la de Canadá.
    aoi = None
    if len(gdf) and np.isfinite(gdf.total_bounds).all():
        b = Transformer.from_crs(origen, 4326, always_xy=True).transform_bounds(
            *gdf.total_bounds
        )
        if np.isfinite(b).all():
            aoi = AreaOfInterest(*b)
    with warnings.catch_warnings():
        # TransformerGroup avisa en inglés de la rejilla que falta; se dice abajo
        warnings.simplefilter("ignore")
        grupo = TransformerGroup(origen, dest, always_xy=True, area_of_interest=aoi)
    exact = grupo.transformers[0].accuracy if grupo.transformers else -1.0
    faltan = [
        (op.accuracy, [g.short_name for g in op.grids if not g.available])
        for op in grupo.unavailable_operations
        if op.accuracy >= 0 and (exact < 0 or op.accuracy < exact)
    ]
    if 0 <= exact <= _TOL_DATUM_M and not faltan:
        return
    txt = "desconocida" if exact < 0 else f"{exact:g} m"
    print(
        f"Aviso {funcion}: {nombre}: el cambio de datum de {geo_o.name} a {geo_d.name} "
        f"tiene exactitud {txt}; las coordenadas pueden derivar metros"
    )
    for acc, rejillas in faltan[:3]:
        print(
            f"Aviso {funcion}: {nombre}: hay una operación de {acc:g} m que no se usa "
            f"porque falta la rejilla {', '.join(rejillas)}"
        )


def reproyectar(
    gdf: gpd.GeoDataFrame, destino: Any, nombre: str = "capa"
) -> gpd.GeoDataFrame:
    """Deja la capa en el CRS indicado. Si ya está en él, no hace nada.

    `destino` es cualquier cosa que entienda pyproj: EPSG (int), cadena
    ('EPSG:32613', WKT, proj4) u objeto CRS. Para alinear con otra capa que no
    tiene código EPSG (INEGI en LCC ITRF92, p. ej.): reproyectar(gdf, otra.crs)

    Avisa por pantalla cuando reproyecta de verdad; en silencio significa que
    la capa ya venía bien. `nombre` es solo para ese aviso y los errores.

    Ejemplo: reproyectar(gdf, 32613)  # UTM 13N WGS84

    **TRAMPA: el cambio de DATUM.** Entre NAD27 y WGS84/ITRF92 en México la
    operación que usa PROJ por defecto es de 12 m, o de exactitud
    desconocida, y `to_crs` no dice nada. Aquí se avisa cuando la mejor
    operación disponible pasa de 1 m o no declara exactitud, y cuando falta la
    rejilla de una mejor. Cambiar solo la proyección no avisa ni cuesta.

    Devuelve LA MISMA capa (no una copia) cuando el CRS ya coincide. Reproyectar
    a donde ya estás es un no-op caro en capas grandes, así que se salta. Si vas
    a mutar el resultado, copia tú.
    """
    _exigir_crs(gdf, nombre)
    _exigir_destino(destino)
    # equals() compara por equivalencia: un CRS sin código EPSG (to_epsg() = None)
    # pero igual al destino no se reproyecta de más
    if gdf.crs.equals(destino):
        return gdf
    from ._salida import _mostrar  # local: proyeccion y _salida son la misma capa

    if _mostrar():
        print(f"reproyectar: {nombre} a {CRS.from_user_input(destino).to_string()}")
    _avisar_datum(gdf, destino, nombre)
    return gdf.to_crs(destino)


_GEOD = Geod(ellps="WGS84")


def _area_m2(gdf: gpd.GeoDataFrame, geodesica: bool = False) -> pd.Series:
    """Área de cada geometría en m², sea cual sea el CRS.

    Proyectado: plana, convertida desde la unidad del CRS (un State Plane en
    pies da ft²). Geográfico, o `geodesica=True`: sobre el elipsoide WGS84,
    porque en grados el área plana no tiene unidad. `abs()` porque
    `geometry_area_perimeter` da negativa con anillo horario.
    """
    _exigir_crs(gdf, "gdf")
    if not (geodesica or gdf.crs.is_geographic):
        return gdf.geometry.area * gdf.crs.axis_info[0].unit_conversion_factor ** 2
    geo = gdf.geometry.to_crs(4326)
    return pd.Series(
        [0.0 if g is None else abs(_GEOD.geometry_area_perimeter(g)[0]) for g in geo],
        index=gdf.index,
        dtype=float,
    )


def _longitud_m(gdf: gpd.GeoDataFrame, geodesica: bool = False) -> pd.Series:
    """Longitud (perímetro en polígonos) de cada geometría en m. Igual que `_area_m2`.

    En geodésica sale de `geometry_length` y no de `geometry_area_perimeter`,
    que en una línea da el doble (la cierra ida y vuelta).
    """
    _exigir_crs(gdf, "gdf")
    if not (geodesica or gdf.crs.is_geographic):
        return gdf.geometry.length * gdf.crs.axis_info[0].unit_conversion_factor
    geo = gdf.geometry.to_crs(4326)
    return pd.Series(
        [0.0 if g is None else _GEOD.geometry_length(g) for g in geo],
        index=gdf.index,
        dtype=float,
    )


def _gms(valor: float, decimales: int, positivo: str, negativo: str) -> str | None:
    """Grados decimales -> `20°32'29.44" N`. NaN (punto vacío) -> None."""
    if pd.isna(valor):
        return None
    # En enteros de 1/10**decimales de segundo: redondear al final daría 60.00".
    escala = 10**decimales
    n = round(abs(valor) * 3600 * escala)
    grados, resto = divmod(n, 3600 * escala)
    minutos, seg = divmod(resto, 60 * escala)
    letra = positivo if valor >= 0 else negativo
    ancho = 3 + decimales if decimales else 2  # "05.30" o "05": cero a la izquierda
    return f"{grados}°{minutos:02d}'{seg / escala:0{ancho}.{decimales}f}\" {letra}"


def calcular_coordenadas(
    gdf: gpd.GeoDataFrame,
    crs: Any = None,
    formato: str = "decimal",
    decimales: int | None = None,
) -> gpd.GeoDataFrame:
    """Añade las coordenadas de cada punto como columnas, en el `crs` pedido.

    `crs`: el sistema en que se EXPRESAN, sin mover la geometría; sin él, el de
    la capa. Geográfico -> `LAT` y `LON`; proyectado -> `X` y `Y`.
    `formato`: "decimal" (números; `decimales` por defecto 6 en grados, que es
    ~0.1 m, y 2 en metros) o "gms" (texto `20°32'29.44" N` en `LAT_GMS` y
    `LON_GMS`; `decimales` de los segundos, 2 por defecto, ~0.3 m). "gms" solo
    con CRS geográfico. Hemisferios N/S y E/O. Devuelve copia.

    Solo puntos: de una línea o un polígono habría que elegir qué punto, y eso
    es `entidad_a_punto` (centroide o punto interior), no algo que decidir aquí.

    En `.shp`, `°` ocupa 2 bytes en el .dbf: cuenta con ello si fijas `anchos`.
    """
    if formato not in ("decimal", "gms"):
        raise ValueError(f"formato '{formato}': usa 'decimal' o 'gms'")
    _exigir_crs(gdf, "gdf")
    tipos = set(gdf.geom_type.dropna())
    # una fila con varios puntos no tiene UNA coordenada; el centroide de
    # entidad_a_punto daría un sitio donde no hay ningún punto
    if "MultiPoint" in tipos:
        raise ValueError(
            "la capa tiene multipuntos (varios puntos en una fila) y cada fila "
            "lleva una sola coordenada: separa antes los puntos.\n"
            "   Haz: separar_multipartes(gdf)"
        )
    if tipos - {"Point"}:
        raise ValueError(
            f"solo se calculan coordenadas de puntos y la capa trae {sorted(tipos)}: "
            "convierte antes cada entidad en un punto.\n"
            "   Haz: entidad_a_punto(gdf)"
        )
    destino = _a_crs(gdf, crs if crs is not None else gdf.crs, "gdf")
    geografico = destino.crs.is_geographic
    x, y = destino.geometry.x, destino.geometry.y
    salida = gdf.copy()
    if formato == "gms":
        if not geografico:
            raise ValueError(
                f"'gms' es para grados y {destino.crs} es proyectado.\n   Haz: crs=4326"
            )
        d = 2 if decimales is None else decimales
        salida["LAT_GMS"] = [_gms(v, d, "N", "S") for v in y]
        salida["LON_GMS"] = [_gms(v, d, "E", "O") for v in x]
    elif geografico:
        d = 6 if decimales is None else decimales
        salida["LAT"], salida["LON"] = y.round(d), x.round(d)
    else:
        d = _DECIMALES_AREA if decimales is None else decimales
        salida["X"], salida["Y"] = x.round(d), y.round(d)
    return salida
