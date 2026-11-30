# SPDX-License-Identifier: GPL-3.0-or-later
"""Diálogos con el tema oscuro de la maqueta (sustituyen a los de Tk, que salen claros).

Ventana sin barra, con cabecera propia como el panel. ``Dialogo`` no bloquea: ``ejecutar`` lo
muestra y espera el resultado; las pruebas usan ``Dialogo`` directamente.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable

from . import actualizaciones, sistema, teclado
from .paquete import Cancelado, ErrorPaquete
from .atajos import ACCION as ACCION_ATAJO
from .atajos import ACCIONES as ACCIONES_ATAJOS
from .atajos import ETIQUETAS as ETIQUETAS_ATAJOS
from .atajos import ETIQUETAS_AVISO, PERFIL as PERFIL_ATAJO, ErrorAtajo, combinacion as combinacion_de, tecla_de_vk
from .estado import Estado
from .perfiles import TAMANOS_PREDEFINIDOS, ErrorPerfil
from .programas import ALCANCE_ACTIVO, ALCANCE_VENTANA, alcance_de_monitor, clave_de_alcance
from .widgets import (
    ACENTO, AVISO, PELIGRO, TEXTO_SUAVE, BORDE_BOTON, BORDE_VENTANA, CABECERA, CAMPO, FONDO_VENTANA, LINEA, PISTA, TEXTO, Boton, CampoRedondo, Casilla, ItemLateral, Selector, Tarjeta,
    fuente, nueva_posicion, px, rect_redondeado,
)

ACEPTAR = "__aceptar__"  # valor de un botón que devuelve el texto escrito


class Dialogo(tk.Toplevel):
    """Mensaje con botones y, si ``campo`` no es ``None``, una línea de texto con ese valor inicial.

    ``botones``: lista de ``(texto, valor, estilo)``. ``resultado`` es el valor del botón pulsado
    (``ACEPTAR`` devuelve el texto escrito) o ``cancelar`` si se cierra con la ✕ o con Escape.
    """

    ANCHO_TEXTO = 340

    def __init__(self, raiz: tk.Misc, titulo: str, mensaje: str, botones: list[tuple[str, object, str]], campo: str | None = None, cancelar: object = None):
        super().__init__(raiz)
        self.withdraw()
        self.resultado = cancelar
        self._cancelar = cancelar
        self._entrada: tk.Entry | None = None
        self._arrastre: tuple[int, int, int, int] | None = None
        self.overrideredirect(True)
        self.configure(bg=BORDE_VENTANA)
        try:  # sobre el panel, pero no sobre todas las aplicaciones (el panel ya no es «siempre encima»)
            self.transient(raiz)
        except tk.TclError:
            pass
        marco = tk.Frame(self, bg=FONDO_VENTANA)
        marco.pack(fill="both", expand=True, padx=1, pady=1)
        cab = tk.Frame(marco, bg=CABECERA, height=px(36))
        cab.pack(fill="x")
        cab.pack_propagate(False)
        lbl = tk.Label(cab, text=titulo, bg=CABECERA, fg=TEXTO, font=fuente(13, True))
        lbl.pack(side="left", padx=(px(14), 0))
        Boton(cab, "✕", lambda: self._cerrar(self._cancelar), estilo="limpio", alto=28, ancho=28, relleno=0, tam=15).pack(side="right", padx=(0, px(4)))
        for w in (cab, lbl):
            w.bind("<ButtonPress-1>", self._arrastre_inicio)
            w.bind("<B1-Motion>", self._arrastre_mover)
        tk.Frame(marco, bg=LINEA, height=1).pack(fill="x")
        cuerpo = tk.Frame(marco, bg=FONDO_VENTANA, padx=px(16), pady=px(16))
        cuerpo.pack(fill="both", expand=True)
        self._cuerpo = cuerpo
        tk.Label(
            cuerpo, text=mensaje, bg=FONDO_VENTANA, fg=TEXTO, font=fuente(13), anchor="w", justify="left", wraplength=px(self.ANCHO_TEXTO),
        ).pack(fill="x")
        if campo is not None:
            self._crear_campo(cuerpo, campo)
        fila = tk.Frame(cuerpo, bg=FONDO_VENTANA)
        fila.pack(fill="x", pady=(px(16), 0))
        self._fila = fila
        self.botones: list[Boton] = []
        for texto, valor, estilo in reversed(botones):
            b = Boton(fila, texto, lambda v=valor: self._cerrar(v), estilo=estilo, minimo=76)
            b.pack(side="right", padx=(px(8), 0))
            self.botones.insert(0, b)
        self._por_defecto = next((v for _, v, e in botones if e == "activo"), None)
        self.bind("<Escape>", lambda e: self._cerrar(self._cancelar))
        self.bind("<Return>", lambda e: self._cerrar(self._por_defecto) if self._por_defecto is not None else None)

    def _crear_campo(self, padre: tk.Misc, inicial: str) -> None:
        ancho, alto = px(self.ANCHO_TEXTO), px(32)
        c = tk.Canvas(padre, width=ancho, height=alto, bg=FONDO_VENTANA, highlightthickness=0)
        c.pack(pady=(px(12), 0))
        rect_redondeado(c, 0.5, 0.5, ancho - 0.5, alto - 0.5, px(7), fill=CAMPO, outline=BORDE_BOTON, tags="borde")
        self._var = tk.StringVar(master=self, value=inicial)
        self._entrada = tk.Entry(c, textvariable=self._var, bg=CAMPO, fg=TEXTO, insertbackground=TEXTO, relief="flat", bd=0, highlightthickness=0, font=fuente(13))
        c.create_window(px(8), alto / 2, window=self._entrada, anchor="w", width=ancho - px(16), height=px(20))
        self._entrada.bind("<FocusIn>", lambda e: self._borde(c, True))
        self._entrada.bind("<FocusOut>", lambda e: self._borde(c, False))
        self._entrada.bind("<Button-1>", lambda e: self._entrada.focus_force(), add="+")

    @staticmethod
    def _borde(c: tk.Canvas, enfocado: bool) -> None:
        c.delete("borde")
        ancho, alto = int(c.cget("width")), int(c.cget("height"))
        rect_redondeado(c, 0.5, 0.5, ancho - 0.5, alto - 0.5, px(7), fill=CAMPO, outline=ACENTO if enfocado else BORDE_BOTON, tags="borde")
        c.tag_lower("borde")

    # -- resultado ------------------------------------------------------------------------------------------
    def _cerrar(self, valor: object) -> None:
        if valor == ACEPTAR and self._entrada is not None:
            valor = self._var.get()
        self.resultado = valor
        self.grab_release()
        self.destroy()

    # -- arrastrar ------------------------------------------------------------------------------------------
    def _arrastre_inicio(self, e) -> None:
        self._arrastre = (e.x_root, e.y_root, self.winfo_x(), self.winfo_y())

    def _arrastre_mover(self, e) -> None:
        if self._arrastre is None:
            return
        rx, ry, vx, vy = self._arrastre
        x, y = nueva_posicion((vx, vy), (rx, ry), (e.x_root, e.y_root))
        self.geometry(f"+{x}+{y}")

    # -- mostrar --------------------------------------------------------------------------------------------
    def mostrar(self, sobre: tk.Misc) -> None:
        """Lo centra sobre ``sobre`` (sin salirse de la pantalla), lo muestra y le da el foco."""
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = sobre.winfo_rootx() + (sobre.winfo_width() - w) // 2
        y = sobre.winfo_rooty() + (sobre.winfo_height() - h) // 3
        x, y = sistema.limitar_al_area(x, y, w, h, sistema.area_de_trabajo())
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        sistema.redondear_ventana(self, BORDE_VENTANA)
        # Delante de todo una vez: si el panel acaba de mostrarse (``traer_al_frente`` lo deja «siempre encima» 150 ms), un
        # diálogo normal queda detrás, con el panel bloqueado por su ``grab`` y sin que se vea (I-15).
        if not sistema.traer_al_frente(self):
            self.lift()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_force()
        if self._entrada is not None:
            self._entrada.focus_force()
            self._entrada.select_range(0, "end")


def ejecutar(raiz: tk.Misc, dialogo: Dialogo) -> object:
    dialogo.mostrar(raiz)
    dialogo.wait_window()
    return dialogo.resultado


# --- Los tres diálogos que usa el panel -------------------------------------------------------------------------
def preguntar_texto(raiz: tk.Misc, titulo: str, mensaje: str, inicial: str) -> str | None:
    d = Dialogo(raiz, titulo, mensaje, [("Aceptar", ACEPTAR, "activo"), ("Cancelar", None, "normal")], campo=inicial)
    return ejecutar(raiz, d)  # type: ignore[return-value]


def confirmar(raiz: tk.Misc, titulo: str, mensaje: str) -> bool:
    d = Dialogo(raiz, titulo, mensaje, [("Sí", True, "activo"), ("No", False, "normal")], cancelar=False)
    return bool(ejecutar(raiz, d))


def preguntar_guardar(raiz: tk.Misc) -> bool | None:
    """``True`` guardar, ``False`` descartar, ``None`` volver."""
    d = Dialogo(
        raiz, "Cambios sin guardar", "Hay perfiles con cambios sin guardar.",
        [("Guardar", True, "activo"), ("Descartar", False, "normal"), ("Cancelar", None, "normal")], cancelar=None,
    )
    return ejecutar(raiz, d)  # type: ignore[return-value]


# --- Programas asociados a perfiles ----------------------------------------------------------------------------
ETIQUETA_VENTANA = "El monitor donde esté el programa"
ETIQUETA_MONITOR = "Un monitor concreto"
ETIQUETA_ACTIVO = "El perfil activo (todos los monitores que lo siguen)"
ETIQUETAS_ALCANCE = (ETIQUETA_VENTANA, ETIQUETA_MONITOR, ETIQUETA_ACTIVO)


class DialogoProgramas(Dialogo):
    """Programas (.exe) y el perfil que se activa solo cuando están abiertos, y en qué monitores.

    Al elegir una fila de la lista, sus datos pasan al formulario y se pueden cambiar con «Guardar cambios»
    (perfil, alcance e incluso el nombre del programa) sin borrar y volver a crear.
    """

    _COLOR_ERROR = "#e06a5a"

    def __init__(self, raiz: tk.Misc, estado: Estado, procesos_abiertos: Callable[[], list[str]], al_cambiar: Callable[[], None]):
        super().__init__(
            raiz, "Programas y perfiles",
            "Cuando uno de estos programas esté abierto se activa su perfil; al cerrarlo vuelve el de antes.",
            [("Cerrar", None, "activo")],
        )
        self.estado, self._procesos, self._al_cambiar = estado, procesos_abiertos, al_cambiar
        self._monitores = {self._etiqueta_monitor(m): m.clave for m in estado.monitores}
        marco = tk.Frame(self._cuerpo, bg=FONDO_VENTANA)
        marco.pack(before=self._fila, fill="x", pady=(px(12), 0))
        caja = Tarjeta(marco, CAMPO, BORDE_BOTON, radio=7, padx=4, pady=4)
        caja.pack(fill="x")
        self.lista = tk.Listbox(
            caja, height=6, width=52, bg=CAMPO, fg=TEXTO, selectbackground=PISTA, selectforeground=TEXTO, relief="flat", bd=0,
            highlightthickness=0, activestyle="none", exportselection=False, font=fuente(12),
        )
        self.lista.pack(fill="x")
        self.lista.bind("<<ListboxSelect>>", lambda e: self._cargar_seleccion())
        Boton(marco, "Quitar el seleccionado", self._quitar, minimo=76).pack(anchor="e", pady=(px(6), 0))
        self.lbl_forma = tk.Label(marco, text="Añadir un programa", bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12, True), anchor="w")
        self.lbl_forma.pack(fill="x", pady=(px(10), 0))
        self.var_exe = tk.StringVar(master=self)
        self.campo_exe = CampoRedondo(marco, self.var_exe, tam=12)
        self.campo_exe.pack(fill="x", pady=(px(4), 0))
        self.entrada = self.campo_exe.entrada
        tk.Label(marco, text="Escribe su nombre (juego.exe) o elígelo entre los abiertos:", bg=FONDO_VENTANA, fg=TEXTO, font=fuente(11), anchor="w").pack(fill="x", pady=(px(4), 0))
        self.var_abiertos = tk.StringVar(master=self)
        self.combo_abiertos = Selector(marco, self.var_abiertos, self._abiertos(), tam=12, comando=lambda: self.var_exe.set(self.var_abiertos.get()))
        self.combo_abiertos.pack(fill="x", pady=(px(2), 0))
        fila = tk.Frame(marco, bg=FONDO_VENTANA)
        fila.pack(fill="x", pady=(px(8), 0))
        tk.Label(fila, text="Perfil", bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12), width=8, anchor="w").pack(side="left")
        self.var_perfil = tk.StringVar(master=self, value=estado.activo)
        self.combo_perfil = Selector(fila, self.var_perfil, estado.nombres(), tam=12)
        self.combo_perfil.pack(side="left", fill="x", expand=True)
        fila2 = tk.Frame(marco, bg=FONDO_VENTANA)
        fila2.pack(fill="x", pady=(px(6), 0))
        tk.Label(fila2, text="Aplicar a", bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12), width=8, anchor="w").pack(side="left")
        self.var_alcance = tk.StringVar(master=self, value=ETIQUETA_VENTANA)
        self.combo_alcance = Selector(fila2, self.var_alcance, list(ETIQUETAS_ALCANCE), tam=12, comando=self._alcance_cambiado)
        self.combo_alcance.pack(side="left", fill="x", expand=True)
        self.var_monitor = tk.StringVar(master=self, value=next(iter(self._monitores), ""))
        self.combo_monitor = Selector(marco, self.var_monitor, list(self._monitores), estado="disabled", tam=12)
        self.combo_monitor.pack(fill="x", pady=(px(4), 0))
        botones = tk.Frame(marco, bg=FONDO_VENTANA)
        botones.pack(fill="x", pady=(px(10), 0))
        self.btn_guardar = Boton(botones, "Guardar cambios", self._guardar_cambios, minimo=76)
        self.btn_guardar.pack(side="right", padx=(px(8), 0))
        Boton(botones, "Añadir", self._anadir, estilo="activo", minimo=76).pack(side="right")
        self.lbl_error = tk.Label(marco, text="", bg=FONDO_VENTANA, fg=self._COLOR_ERROR, font=fuente(11), anchor="w", justify="left", wraplength=px(self.ANCHO_TEXTO))
        self.lbl_error.pack(fill="x", pady=(px(6), 0))
        self._editando: str | None = None  # el programa de la fila elegida
        self._refrescar_lista()

    # -- datos ---------------------------------------------------------------------------------------------
    def _etiqueta_monitor(self, m) -> str:
        return self.estado.nombre_visible(m.clave) + (" · principal" if m.principal else "")

    def _abiertos(self) -> list[str]:
        try:
            return list(self._procesos())
        except OSError:
            return []

    def _texto_alcance(self, alcance: str) -> str:
        if alcance == ALCANCE_VENTANA:
            return "monitor donde esté"
        clave = clave_de_alcance(alcance)
        if clave is not None:
            return next((et for et, c in self._monitores.items() if c == clave), "monitor no conectado")
        return "perfil activo"

    def filas(self) -> list[str]:
        return [f"{a.exe}  →  {a.perfil}  ·  {self._texto_alcance(a.alcance)}" for a in self.estado.programas]

    def alcance_elegido(self) -> str:
        """El alcance que dice el formulario («activo», «ventana» o «monitor:<clave>»)."""
        et = self.var_alcance.get()
        if et == ETIQUETA_ACTIVO:
            return ALCANCE_ACTIVO
        if et == ETIQUETA_MONITOR:
            clave = self._monitores.get(self.var_monitor.get())
            if clave is None:
                raise ErrorPerfil("elige el monitor.")
            return alcance_de_monitor(clave)
        return ALCANCE_VENTANA

    def _alcance_cambiado(self) -> None:
        self.combo_monitor.configure(state="readonly" if self.var_alcance.get() == ETIQUETA_MONITOR else "disabled")

    def _refrescar_lista(self) -> None:
        self.lista.delete(0, "end")
        for texto in self.filas():
            self.lista.insert("end", texto)
        self.btn_guardar.configure(state="normal" if self._editando else "disabled")

    # -- acciones ------------------------------------------------------------------------------------------
    def _cargar_seleccion(self) -> None:
        """Pasa la fila elegida al formulario, para cambiarla sin borrarla."""
        seleccion = self.lista.curselection()
        if not seleccion or seleccion[0] >= len(self.estado.programas):
            return
        a = self.estado.programas[seleccion[0]]
        self._editando = a.exe
        self.var_exe.set(a.exe)
        self.var_perfil.set(a.perfil)
        clave = clave_de_alcance(a.alcance)
        if clave is not None:
            self.var_alcance.set(ETIQUETA_MONITOR)
            etiqueta = next((et for et, c in self._monitores.items() if c == clave), None)
            if etiqueta:
                self.var_monitor.set(etiqueta)
        else:
            self.var_alcance.set(ETIQUETA_VENTANA if a.alcance == ALCANCE_VENTANA else ETIQUETA_ACTIVO)
        self._alcance_cambiado()
        self.lbl_forma.configure(text=f"Cambiar «{a.exe}»")
        self.lbl_error.configure(text="")

    def _terminar(self) -> None:
        self.lbl_error.configure(text="")
        self._editando = None
        self.lbl_forma.configure(text="Añadir un programa")
        self.var_exe.set("")
        self.lista.selection_clear(0, "end")
        self._refrescar_lista()
        self._al_cambiar()

    def _error(self, e: Exception) -> None:
        self.lbl_error.configure(text=str(e)[:1].upper() + str(e)[1:])

    def _anadir(self) -> None:
        try:
            self.estado.asociar_programa(self.var_exe.get(), self.var_perfil.get(), self.alcance_elegido())
        except ErrorPerfil as e:
            return self._error(e)
        self._terminar()

    def _guardar_cambios(self) -> None:
        if self._editando is None:
            return self._error(ErrorPerfil("elige primero un programa de la lista."))
        try:
            self.estado.modificar_programa(self._editando, self.var_exe.get(), self.var_perfil.get(), self.alcance_elegido())
        except ErrorPerfil as e:
            return self._error(e)
        self._terminar()

    def _quitar(self) -> None:
        seleccion = self.lista.curselection()
        if not seleccion:
            return self._error(ErrorPerfil("elige primero un programa de la lista."))
        self.estado.quitar_programa(self.estado.programas[seleccion[0]].exe)
        self._terminar()


def programas(raiz: tk.Misc, estado: Estado, procesos_abiertos: Callable[[], list[str]], al_cambiar: Callable[[], None]) -> None:
    ejecutar(raiz, DialogoProgramas(raiz, estado, procesos_abiertos, al_cambiar))


# --- Atajos de teclado ----------------------------------------------------------------------------------------------
_TECLAS_MODIFICADORAS = frozenset({16, 17, 18, 20, 91, 92, 160, 161, 162, 163, 164, 165})  # Mayús, Ctrl, Alt, Bloq Mayús, Win…


class DialogoAtajos(Dialogo):
    """Lista de atajos de las acciones y de los perfiles: cambiar grabando la combinación, quitar y restaurar.

    Mientras se graba, los atajos globales se **pausan** (si no, grabar uno que la app ya tiene activaría su acción) y se
    reanudan siempre al terminar, aunque falle o se cancele. Antes de asignar se comprueba que no esté repetida y que
    Windows la deje registrar (otra aplicación podría tenerla).
    """

    def __init__(self, raiz: tk.Misc, estado: Estado, gestor, al_cambiar: Callable[[], None], resultados: Callable[[], dict] | None = None):
        super().__init__(
            raiz, "Atajos de teclado",
            "Funcionan siempre, también con otra ventana (o un juego) delante. Recomendado: Ctrl, Alt y Mayús (la tecla Windows puede abrir el menú Inicio).",
            [("Cerrar", None, "activo")],
        )
        self.estado, self._gestor, self._al_cambiar = estado, gestor, al_cambiar
        self._resultados = resultados or (lambda: {})
        self.confirmar: Callable[[str, str], bool] = lambda t, m: confirmar(self, t, m)
        self.leer_modificadores: Callable[[], frozenset[str]] = teclado.leer_modificadores
        self._grabando: tuple[str, str] | None = None
        self.filas_ui: dict[tuple[str, str], dict] = {}
        self._estados: dict[tuple[str, str], str] = {}  # texto de estado por fila (errores y avisos de la última acción)
        marco = tk.Frame(self._cuerpo, bg=FONDO_VENTANA)
        marco.pack(before=self._fila, fill="x", pady=(px(10), 0))
        self._marco_filas = marco
        self._construir_filas()
        fila = tk.Frame(marco, bg=FONDO_VENTANA)
        fila.pack(fill="x", pady=(px(10), 0))
        tk.Label(fila, text="Aviso al usar un atajo", bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12), anchor="w").pack(side="left")
        self.var_aviso = tk.StringVar(master=self, value=ETIQUETAS_AVISO[estado.atajos.aviso])
        self.combo_aviso = Selector(fila, self.var_aviso, list(ETIQUETAS_AVISO.values()), tam=12, comando=self._aviso_cambiado)
        self.combo_aviso.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        self.lbl_mensaje = tk.Label(marco, text="", bg=FONDO_VENTANA, fg=AVISO, font=fuente(11), anchor="w", justify="left", wraplength=px(self.ANCHO_TEXTO + 160))
        self.lbl_mensaje.pack(fill="x", pady=(px(8), 0))
        Boton(marco, "Restaurar valores por defecto", self._restaurar, minimo=76).pack(anchor="w", pady=(px(6), 0))
        self.bind("<KeyPress>", self._tecla)
        self.bind("<Escape>", self._escape)
        self.bind("<Return>", lambda e: "break" if self._grabando else self._cerrar(None))
        self.refrescar()

    # -- construcción -----------------------------------------------------------------------------------------------------
    def _construir_filas(self) -> None:
        def titulo(texto: str) -> None:
            tk.Label(self._marco_filas, text=texto, bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12, True), anchor="w").pack(fill="x", pady=(px(8), px(2)))

        titulo("Acciones")
        for accion in ACCIONES_ATAJOS:
            if accion == "apagado_multiple" and not self.estado.apagado_multiple:
                continue  # solo aparece si se activó en Ajustes → Avanzado
            self._fila_de((ACCION_ATAJO, accion), ETIQUETAS_ATAJOS[accion], quitable=accion != "emergencia")
        titulo("Perfiles (ir directamente a uno)")
        for nombre in self.estado.nombres():
            self._fila_de((PERFIL_ATAJO, nombre), nombre, quitable=True)

    def _fila_de(self, clave: tuple[str, str], etiqueta: str, quitable: bool) -> None:
        fila = tk.Frame(self._marco_filas, bg=FONDO_VENTANA)
        fila.pack(fill="x", pady=px(1))
        tk.Label(fila, text=etiqueta, bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12), anchor="w", width=29).pack(side="left")
        comb = tk.Label(fila, text="", bg=FONDO_VENTANA, fg=ACENTO, font=fuente(12, True), anchor="w", width=17)
        comb.pack(side="left")
        if quitable:
            btn_quitar = Boton(fila, "Quitar", lambda c=clave: self.quitar(c), minimo=54)
            btn_quitar.pack(side="right", padx=(px(6), 0))
        else:
            btn_quitar = None
        btn_cambiar = Boton(fila, "Cambiar", lambda c=clave: self.grabar(c), minimo=64)
        btn_cambiar.pack(side="right")
        estado = tk.Label(fila, text="", bg=FONDO_VENTANA, fg=AVISO, font=fuente(11), anchor="e")
        estado.pack(side="right", padx=(0, px(8)))
        self.filas_ui[clave] = {"comb": comb, "estado": estado, "cambiar": btn_cambiar, "quitar": btn_quitar}

    # -- mostrar el estado -----------------------------------------------------------------------------------------------------
    def combinacion_de(self, clave: tuple[str, str]):
        a = self.estado.atajos
        return a.acciones.get(clave[1]) if clave[0] == ACCION_ATAJO else a.perfiles.get(clave[1])

    def refrescar(self) -> None:
        resultados = self._resultados()
        for clave, ui in self.filas_ui.items():
            comb = self.combinacion_de(clave)
            ui["comb"].configure(text=comb.mostrar() if comb else "sin atajo", fg=ACENTO if comb else TEXTO_SUAVE)
            if self._grabando == clave:
                if clave in self._estados:  # una tecla no admitida: se sigue grabando
                    texto, color_ = f"{self._estados[clave]} · prueba otra (Esc cancela)", PELIGRO
                else:
                    texto, color_ = "Pulsa la combinación… (Esc cancela)", ACENTO
            elif clave in self._estados:
                texto, color_ = self._estados[clave], PELIGRO
            elif comb is not None and clave in resultados and not resultados[clave].ok:
                texto, color_ = "● En uso por otra aplicación", AVISO
            else:
                texto, color_ = "", AVISO
            ui["estado"].configure(text=texto, fg=color_)

    def _mensaje(self, texto: str, color_: str = AVISO) -> None:
        self.lbl_mensaje.configure(text=texto, fg=color_)

    # -- grabar ----------------------------------------------------------------------------------------------------------------
    def grabar(self, clave: tuple[str, str]) -> None:
        """Empieza a grabar: se pausan los atajos y la próxima combinación pulsada se asigna a ``clave``."""
        if self._grabando is not None:
            self._cancelar_grabacion()
        self._estados.pop(clave, None)
        self._grabando = clave
        self._pausar()
        self._mensaje("")
        self.refrescar()
        self.focus_force()

    def _pausar(self) -> None:
        if self._gestor is not None:
            try:
                self._gestor.pausar()
            except teclado.ErrorTeclado:
                pass

    def _reanudar(self) -> None:
        if self._gestor is not None:
            try:
                self._gestor.reanudar()
            except teclado.ErrorTeclado:
                pass

    def _cancelar_grabacion(self) -> None:
        if self._grabando is not None:
            self._grabando = None
            self._reanudar()
            self.refrescar()

    def _escape(self, _e=None):
        if self._grabando is not None:
            self._cancelar_grabacion()
            return "break"
        self._cerrar(None)

    def _tecla(self, e):
        """Una tecla pulsada: si se está grabando y no es un modificador, es la combinación."""
        if self._grabando is None:
            return None
        if e.keycode in _TECLAS_MODIFICADORAS:
            return "break"
        clave = self._grabando
        tecla = tecla_de_vk(e.keycode)
        if tecla is None:
            self._estados[clave] = "Esa tecla no se admite"
            self.refrescar()
            return "break"
        self._terminar_grabacion(clave, combinacion_de(self.leer_modificadores(), tecla))
        return "break"

    def _terminar_grabacion(self, clave: tuple[str, str], comb) -> None:
        """Valida, comprueba duplicados y conflictos con Windows, asigna y reanuda los atajos (siempre)."""
        self._grabando = None
        self._estados.pop(clave, None)
        asignado = False
        try:
            comb.validar()
            otro = self.estado.atajos.uso(comb, excepto=clave)
            if otro is not None:
                raise ErrorAtajo(f"{comb.mostrar()} ya la usa «{otro}».")
            if self._gestor is not None:
                prueba = self._gestor.probar(comb)
                if not prueba.ok:
                    raise ErrorAtajo("En uso por otra aplicación" if prueba.en_uso else f"Windows no la deja registrar (código {prueba.codigo})")
            self.estado.asignar_atajo(clave, comb)
            asignado = True
        except (ErrorAtajo, teclado.ErrorTeclado) as err:
            self._estados[clave] = str(err)[:1].upper() + str(err)[1:]
        finally:
            self._reanudar()
        if asignado:
            letra = teclado.caracter_con_altgr(comb)
            self._mensaje(
                f"{comb.mostrar()} escribe «{letra}» con AltGr en tu teclado: no podrás escribirlo mientras sea un atajo." if letra else "", AVISO,
            )
            self._al_cambiar()
        self.refrescar()

    # -- quitar, restaurar y aviso ---------------------------------------------------------------------------------------------
    def quitar(self, clave: tuple[str, str]) -> None:
        if self._grabando is not None:
            self._cancelar_grabacion()
        self._estados.pop(clave, None)
        try:
            self.estado.asignar_atajo(clave, None)
        except ErrorAtajo as err:
            self._estados[clave] = str(err)[:1].upper() + str(err)[1:]
        else:
            self._al_cambiar()
        self.refrescar()

    def _restaurar(self) -> None:
        if not self.confirmar("Restaurar atajos", "¿Volver los atajos de las acciones a sus valores por defecto? Los atajos de perfil no se tocan."):
            return
        avisos = self.estado.restaurar_atajos()
        self._estados.clear()
        self._mensaje(" ".join(avisos), AVISO)
        self._al_cambiar()
        self.refrescar()

    def _aviso_cambiado(self) -> None:
        clave = next((k for k, v in ETIQUETAS_AVISO.items() if v == self.var_aviso.get()), "ninguno")
        self.estado.poner_aviso_atajos(clave)
        self._al_cambiar()

    def _cerrar(self, valor: object) -> None:
        if self._grabando is not None:
            self._grabando = None
            self._reanudar()
        super()._cerrar(valor)


def atajos(raiz: tk.Misc, estado: Estado, gestor, al_cambiar: Callable[[], None], resultados: Callable[[], dict] | None = None) -> None:
    ejecutar(raiz, DialogoAtajos(raiz, estado, gestor, al_cambiar, resultados))


# --- Ajustes por secciones (fase 7) ------------------------------------------------------------------------------
class DialogoAjustes(Dialogo):
    """Ventana de Ajustes con una barra lateral de secciones: **General** (Programas y Atajos), **Actualizaciones** y
    **Avanzado** (vacía por ahora: ahí irán las opciones extra).

    El tamaño es **fijo**: se mide la sección más grande y todas caben en él, así que cambiar de sección no mueve ni
    redimensiona la ventana (lección de I-13). Buscar una versión nueva es lo único que usa la red (``actualizaciones.py``):
    solo al pulsar el botón. La consulta va en un hilo y su resultado vuelve por una cola que este diálogo vacía cada 100 ms
    (el hilo no toca ningún widget); sigue aunque se cambie de sección.
    """

    ANCHO_NOTAS = 56  # caracteres
    SECCIONES = (("general", "General"), ("actualizaciones", "Actualizaciones"), ("avanzado", "Avanzado"))

    def __init__(
        self, raiz: tk.Misc, estado: Estado, al_cambiar: Callable[[], None], *, version: str,
        comprobar: Callable[[], object], ultimo: Callable[[], object] = lambda: None,
        al_resultado: Callable[[object], None] = lambda r: None,
        abrir_pagina: Callable[[str], bool] = actualizaciones.abrir_pagina, abrir_atajos: Callable[[], None] = lambda: None,
        abrir_programas: Callable[[], None] = lambda: None, seccion: str | None = "general",
        puede_actualizar: Callable[[object], str | None] = lambda r: "no está disponible en esta versión",
        preparar: Callable[[object, Callable[[int, int], None], Callable[[], bool]], object] = lambda r, progreso, cancelado: None,
        instalar: Callable[[object], bool] = lambda carpeta: False, carpeta_instalacion: str = "",
        inicio_activo: Callable[[], bool] = lambda: False,
        poner_inicio: Callable[[bool], str | None] = lambda activar: "no está disponible en esta versión",
    ):
        super().__init__(raiz, "Ajustes", "", [("Cerrar", None, "activo")])
        self._inicio_activo, self._poner_inicio = inicio_activo, poner_inicio
        self._cuerpo.winfo_children()[0].destroy()  # el mensaje de la base: aquí la versión va en la barra lateral
        self.estado, self._al_cambiar, self._version = estado, al_cambiar, version
        self._comprobar, self._al_resultado = comprobar, al_resultado
        self._abrir_pagina, self._abrir_atajos, self._abrir_programas = abrir_pagina, abrir_atajos, abrir_programas
        self._puede_actualizar, self._preparar, self._instalar, self._carpeta = puede_actualizar, preparar, instalar, carpeta_instalacion
        self.confirmar: Callable[[str, str], bool] = lambda t, m: confirmar(self, t, m)  # las pruebas lo sustituyen
        self._resultados: queue.Queue = queue.Queue()
        self._buscando = False
        self._sondeo: str | None = None
        self._url_descarga = ""
        self._resultado_actual = None  # el último ``Resultado`` mostrado
        self._actualizando = False  # descargando una versión nueva
        self._cancelar_act = threading.Event()
        self._cola_act: queue.Queue = queue.Queue()
        self._sondeo_act: str | None = None
        self.seccion_actual = ""
        self.secciones: dict[str, tk.Frame] = {}
        self.items_lateral: dict[str, ItemLateral] = {}

        cuerpo = tk.Frame(self._cuerpo, bg=FONDO_VENTANA)
        cuerpo.pack(before=self._fila, fill="both", expand=True)
        lateral = tk.Frame(cuerpo, bg=FONDO_VENTANA)
        lateral.pack(side="left", fill="y")
        for nombre, texto in self.SECCIONES:
            item = ItemLateral(lateral, texto, lambda n=nombre: self.mostrar_seccion(n))
            item.pack(anchor="w", pady=(0, px(2)))
            self.items_lateral[nombre] = item
        self.lbl_version = tk.Label(lateral, text=f"Vislumbra {version}", bg=FONDO_VENTANA, fg=TEXTO_SUAVE, font=fuente(11), anchor="w")
        self.lbl_version.pack(side="bottom", anchor="w", padx=(px(16), 0))
        tk.Frame(cuerpo, bg=LINEA, width=1).pack(side="left", fill="y", padx=(px(12), px(16)))
        self._contenedor = tk.Frame(cuerpo, bg=FONDO_VENTANA)
        self._contenedor.pack(side="left", fill="both", expand=True)
        self.secciones["general"] = self._seccion_general()
        self.secciones["actualizaciones"] = self._seccion_actualizaciones()
        self.secciones["avanzado"] = self._seccion_avanzado()
        self.update_idletasks()  # el tamaño fijo es el de la sección más grande: así cambiar de sección no redimensiona nada
        self._contenedor.configure(
            width=max(f.winfo_reqwidth() for f in self.secciones.values()), height=max(f.winfo_reqheight() for f in self.secciones.values()),
        )
        self._contenedor.pack_propagate(False)
        self.mostrar_seccion(seccion if seccion in self.secciones else "general")

        previo = ultimo()
        if previo is not None:
            self._mostrar(previo)
        else:
            self._estado("Aún no se ha buscado. Pulsa «Buscar actualizaciones».", TEXTO_SUAVE)
            self._notas_texto("Las novedades de cada versión aparecen al buscar actualizaciones.")

    # -- secciones -------------------------------------------------------------------------------------------------
    def _marco(self) -> tk.Frame:
        return tk.Frame(self._contenedor, bg=FONDO_VENTANA)

    @staticmethod
    def _titulo(padre: tk.Misc, texto: str, arriba: int = 0) -> None:
        tk.Label(padre, text=texto, bg=FONDO_VENTANA, fg=TEXTO, font=fuente(14, True), anchor="w").pack(fill="x", pady=(px(arriba), px(8)))

    @staticmethod
    def _subtitulo(padre: tk.Misc, texto: str, arriba: int = 12) -> None:
        tk.Label(padre, text=texto, bg=FONDO_VENTANA, fg=TEXTO, font=fuente(12, True), anchor="w").pack(fill="x", pady=(px(arriba), px(2)))

    @staticmethod
    def _descripcion(padre: tk.Misc, texto: str, ancho: int) -> None:
        tk.Label(padre, text=texto, bg=FONDO_VENTANA, fg=TEXTO_SUAVE, font=fuente(11), anchor="w", justify="left", wraplength=ancho).pack(fill="x", pady=(0, px(6)))

    def _seccion_general(self) -> tk.Frame:
        m = self._marco()
        ancho = px(360)
        self._titulo(m, "General")
        self._subtitulo(m, "Programas", 0)
        self._descripcion(m, "Asocia un programa o un juego a un perfil: se activa solo mientras esté abierto y al cerrarlo vuelve el de antes.", ancho)
        self.btn_programas = Boton(m, "Programas…", lambda: self._sub_dialogo(self._abrir_programas), minimo=76)
        self.btn_programas.pack(anchor="w")
        self._subtitulo(m, "Atajos de teclado")
        self._descripcion(m, "Combinaciones para cambiar de perfil, comparar con la pantalla original o soltarla en una emergencia.", ancho)
        self.btn_atajos = Boton(m, "Atajos de teclado…", lambda: self._sub_dialogo(self._abrir_atajos), minimo=76)
        self.btn_atajos.pack(anchor="w")
        self._subtitulo(m, "Menú Inicio")
        self._descripcion(
            m, "Crea un acceso directo en el menú Inicio: pulsa la tecla Windows, escribe «Vislumbra» y Enter. Para dejarla fija en el panel "
               "de Inicio, clic derecho en su entrada y «Anclar a Inicio».", ancho,
        )
        self.var_inicio = tk.BooleanVar(master=self, value=bool(self._inicio_activo()))
        self.chk_inicio = Casilla(m, "Mostrar Vislumbra en el menú Inicio", self.var_inicio, self._inicio_cambiado)
        self.chk_inicio.pack(anchor="w")
        self.lbl_inicio = tk.Label(m, text="", bg=FONDO_VENTANA, fg=PELIGRO, font=fuente(11), anchor="w", justify="left", wraplength=ancho)
        self.lbl_inicio.pack(fill="x")
        self._subtitulo(m, "Tamaño de la interfaz")
        self._descripcion(
            m, "Multiplica la escala de Windows (100 % es tal como la da Windows) y nunca pasa del alto de la pantalla. "
               "También puedes arrastrar la esquina inferior derecha del panel. Se aplica al cerrar Ajustes.", ancho,
        )
        self.var_tamano = tk.StringVar(master=self, value=f"{self.estado.tamano_interfaz} %")
        self.combo_tamano = Selector(m, self.var_tamano, [f"{n} %" for n in TAMANOS_PREDEFINIDOS], tam=12, comando=self._tamano_cambiado)
        self.combo_tamano.pack(anchor="w")
        return m

    def _seccion_avanzado(self) -> tk.Frame:
        m = self._marco()
        self._titulo(m, "Avanzado")
        self.var_multiple = tk.BooleanVar(master=self, value=self.estado.apagado_multiple)
        self.chk_multiple = Casilla(m, "Activar atajo de apagado múltiple", self.var_multiple, self._multiple_cambiado)
        self.chk_multiple.pack(anchor="w")
        self.lbl_multiple = tk.Label(
            m, bg=FONDO_VENTANA, fg=TEXTO_SUAVE, font=fuente(11), anchor="w", justify="left", wraplength=px(360),
            text="Con el atajo se apagan todas las pantallas menos la principal, tras una cuenta atrás de 5 segundos que puedes "
                 "cancelar pulsándolo otra vez. Si ya están apagadas, el atajo las vuelve a encender al instante. La pantalla "
                 "principal siempre queda encendida. Al activarlo aparece en «Atajos de teclado…» para que elijas la combinación.",
        )
        self.lbl_multiple.pack(fill="x", pady=(0, px(6)))
        return m

    def _seccion_actualizaciones(self) -> tk.Frame:
        m = self._marco()
        self._titulo(m, "Actualizaciones")
        self.btn_buscar = Boton(m, "Buscar actualizaciones", self.buscar, estilo="activo", minimo=76)
        self.btn_buscar.pack(anchor="w")
        # El estado reserva 3 líneas y la fila de acciones una altura fija: así nada cambia de tamaño al buscar o descargar.
        self.lbl_estado = tk.Label(m, text="", bg=FONDO_VENTANA, fg=TEXTO_SUAVE, font=fuente(12), anchor="nw", justify="left", height=3)
        self.lbl_estado.pack(fill="x", pady=(px(8), 0))
        acciones = tk.Frame(m, bg=FONDO_VENTANA, height=px(36))
        acciones.pack_propagate(False)
        acciones.pack(fill="x")
        self.btn_actualizar = Boton(acciones, "Actualizar ahora", self.actualizar, estilo="activo", minimo=76)
        self.btn_descargar = Boton(acciones, "Ver en GitHub", self._descargar, minimo=76)  # abre la página de la release
        self.progreso = tk.Frame(acciones, bg=FONDO_VENTANA)
        self._barra = tk.Canvas(self.progreso, width=px(190), height=px(10), bg=FONDO_VENTANA, highlightthickness=0)
        self._barra.pack(side="left", pady=(px(14), 0))
        self.lbl_progreso = tk.Label(self.progreso, text="", bg=FONDO_VENTANA, fg=TEXTO_SUAVE, font=fuente(12), anchor="w", width=6)
        self.lbl_progreso.pack(side="left", padx=(px(10), 0), pady=(px(6), 0))
        self.var_al_abrir = tk.BooleanVar(master=self, value=self.estado.actualizaciones_al_abrir)
        self.chk_al_abrir = Casilla(m, "Buscar al abrir la app", self.var_al_abrir, self._al_abrir_cambiado)
        self.chk_al_abrir.pack(anchor="w", pady=(px(6), 0))
        info = tk.Label(
            m, text="Solo se conecta con GitHub para preguntar por versiones nuevas o descargar la que elijas; no envía datos tuyos.",
            bg=FONDO_VENTANA, fg=TEXTO_SUAVE, font=fuente(11), anchor="w", justify="left",
        )
        info.pack(fill="x")
        self._subtitulo(m, "Novedades")
        caja = tk.Frame(m, bg=BORDE_BOTON, padx=1, pady=1)
        caja.pack(fill="x")
        self.notas = tk.Text(
            caja, width=self.ANCHO_NOTAS, height=7, wrap="word", bg=CAMPO, fg=TEXTO, relief="flat", bd=0, highlightthickness=0,
            padx=px(10), pady=px(8), font=fuente(12), insertbackground=TEXTO, cursor="arrow", spacing1=px(1), spacing3=px(1),
        )
        self.notas.pack(fill="x")
        for etiqueta in (self.lbl_estado, info):  # el recuadro de novedades marca el ancho: los textos se parten antes de llegar a él
            etiqueta.configure(wraplength=self.notas.winfo_reqwidth() - px(12))
        self.notas.tag_configure("version", font=fuente(12, True), foreground=ACENTO, spacing1=px(6))
        self.notas.tag_configure("suave", foreground=TEXTO_SUAVE)
        return m

    def mostrar_seccion(self, nombre: str) -> None:
        if nombre not in self.secciones:
            return
        for n, marco in self.secciones.items():
            marco.pack_forget()
            self.items_lateral[n].elegir(n == nombre)
        self.secciones[nombre].pack(fill="both", expand=True, anchor="nw")
        self.seccion_actual = nombre

    # -- mostrar -------------------------------------------------------------------------------------------------
    def _estado(self, texto: str, color_: str) -> None:
        self.lbl_estado.configure(text=texto, fg=color_)

    def _notas_texto(self, texto: str) -> None:
        self.notas.configure(state="normal")
        self.notas.delete("1.0", "end")
        self.notas.insert("end", texto, "suave")
        self.notas.configure(state="disabled")

    def _poner_acciones(self, modo: str) -> None:
        """Qué hay en la fila de acciones: ``ambos`` (Actualizar ahora y Ver en GitHub), ``pagina`` (solo el enlace),
        ``progreso`` (Cancelar y la barra) o ``nada``."""
        for w in (self.btn_actualizar, self.btn_descargar, self.progreso):
            w.pack_forget()
        if modo == "ambos":
            self.btn_actualizar.pack(side="left")
            self.btn_descargar.pack(side="left", padx=(px(8), 0))
        elif modo == "pagina":
            self.btn_descargar.pack(side="left")
        elif modo == "progreso":
            self.btn_actualizar.pack(side="left")
            self.progreso.pack(side="left", padx=(px(12), 0))

    def _mostrar(self, r) -> None:
        """Pone en pantalla un ``actualizaciones.Resultado``."""
        self._resultado_actual = r
        nueva = r.estado == actualizaciones.NUEVA
        self.btn_buscar.configure(estilo="normal" if nueva else "activo")  # lo destacado es lo siguiente a hacer
        if nueva:
            motivo = self._puede_actualizar(r)
            cabecera = f"● Hay una versión nueva: {r.ultima} (tienes la {r.instalada})."
            self._url_descarga = r.url
            self.btn_actualizar.configure(text="Actualizar ahora", estilo="activo")
            if motivo is None:
                self._estado(cabecera, AVISO)
                self.btn_descargar.configure(text="Ver en GitHub", estilo="normal")
                self._poner_acciones("ambos")
            else:
                self._estado(f"{cabecera}\nNo se puede actualizar sola: {motivo}", AVISO)
                self.btn_descargar.configure(text=f"Descargar la versión {r.ultima}", estilo="activo")
                self._poner_acciones("pagina")
        else:
            self._estado(f"Estás al día ({r.instalada}).", ACENTO)
            self._url_descarga = ""
            self._poner_acciones("nada")
        self.notas.configure(state="normal")
        self.notas.delete("1.0", "end")
        for n in r.novedades:
            self.notas.insert("end", f"{n.version}" + (f" · {n.fecha}" if n.fecha else "") + "\n", "version")
            self.notas.insert("end", (n.notas or "Sin notas.") + "\n")
        self.notas.configure(state="disabled")
        self.notas.yview_moveto(0)

    # -- buscar --------------------------------------------------------------------------------------------------
    def buscar(self) -> None:
        if self._buscando or self._actualizando:
            return
        self._buscando = True
        self.btn_buscar.configure(state="disabled", text="Buscando…")
        self._estado("Buscando en GitHub…", TEXTO_SUAVE)
        threading.Thread(target=self._consultar, name="vislumbra-actualizaciones", daemon=True).start()
        self._sondeo = self.after(100, self._recoger)

    def _consultar(self) -> None:
        """Hilo aparte: no toca ningún widget, solo deja el resultado (o el error) en la cola."""
        try:
            self._resultados.put(("ok", self._comprobar()))
        except actualizaciones.ErrorActualizacion as e:
            self._resultados.put(("error", str(e)))
        except Exception:  # noqa: BLE001 - cualquier fallo inesperado se dice sin romper la ventana
            self._resultados.put(("error", "No se pudo comprobar. Inténtalo de nuevo más tarde."))

    def _recoger(self) -> None:
        self._sondeo = None
        try:
            tipo, dato = self._resultados.get_nowait()
        except queue.Empty:
            self._sondeo = self.after(100, self._recoger)
            return
        self._buscando = False
        self.btn_buscar.configure(state="normal", text="Buscar actualizaciones")
        if tipo == "ok":
            self._mostrar(dato)
            self._al_resultado(dato)
        else:
            self._estado(dato if dato.startswith("No se pudo") else f"No se pudo comprobar: {dato}", PELIGRO)
            self._poner_acciones("nada")

    def _descargar(self) -> None:
        if self._url_descarga and not self._abrir_pagina(self._url_descarga):
            self._estado("No se pudo abrir el navegador. Ve a la página de Releases del proyecto en GitHub.", PELIGRO)

    # -- actualizar ahora (fase 8) -------------------------------------------------------------------------------------
    @staticmethod
    def _mb(n: float) -> str:
        return f"{n / 1_048_576:.1f}".replace(".", ",")

    def actualizar(self) -> None:
        """«Actualizar ahora»: confirma, descarga y verifica la versión nueva (en un hilo) y le pide a la app que se cierre
        y la instale. Mientras se descarga, el mismo botón hace de «Cancelar»."""
        if self._actualizando:
            self._cancelar_act.set()
            self._estado("Cancelando…", TEXTO_SUAVE)
            return
        r = self._resultado_actual
        if r is None or r.estado != actualizaciones.NUEVA or r.paquete is None or self._puede_actualizar(r) is not None:
            return
        if not self.confirmar(
            "Actualizar Vislumbra",
            f"Se descargará la versión {r.ultima} ({self._mb(r.paquete.tamano)} MB), se cerrará Vislumbra y se reemplazarán sus "
            f"archivos en:\n{self._carpeta}\nTus perfiles y ajustes se conservan. Vislumbra se abrirá de nuevo ya actualizada.\n\n¿Continuar?",
        ):
            return
        self._actualizando = True
        self._cancelar_act = threading.Event()
        self.btn_buscar.configure(state="disabled")
        self.btn_actualizar.configure(text="Cancelar", estilo="normal")
        self._poner_acciones("progreso")
        self._progreso(0, r.paquete.tamano)
        self._estado(f"Descargando la versión {r.ultima}…", TEXTO_SUAVE)
        threading.Thread(target=self._preparar_en_hilo, args=(r,), name="vislumbra-descarga", daemon=True).start()
        self._sondeo_act = self.after(100, self._recoger_actualizacion)

    def _preparar_en_hilo(self, r) -> None:
        """Hilo aparte: descarga y verifica; no toca ningún widget, solo deja mensajes en la cola."""
        try:
            carpeta = self._preparar(r, lambda hecho, total: self._cola_act.put(("progreso", hecho, total)), self._cancelar_act.is_set)
            self._cola_act.put(("listo", carpeta))
        except Cancelado:
            self._cola_act.put(("cancelado",))
        except ErrorPaquete as e:
            self._cola_act.put(("error", str(e)))
        except Exception:  # noqa: BLE001 - cualquier fallo inesperado se dice sin romper la ventana
            self._cola_act.put(("error", "No se pudo preparar la actualización. Inténtalo de nuevo más tarde."))

    def _progreso(self, hecho: int, total: int) -> None:
        fraccion = min(1.0, hecho / total) if total else 0.0
        c = self._barra
        c.delete("all")
        ancho, alto = int(c.cget("width")), int(c.cget("height"))
        rect_redondeado(c, 0, 0, ancho, alto, alto / 2, fill=LINEA, outline="")
        if fraccion > 0:
            rect_redondeado(c, 0, 0, max(alto, ancho * fraccion), alto, alto / 2, fill=ACENTO, outline="")
        self.lbl_progreso.configure(text=f"{round(fraccion * 100)} %")
        if self._resultado_actual is not None:
            self._estado(f"Descargando la versión {self._resultado_actual.ultima}… {self._mb(hecho)} de {self._mb(total)} MB", TEXTO_SUAVE)

    def _recoger_actualizacion(self) -> None:
        self._sondeo_act = None
        ultimo_progreso = None
        final = None
        try:
            while True:
                mensaje = self._cola_act.get_nowait()
                if mensaje[0] == "progreso":
                    ultimo_progreso = mensaje
                else:
                    final = mensaje
                    break
        except queue.Empty:
            pass
        if ultimo_progreso is not None:
            self._progreso(ultimo_progreso[1], ultimo_progreso[2])
        if final is None:
            self._sondeo_act = self.after(100, self._recoger_actualizacion)
            return
        if final[0] == "listo":
            self._estado("Lista. Vislumbra se cerrará y se abrirá de nuevo ya actualizada…", ACENTO)
            self.update_idletasks()
            if self._instalar(final[1]):
                self._cerrar(None)  # la app se cierra para reemplazar sus archivos
                return
            self._terminar_actualizacion("No se inició la actualización (cancelada o con un error). Puedes volver a intentarlo.", PELIGRO)
        elif final[0] == "cancelado":
            self._terminar_actualizacion("Actualización cancelada.", TEXTO_SUAVE)
        else:
            self._terminar_actualizacion(final[1], PELIGRO)

    def _terminar_actualizacion(self, texto: str, color_: str) -> None:
        """Vuelve la ventana a como estaba antes de empezar a descargar, con un mensaje."""
        self._actualizando = False
        self.btn_buscar.configure(state="normal")
        if self._resultado_actual is not None:
            self._mostrar(self._resultado_actual)
        self._estado(texto, color_)

    # -- casilla y otros diálogos ----------------------------------------------------------------------------------
    def _al_abrir_cambiado(self) -> None:
        self.estado.poner_actualizaciones_al_abrir(bool(self.var_al_abrir.get()))
        self._al_cambiar()

    def _multiple_cambiado(self) -> None:
        """Casilla del atajo de apagado múltiple: al guardarse, la app lo registra o lo libera en Windows."""
        self.estado.poner_apagado_multiple(bool(self.var_multiple.get()))
        self._al_cambiar()

    def _tamano_cambiado(self) -> None:
        """«Tamaño de la interfaz»: se guarda ya; el panel se reconstruye cuando se cierra Ajustes (``Panel.aplicar_tamano``)."""
        self.estado.poner_tamano_interfaz(int(self.var_tamano.get().split()[0]))
        self._al_cambiar()

    def _inicio_cambiado(self) -> None:
        """Casilla del menú Inicio: crea o borra el acceso directo. Si Windows no lo permite, se avisa y la casilla vuelve a su sitio."""
        quiere = bool(self.var_inicio.get())
        error = self._poner_inicio(quiere)
        if error:
            self.var_inicio.set(not quiere)
        self.lbl_inicio.configure(text=error or "")

    def _sub_dialogo(self, abrir: Callable[[], None]) -> None:
        """Abre otro diálogo (Programas o Atajos) encima; al cerrarse suelta la captura, así que se recupera aquí."""
        abrir()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_force()

    def _cerrar(self, valor: object) -> None:
        self._cancelar_act.set()  # una descarga en marcha se corta: no se instala nada de una ventana cerrada
        for atributo in ("_sondeo", "_sondeo_act"):
            id_ = getattr(self, atributo)
            if id_ is not None:
                try:
                    self.after_cancel(id_)
                except tk.TclError:
                    pass
                setattr(self, atributo, None)
        super()._cerrar(valor)


def ajustes(
    raiz: tk.Misc, estado: Estado, al_cambiar: Callable[[], None], *, version: str, comprobar: Callable[[], object],
    ultimo: Callable[[], object], al_resultado: Callable[[object], None], abrir_atajos: Callable[[], None],
    abrir_programas: Callable[[], None], seccion: str | None = "general",
    puede_actualizar: Callable[[object], str | None] = lambda r: "no está disponible en esta versión",
    preparar: Callable = lambda r, progreso, cancelado: None, instalar: Callable[[object], bool] = lambda carpeta: False,
    carpeta_instalacion: str = "", inicio_activo: Callable[[], bool] = lambda: False,
    poner_inicio: Callable[[bool], str | None] = lambda activar: "no está disponible en esta versión",
) -> None:
    ejecutar(raiz, DialogoAjustes(
        raiz, estado, al_cambiar, version=version, comprobar=comprobar, ultimo=ultimo, al_resultado=al_resultado,
        abrir_atajos=abrir_atajos, abrir_programas=abrir_programas, seccion=seccion, puede_actualizar=puede_actualizar,
        preparar=preparar, instalar=instalar, carpeta_instalacion=carpeta_instalacion,
        inicio_activo=inicio_activo, poner_inicio=poner_inicio,
    ))
