"""
Ejemplo: buffer jerárquico de caminos (primario > secundario > saca).

Cada nivel recorta al inferior para que no se solapen. Muestra el uso
de geophis con un patrón repetido resuelto en un bucle.

La red de caminos suele ser regional: se lee y se recorta alrededor del predio
ANTES de disolver y hacer el buffer, que es lo que agota la memoria.
"""

from pathlib import Path

import geophis as geo

# ── CONFIG ───────────────────────────────────────────────────
# declarado: franja por jerarquia, en metros POR LADO desde el eje: la mitad del
# ancho total del derecho de via (5.0 = 10 m en total). El orden es la prioridad
# (mayor a menor).
ENTRADA_PREDIO = Path(r"C:\SIG\proyecto\datos\predio.shp")
NIVELES = [
    ("PRIMARIO", Path(r"C:\SIG\proyecto\datos\camino_primario.shp"), 5.0),
    ("SECUNDARIO", Path(r"C:\SIG\proyecto\datos\camino_secundario.shp"), 3.0),
    ("SACA", Path(r"C:\SIG\proyecto\datos\camino_saca.shp"), 1.75),
]
CAMPO_TIPO = "camino"

SALIDA_COMBINADO = Path(r"C:\SIG\proyecto\salidas\CAMINOS_BUFFER_COMBINADO.shp")
SALIDA_DISUELTO = Path(r"C:\SIG\proyecto\salidas\CAMINOS_BUFFER_DISUELTO.shp")

# ── 1. EL PREDIO Y SU VENTANA ────────────────────────────────
predio = geo.cargar(ENTRADA_PREDIO)
# el CRS que pida la entrega manda: si pide otro, declararlo aqui
EPSG_UTM = geo.detectar_utm(predio)
predio = geo.reproyectar(predio, EPSG_UTM, "predio")
# con el margen del buffer más ancho: un camino que pasa justo fuera del
# lindero mete su franja en el predio
ventana = geo.crear_cuadro(predio, margen=max(dist for _, _, dist in NIVELES))

# ── 2. POR NIVEL: LEER LA VENTANA, RECORTAR, DISOLVER Y BUFFER ──
capas = []
for nombre, entrada, dist in NIVELES:
    gdf = geo.cargar(entrada, bbox=ventana)  # solo lo que toca la ventana
    gdf = geo.recortar(geo.reproyectar(gdf, EPSG_UTM, nombre), ventana)
    if len(gdf) == 0:
        print(f"{nombre}: ningún camino en el predio")
        continue
    gdf = geo.disolver(gdf, campo=CAMPO_TIPO, valor=nombre)
    gdf = geo.zona_de_influencia(gdf, dist)
    capas.append(gdf)

# ── 3. QUITAR SOLAPE: cada nivel pierde contra TODOS los superiores ──
# (recortar solo contra el nivel de arriba dejaba pasar el solape saca-primario
#  donde no hay secundario en medio, que es justo cada entronque)
combinado = geo.recortar(geo.resolver_por_prioridad(capas), predio)

# ── 4. GUARDAR ───────────────────────────────────────────────
geo.guardar(combinado, SALIDA_COMBINADO)

# ── 5. VERSIÓN DISUELTA (una sola geometría) ─────────────────
geo.guardar(geo.disolver(combinado, campo="caminos", valor="caminos"), SALIDA_DISUELTO)
