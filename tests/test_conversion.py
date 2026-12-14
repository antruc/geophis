"""Tests de conversión de formato (SHP <-> GPX, SHP -> KMZ).

La lógica propia que probamos es la reproyección automática a EPSG:4326;
el ruteo de capas y el driver KMZ los pone GDAL. El test de KMZ falla si
tu build de GDAL no trae el driver LIBKML: sirve de verificación.
"""

import os

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString, MultiPoint, Point

import geophis as geo

# Coords en UTM 13N (metros) dentro de la zona de operación.
_LINEA_UTM = LineString([(300000, 2600000), (300100, 2600100)])
_PUNTO_UTM = Point(300000, 2600000)


def test_shp_a_gpx_track_reproyecta_a_4326(tmp_path, gdf):
    g = gdf(_LINEA_UTM)  # crs=32613 por defecto
    ruta = str(tmp_path / "ruta.gpx")
    geo.guardar(g, ruta)  # gpx_como="track" por defecto

    r = gpd.read_file(ruta, layer="tracks")  # el GPS aquí trabaja con tracks
    assert len(r) >= 1
    # tras reproyectar, las coords son lon/lat: México ~ (-106, 23).
    minx, miny, maxx, maxy = r.total_bounds
    assert minx < -90 and 10 < maxy < 40


def test_shp_a_gpx_route(tmp_path, gdf):
    g = gdf(_LINEA_UTM)
    ruta = str(tmp_path / "ruta.gpx")
    geo.guardar(g, ruta, gpx_como="route")
    assert len(gpd.read_file(ruta, layer="routes")) >= 1


def test_gpx_de_vuelta_a_shp(tmp_path, gdf):
    g = gdf(_LINEA_UTM)
    gpx = str(tmp_path / "ruta.gpx")
    geo.guardar(g, gpx)

    r = geo.cargar(gpx, capa="tracks")
    shp = str(tmp_path / "vuelta.shp")
    geo.guardar(r, shp)
    assert len(geo.cargar(shp)) >= 1


def test_shp_a_kmz(tmp_path, gdf, cuadrado):
    # Falla si GDAL no tiene el driver LIBKML: eso es lo que queremos saber.
    g = gdf(cuadrado(x=300000, y=2600000))
    ruta = str(tmp_path / "predio.kmz")
    geo.guardar(g, ruta)
    assert os.path.exists(ruta) and os.path.getsize(ruta) > 0


def test_convertir_gpx_solo_tracks_autodetecta_capa(tmp_path, gdf):
    # Un GPX de solo tracks leído a secas sale vacío; convertir debe encontrarlo.
    g = gdf(_LINEA_UTM)
    gpx = str(tmp_path / "solo_track.gpx")
    geo.guardar(g, gpx)  # escribe track
    # capa por defecto (waypoints) vacía; la pedimos explícita para no
    # disparar el aviso de multicapa de pyogrio.
    assert len(gpd.read_file(gpx, layer="waypoints")) == 0

    shp = str(tmp_path / "de_track.shp")
    geo.convertir(gpx, shp)
    assert len(geo.cargar(shp)) >= 1


def test_puntos_con_atributos_ida_y_vuelta(tmp_path, capsys):
    # Antes revento con "Error adding field 'NAME'": GPX_USE_EXTENSIONS no
    # llegaba a GDAL. Es justo el SHP que sale de convertir un GPX de waypoints.
    g = gpd.GeoDataFrame(
        {"NAME": ["P1", "P2"], "ELEVATION": [5.0, 6.0], "CLAVE": ["a", "b"]},
        geometry=[_PUNTO_UTM, MultiPoint([(300050, 2600050), (300060, 2600060)])],
        crs=32613,
    )
    gpx = str(tmp_path / "pts.gpx")
    geo.guardar(g, gpx, gpx_como="track")  # SHP no mezcla Point y MultiPoint
    assert "gpx_como no aplica" in capsys.readouterr().out

    w = gpd.read_file(gpx, layer="waypoints")
    assert list(w["name"]) == ["P1", "P2", "P2"]  # el multipunto se separa
    assert "ogr_CLAVE" not in w.columns  # GPX vanilla: CLAVE se descarta
    assert list(w["ele"]) == [5.0, 6.0, 6.0]  # ELEVATION -> <ele>
    # GPX -> SHP (NAME, LAYER, ELEVATION...) -> GPX, sin tocar campos
    geo.convertir(gpx, str(tmp_path / "vuelta.shp"))
    geo.convertir(str(tmp_path / "vuelta.shp"), str(tmp_path / "vuelta.gpx"))
    assert len(gpd.read_file(str(tmp_path / "vuelta.gpx"), layer="waypoints")) == 3


def test_convertir_gpx_solo_punto(tmp_path, gdf):
    g = gdf(_PUNTO_UTM)
    gpx = str(tmp_path / "solo_punto.gpx")
    geo.guardar(g, gpx)  # punto -> waypoints
    shp = str(tmp_path / "de_punto.shp")
    geo.convertir(gpx, shp)
    r = geo.cargar(shp)
    assert len(r) == 1 and r.geom_type.iloc[0] == "Point"


def test_esquemas_habituales_shp_kml_geojson(tmp_path):
    """Cada formato con el esquema que escriben ArcGIS, Google Earth y el RFC."""
    from shapely.geometry import box

    capa = gpd.GeoDataFrame(
        {"Id": [7, 8], "SUPERFICIE": [59.0160510337, 45.4594056003]},
        geometry=[box(300000, 2600000, 300100, 2600100)] * 2,
        crs=32613,
    )
    capa = geo.calcular_superficie(capa, "SUP")  # 2 decimales
    capa = geo.calcular_longitud(capa, "PERIM", decimales=3)

    # SHP: decimales de los datos y ancho 19 (Double de ArcGIS), no 24.15
    geo.guardar(capa, tmp_path / "p.shp")
    t = geo.listar_campos(tmp_path / "p.shp").set_index("campo")
    assert t.loc["SUP", ["ancho", "decimales"]].tolist() == [19, 2]
    assert t.loc["PERIM", ["ancho", "decimales"]].tolist() == [19, 2]  # 400.0
    geo.guardar(geo.calcular_campo(capa, "PERIM", "PERIM + 0.125"), tmp_path / "q.shp")
    q = geo.listar_campos(tmp_path / "q.shp").set_index("campo")
    assert q.loc["PERIM", "decimales"] == 3
    assert t.loc["SUPERFICIE", "decimales"] == 10
    assert geo.cargar(tmp_path / "p.shp")["SUP"].tolist() == [1.0, 1.0]

    # KML: Document > Folder, enteros `int` e `Id` dentro del <Schema>
    geo.guardar(capa, tmp_path / "p.kml")
    texto = open(tmp_path / "p.kml", encoding="utf-8").read()
    assert "<Folder" in texto and texto.count("<Document") == 1
    assert '<SimpleField name="Id" type="int"/>' in texto
    assert geo.cargar(tmp_path / "p.kml")["Id"].tolist() == [7, 8]  # no `Id2`

    # GeoJSON: sin ruido de coma flotante (17 cifras daban ...700002)
    geo.guardar(capa, tmp_path / "p.geojson")
    assert '"SUPERFICIE": 59.0160510337,' in open(tmp_path / "p.geojson").read()


def _placemark(nombre, clave, x, extra=""):
    filas = "".join(
        f"<tr><td>{c}</td><td>{v}</td></tr>"
        for c, v in (("CLAVE", clave), ("ET_X", x), ("NOTA", "&lt;Null&gt;"))
    )
    return (
        f"<Placemark><name>{nombre}</name><description><![CDATA[<html><body>"
        f"<table><tr><td>0</td></tr><tr><td><table>{filas}</table></td></tr>"
        f"</table></body></html>]]></description>{extra}"
        "<Point><coordinates>-104.75,20.30,0</coordinates></Point></Placemark>"
    )


def test_cargar_kml_quita_presentacion_y_saca_tabla_de_arcgis(tmp_path):
    kml = tmp_path / "arcgis.kml"
    cabeza = '<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
    kml.write_text(
        cabeza
        + _placemark("1", "007", "525499.08697")
        + _placemark("2", "012", "525527.29486", "<visibility>0</visibility>")
        + "</Document></kml>",
        encoding="utf-8",
    )
    g = geo.cargar(kml)
    # sin dato se van; visibility=0 (oculto) no es el default y se queda
    for c in (
        "timestamp",
        "tessellate",
        "extrude",
        "icon",
        "altitudeMode",
        "description",
    ):
        assert c not in g.columns
    assert "visibility" in g.columns
    # la tabla de ArcGIS como columnas: ceros a la izquierda siguen texto
    assert g["CLAVE"].tolist() == ["007", "012"]
    assert g["ET_X"].tolist() == [525499.08697, 525527.29486]
    assert g["NOTA"].isna().all()
    assert g.columns[-1] == g.geometry.name

    # sin la tabla en todas las filas, description queda como está
    kml.write_text(
        cabeza
        + _placemark("1", "007", "1")
        + "<Placemark><description>Unknown Point Type</description>"
        "<Point><coordinates>-104.75,20.30,0</coordinates></Point></Placemark>"
        + "</Document></kml>",
        encoding="utf-8",
    )
    assert "description" in geo.cargar(kml).columns


def test_convertir_pasa_gpx_como_route(tmp_path, gdf):
    shp = tmp_path / "linea.shp"
    geo.guardar(gdf(_LINEA_UTM), shp)
    geo.convertir(shp, tmp_path / "linea.gpx", gpx_como="route")
    assert len(gpd.read_file(tmp_path / "linea.gpx", layer="routes")) >= 1


def test_convertir_pasa_capa(tmp_path, gdf):
    gpx = tmp_path / "t.gpx"
    geo.guardar(gdf(_LINEA_UTM), gpx)  # escribe tracks
    geo.convertir(gpx, tmp_path / "t.geojson", capa="tracks")
    assert (tmp_path / "t.geojson").exists()


def test_convertir_tabla_xy_con_transformar(tmp_path):
    # x/y eligen cargar_puntos; transformar va entre cargar y guardar
    csv = tmp_path / "p.csv"
    pd.DataFrame(
        {"X": [300000, 300100, 300200], "Y": [2600000, 2600100, 2600000]}
    ).to_csv(csv, index=False)
    shp = tmp_path / "l.shp"
    geo.convertir(csv, shp, x="X", y="Y", crs=32613, transformar=geo.puntos_a_linea)
    r = geo.cargar(shp)
    assert list(r.geom_type) == ["LineString"] and r.crs.to_epsg() == 32613
    with pytest.raises(ValueError, match="falta el sistema de coordenadas"):
        geo.convertir(csv, shp, x="X", y="Y")


def test_guardar_tabla_puntos_con_xy_y_lineas_solo_atributos(tmp_path, gdf, capsys):
    mp = gdf(
        MultiPoint([(300000, 2600000), (300100, 2600100)]), _PUNTO_UTM, None, id=[1, 2, 3]
    )
    t = pd.read_csv(geo.guardar(mp, tmp_path / "s.csv"))
    # un multipunto sale en una fila por punto; la fila sin geometría no quita X/Y
    assert list(t["id"]) == [1, 1, 2, 3]
    assert list(t["X"][:3]) == [300000, 300100, 300000] and t["X"].isna().iloc[3]
    assert list(pd.read_excel(geo.guardar(mp, tmp_path / "s.xlsx")).columns) == [
        "id",
        "X",
        "Y",
    ]

    lin = gdf(_LINEA_UTM, id=[7])
    assert list(pd.read_csv(geo.guardar(lin, tmp_path / "l.csv")).columns) == ["id"]
    assert "solo los atributos" in capsys.readouterr().out
    with pytest.raises(ValueError, match="solo aplica a .shp"):
        geo.guardar(lin, tmp_path / "l.csv", anchos={"id": 5})


def test_cargar_puntos_orden_estable(tmp_path):
    csv = tmp_path / "p.csv"
    # con quicksort (el de pandas) los empates de k salen desordenados
    k = [i % 3 for i in range(20)]
    pd.DataFrame({"x": range(20), "y": [0] * 20, "k": k}).to_csv(csv, index=False)
    esperado = sorted(range(20), key=lambda i: k[i])  # sorted de Python es estable
    assert list(geo.cargar_puntos(csv, epsg=32613, orden="k")["x"]) == esperado

    # una celda de texto en Excel mezcla la columna: falla en español, no con pandas
    mezcla = tmp_path / "m.xlsx"
    pd.DataFrame({"x": [0, 1], "y": [0, 0], "k": [1, "b"]}).to_excel(mezcla, index=False)
    with pytest.raises(
        ValueError, match=r"cargar_puntos: la columna 'k' mezcla números y texto"
    ):
        geo.cargar_puntos(mezcla, epsg=32613, orden="k")
