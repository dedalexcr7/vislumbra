# SPDX-License-Identifier: GPL-3.0-or-later
"""Icono de la bandeja del sistema con ``pystray``.

El menú y el texto emergente se calculan con funciones puras (``construir_menu`` y
``texto_emergente``) a partir de una ``InfoBandeja``; ``Bandeja`` solo los traduce a
``pystray``. Los clics llegan en el hilo de ``pystray``: ``Bandeja`` no toca Tk ni la
pantalla, solo llama a ``al_accion(accion, argumento)`` y la app lo pasa al hilo principal.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pystray
from PIL import Image

from . import sistema

ICONOS = Path(__file__).resolve().parents[1] / "assets" / "iconos"
TAMANO_ICONO = 64
LIMITE_TEXTO_EMERGENTE = 120  # Windows corta el texto emergente a 127 caracteres

# Acciones que la bandeja envía a la app
MOSTRAR_OCULTAR = "mostrar_ocultar"
ALTERNAR_ACTIVO = "alternar_activo"
PERFIL = "perfil"  # con el nombre como argumento
SIGUIENTE = "siguiente"
COMPARAR = "comparar"
ARRANQUE = "arranque"
PROGRAMAS = "programas"
ATAJOS = "atajos"
AJUSTES = "ajustes"
PARTIR_NEUTRA = "partir_neutra"  # «Partir de la rampa neutra»: solo aparece si un monitor traía una rampa ajena
ACTUALIZACION = "actualizacion"  # «Hay una versión nueva…»: abre Ajustes en Actualizaciones
SALIR = "salir"


@dataclass(frozen=True)
class InfoBandeja:
    """Lo que la bandeja necesita saber para dibujar el menú y el texto emergente."""

    activo_on: bool = True
    arranque: bool = False  # ¿se inicia con Windows?
    perfil_activo: str = "Normal"
    perfiles: tuple[str, ...] = ("Normal",)
    ab: bool = False
    grupos: tuple[tuple[str, tuple[int, ...]], ...] = field(default_factory=tuple)  # (perfil, monitores)
    atajos: dict[tuple[str, str], str] = field(default_factory=dict)  # ("accion", "siguiente") / ("perfil", "Código") -> «Ctrl+Alt+P»
    actualizacion: str | None = None  # versión nueva conocida (p. ej. «1.2.0»), si la hay
    rampas_ajenas: int = 0  # monitores que traían una rampa que no puso Vislumbra y aún se conserva como «la original»


@dataclass(frozen=True)
class ItemMenu:
    texto: str = ""
    accion: str | None = None
    argumento: str | None = None
    marcado: bool | None = None  # None: sin casilla
    predeterminado: bool = False  # clic izquierdo en el icono
    hijos: tuple["ItemMenu", ...] | None = None
    separador: bool = False
    habilitado: bool = True  # False: texto gris que hace de cabecera de sección
    atajo: str | None = None  # combinación que se muestra a la derecha del texto


SEPARADOR = ItemMenu(separador=True)


def construir_menu(info: InfoBandeja) -> list[ItemMenu]:
    """Menú de la bandeja: como la maqueta, con la lista de perfiles plana bajo la cabecera «Perfil activo»."""
    def atajo(tipo: str, nombre: str) -> str | None:
        return info.atajos.get((tipo, nombre))

    nueva = [ItemMenu(f"Hay una versión nueva: {info.actualizacion}…", ACTUALIZACION), SEPARADOR] if info.actualizacion else []
    ajenas = [
        ItemMenu(f"Partir de la rampa neutra ({info.rampas_ajenas} monitor{'es' if info.rampas_ajenas != 1 else ''} con otra rampa)", PARTIR_NEUTRA),
        SEPARADOR,
    ] if info.rampas_ajenas else []
    return [
        *nueva,
        *ajenas,
        ItemMenu("Mostrar panel", MOSTRAR_OCULTAR, predeterminado=True, atajo=atajo("accion", "panel")),
        ItemMenu("Activo", ALTERNAR_ACTIVO, marcado=info.activo_on, atajo=atajo("accion", "activo")),
        SEPARADOR,
        ItemMenu("Perfil activo", habilitado=False),
        *(ItemMenu(n, PERFIL, n, marcado=(n == info.perfil_activo), atajo=atajo("perfil", n)) for n in info.perfiles),
        ItemMenu("Siguiente perfil", SIGUIENTE, atajo=atajo("accion", "siguiente")),
        SEPARADOR,
        ItemMenu("Comparar (A/B)", COMPARAR, marcado=info.ab, atajo=atajo("accion", "comparar")),
        ItemMenu("Programas…", PROGRAMAS),
        ItemMenu("Atajos…", ATAJOS),
        ItemMenu("Iniciar con Windows", ARRANQUE, marcado=info.arranque),
        ItemMenu("Ajustes…", AJUSTES),
        ItemMenu("Salir (restaura la pantalla)", SALIR),
    ]


def texto_emergente(info: InfoBandeja) -> str:
    """«Vislumbra · activo · Oscuro (1, 2) · Código (3)»"""
    sufijo = f" · versión nueva {info.actualizacion}" if info.actualizacion else ""
    if not info.activo_on:
        return "Vislumbra · desactivado" + sufijo
    partes = ["Vislumbra", "A/B: pantalla original" if info.ab else "activo"]
    partes += [f"{nombre} ({', '.join(map(str, nums))})" for nombre, nums in info.grupos]
    base = " · ".join(partes)
    disponible = LIMITE_TEXTO_EMERGENTE - len(sufijo)  # el aviso de versión nueva siempre cabe; se recorta lo demás
    if len(base) > disponible:
        base = base[: disponible - 1] + "…"
    return base + sufijo


def cargar_icono(activo: bool = True, tamano: int = TAMANO_ICONO) -> Image.Image:
    """Icono generado por ``herramientas/generar_iconos.py``; si falta, un cuadrado liso (no debe impedir arrancar)."""
    nombre = f"glifo-{tamano}.png" if activo else f"glifo-inactivo-{tamano}.png"
    ruta = ICONOS / nombre
    if ruta.exists():
        return Image.open(ruta).convert("RGBA")
    return Image.new("RGBA", (tamano, tamano), (201, 185, 138, 255) if activo else (120, 120, 120, 160))


class Bandeja:
    """Icono, menú y avisos. ``al_accion(accion, argumento)`` se llama en el hilo de ``pystray``."""

    def __init__(self, al_accion: Callable[[str, str | None], None], obtener_info: Callable[[], InfoBandeja]):
        sistema.menus_oscuros()  # antes de crear el icono: el menú nativo sale con el tema oscuro
        self._al_accion = al_accion
        self._obtener_info = obtener_info
        info = obtener_info()
        self._icono_activo, self._icono_inactivo = cargar_icono(True), cargar_icono(False)
        self.icono = pystray.Icon(
            "vislumbra", self._icono_activo if info.activo_on else self._icono_inactivo, texto_emergente(info),
            menu=pystray.Menu(lambda: tuple(self._convertir(i) for i in construir_menu(self._obtener_info()))),
        )

    # -- menú ---------------------------------------------------------------------------------------------------------------
    def _convertir(self, item: ItemMenu):
        if item.separador:
            return pystray.Menu.SEPARATOR
        # Un tabulador separa el texto de la combinación, que Windows alinea a la derecha (como un acelerador).
        texto = item.texto + (f"\t{item.atajo}" if item.atajo else "")
        if item.hijos is not None:
            return pystray.MenuItem(texto, pystray.Menu(*[self._convertir(h) for h in item.hijos]))
        return pystray.MenuItem(
            texto,
            self._crear_accion(item.accion, item.argumento),
            checked=None if item.marcado is None else self._crear_casilla(item.marcado),
            default=item.predeterminado,
            enabled=item.habilitado,
            radio=item.marcado is not None and item.accion == PERFIL,
        )

    # pystray cuenta los argumentos de cada función (icono, elemento): no pueden llevar valores por defecto.
    def _crear_accion(self, accion: str | None, argumento: str | None):
        def ejecutar(icono, elemento):
            self._al_accion(accion, argumento)

        return ejecutar

    @staticmethod
    def _crear_casilla(marcado: bool):
        def casilla(elemento):
            return marcado

        return casilla

    # -- ciclo de vida -------------------------------------------------------------------------------------------------------------
    def iniciar(self) -> None:
        """Arranca el bucle de mensajes de la bandeja en su propio hilo."""
        self.icono.run_detached()

    def actualizar(self) -> None:
        """Vuelve a calcular el menú, el texto emergente y el icono (activo o inactivo)."""
        info = self._obtener_info()
        self.icono.icon = self._icono_activo if info.activo_on else self._icono_inactivo
        self.icono.title = texto_emergente(info)
        self.icono.update_menu()

    def avisar(self, titulo: str, mensaje: str) -> None:
        """Notificación de Windows; si no se puede, se ignora (no es esencial)."""
        try:
            self.icono.notify(mensaje, titulo)
        except Exception:
            pass

    def detener(self) -> None:
        try:
            self.icono.stop()
        except Exception:
            pass
