"""
Ejemplo: curvas de nivel del predio a partir de un MDE ya hecho.

Es el camino normal cuando hay LiDAR, vuelo de dron o un MDE oficial: la
altura ya está medida en todo el terreno y las curvas solo la dibujan. Para el
camino inverso (solo hay una carta de curvas), ver `mde.py`.

El MDE tiene que ser de TERRENO, no de superficie: sobre un modelo de
superficie las curvas siguen las copas de los árboles.
"""

from pathlib import Path

import geophis as geo

# ── CONFIG ─────────────────────────────────────────────────
ENTRADA_MDE = Path(r"C:\SIG\proyecto\datos\mde.tif")
ENTRADA_PREDIO = Path(r"C:\SIG\proyecto\datos\predio.shp")
SALIDA_CURVAS = Path(r"C:\SIG\proyecto\salidas\CURVAS.shp")
SALIDA_CAD = Path(r"C:\SIG\proyecto\salidas\CURVAS.dxf")

EQUIDISTANCIA = 5  # SUPUESTO, unidades de z. Mínimo: 3.3 x el RMSE vertical del MDE
CRS_MDE = None  # solo si el archivo no lo trae (.xyz de INEGI): el de sus metadatos
RESOLUCION = 5  # SUPUESTO, m. Nunca más fina que el píxel del MDE: no da detalle
SUAVIZADO = 5  # SUPUESTO, m: un píxel del MDE. Quita anillos y dientes de ruido

# ── 1. CARGAR EL PREDIO ────────────────────────────────────
predio = geo.cargar(ENTRADA_PREDIO)
# el CRS que pida la entrega manda: si pide otro, declararlo aqui
EPSG_UTM = geo.detectar_utm(predio)
predio = geo.reproyectar(predio, EPSG_UTM, "predio")

# ── 2. LEER EL MDE ALREDEDOR DEL PREDIO ────────────────────
# con margen: las curvas se trazan entre centros de celda, y sin él se quedan
# cortas antes del lindero. El filtro mira hasta 4 veces SUAVIZADO.
cuadro = geo.crear_cuadro(predio, margen=4 * (RESOLUCION + SUAVIZADO))
mde, transform, crs, _ = geo.recortar_raster(ENTRADA_MDE, cuadro, crs=CRS_MDE)

# ── 3. LLEVARLO A UTM Y QUITARLE EL RUIDO ──────────────────
# sin el filtro, un MDE medido sale lleno de curvas rotas y anillos de pocos
# metros. Solo para trazar curvas: para pendiente se usa el MDE sin suavizar.
mde, transform = geo.reproyectar_raster(
    mde, transform, crs, EPSG_UTM, res_destino=RESOLUCION
)
mde = geo.suavizar_raster(mde, transform, SUAVIZADO)

# ── 4. TRAZAR Y RECORTAR ───────────────────────────────────
curvas = geo.curvas_de_nivel(mde, transform, EPSG_UTM, EQUIDISTANCIA)
curvas = geo.separar_multipartes(geo.recortar(curvas, predio))

# ── 5. COMPROBAR LA COBERTURA Y GUARDAR ────────────────────
# donde el MDE no tiene dato no hay curva, y en el mapa parece terreno llano
zona = geo.agregar_campo(geo.disolver(predio), "ZONA", 1)
cobertura = geo.estadisticas_zonales(mde, transform, zona, "ZONA")
sin_dato_ha = cobertura["n_nan"].sum() * RESOLUCION**2 / 10_000
geo.guardar(curvas, SALIDA_CURVAS)
geo.guardar(curvas, SALIDA_CAD, z="cota")  # elevación en Z, una capa de CAD por cota

print(
    f"\nCurvas: {len(curvas)}, cada {EQUIDISTANCIA} | predio sin dato: {sin_dato_ha:.2f} ha"
)
print(f"-> {SALIDA_CURVAS}")
print(f"-> {SALIDA_CAD}")
