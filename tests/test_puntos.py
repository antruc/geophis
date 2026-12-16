"""Tests de carga de puntos desde CSV/Excel y conversiones punto/línea/polígono."""

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString, Point, box

import geophis as geo

UTM = 32613

# Cuatro esquinas de un cuadrado de 100 m en UTM 13N, en orden de contorno.
_ESQUINAS = [
    {"seq": 1, "x": 300000, "y": 2600000},
    {"seq": 2, "x": 300100, "y": 2600000},
    {"seq": 3, "x": 300100, "y": 2600100},
    {"seq": 4, "x": 300000, "y": 2600100},
]


def _pts(**cols):
    """Capa de puntos con las 4 esquinas y columnas extra opcionales."""
    return gpd.GeoDataFrame(
        cols,
        geometry=gpd.points_from_xy(
            [e["x"] for e in _ESQUINAS], [e["y"] for e in _ESQUINAS]
        ),
        crs=UTM,
    )


def test_cargar_puntos_csv_asigna_crs(tmp_path):
    ruta = tmp_path / "pts.csv"
    pd.DataFrame(_ESQUINAS).to_csv(ruta, index=False)
    gdf = geo.cargar_puntos(ruta, epsg=UTM)
    assert len(gdf) == 4
    assert gdf.crs.to_epsg() == UTM
    assert (gdf.geom_type == "Point").all()


def test_cargar_puntos_excel(tmp_path):
    ruta = tmp_path / "pts.xlsx"
    pd.DataFrame(_ESQUINAS).to_excel(ruta, index=False)
    gdf = geo.cargar_puntos(ruta, epsg=UTM)
    assert len(gdf) == 4


def test_cargar_puntos_csv_de_excel_en_espanol(tmp_path):
    # Excel en español: `;`, coma decimal y cp1252 (el "CSV" a secas)
    ruta = tmp_path / "pts.csv"
    ruta.write_bytes("nombre;este;norte\r\nPeña;500000,5;2300000\r\n".encode("cp1252"))
    gdf = geo.cargar_puntos(ruta, x="este", y="norte", epsg=UTM)
    assert gdf.iloc[0]["nombre"] == "Peña"
    assert gdf.geometry.iloc[0].x == 500000.5


def test_cargar_puntos_xls_falla_en_espanol(tmp_path):
    ruta = tmp_path / "pts.xls"
    ruta.write_bytes(b"x")
    with pytest.raises(ValueError, match="xlsx"):
        geo.cargar_puntos(ruta, epsg=UTM)


def test_puntos_a_linea():
    pts = gpd.GeoDataFrame(
        pd.DataFrame(_ESQUINAS),
        geometry=gpd.points_from_xy(
            [e["x"] for e in _ESQUINAS], [e["y"] for e in _ESQUINAS]
        ),
        crs=UTM,
    )
    linea = geo.puntos_a_linea(pts)
    assert linea.geom_type.iloc[0] == "LineString"
    assert len(linea.geometry.iloc[0].coords) == 4


def test_puntos_a_poligono_cierra_area():
    pts = gpd.GeoDataFrame(
        geometry=gpd.points_from_xy(
            [e["x"] for e in _ESQUINAS], [e["y"] for e in _ESQUINAS]
        ),
        crs=UTM,
    )
    poly = geo.puntos_a_poligono(pts)
    assert poly.geom_type.iloc[0] == "Polygon"
    assert round(poly.geometry.iloc[0].area) == 10000  # 100 x 100 m


def test_puntos_a_linea_agrupa_por_campo():
    pts = _pts(grupo=["a", "a", "b", "b"])
    r = geo.puntos_a_linea(pts, campo="grupo")
    assert len(r) == 2 and list(r["grupo"]) == ["a", "b"]


def test_puntos_a_linea_un_punto_falla():
    with pytest.raises(ValueError):
        geo.puntos_a_linea(_pts().iloc[:1])


def test_puntos_a_poligono_pocos_puntos_falla():
    with pytest.raises(ValueError):
        geo.puntos_a_poligono(_pts().iloc[:2])


def test_puntos_a_poligono_convexa_ignora_orden():
    pts = _pts().iloc[[0, 2, 1, 3]]  # orden cruzado (bowtie)
    poly = geo.puntos_a_poligono(pts, forma="convexa")
    assert round(poly.geometry.iloc[0].area) == 10000


def test_puntos_a_poligono_orden_en_mono_avisa_y_devuelve(capsys):
    pts = _pts().iloc[[0, 2, 1, 3]]
    poly = geo.puntos_a_poligono(pts)
    assert not poly.geometry.iloc[0].is_valid
    assert "no es válido" in capsys.readouterr().out


def _dos_nubes():
    """Dos cuadrados de 100 m (esquinas + centro) separados 400 m."""
    xs, ys = [], []
    for dx in (0, 500):
        for x, y in [(0, 0), (100, 0), (100, 100), (0, 100), (50, 50)]:
            xs.append(300000 + dx + x)
            ys.append(2600000 + y)
    return gpd.GeoDataFrame(geometry=gpd.points_from_xy(xs, ys), crs=UTM)


def test_puntos_a_poligono_concava_es_una_pieza_con_todos_dentro(capsys):
    pts = _dos_nubes()
    suelto = gpd.GeoDataFrame(geometry=gpd.points_from_xy([300050], [2600900]), crs=UTM)
    pts = gpd.GeoDataFrame(pd.concat([pts, suelto], ignore_index=True), crs=UTM)
    convexa = geo.puntos_a_poligono(pts, forma="convexa").geometry.iloc[0]
    for lado in (0, 150):
        g = geo.puntos_a_poligono(pts, forma="concava", lado_max=lado).geometry.iloc[0]
        assert g.geom_type == "Polygon" and not g.interiors
        assert pts.geometry.intersects(g).all()
        assert g.area < convexa.area
    assert "umbral relativo" in capsys.readouterr().out


def test_puntos_a_poligono_concava_lado_grande_es_la_convexa(capsys):
    pts = _dos_nubes()
    concava = geo.puntos_a_poligono(pts, forma="concava", lado_max=10000)
    convexa = geo.puntos_a_poligono(pts, forma="convexa")
    assert round(concava.geometry.iloc[0].area) == round(convexa.geometry.iloc[0].area)
    assert "umbral relativo 1.000" in capsys.readouterr().out


@pytest.mark.parametrize(
    "kw, msg",
    [
        ({"forma": "concava", "lado_max": -1}, ">= 0"),
        ({"forma": "convexa", "lado_max": 100}, "solo para forma='concava'"),
        ({"lado_max": 100}, "solo para forma='concava'"),
        ({"forma": "concavo"}, "forma 'concavo'"),
    ],
)
def test_puntos_a_poligono_argumentos_invalidos_fallan(kw, msg):
    with pytest.raises(ValueError, match=msg):
        geo.puntos_a_poligono(_dos_nubes(), **kw)


def test_puntos_a_poligono_concava_en_linea_falla():
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy([0, 10, 20], [0, 0, 0]), crs=UTM)
    with pytest.raises(ValueError, match="no encierran"):
        geo.puntos_a_poligono(pts, forma="concava")


@pytest.mark.parametrize("forma", ["orden", "convexa", "concava"])
def test_puntos_a_poligono_casi_en_linea_falla(forma):
    """1.3 km con 7 cm de ancho: válido, pero el KML lo rechazaba al guardar."""
    xs = [-104.7558 + i * 0.00027 for i in range(54)]
    ys = [20.3043 + i * 0.00037 + (i % 2) * 1e-7 for i in range(54)]
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(xs, ys), crs=4326)
    with pytest.raises(ValueError, match="en línea"):
        geo.puntos_a_poligono(pts, forma=forma)


def test_puntos_a_poligono_concava_en_grados_vuelve_en_grados():
    pts = _dos_nubes().to_crs(4326)
    poly = geo.puntos_a_poligono(pts, forma="concava", lado_max=150)
    assert poly.crs.to_epsg() == 4326
    assert round(poly.to_crs(UTM).geometry.iloc[0].area) == round(
        geo.puntos_a_poligono(_dos_nubes(), forma="concava", lado_max=150)
        .geometry.iloc[0]
        .area
    )


def test_puntos_a_poligono_concava_por_grupo():
    pts = _dos_nubes()
    pts["G"] = ["a"] * 5 + ["b"] * 5
    poly = geo.puntos_a_poligono(pts, campo="G", forma="concava", lado_max=150)
    assert list(poly["G"]) == ["a", "b"]
    assert all(round(g.area) == 10000 for g in poly.geometry)


def test_cargar_puntos_columna_faltante_falla(tmp_path):
    ruta = tmp_path / "pts.csv"
    pd.DataFrame({"este": [1], "norte": [2]}).to_csv(ruta, index=False)
    with pytest.raises(ValueError, match="no tiene la columna"):
        geo.cargar_puntos(ruta, epsg=UTM)


def test_cargar_puntos_orden_faltante_falla(tmp_path):
    ruta = tmp_path / "pts.csv"
    pd.DataFrame(_ESQUINAS).to_csv(ruta, index=False)
    with pytest.raises(ValueError, match="orden"):
        geo.cargar_puntos(ruta, epsg=UTM, orden="nope")


def test_linea_a_poligono(gdf):
    coords = [(e["x"], e["y"]) for e in _ESQUINAS]
    capa = gdf(LineString(coords))
    poly = geo.linea_a_poligono(capa)
    assert poly.geom_type.iloc[0] == "Polygon"
    assert round(poly.geometry.iloc[0].area) == 10000


def test_vertices_a_puntos_huecos_multipartes_y_atributos():
    from shapely.geometry import MultiPolygon, Polygon

    cuadro = [(0, 0), (100, 0), (100, 100), (0, 100)]
    hueco = [(40, 40), (60, 40), (60, 60)]
    otro = [(200, 0), (210, 0), (210, 10)]
    capa = gpd.GeoDataFrame(
        {"NOMBRE": ["a", "b"], "SUP": [1.0, 0.0], "perimetro": [400.0, 30.0]},
        geometry=[
            MultiPolygon([Polygon(cuadro, [hueco]), Polygon(otro)]),
            LineString(otro),
        ],
        crs=UTM,
    )
    pts = geo.vertices_a_puntos(capa)
    # a: 4 exterior + 3 hueco + 3 segunda parte, sin cierres repetidos; b: 3 de la línea
    assert len(pts) == 13 and (pts.geom_type == "Point").all()
    assert list(pts["NOMBRE"]) == ["a"] * 10 + ["b"] * 3
    assert "SUP" not in pts.columns and "perimetro" not in pts.columns
    assert list(pts["ANILLO"][:7]) == [0] * 4 + [1] * 3
    assert list(pts["PARTE"][:10]) == [1] * 7 + [2] * 3
    assert list(pts["VERTICE"][:4]) == [1, 2, 3, 4]
    assert (pts.geometry.iloc[4].x, pts.geometry.iloc[4].y) == (40, 40)
    assert pts.crs == capa.crs


def test_cargar_puntos_acepta_crs_como_texto(tmp_path):
    ruta = tmp_path / "pts.csv"
    pd.DataFrame(_ESQUINAS).to_csv(ruta, index=False)
    gdf = geo.cargar_puntos(ruta, epsg=f"EPSG:{UTM}")
    assert gdf.crs.to_epsg() == UTM


def test_recortar_conserva_el_orden_de_los_puntos():
    # clip sin `sort` las devuelve en el orden del índice espacial, y la línea que
    # se une después salía cruzada
    pts = gpd.GeoDataFrame(
        {"SEC": range(200)},
        geometry=gpd.points_from_xy(range(200), [i % 7 for i in range(200)]),
        crs=UTM,
    )
    zona = gpd.GeoDataFrame(geometry=[box(19.5, -5, 180.5, 50)], crs=UTM)
    assert list(geo.recortar(pts, zona)["SEC"]) == list(range(20, 181))


@pytest.mark.parametrize("unir", [geo.puntos_a_linea, geo.puntos_a_poligono])
def test_puntos_sin_valor_en_el_campo_avisan(unir, capsys):
    g = gpd.GeoDataFrame(
        pd.concat([_pts(L=["a"] * 4), _pts(L=[None] * 4)], ignore_index=True)
    )
    assert list(unir(g, "L")["L"]) == ["a"]
    assert (
        f"Aviso {unir.__name__}: 4 punto(s) sin valor en 'L'" in capsys.readouterr().out
    )


def _con_z(*zs):
    g = _pts()
    g.geometry = [
        Point(p.x, p.y) if z is None else Point(p.x, p.y, z)
        for p, z in zip(g.geometry, zs)
    ]
    return g


def test_la_elevacion_pasa_de_puntos_a_linea_y_vuelve():
    linea = geo.puntos_a_linea(_con_z(5, 6, 7, 8))
    assert [c[2] for c in linea.geometry.iloc[0].coords] == [5, 6, 7, 8]
    assert list(geo.vertices_a_puntos(linea).geometry.z) == [5, 6, 7, 8]
    pol = geo.puntos_a_poligono(_con_z(5, 6, 7, 8)).geometry.iloc[0]
    assert [c[2] for c in pol.exterior.coords] == [5, 6, 7, 8, 5]


@pytest.mark.parametrize("unir", [geo.puntos_a_linea, geo.puntos_a_poligono])
def test_elevacion_a_medias_sale_en_2d_y_avisa(unir, capsys):
    assert not unir(_con_z(5, None, 7, 8)).has_z.any()
    assert "1 de 4 puntos vienen sin elevación" in capsys.readouterr().out
    unir(_pts())
    assert "elevación" not in capsys.readouterr().out


def test_vertices_de_una_capa_con_y_sin_elevacion():
    g = gpd.GeoDataFrame(
        geometry=[LineString([(0, 0, 1), (1, 1, 2)]), LineString([(0, 0), (1, 1)])],
        crs=UTM,
    )
    assert list(geo.vertices_a_puntos(g).has_z) == [True, True, False, False]


@pytest.mark.parametrize("unir", [geo.puntos_a_linea, geo.puntos_a_poligono])
def test_ningun_punto_con_valor_en_el_campo_falla(unir):
    # salía una capa vacía, y una interfaz la daba por buena
    with pytest.raises(ValueError, match=f"{unir.__name__}: ningún punto tiene valor"):
        unir(_pts(L=[None] * 4), "L")
