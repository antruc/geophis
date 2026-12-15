"""
geophis: Wrapper simple sobre geopandas/shapely para tareas de SIG.

La idea es que operaciones comunes (cargar, recortar, disolver, buffer,
fusionar, guardar...) se llamen con una sola función en español, sin
tener que recordar la sintaxis de geopandas cada vez.

Uso rápido:

    import geophis as geo

    ejido = geo.cargar("ejido.shp")
    hidro = geo.cargar("hidrologia.shp")

    hidro = geo.reproyectar(hidro, 32613)
    hidro = geo.recortar(hidro, ejido)
    hidro = geo.disolver(hidro)
    hidro = geo.zona_de_influencia(hidro, 20)
    geo.guardar(hidro, "salida.shp")
"""

import difflib
import importlib
import inspect
import os
from typing import Any, TYPE_CHECKING

from .archivo import (
    cargar,
    cargar_puntos,
    guardar,
    comprobar_nombres_shp,
    exportar_tabla,
    convertir,
    convertir_todo,
    cargar_waypoints,
    cargar_tracks,
    cargar_gpx,
    detectar_utm,
    detectar_cota,
    detectar_campo,
    listar_capas,
    leer_cabecera,
    describir,
)
from .tabla import (
    seleccionar_por_atributo,
    seleccionar_por_ubicacion,
    estadisticas_de_resumen,
    unir_campo,
    atributos_a_mayusculas,
    atributos_a_minusculas,
    listar_campos,
    agregar_campo,
    calcular_campo,
    renombrar_campos,
    eliminar_campos,
    conservar_campos,
    ordenar_campos,
    cambiar_tipo,
    reemplazar_valores,
    calcular_fecha_hora,
    ordenar_filas,
    crear_capa,
)
from .proyeccion import calcular_coordenadas, reproyectar
from .geometria import (
    nombre_campo_libre,
    recortar,
    disolver,
    disolver_por_grupo,
    separar_multipartes,
    zona_de_influencia,
    puntos_a_linea,
    puntos_a_poligono,
    linea_a_poligono,
    poligono_a_linea,
    borrar,
    resolver_por_prioridad,
    repartir_por_cercania,
    fusionar,
    crear_cuadro,
    cuadros_mde,
    limpiar_vacias,
    reparar_geometrias,
    calcular_superficie,
    superficie_total,
    superficie_total_ha,
    comprobar_particion,
    longitud_total,
    longitud_total_m,
    concordancia_lineas,
    bloques_ajedrez,
    pendiente_sostenida,
    sostenimiento_por_clase,
    ancho_banda,
    SinBanda,
    separacion_media,
    auditar_rangos,
    intersecar,
    union_espacial,
    entidad_a_punto,
    vertices_a_puntos,
    cercano,
    puntos_sobre_linea,
    identidad,
    union,
    thiessen,
    partir_por_linea,
    calcular_longitud,
    medir_geodesico,
    simplificar,
    cerrar_microhuecos,
    rellenar_huecos,
    subdividir_por_area,
    eliminar_menores,
    ruta_red,
    isocronas,
)
from ._errores import _publica
from .metrologia import (
    resolucion_regla,
    min_pixeles_umm,
    umbral_celdas,
    tolerancia_rasterizacion_ha,
    margen_borde_celdas,
)

# Carga diferida (PEP 562): los modulos de abajo traen rasterio, scipy,
# scikit-image, contourpy y pillow, que suman ~1.8 s y ~280 MB. Se importan
# la primera vez que se pide uno de sus nombres (`geo.cargar_raster`), no al
# hacer `import geophis`: un script que solo toca vectores no los paga. La API
# no cambia. Al agregar una funcion publica a uno de estos modulos, va en esta
# tabla Y en el bloque `TYPE_CHECKING` de abajo (test_carga_diferida.py avisa
# si no coinciden).
_DIFERIDAS = {
    "raster": (
        "cargar_raster",
        "cargar_bandas",
        "guardar_raster",
        "recortar_raster",
        "mosaico",
        "rellenar_nodata",
        "mascara_relleno",
        "remuestrear",
        "suavizar_raster",
        "reproyectar_raster",
        "indice_vegetacion",
        "interpolar_mde",
        "planos_de_curva",
        "cotas_por_cruce",
        "validar_mde",
        "extraer_valores",
        "rasterizar",
        "combinar_categorias",
        "poligonizar",
        "limpiar_moteado",
        "calcular_orientacion",
        "calcular_pendiente",
        "ruta_a_pie",
        "ruta_costo_minimo",
        "reclasificar_rangos",
        "sombreado",
        "resumen_raster",
        "estadisticas_zonales",
        "alinear_rasters",
        "curvas_de_nivel",
        "vista_previa",
    ),
    "hidrologia": (
        "quemar_cauces",
        "acondicionar_mde",
        "acumulacion_flujo",
        "rellenar_sumideros",
        "altura_sobre_cauce",
        "etiquetar_laderas",
        "red_drenaje",
        "orden_cauces",
        "delimitar_cuenca",
        "microcuencas",
    ),
    "satelite": (
        "buscar_sentinel2",
        "imagen_sentinel2",
    ),
    "zonas": ("zonificar",),
    "lamina": (
        "panel_rgb",
        "panel_continuo",
        "panel_clases",
        "lamina",
        "rotulo_escenas",
        "cita_sentinel2",
    ),
    "barridos": (
        "barrer_resolucion",
        "barrer_vecinos",
        "raster_distancia",
        "separaciones",
        "histograma_fase",
        "amplitud_rizo",
        "juzgar_clasificaciones",
    ),
    "parametros": (
        "derivar_parametros",
        "tabla_procedencia",
        "sin_medir",
        "comprobar_cifras_firmes",
    ),
}
_MODULO_DE = {n: m for m, nombres in _DIFERIDAS.items() for n in nombres}


def _envolver(obj: Any) -> Any:
    """Las funciones públicas con la promesa de errores en español (`_errores`)."""
    return _publica(obj) if inspect.isfunction(obj) else obj


# nombre del import -> nombre en pip, cuando no coinciden
_PAQUETE_PIP = {"skimage": "scikit-image", "PIL": "pillow"}


def __getattr__(nombre: str) -> Any:
    modulo = _MODULO_DE.get(nombre)
    if modulo is None:
        parecidos = difflib.get_close_matches(nombre, __all__, n=3)
        pista = f"; ¿quisiste decir {' o '.join(parecidos)}?" if parecidos else ""
        raise AttributeError(f"geophis no tiene '{nombre}'{pista}")
    try:
        mod = importlib.import_module(f".{modulo}", __name__)
    except ImportError as e:
        falta = (e.name or "").split(".")[0]
        if not falta or falta == __name__:
            raise
        pip = _PAQUETE_PIP.get(falta, falta)
        raise ImportError(
            f"geophis.{nombre} necesita '{falta}', que no se pudo cargar: {e}\n"
            f"Reinstálalo con: pip install --force-reinstall {pip}"
        ) from e
    # Todos los nombres del modulo de una vez, no solo el pedido: importar
    # `geophis.lamina` deja el MODULO en `geophis.lamina` y taparia la funcion
    # `lamina`. Copiarlos aqui la vuelve a poner encima.
    globals().update({n: _envolver(getattr(mod, n)) for n in _DIFERIDAS[modulo]})
    return globals()[nombre]


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


# Para mypy, Pylance y el autocompletado (el paquete trae py.typed): ven los
# mismos nombres que antes, sin que se importen al ejecutar.
if TYPE_CHECKING:
    from .raster import (
        cargar_raster,
        cargar_bandas,
        guardar_raster,
        recortar_raster,
        mosaico,
        rellenar_nodata,
        mascara_relleno,
        remuestrear,
        suavizar_raster,
        reproyectar_raster,
        indice_vegetacion,
        interpolar_mde,
        planos_de_curva,
        cotas_por_cruce,
        validar_mde,
        extraer_valores,
        rasterizar,
        combinar_categorias,
        poligonizar,
        limpiar_moteado,
        calcular_orientacion,
        calcular_pendiente,
        ruta_a_pie,
        ruta_costo_minimo,
        reclasificar_rangos,
        sombreado,
        resumen_raster,
        estadisticas_zonales,
        alinear_rasters,
        curvas_de_nivel,
        vista_previa,
    )
    from .hidrologia import (
        quemar_cauces,
        acondicionar_mde,
        acumulacion_flujo,
        rellenar_sumideros,
        altura_sobre_cauce,
        etiquetar_laderas,
        red_drenaje,
        orden_cauces,
        delimitar_cuenca,
        microcuencas,
    )
    from .satelite import buscar_sentinel2, imagen_sentinel2
    from .zonas import zonificar
    from .lamina import (
        panel_rgb,
        panel_continuo,
        panel_clases,
        lamina,
        rotulo_escenas,
        cita_sentinel2,
    )
    from .barridos import (
        barrer_resolucion,
        barrer_vecinos,
        raster_distancia,
        separaciones,
        histograma_fase,
        amplitud_rizo,
        juzgar_clasificaciones,
    )
    from .parametros import (
        derivar_parametros,
        tabla_procedencia,
        sin_medir,
        comprobar_cifras_firmes,
    )

__all__ = [
    # archivo
    "cargar",
    "cargar_puntos",
    "guardar",
    "comprobar_nombres_shp",
    "exportar_tabla",
    "convertir",
    "convertir_todo",
    "cargar_waypoints",
    "cargar_tracks",
    "cargar_gpx",
    "detectar_utm",
    "detectar_cota",
    "detectar_campo",
    "listar_capas",
    "leer_cabecera",
    "describir",
    # tabla
    "seleccionar_por_atributo",
    "seleccionar_por_ubicacion",
    "estadisticas_de_resumen",
    "unir_campo",
    "atributos_a_mayusculas",
    "atributos_a_minusculas",
    "listar_campos",
    "agregar_campo",
    "calcular_campo",
    "renombrar_campos",
    "eliminar_campos",
    "conservar_campos",
    "ordenar_campos",
    "cambiar_tipo",
    "reemplazar_valores",
    "calcular_fecha_hora",
    "ordenar_filas",
    "crear_capa",
    # proyeccion
    "reproyectar",
    # geometria
    "nombre_campo_libre",
    "recortar",
    "disolver",
    "disolver_por_grupo",
    "separar_multipartes",
    "zona_de_influencia",
    "puntos_a_linea",
    "puntos_a_poligono",
    "linea_a_poligono",
    "poligono_a_linea",
    "borrar",
    "resolver_por_prioridad",
    "repartir_por_cercania",
    "fusionar",
    "crear_cuadro",
    "cuadros_mde",
    "limpiar_vacias",
    "reparar_geometrias",
    "calcular_superficie",
    "superficie_total",
    "superficie_total_ha",
    "comprobar_particion",
    "longitud_total",
    "longitud_total_m",
    "concordancia_lineas",
    "bloques_ajedrez",
    "pendiente_sostenida",
    "sostenimiento_por_clase",
    "ancho_banda",
    "SinBanda",
    "separacion_media",
    "auditar_rangos",
    "intersecar",
    "union_espacial",
    "entidad_a_punto",
    "vertices_a_puntos",
    "cercano",
    "puntos_sobre_linea",
    "identidad",
    "union",
    "thiessen",
    "partir_por_linea",
    "calcular_longitud",
    "calcular_coordenadas",
    "medir_geodesico",
    "simplificar",
    "cerrar_microhuecos",
    "rellenar_huecos",
    "subdividir_por_area",
    "eliminar_menores",
    "ruta_red",
    "isocronas",
    # raster / hidrologia / satelite / metrologia / barridos
    "cargar_raster",
    "cargar_bandas",
    "guardar_raster",
    "recortar_raster",
    "mosaico",
    "rellenar_nodata",
    "mascara_relleno",
    "remuestrear",
    "suavizar_raster",
    "reproyectar_raster",
    "indice_vegetacion",
    "interpolar_mde",
    "planos_de_curva",
    "cotas_por_cruce",
    "validar_mde",
    "extraer_valores",
    "rasterizar",
    "quemar_cauces",
    "combinar_categorias",
    "poligonizar",
    "limpiar_moteado",
    "acondicionar_mde",
    "acumulacion_flujo",
    "rellenar_sumideros",
    "altura_sobre_cauce",
    "etiquetar_laderas",
    "red_drenaje",
    "orden_cauces",
    "delimitar_cuenca",
    "microcuencas",
    "buscar_sentinel2",
    "imagen_sentinel2",
    "calcular_orientacion",
    "calcular_pendiente",
    "ruta_a_pie",
    "ruta_costo_minimo",
    "reclasificar_rangos",
    "sombreado",
    "resumen_raster",
    "estadisticas_zonales",
    "alinear_rasters",
    "curvas_de_nivel",
    "vista_previa",
    # lamina
    "panel_rgb",
    "panel_continuo",
    "panel_clases",
    "lamina",
    "rotulo_escenas",
    "cita_sentinel2",
    "resolucion_regla",
    "zonificar",
    "barrer_resolucion",
    "barrer_vecinos",
    "min_pixeles_umm",
    "umbral_celdas",
    "tolerancia_rasterizacion_ha",
    "margen_borde_celdas",
    "raster_distancia",
    "separaciones",
    "histograma_fase",
    "amplitud_rizo",
    "juzgar_clasificaciones",
    # parametros
    "derivar_parametros",
    "tabla_procedencia",
    "sin_medir",
    "comprobar_cifras_firmes",
]

# Los reportes de consola de todas las funciones. `geo.MOSTRAR = False` los calla;
# los avisos de defecto salen igual.
MOSTRAR = True

# Cuantos procesos usan los barridos (`barrer_resolucion`, `barrer_vecinos`)
# cuando no se les pasa `nucleos`: todos los nucleos menos uno, para que la
# maquina siga respondiendo durante un barrido de minutos u horas.
# `geo.NUCLEOS = 1` los deja en serie. `process_cpu_count` (3.13) respeta la
# afinidad del proceso; antes, `cpu_count`. Ademas cada barrido recorta a los
# procesos que caben en la RAM libre (`barridos._bytes_tarea`).
NUCLEOS = max(1, (getattr(os, "process_cpu_count", os.cpu_count)() or 1) - 1)

__version__ = "2.4.0"

# las ya importadas; las diferidas se envuelven en __getattr__ al cargarse
globals().update({n: _envolver(globals()[n]) for n in __all__ if n in globals()})
