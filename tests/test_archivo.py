"""Tests de geophis.archivo (round-trip en disco)."""

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

import geophis as geo


def test_guardar_y_cargar_roundtrip(tmp_path, gdf, cuadrado):
    g = gdf(cuadrado(), tipo=["a"])
    ruta = str(tmp_path / "capa.gpkg")
    geo.guardar(g, ruta)
    r = geo.cargar(ruta)
    assert len(r) == 1 and r["tipo"].iloc[0] == "a"


def test_exportar_tabla_sin_geometria(tmp_path, gdf, cuadrado):
    import pandas as pd

    g = gdf(cuadrado(), tipo=["a"])
    ruta = tmp_path / "tabla.csv"
    geo.exportar_tabla(g, ruta)
    t = pd.read_csv(ruta)
    assert list(t.columns) == ["tipo"] and t["tipo"].iloc[0] == "a"


def test_exportar_tabla_acepta_dataframe(tmp_path, gdf, cuadrado):
    import pandas as pd

    g = gdf(cuadrado(), tipo=["a"])
    ruta = tmp_path / "tabla.csv"
    geo.exportar_tabla(g[["tipo"]], ruta)  # gdf[cols] sin geometria: DataFrame
    assert list(pd.read_csv(ruta).columns) == ["tipo"]


def test_exportar_tabla_csv_con_bom_para_excel(tmp_path, gdf, cuadrado):
    import pandas as pd

    g = gdf(cuadrado(), LAT_GMS=["20°32'29.44\" N"])
    ruta = tmp_path / "tabla.csv"
    geo.exportar_tabla(g, ruta)
    assert ruta.read_bytes().startswith(b"\xef\xbb\xbf")  # BOM de UTF-8
    assert pd.read_csv(ruta)["LAT_GMS"].iloc[0] == "20°32'29.44\" N"


def test_exportar_tabla_xlsx_con_formato(tmp_path, gdf, cuadrado):
    from openpyxl import load_workbook
    import pandas as pd

    g = gdf(cuadrado(), FECHA=[pd.Timestamp("2026-09-24")], NOTA=["x" * 30])
    ruta = tmp_path / "t.xlsx"
    geo.exportar_tabla(g, ruta, hoja="PUNTOS")
    hoja = load_workbook(ruta)["PUNTOS"]
    assert hoja.freeze_panes == "A2"
    assert hoja["A2"].number_format == "DD/MM/YYYY"
    assert hoja.column_dimensions["B"].width == 32


def test_exportar_tabla_extension_invalida(tmp_path, gdf, cuadrado):
    with pytest.raises(ValueError, match="no es de tabla"):
        geo.exportar_tabla(gdf(cuadrado()), tmp_path / "t.shp")


def test_guardar_shp_traduce_aviso_a_espanol(tmp_path, gdf, cuadrado, capsys):
    # columna >10 chars: GDAL avisa en inglés; debe salir el aviso en español.
    g = gdf(cuadrado(), nombre_de_columna_larga=["x"])
    geo.guardar(g, str(tmp_path / "capa.shp"))
    out = capsys.readouterr().out
    assert "recorta los nombres de columna" in out
    assert "Column names longer" not in out


def test_guardar_shp_borra_indices_y_prj_viejos(tmp_path, gdf, cuadrado, capsys):
    # sobrescribir no deja índices de ArcGIS/QGIS ni el .prj de la capa anterior.
    # Sin CRS a propósito: así un .prj que quede solo puede ser el viejo.
    viejos = [
        "capa.qix",
        "capa.SBN",
        "capa.sbx",
        "capa.CLASE.atx",
        "capa.shp.xml",
        "capa.prj",
    ]
    ajenos = ["capa.kml", "capa.shp.sr.lock", "otra.qix"]
    for n in viejos + ajenos:
        (tmp_path / n).write_text("viejo")
    geo.guardar(gdf(cuadrado(), crs=None), str(tmp_path / "capa.shp"))
    quedan = {p.name for p in tmp_path.iterdir()}
    assert quedan == {"capa.shp", "capa.shx", "capa.dbf", "capa.cpg", *ajenos}
    # el aviso de GDAL sale en español y en columna 0, no como UserWarning
    assert "Aviso GDAL: la capa no tiene CRS" in capsys.readouterr().out


def test_cargar_csv_sin_geometria_remite_a_cargar_puntos(tmp_path):
    # geopandas devuelve un DataFrame sin `.crs`: antes reventaba con AttributeError
    ruta = tmp_path / "pts.csv"
    ruta.write_text("este,norte\n500000,2300000\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cargar_puntos"):
        geo.cargar(ruta, crs=32613)


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
def test_cargar_dxf_exige_crs_y_lo_asigna(tmp_path, gdf, capsys):
    import pyogrio
    from shapely.geometry import LineString

    ruta = tmp_path / "plano.dxf"
    lineas = [LineString([(0, 0), (10, 0)]), LineString([(0, 0), (0, 10)])]
    g = gdf(*lineas, crs=None, Layer=["curvas", "lindero"])
    pyogrio.write_dataframe(g, ruta, driver="DXF")
    with pytest.raises(ValueError, match="crs="):
        geo.cargar(ruta)
    r = geo.cargar(ruta, crs=32613)
    assert r.crs.to_epsg() == 32613
    assert list(r["Layer"]) == ["curvas", "lindero"]
    assert r.geometry.geom_equals(g.geometry.set_crs(32613)).all()
    assert "mezcla" not in capsys.readouterr().out


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
def test_cargar_dxf_avisa_geometrias_mezcladas(tmp_path, gdf, capsys):
    import pyogrio
    from shapely.geometry import LineString

    ruta = tmp_path / "mezcla.dxf"
    g = gdf(LineString([(0, 0), (10, 0)]), Point(3, 3), crs=None, Layer=["a", "b"])
    pyogrio.write_dataframe(g, ruta, driver="DXF")
    geo.cargar(ruta, crs=32613)
    assert "mezcla geometrías" in capsys.readouterr().out


def test_guardar_dxf_descarta_atributos_y_sobrescribe(tmp_path, gdf, capsys):
    from shapely.geometry import LineString

    ruta = tmp_path / "plano.dxf"
    g = gdf(LineString([(0, 0), (10, 0)]), Layer=["curvas"], NOMBRE=["x"])
    geo.guardar(g, ruta)
    assert "se descartan ['NOMBRE']" in capsys.readouterr().out
    geo.guardar(g, ruta)  # sobre un .dxf existente GDAL no sobrescribe solo
    r = geo.cargar(ruta, crs=32613)
    assert list(r["Layer"]) == ["curvas"]


def test_guardar_dxf_con_la_cota_en_z_y_en_layer(tmp_path, gdf, capsys):
    from shapely.geometry import LineString

    ruta = tmp_path / "curvas.dxf"
    # la primera ya trae Z: manda la columna
    g = gdf(
        LineString([(0, 0, 7), (10, 0, 7)]),
        LineString([(0, 5), (10, 5)]),
        cota=[2350.0, 2352.5],
    )
    geo.guardar(g, ruta, z="cota")
    assert "se descartan" not in capsys.readouterr().out
    r = geo.cargar(ruta, crs=32613)
    assert list(r["Layer"]) == ["cota_2350", "cota_2352.5"]
    assert [geom.coords[0][2] for geom in r.geometry] == [2350.0, 2352.5]
    assert "cota" in g and "Layer" not in g  # no muta la entrada

    geo.guardar(g.assign(Layer="CURVAS"), ruta, z="cota")  # la Layer dada se respeta
    assert set(geo.cargar(ruta, crs=32613)["Layer"]) == {"CURVAS"}

    with pytest.raises(ValueError, match="no es una columna"):
        geo.guardar(g, ruta, z="COTA")
    with pytest.raises(ValueError, match="1 valor"):
        geo.guardar(g.assign(cota=[2350.0, None]), ruta, z="cota")
    with pytest.raises(ValueError, match="solo aplica a .dxf"):
        geo.guardar(g, tmp_path / "curvas.shp", z="cota")


def test_cargar_no_avisa_de_polygon_con_multipolygon(tmp_path, gdf, capsys):
    from shapely.geometry import MultiPolygon, box

    ruta = tmp_path / "veg.shp"
    multi = MultiPolygon([box(20, 0, 30, 10), box(40, 0, 50, 10)])
    geo.guardar(gdf(box(0, 0, 10, 10), multi), str(ruta))
    capsys.readouterr()
    geo.cargar(ruta)
    assert "mezcla" not in capsys.readouterr().out


def test_cargar_aviso_de_mezcla_sugiere_la_familia_mayoritaria(tmp_path, gdf, capsys):
    import pyogrio
    from shapely.geometry import LineString

    ruta = tmp_path / "mezcla.gpkg"
    lineas = [LineString([(0, i), (10, i)]) for i in range(3)]
    pyogrio.write_dataframe(gdf(*lineas, Point(3, 3)), ruta, driver="GPKG")
    geo.cargar(ruta)
    out = capsys.readouterr().out
    assert "mezcla geometrías" in out
    assert "isin(['LineString', 'MultiLineString'])" in out


def test_cargar_crs_distinto_al_del_archivo_falla(tmp_path, gdf, cuadrado):
    ruta = tmp_path / "c.gpkg"
    geo.guardar(gdf(cuadrado()), str(ruta))
    with pytest.raises(ValueError, match="no reproyecta"):
        geo.cargar(ruta, crs=4326)


# ---- detectar_utm ----------------------------------------------------------


def test_detectar_utm_centroide(gdf, cuadrado):
    # cerca del meridiano central de la 13N (-105): debe volver al mismo EPSG
    g = gdf(cuadrado(500000, 2600000, 100))
    assert geo.detectar_utm(g) == 32613


def test_detectar_utm_dos_husos_falla():
    dos = gpd.GeoDataFrame(geometry=[Point(-100, 20), Point(10, 20)], crs=4326)
    with pytest.raises(ValueError, match="cruza dos husos"):
        geo.detectar_utm(dos)


def test_detectar_utm_fuera_de_utm_falla_en_espanol():
    polo = gpd.GeoDataFrame(geometry=[Point(10, 89)], crs=4326)
    with pytest.raises(ValueError, match="fuera de UTM"):
        geo.detectar_utm(polo)


# ---- detectar_cota ----------------------------------------------------------


def test_detectar_cota_escalera_gana_al_indice(gdf, cuadrado):
    # ELEVACION en escalera de paso 20; IDENTIFICA es un indice (paso 1, se descarta)
    curvas = gdf(
        cuadrado(0, 0, 10),
        cuadrado(100, 0, 10),
        cuadrado(200, 0, 10),
        ELEVACION=[0, 20, 40],
        IDENTIFICA=[1, 2, 3],
    )
    campo, e = geo.detectar_cota(curvas)
    assert campo == "ELEVACION" and e == 20


def test_detectar_cota_desempate_por_paso_grueso(gdf, cuadrado):
    # FOLIO tiene regularidad 1.0 con paso 1 (no cae en la rama de "enteros
    # consecutivos" porque trae un hueco): el desempate por paso MAS GRUESO
    # es lo unico que hace ganar a ELEVACION.
    curvas = gdf(
        *[cuadrado(x * 100, 0, 10) for x in range(5)],
        ELEVACION=[0, 20, 40, 60, 80],
        FOLIO=[1, 2, 3, 4, 10],
    )
    campo, e = geo.detectar_cota(curvas)
    assert campo == "ELEVACION" and e == 20


def test_detectar_cota_avisa_de_la_cota_fuera_de_escalera(gdf, cuadrado, capsys):
    # el caso de una carta real de curvas: 3302 tras 2760 con e = 20. El hueco de 2 pasos
    # (40 -> 80, una curva que falta en un llano) no avisa; la carta sigue
    # detectandose bien, la cota rara solo se denuncia.
    cotas = [0, 20, 40, 80, 100, 120, 140, 160, 180, 200, 220, 742]
    curvas = gdf(*[cuadrado(x * 100, 0, 10) for x in range(len(cotas))], ELEVACION=cotas)
    assert geo.detectar_cota(curvas) == ("ELEVACION", 20)
    out = capsys.readouterr().out
    assert "1 cota(s) de 'ELEVACION' fuera de la escalera" in out
    assert "742 (salto 522 m desde 220, 1 entidad(es))  fuera de escalera" in out
    assert " 80 (" not in out


def test_detectar_cota_sin_escalera_falla(gdf, cuadrado):
    curvas = gdf(
        cuadrado(0, 0, 10),
        cuadrado(100, 0, 10),
        cuadrado(200, 0, 10),
        cuadrado(300, 0, 10),
        COTA=[1, 4, 9, 15],
    )
    with pytest.raises(ValueError, match="ninguna columna con cotas en escalera"):
        geo.detectar_cota(curvas)


# ---- detectar_campo ----------------------------------------------------------


def test_detectar_campo_encuentra_vocabulario(gdf, cuadrado):
    hidro = gdf(
        cuadrado(0, 0, 10), cuadrado(100, 0, 10), COND=["perenne", "intermitente"]
    )
    assert geo.detectar_campo(hidro, {"PERENNE", "INTERMITENTE"}) == "COND"


def test_detectar_campo_sin_vocabulario_falla(gdf, cuadrado):
    hidro = gdf(cuadrado(), COND=["x"])
    with pytest.raises(ValueError, match="ninguna columna contiene"):
        geo.detectar_campo(hidro, {"PERENNE"})


def test_guardar_puntos_con_longitud_geografica_no_avisa(tmp_path, capsys):
    # LONGITUD en una capa de puntos es la coordenada, no un largo
    pts = gpd.GeoDataFrame(
        {"LATITUD": [20.6], "LONGITUD": [-103.4]},
        geometry=[Point(650000, 2280000)],
        crs=32613,
    )
    geo.guardar(pts, tmp_path / "p.gpkg")
    assert "no cuadra" not in capsys.readouterr().out


def test_leer_cabecera_vectoriales(tmp_path):
    import geopandas as gpd
    from shapely.geometry import LineString, Point, box

    pol = gpd.GeoDataFrame(
        {"CLAVE": ["A", "B"]}, geometry=[box(0, 0, 1, 1)] * 2, crs=32613
    )
    pozos = gpd.GeoDataFrame({"N": [1]}, geometry=[Point(0, 0)], crs=32613)
    gpkg = tmp_path / "predio.gpkg"
    pol.to_file(gpkg, layer="linderos")
    pozos.to_file(gpkg, layer="pozos")
    c = geo.leer_cabecera(gpkg)
    assert c == {
        "capas": ["linderos", "pozos"],
        "capa": "linderos",
        "campos": ["CLAVE"],
        "tipos": ["Polygon"],
        "crs": "EPSG:32613",
        "epsg": 32613,
        "n": 2,
        "extension": (0.0, 0.0, 1.0, 1.0),
    }
    assert geo.leer_cabecera(gpkg, capa="pozos")["tipos"] == ["Point"]
    with pytest.raises(ValueError, match="no tiene la capa 'x'"):
        geo.leer_cabecera(gpkg, capa="x")

    # KML no declara el tipo: sale de leer solo las geometrías
    linea = gpd.GeoDataFrame(
        {"Name": ["r"]}, geometry=[LineString([(0, 0), (1, 1)])], crs=4326
    )
    kml = geo.guardar(linea, tmp_path / "r.kml")
    c = geo.leer_cabecera(kml)
    assert c["tipos"] == ["LineString"] and c["n"] == 1 and c["epsg"] == 4326
    # los mismos campos que `cargar`: sin id, timestamp, tessellate...
    assert c["campos"] == ["Name", "description"] == list(geo.cargar(kml).columns[:-1])

    # GPX: la capa con datos, no la primera de las cinco
    gpx = geo.guardar(linea, tmp_path / "r.gpx")
    c = geo.leer_cabecera(gpx)
    assert c["capas"] == [] and c["capa"] == "tracks" and c["tipos"] == ["LineString"]

    vacia = tmp_path / "vacia.gpkg"
    pol.iloc[:0].to_file(vacia)
    assert geo.leer_cabecera(vacia)["tipos"] is None
    assert geo.leer_cabecera(vacia)["extension"] is None

    # tabla sin geometría en un gpkg: read_dataframe da un DataFrame sin geom_type
    from pyogrio import write_dataframe

    write_dataframe(__import__("pandas").DataFrame({"a": [1, 2]}), gpkg, layer="tabla")
    c = geo.leer_cabecera(gpkg, capa="tabla")
    assert c["tipos"] is None and c["n"] == 2


def test_leer_cabecera_extension_de_shp_sin_prj(tmp_path):
    """Sin .prj la extensión es la única pista de si las coordenadas son grados."""

    def sin_prj(x, y, nombre):
        g = gpd.GeoDataFrame(geometry=[Point(x, y)], crs=4326)
        g.to_file(tmp_path / f"{nombre}.shp")
        (tmp_path / f"{nombre}.prj").unlink()
        return geo.leer_cabecera(tmp_path / f"{nombre}.shp")

    c = sin_prj(-104.5, 19.0, "grados")
    assert c["crs"] is None and c["extension"] == (-104.5, 19.0, -104.5, 19.0)
    xmin, ymin, xmax, ymax = sin_prj(650000, 2100000, "utm")["extension"]
    assert abs(xmax) > 180 and abs(ymax) > 90


def test_guardar_kml_avisa_cambio_de_datum(tmp_path, capsys):
    """NAD27 a WGS84 en México es de 12 m: `guardar` lo dice, como `reproyectar`."""
    for epsg in (26713, 32613):
        g = gpd.GeoDataFrame(geometry=[Point(650000, 2100000)], crs=epsg)
        geo.guardar(g, tmp_path / f"{epsg}.kml")
        sale = capsys.readouterr().out
        if epsg == 26713:
            assert "Aviso guardar: capa: el cambio de datum" in sale and "12 m" in sale
        else:
            assert "Aviso" not in sale


def test_exportar_tabla_xlsx_en_mayusculas(tmp_path):
    for n in (1, 2):  # la segunda reemplaza a la primera
        geo.exportar_tabla(pd.DataFrame({"a": [n]}), tmp_path / "x.XLSX")
        assert [p.name for p in tmp_path.iterdir()] == ["x.XLSX"]
        assert list(pd.read_excel(tmp_path / "x.XLSX")["a"]) == [n]


@pytest.mark.parametrize("hoja", ["a/b", "[a]", "", "a" * 32, "'a'", None, 5])
def test_exportar_tabla_hoja_que_excel_no_admite(tmp_path, hoja):
    tabla = pd.DataFrame({"a": [1]})
    with pytest.raises(ValueError, match=r"^exportar_tabla: Excel no admite .* pestaña"):
        geo.exportar_tabla(tabla, tmp_path / "x.xlsx", hoja=hoja)
    assert not list(tmp_path.iterdir())
    geo.exportar_tabla(tabla, tmp_path / "x.csv", hoja=hoja)  # un .csv no tiene pestañas


def test_exportar_tabla_xlsx_columna_toda_nula(tmp_path):
    """Las capas de ESRI traen columnas vacías: int(NaN) tumbaba el .xlsx."""
    import pandas as pd

    t = pd.DataFrame({"a": [1, 2], "vacia": [None, None]})
    assert geo.exportar_tabla(t, tmp_path / "t.xlsx")


def test_traducir_aviso_autointerseccion(capsys):
    import warnings

    from geophis.archivo import _traducir_avisos

    with _traducir_avisos():
        warnings.warn("Self-intersection at or near point -104.74 20.32", RuntimeWarning)
    assert "se cruza a sí misma cerca del punto -104.74 20.32" in capsys.readouterr().out


def test_leer_cabecera_tablas(tmp_path):
    csv = tmp_path / "p.csv"
    csv.write_text("id;este;norte;lon\n1;500000,5;2270000;-104,5\n", encoding="cp1252")
    c = geo.leer_cabecera(csv)
    assert c["extension"] is None
    assert c["campos"] == ["id", "este", "norte", "lon"] and c["xy"] == ("este", "norte")
    assert c["columnas_lon"] == {"id", "lon"} and c["columnas_lat"] == {"id"}
    assert c["tipos"] == ["Point"] and c["n"] is None

    xlsx = geo.exportar_tabla(
        __import__("pandas").DataFrame({"a": [1.0], "b": [20.5], "c": [-104.5]}),
        tmp_path / "p.xlsx",
    )
    c = geo.leer_cabecera(xlsx)
    assert c["xy"] == (None, None) and c["columnas_lat"] == {"a", "b"}

    roto = tmp_path / "roto.xlsx"
    roto.write_bytes(b"xx")
    with pytest.raises(ValueError, match="no es un Excel"):
        geo.leer_cabecera(roto)
    malo = tmp_path / "malo.shp"
    malo.write_bytes(b"xx")
    with pytest.raises(ValueError, match="no es un formato que se pueda leer"):
        geo.leer_cabecera(malo)


def _dos_predios(**attrs):
    from shapely.geometry import box

    return gpd.GeoDataFrame(
        attrs,
        geometry=[
            box(645000, 2270000, 645100, 2270100),
            box(645200, 2270000, 645300, 2270100),
        ],
        crs=32613,
    )


def test_geojson_sale_en_4326_rfc7946(tmp_path):
    import json

    ruta = geo.guardar(_dos_predios(CLAVE=["A", "B"]), tmp_path / "p.geojson")
    j = json.load(open(ruta, encoding="utf-8"))
    assert "crs" not in j
    x, y = j["features"][0]["geometry"]["coordinates"][0][0]
    assert -180 <= x <= 180 and -90 <= y <= 90
    assert geo.cargar(ruta).crs.to_epsg() == 4326


def test_kmz_un_solo_doc_kml_con_name(tmp_path):
    import zipfile

    ruta = geo.guardar(_dos_predios(CLAVE=["A", "B"]), tmp_path / "p.kmz")
    z = zipfile.ZipFile(ruta)
    assert z.namelist() == ["doc.kml"]
    doc = z.read("doc.kml").decode("utf-8")
    assert doc.count("<Placemark") == 2 and "<name>A</name>" in doc
    assert len(geo.cargar(ruta)) == 2
    kml = geo.guardar(_dos_predios(Id=[0, 0]), tmp_path / "q.kml")
    assert "<name>q 1</name>" in open(kml, encoding="utf-8").read()


def test_shp_nombres_arcgis_y_texto_largo(tmp_path, capsys):
    capa = _dos_predios(
        **{"SUP (ha)": [1.0, 2.0], "1clave": [1, 2], "NOTA": ["ñ" * 200, None]}
    )
    assert set(geo.comprobar_nombres_shp(capa)) == {"SUP (ha)", "1clave"}
    geo.guardar(capa, tmp_path / "p.shp")
    salida = capsys.readouterr().out
    assert "'SUP (ha)' -> 'SUP_ha'" in salida and "'1clave' -> 'C_1clave'" in salida
    assert "'NOTA' (1 fila(s), hasta 400)" in salida  # bytes, no caracteres
    assert "truncated" not in salida
    assert list(geo.cargar(tmp_path / "p.shp").columns)[:3] == [
        "SUP_ha",
        "C_1clave",
        "NOTA",
    ]
    # con anchos= los nombres de `anchos` son los de antes
    geo.guardar(capa, tmp_path / "q.shp", anchos={"SUP (ha)": (8, 2)})
    assert "SUP_ha" in geo.cargar(tmp_path / "q.shp").columns


@pytest.mark.parametrize("campo, vale", [("cota", True), ("ELEV", True), ("ID", False)])
def test_detectar_cota_curvas_cada_metro_solo_por_el_nombre(campo, vale):
    curvas = gpd.GeoDataFrame(
        {campo: range(100, 120)},
        geometry=[LineString([(0, i), (9, i)]) for i in range(20)],
        crs=32613,
    )
    if vale:
        assert geo.detectar_cota(curvas) == (campo, 1)
    else:
        with pytest.raises(ValueError, match="parece un índice"):
            geo.detectar_cota(curvas)
