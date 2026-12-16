"""Los errores comunes salen en español y dicen qué hacer, no el texto de GDAL."""

import errno
import os
import pkgutil
import re
import subprocess
import traceback

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from rasterio.transform import from_origin
from shapely.geometry import LineString, Point, Polygon, box

import geophis as geo

UTM = 32613
TF = from_origin(0, 5, 1, 1)
MONO = Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])  # se cruza a sí mismo


@pytest.fixture
def pol():
    return gpd.GeoDataFrame({"id": [1]}, geometry=[box(0, 0, 100, 100)], crs=UTM)


@pytest.fixture
def tif(tmp_path):
    return geo.guardar_raster(np.ones((5, 5)), tmp_path / "m.tif", TF, UTM)


def test_cargar_archivo_que_no_existe_propone_parecidos(tmp_path, pol):
    geo.guardar(pol, tmp_path / "predio.shp")
    with pytest.raises(FileNotFoundError, match=r"no existe el archivo.*predio\.shp"):
        geo.cargar(tmp_path / "predo.shp")
    with pytest.raises(FileNotFoundError, match="no existe la carpeta"):
        geo.cargar(tmp_path / "nada" / "predio.shp")


@pytest.mark.parametrize(
    "leer",
    [
        geo.cargar_raster,
        lambda r: geo.cargar_bandas(r, (1,)),
        lambda r: geo.mosaico([r], gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs=UTM)),
        geo.cargar_waypoints,
        geo.cargar_tracks,
    ],
)
def test_lectores_dicen_no_existe_en_espanol(tmp_path, leer):
    with pytest.raises(FileNotFoundError, match="no existe el archivo"):
        leer(tmp_path / "no.tif")


def test_cargar_carpeta_vacia_o_capa_inexistente(tmp_path, pol):
    with pytest.raises(ValueError, match="ruta vacía"):
        geo.cargar("")
    with pytest.raises(IsADirectoryError, match="es una carpeta"):
        geo.cargar_raster(tmp_path)
    geo.guardar(pol, tmp_path / "a.gpkg")
    with pytest.raises(ValueError, match=r"no tiene la capa 'zzz'; capas: \['a'\]"):
        geo.cargar(tmp_path / "a.gpkg", capa="zzz")


def test_cargar_formato_desconocido(tmp_path):
    (tmp_path / "nota.txt").write_text("hola")
    with pytest.raises(ValueError, match="no es un formato que se pueda leer"):
        geo.cargar(tmp_path / "nota.txt")


@pytest.mark.parametrize("nombre", ["malo.kml", "malo.kmz", "malo.geojson"])
@pytest.mark.parametrize("leer", [geo.cargar, geo.leer_cabecera, geo.listar_capas])
def test_archivo_danado_sale_en_espanol(tmp_path, leer, nombre):
    """GDAL abre el formato y falla al leerlo: DataSourceError, no DataLayerError."""
    ruta = tmp_path / nombre
    ruta.write_text(
        '{"type":"FeatureCollection","features":[{' if "json" in nombre else "<kml><rot"
    )
    with pytest.raises(ValueError, match="dañado o incompleto") as e:
        leer(ruta)
    # una sola línea en español: Nahual la muestra tal cual, sin el prefijo
    mensaje = str(e.value)
    assert mensaje.startswith(f"{leer.__name__}: ") and "\n" not in mensaje
    original = e.value.original  # el texto de GDAL, para quien depura
    assert type(original).__name__ == "DataSourceError" and str(original) not in mensaje


@pytest.mark.parametrize("nombre", ["", "carpeta/", "x.abc", "sin_ext"])
def test_guardar_ruta_mala_no_escribe_nada(tmp_path, pol, nombre):
    ruta = str(tmp_path / nombre) if nombre else ""
    with pytest.raises((ValueError, IsADirectoryError)):
        geo.guardar(pol, ruta)
    assert not [n for n in os.listdir(tmp_path) if n != "carpeta"]


@pytest.mark.parametrize("nombre", ["", "carpeta/", "mde", "mde.png"])
def test_guardar_raster_ruta_mala(tmp_path, nombre):
    ruta = str(tmp_path / nombre) if nombre else ""
    with pytest.raises((ValueError, IsADirectoryError)):
        geo.guardar_raster(np.ones((5, 5)), ruta, TF, UTM)
    with pytest.raises(IsADirectoryError, match="añade el nombre"):
        geo.guardar_raster(np.ones((5, 5)), tmp_path, TF, UTM)


def test_argumentos_cambiados_de_lugar(pol, tif):
    with pytest.raises(ValueError, match="orden de los argumentos"):
        geo.guardar_raster(np.ones((5, 5)), TF, UTM, "m.tif")
    with pytest.raises(ValueError, match="el primero es la capa"):
        geo.guardar("x.shp", pol)
    with pytest.raises(ValueError, match=r"¿falta geo\.cargar\('a\.shp'\)\?"):
        geo.recortar("a.shp", pol)
    with pytest.raises(ValueError, match="capa ya cargada"):
        geo.cargar(pol)


@pytest.mark.parametrize("destino", [999999, "utm13"])
def test_reproyectar_crs_invalido(pol, destino):
    with pytest.raises(ValueError, match="no es un sistema de coordenadas"):
        geo.reproyectar(pol, destino)


def test_puntos_a_linea(pol):
    pts = gpd.GeoDataFrame(geometry=[Point(0, 0), Point(1, 1)], crs=UTM)
    with pytest.raises(ValueError, match="no tiene el campo 'zzz'"):
        geo.puntos_a_linea(pts, "zzz")
    with pytest.raises(ValueError, match="Polygon"):
        geo.puntos_a_linea(pol)


def test_casos_sueltos(pol, capsys):
    with pytest.raises(ValueError, match="un número"):
        geo.zona_de_influencia(pol, "10")
    geo.zona_de_influencia(pol.set_crs(None, allow_override=True), 1)
    assert "no tiene CRS" in capsys.readouterr().out
    with pytest.raises(ValueError, match="tolerancia"):
        geo.simplificar(pol, -5)
    with pytest.raises(ValueError, match="2D"):
        geo.calcular_pendiente(np.ones(5), 1)
    with pytest.raises(ValueError, match="entero de 0 a 255"):
        geo.rasterizar(pol, (5, 5), TF, valor="id")


def test_cargar_puntos_errores_en_espanol(tmp_path):
    csv = tmp_path / "t.csv"
    csv.write_text("x,y\n1,2\n3,4\n")
    roto = tmp_path / "roto.xlsx"
    roto.write_bytes(b"xx")
    with pytest.raises(ValueError, match="no es un Excel que se pueda leer"):
        geo.cargar_puntos(roto, "x", "y", 4326)
    with pytest.raises(ValueError, match="no es un Excel que se pueda leer"):
        geo.unir_campo(geo.cargar_puntos(csv, "x", "y", 4326), roto, "x")
    with pytest.raises(
        ValueError, match=r"(?s)999999 no es un sistema.*Haz: revisa `epsg`"
    ):
        geo.cargar_puntos(csv, "x", "y", 999999)
    with pytest.raises(ValueError, match="columnas distintas"):
        geo.cargar_puntos(csv, "x", "x", 4326)


def test_crs_inexistente_al_asignar(tmp_path, pol):
    with pytest.raises(
        ValueError, match=r"(?s)999999 no es un sistema.*Haz: revisa `crs`"
    ):
        geo.crear_capa([Point(0, 0)], 999999)
    geo.guardar(pol, tmp_path / "p.shp")
    with pytest.raises(
        ValueError, match=r"(?s)999999 no es un sistema.*Haz: revisa `crs`"
    ):
        geo.cargar(tmp_path / "p.shp", crs=999999)


def test_linea_a_poligono_con_puntos():
    puntos = gpd.GeoDataFrame(geometry=[Point(0, 0), Point(1, 1)], crs=UTM)
    with pytest.raises(
        ValueError, match=r"(?s)debe ser de líneas.*\['Point'\].*Haz: puntos_a_linea"
    ):
        geo.linea_a_poligono(puntos)


# Lo que el sondeo de la API entera encontró saliendo en inglés (pandas, shapely,
# pyproj, numpy). Un caso por causa: si la causa vuelve, vuelve aquí.
@pytest.mark.parametrize(
    "llamada, mensaje",
    [
        # fila sin coordenada de un CSV (cargar_puntos la deja nula)
        (lambda p, n: geo.puntos_a_linea(n), r"(?s)sin geometría.*Haz: limpiar_vacias"),
        # polígono en moño: GEOSException
        (
            lambda p, n: geo.recortar(gpd.GeoDataFrame(geometry=[MONO], crs=UTM), p),
            r"(?s)recortar: una geometría no es válida cerca de.*Haz: reparar_geometrias",
        ),
        # CRS que no existe en una función ráster: CRSError
        (
            lambda p, n: geo.poligonizar(np.ones((3, 3), "int32"), TF, 999999),
            r"poligonizar: el sistema de coordenadas",
        ),
        # tipo equivocado, ya no AttributeError
        (
            lambda p, n: geo.ordenar_filas(p.drop(columns="geometry"), "id"),
            r"ordenar_filas: `gdf` debe ser una capa .*cargar_puntos",
        ),
        (lambda p, n: geo.zona_de_influencia(p, float("nan")), r"`distancia` es NaN"),
        (lambda p, n: geo.cargar_puntos(), r"falta el argumento `ruta`"),
        (lambda p, n: geo.recortar(p, p, zz=1), r"no tiene el argumento `zz`"),
        # campo que no existe, ya no KeyError
        (
            lambda p, n: geo.sostenimiento_por_clase(
                p, p, "NOEXISTE", [("A", 0, 10), ("B", 10, 100)], 1
            ),
            r"no tiene el campo 'NOEXISTE'",
        ),
        # capa vacía: su caja es NaN
        (
            lambda p, n: geo.crear_cuadro(p.iloc[0:0]),
            r"(?s)crear_cuadro: la capa no tiene ninguna entidad.*Haz:",
        ),
        # rangos mal formados o vacíos
        (
            lambda p, n: geo.reclasificar_rangos(np.ones((3, 3)), [(0, 10)]),
            r"`rangos` debe ser una lista de tuplas de 3 valores",
        ),
        (lambda p, n: geo.resolucion_regla(5, 2500, []), r"rangos sin límites"),
        # ráster que no es 2D
        (lambda p, n: geo.poligonizar(np.ones(3, "int32"), TF, UTM), r"ráster 2D"),
        (
            lambda p, n: geo.limpiar_moteado(np.ones((3, 3)), 2),
            r"(?s)CLASES enteras.*Haz: reclasificar",
        ),
    ],
)
def test_errores_de_dependencias_salen_en_espanol(pol, llamada, mensaje):
    nula = gpd.GeoDataFrame(geometry=[Point(0, 0), None, Point(2, 0)], crs=UTM)
    with pytest.raises(ValueError, match=mensaje):
        llamada(pol, nula)


def test_un_error_que_no_es_del_usuario_sale_tal_cual(monkeypatch):
    # un defecto de geophis no se disfraza de error del usuario
    monkeypatch.setattr("geophis.geometria.gpd.clip", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        geo.recortar(
            gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs=UTM), box(0, 0, 1, 1)
        )


def test_carpeta_sin_capas_y_nombre_mal_escrito(tmp_path):
    (tmp_path / "nota.txt").write_text("x")
    with pytest.raises(ValueError, match="carpeta sin shapefiles"):
        geo.cargar(tmp_path)
    with pytest.raises(AttributeError, match="¿quisiste decir recortar"):
        geo.recotar


@pytest.mark.parametrize(
    "llamada, original",
    [
        # traducido por la envoltura (shapely)
        (
            lambda: geo.recortar(
                gpd.GeoDataFrame(geometry=[MONO], crs=UTM), box(0, 0, 5, 5)
            ),
            "GEOSException",
        ),
        # traducido dentro de la función con `raise ... from e` (pyproj)
        (
            lambda: geo.reproyectar(gpd.GeoDataFrame(geometry=[MONO], crs=UTM), 999999),
            "CRSError",
        ),
    ],
)
def test_la_consola_no_muestra_el_error_en_ingles(llamada, original):
    # sin esto, el traceback imprime primero "GEOSException: TopologyException..."
    # y después el mensaje en español
    with pytest.raises(ValueError) as info:
        llamada()
    consola = "".join(traceback.format_exception(info.value))
    assert f"{original}:" not in consola and "direct cause" not in consola
    assert type(info.value.original).__name__ == original  # quien depura lo tiene


# Errores de DATOS en las funciones que usa Nahual (CINCO.md): la primera línea
# lleva la función delante y nombra la cosa ("la capa"), no el parámetro; el
# parámetro solo va en `Haz:`. Una interfaz quita `función: ` y las líneas `Haz:`
# y el resto se entiende sin saber programar.
@pytest.mark.parametrize(
    "funcion, llamada",
    [
        ("puntos_a_linea", lambda d: geo.puntos_a_linea(d["nula"])),
        ("puntos_a_linea", lambda d: geo.puntos_a_linea(d["pol"])),
        ("puntos_a_poligono", lambda d: geo.puntos_a_poligono(d["en_linea"])),
        ("linea_a_poligono", lambda d: geo.linea_a_poligono(d["en_linea"])),
        ("poligono_a_linea", lambda d: geo.poligono_a_linea(d["en_linea"])),
        ("entidad_a_punto", lambda d: geo.entidad_a_punto(d["sin_crs"])),
        ("vertices_a_puntos", lambda d: geo.vertices_a_puntos(d["sin_crs"])),
        ("ordenar_filas", lambda d: geo.ordenar_filas(d["mezcla"], "k")),
        ("convertir", lambda d: geo.convertir(d["no_existe"], d["salida"])),
        ("leer_cabecera", lambda d: geo.leer_cabecera(d["no_existe"])),
    ],
)
def test_error_de_datos_se_entiende_sin_programar(tmp_path, funcion, llamada):
    pol = gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs=UTM)
    d = {
        "pol": pol,
        "nula": gpd.GeoDataFrame(geometry=[Point(0, 0), None, Point(2, 0)], crs=UTM),
        "en_linea": gpd.GeoDataFrame(
            geometry=[Point(0, 0), Point(1, 0), Point(2, 0)], crs=UTM
        ),
        "sin_crs": pol.set_crs(None, allow_override=True),
        "mezcla": gpd.GeoDataFrame({"k": [1, "b"]}, geometry=[Point(0, 0)] * 2, crs=UTM),
        "no_existe": tmp_path / "no.shp",
        "salida": tmp_path / "s.gpkg",
    }
    with pytest.raises((ValueError, OSError)) as info:
        llamada(d)
    primera = str(info.value).split("\n")[0]
    assert primera.startswith(f"{funcion}: ")
    assert "`" not in primera


def test_dos_capas_dicen_cual_fallo_sin_el_haz():
    # Nahual quita la línea `Haz:`; la primera tiene que decir cuál de las dos
    curvas = gpd.GeoDataFrame(
        {"cota": [0, 10]},
        geometry=[LineString([(0, 0), (9, 0)]), LineString([(0, 9), (9, 9)])],
        crs=UTM,
    )
    zona = gpd.GeoDataFrame(geometry=[box(0, 0, 10, 10)], crs=UTM)
    with pytest.raises(
        ValueError, match=r"^raster_distancia: la zona no tiene ninguna entidad"
    ):
        geo.raster_distancia(curvas, zona.iloc[0:0], 1)


@pytest.mark.parametrize(
    "error, mensaje",
    [
        (
            OSError(28, "No space left on device"),
            r"^no queda espacio en el disco para escribir 'x\.gpkg'",
        ),
        (
            OSError(30, "Read-only file system"),
            r"^'x\.gpkg' está en una unidad de solo lectura",
        ),
        # [WinError 112] llega en el idioma de Windows: se reconoce por el errno.
        # Solo en Windows Python pasa el winerror 112 a errno ENOSPC
        pytest.param(
            OSError(None, "Hay espacio insuficiente en el disco", None, 112),
            "no queda espacio",
            marks=pytest.mark.skipif(
                os.name != "nt", reason="winerror solo existe en Windows"
            ),
        ),
        (
            RuntimeError("sqlite3_step() failed: database or disk is full (13)"),
            "no queda espacio",
        ),
    ],
)
def test_errores_del_sistema_salen_en_espanol(error, mensaje):
    from geophis._rutas import _traducir_errores

    with pytest.raises(OSError, match=mensaje) as e:
        with _traducir_errores("x.gpkg"):
            raise error
    assert len(e.value.args) == 1  # si no, _prefijar no pone la función delante


def _capa(n):
    return gpd.GeoDataFrame({"id": [n]}, geometry=[Point(500000, 2000000)], crs=UTM)


def _guardar(n, ruta):
    geo.guardar(_capa(n), ruta)


def _tabla(n, ruta):
    geo.exportar_tabla(_capa(n), ruta)


def _raster(n, ruta):
    geo.guardar_raster(np.full((5, 5), float(n)), ruta, TF, UTM)


def _contenido(carpeta):
    return {n: (carpeta / n).read_bytes() for n in os.listdir(carpeta)}


_VECTOR = [".shp", ".gpkg", ".geojson", ".kml", ".gpx", ".dxf", ".tab", ".gml", ".fgb"]


@pytest.mark.parametrize(
    "ext, objetivo, escribir",
    [(ext, "geopandas.GeoDataFrame.to_file", _guardar) for ext in _VECTOR]
    + [
        (".kmz", "zipfile.ZipFile", _guardar),
        (".csv", "pandas.DataFrame.to_csv", _tabla),
        (".xlsx", "pandas.ExcelWriter", _tabla),
        (".tif", "rasterio.open", _raster),
    ],
)
def test_disco_lleno_no_toca_el_anterior(monkeypatch, tmp_path, ext, objetivo, escribir):
    # la unidad destino llena y %TEMP% no: en una USB, lo que falla es escribir ahí
    ruta = tmp_path / f"x{ext}"
    escribir(1, ruta)
    antes = _contenido(tmp_path)
    original = pkgutil.resolve_name(objetivo)

    def usb_llena(*a, **k):
        for x in a:
            if isinstance(x, (str, os.PathLike)) and str(x).startswith(str(tmp_path)):
                # como el de verdad: el archivo ya se abrió (vacío) y queda a medias
                with open(x, "wb") as f:
                    f.write(b"a medias")
                raise OSError(errno.ENOSPC, "No space left on device")
        return original(*a, **k)

    monkeypatch.setattr(objetivo, usb_llena)
    with pytest.raises(OSError, match=r"^\w+: no queda espacio"):
        escribir(2, ruta)
    monkeypatch.undo()
    assert _contenido(tmp_path) == antes  # ni tocado ni con la carpeta temporal suelta


def test_shp_abierto_en_otro_programa_queda_intacto(monkeypatch, tmp_path):
    ruta = tmp_path / "x.shp"
    _guardar(1, ruta)
    antes = _contenido(tmp_path)
    replace = os.replace

    def abierto(origen, destino):
        # [WinError 32]: texto en el idioma de Windows, errno EACCES. Falla al poner
        # el .dbf nuevo: el anterior ya está apartado y tiene que volver
        carpeta = os.path.basename(os.path.dirname(origen))
        if carpeta.startswith("~") and carpeta != "~anterior" and origen.endswith(".dbf"):
            raise PermissionError(errno.EACCES, "El proceso no tiene acceso al archivo")
        replace(origen, destino)

    monkeypatch.setattr("os.replace", abierto)
    with pytest.raises(PermissionError, match=r"^guardar: sin permiso sobre .*ciérralo"):
        _guardar(2, ruta)
    monkeypatch.undo()
    assert _contenido(tmp_path) == antes


def test_doble_fallo_no_borra_el_anterior(monkeypatch, tmp_path, capsys):
    # el .shp nuevo se pone, ArcGIS bloquea el .shx y, al deshacer, Defender no
    # deja que el .shp anterior pise al nuevo
    ruta = tmp_path / "x.shp"
    _guardar(1, ruta)
    antes = _contenido(tmp_path)
    replace, listdir = os.replace, os.listdir

    def bloqueado(origen, destino):
        carpeta = os.path.basename(os.path.dirname(origen))
        temporal = carpeta.startswith("~") and carpeta != "~anterior"
        poner_shx = temporal and origen.endswith(".shx")
        devolver_shp = carpeta == "~anterior" and origen.endswith(".shp")
        if poner_shx or devolver_shp:
            raise PermissionError(errno.EACCES, "El proceso no tiene acceso al archivo")
        replace(origen, destino)

    monkeypatch.setattr("os.replace", bloqueado)
    monkeypatch.setattr("os.listdir", lambda p: sorted(listdir(p)))  # .shp antes que .shx
    with pytest.raises(PermissionError, match=r"^guardar: sin permiso"):
        _guardar(2, ruta)
    monkeypatch.undo()
    (rescate,) = [p for p in tmp_path.iterdir() if p.is_dir()]
    assert (rescate / "x.shp").read_bytes() == antes["x.shp"]
    assert str(rescate) in capsys.readouterr().out
    # sin el .shp nuevo: el .dbf viejo con la geometría nueva abriría sin error
    assert not (tmp_path / "x.shp").exists()
    for nombre, datos in antes.items():  # el resto volvió
        if nombre != "x.shp":
            assert (tmp_path / nombre).read_bytes() == datos


def test_guardar_en_gpkg_conserva_las_otras_capas(tmp_path):
    ruta = tmp_path / "x.gpkg"
    _capa(1).to_file(ruta, layer="otra")
    _guardar(2, ruta)
    assert sorted(geo.listar_capas(ruta)) == ["otra", "x"]
    assert sorted(os.listdir(tmp_path)) == ["x.gpkg"]


def test_juego_respeta_mayusculas_en_linux(monkeypatch, tmp_path):
    from geophis import _rutas

    for nombre in ["RIOS.tif", "rios.TFW", "rios.tif.aux.xml", "riosx.tif"]:
        (tmp_path / nombre).write_bytes(b"")
    monkeypatch.setattr("os.path.normcase", lambda s: s)  # como posixpath
    # RIOS.tif es otro dato en Linux; la extensión en mayúsculas sí es compañera
    assert sorted(_rutas._juego(str(tmp_path), "rios", ".tif")) == [
        "rios.TFW",
        "rios.tif.aux.xml",
    ]


@pytest.fixture
def carpeta_linux(tmp_path):
    """Carpeta que distingue mayúsculas: en Linux cualquiera, en Windows hay que pedirla."""
    carpeta = tmp_path / "linux"
    carpeta.mkdir()
    if os.name == "nt":
        orden = ["fsutil", "file", "setCaseSensitiveInfo", str(carpeta), "enable"]
        subprocess.run(orden, capture_output=True, check=False)
    (carpeta / "a").touch()
    if (carpeta / "A").exists():
        pytest.skip("este disco no distingue mayúsculas")
    (carpeta / "a").unlink()
    return carpeta


@pytest.mark.parametrize("funcion", [geo.convertir, geo.convertir_todo])
@pytest.mark.parametrize("ext", ["kml", "gpkg", "geojson"])
def test_convertir_a_la_misma_extension_no_borra_la_entrada(carpeta_linux, funcion, ext):
    entrada = carpeta_linux / f"x.{ext.upper()}"
    _guardar(1, entrada)
    antes = entrada.read_bytes()
    for _ in range(2):  # la segunda reemplaza la salida anterior
        funcion(entrada, carpeta_linux / f"x.{ext}")
        assert sorted(os.listdir(carpeta_linux)) == [entrada.name, f"x.{ext}"]
        assert entrada.read_bytes() == antes


def test_shp_en_mayusculas_al_lado_falla_sin_tocarlo(carpeta_linux):
    _guardar(1, carpeta_linux / "x.shp")
    for nombre in os.listdir(carpeta_linux):  # como los entrega un programa viejo
        (carpeta_linux / nombre).rename(carpeta_linux / f"x{nombre[1:].upper()}")
    antes = _contenido(carpeta_linux)
    with pytest.raises(FileExistsError, match=r"^convertir: ya existe 'x\.SHP'"):
        geo.convertir(carpeta_linux / "x.SHP", carpeta_linux / "x.shp")
    assert _contenido(carpeta_linux) == antes


def test_guardar_dos_veces_con_extension_en_mayusculas(carpeta_linux):
    # GDAL escribe x.shp aunque se pida x.SHP: no es la capa de otro
    for n in (1, 2):
        _guardar(n, carpeta_linux / "x.SHP")
    assert list(geo.cargar(carpeta_linux / "x.shp")["id"]) == [2]


def test_extension_en_mayusculas_se_reemplaza_si_el_disco_no_distingue(tmp_path):
    (tmp_path / "a").touch()
    if not (tmp_path / "A").exists():
        pytest.skip("este disco distingue mayúsculas")
    (tmp_path / "a").unlink()
    _guardar(1, tmp_path / "x.SHP")
    (tmp_path / "x.shp").rename(tmp_path / "x.SHP")
    _guardar(2, tmp_path / "x.shp")
    assert list(geo.cargar(tmp_path / "x.shp")["id"]) == [2]


def test_gpkg_con_wal_al_lado_no_se_toca(tmp_path):
    ruta = tmp_path / "x.gpkg"
    _guardar(1, ruta)
    (tmp_path / "x.gpkg-wal").write_bytes(b"cambios de QGIS")
    antes = _contenido(tmp_path)
    with pytest.raises(PermissionError, match=r"abierto en otro programa .*x\.gpkg-wal"):
        _guardar(2, ruta)
    assert _contenido(tmp_path) == antes


def test_temporal_que_no_se_borra_avisa(monkeypatch, tmp_path, capsys):
    # Defender lo tiene abierto. Se parcha el borrado de TemporaryDirectory y no
    # shutil.rmtree: según la versión de Python no pasa por shutil.rmtree
    monkeypatch.setattr(
        "tempfile.TemporaryDirectory._rmtree", classmethod(lambda *a, **k: None)
    )
    _guardar(1, tmp_path / "x.shp")
    monkeypatch.undo()
    (sobra,) = [p for p in tmp_path.iterdir() if p.is_dir()]
    assert str(sobra) in capsys.readouterr().out


def test_ruta_larga_en_windows_no_dice_que_no_existe(monkeypatch, tmp_path):
    from geophis import _rutas

    monkeypatch.setattr(_rutas, "_WINDOWS", True)
    monkeypatch.setattr(_rutas, "_largas_activas", lambda: False)
    larga = str(tmp_path / ("a" * 260 + ".shp"))
    with pytest.raises(FileNotFoundError, match="demasiado larga para Windows"):
        with _rutas._traducir_errores(larga):
            raise FileNotFoundError(2, "No such file or directory")
    # al guardar el temporal suma 10: 252 ya no cabe, aunque al leer sí
    al_limite = str(tmp_path / ("a" * (252 - len(str(tmp_path)) - 5) + ".shp"))
    assert len(al_limite) == 252
    with pytest.raises(FileNotFoundError, match="demasiado larga para Windows"):
        with _rutas._traducir_errores(al_limite, aparte=True):
            raise FileNotFoundError(2, "No such file or directory")
    with pytest.raises(FileNotFoundError, match="^No such file"):
        with _rutas._traducir_errores(
            al_limite.replace("aaaa.shp", ".shp"), aparte=False
        ):
            raise FileNotFoundError("No such file")
    with pytest.raises(FileNotFoundError, match="demasiado larga para Windows"):
        geo.cargar(larga)
    # con rutas largas activas es un archivo que no existe, sin más
    monkeypatch.setattr(_rutas, "_largas_activas", lambda: True)
    with pytest.raises(FileNotFoundError, match="no existe el archivo"):
        geo.cargar(larga)


@pytest.mark.parametrize(
    "campos, mensaje",
    [
        ({"fid": [1, 1]}, "valores repetidos"),
        ({"fid": ["001", "002"]}, "no admite el campo 'fid'"),
        ({"x": [1, 2], "X": [1, 2]}, "no admite el campo 'X'"),
        ({"geom": [1, 2]}, "no admite el campo 'geom'"),
        ({"d": pd.to_timedelta([1, 2], unit="h")}, "un tipo que el formato no guarda"),
        ({"n": np.array([2**63 + 5, 1], dtype="uint64")}, "enteros de 19 cifras"),
    ],
)
def test_campos_que_un_gpkg_no_admite_en_espanol(tmp_path, campos, mensaje):
    """GDAL decía `UNIQUE constraint failed` o `Error adding field`, en inglés."""
    g = gpd.GeoDataFrame(campos, geometry=[Point(1, 2), Point(3, 4)], crs=UTM)
    with pytest.raises(ValueError, match=mensaje) as e:
        geo.guardar(g, tmp_path / "s.gpkg")
    assert "GDAL no pudo" not in str(e.value) and e.value.original
    assert not (tmp_path / "s.gpkg").exists()


def test_nombres_de_campo_repetidos_o_numericos(tmp_path):
    g = gpd.GeoDataFrame({"a": [1], 2026: [2]}, geometry=[Point(1, 2)], crs=UTM)
    assert "2026" in geo.cargar(geo.guardar(g, tmp_path / "n.gpkg")).columns
    g.columns = ["a", "a", "geometry"]
    with pytest.raises(ValueError, match="dos campos con el mismo nombre"):
        geo.guardar(g, tmp_path / "r.gpkg")
    assert geo.exportar_tabla(g, tmp_path / "r.xlsx")


_CURVAS = gpd.GeoDataFrame(
    {"cota": ["x", "y"]}, geometry=[LineString([(0, 0), (9, 9)])] * 2, crs=UTM
)
_NULA = gpd.GeoDataFrame({"n": [1, 2]}, geometry=[box(0, 0, 9, 9), None], crs=UTM)
_MIXTA = gpd.GeoDataFrame(geometry=[box(0, 0, 9, 9), Point(1, 1)], crs=UTM)


@pytest.mark.parametrize(
    "llamada, mensaje",
    [
        (lambda: geo.fusionar([None]), "`capas` debe ser una lista"),
        (lambda: geo.unir_campo(_NULA, 5, "n"), "`tabla` debe ser una tabla"),
        (lambda: geo.describir(_NULA.geometry), "`objeto` debe ser una capa"),
        (lambda: geo.acumulacion_flujo(None, None), "`grid` debe ser el `grid` que"),
        (lambda: geo.umbral_celdas(float("inf"), 5), "es infinito"),
        (lambda: geo.calcular_superficie(_NULA, decimales=2.5), "un número entero"),
        (lambda: geo.union_espacial(_NULA, _NULA, como="x"), "`como` no es válido"),
        (lambda: geo.reparar_geometrias(_NULA), "1 entidad.es. sin geometría"),
        (lambda: geo.intersecar(_MIXTA, _NULA.iloc[:1]), "mezcla tipos de geometría"),
        (lambda: geo.interpolar_mde(_CURVAS, "cota", 5, 10, 5), "el campo 'cota' trae"),
        (lambda: geo.calcular_campo(_NULA, "v", "n * zz"), "una columna que no existe"),
        (
            lambda: geo.eliminar_menores(_NULA.iloc[:1].assign(n="5"), 1, 2, "n"),
            "el campo 'n' trae textos",
        ),
        (lambda: geo.estadisticas_de_resumen(_NULA, por="n"), "agrupar por un campo 'n'"),
    ],
)
def test_mas_errores_de_dependencias_en_espanol(llamada, mensaje):
    with pytest.raises(ValueError, match=mensaje) as e:
        llamada()
    assert not re.search(r"\b(the|must|object|not)\b", str(e.value))


def test_los_patrones_de_texto_compilan():
    """Uno mal escrito tumbaría la envoltura justo al traducir otro error."""
    from geophis._errores import _TEXTOS_ES

    for patron in _TEXTOS_ES:
        re.compile(patron)


def test_archivos_de_entrada_que_no_se_pueden_leer(tmp_path, monkeypatch):
    clave = tmp_path / "clave.xlsx"  # con contraseña Excel lo guarda en un OLE
    clave.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    with pytest.raises(ValueError, match="tiene contraseña"):
        geo.leer_cabecera(clave)

    shp = tmp_path / "c.shp"
    gpd.GeoDataFrame({"a": ["Peña"]}, geometry=[Point(1, 2)], crs=UTM).to_file(
        shp, encoding="cp1252"
    )
    shp.with_suffix(".cpg").write_text("UTF-8")
    with pytest.raises(ValueError, match="no está en la codificación que declara"):
        geo.cargar(shp)

    dbf = shp.with_suffix(".dbf")
    dbf.write_bytes(dbf.read_bytes()[:-60])
    with pytest.raises(ValueError, match="dañado o incompleto"):
        geo.cargar(shp)

    csv = tmp_path / "abierto.csv"
    csv.write_text("x,y\n1,2\n")

    def ocupado(*a, **k):
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(geo.archivo, "_leer_csv", ocupado)
    with pytest.raises(PermissionError, match="abierto en otro programa"):
        geo.leer_cabecera(csv)


def test_xlsx_con_mas_filas_de_las_que_caben(tmp_path):
    with pytest.raises(ValueError, match="guárdala en .csv"):
        geo.exportar_tabla(pd.DataFrame({"a": range(1_048_576)}), tmp_path / "g.xlsx")
    assert not list(tmp_path.iterdir())


def test_quemar_cauces_admite_un_mde_entero():
    """Un MDE de INEGI viene en enteros y numpy no restaba en el sitio."""
    mde = np.full((4, 4), 100, dtype="int16")
    tf = from_origin(0, 4, 1, 1)
    cauce = gpd.GeoDataFrame(geometry=[LineString([(0, 2.5), (4, 2.5)])], crs=UTM)
    assert geo.quemar_cauces(mde, cauce, tf, 1.5)[0].min() == 98.5


def test_sin_memoria_sale_en_espanol_y_sigue_siendo_memoryerror(monkeypatch):
    def agotada(*a, **k):
        raise MemoryError("Unable to allocate 11.6 TiB for an array")

    monkeypatch.setattr(geo.archivo, "_leer", agotada)
    monkeypatch.setattr(geo.archivo, "_exigir_archivo", lambda *a, **k: None)
    with pytest.raises(MemoryError, match=r"^cargar: no hay memoria suficiente") as e:
        geo.cargar("x.gpkg")
    assert "Unable" in str(e.value.original) and "Unable" not in str(e.value)


@pytest.mark.parametrize(
    "texto", ["int too big to convert", "Python int too large to convert to C long"]
)
def test_entero_grande_sale_igual_en_windows_y_en_linux(texto):
    from geophis._rutas import _traducir_errores

    with pytest.raises(ValueError, match="enteros de 19 cifras"):
        with _traducir_errores("x.gpkg"):
            raise OverflowError(texto)
