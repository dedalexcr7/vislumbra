# SPDX-License-Identifier: GPL-3.0-or-later
"""Tema y widgets dibujados en ``Canvas`` para el panel (Tk no hace esquinas redondeadas ni degradados).

Los colores y las medidas salen del CSS de la maqueta aprobada (``docs/diseno-panel-maqueta.md``).
Las medidas se dan en píxeles de la maqueta (100 % de escala) y se pasan por ``px()``, que las
ajusta al DPI de la ventana. Aquí no hay lógica de la app: solo dibujo y gestos.
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import font as tkfont

from . import dibujo

# --- Tema (CSS de la maqueta) ----------------------------------------------------------------------
FONDO_VENTANA = "#1d1d1a"
CABECERA = "#191916"
BORDE_VENTANA = "#34332d"
LINEA = "#2c2b26"
BOTON = "#2a2925"
BOTON_HOVER = "#34332d"
BORDE_BOTON = "#45443c"
CAMPO = "#141412"
PESTANA = "#23221f"
PESTANA_ACTIVA = "#2f2d26"
TEXTO = "#ece8dc"
TEXTO_SUAVE = "#a7a392"
TEXTO_OSCURO = "#1d1d1a"
ACENTO = "#c9b98f"
ACENTO_HOVER = "#d6c8a2"
OLIVA = "#8c8a5e"
PISTA = "#3a3933"
MARCA_NEUTRO = "#6d6b5c"
VERDE = "#9cc47a"
AVISO = "#e8b062"
AVISO_MARGEN = "#e0a050"
PELIGRO = "#e06a5a"
CANAL = {"r": "#e0705a", "g": "#7fbf6a", "b": "#6a9be0"}
DEGRADADO_TEMPERATURA = ("#d98a45", "#d8d4c8", "#6f9be0")
FUERTE_FONDO = "#3a2c17"
FUERTE_BORDE = "#8a6328"
CASILLA_VACIA = "#f0ede4"
CASILLA_BORDE = "#8c8a7c"

_ESCALA = 1.0
_BASE = 1.0  # la escala que da Windows, sin el porcentaje de «Tamaño de la interfaz»


def fijar_escala(raiz: tk.Misc, porcentaje: int = 100) -> float:
    """Toma la escala de pantalla (DPI / 96) de Tk y la multiplica por ``porcentaje`` / 100 («Tamaño de la interfaz» de Ajustes).

    ``px()`` la aplica a todas las medidas.
    """
    global _ESCALA, _BASE
    try:
        base = max(1.0, raiz.winfo_fpixels("1i") / 96.0)
    except tk.TclError:
        base = 1.0
    _BASE = base
    _ESCALA = base * max(1, porcentaje) / 100.0
    return _ESCALA


def escala_windows() -> float:
    return _BASE


def px(n: float) -> int:
    return int(round(n * _ESCALA))


def fuente(tam: float, negrita: bool = False) -> tuple:
    """Fuente de ``tam`` píxeles de la maqueta (tamaño negativo en Tk = píxeles)."""
    base = ("Segoe UI", -px(tam))
    return base + ("bold",) if negrita else base


def recortar(fuente_: tkfont.Font, texto: str, max_px: int) -> str:
    """Acorta ``texto`` con «…» al final hasta que quepa en ``max_px`` píxeles con la fuente dada.

    Los nombres de perfil los elige el usuario (hasta 40 caracteres) y un nombre largo ensanchaba la
    ventana y la volvía a pintar entera (I-13): lo que se muestra se recorta, el nombre real no cambia.
    """
    if fuente_.measure(texto) <= max_px:
        return texto
    for k in range(len(texto) - 1, 0, -1):
        candidato = texto[:k].rstrip() + "…"
        if fuente_.measure(candidato) <= max_px:
            return candidato
    return "…"


# --- Utilidades puras --------------------------------------------------------------------------------
def _rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def mezclar(a: str, b: str, t: float) -> str:
    """Color entre ``a`` (t = 0) y ``b`` (t = 1)."""
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def degradado(colores: Sequence[str], t: float) -> str:
    """Color del degradado de varias paradas igualmente espaciadas en ``t`` (0..1)."""
    t = min(1.0, max(0.0, t))
    if len(colores) == 1:
        return colores[0]
    tramo = t * (len(colores) - 1)
    i = min(int(tramo), len(colores) - 2)
    return mezclar(colores[i], colores[i + 1], tramo - i)


def nueva_posicion(origen_ventana: tuple[int, int], origen_raton: tuple[int, int], raton: tuple[int, int]) -> tuple[int, int]:
    """Esquina de la ventana al arrastrar la cabecera: se mueve lo mismo que el ratón."""
    return origen_ventana[0] + raton[0] - origen_raton[0], origen_ventana[1] + raton[1] - origen_raton[1]


def _puntos_redondeados(x0: float, y0: float, x1: float, y1: float, r: float, n: int = 8) -> list[float]:
    pts: list[float] = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return pts


def recortar_por_abajo(pts: Sequence[float], y_corte: float) -> list[float]:
    """Parte de un polígono convexo (lista plana x, y, x, y…) que queda por debajo de ``y_corte`` (y crece hacia abajo).

    Sutherland–Hodgman con un solo semiplano: sirve para la barra de color del borde inferior de una tarjeta
    redondeada, que así sigue la curva de las esquinas en lugar de sobresalir de ellas.
    """
    puntos = list(zip(pts[0::2], pts[1::2]))
    salida: list[tuple[float, float]] = []
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:] + puntos[:1]):
        dentro0, dentro1 = y0 >= y_corte, y1 >= y_corte
        if dentro0:
            salida.append((x0, y0))
        if dentro0 != dentro1:
            t = (y_corte - y0) / (y1 - y0)
            salida.append((x0 + (x1 - x0) * t, y_corte))
    return [v for p in salida for v in p]


def rect_redondeado(c: tk.Canvas, x0: float, y0: float, x1: float, y1: float, r: float, outline: str | None = None, **kw) -> int:
    """Rectángulo con esquinas redondeadas en un lienzo. Con ``outline`` el borde (de 1 px) es otro polígono debajo:
    el contorno de Tk sale discontinuo en las curvas. Devuelve el polígono exterior."""
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    relleno = kw.pop("fill", "")
    if outline and outline != relleno:
        ext = c.create_polygon(_puntos_redondeados(x0, y0, x1, y1, r), fill=outline, outline="", **kw)
        c.create_polygon(_puntos_redondeados(x0 + 1, y0 + 1, x1 - 1, y1 - 1, max(0.0, r - 1)), fill=relleno, outline="", **kw)
        return ext
    return c.create_polygon(_puntos_redondeados(x0, y0, x1, y1, r), fill=relleno, outline="", **kw)


def _lienzo(master, **kw) -> dict:
    return dict(bg=master.cget("bg"), highlightthickness=0, bd=0, **kw)


# --- Botón --------------------------------------------------------------------------------------------
class Boton(tk.Canvas):
    """Botón de esquinas redondeadas. ``configure(text=, state=, estilo=, punto=)`` y ``cget`` como un ``tk.Button``."""

    ESTILOS = {
        "normal": (BOTON, BORDE_BOTON, TEXTO, BOTON_HOVER),
        "activo": (ACENTO, ACENTO, TEXTO_OSCURO, ACENTO_HOVER),
        "limpio": (None, None, TEXTO, BOTON_HOVER),
        "chip": (PESTANA, BORDE_BOTON, TEXTO, BOTON_HOVER),
    }

    def __init__(
        self, master, texto: str = "", comando: Callable[[], None] | None = None, estilo: str = "normal", alto: int = 32,
        radio: int = 7, tam: int = 13, ancho: int | None = None, minimo: int = 0, relleno: int = 12, punto: str | None = None,
        negrita: bool = False,
    ):
        super().__init__(master, cursor="hand2", takefocus=False, **_lienzo(master))
        self._texto, self._estado, self._estilo, self._punto = texto, "normal", estilo, punto
        self._comando, self._alto, self._radio = comando, alto, radio
        self._ancho, self._minimo, self._relleno = ancho, minimo, relleno
        self._fuente = tkfont.Font(root=master, font=fuente(tam, negrita))
        self._encima = self._pulsado = False
        self._ancho_px = 0
        self._medir()
        self.bind("<Configure>", lambda e: self._dibujar())
        self.bind("<Enter>", lambda e: self._poner(encima=True))
        self.bind("<Leave>", lambda e: self._poner(encima=False, pulsado=False))
        self.bind("<ButtonPress-1>", lambda e: self._poner(pulsado=True))
        self.bind("<ButtonRelease-1>", self._soltar)

    # -- API como tk.Button --------------------------------------------------------------------------------
    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        propios = {k: kw.pop(k) for k in ("text", "state", "estilo", "punto", "command") if k in kw}
        if "text" in propios:
            self._texto = propios["text"]
        if "state" in propios:
            self._estado = str(propios["state"])
        if "estilo" in propios:
            self._estilo = propios["estilo"]
        if "punto" in propios:
            self._punto = propios["punto"]
        if "command" in propios:
            self._comando = propios["command"]
        if kw:
            super().configure(**kw)
        if propios:
            self._medir()
            self._dibujar()

    config = configure

    def cget(self, clave):
        if clave == "text":
            return self._texto
        if clave == "state":
            return self._estado
        return super().cget(clave)

    # -- gestos ---------------------------------------------------------------------------------------------
    def _poner(self, encima: bool | None = None, pulsado: bool | None = None) -> None:
        if encima is not None:
            self._encima = encima
        if pulsado is not None:
            self._pulsado = pulsado
        self._dibujar()

    def _soltar(self, e) -> None:
        era = self._pulsado
        self._pulsado = False
        self._dibujar()
        dentro = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if era and dentro and self._estado != "disabled" and self._comando is not None:
            self._comando()

    def invocar(self) -> None:
        if self._estado != "disabled" and self._comando is not None:
            self._comando()

    # -- dibujo ---------------------------------------------------------------------------------------------
    def _medir(self) -> None:
        w = self._fuente.measure(self._texto) + 2 * px(self._relleno) + (px(18) if self._punto else 0)
        w = px(self._ancho) if self._ancho else max(w, px(self._minimo))
        self._ancho_px = w
        super().configure(width=w, height=px(self._alto))

    def _dibujar(self) -> None:
        self.delete("all")
        w = self.winfo_width() if self.winfo_width() > 1 else self._ancho_px
        h = px(self._alto)
        fondo, borde, texto, hover = self.ESTILOS[self._estilo]
        base = self.cget("bg")
        relleno = fondo or base
        if self._estado == "disabled":
            texto, borde = mezclar(base, texto, 0.45), (mezclar(base, borde, 0.45) if borde else None)
            relleno = mezclar(base, relleno, 0.45) if fondo else base
        elif self._encima:
            relleno = hover
        rect_redondeado(self, 0.5, 0.5, w - 0.5, h - 0.5, px(self._radio), fill=relleno, outline=borde or relleno)
        self._contenido(w, h, texto, relleno)

    def _contenido(self, w: float, h: float, color_texto: str, relleno: str) -> None:
        x = w / 2
        ancla = "center"
        if self._punto:
            self.create_oval(px(12), h / 2 - px(5), px(22), h / 2 + px(5), fill=self._punto, outline="")
            x, ancla = px(30), "w"
        self.create_text(x, h / 2, text=self._texto, fill=color_texto, font=self._fuente, anchor=ancla)


def puntos_engranaje(cx: float, cy: float, r_ext: float, r_int: float, dientes: int = 8) -> list[tuple[float, float]]:
    """Contorno de un engranaje: ``dientes`` dientes trapezoidales entre el radio de la raíz y el de la punta."""
    paso = 2 * math.pi / dientes
    puntos = []
    for k in range(dientes):
        a = k * paso
        for angulo, radio in ((a - paso * 0.28, r_int), (a - paso * 0.15, r_ext), (a + paso * 0.15, r_ext), (a + paso * 0.28, r_int)):
            puntos.append((cx + radio * math.cos(angulo), cy + radio * math.sin(angulo)))
    return puntos


class BotonEngranaje(Boton):
    """Botón cuadrado con un engranaje **dibujado** (no es un carácter: Tk tarda ~76 ms la primera vez que pinta un
    símbolo que no está en la fuente, y se notaría como un tirón; lección de I-13)."""

    insignia = False  # punto de aviso (p. ej. hay una versión nueva); se cambia con ``configure(insignia=...)``

    def __init__(self, master, comando: Callable[[], None] | None = None, lado: int = 32):
        super().__init__(master, "", comando, alto=lado, ancho=lado, relleno=0)

    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        if "insignia" in kw:
            self.insignia = bool(kw.pop("insignia"))
            self._dibujar()
        if kw:
            super().configure(**kw)

    config = configure

    def _contenido(self, w: float, h: float, color_texto: str, relleno: str) -> None:
        cx, cy = w / 2, h / 2
        self.create_polygon(
            [v for p in puntos_engranaje(cx, cy, px(9.5), px(6.8)) for v in p], fill=color_texto, outline=color_texto, width=px(1),
            joinstyle="round",
        )
        self.create_oval(cx - px(2.8), cy - px(2.8), cx + px(2.8), cy + px(2.8), fill=relleno, outline="")  # el agujero
        if self.insignia:  # punto de aviso arriba a la derecha, con un borde del color del botón para que se separe del engranaje
            r, x, y = px(5), w - px(7.5), px(7.5)
            self.create_oval(x - r, y - r, x + r, y + r, fill=AVISO, outline=relleno, width=px(1.5))


class BotonMinimizar(Boton):
    """Botón cuadrado de la cabecera con una raya **dibujada** (no un carácter de la fuente: ver ``BotonEngranaje``)."""

    def __init__(self, master, comando: Callable[[], None] | None = None, lado: int = 32):
        super().__init__(master, "", comando, estilo="limpio", ancho=lado, relleno=0)

    def _contenido(self, w: float, h: float, color_texto: str, relleno: str) -> None:
        y = h / 2 + px(4)
        self.create_line(w / 2 - px(6), y, w / 2 + px(6), y, fill=color_texto, width=px(1.6), capstyle="round")


# --- Barra lateral de secciones ---------------------------------------------------------------------------
class ItemLateral(tk.Canvas):
    """Entrada de una barra lateral (Ajustes): texto a la izquierda; la elegida lleva fondo y una raya de acento."""

    def __init__(self, master, texto: str, comando: Callable[[], None] | None = None, ancho: int = 140, alto: int = 34, tam: int = 13):
        super().__init__(master, cursor="hand2", takefocus=False, width=px(ancho), height=px(alto), **_lienzo(master))
        self._texto, self._comando, self.elegido, self._encima = texto, comando, False, False
        self._fuente = fuente(tam)
        self.bind("<Configure>", lambda e: self._dibujar())
        self.bind("<Enter>", lambda e: self._poner_encima(True))
        self.bind("<Leave>", lambda e: self._poner_encima(False))
        self.bind("<ButtonRelease-1>", lambda e: self.invocar() if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height() else None)
        self._dibujar()

    def cget(self, clave):
        return self._texto if clave == "text" else super().cget(clave)

    def elegir(self, valor: bool) -> None:
        self.elegido = bool(valor)
        self._dibujar()

    def invocar(self) -> None:
        if self._comando is not None:
            self._comando()

    def _poner_encima(self, valor: bool) -> None:
        self._encima = valor
        self._dibujar()

    def _dibujar(self) -> None:
        self.delete("all")
        w = self.winfo_width() if self.winfo_width() > 1 else px(140)
        h = px(34)
        if self.elegido or self._encima:
            rect_redondeado(self, 0.5, 0.5, w - 0.5, h - 0.5, px(7), fill=PESTANA_ACTIVA if self.elegido else BOTON_HOVER, outline="")
        if self.elegido:
            self.create_line(px(3), px(8), px(3), h - px(8), fill=ACENTO, width=px(3), capstyle="round")
        self.create_text(px(16), h / 2, text=self._texto, fill=TEXTO if (self.elegido or self._encima) else TEXTO_SUAVE, font=self._fuente, anchor="w")


# --- Agarre de la esquina -------------------------------------------------------------------------------
def porcentaje_arrastrado(pct0: int, ancho0: float, alto0: float, dx: float, dy: float, minimo: int, maximo: int, paso: int = 5) -> int:
    """Porcentaje de «Tamaño de la interfaz» al arrastrar la esquina inferior derecha ``dx``, ``dy`` px desde el tamaño inicial.

    El panel conserva sus proporciones: se toma la media de lo que crece el ancho y el alto, se redondea a múltiplos de
    ``paso`` (menos reconstrucciones) y se limita a [minimo, maximo].
    """
    razon = ((ancho0 + dx) / max(1.0, ancho0) + (alto0 + dy) / max(1.0, alto0)) / 2
    pct = int(round(pct0 * razon / paso)) * paso
    return max(minimo, min(maximo, pct))


class AgarreEsquina(tk.Canvas):
    """Tres rayas en diagonal en la esquina inferior derecha de la ventana: se agarra para cambiar su tamaño (``Panel`` hace el resto)."""

    LADO = 16

    def __init__(self, master):
        super().__init__(master, cursor="size_nw_se", takefocus=False, bg=FONDO_VENTANA, highlightthickness=0, bd=0)
        self.reajustar()

    def reajustar(self) -> None:
        """Se llama al cambiar la escala: nuevo tamaño y nuevo dibujo."""
        n = px(self.LADO)
        self.configure(width=n, height=n)
        self.delete("all")
        for k in (4, 8, 12):  # rayas de la esquina, cada una más larga
            self.create_line(n - px(k), n - px(2), n - px(2), n - px(k), fill=MARCA_NEUTRO, width=max(1, px(1.5)), capstyle="round")


# --- Casilla --------------------------------------------------------------------------------------------
class Casilla(tk.Canvas):
    """Casilla con texto, ligada a una ``BooleanVar``. Al pulsar cambia la variable y llama al comando (como ``tk.Checkbutton``)."""

    def __init__(self, master, texto: str, variable: tk.BooleanVar, comando: Callable[[], None] | None = None, tam: int = 13, alto: int = 24):
        super().__init__(master, cursor="hand2", takefocus=False, **_lienzo(master))
        self._texto, self._var, self._comando, self._estado = texto, variable, comando, "normal"
        self._alto = max(16, alto)  # en px de la maqueta; 16 = justo la caja (no tapa lo que tenga encima)
        self._imagenes: dict[tuple, tk.PhotoImage] = {}  # el PhotoImage es de esta ventana: lo guarda el widget; el PNG, la caché de dibujo
        self._fuente = tkfont.Font(root=master, font=fuente(tam))
        super().configure(width=px(24) + self._fuente.measure(texto) + px(2), height=px(self._alto))
        variable.trace_add("write", lambda *a: self._dibujar())
        self.bind("<ButtonRelease-1>", self._pulsar)
        self.bind("<Configure>", lambda e: self._dibujar())
        self._dibujar()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        if "state" in kw:
            self._estado = str(kw.pop("state"))
        if "text" in kw:
            self._texto = kw.pop("text")
        if kw:
            super().configure(**kw)
        self._dibujar()

    config = configure

    def cget(self, clave):
        if clave == "state":
            return self._estado
        if clave == "text":
            return self._texto
        return super().cget(clave)

    def _pulsar(self, _e) -> None:
        if self._estado == "disabled":
            return
        self._var.set(not self._var.get())
        if self._comando is not None:
            self._comando()

    def _dibujar(self) -> None:
        self.delete("all")
        h = px(self._alto)
        base = self.cget("bg")
        apagada = self._estado == "disabled"
        marcada = bool(self._var.get())
        lado = px(16)  # la caja es un cuadrado exacto: ancho = alto
        relleno = ACENTO if marcada else CASILLA_VACIA
        borde = relleno if marcada else CASILLA_BORDE
        if apagada:
            relleno, borde = mezclar(base, relleno, 0.45), mezclar(base, borde, 0.45)
        clave = (lado, marcada, relleno, borde, TEXTO_OSCURO)
        imagen = self._imagenes.get(clave)
        if imagen is None:
            imagen = self._imagenes[clave] = tk.PhotoImage(master=self, data=dibujo.a_base64(dibujo.casilla(*clave)))
        self.create_image(0, (h - lado) // 2, image=imagen, anchor="nw")
        self.create_text(px(24), h / 2, text=self._texto, fill=mezclar(base, TEXTO, 0.45) if apagada else TEXTO, font=self._fuente, anchor="w")


# --- Tarjeta --------------------------------------------------------------------------------------------
class Tarjeta(tk.Frame):
    """Marco con borde y esquinas redondeadas. Los hijos se empaquetan dentro como en un ``Frame``.

    ``inset``: color de una raya interior abajo (la pestaña de monitor seleccionada).
    """

    def __init__(self, master, fondo: str, borde: str, radio: int = 10, padx: int = 12, pady: int = 12, inset: str | None = None, **kw):
        super().__init__(master, bg=fondo, padx=px(padx), pady=px(pady), **kw)
        self.fondo, self.borde, self.radio, self.inset = fondo, borde, radio, inset
        self._fuera = master.cget("bg")
        self.lienzo = tk.Canvas(self, bg=self._fuera, highlightthickness=0, bd=0)
        # padx/pady de un Frame son su borde interno: ``place`` mide dentro de él, así que se compensa
        self.lienzo.place(x=-px(padx), y=-px(pady), relwidth=1, relheight=1, width=2 * px(padx), height=2 * px(pady))
        tk.Misc.lower(self.lienzo)  # Canvas.lower mueve elementos: aquí hay que bajar el widget
        self.lienzo.bind("<Configure>", lambda e: self._pintar())

    def reconfigurar(self, fondo: str, borde: str, inset: str | None = None) -> None:
        """Cambia los colores sin recrear la tarjeta (recrearla repinta el panel entero). Los hijos los recolorea quien llama."""
        if (fondo, borde, inset) == (self.fondo, self.borde, self.inset):
            return
        self.fondo, self.borde, self.inset = fondo, borde, inset
        self.configure(bg=fondo)
        self._pintar()

    def _pintar(self) -> None:
        c = self.lienzo
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        rect_redondeado(c, 0.5, 0.5, w - 0.5, h - 0.5, px(self.radio), fill=self.fondo, outline=self.borde)
        if self.inset:  # barra inferior: el propio borde engrosado, con la curva de las esquinas
            contorno = _puntos_redondeados(0.5, 0.5, w - 0.5, h - 0.5, px(self.radio), 12)
            c.create_polygon(recortar_por_abajo(contorno, h - 0.5 - px(3)), fill=self.inset, outline="")


# --- Texto con dos estilos ----------------------------------------------------------------------------
class TextoMixto(tk.Canvas):
    """Una etiqueta cuyo texto se parte en dos tramos con estilo distinto («Editando» + «Oscuro»).

    El texto se parte en la primera aparición de ``separador``. Con ``lados`` el segundo tramo va
    pegado a la derecha. ``cget("text")`` devuelve el texto completo (como un ``tk.Label``).
    """

    def __init__(self, master, separador: str, tam1: int, color1: str, tam2: int, color2: str, negrita2: bool = False, lados: bool = False, alto: int = 22):
        super().__init__(master, **_lienzo(master))
        self._sep, self._lados, self._alto = separador, lados, alto
        self._f1 = tkfont.Font(root=master, font=fuente(tam1))
        self._f2 = tkfont.Font(root=master, font=fuente(tam2, negrita2))
        self._c1, self._c2 = color1, color2
        self._texto = ""
        super().configure(height=px(alto), width=px(10))
        self.bind("<Configure>", lambda e: self._dibujar())

    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        if "text" in kw:
            self._texto = kw.pop("text")
        if kw:
            super().configure(**kw)
        self._dibujar()

    config = configure

    def cget(self, clave):
        return self._texto if clave == "text" else super().cget(clave)

    def _partes(self) -> tuple[str, str]:
        i = self._texto.find(self._sep)
        if i < 0:
            return self._texto, ""
        return self._texto[:i], self._texto[i + len(self._sep):]

    def _dibujar(self) -> None:
        self.delete("all")
        a, b = self._partes()
        h = px(self._alto)
        self.create_text(0, h / 2, text=a, fill=self._c1, font=self._f1, anchor="w")
        if not b:
            return
        if self._lados:
            self.create_text(max(self.winfo_width(), 1), h / 2, text=b, fill=self._c2, font=self._f2, anchor="e")
            return
        x = self._f1.measure(a + self._sep)
        self.create_text(x, h / 2, text=b, fill=self._c2, font=self._f2, anchor="w")
        if not self._lados:
            super().configure(width=x + self._f2.measure(b) + px(2))


# --- Logo ----------------------------------------------------------------------------------------------
def dibujar_logo(c: tk.Canvas, lado: int = 16) -> None:
    """El logo del autor: la misma imagen que la bandeja y el ``.ico`` (``dibujo.glifo``, del tamaño más cercano a la escala).

    Si faltan los archivos se dibujan los tres polígonos del SVG de la maqueta, en un lienzo de 24 × 24.
    """
    png = dibujo.glifo(px(lado))
    if png is not None:
        c._glifo = tk.PhotoImage(master=c, data=dibujo.a_base64(png))  # el widget guarda la imagen: si Python la recoge, Tk la pierde
        c.create_image(0, 0, image=c._glifo, anchor="nw")
        return
    k = px(lado) / 24
    formas = (
        (((3, 3), (11, 3), (11, 6), (6, 6), (6, 11), (3, 11)), "#d8c9a0"),
        (((21, 21), (13, 21), (13, 18), (18, 18), (18, 13), (21, 13)), "#d8c9a0"),
        (((15, 3), (19, 3), (9, 21), (5, 21)), OLIVA),
    )
    for puntos, col in formas:
        c.create_polygon([v * k for p in puntos for v in p], fill=col, outline="")


# --- Campo de texto y desplegable oscuros ---------------------------------------------------------------------
class CampoRedondo(tk.Canvas):
    """Línea de texto con esquinas redondeadas que ocupa el ancho disponible. El ``Entry`` es ``.entrada``."""

    def __init__(self, master, variable: tk.StringVar, alto: int = 32, tam: int = 13):
        super().__init__(master, width=px(100), height=px(alto), **_lienzo(master))
        self._alto, self._enfocado = alto, False
        self.entrada = tk.Entry(
            self, textvariable=variable, bg=CAMPO, fg=TEXTO, insertbackground=TEXTO, relief="flat", bd=0, highlightthickness=0, font=fuente(tam),
        )
        self._ventana = self.create_window(px(10), px(alto) / 2, window=self.entrada, anchor="w", height=px(alto - 12))
        self.entrada.bind("<FocusIn>", lambda e: self._poner(True), add="+")
        self.entrada.bind("<FocusOut>", lambda e: self._poner(False), add="+")
        self.entrada.bind("<Button-1>", lambda e: self.entrada.focus_force(), add="+")  # ventana sin borde: pide el foco
        self.bind("<Configure>", lambda e: self._dibujar())

    def _poner(self, enfocado: bool) -> None:
        self._enfocado = enfocado
        self._dibujar()

    def _dibujar(self) -> None:
        self.delete("borde")
        w, h = max(self.winfo_width(), 2), px(self._alto)
        rect_redondeado(self, 0.5, 0.5, w - 0.5, h - 0.5, px(7), fill=CAMPO, outline=ACENTO if self._enfocado else BORDE_BOTON, tags="borde")
        self.tag_lower("borde")
        self.itemconfigure(self._ventana, width=max(1, w - px(20)))


class Selector(tk.Canvas):
    """Desplegable oscuro con la API básica de un ``ttk.Combobox`` de solo lectura: ``textvariable``, ``values``, ``state``
    y el evento virtual ``<<ComboboxSelected>>``. Al pulsarlo abre la lista de valores; pulsarlo con la lista abierta la cierra."""

    PAUSA_REAPERTURA = 0.6  # segundos

    def __init__(
        self, master, variable: tk.StringVar, valores=(), estado: str = "readonly", alto: int = 32, tam: int = 13,
        comando: Callable[[], None] | None = None,
    ):
        super().__init__(master, width=px(100), height=px(alto), cursor="hand2", takefocus=False, **_lienzo(master))
        self._var, self._valores, self._estado, self._alto, self._encima = variable, list(valores), estado, alto, False
        self._fuente = tkfont.Font(root=master, font=fuente(tam))
        self._tam, self._comando = tam, comando
        self._t_cierre = -1e9  # cuándo se cerró la lista por última vez
        variable.trace_add("write", lambda *a: self._dibujar())
        self.bind("<Configure>", lambda e: self._dibujar())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._abrir)

    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        if "values" in kw:
            self._valores = list(kw.pop("values"))
        if "state" in kw:
            self._estado = str(kw.pop("state"))
        if kw:
            super().configure(**kw)
        self._dibujar()

    config = configure

    def cget(self, clave):
        if clave == "values":
            return self._valores
        if clave == "state":
            return self._estado
        return super().cget(clave)

    def _hover(self, encima: bool) -> None:
        self._encima = encima
        self._dibujar()

    def _abrir(self, _e) -> None:
        if self._estado == "disabled" or not self._valores:
            return
        # Si la lista acaba de cerrarse, este clic es el que la cerró (Windows lo reenvía al lienzo): no se reabre.
        if time.monotonic() - self._t_cierre < self.PAUSA_REAPERTURA:
            return
        menu = tk.Menu(self, tearoff=0, bg=BOTON, fg=TEXTO, activebackground=ACENTO, activeforeground=TEXTO_OSCURO, bd=0, font=fuente(self._tam))
        for v in self._valores:
            menu.add_command(label=v, command=lambda v=v: self.elegir(v))
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())
        finally:
            menu.grab_release()
            self._t_cierre = time.monotonic()

    def elegir(self, valor: str) -> None:
        self._var.set(valor)
        if self._comando is not None:  # el lienzo no recibe eventos virtuales mientras está oculto (pruebas)
            self._comando()
        self.event_generate("<<ComboboxSelected>>")

    def _dibujar(self) -> None:
        self.delete("all")
        w, h = max(self.winfo_width(), 2), px(self._alto)
        base = self.cget("bg")
        apagado = self._estado == "disabled"
        borde = ACENTO if self._encima and not apagado else BORDE_BOTON
        texto, flecha = TEXTO, TEXTO_SUAVE
        if apagado:
            borde, texto, flecha = mezclar(base, borde, 0.45), mezclar(base, TEXTO, 0.45), mezclar(base, TEXTO_SUAVE, 0.45)
        rect_redondeado(self, 0.5, 0.5, w - 0.5, h - 0.5, px(7), fill=mezclar(base, CAMPO, 0.45) if apagado else CAMPO, outline=borde)
        disponible, valor = w - px(40), self._var.get()
        if self._fuente.measure(valor) > disponible:  # no cabe: se recorta con «…»
            while valor and self._fuente.measure(valor + "…") > disponible:
                valor = valor[:-1]
            valor += "…"
        self.create_text(px(10), h / 2, text=valor, fill=texto, font=self._fuente, anchor="w")
        x, y = w - px(16), h / 2
        self.create_line(x - px(5), y - px(2), x, y + px(3), x + px(5), y - px(2), fill=flecha, width=max(2, px(2)), capstyle="round", joinstyle="round")
