"""Tests de conversión de formato (SHP <-> GPX, SHP -> KMZ).

La lógica propia que probamos es la reproyección automática a EPSG:4326;
el ruteo de capas y el driver KMZ los pone GDAL. El test de KMZ falla si
tu build de GDAL no trae el driver LIBKML: sirve de verificación.
"""

import os

import geopandas as gpd
import pandas as pd
import pyogrio
import pytest
from shapely.geometry import GeometryCollection, LineString, MultiPoint, Point, Polygon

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


def test_gpx_de_vuelta_a_shp(tmp_path, gdf):
    g = gdf(_LINEA_UTM)
    gpx = str(tmp_path / "ruta.gpx")
    geo.guardar(g, gpx)

    r = geo.cargar(gpx, capa="tracks")
    shp = str(tmp_path / "vuelta.shp")
    geo.guardar(r, shp)
    assert len(geo.cargar(shp)) >= 1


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


_WPT = '<wpt lat="20" lon="-105"><name>w</name></wpt>'
_RTE = (
    '<rte><name>r</name><rtept lat="20" lon="-105"/><rtept lat="20.1" lon="-105"/></rte>'
)
_TRK = (
    '<trk><name>t</name><trkseg><trkpt lat="20" lon="-105"/>'
    '<trkpt lat="20.1" lon="-105"/></trkseg></trk>'
)


def _gpx(ruta, cuerpo):
    ruta.write_text(
        '<gpx version="1.1" creator="GaiaGPS" xmlns="http://www.topografix.com/GPX/1/1">'
        f"{cuerpo}</gpx>",
        encoding="utf-8",
    )
    return ruta


def test_convertir_todo_gpx_mixto(tmp_path):
    gpx = _gpx(tmp_path / "gaia.gpx", _WPT + _RTE + _TRK)
    rutas = geo.convertir_todo(gpx, tmp_path / "s.shp")
    assert [os.path.basename(r) for r in rutas] == ["s_puntos.shp", "s_lineas.shp"]
    assert len(geo.cargar(rutas[0])) == 1
    lineas = geo.cargar(rutas[1])
    assert list(lineas["CAPA"]) == ["routes", "tracks"]
    # `name` de la ruta y `NAME` del track caen en un solo campo
    assert [list(lineas[c]) for c in lineas.columns if c.upper() == "NAME"] == [
        ["r", "t"]
    ]


def test_convertir_avisa_de_las_capas_que_deja_fuera(tmp_path, capsys):
    geo.convertir(_gpx(tmp_path / "a.gpx", _WPT + _TRK), tmp_path / "a.shp")
    assert "quedan fuera otras con datos: tracks (1)" in capsys.readouterr().out
    geo.convertir(_gpx(tmp_path / "b.gpx", _TRK), tmp_path / "b.shp")
    geo.convertir(tmp_path / "a.gpx", tmp_path / "c.shp", capa="tracks")
    assert "quedan fuera" not in capsys.readouterr().out


def _kml(ruta, *carpetas):
    cuerpo = "".join(
        f"<Folder><name>{nombre}</name>"
        + "".join(f"<Placemark><name>{nombre}</name>{g}</Placemark>" for g in geoms)
        + "</Folder>"
        for nombre, geoms in carpetas
    )
    ruta.write_text(
        f'<kml xmlns="http://www.opengis.net/kml/2.2"><Document>{cuerpo}</Document></kml>',
        encoding="utf-8",
    )
    return ruta


_P = "<Point><coordinates>-105,20</coordinates></Point>"
_L = "<LineString><coordinates>-105,20 -105.1,20.1</coordinates></LineString>"
_A = (
    "<Polygon><outerBoundaryIs><LinearRing><coordinates>-105,20 -105.1,20 "
    "-105.1,20.1 -105,20</coordinates></LinearRing></outerBoundaryIs></Polygon>"
)


def test_kml_con_la_primera_carpeta_vacia(tmp_path, capsys):
    kml = _kml(
        tmp_path / "g.kml",
        ("vacía", []),
        ("A &amp; B", [_P, _L]),
        ("ñ", [_A, f"<MultiGeometry>{_P}{_L}</MultiGeometry>"]),
    )
    assert len(geo.cargar(kml)) == 2
    assert "está vacía; se lee 'A & B'" in capsys.readouterr().out
    assert geo.leer_cabecera(kml)["capa"] == "A & B"
    assert "mezcla" not in capsys.readouterr().out  # ya lo dice en `tipos`

    rutas = geo.convertir_todo(kml, tmp_path / "g.shp")
    assert "mezcla" not in capsys.readouterr().out  # se separa: no hay nada que avisar
    capas = {os.path.basename(r): list(geo.cargar(r)["CAPA"]) for r in rutas}
    assert capas == {
        "g_puntos.shp": ["A & B", "ñ"],  # la colección se parte entre los dos
        "g_lineas.shp": ["A & B", "ñ"],
        "g_poligonos.shp": ["ñ"],
    }


def test_convertir_todo_un_tipo_nulas_y_multipuntos(tmp_path, gdf, capsys):
    origen = tmp_path / "p.geojson"
    multi = MultiPoint([(300000, 2600000), (300100, 2600100)])
    gdf(_PUNTO_UTM, multi, None, GeometryCollection(), CAPA=list("abcd")).to_crs(
        4326
    ).to_file(origen)
    rutas = geo.convertir_todo(origen, tmp_path / "p.shp")
    assert rutas == [str(tmp_path / "p.shp")]  # un solo tipo: sin sufijo
    assert list(geo.cargar(rutas[0])["CAPA"]) == ["a", "b"]
    assert "2 entidad(es)" in capsys.readouterr().out


def test_convertir_todo_capas_en_otro_crs(tmp_path, gdf):
    gpkg = tmp_path / "v.gpkg"
    gdf(_PUNTO_UTM, CAPA=["x"]).to_file(gpkg, layer="uno")
    gdf(_PUNTO_UTM).to_crs(4326).to_file(gpkg, layer="dos")
    (ruta,) = geo.convertir_todo(gpkg, tmp_path / "v.shp")
    r = geo.cargar(ruta)
    assert list(r["CAPA_ORIG"]) == ["uno", "dos"] and r.crs.to_epsg() == 32613
    assert r.geometry.iloc[1].distance(_PUNTO_UTM) < 0.01


def _capas_gpkg(ruta, **capas):
    """Un .gpkg con una capa de un punto por cada `nombre=(x, y, crs)`."""
    for nombre, (x, y, crs) in capas.items():
        g = gpd.GeoDataFrame({"a": [1]}, geometry=[Point(x, y)], crs=crs)
        g.to_file(ruta, layer=nombre)
    return ruta


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
@pytest.mark.parametrize("orden", [1, -1])
@pytest.mark.parametrize("ext", ["geojson", "gpkg", "shp"])
def test_convertir_todo_grados_y_metros_sin_crs_falla(tmp_path, orden, ext):
    capas = {"metros": (600000, 2200000, None), "grados": (-104, 20, None)}
    gpkg = _capas_gpkg(tmp_path / "v.gpkg", **dict(list(capas.items())[::orden]))
    salida = tmp_path / f"s.{ext}"
    for crs in (32613, 4326):
        with pytest.raises(ValueError, match=r"\['grados'\].* \['metros'\] no"):
            geo.convertir_todo(gpkg, salida, crs=crs)
    assert not salida.exists()
    geo.convertir_todo(gpkg, salida, capa="grados", crs=4326)  # la salida que propone
    assert geo.cargar(salida).geometry.iloc[0].distance(Point(-104, 20)) < 1e-6


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
def test_convertir_todo_asigna_crs_solo_a_la_capa_que_no_lo_trae(tmp_path):
    gpkg = _capas_gpkg(
        tmp_path / "v.gpkg", con=(600000, 2200000, 32613), sin=(400000, 2200000, None)
    )
    (ruta,) = geo.convertir_todo(gpkg, tmp_path / "v.shp", crs=32614)
    r = geo.cargar(ruta)
    esperado = gpd.GeoSeries([Point(400000, 2200000)], crs=32614).to_crs(32613).iloc[0]
    assert r.crs.to_epsg() == 32613 and r.geometry.iloc[0] == Point(600000, 2200000)
    assert r.geometry.iloc[1].distance(esperado) < 0.01


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
def test_convertir_todo_sin_crs_dice_que_capas_no_lo_traen(tmp_path):
    sin = (400000, 2200000, None)
    una = _capas_gpkg(tmp_path / "una.gpkg", con=(600000, 2200000, 32613), sin=sin)
    with pytest.raises(
        ValueError, match=r"la capa 'sin' no trae CRS.*\n.*convertir_todo"
    ):
        geo.convertir_todo(una, tmp_path / "s.shp")
    varias = _capas_gpkg(tmp_path / "v.gpkg", **{f"c{i}": sin for i in range(7)})
    with pytest.raises(ValueError, match=r"las capas 'c0', .*'c4' y 2 más no traen CRS"):
        geo.convertir_todo(varias, tmp_path / "s.shp")


def test_convertir_todo_crs_distinto_falla_si_todas_lo_traen(tmp_path):
    punto = (600000, 2200000, 32613)
    gpkg = _capas_gpkg(tmp_path / "v.gpkg", uno=punto, dos=punto)
    with pytest.raises(ValueError, match="ya trae CRS EPSG:32613"):
        geo.convertir_todo(gpkg, tmp_path / "v.shp", crs=32614)


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
@pytest.mark.parametrize(
    "x, y, crs, aviso",
    [
        (-104, 20, 32613, "parecen estar en grados y EPSG:32613 no lo está"),
        (600000, 2200000, 4326, "no parecen estar en grados y EPSG:4326 sí lo está"),
        (-104, 20, 4326, None),
        (600000, 2200000, 32613, None),
    ],
)
def test_crs_que_no_encaja_con_las_coordenadas_avisa(tmp_path, capsys, x, y, crs, aviso):
    utm = (600000, 2200000, 32613)
    una = _capas_gpkg(tmp_path / "una.gpkg", sin=(x, y, None))
    dos = _capas_gpkg(tmp_path / "dos.gpkg", con=utm, sin=(x, y, None))
    csv = tmp_path / "p.csv"
    csv.write_text(f"x,y\n{x},{y}\n", encoding="utf-8")
    capsys.readouterr()
    for leer in (
        lambda: geo.cargar(una, crs=crs),
        lambda: geo.convertir(una, tmp_path / "s.gpkg", crs=crs),
        lambda: geo.convertir_todo(dos, tmp_path / "t.gpkg", crs=crs),
        lambda: geo.cargar_puntos(csv, epsg=crs),
    ):
        leer()
        salida = capsys.readouterr().out
        assert salida.count("estar en grados") == (aviso is not None)
        assert aviso is None or f"las coordenadas {aviso}" in salida


def test_shp_no_convierte_poligonos_en_lineas(tmp_path, gdf, cuadrado):
    # con la línea primero, GDAL escribía el polígono como su contorno, sin error
    with pytest.raises(ValueError, match="mezcla.*LineString.*Polygon"):
        geo.guardar(gdf(_LINEA_UTM, cuadrado()), tmp_path / "m.shp")
    assert not (tmp_path / "m.shp").exists()


def test_convertir_todo_tabla_xy_dice_que_es_una_tabla(tmp_path):
    # decía "no tiene entidades", y el CSV sí las tiene
    csv = tmp_path / "p.csv"
    csv.write_text("x,y\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="es una tabla"):
        geo.convertir_todo(csv, tmp_path / "p.shp")


@pytest.mark.parametrize("ext", ["kml", "kmz"])
def test_kml_escribe_las_defectuosas_de_origen_y_avisa(tmp_path, gdf, capsys, ext):
    """Una sola bloqueaba el archivo entero, y lo que exporta Gaia las trae."""
    quieta = LineString([(-105, 20)] * 4)
    mono = Polygon([(-105, 20), (-104, 21), (-104, 20), (-105, 21)])
    buena = Polygon([(-105, 20), (-104, 20), (-104, 21)])
    ruta = geo.guardar(gdf(quieta, mono, buena, crs=4326), tmp_path / f"d.{ext}")
    aviso = capsys.readouterr().out
    assert "2 de 3 geometrías vienen defectuosas de origen" in aviso
    assert "todos sus puntos en el mismo lugar" in aviso and "redondear" not in aviso
    leida = geo.cargar(ruta)
    assert [len(g.exterior.coords) for g in leida.geometry[1:]] == [5, 4]
    # el modo estricto vuelve a su sitio para quien use GDAL después
    assert pyogrio.get_gdal_config_option("LIBKML_STRICT_COMPLIANCE") is None

    geo.guardar(gdf(buena, crs=4326), tmp_path / f"b.{ext}")
    assert "defectuosas" not in capsys.readouterr().out


def test_kml_distingue_el_defecto_que_causa_el_redondeo(tmp_path, gdf, capsys):
    tira = Polygon([(0, 0), (1, 1e-7), (1, 2e-7), (0, 1e-7)])  # 1 cm de ancho
    geo.guardar(gdf(tira, crs=4326), tmp_path / "t.kml")
    aviso = capsys.readouterr().out
    assert "al pasar a grados y redondear" in aviso and "decimales=9" in aviso
    assert "de origen" not in aviso
    geo.guardar(gdf(tira, crs=4326), tmp_path / "t.kml", decimales=9)
    assert "defectuosas" not in capsys.readouterr().out


def test_kml_con_crs_mal_asignado_falla_claro(tmp_path, gdf):
    # metros rotulados como grados, también si hay un polígono defectuoso
    mono = Polygon([(5e5, 23e5), (5e5 + 9, 23e5 + 9), (5e5 + 9, 23e5), (5e5, 23e5 + 9)])
    with pytest.raises(ValueError, match="mal asignado el CRS"):
        geo.guardar(gdf(mono, crs=4326), tmp_path / "m.kml")
    assert not (tmp_path / "m.kml").exists()


@pytest.mark.parametrize(
    "error",
    [
        OSError("disco lleno"),
        OSError(28, "No space left on device"),  # ignora lo que se añada a `args`
        ValueError("no se pudo\n   Haz: otra cosa"),
        RuntimeError("de una dependencia"),
    ],
)
def test_convertir_todo_dice_que_quedo_escrito(tmp_path, monkeypatch, capsys, error):
    from geophis import archivo

    guardar = archivo.guardar

    def falla_en_lineas(gdf, ruta, **kw):
        if "lineas" in ruta:
            raise error
        return guardar(gdf, ruta, **kw)

    monkeypatch.setattr(archivo, "guardar", falla_en_lineas)
    gpx = _gpx(tmp_path / "g.gpx", _WPT + _TRK)
    with pytest.raises(type(error)) as e:
        geo.convertir_todo(gpx, tmp_path / "s.shp")
    # quien quita la línea `Haz:` no pierde las rutas
    visto = [x for x in str(e.value).split("\n") if not x.lstrip().startswith("Haz:")]
    assert "s_puntos.shp" in "\n".join(visto) + capsys.readouterr().out
    assert (tmp_path / "s_puntos.shp").exists()


def test_contar_gpx_da_lo_mismo_que_gdal(tmp_path, monkeypatch):
    from geophis import archivo

    gpx = _gpx(tmp_path / "m.gpx", _TRK + _WPT * 2 + _RTE + _TRK * 2)
    una_pasada = archivo._contar_gpx(gpx)
    monkeypatch.setattr(archivo, "_contar_gpx", lambda ruta: None)
    gdal = archivo._capas_con_datos(gpx)
    assert list(una_pasada.items()) == list(gdal.items())
    assert gdal == {"waypoints": 2, "routes": 1, "tracks": 3}


def test_gpx_truncado_o_que_no_es_gpx(tmp_path):
    gpx = _gpx(tmp_path / "t.gpx", _WPT + _TRK)
    gpx.write_text(gpx.read_text(encoding="utf-8")[:-30], encoding="utf-8")
    for fn in (geo.leer_cabecera, geo.cargar_gpx):
        with pytest.raises(ValueError, match="dañado o incompleto"):
            fn(gpx)
    gpx.unlink()  # en Windows falla si quedó abierto
    falso = _kml(tmp_path / "falso.gpx", ("A", [_P]))  # GDAL lo reconoce y lo lee
    assert geo.leer_cabecera(falso)["n"] == 1


def test_cabecera_kml_sin_carpetas_vacias(tmp_path):
    kml = _kml(tmp_path / "k.kml", ("V", []), ("A", [_P]), ("B", [_L]))
    assert geo.leer_cabecera(kml)["capas"] == ["A", "B"]
    vacia = geo.leer_cabecera(kml, "V")  # existe, aunque no esté en la lista
    assert (vacia["capa"], vacia["n"], vacia["capas"]) == ("V", 0, ["A", "B"])
    una = geo.leer_cabecera(_kml(tmp_path / "u.kml", ("V", []), ("A", [_P])))
    assert (una["capa"], una["capas"]) == ("A", [])
    nada = geo.leer_cabecera(_kml(tmp_path / "n.kml", ("V", []), ("W", [])))
    assert (nada["capa"], nada["capas"], nada["n"]) == ("V", [], 0)


@pytest.mark.parametrize("leer", [geo.cargar, geo.leer_cabecera, geo.describir])
def test_archivo_sin_capas_sale_en_espanol(tmp_path, leer):
    with pytest.raises(ValueError, match="no tiene ninguna capa"):
        leer(_kml(tmp_path / "v.kml"))


@pytest.mark.parametrize("ext", ["shp", "gpkg", "geojson"])
def test_los_demas_formatos_avisan_de_las_defectuosas(tmp_path, gdf, capsys, ext):
    mono = Polygon([(-105, 20), (-104, 21), (-104, 20), (-105, 21)])
    buena = Polygon([(-105, 20), (-104, 20), (-104, 21)])
    geo.guardar(gdf(buena, mono, None, crs=4326), tmp_path / f"d.{ext}")
    aviso = capsys.readouterr().out
    assert aviso.count("1 de 3 geometrías vienen defectuosas de origen") == 1
    geo.guardar(gdf(buena, None, crs=4326), tmp_path / f"b.{ext}")
    assert "defectuosas" not in capsys.readouterr().out


def _tabla(tmp_path, datos, nombre="t.csv"):
    ruta = tmp_path / nombre
    if isinstance(datos, dict):
        pd.DataFrame(datos).to_excel(ruta, index=False)
    else:
        ruta.write_bytes(datos if isinstance(datos, bytes) else datos.encode("utf-8"))
    return ruta


@pytest.mark.parametrize(
    "cabecera, xy",
    [
        ("id,POINT_X,POINT_Y", ("POINT_X", "POINT_Y")),
        ("id,X_UTM,Y_UTM", ("X_UTM", "Y_UTM")),
        ("id,coord_x,coord_y", ("coord_x", "coord_y")),
        ("id,utm_e,utm_n", ("utm_e", "utm_n")),
        ("id,Este (m),Norte (m)", ("Este (m)", "Norte (m)")),
        ("id,E,N", ("E", "N")),
        ("id,long_dd,lat_dd", ("long_dd", "lat_dd")),
        ("LON,POINT_X,POINT_Y", ("POINT_X", "POINT_Y")),  # nunca una de cada pareja
        ("id,N,clase", (None, None)),  # N sola suele ser un conteo
        ("id,este,clase", ("este", None)),
    ],
)
def test_xy_sugeridas_o_ninguna(tmp_path, cabecera, xy):
    """Antes caía en la primera columna libre: `id` salía como X sin aviso."""
    assert geo.leer_cabecera(_tabla(tmp_path, cabecera + "\n1,2,3\n"))["xy"] == xy


def test_fila_con_un_campo_de_mas_no_corre_las_columnas(tmp_path):
    """pandas tomaba la primera columna como índice: POINT (2270000 15) sin aviso."""
    coma = _tabla(tmp_path, "id,x,y\n1,500000,2270000,\n2,500100,2270100,\n")
    assert geo.cargar_puntos(coma, epsg=32613).geometry.iloc[0] == Point(500000, 2270000)
    with pytest.raises(ValueError, match="más campos que el encabezado"):
        geo.cargar_puntos(_tabla(tmp_path, "id,x,y\n1,500000,2270000,15\n"), epsg=32613)
    with pytest.raises(ValueError, match="línea 3 trae 5 campos y se esperaban 3"):
        geo.cargar_puntos(_tabla(tmp_path, "id,x,y\n1,2,3\n1,2,3,4,5\n"), epsg=32613)
    with pytest.raises(ValueError, match="está vacío"):
        geo.cargar_puntos(_tabla(tmp_path, ""), epsg=32613)


@pytest.mark.parametrize("nombre", ["t.csv", "t.xlsx"])
def test_claves_con_ceros_y_na_se_conservan(tmp_path, nombre):
    datos = {"k": ["007", "012"], "t": ["NA", "None"], "x": [0.5, 1], "y": [0, 1]}
    ruta = tmp_path / nombre
    tabla = pd.DataFrame(datos)
    tabla.to_csv(ruta, index=False) if nombre == "t.csv" else tabla.to_excel(
        ruta, index=False
    )
    g = geo.cargar_puntos(ruta, epsg=32613)
    assert list(g["k"]) == ["007", "012"] and list(g["t"]) == ["NA", "None"]
    assert list(g.geometry) == [Point(0.5, 0), Point(1, 1)]
    assert len(geo.unir_campo(g[["k", "geometry"]], ruta, "k")) == 2


def test_na_en_columna_numerica_es_vacio(tmp_path):
    g = geo.cargar_puntos(_tabla(tmp_path, "x,y,v\n1,2,5\n3,4,NA\n"), epsg=32613)
    assert g["v"].iloc[0] == 5 and pd.isna(g["v"].iloc[1])


def test_excel_que_mezcla_clave_en_texto_y_numero(tmp_path):
    datos = {"x": [1, 2], "y": [1, 2], "k": ["007", 12], 2026: [1, 2]}
    sal = tmp_path / "s.gpkg"
    geo.convertir(_tabla(tmp_path, datos, "t.xlsx"), sal, x="x", y="y", crs=32613)
    g = geo.cargar(sal)
    assert list(g["k"]) == ["007", "12"] and "2026" in g.columns  # encabezado numérico


def test_orden_con_ceros_a_la_izquierda_es_numerico(tmp_path):
    """Como texto, `100` iría antes que `11` y la línea saldría cruzada."""
    ruta = _tabla(tmp_path, "x,y,n\n1,0,100\n2,0,01\n3,0,11\n")
    assert list(geo.cargar_puntos(ruta, epsg=32613, orden="n")["n"]) == [
        "01",
        "11",
        "100",
    ]
    g = geo.ordenar_filas(geo.cargar_puntos(ruta, epsg=32613), "n")
    assert list(g["n"]) == ["01", "11", "100"]


@pytest.mark.parametrize(
    "datos, nombre",
    [
        ("x;y\n500000.5;2270000.5\n", "t.csv"),
        ("x\ty\n500000,5\t2270000,5\n", "t.csv"),
        ("x|y\n500000.5|2270000.5\n", "t.csv"),
        ("sep=;\nx;y\n500000,5;2270000,5\n", "t.csv"),
        ("x\ty\n500000,5\t2270000,5\n".encode("utf-16"), "t.csv"),
        ({"x": ["500000,5"], "y": ["2270000,5"]}, "t.xlsx"),
    ],
)
def test_decimal_y_separador_salen_de_los_datos(tmp_path, datos, nombre):
    g = geo.cargar_puntos(_tabla(tmp_path, datos, nombre), epsg=32613)
    assert g.geometry.iloc[0] == Point(500000.5, 2270000.5)
    assert g["x"].iloc[0] == 500000.5  # la columna también es número


def test_decimal_ambiguo(tmp_path):
    # con `;` la coma sigue siendo decimal, también con tres cifras
    g = geo.cargar_puntos(_tabla(tmp_path, "x;y\n-104,523;20,512\n"), epsg=4326)
    assert g.geometry.iloc[0] == Point(-104.523, 20.512)
    # `"1,2"` entre comillas en un CSV de comas es una lista, no 1.2
    g = geo.cargar_puntos(_tabla(tmp_path, 'x,y,r\n1,2,"1,2"\n'), epsg=32613)
    assert g["r"].iloc[0] == "1,2"
    miles = _tabla(tmp_path, 'x,y\n"500,000","2,270,000"\n')
    with pytest.raises(ValueError, match="separadores de miles"):
        geo.cargar_puntos(miles, epsg=32613)


def test_coordenada_ilegible_queda_nula_y_avisa(tmp_path, capsys):
    ruta = _tabla(tmp_path, "x,y\n1,2\ns/d,3\n,4\n")
    g = geo.cargar_puntos(ruta, epsg=32613)
    assert list(g.geometry.isna()) == [False, True, True] and g["x"].iloc[1] == "s/d"
    salida = capsys.readouterr().out
    # Nahual busca "sin coordenada" para enseñar el aviso
    assert "1 fila(s) sin coordenada legible en 'x' o 'y' ('s/d')" in salida
    assert "1 fila(s) sin coordenada en" in salida
    with pytest.raises(ValueError, match="ninguna fila"):
        geo.cargar_puntos(_tabla(tmp_path, "x,y\ns/d,2\n"), epsg=32613)


def test_columna_geometry_avisa(tmp_path, capsys):
    geo.cargar_puntos(_tabla(tmp_path, "x,y,geometry\n1,2,a\n"), epsg=32613)
    assert "la columna 'geometry' del archivo se pierde" in capsys.readouterr().out


def test_tabla_lleva_la_elevacion(tmp_path, gdf, capsys):
    g = gdf(Point(1, 2, 1500), Point(3, 4))
    t = pd.read_csv(geo.guardar(g, tmp_path / "z.csv"))
    assert t["Z"].iloc[0] == 1500 and pd.isna(t["Z"].iloc[1])
    assert "Z" not in pd.read_csv(geo.guardar(gdf(Point(1, 2)), tmp_path / "p.csv"))
    capsys.readouterr()
    igual = gdf(Point(1, 2, 1500)).assign(Z=1500)
    geo.guardar(igual, tmp_path / "i.csv")
    assert "se reemplaza" not in capsys.readouterr().out
    geo.guardar(igual.assign(Z=7), tmp_path / "d.csv")
    assert "la columna 'Z' se reemplaza" in capsys.readouterr().out


def test_xlsx_admite_zona_control_y_formula(tmp_path, gdf, capsys):
    g = gdf(Point(1, 2)).assign(
        f=pd.to_datetime(["2024-01-01T10:00:00Z"]), c="a\x0bb", e="=1+1"
    )
    t = pd.read_excel(geo.guardar(g, tmp_path / "t.xlsx"))
    assert t["f"].iloc[0] == pd.Timestamp("2024-01-01 10:00")
    assert t["c"].iloc[0] == "ab" and t["e"].iloc[0] == "=1+1"
    assert "Excel no guarda zona horaria" in capsys.readouterr().out
    assert g["c"].iloc[0] == "a\x0bb"  # la capa del usuario no se toca


@pytest.mark.parametrize(
    "crs, campos, xy",
    [
        (32613, ["x", "y"], ("X", "Y")),
        (4326, ["x", "y"], ("LON", "LAT")),
        (4326, ["este", "norte"], ("LON", "LAT")),
    ],
)
@pytest.mark.parametrize("punto", [Point(-104.5, 20.25), Point(-104.5, 20.25, 1500)])
def test_xy_sugeridas_son_las_que_escribe_guardar(tmp_path, crs, campos, xy, punto):
    """Los campos `x`, `y` de la capa son atributos viejos, no su geometría."""
    g = gpd.GeoDataFrame({c: [7] for c in campos}, geometry=[punto], crs=crs)
    ruta = geo.guardar(g, tmp_path / "t.csv")
    assert geo.leer_cabecera(ruta)["xy"] == xy
    vuelta = geo.cargar_puntos(ruta, *xy, epsg=crs).geometry.iloc[0]
    assert (vuelta.x, vuelta.y) == (-104.5, 20.25)


@pytest.mark.parametrize(
    "cabecera, xy",
    [
        ("x,y,X,Y,nota", ("X", "Y")),  # con columnas añadidas después
        ("N°,E,x2", (None, None)),  # N° es el número de fila
        ("id,E (m),N (m)", ("E (m)", "N (m)")),
        ("id,Coordenadas X,Coordenadas Y", ("Coordenadas X", "Coordenadas Y")),
    ],
)
def test_xy_sugeridas_casos_dudosos(tmp_path, cabecera, xy):
    datos = cabecera + "\n" + ",".join("12345"[: cabecera.count(",") + 1]) + "\n"
    assert geo.leer_cabecera(_tabla(tmp_path, datos))["xy"] == xy


@pytest.mark.parametrize("nombre", ["t.csv", "t.xlsx"])
@pytest.mark.parametrize(
    "claves",
    [
        ["12345678901234567890124", "12345678901234567890123"],
        ["12345678901234568", "12345678901234567", None],  # con hueco, decimal
        ["12345678901234567891", "12345678901234567890"],  # no caben en un .gpkg
    ],
)
def test_claves_largas_no_se_redondean(tmp_path, nombre, claves):
    n = len(claves)
    datos = pd.DataFrame(
        {"k": claves, "x": ["500000.1234567890123"] * n, "y": [2270000.5] * n}
    )
    ruta = tmp_path / nombre
    datos.to_csv(ruta, index=False) if nombre == "t.csv" else datos.to_excel(
        ruta, index=False
    )
    g = geo.cargar_puntos(ruta, epsg=32613, orden="k")
    assert list(g["k"].dropna()) == sorted(c for c in claves if c)
    assert g["x"].iloc[0] == 500000.1234567890123  # muchos decimales: sigue número
    assert geo.guardar(g, tmp_path / "s.gpkg")


def test_coma_ambigua_pide_punto_decimal(tmp_path):
    ruta = _tabla(tmp_path, {"x": ["-104,523"], "y": ["20,512"]}, "t.xlsx")
    with pytest.raises(ValueError, match="usa punto decimal"):
        geo.cargar_puntos(ruta, epsg=4326)


_WKT = '"POLYGON ((-104 20,-103 20,-103 21,-104 20))"'


@pytest.mark.parametrize(
    "datos",
    [
        f"id,WKT\n1,{_WKT}\n",
        f"id;wkt\n1;{_WKT}\n",
        f"id,este,WKT\n1,5,{_WKT}\n",  # una sola coordenada reconocida no basta
        f"id,WKT\n1,hola\n2,{_WKT}\n",
    ],
)
def test_cabecera_de_csv_con_wkt_es_la_de_una_capa(tmp_path, datos, capsys):
    """Decía puntos sin extensión, y nadie podía saber que estaba en grados."""
    c = geo.leer_cabecera(_tabla(tmp_path, datos))
    assert c["tipos"] == ["Polygon"] and c["extension"] == (-104, 20, -103, 21)
    assert "xy" not in c
    salida = capsys.readouterr().out
    assert salida.count("leer_cabecera:") == 1
    assert ("WKT que no se puede leer" in salida) == ("hola" in datos)


@pytest.mark.parametrize(
    "datos, xy",
    [
        (f"x,y,WKT\n1,2,{_WKT}\n", ("x", "y")),
        ("id,WKT\n1,hola\n", (None, None)),
        ("id,WKT\n", (None, None)),
        (f"sep=;\nid;WKT\n1;{_WKT}\n", (None, None)),  # GDAL no salta esa línea
        (f"id\tWKT\n1\t{_WKT}\n".encode("utf-16"), (None, None)),
    ],
)
def test_cabecera_de_csv_con_wkt_que_sigue_siendo_tabla(tmp_path, datos, xy):
    c = geo.leer_cabecera(_tabla(tmp_path, datos))
    assert c["xy"] == xy and "WKT" in c["campos"] and c["tipos"] == ["Point"]


def test_encabezado_repetido_como_numero_y_texto(tmp_path):
    ruta = tmp_path / "t.xlsx"
    pd.DataFrame([[1, 2, 3, 4]], columns=["x", "y", 2026, "2026"]).to_excel(
        ruta, index=False
    )
    with pytest.raises(ValueError, match=r"mismo encabezado: \['2026'\]"):
        geo.leer_cabecera(ruta)


def test_csv_con_wkt_no_toma_el_prj_del_shp_de_al_lado(tmp_path):
    """Convertir `t.csv` a `t.shp` dejaba al CSV con el CRS de la primera vez."""
    ruta = _tabla(tmp_path, 'id,WKT\n1,"POINT (500000 2270000)"\n')
    geo.convertir(ruta, tmp_path / "t.shp", crs=32614)  # zona equivocada
    assert geo.leer_cabecera(ruta)["crs"] is None
    g = geo.cargar(geo.convertir(ruta, tmp_path / "t.gpkg", crs=32613))
    assert g.crs.to_epsg() == 32613
    salida = geo.convertir_todo(ruta, tmp_path / "todo.gpkg", crs=32613)
    assert geo.cargar(salida[0]).crs.to_epsg() == 32613


def test_avisos_de_gdal_con_el_dato_en_medio(capsys):
    import warnings

    from geophis.archivo import _traducir_avisos

    with _traducir_avisos():
        warnings.warn("Value 1e+300 of field SUP of feature 0 not successfully written.")
        warnings.warn(
            "Value 'alto' of field waypoints.ele parsed incompletely to real 0."
        )
        warnings.warn("Read(): Invalid coord dimension for '[ ]'. At least 2 dimensions")
    salida = capsys.readouterr().out
    assert "el valor 1e+300 del campo SUP" in salida
    assert "el valor alto del campo waypoints.ele" in salida
    assert "sin coordenadas" in salida and "dimension" not in salida


def test_xlsx_avisa_de_los_textos_que_corta(tmp_path, gdf, capsys):
    g = gdf(Point(1, 2)).assign(nota="a" * 40_000)
    t = pd.read_excel(geo.guardar(g, tmp_path / "t.xlsx"))
    assert len(t["nota"].iloc[0]) == 32_767
    assert "1 texto(s) de 'nota' pasan de 32 767" in capsys.readouterr().out


@pytest.mark.parametrize("cod", ["utf-8", "utf-8-sig", "cp1252"])
def test_csv_con_wkt_se_lee_en_su_codificacion(tmp_path, cod):
    """GDAL usaba la del sistema: `PeÃ±a` en Windows, y en Linux fallaba cp1252."""
    ruta = _tabla(tmp_path, f"año,WKT\nPeña,{_WKT}\n".encode(cod))
    assert geo.leer_cabecera(ruta)["campos"] == ["año", "WKT"]
    assert list(geo.cargar(ruta, crs=4326)["año"]) == ["Peña"]
    assert "año" in list(geo.listar_campos(ruta)["campo"])


def test_csv_utf16_con_wkt_dice_como_guardarlo(tmp_path):
    ruta = _tabla(tmp_path, f"id\tWKT\n1\t{_WKT}\n".encode("utf-16"))
    with pytest.raises(ValueError, match="está en UTF-16"):
        geo.cargar(ruta, crs=4326)
