# SPDX-License-Identifier: GPL-3.0-or-later
"""Abre el panel con perfiles de ejemplo y guarda un PNG de la ventana (para compararlo con la maqueta).

No toca la gamma: el controlador es falso y no hay aplicador ni bandeja. La ventana aparece
unos segundos en la pantalla; no hay que tocarla ni taparla.

Uso: python herramientas/captura_panel.py [salida.png] [--monitores N] [--normal] [--escala 100|125|150|200] [--editar]
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tkinter as tk  # noqa: E402

from PIL import ImageGrab  # noqa: E402

from vislumbra import color, sistema  # noqa: E402
from vislumbra.estado import Estado  # noqa: E402
from vislumbra.panel import Panel  # noqa: E402
from vislumbra.perfiles import Configuracion, Perfil  # noqa: E402


@dataclass(frozen=True)
class Mon:
    numero: int
    clave: str
    principal: bool = False


class ControladorFalso:
    def rampas_cambiaron(self) -> None: ...
    def persistir(self) -> None: ...
    def ocultar_panel(self) -> None: ...
    def salir(self) -> None: ...


def montar(raiz: tk.Tk, monitores: int = 3, normal: bool = False) -> Panel:
    """Panel con los perfiles de ejemplo de la maqueta (Oscuro activo, el monitor 3 fijo en Código)."""
    conf = Configuracion()
    conf.guardar(Perfil("Oscuro", color.Ajuste.uniforme(0.0, 7.5, 1.7)))
    conf.guardar(Perfil("Muy oscuro", color.Ajuste.uniforme(0.0, 7.5, 2.5)))
    conf.guardar(Perfil("Código", color.Ajuste.uniforme(-20.0, 5.0, 1.0, 6000.0)))
    mons = [Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")][:monitores]
    estado = Estado(conf, mons)
    if not normal:
        estado.cambiar_activo("Oscuro")
        if monitores >= 3:
            estado.fijar_monitor(3, "Código")
    estado.mirar(1)
    panel = Panel(raiz, estado, ControladorFalso())
    panel.refrescar()
    return panel


def _imprimir_ventana(raiz: tk.Tk, ancho: int, alto: int):
    """Imagen de la ventana con ``PrintWindow``: sale aunque otra ventana la tape (no toca la pantalla ni el sistema)."""
    import ctypes
    from ctypes import wintypes

    from PIL import Image

    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    hwnd = int(raiz.wm_frame(), 16)
    hdc = u.GetDC(0)
    memoria = g.CreateCompatibleDC(hdc)
    mapa = g.CreateCompatibleBitmap(hdc, ancho, alto)
    g.SelectObject(memoria, mapa)
    u.PrintWindow(wintypes.HWND(hwnd), memoria, 2)  # PW_RENDERFULLCONTENT

    class Cabecera(ctypes.Structure):
        _fields_ = [("tam", wintypes.DWORD), ("ancho", wintypes.LONG), ("alto", wintypes.LONG), ("planos", wintypes.WORD),
                    ("bits", wintypes.WORD), ("compresion", wintypes.DWORD), ("tam_imagen", wintypes.DWORD),
                    ("xppm", wintypes.LONG), ("yppm", wintypes.LONG), ("usados", wintypes.DWORD), ("importantes", wintypes.DWORD)]

    cab = Cabecera(ctypes.sizeof(Cabecera), ancho, -alto, 1, 32, 0, 0, 0, 0, 0, 0)
    datos = ctypes.create_string_buffer(ancho * alto * 4)
    g.GetDIBits(memoria, mapa, 0, alto, datos, ctypes.byref(cab), 0)
    g.DeleteObject(mapa)
    g.DeleteDC(memoria)
    u.ReleaseDC(0, hdc)
    return Image.frombuffer("RGBA", (ancho, alto), datos, "raw", "BGRA", 0, 1).convert("RGB")


def capturar(raiz: tk.Tk, salida: Path, pos: tuple[int, int] = (80, 60)) -> tuple[int, int]:
    raiz.geometry(f"+{pos[0]}+{pos[1]}")
    raiz.deiconify()
    raiz.attributes("-topmost", True)
    sistema.traer_al_frente(raiz)  # si otra ventana (un navegador a pantalla completa) está delante, se pasa al frente
    for _ in range(6):  # deja que Tk dibuje todo
        raiz.update_idletasks()
        raiz.update()
        raiz.after(60)
    x, y, w, h = raiz.winfo_rootx(), raiz.winfo_rooty(), raiz.winfo_width(), raiz.winfo_height()
    if sys.argv and "--tapada" in sys.argv:  # otra ventana la tapa: se pide a Windows que la dibuje
        _imprimir_ventana(raiz, w, h).save(salida)
    else:
        ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(salida)
    return w, h


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("salida", nargs="?", default="captura-panel.png", type=Path)
    ap.add_argument("--monitores", type=int, default=3, choices=(1, 2, 3))
    ap.add_argument("--normal", action="store_true", help="con «Normal» activo (nada fijo)")
    ap.add_argument("--editar", action="store_true", help="con «Editar» pulsado sobre el perfil activo (por defecto la zona sale en gris)")
    ap.add_argument("--tapada", action="store_true", help="si otra ventana tapa el panel: lo dibuja Windows con PrintWindow")
    ap.add_argument("--pos", default="80,60", help="esquina superior izquierda de la ventana (X,Y), por si algo tapa esa zona")
    ap.add_argument("--escala", type=int, default=0, help="fuerza la escala en %% (por defecto, la de Windows)")
    a = ap.parse_args()
    sistema.activar_dpi()
    raiz = tk.Tk()
    if a.escala:
        raiz.tk.call("tk", "scaling", 96 * a.escala / 100 / 72)  # 1 pulgada = 72 puntos
    panel = montar(raiz, a.monitores, a.normal)
    if a.editar:
        panel.estado.editar()
        panel.refrescar()
    panel.mostrar()
    w, h = capturar(raiz, a.salida, tuple(int(v) for v in a.pos.split(",")))
    print(f"Captura de {w} × {h} px en {a.salida} (escala de Tk: {raiz.winfo_fpixels('1i') / 96:.2f})")
    raiz.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
