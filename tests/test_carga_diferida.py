"""Carga diferida: `import geophis` no carga rasterio, scipy ni el resto de lo ráster.

Las pruebas que miran `sys.modules` corren en un subproceso: en la sesión de
pytest otros tests ya cargaron todo. Cada `assert` dice qué arreglar si falla.
Contexto en docs/DECISIONES.md.
"""

import ast
import subprocess
import sys

import geophis as geo

PESADOS = {"rasterio", "scipy", "skimage", "contourpy", "PIL", "threadpoolctl"}


def _correr(codigo: str) -> subprocess.CompletedProcess:
    # mismo `sys.path` que esta sesión: prueba el geophis que pytest está probando
    return subprocess.run(
        [sys.executable, "-c", f"import sys; sys.path[:0] = {sys.path!r}\n{codigo}"],
        capture_output=True,
        text=True,
    )


def test_import_no_carga_nada_pesado():
    r = _correr(
        f"import geophis; print(sorted({PESADOS!r} & set(sys.modules)))\n"
        "print(geophis.__file__)"
    )
    assert r.returncode == 0, r.stderr
    cargados, archivo = r.stdout.strip().splitlines()
    assert cargados == "[]", (
        f"`import geophis` cargó {cargados}. Algún módulo de los que se importan "
        "normal en __init__.py (archivo, tabla, proyeccion, geometria, metrologia) "
        "lo importa en su cabecera: muévelo dentro de la función que lo usa, o "
        "pasa ese módulo a `_DIFERIDAS`. Para encontrar quién lo trae: "
        '`python -X importtime -c "import geophis"`.'
    )
    assert archivo == geo.__file__, (
        f"el subproceso importó {archivo} y pytest prueba {geo.__file__}: "
        "corre pytest con el paquete del repo (`pip install -e .`)"
    )


def test_todo_all_se_resuelve():
    for nombre in geo.__all__:
        assert hasattr(geo, nombre), (
            f"`{nombre}` está en `__all__` pero `geo.{nombre}` no existe. Si su "
            "módulo es de los diferidos, agrégalo a `_DIFERIDAS` en __init__.py "
            "y al bloque `if TYPE_CHECKING:` de abajo."
        )
    for nombre in geo._MODULO_DE:
        assert nombre in geo.__all__, (
            f"`{nombre}` está en `_DIFERIDAS` pero no en `__all__`: agrégalo a "
            "`__all__` o quítalo de la tabla"
        )


def test_type_checking_coincide_con_diferidas():
    # el bloque `if TYPE_CHECKING:` es lo que ven el IDE y mypy
    arbol = ast.parse(open(geo.__file__, encoding="utf8").read())
    bloque = next(
        n
        for n in arbol.body
        if isinstance(n, ast.If) and "TYPE_CHECKING" in ast.unparse(n.test)
    )
    visto = {i.module: {a.name for a in i.names} for i in bloque.body}
    for modulo, nombres in geo._DIFERIDAS.items():
        faltan = set(nombres) - visto.get(modulo, set())
        sobran = visto.get(modulo, set()) - set(nombres)
        assert not faltan, (
            f"{sorted(faltan)} están en `_DIFERIDAS['{modulo}']` pero no en el "
            f"`from .{modulo} import (...)` del bloque `if TYPE_CHECKING:` de "
            "__init__.py: el autocompletado y mypy no los verán. Agrégalos ahí."
        )
        assert not sobran, (
            f"{sorted(sobran)} están en el bloque `if TYPE_CHECKING:` pero no en "
            f"`_DIFERIDAS['{modulo}']`: `geo.<nombre>` dará AttributeError al "
            "ejecutar. Agrégalos a la tabla."
        )
    assert set(visto) == set(geo._DIFERIDAS), (
        f"módulos en TYPE_CHECKING {sorted(visto)} != en _DIFERIDAS "
        f"{sorted(geo._DIFERIDAS)}: deben ser los mismos"
    )


def test_nombre_inexistente_da_attribute_error():
    assert not hasattr(geo, "no_existe"), (
        "`__getattr__` debe lanzar AttributeError para nombres que no conoce: "
        "con otra excepción, `hasattr` y `getattr(geo, x, None)` truenan"
    )


def test_lamina_sigue_siendo_la_funcion():
    # `panel_rgb` importa geophis.lamina, y Python deja el MÓDULO en
    # `geophis.lamina`, encima de la función del mismo nombre
    r = _correr("import geophis as geo; geo.panel_rgb; print(callable(geo.lamina))")
    assert r.stdout.strip() == "True", (
        f"tras usar `geo.panel_rgb`, `geo.lamina` ya no es la función ({r.stdout!r} "
        f"{r.stderr[-300:]}). `__getattr__` debe copiar a globals() TODOS los "
        "nombres del módulo que acaba de importar, no solo el pedido."
    )


def test_dependencia_rota_dice_como_reinstalar():
    # `sys.modules[x] = None` hace que `import x` falle como si no estuviera
    r = _correr(
        "sys.modules['rasterio'] = None\n"
        "import geophis as geo\n"
        "try:\n"
        "    geo.cargar_raster\n"
        "except ImportError as e:\n"
        "    print(e)\n"
        "    print(type(e.__cause__).__name__)\n"
    )
    salida = r.stdout
    assert "pip install --force-reinstall rasterio" in salida, (
        f"el error de una dependencia rota debe decir cómo reinstalarla; salió: "
        f"{salida!r} {r.stderr[-300:]}. Revisa el `except ImportError` de "
        "`__getattr__` en __init__.py."
    )
    assert "ModuleNotFoundError" in salida, (
        "el ImportError de geophis debe encadenar el original (`raise ... from e`) "
        "para no perder el traceback"
    )
