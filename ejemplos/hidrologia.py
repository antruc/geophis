"""
Ejemplo: buffer de hidrología por condición (perenne / intermitente).

Muestra cómo, con la librería geophis, el mismo proceso queda mucho más
corto: cargar solo lo del ejido → reproyectar → recortar → separar →
disolver → zona de influencia → resolver solapes → recortar → guardar.
"""

from pathlib import Path

import geophis as geo

# ── CONFIG ─────────────────────────────────────────────────
ENTRADA_HIDRO = Path(r"C:\SIG\proyecto\datos\hidrologia.shp")
ENTRADA_EJIDO = Path(r"C:\SIG\proyecto\datos\ejido.shp")

# columna con la condición del cauce. Declarada y no detectada: un predio chico
# puede no tener ningún perenne, y `detectar_campo` pide ver las dos categorías.
CAMPO_CONDICION = "condicion"  # así se llama en las cartas 1:50 000 de INEGI

# declarado: franja ribereña, criterio del programa de manejo. Metros POR LADO.
# OJO, la línea del cauce es su EJE y la franja legal se mide desde la ORILLA: en
# un río de 30 m de ancho, 20 m desde el eje dejan 5 m de tierra por lado. Para un
# cauce ancho, parte de su polígono:
#     franja = geo.borrar(geo.zona_de_influencia(rio, 20), rio)
# La superficie de aquí incluye el propio cauce. El orden es la prioridad.
FRANJAS = [
    ("PERENNE", 20),
    ("INTERMITENTE", 10),
]
CAMPO_AREA = "SUP"  # el SHP recorta los nombres de campo a 10 caracteres

SALIDA_CONDICION = Path(r"C:\SIG\proyecto\salidas\HIDRO_BUFFER_CONDICION.shp")
SALIDA_DISUELTO = Path(r"C:\SIG\proyecto\salidas\HIDRO_BUFFER_DISUELTO.shp")

# ── 1. CARGAR (la hidrología, solo la ventana del ejido) ───
# `bbox` lee por el índice espacial del archivo: la hidrografía estatal entera
# son cientos de miles de tramos y cientos de MB, y para recortar hay que haber
# cargado. GDAL alinea el CRS de la ventana. Devuelve entidades ENTERAS, así
# que el recorte sigue haciendo falta. La ventana lleva el margen de la franja
# más ancha: un cauce justo fuera del lindero mete la suya en el ejido.
ejido = geo.cargar(ENTRADA_EJIDO)
# el CRS que pida la entrega manda: si pide otro, declararlo aqui
EPSG_UTM = geo.detectar_utm(ejido)
ejido = geo.reproyectar(ejido, EPSG_UTM, "ejido")
ventana = geo.crear_cuadro(ejido, margen=max(dist for _, dist in FRANJAS))
hidro = geo.cargar(ENTRADA_HIDRO, bbox=ventana)

# ── 2. REPROYECTAR A UTM ───────────────────────────────────
hidro = geo.reproyectar(hidro, EPSG_UTM, "hidro")

# ── 3. RECORTAR A LA VENTANA, ANTES DE DISOLVER ────────────
hidro = geo.recortar(hidro, ventana)
print(f"Hidrología en el ejido y su margen: {len(hidro)} entidades")
print(
    hidro[CAMPO_CONDICION].value_counts().to_string()
)  # lo que no es PERENNE/INTERMITENTE no lleva franja

# ── 4. SEPARAR, DISOLVER Y BUFFER POR CONDICION ────────────
capas = []
for condicion, dist in FRANJAS:
    cauces = geo.seleccionar_por_atributo(hidro, f"{CAMPO_CONDICION} == '{condicion}'")
    if len(cauces) == 0:
        print(f"{condicion}: ningún cauce")
        continue
    cauces = geo.disolver(cauces, campo="CONDICION", valor=condicion)
    capas.append(geo.zona_de_influencia(cauces, dist))
assert capas, f"ningún cauce con franja: revisa CAMPO_CONDICION ({CAMPO_CONDICION})"

# ── 5. QUITAR SOLAPE (el orden de la lista es la prioridad) ─
resultado = geo.resolver_por_prioridad(capas)

# ── 6. RECORTAR AL EJIDO Y CALCULAR SUPERFICIE ─────────────
resultado = geo.recortar(resultado, ejido)
resultado = geo.calcular_superficie(resultado, campo=CAMPO_AREA)  # área al final
geo.guardar(resultado, SALIDA_CONDICION)

# ── 7. VERSIÓN DISUELTA (una sola geometría) ───────────────
disuelto = geo.disolver(resultado, campo="CONDICION", valor="HIDROLOGIA")
geo.guardar(disuelto, SALIDA_DISUELTO)

for cond, sup in zip(resultado["CONDICION"], resultado[CAMPO_AREA]):
    print(f"  {cond:14s}: {sup:8.2f} ha")
print(f"-> {SALIDA_CONDICION}")
