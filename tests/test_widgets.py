# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.widgets``: funciones puras y widgets en una ventana oculta (nunca tocan la gamma)."""

import tkinter as tk
from types import SimpleNamespace

import pytest

from vislumbra import widgets
from vislumbra.widgets import Boton, Casilla, Tarjeta, TextoMixto


# --- Funciones puras ------------------------------------------------------------------------------------
def test_mezclar_y_degradado():
    assert widgets.mezclar("#000000", "#ffffff", 0.0) == "#000000"
    assert widgets.mezclar("#000000", "#ffffff", 1.0) == "#ffffff"
    assert widgets.mezclar("#000000", "#ffffff", 0.5) == "#808080"
    paradas = widgets.DEGRADADO_TEMPERATURA
    assert widgets.degradado(paradas, 0.0) == paradas[0] and widgets.degradado(paradas, 0.5) == paradas[1]
    assert widgets.degradado(paradas, 1.0) == paradas[2] and widgets.degradado(paradas, 7) == paradas[2]


def test_fijar_escala_multiplica_la_de_windows_por_el_porcentaje(ventana):
    antes = widgets._ESCALA
    try:
        base = widgets.fijar_escala(ventana)
        assert base >= 1.0
        assert widgets.fijar_escala(ventana, 150) == pytest.approx(base * 1.5)
        assert widgets.px(10) == round(10 * base * 1.5)
        assert widgets.fijar_escala(ventana, 100) == pytest.approx(base)
    finally:
        widgets._ESCALA = antes


def test_nueva_posicion_mueve_la_ventana_lo_mismo_que_el_raton():
    assert widgets.nueva_posicion((100, 50), (400, 300), (430, 290)) == (130, 40)
    assert widgets.nueva_posicion((100, 50), (400, 300), (400, 300)) == (100, 50)


def test_los_puntos_redondeados_quedan_dentro_del_rectangulo():
    pts = widgets._puntos_redondeados(0, 0, 100, 40, 8)
    xs, ys = pts[0::2], pts[1::2]
    assert min(xs) >= 0 and max(xs) <= 100 and min(ys) >= 0 and max(ys) <= 40
    assert len(pts) == 2 * 4 * 9
    assert widgets._puntos_redondeados(0, 0, 10, 10, 99) and True  # el radio se limita en rect_redondeado


@pytest.fixture
def ventana(ventana):
    """Ventana con fondo en hexadecimal (los widgets mezclan colores con el del padre)."""
    ventana.configure(bg=widgets.FONDO_VENTANA)
    return ventana


# --- Widgets ----------------------------------------------------------------------------------------------
def test_boton_se_comporta_como_un_button(ventana):
    llamadas = []
    b = Boton(ventana, "Guardar", lambda: llamadas.append(1))
    assert b.cget("text") == "Guardar" and b.cget("state") == "normal"
    b.invocar()
    b.configure(state="disabled", text="Otro")
    b.invocar()
    assert llamadas == [1] and b.cget("state") == "disabled" and b.cget("text") == "Otro"
    b.configure(estilo="activo", punto="#9cc47a")  # no deben fallar
    b.configure(state="normal")
    b._soltar(SimpleNamespace(x=-5, y=-5))  # suelta fuera: no cuenta como clic
    assert llamadas == [1]
    b.destroy()


def test_el_ancho_del_boton_sigue_al_texto_y_se_puede_fijar(ventana):
    corto, largo = Boton(ventana, "A"), Boton(ventana, "Un texto bastante largo")
    assert largo.winfo_reqwidth() > corto.winfo_reqwidth()
    assert Boton(ventana, "x", ancho=32).winfo_reqwidth() == widgets.px(32)


def test_casilla_cambia_la_variable_y_llama_al_comando(ventana):
    var, llamadas = tk.BooleanVar(master=ventana, value=False), []
    c = Casilla(ventana, "Vincular", var, lambda: llamadas.append(var.get()))
    c._pulsar(None)
    c._pulsar(None)
    assert llamadas == [True, False]
    c.configure(state="disabled")
    c._pulsar(None)
    assert llamadas == [True, False] and c.cget("state") == "disabled"
    c.destroy()


def test_tarjeta_compensa_el_borde_interno_del_marco(ventana):
    t = Tarjeta(ventana, "#191916", "#34332d", padx=12, pady=10)
    tk.Label(t, text="hola").pack()
    t.pack()
    ventana.update_idletasks()
    assert t.lienzo.winfo_width() == t.winfo_width() and t.lienzo.winfo_height() == t.winfo_height()
    t.destroy()


def test_texto_mixto_parte_el_texto_y_devuelve_el_completo(ventana):
    t = TextoMixto(ventana, " ", 13, "#aaaaaa", 14, "#ffffff", negrita2=True)
    t.configure(text="Editando «Oscuro»")
    assert t.cget("text") == "Editando «Oscuro»" and t._partes() == ("Editando", "«Oscuro»")
    assert len(t.find_all()) == 2
    lados = TextoMixto(ventana, ": ", 12, "#aaaaaa", 12, "#ffffff", lados=True)
    lados.configure(text="Margen de Windows: 19 % de 50 %")
    assert lados._partes() == ("Margen de Windows", "19 % de 50 %")
    lados.configure(text="sin separador")
    assert lados._partes() == ("sin separador", "") and len(lados.find_all()) == 1


def test_dibujar_logo_usa_la_imagen_del_logo_de_la_bandeja(ventana):
    c = tk.Canvas(ventana)
    widgets.dibujar_logo(c)
    (item,) = c.find_all()
    assert c.type(item) == "image"
    assert c._glifo.width() == c._glifo.height() == widgets.px(16)
    c.destroy()


def test_dibujar_logo_sin_archivos_cae_a_los_poligonos(ventana, monkeypatch):
    monkeypatch.setattr(widgets.dibujo, "glifo", lambda lado: None)
    c = tk.Canvas(ventana)
    widgets.dibujar_logo(c)
    assert len(c.find_all()) == 3
    c.destroy()


def test_selector_se_comporta_como_un_combobox_de_solo_lectura(ventana):
    var, llamadas = tk.StringVar(master=ventana, value="a"), []
    s = widgets.Selector(ventana, var, ["a", "b"], comando=lambda: llamadas.append(var.get()))
    assert list(s.cget("values")) == ["a", "b"] and s.cget("state") == "readonly"
    s.elegir("b")
    assert var.get() == "b" and llamadas == ["b"]
    s.configure(values=["x"], state="disabled")
    assert s.cget("values") == ["x"] and s.cget("state") == "disabled"
    s._abrir(None)  # desactivado: no abre nada
    s.destroy()


def test_campo_redondo_comparte_la_variable_con_su_entry(ventana):
    var = tk.StringVar(master=ventana, value="juego.exe")
    c = widgets.CampoRedondo(ventana, var)
    assert c.entrada.get() == "juego.exe"
    var.set("otro.exe")
    assert c.entrada.get() == "otro.exe"
    c.destroy()


def test_pulsar_el_selector_con_la_lista_abierta_solo_la_cierra(ventana, monkeypatch):
    aperturas = []

    class MenuFalso:
        def __init__(self, *a, **k): ...
        def add_command(self, **k): ...
        def tk_popup(self, x, y): aperturas.append((x, y))  # en Windows no vuelve hasta que se cierra la lista
        def grab_release(self): ...

    monkeypatch.setattr(widgets.tk, "Menu", MenuFalso)
    s = widgets.Selector(ventana, tk.StringVar(master=ventana, value="a"), ["a", "b"])
    s._abrir(None)
    assert len(aperturas) == 1
    s._abrir(None)  # el clic que cerró la lista llega después al lienzo: no debe reabrirla
    assert len(aperturas) == 1
    s._t_cierre -= widgets.Selector.PAUSA_REAPERTURA + 1  # pasado un rato, un clic nuevo sí la abre
    s._abrir(None)
    assert len(aperturas) == 2
    s.destroy()


# --- recortar (I-13) -----------------------------------------------------------------------------------
class FuenteFalsa:
    """Cada carácter mide 10 px."""

    def measure(self, texto):
        return 10 * len(texto)


def test_recortar_deja_el_texto_si_cabe_y_si_no_lo_acorta_con_puntos_suspensivos():
    f = FuenteFalsa()
    assert widgets.recortar(f, "Oscuro", 60) == "Oscuro"
    assert widgets.recortar(f, "Muy oscuro", 60) == "Muy o…"
    assert widgets.recortar(f, "Muy oscuro", 70) == "Muy os…"
    assert widgets.recortar(f, "Muy oscuro", 5) == "…"  # ni uno cabe: queda el recorte mínimo
    assert widgets.recortar(f, "ab cd", 40) == "ab…"  # sin espacio colgando antes de los puntos
    assert widgets.recortar(f, "", 10) == ""


# --- Engranaje (fase 7) --------------------------------------------------------------------------------------------
def test_puntos_del_engranaje():
    import math

    pts = widgets.puntos_engranaje(50, 50, 10, 7, dientes=8)
    assert len(pts) == 4 * 8
    radios = [math.hypot(x - 50, y - 50) for x, y in pts]
    assert min(radios) == pytest.approx(7) and max(radios) == pytest.approx(10)
    assert sorted(set(round(r, 6) for r in radios)) == [7.0, 10.0]  # solo raíz y punta de los dientes
    assert widgets.puntos_engranaje(0, 0, 10, 7, 6)[0] != widgets.puntos_engranaje(0, 0, 10, 7, 8)[0]


def test_el_boton_engranaje_se_dibuja_sin_texto_y_responde(ventana):
    pulsado = []
    b = widgets.BotonEngranaje(ventana, lambda: pulsado.append(1))
    b.pack()
    ventana.update_idletasks()
    assert b.winfo_reqwidth() == b.winfo_reqheight() == widgets.px(32)
    b._dibujar()
    tipos = {b.type(i) for i in b.find_all()}
    assert "text" not in tipos and "polygon" in tipos  # se dibuja, no es un carácter de la fuente (I-13)
    b.invocar()
    b.configure(state="disabled")
    b.invocar()
    assert pulsado == [1]
    b.destroy()


# --- Barra lateral de secciones (Ajustes) ----------------------------------------------------------------------------
def test_item_lateral_se_elige_y_responde(ventana):
    pulsados = []
    i = widgets.ItemLateral(ventana, "General", lambda: pulsados.append(1))
    i.pack()
    ventana.update_idletasks()
    assert i.cget("text") == "General" and not i.elegido
    sin_elegir = {i.type(x) for x in i.find_all()}
    i.elegir(True)
    assert i.elegido and len(i.find_all()) > len(sin_elegir)  # la elegida lleva fondo y raya de acento
    i.invocar()
    assert pulsados == [1]
    assert i.winfo_reqwidth() == widgets.px(140) and i.winfo_reqheight() == widgets.px(34)
    i.destroy()


def test_el_engranaje_puede_llevar_un_punto_de_aviso(ventana):
    b = widgets.BotonEngranaje(ventana, lambda: None)
    b.pack()
    ventana.update_idletasks()
    b._dibujar()
    sin = len(b.find_all())
    assert b.insignia is False and sin > 0
    b.configure(insignia=True)
    assert b.insignia is True and len(b.find_all()) == sin + 1  # un óvalo más, sin cambiar el tamaño del botón
    assert b.winfo_reqwidth() == b.winfo_reqheight() == widgets.px(32)
    b.configure(insignia=False)
    assert len(b.find_all()) == sin
    b.destroy()


def test_el_boton_minimizar_se_dibuja_sin_texto_y_responde(ventana):
    pulsado = []
    b = widgets.BotonMinimizar(ventana, lambda: pulsado.append(1))
    b.pack()
    ventana.update_idletasks()
    b._dibujar()
    tipos = {b.type(i) for i in b.find_all()}
    assert "text" not in tipos and "line" in tipos  # una raya dibujada, no un carácter de la fuente (I-13)
    assert b.winfo_reqwidth() == widgets.px(32) and b.winfo_reqheight() == widgets.px(32)
    b.invocar()
    assert pulsado == [1]
    b.destroy()


def test_la_barra_inferior_de_la_tarjeta_sigue_la_curva_de_las_esquinas():
    pts = widgets._puntos_redondeados(0.5, 0.5, 199.5, 59.5, 10, 12)
    barra = widgets.recortar_por_abajo(pts, 59.5 - 3)
    ys = barra[1::2]
    assert barra and min(ys) >= 56.5 - 1e-9 and max(ys) <= 59.5
    # en el corte la barra es más estrecha que la tarjeta: no sobresale de las esquinas redondeadas
    xs_corte = [x for x, y in zip(barra[0::2], ys) if abs(y - 56.5) < 1e-9]
    assert xs_corte and min(xs_corte) > 0.5 and max(xs_corte) < 199.5
    assert widgets.recortar_por_abajo(pts, 100) == []  # por debajo de todo: nada


@pytest.mark.parametrize("escala", [1.0, 1.25, 1.5, 2.0])
def test_la_casilla_dibuja_una_caja_cuadrada(ventana, escala):
    antes = widgets._ESCALA
    widgets._ESCALA = escala
    try:
        c = Casilla(ventana, "Vincular", tk.BooleanVar(master=ventana, value=True))
        c.update_idletasks()
        imagen = c._imagenes[next(iter(c._imagenes))]
        assert imagen.width() == imagen.height() == widgets.px(16)
        c.destroy()
    finally:
        widgets._ESCALA = antes


def test_la_casilla_compacta_no_pasa_de_la_altura_de_la_caja(ventana):
    c = Casilla(ventana, "", tk.BooleanVar(master=ventana, value=True), alto=16)
    assert int(c.cget("height")) == widgets.px(16)
    c.destroy()
