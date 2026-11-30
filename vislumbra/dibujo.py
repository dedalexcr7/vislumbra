# SPDX-License-Identifier: GPL-3.0-or-later
"""Dibujo suave con Pillow para el panel: casilla y curva, sin los escalones de ``Canvas``.

Tk dibuja con bordes duros. Aquí cada imagen se dibuja al cuádruple y se reduce (suavizado), se
codifica en PNG y **se guarda en caché** por tamaño, estado y color: se dibuja una vez y se reutiliza
(regla 5 de ``docs/plan-fase-10.md``). Este módulo no usa Tk: devuelve bytes PNG con transparencia que
el widget convierte en ``tk.PhotoImage`` (el PhotoImage es de cada ventana y lo guarda el widget).
"""

from __future__ import annotations

import base64
import io
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

SOBREMUESTREO = 4  # se dibuja a 4× y se reduce
ICONOS = Path(__file__).resolve().parents[1] / "assets" / "iconos"  # los mismos que la bandeja (en el .exe, bajo _internal)
LADOS_GLIFO = (16, 24, 32, 48, 64)


def rgb(c: str) -> tuple[int, int, int]:
    """«#rrggbb» → (r, g, b)."""
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _png(imagen: Image.Image) -> bytes:
    salida = io.BytesIO()
    imagen.save(salida, format="PNG", compress_level=1)  # rápido: se arrastra un deslizador y la curva se redibuja
    return salida.getvalue()


def _reducir(grande: Image.Image, ancho: int, alto: int) -> Image.Image:
    """Promedia cada bloque de 4×4 (el suavizado exacto del dibujo al cuádruple; sin los halos de Lanczos y 3 veces más rápido)."""
    if (ancho * SOBREMUESTREO, alto * SOBREMUESTREO) == grande.size:
        return grande.reduce(SOBREMUESTREO)
    return grande.resize((ancho, alto), Image.BOX)


def a_base64(datos: bytes) -> str:
    """Para ``tk.PhotoImage(data=...)``."""
    return base64.b64encode(datos).decode("ascii")


def _punta(d: ImageDraw.ImageDraw, x: float, y: float, r: float, fill) -> None:
    d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


@lru_cache(maxsize=128)
def casilla(lado: int, marcada: bool, relleno: str, borde: str, marca: str) -> bytes:
    """Casilla **cuadrada** de ``lado`` × ``lado`` px, con esquinas redondeadas y, si está marcada, su visto.

    Se dibuja en un lienzo de ``lado·4`` exactos: el ancho y el alto son iguales por construcción.
    """
    s = SOBREMUESTREO
    n = lado * s
    grande = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(grande)
    radio = round(3 / 16 * n)
    grosor = max(1, round(n / 16))  # borde de 1 px a 16 px de lado, proporcional si crece
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=radio, fill=rgb(borde) + (255,))
    d.rounded_rectangle((grosor, grosor, n - 1 - grosor, n - 1 - grosor), radius=max(0, radio - grosor), fill=rgb(relleno) + (255,))
    if marcada:
        k = n / 16
        puntos = [(3.5 * k, 8.5 * k), (6.5 * k, 11.5 * k), (12.5 * k, 4.5 * k)]
        ancho = max(2, round(2 * k))
        d.line(puntos, fill=rgb(marca) + (255,), width=ancho, joint="curve")
        for x, y in (puntos[0], puntos[-1]):
            _punta(d, x, y, ancho / 2, rgb(marca) + (255,))
    return _png(_reducir(grande, lado, lado))


@lru_cache(maxsize=32)
def curva(
    lado: int,
    margen: int,
    trazos: tuple[tuple[str, tuple[tuple[float, float], ...]], ...],
    fondo: str,
    borde: str,
    diagonal: str,
    grosor: float,
    radio: float,
) -> bytes:
    """Gráfico cuadrado de ``lado`` px: caja redondeada, diagonal discontinua y las curvas.

    ``trazos``: ((color, ((x, y), …)), …) con coordenadas en px **relativas al área interior** (la caja
    menos ``margen`` por cada lado, y hacia abajo). Los puntos van todos: nada de submuestrear a 64.
    ``grosor`` y ``radio`` en px finales.
    """
    s = SOBREMUESTREO
    n = lado * s
    grande = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(grande)
    r = round(radio * s)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=r, fill=rgb(borde) + (255,))
    d.rounded_rectangle((s, s, n - 1 - s, n - 1 - s), radius=max(0, r - s), fill=rgb(fondo) + (255,))
    m = margen * s
    ancho = max(2, round(grosor * s))
    # Diagonal neutra discontinua (6 px de trazo y 5 de hueco), de la esquina inferior izquierda a la superior derecha.
    x0, y0, x1, y1 = m, n - m, n - m, m
    largo = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    trazo_, hueco = 6 * s, 5 * s
    pos = 0.0
    while pos < largo:
        fin = min(pos + trazo_, largo)
        a, b = pos / largo, fin / largo
        d.line((x0 + (x1 - x0) * a, y0 + (y1 - y0) * a, x0 + (x1 - x0) * b, y0 + (y1 - y0) * b), fill=rgb(diagonal) + (255,), width=ancho)
        pos += trazo_ + hueco
    for col, pts in trazos:
        if len(pts) < 2:
            continue
        xy = [(m + x * s, m + y * s) for x, y in pts]
        c = rgb(col) + (255,)
        d.line(xy, fill=c, width=ancho, joint="curve")
        for x, y in (xy[0], xy[-1]):
            _punta(d, x, y, ancho / 2, c)
    return _png(_reducir(grande, lado, lado))


@lru_cache(maxsize=16)
def glifo(lado: int, carpeta: Path = ICONOS) -> bytes | None:
    """El logo del autor (el mismo ``glifo-<N>.png`` de la bandeja y del ``.ico``) a ``lado`` px; ``None`` si faltan los archivos.

    Se parte del tamaño exacto si existe o del **más cercano por encima** y se reduce; solo si no hay ninguno mayor
    se agranda el más grande que haya.
    """
    mayores = [n for n in LADOS_GLIFO if n >= lado]
    menores = [n for n in reversed(LADOS_GLIFO) if n < lado]
    for n in (lado, *mayores, *menores):
        ruta = carpeta / f"glifo-{n}.png"
        if ruta.is_file():
            try:
                with Image.open(ruta) as original:
                    imagen = original.convert("RGBA")
            except OSError:
                continue
            if imagen.size != (lado, lado):
                imagen = imagen.resize((lado, lado), Image.LANCZOS)
            return _png(imagen)
    return None


def trazos_de(curvas: Sequence[tuple[str, Sequence[tuple[float, float]]]]) -> tuple[tuple[str, tuple[tuple[float, float], ...]], ...]:
    """Pasa las curvas a una clave hashable (coordenadas a 0,05 px: lo que no se ve no rompe la caché)."""
    return tuple((c, tuple((round(x * 20) / 20, round(y * 20) / 20) for x, y in pts)) for c, pts in curvas)


def vaciar_cache() -> None:
    casilla.cache_clear()
    curva.cache_clear()
    glifo.cache_clear()
