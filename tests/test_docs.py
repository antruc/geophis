"""`src/geophis/GEOPHIS.md` documenta la API a mano; esto vigila que no se desfase del código.

Compara solo nombres de parámetro y defaults. Las anotaciones de tipo no se
documentan a propósito (los .md se leen, no se compilan), así que compararlas
marcaría todo como distinto.

`docs/API.md` se comprueba distinto y más flojo, y es a propósito: es un índice
que apunta a `GEOPHIS.md` y NO repite las firmas: una segunda copia de las
firmas se desfasaría. De él solo se exige cobertura.

# ponytail: un solo test por archivo en vez de parametrizar por función. El
# mensaje de fallo ya dice qué firma y dónde; parametrizar solo multiplica ids.
"""

import ast
import inspect
import re
from pathlib import Path

import pytest

import geophis as geo

RAIZ = Path(__file__).resolve().parent.parent


def test_cadenas_imprimibles_en_consola_windows():
    """Ninguna cadena que se IMPRIMA puede llevar caracteres fuera de cp1252.

    Una consola Windows por defecto codifica en cp1252. Un `print` con `λ`
    lanza UnicodeEncodeError y MATA el proceso: un aviso que revienta un
    barrido de minutos es peor que no avisar.

    Los docstrings quedan exentos: se leen como fuente (UTF-8) y no se
    codifican a stdout. Los acentos y la ñ sí caben en cp1252; el griego no.
    """
    # los ejemplos tambien: se corren a mano y a veces en Windows
    fuentes = sorted((RAIZ / "src").rglob("*.py")) + sorted(
        (RAIZ / "ejemplos").glob("*.py")
    )
    problemas = []
    for ruta in fuentes:
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        docs = set()
        for nodo in ast.walk(arbol):
            if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.ClassDef)):
                if ast.get_docstring(nodo, clean=False):
                    docs.add(id(nodo.body[0].value))
        for nodo in ast.walk(arbol):
            if not (isinstance(nodo, ast.Constant) and isinstance(nodo.value, str)):
                continue
            if id(nodo) in docs:
                continue
            try:
                nodo.value.encode("cp1252")
            except UnicodeEncodeError as e:
                malo = nodo.value[e.start : e.end]
                problemas.append(
                    f"  {ruta.name}:{nodo.lineno}: {malo!r} en "
                    f"{nodo.value.strip()[:60]!r}"
                )
    assert not problemas, (
        "cadenas que revientan en una consola cp1252 (usa el nombre en ASCII, "
        "p. ej. 'lambda'):\n" + "\n".join(problemas)
    )


# La documentación completa, y el único archivo que se carga en un Proyecto de
# Claude. El README de la raíz es presentación y ya no lleva firmas.
DOCS = {"geophis.md": [RAIZ / "src" / "geophis" / "GEOPHIS.md"]}

# El índice: una fila por función, con enlace a la entrada de GEOPHIS.md.
INDICE = RAIZ / "docs" / "API.md"

# "- `nombre(args)`:" al inicio de línea
PATRON = re.compile(r"^- `(\w+)\((.*?)\)`", re.MULTILINE)


def _parte_args(s: str) -> list[str]:
    """Parte por comas de nivel 0, ignorando las de dentro de (), [] o comillas."""
    partes, prof, actual, comilla = [], 0, "", None
    for c in s:
        if comilla:
            comilla = None if c == comilla else comilla
        elif c in "\"'":
            comilla = c
        elif c in "([{":
            prof += 1
        elif c in ")]}":
            prof -= 1
        elif c == "," and prof == 0:
            partes.append(actual.strip())
            actual = ""
            continue
        actual += c
    if actual.strip():
        partes.append(actual.strip())
    return partes


NUMERO = re.compile(r"-?[\d.]+")


def _normaliza(arg: str) -> str:
    """'campo: str = "x"' -> 'campo=x'. Quita anotación, comillas y separadores.

    El .md y `repr` escriben el mismo default de formas distintas: comilla doble
    contra simple, `20_000_000` contra `20000000`, `uint8` contra
    `<class 'numpy.uint8'>`. Todas se llevan a una sola forma.
    """
    nombre, _, default = arg.partition("=")
    nombre = nombre.split(":")[0].strip()
    default = default.replace('"', "").replace("'", "").strip().strip("<>")
    default = default.replace("class", "").replace(" ", "").replace("_", "")
    default = default.split(":")[0]  # <Resampling.bilinear: 1>
    # quita el prefijo de módulo (numpy.uint8 -> uint8) sin tocar los números,
    # o 1.0 quedaría en 0 y no distinguiría 1.0 de 2.0
    if not NUMERO.fullmatch(default):
        default = default.rsplit(".", 1)[-1]
    return f"{nombre}={default}" if default else nombre


def _firma_real(fn) -> list[str]:
    return [_normaliza(str(p)) for p in inspect.signature(fn).parameters.values()]


def _ruta(nombre: str) -> Path:
    for c in DOCS[nombre]:
        if c.exists():
            return c
    pytest.skip(f"{nombre} no encontrado en {[str(c) for c in DOCS[nombre]]}")


def test_la_cadena_de_pendientes_documentada_corre_entera():
    """La receta P1 de `src/geophis/GEOPHIS.md`, armada paso a paso.

    Los tests de firma comprueban que los NOMBRES cuadran; este comprueba que la
    cadena entera se puede ejecutar: que la salida de cada paso entra en el
    siguiente y que las guardas cierran. Un ejemplo que no corre es peor que no
    tener ejemplo, porque de ahi se escriben los scripts.

    Escribiendolo salieron dos defectos reales: un `p_max` en POR CIENTO donde
    iba la fraccion (dejaba el muestreo 100 veces fino), y que el spline
    respondia a eso con un `LinAlgError` crudo de scipy que no mencionaba
    curvas. No comprueba cifras de campo: comprueba que la cadena existe.
    """
    import geopandas as gpd
    import numpy as np
    from shapely.geometry import LineString, box

    UTM, E, P_MAX, UMM_M2, H_TANTEO = 32613, 20.0, 100.0, 2500.0, 10.0
    CLASE_ALTA = ">100"
    RANGOS = [("0-15", 0, 15), ("15-60", 15, 60), (">100", 100, float("inf"))]

    # ladera uniforme: curvas E-W cada 12 m, 20 m de cota -> 167 % de pendiente
    curvas = gpd.GeoDataFrame(
        {"COTA": [i * E for i in range(9)]},
        geometry=[LineString([(0, i * 12), (400, i * 12)]) for i in range(9)],
        crs=UTM,
    )
    predio = gpd.GeoDataFrame(geometry=[box(20, 20, 380, 80)], crs=UTM)

    # 1. la cartografia, antes que el MDE
    campo, e = geo.detectar_cota(curvas)
    lambda_m, _, zigzag = geo.separacion_media(curvas, predio)
    dist, masc, _ = geo.raster_distancia(curvas, predio, resolucion=H_TANTEO)
    _, resumen = geo.separaciones(dist, masc, H_TANTEO, lambda_m, zigzag)
    s_vacio = 2 * resumen["q90"]

    # 2. las dos mediciones que nada mas puede derivar
    _, banda = geo.ancho_banda(curvas, campo, predio, e, zigzag)
    w = banda["ancho_m"]
    assert w < banda["ancho_geometrico"]  # medir sirve de algo
    i_terreno = e / (P_MAX / 100)  # la fraccion, NO el porcentaje
    _, vecinos = geo.barrer_vecinos(
        curvas,
        campo,
        predio,
        resolucion=H_TANTEO,
        intervalo_terreno=i_terreno,
        s_vacio=s_vacio,
        zigzag=zigzag,
        enes=(16, 32),
    )

    # 3. la resolucion, de la regla (nunca min(techos.values()))
    h, _, _ = geo.resolucion_regla(e, UMM_M2, RANGOS, ancho_medido=w, lambda_m=lambda_m)
    margen = geo.margen_borde_celdas(vecinos, i_terreno, s_vacio, h)

    # 4. una interpolacion
    cuadro_recorte, cuadro_salida = geo.cuadros_mde(
        predio,
        resolucion=h,
        margen_borde_celdas=margen,
        margen_salida=2 * h,  # Horn deja NaN la celda del borde
    )
    mde, tf = geo.interpolar_mde(
        geo.recortar(curvas, cuadro_recorte),
        campo,
        resolucion=h,
        equidistancia=e,
        intervalo_muestreo=i_terreno * zigzag,  # la API muestrea el TRAZO
        vecinos=vecinos,
        cuadro=cuadro_salida,
        lambda_m=lambda_m,
        amplitud_rizo=1.4,
    )
    pendiente = geo.calcular_pendiente(mde, tf)  # el transform, no una constante
    # la rampa es 20 m de cota sobre 12 m: 167 %. Si esto se cae, la cadena
    # corre pero describe otro terreno.
    assert float(np.nanmedian(pendiente)) == pytest.approx(167, abs=15)

    # 5. UNA pasada de sieve, con la clase alta exenta. La receta de dos pasadas
    # + resolver_por_prioridad no era una particion: el sieve METE en la clase
    # alta pixeles que en el crudo eran de otra clase, y esos se perdian
    # (43.21 ha medidas en un predio real). Ver src/geophis/GEOPHIS.md.
    entregable = geo.zonificar(
        pendiente,
        tf,
        predio.crs,
        RANGOS,
        geo.min_pixeles_umm(UMM_M2, h),
        recorte=predio,
        exentos=[CLASE_ALTA],
        campo="PENDIENTES",
        por_clase=True,
    )

    # la guarda del doc, sobre la SALIDA, y con la cifra en el mensaje. Es la
    # que caza el hueco: una sola pasada no puede solapar, pero si puede no
    # cubrir si algun paso pierde pixeles.
    # Una tolerancia de 1.0 ha taparia un anillo de 0.80 ha (el 37 % de esta
    # ladera): sin `margen_salida` Horn deja NaN la celda del borde del extent. Con el margen, lo que queda es el redondeo del area.
    falta = geo.superficie_total_ha(predio) - geo.superficie_total_ha(entregable)
    assert abs(falta) <= 0.01, f"la capa no cubre el predio: faltan {falta:.2f} ha"

    # 6. los tres jueces, externos al MDE
    geo.sostenimiento_por_clase(entregable, curvas, "PENDIENTES", RANGOS, e)
    geo.barrer_resolucion(
        curvas,
        campo,
        predio,
        RANGOS,
        UMM_M2,
        resoluciones=[h * 2],
        cuadro=cuadro_salida,
        vecinos=vecinos,
    )
    d2, m2, _ = geo.raster_distancia(curvas, predio, resolucion=h)
    geo.auditar_rangos(entregable, curvas, "PENDIENTES", RANGOS, e, d2, m2, h)


def _receta(titulo: str) -> str:
    """El primer bloque ```python de la sección `titulo` de GEOPHIS.md."""
    texto = _ruta("geophis.md").read_text(encoding="utf-8")
    return texto.split(f"### {titulo}", 1)[1].split("```python\n", 1)[1].split("```")[0]


@pytest.mark.parametrize("origen", ["M1.", "M2.", "curvas.py"])
@pytest.mark.parametrize("grados", [False, True])
def test_las_recetas_desde_un_mde_corren_tal_cual(tmp_path, origen, grados):
    """M1, M2 y `ejemplos/curvas.py` se ejecutan como están escritos.

    Solo cambian las rutas. El MDE es una rampa al este del 20 %: las curvas
    cada 5 m caen cada 25 m y toda la pendiente es de la clase 15-45. En grados
    comprueba que el MDE llega a UTM sin pasos aparte.
    """
    import geopandas as gpd
    import numpy as np
    from rasterio import Affine
    from shapely.geometry import box

    codigo = (
        (RAIZ / "ejemplos" / origen).read_text(encoding="utf-8")
        if origen.endswith(".py")
        else _receta(origen)
    )
    datos, salidas = tmp_path / "datos", tmp_path / "salidas"
    datos.mkdir()
    n, h, x0, y0 = 300, 2.0, 500_000.0, 2_500_000.0
    mde = np.tile(1000 + 0.2 * h * (np.arange(n) + 0.5), (n, 1))
    tf, crs = Affine(h, 0, x0, 0, -h, y0), 32613
    if grados:
        mde, tf = geo.reproyectar_raster(mde, tf, crs, 4326)
        crs = 4326
    geo.guardar_raster(mde, datos / "mde.tif", tf, crs)
    predio = gpd.GeoDataFrame(
        {"ID": [1]}, geometry=[box(x0 + 100, y0 - 500, x0 + 500, y0 - 100)], crs=32613
    )
    geo.guardar(predio, datos / "predio.shp")

    codigo = codigo.replace("C:\\SIG\\proyecto\\datos\\", f"{datos.as_posix()}/")
    codigo = codigo.replace("C:\\SIG\\proyecto\\salidas\\", f"{salidas.as_posix()}/")
    codigo = codigo.replace("C:\\SIG\\proyecto\\salidas", salidas.as_posix())
    assert "C:\\SIG" not in codigo
    espacio = {}
    exec(compile(codigo, origen, "exec"), espacio)

    if origen == "M2.":
        clases = geo.cargar(salidas / "PENDIENTES.shp")
        assert list(clases["PENDIENTES"]) == ["15-45"]
        assert geo.superficie_total_ha(clases) == pytest.approx(16, abs=0.01)
        return
    curvas = geo.cargar(salidas / "CURVAS.shp")
    # la rampa sube 80 m en el predio, de 1020 a 1100
    assert {1025, 1060, 1095} <= set(curvas["cota"])
    for cota, geom in zip(curvas["cota"], curvas.geometry):
        assert geom.centroid.x == pytest.approx(x0 + (cota - 1000) / 0.2, abs=0.5)
    # de lindero a lindero: sin el margen del MDE se quedarian cortas
    assert curvas[curvas["cota"] == 1060].length.sum() == pytest.approx(400, abs=0.5)
    assert espacio.get("sin_dato", espacio.get("sin_dato_ha")) == 0
    assert geo.cargar(salidas / "CURVAS.dxf", crs=32613).has_z.all()


def test_el_ejemplo_de_caminos_no_pierde_la_franja_de_fuera(tmp_path):
    """Recortar antes del buffer, pero con margen: el camino de fuera cuenta."""
    import geopandas as gpd
    from shapely.geometry import LineString, box

    x, y = 500_000, 2_500_000
    gpd.GeoDataFrame(
        {"ID": [1]}, geometry=[box(x, y, x + 100, y + 100)], crs=32613
    ).to_file(tmp_path / "predio.shp")
    caminos = {  # a 2 m por fuera del lindero; cruza el predio; a 9 km
        "primario": LineString([(x - 2, y - 50_000), (x - 2, y + 50_000)]),
        "secundario": LineString([(x + 50, y - 50), (x + 50, y + 150)]),
        "saca": LineString([(x + 9_000, y), (x + 9_100, y)]),
    }
    for nombre, linea in caminos.items():
        gpd.GeoDataFrame({"ID": [1]}, geometry=[linea], crs=32613).to_file(
            tmp_path / f"camino_{nombre}.shp"
        )
    codigo = (RAIZ / "ejemplos" / "caminos.py").read_text(encoding="utf-8")
    for carpeta in ("datos", "salidas"):
        codigo = codigo.replace(
            f"C:\\SIG\\proyecto\\{carpeta}\\", f"{tmp_path.as_posix()}/"
        )
    exec(compile(codigo, "caminos.py", "exec"), {})
    r = geo.cargar(tmp_path / "CAMINOS_BUFFER_COMBINADO.shp").set_index("camino")
    # primario: franja de 5 m desde 2 m fuera = 3 m dentro, por 100 m de lindero
    assert r.geometry["PRIMARIO"].area == pytest.approx(300, abs=0.1)
    assert r.geometry["SECUNDARIO"].area == pytest.approx(600, abs=0.1)
    assert list(r.index) == ["PRIMARIO", "SECUNDARIO"]


def test_el_ejemplo_de_hidrologia_sin_perennes_y_con_cauce_en_el_lindero(tmp_path):
    """Un ejido sin perennes es lo normal, y el cauce de fuera deja su franja."""
    import geopandas as gpd
    from shapely.geometry import LineString, box

    x, y = 500_000, 2_500_000
    gpd.GeoDataFrame(
        {"ID": [1]}, geometry=[box(x, y, x + 100, y + 100)], crs=32613
    ).to_file(tmp_path / "ejido.shp")
    gpd.GeoDataFrame(
        {"condicion": ["INTERMITENTE", "PERENNE"]},
        geometry=[  # a 1 m por fuera del lindero; y un perenne a 5 km
            LineString([(x - 1, y - 500), (x - 1, y + 500)]),
            LineString([(x + 5_000, y), (x + 5_000, y + 100)]),
        ],
        crs=32613,
    ).to_file(tmp_path / "hidrologia.shp")
    codigo = (RAIZ / "ejemplos" / "hidrologia.py").read_text(encoding="utf-8")
    for carpeta in ("datos", "salidas"):
        codigo = codigo.replace(
            f"C:\\SIG\\proyecto\\{carpeta}\\", f"{tmp_path.as_posix()}/"
        )
    exec(compile(codigo, "hidrologia.py", "exec"), {})
    r = geo.cargar(tmp_path / "HIDRO_BUFFER_CONDICION.shp")
    assert list(r["CONDICION"]) == ["INTERMITENTE"]
    assert r.area.sum() == pytest.approx(900, abs=0.1)  # 10 m desde 1 m fuera: 9 x 100


@pytest.mark.parametrize("doc", list(DOCS))
def test_documenta_toda_la_api(doc):
    """Ninguna función de __all__ se queda sin documentar."""
    texto = _ruta(doc).read_text(encoding="utf-8")
    documentadas = {n for n, _ in PATRON.findall(texto)}
    faltan = sorted(set(geo.__all__) - documentadas)
    assert not faltan, f"{doc}: sin documentar -> {', '.join(faltan)}"


def test_el_indice_cubre_toda_la_api():
    """`docs/API.md` tiene una fila por función de `__all__`.

    El índice no lleva firmas a propósito, así que aquí no hay nada que
    comparar contra `inspect.signature`. Lo que sí tiene que cumplir es
    cobertura, o deja de servir para lo único que hace: una función nueva sin
    fila queda invisible para quien busca por nombre, y eso no lo caza ningún
    otro test.
    """
    if not INDICE.exists():
        pytest.skip(f"{INDICE} no encontrado")
    texto = INDICE.read_text(encoding="utf-8")
    enlazadas = set(re.findall(r"^\| \[`(\w+)`\]", texto, re.MULTILINE))
    faltan = sorted(set(geo.__all__) - enlazadas)
    assert not faltan, f"API.md: sin fila en el índice -> {', '.join(faltan)}"


def test_los_enlaces_del_indice_llegan_a_su_funcion():
    """Al acortar los títulos de GEOPHIS.md, 67 enlaces de API.md quedaron rotos.

    GitHub no avisa: abre el archivo por arriba.
    """
    secciones: dict[str, str] = {}
    ancla = ""
    for linea in _ruta("geophis.md").read_text(encoding="utf-8").splitlines():
        if linea.startswith("#"):
            # el ancla de GitHub: minúsculas, sin signos y con guiones por espacios
            titulo = linea.lstrip("#").strip().lower()
            ancla = re.sub(r"[^\w\- ]", "", titulo).replace(" ", "-")
        secciones[ancla] = secciones.get(ancla, "") + linea + "\n"
    enlaces = re.findall(
        r"^\| \[`(\w+)`\]\([^)#]*#([^)]*)\)",
        INDICE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    rotos = [f for f, a in enlaces if f"- `{f}(" not in secciones.get(a, "")]
    assert enlaces and not rotos, f"API.md: enlaces que no llegan -> {rotos}"


@pytest.mark.parametrize("doc", list(DOCS))
def test_firmas_documentadas_cuadran(doc):
    """La firma escrita en el .md coincide con la real (nombres y defaults)."""
    texto = _ruta(doc).read_text(encoding="utf-8")
    errores = []
    for nombre, args in PATRON.findall(texto):
        if nombre not in geo.__all__:
            continue  # ejemplos de código, no API
        escrita = [_normaliza(a) for a in _parte_args(args)]
        real = _firma_real(getattr(geo, nombre))
        if escrita != real:
            errores.append(f"  {nombre}\n    md:   {escrita}\n    real: {real}")
    assert not errores, f"{doc}: firmas desfasadas\n" + "\n".join(errores)


def test_la_receta_de_elegir_metodo_corre_entera():
    """La receta P2 de `src/geophis/GEOPHIS.md` (el juez entre metodos), en una ladera.

    Misma ladera que la cadena de pendientes (curvas cada 12 m, 167 %) con un
    cauce que las cruza todas. Comprueba que la receta existe y encadena:
    `derivar_parametros(metodo="tin")` deja `sin_medir` vacio sin barrer nada,
    los quiebres entran, las dos candidatas se clasifican igual y el juez
    devuelve una recomendada. No comprueba cifras de campo.
    """
    import geopandas as gpd
    from shapely.geometry import LineString, box

    UTM, E, ESCALA, CLASE_ALTA = 32613, 20.0, 25_000, ">100"
    RANGOS = [("0-15", 0, 15), ("15-100", 15, 100), (">100", 100, float("inf"))]
    curvas = gpd.GeoDataFrame(
        {"COTA": [i * E for i in range(12)]},
        geometry=[LineString([(0, i * 12), (400, i * 12)]) for i in range(12)],
        crs=UTM,
    )
    cauces = gpd.GeoDataFrame(geometry=[LineString([(200, -5), (200, 140)])], crs=UTM)
    predio = gpd.GeoDataFrame(geometry=[box(40, 30, 360, 100)], crs=UTM)

    # 1. parametros, uno por metodo
    campo, e = geo.detectar_cota(curvas)
    p_tin = geo.derivar_parametros(curvas, campo, predio, RANGOS, ESCALA, metodo="tin")
    assert not geo.sin_medir(p_tin), geo.sin_medir(p_tin)
    p_spl = geo.derivar_parametros(
        curvas, campo, predio, RANGOS, ESCALA, vecinos=20, medidos=p_tin
    )
    # `medidos` reusa las mediciones, con su procedencia, y no las de otra capa
    assert p_spl["lambda_m"] is p_tin["lambda_m"] and p_spl["ancho_w"] is p_tin["ancho_w"]
    assert p_spl["blanco_carta_ha"] is p_tin["blanco_carta_ha"]
    with pytest.raises(ValueError, match="otra capa de curvas"):
        geo.derivar_parametros(
            curvas.iloc[1:], campo, predio, RANGOS, ESCALA, metodo="tin", medidos=p_tin
        )

    def clases(mde, tf, p):
        codigos, etiquetas = geo.reclasificar_rangos(
            geo.calcular_pendiente(mde, tf), RANGOS
        )
        mascara = (geo.rasterizar(predio, codigos.shape, tf, todo_tocado=True) == 1) & (
            codigos > 0
        )
        cod_alta = next(c for c, et in etiquetas.items() if et == CLASE_ALTA)
        codigos = geo.limpiar_moteado(
            codigos, p["min_pixeles"], mascara=mascara, exentos=[cod_alta]
        )
        gdf = geo.poligonizar(codigos, tf, predio.crs, mascara=mascara, campo="gridcode")
        gdf = geo.disolver_por_grupo(geo.recortar(gdf, predio), campo="gridcode")
        gdf["PENDIENTES"] = gdf["gridcode"].map(etiquetas)
        return geo.calcular_superficie(gdf, campo="SUP")

    # 2. TIN con quiebres
    # `parametros=p` en vez de copiar clave por clave; el `metodo` sale de `p`
    # (si no, `quiebres` con spline levantaria ValueError)
    cuadro_recorte, cuadro_salida = geo.cuadros_mde(
        predio,
        margen_salida=2 * float(p_tin["resolucion"]),  # sin esto Horn deja un anillo NaN
        parametros=p_tin,
    )
    curvas_rec = geo.recortar(curvas, cuadro_recorte)
    mde_tin, tf_tin = geo.interpolar_mde(
        curvas_rec,
        campo,
        cuadro=cuadro_salida,
        quiebres=geo.recortar(cauces, cuadro_recorte),
        parametros=p_tin,
    )
    clases_tin = clases(mde_tin, tf_tin, p_tin)

    # 3. spline
    h_spl = p_spl["resolucion"]
    rec_s, sal_s = geo.cuadros_mde(
        predio,
        resolucion=h_spl,
        margen_borde_celdas=p_spl["margen_borde_celdas"],
        margen_salida=2 * float(h_spl),
    )
    mde_spl, tf_spl = geo.interpolar_mde(
        geo.recortar(curvas, rec_s),
        campo,
        resolucion=h_spl,
        intervalo_muestreo=p_spl["intervalo_muestreo"],
        vecinos=p_spl["vecinos"],
        cuadro=sal_s,
        lambda_m=p_spl["lambda_m"],
    )
    clases_spl = clases(mde_spl, tf_spl, p_spl)
    for c in (clases_tin, clases_spl):
        assert abs(geo.superficie_total_ha(predio) - geo.superficie_total_ha(c)) < 0.05

    # 5. el juez
    filas, recomendada = geo.juzgar_clasificaciones(
        {
            "TIN": (clases_tin, "tin", float(p_tin["resolucion"])),
            "SPLINE": (clases_spl, "spline", float(h_spl)),
        },
        curvas,
        campo,
        predio,
        RANGOS,
        e,
        p_tin["zigzag"],
    )
    assert [f["nombre"] for f in filas] == ["TIN", "SPLINE"]
    assert recomendada in ("TIN", "SPLINE")


def test_ningun_aviso_vive_dentro_de_mostrar():
    """Un aviso sale SIEMPRE: `geo.MOSTRAR` decide el reporte, no los defectos.

    Las dos excepciones son parte de un reporte que alguien pidio leer.
    """
    permitidos = {"Aviso describir", "Aviso juzgar_clasificaciones"}
    malos = []
    for f in sorted((RAIZ / "src" / "geophis").glob("*.py")):
        arbol = ast.parse(f.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            # solo el cuerpo del `if`: el `else`/`elif` es justo la otra rama
            if not (isinstance(nodo, ast.If) and "_mostrar" in ast.unparse(nodo.test)):
                continue
            for hijo in (m for b in nodo.body for m in ast.walk(b)):
                texto = ast.unparse(hijo) if isinstance(hijo, ast.Call) else ""
                if texto.startswith("print(") and "Aviso " in texto:
                    if not any(p in texto for p in permitidos):
                        malos.append(f"{f.name}:{hijo.lineno}")
    assert not malos, f"avisos dentro de `if _mostrar()`: {malos}"
