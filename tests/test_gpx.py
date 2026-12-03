"""Comprueba la conversion GPX -> tabla de atributos limpia (waypoints y tracks).

Los GPX se generan al vuelo con el mismo esquema que exporta el Garmin,
para no tener que mantener archivos GPS reales en el repo.
"""

import pytest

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
# ponytail: sin tramo de 1 punto; GDAL no puede ni leer la capa tracks con eso
# (ver test_cargar_tracks_tramo_de_un_punto_falla_claro).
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


def test_cargar_tracks_tramo_de_un_punto_falla_claro(gpx):
    roto = TRK.replace(
        "  </trk>",
        "    <trkseg>\n"
        '      <trkpt lat="20.54" lon="-104.54"><time>2026-02-20T16:00:00Z</time></trkpt>\n'
        "    </trkseg>\n"
        "  </trk>",
    )
    with pytest.raises(ValueError, match="tramo de un solo punto"):
        geo.cargar_tracks(gpx(roto))


def test_convertir_gpx_con_tramo_roto_falla_claro(gpx, tmp_path):
    """El sondeo de capas tragaba el error y convertía la capa vacía de waypoints."""
    roto = TRK.replace(
        "  </trk>",
        "    <trkseg>\n"
        '      <trkpt lat="20.54" lon="-104.54"><time>2026-02-20T16:00:00Z</time></trkpt>\n'
        "    </trkseg>\n"
        "  </trk>",
    )
    with pytest.raises(ValueError, match="tramo de un solo punto"):
        geo.convertir(gpx(roto), tmp_path / "salida.shp")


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


def test_cargar_gpx_elige_la_capa_con_datos(tmp_path):
    ruta = tmp_path / "w.gpx"
    ruta.write_text(WPT, encoding="utf-8")
    assert len(geo.cargar_gpx(ruta)) == 1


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
