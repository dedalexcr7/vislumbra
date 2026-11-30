# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.dibujo`` (Pillow, sin Tk): tamaños, forma cuadrada y caché."""

import io

import pytest
from PIL import Image

from vislumbra import color, dibujo
from vislumbra.panel import puntos_curva


def _abrir(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("RGBA")


@pytest.fixture(autouse=True)
def _limpio():
    dibujo.vaciar_cache()
    yield
    dibujo.vaciar_cache()


@pytest.mark.parametrize("lado", [16, 20, 24, 32])
@pytest.mark.parametrize("marcada", [False, True])
def test_la_casilla_es_cuadrada_a_cualquier_escala(lado, marcada):
    img = _abrir(dibujo.casilla(lado, marcada, "#c9b98f", "#8c8a7c", "#1d1d1a"))
    assert img.size == (lado, lado)
    caja = img.getchannel("A").point(lambda a: 255 if a > 127 else 0).getbbox()
    assert caja == (0, 0, lado, lado)  # lo opaco llena el cuadrado exacto: ancho = alto


def test_la_casilla_tiene_esquinas_transparentes_y_centro_del_relleno():
    img = _abrir(dibujo.casilla(32, False, "#f0ede4", "#8c8a7c", "#1d1d1a"))
    assert img.getpixel((0, 0))[3] < 8  # la esquina deja ver el fondo (el suavizado puede dejar un resto mínimo)
    assert img.getpixel((16, 16))[:3] == (0xF0, 0xED, 0xE4)


def test_el_visto_solo_aparece_si_esta_marcada():
    sin = _abrir(dibujo.casilla(32, False, "#c9b98f", "#c9b98f", "#1d1d1a"))
    con = _abrir(dibujo.casilla(32, True, "#c9b98f", "#c9b98f", "#1d1d1a"))
    oscuros = lambda im: sum(n for n, p in im.getcolors(maxcolors=1 << 16) if p[3] > 200 and sum(p[:3]) < 200)
    assert oscuros(sin) == 0 and oscuros(con) > 10


def test_la_cache_reutiliza_la_imagen():
    a = dibujo.casilla(20, True, "#c9b98f", "#c9b98f", "#1d1d1a")
    b = dibujo.casilla(20, True, "#c9b98f", "#c9b98f", "#1d1d1a")
    assert a is b and dibujo.casilla.cache_info().hits == 1 and dibujo.casilla.cache_info().misses == 1
    dibujo.casilla(24, True, "#c9b98f", "#c9b98f", "#1d1d1a")
    assert dibujo.casilla.cache_info().misses == 2  # otro tamaño: otra imagen


def _curva(lado=130, rampa=None, **kw):
    rampa = rampa or color.rampa_identidad()
    interior = lado - 8
    trazos = dibujo.trazos_de([("#6a9be0", puntos_curva(rampa, interior, interior, 0, color.PUNTOS))])
    args = dict(fondo="#141412", borde="#34332d", diagonal="#4a4940", grosor=2, radio=8)
    args.update(kw)
    return dibujo.curva(lado, 4, trazos, **args)


@pytest.mark.parametrize("lado", [130, 163, 195, 260])
def test_la_curva_sale_del_tamano_pedido(lado):
    assert _abrir(_curva(lado)).size == (lado, lado)


def test_la_curva_usa_todos_los_puntos_y_es_suave():
    pts = puntos_curva(color.rampa_identidad(), 122, 122, 0, color.PUNTOS)
    assert len(pts) == color.PUNTOS
    img = _abrir(_curva())
    colores = {p[:3] for _, p in img.getcolors(maxcolors=1 << 16) if p[3] == 255}
    assert len(colores) > 8  # tonos intermedios: bordes suavizados, no solo «fondo» y «trazo»


def test_la_curva_se_cachea_por_forma_y_cambia_con_la_forma():
    a, b = _curva(), _curva()
    assert a is b and dibujo.curva.cache_info().hits == 1
    otra = color.construir_rampa_segura(color.Ajuste.uniforme(0.0, 7.5, 1.7))
    assert _curva(rampa=otra) != a


def test_trazos_de_redondea_para_que_la_cache_no_se_rompa_por_ruido():
    a = dibujo.trazos_de([("#fff", [(1.0001, 2.0), (3.0, 4.0)])])
    b = dibujo.trazos_de([("#fff", [(1.0002, 2.0), (3.0, 4.0)])])
    assert a == b


def test_base64_es_un_png_valido():
    import base64
    assert base64.b64decode(dibujo.a_base64(_curva())).startswith(b"\x89PNG")


@pytest.mark.parametrize("lado", [16, 20, 24, 30, 32, 40, 64])
def test_el_glifo_sale_del_tamano_pedido_desde_el_icono_de_la_bandeja(lado):
    img = _abrir(dibujo.glifo(lado))
    assert img.size == (lado, lado)


def test_el_glifo_exacto_es_el_mismo_archivo_de_la_bandeja():
    from vislumbra import tray

    original = tray.cargar_icono(True, 24).convert("RGBA")
    assert _abrir(dibujo.glifo(24)).tobytes() == original.tobytes()


def test_el_glifo_solo_agranda_si_no_hay_uno_mayor(tmp_path):
    Image.new("RGBA", (16, 16), (255, 0, 0, 255)).save(tmp_path / "glifo-16.png")
    assert dibujo.glifo(32, tmp_path) is not None  # no hay 32 ni más grande: parte de uno menor
    assert _abrir(dibujo.glifo(32, tmp_path)).size == (32, 32)


def test_el_glifo_sin_archivos_da_none(tmp_path):
    assert dibujo.glifo(16, tmp_path) is None
