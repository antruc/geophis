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
