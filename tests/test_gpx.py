"""Comprueba la conversion GPX -> tabla de atributos limpia (waypoints y tracks).

Los GPX se generan al vuelo con el mismo esquema que exporta el Garmin,
para no tener que mantener archivos GPS reales en el repo.
"""

import geopandas as gpd
import pytest
from shapely.geometry import Point

import geophis as geo

WPT = """\
<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
  <wpt lat="20.5" lon="-104.5">
    <ele>1581.020386</ele>
    <time>2026-02-21T16:09:47Z</time>
    <name>013</name>
    <sym>Flag, Blue</sym>
  </wpt>
</gpx>
"""

# Un track con 2 tramos, una linea por tramo.
TRK = """\
<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test"
     xmlns="http://www.topografix.com/GPX/1/1"
     xmlns:gpxx="http://www.garmin.com/xmlschemas/GpxExtensions/v3">
  <trk>
    <name>2026-02-18</name>
    <extensions>
      <gpxx:TrackExtension>
        <gpxx:DisplayColor>Cyan</gpxx:DisplayColor>
      </gpxx:TrackExtension>
    </extensions>
    <trkseg>
      <trkpt lat="20.50" lon="-104.50"><time>2026-02-18T15:59:27Z</time></trkpt>
      <trkpt lat="20.51" lon="-104.51"><time>2026-02-18T22:23:27Z</time></trkpt>
    </trkseg>
    <trkseg>
      <trkpt lat="20.52" lon="-104.52"><time>2026-02-19T16:00:00Z</time></trkpt>
      <trkpt lat="20.53" lon="-104.53"><time>2026-02-19T17:00:00Z</time></trkpt>
    </trkseg>
  </trk>
</gpx>
"""


@pytest.fixture
def gpx(tmp_path):
    """Fabrica de archivos GPX temporales: gpx(contenido) -> ruta."""

    def _hacer(contenido):
        ruta = tmp_path / "prueba.gpx"
        ruta.write_text(contenido, encoding="utf-8")
        return ruta

    return _hacer


def test_cargar_waypoints(gpx):
    g = geo.cargar_waypoints(gpx(WPT))
    assert list(g.columns) == ["NAME", "LAYER", "ELEVATION", "time", "sym", "geometry"]
    r = g.iloc[0]
    assert r["NAME"] == "013"
    assert r["LAYER"] == "Waypoint"
    assert r["ELEVATION"] == 1581.020386
    assert r["time"] == "2026-02-21T16:09:47Z"
    assert r["sym"] == "Flag, Blue"


def test_cargar_tracks(gpx):
    g = geo.cargar_tracks(gpx(TRK))
    assert list(g.columns) == [
        "NAME",
        "LAYER",
        "gpxx_DisplayColor",
        "START_TIME",
        "END_TIME",
        "geometry",
    ]
    assert len(g) == 2  # una linea por tramo
    r = g.iloc[0]
    assert r["NAME"] == "2026-02-18"
    assert r["LAYER"] == "Tracklog"
    assert r["gpxx_DisplayColor"] == "Cyan"
    # 15:59:27Z -> UTC-6 local, formato espanol
    assert r["START_TIME"] == "18/02/2026 09:59:27 a. m."
    assert r["END_TIME"] == "18/02/2026 04:23:27 p. m."


def test_cargar_tracks_sin_time_no_revienta(gpx):
    # GPX de otra fuente sin <time>: tiempos vacios en vez de KeyError
    import re

    sin_time = re.sub(r"<time>[^<]*</time>", "", TRK)
    g = geo.cargar_tracks(gpx(sin_time))
    assert len(g) == 2
    assert (g["START_TIME"] == "").all() and (g["END_TIME"] == "").all()


PUNTO_SUELTO = (
    '<trkseg><trkpt lat="20.54" lon="-104.54"><time>2026-02-20T16:00:00Z</time></trkpt>'
    "</trkseg>"
)


def test_tramo_de_un_punto_se_omite_con_aviso(gpx, tmp_path, capsys):
    """Un tramo así bloqueaba el archivo entero; los demás tramos del track son buenos."""
    ruta = gpx(TRK.replace("  </trk>", PUNTO_SUELTO + "</trk>"))
    assert len(geo.cargar_tracks(ruta)) == 2
    assert "1 tramo(s) de un solo punto" in capsys.readouterr().out
    geo.convertir(ruta, tmp_path / "salida.shp")
    assert len(geo.cargar(tmp_path / "salida.shp")) == 2
    # `cargar` lee el track entero: perdería los tramos buenos, así que falla
    with pytest.raises(ValueError, match="línea de un solo punto"):
        geo.cargar(ruta, capa="tracks")


def test_gpx_sin_ninguna_linea_valida_falla_claro(gpx, tmp_path):
    """No se convierte en silencio a una capa vacía."""
    cabeza = TRK[: TRK.index("<trk>")]
    ruta = gpx(f"{cabeza}<trk><name>x</name>{PUNTO_SUELTO}</trk></gpx>")
    for fn in (geo.convertir, geo.convertir_todo):
        with pytest.raises(ValueError, match="que convertir"):
            fn(ruta, tmp_path / "salida.shp")


def test_ruta_de_un_punto_se_omite_con_aviso(gpx, capsys):
    buena = '<rtept lat="20" lon="-105"/><rtept lat="20.1" lon="-105"/>'
    cabeza = TRK[: TRK.index("<trk>")]
    ruta = gpx(
        f'{cabeza}<rte><name>a</name><rtept lat="20" lon="-105"/></rte>'
        f"<rte><name>b</name>{buena}</rte></gpx>"
    )
    assert list(geo.cargar_gpx(ruta)["name"]) == ["b"]
    assert "1 ruta(s) con menos de dos puntos" in capsys.readouterr().out


def test_gpx_mixto_va_entero_a_un_archivo(tmp_path, capsys):
    import xml.etree.ElementTree as ET

    import geopandas as gpd
    from shapely.geometry import GeometryCollection, LineString, Point, box

    cerrada = LineString([(0, 0), (9, 0), (9, 9), (0, 0)])
    hueco = box(0, 0, 9, 9).difference(box(3, 3, 6, 6))
    capa = gpd.GeoDataFrame(
        {"name": ["linea", "pol", "punto", "col"], "ele": [None, None, 5.0, None]},
        geometry=[
            cerrada,
            hueco,
            Point(1, 1),
            GeometryCollection([Point(2, 2), cerrada]),
        ],
        crs=4326,
    )
    ruta = geo.guardar(capa, tmp_path / "m.gpx")
    assert "se descartan" not in capsys.readouterr().out  # `ele` vacío de las líneas
    raiz = ET.parse(ruta).getroot()
    orden = [e.tag.split("}")[1] for e in raiz]
    assert orden == ["metadata", "wpt", "wpt", "trk", "trk", "trk"]  # el del esquema
    assert float(raiz.find(".//{*}bounds").get("maxlon")) == 9
    assert list(geo.cargar_waypoints(ruta)["ELEVATION"])[0] == 5
    tracks = geo.cargar(ruta, capa="tracks")
    assert list(tracks["name"]) == ["linea", "pol", "col"]
    # la línea cerrada se conserva, y el hueco va como segundo tramo
    assert [len(g.geoms) for g in tracks.geometry] == [1, 2, 1]
    assert tracks.geometry.iloc[0].geoms[0].equals(cerrada)

    kml = geo.guardar(capa, tmp_path / "m.kml")
    assert geo.convertir_todo(kml, tmp_path / "t.gpx") == [str(tmp_path / "t.gpx")]
    assert len(geo.cargar_waypoints(tmp_path / "t.gpx")) == 2


# Como exporta Gaia: otro espacio sin prefijo dentro de <extensions>
GAIA = """\
<?xml version="1.0"?>
<gpx version="1.1" creator="GaiaGPS" xmlns="http://www.topografix.com/GPX/1/1">
<metadata><bounds minlat="0" minlon="0" maxlat="9" maxlon="9"/></metadata>
<wpt lat="20" lon="-105"><ele>7</ele><name>w</name></wpt>
<rte><name>r</name><rtept lat="20" lon="-105"><ele>1</ele></rtept>\
<rtept lat="21" lon="-105"><ele>2</ele></rtept></rte>
<trk><name>t</name><extensions><line xmlns="http://www.topografix.com/GPX/gpx_style/0/2">\
<color>ff0000</color></line></extensions>
<trkseg><trkpt lat="20" lon="-105"><ele>3</ele><time>2026-01-01T00:00:00Z</time></trkpt>\
<trkpt lat="21" lon="-105"><ele>4</ele><time>2026-01-01T01:00:00Z</time></trkpt></trkseg>
<trkseg><trkpt lat="20" lon="-104"><ele>5</ele></trkpt>\
<trkpt lat="21" lon="-104"/></trkseg></trk>
</gpx>
"""


def test_rutas_y_tracks_llevan_la_elevacion_en_z(gpx, tmp_path, capsys):
    ruta = gpx(GAIA)
    rutas = geo.cargar_gpx(ruta, capa="routes")
    assert [c[2] for c in rutas.geometry.iloc[0].coords] == [1, 2]
    tracks = geo.cargar_tracks(ruta)
    assert [c[2] for c in tracks.geometry.iloc[0].coords] == [3, 4]
    # falta la de un punto: en 2D, no con un 0 inventado; el .shp sí lo pone, y avisa
    assert list(tracks.has_z) == [True, False]
    geo.guardar(tracks, tmp_path / "t.shp")
    assert "1 de 2 entidades no traen elevación" in capsys.readouterr().out


def test_leer_cabecera_lista_las_capas_gpx_con_datos(gpx):
    ruta = gpx(GAIA)
    c = geo.leer_cabecera(ruta)
    assert c["capas"] == ["waypoints", "routes", "tracks"] and c["capa"] == "waypoints"
    assert geo.leer_cabecera(ruta, capa="tracks")["tipos"] == ["LineString"]
    assert geo.leer_cabecera(gpx(WPT))["capas"] == []


def test_gpx_a_gpx_es_una_copia(gpx, tmp_path):
    """Por la tabla se perdían la hora y la elevación de cada punto."""
    import xml.etree.ElementTree as ET

    ruta = gpx(GAIA)
    (todo,) = geo.convertir_todo(ruta, tmp_path / "nueva" / "todo.gpx")
    assert open(todo, "rb").read() == ruta.read_bytes()

    solo = geo.convertir(ruta, tmp_path / "t.gpx", capa="tracks")
    texto = solo.read_text(encoding="utf-8")
    assert '<gpx xmlns="http://www.topografix.com/GPX/1/1"' in texto
    raiz = ET.fromstring(texto)
    assert [e.tag.split("}")[1] for e in raiz] == ["metadata", "trk"]
    assert len(raiz.findall(".//{*}time")) == 2 and len(raiz.findall(".//{*}ele")) == 3
    assert "bounds" not in texto and "ff0000" in texto
    assert len(geo.cargar_tracks(solo)) == 2
    with pytest.raises(ValueError, match="que convertir"):
        geo.convertir(gpx(WPT), tmp_path / "x.gpx", capa="tracks")


def test_gpx_como_route_con_lineas_de_varias_partes(tmp_path, gdf, capsys):
    """Salía un track aunque se pidieran rutas, o fallaba si había también líneas simples."""
    from shapely.geometry import LineString, MultiLineString, Point

    a, b = LineString([(0, 0), (1, 1)]), LineString([(2, 2), (3, 3)])
    capa = gdf(a, MultiLineString([a, b]), Point(5, 5), crs=4326, name=["x", "y", "p"])
    ruta = geo.guardar(capa, tmp_path / "r.gpx", gpx_como="route")
    assert "una por parte" in capsys.readouterr().out
    assert list(geo.cargar_gpx(ruta, capa="routes")["name"]) == ["x", "y", "y"]
    assert "<trk>" not in ruta.read_text(encoding="utf-8")


def _poligono_utm(lado=100.0, **attrs):
    import geopandas as gpd
    from shapely.geometry import box

    return gpd.GeoDataFrame(
        attrs,
        geometry=[box(645000, 2270000, 645000 + lado, 2270000 + lado)]
        * len(next(iter(attrs.values()))),
        crs=32613,
    )


def test_gpx_6_decimales_por_defecto_y_atributos(tmp_path):
    import re

    capa = _poligono_utm(SUPERFICIE=[1.0, 1.0], CLAVE=["A", "B"])
    ruta = geo.guardar(capa, tmp_path / "p.gpx")
    texto = open(ruta, encoding="utf-8").read()
    numeros = re.findall(r'<trkpt lat="([^"]+)" lon="([^"]+)"', texto)
    numeros = [n for par in numeros for n in par]
    assert numeros and all(len(n.split(".")[1]) <= 6 for n in numeros)
    # GPX vanilla: sin <extensions>; CLAVE da el <name> y el resto se descarta
    assert "<extensions>" not in texto and "SUPERFICIE" not in texto
    assert "<name>A</name>" in texto


def test_redondeo_no_quita_vertices_de_poligono_chico(tmp_path):
    capa = _poligono_utm(lado=5.0, CLAVE=["A"])  # 25 m2 < 0.01 ha
    ruta = geo.guardar(capa, tmp_path / "p.kml")
    leida = geo.cargar(ruta)
    assert len(leida.geometry.iloc[0].exterior.coords) == 5


def test_decimales_fuera_de_formato_geografico_falla(tmp_path):
    with pytest.raises(ValueError, match="decimales= solo aplica"):
        geo.guardar(_poligono_utm(CLAVE=["A"]), tmp_path / "p.shp", decimales=6)
    assert not (tmp_path / "p.shp").exists()


def test_shape_area_esri(tmp_path, capsys):
    capa = _poligono_utm(Shape_Area=[10000.0])  # m2, cuadra
    geo.guardar(capa, tmp_path / "a.gpkg")
    assert "no cuadra" not in capsys.readouterr().out
    # en 4326 tambien se compara (elipsoide): un 0 de ESRI avisa
    geo.guardar(_poligono_utm(SUP_HA=[0.0]).to_crs(4326), tmp_path / "b.gpkg")
    assert "'SUP_HA' no cuadra" in capsys.readouterr().out


def test_gpx_solo_esquema_gpx_y_avisa_lo_que_descarta(tmp_path, capsys):
    import xml.etree.ElementTree as ET

    import geopandas as gpd
    from shapely.geometry import Point

    capa = gpd.GeoDataFrame(
        {"NAME": ["p1"], "ELEVATION": [12.5], "SUP (ha)": [1.0], "Año/mes": ["a"]},
        geometry=[Point(-104.5, 20.5)],
        crs=4326,
    )
    ruta = geo.guardar(capa, tmp_path / "p.gpx")
    ET.parse(ruta)  # nombres no XML ya no llegan al archivo
    texto = open(ruta, encoding="utf-8").read()
    assert "<name>p1</name>" in texto and "<ele>12.5</ele>" in texto
    assert "<extensions>" not in texto
    assert "se descartan ['SUP (ha)', 'Año/mes']" in capsys.readouterr().out


def test_gpx_siempre_lleva_name(tmp_path):
    import xml.etree.ElementTree as ET

    def nombres(ruta):
        raiz = ET.parse(ruta).getroot()
        return [e.text for e in raiz.iter("{http://www.topografix.com/GPX/1/1}name")]

    # Id constante no distingue: sale del nombre del archivo
    assert nombres(geo.guardar(_poligono_utm(Id=[0, 0]), tmp_path / "pred.gpx")) == [
        "pred 1",
        "pred 2",
    ]
    # CLAVE única sí
    assert nombres(geo.guardar(_poligono_utm(CLAVE=["A", "B"]), tmp_path / "c.gpx")) == [
        "A",
        "B",
    ]


def test_gpx_avisa_limite_de_puntos_garmin(tmp_path, capsys):
    import geopandas as gpd
    from shapely.geometry import LineString

    linea = LineString([(-104 + i * 1e-5, 20) for i in range(10_001)])
    geo.guardar(gpd.GeoDataFrame(geometry=[linea], crs=4326), tmp_path / "l.gpx")
    assert "1 track(s) con más de 10000 puntos" in capsys.readouterr().out


def test_gpx_descarta_entidades_sin_coordenada(tmp_path, capsys):
    """Un punto nulo tronaba en inglés; uno vacío salía lat="nan"; una línea nula, <trk> vacío."""
    import geopandas as gpd
    from shapely.geometry import LineString, Point

    pts = gpd.GeoDataFrame(
        geometry=[Point(500000, 2300000), None, Point(), Point(500100, 2300100)],
        crs=32613,
    )
    ruta = geo.guardar(pts, tmp_path / "p.gpx")
    assert "2 entidad(es) sin coordenada" in capsys.readouterr().out
    assert len(gpd.read_file(ruta, layer="waypoints")) == 2
    assert "nan" not in ruta.read_text(encoding="utf-8")

    lin = gpd.GeoDataFrame(
        geometry=[LineString([(500000, 2300000), (500100, 2300100)]), None], crs=32613
    )
    ruta = geo.guardar(lin, tmp_path / "l.gpx")
    assert "1 entidad(es) sin coordenada" in capsys.readouterr().out
    assert ruta.read_text(encoding="utf-8").count("<trk>") == 1


def test_gpx_sin_ninguna_coordenada_falla_claro(tmp_path):
    import geopandas as gpd

    for geoms in ([None, None], []):
        capa = gpd.GeoDataFrame(geometry=geoms, crs=32613)
        with pytest.raises(ValueError, match="ninguna entidad con coordenada"):
            geo.guardar(capa, tmp_path / "v.gpx")


def test_error_de_capa_desconocido_sale_en_espanol():
    from pyogrio.errors import FeatureError

    from geophis._rutas import _traducir_errores

    with pytest.raises(ValueError, match="GDAL no pudo con 'x.gpx': algo raro"):
        with _traducir_errores("x.gpx"):
            raise FeatureError("algo raro")


def test_la_elevacion_de_los_puntos_va_a_ele(tmp_path):
    g = gpd.GeoDataFrame(geometry=[Point(-104, 20, 5), Point(-104, 21)], crs=4326)
    geo.guardar(g, tmp_path / "p.gpx")
    elevacion = geo.cargar_waypoints(tmp_path / "p.gpx")["ELEVATION"]
    assert elevacion.iloc[0] == 5 and elevacion.isna().iloc[1]


@pytest.mark.parametrize("eles, con_z", [((5, 6), True), ((5, None), False)])
def test_waypoints_a_linea_conservan_la_elevacion(tmp_path, capsys, eles, con_z):
    ruta = tmp_path / "w.gpx"
    wpts = "".join(
        f'<wpt lat="2{i}" lon="-104">{"" if e is None else f"<ele>{e}</ele>"}</wpt>'
        for i, e in enumerate(eles)
    )
    ruta.write_text(
        '<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1">'
        f"{wpts}</gpx>"
    )
    pts = geo.cargar_waypoints(ruta)
    assert list(pts.has_z) == [e is not None for e in eles]
    assert geo.puntos_a_linea(pts).has_z.iloc[0] == con_z
    assert ("vienen sin elevación" in capsys.readouterr().out) != con_z


@pytest.mark.parametrize("capa", ["waypoints", "routes", "tracks"])
def test_leer_cabecera_da_los_campos_de_cargar_gpx(tmp_path, capa):
    # con los de GDAL (`name`, `ele`), una interfaz ofrecía campos que no existen al
    # convertir
    ruta = tmp_path / "t.gpx"
    punto = '{} lat="20" lon="-104"><ele>5</ele></{}>'
    rtept, trkpt = (f"<{punto.format(p, p)}" * 2 for p in ("rtept", "trkpt"))
    ruta.write_text(
        '<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1">'
        f"<{punto.format('wpt', 'wpt')}<rte><name>r</name>{rtept}</rte>"
        f"<trk><name>t</name><trkseg>{trkpt}</trkseg></trk></gpx>"
    )
    leidos = geo.cargar_gpx(ruta, capa)
    campos = [c for c in leidos.columns if c != leidos.geometry.name]
    assert geo.leer_cabecera(ruta, capa)["campos"] == campos
