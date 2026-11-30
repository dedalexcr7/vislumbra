# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.dialogos``: se crean ocultos y se «pulsan» por código (no bloquean ni tocan la pantalla)."""

import tkinter as tk

import pytest

from vislumbra import dialogos
from vislumbra.dialogos import ACEPTAR, Dialogo


@pytest.fixture
def raiz(ventana):
    return ventana


def con_texto(raiz, inicial="Perfil 2"):
    return Dialogo(raiz, "Guardar como", "Nombre:", [("Aceptar", ACEPTAR, "activo"), ("Cancelar", None, "normal")], campo=inicial)


def test_aceptar_devuelve_el_texto_escrito(raiz):
    d = con_texto(raiz)
    d._var.set("Noche")
    d.botones[0].invocar()
    assert d.resultado == "Noche" and not d.winfo_exists()


def test_cancelar_escape_y_la_x_devuelven_el_valor_de_cancelar(raiz):
    for cerrar in (lambda d: d.botones[1].invocar(), lambda d: d.event_generate("<Escape>"), lambda d: d._cerrar(d._cancelar)):
        d = con_texto(raiz)
        d.deiconify() if False else None
        d.update()
        cerrar(d)
        raiz.update()
        assert d.resultado is None


def test_confirmar_y_guardar_tienen_tres_o_dos_botones(raiz):
    d = Dialogo(raiz, "Borrar", "¿Seguro?", [("Sí", True, "activo"), ("No", False, "normal")], cancelar=False)
    assert [b.cget("text") for b in d.botones] == ["Sí", "No"]
    d.botones[0].invocar()
    assert d.resultado is True
    d = Dialogo(raiz, "Borrar", "¿Seguro?", [("Sí", True, "activo"), ("No", False, "normal")], cancelar=False)
    d._cerrar(d._cancelar)
    assert d.resultado is False
    g = Dialogo(
        raiz, "Cambios", "x", [("Guardar", True, "activo"), ("Descartar", False, "normal"), ("Cancelar", None, "normal")], cancelar=None,
    )
    assert [b.cget("text") for b in g.botones] == ["Guardar", "Descartar", "Cancelar"]
    g.botones[1].invocar()
    assert g.resultado is False


def test_el_panel_usa_los_dialogos_oscuros_por_defecto():
    from vislumbra import panel

    assert panel.dialogos is dialogos


# --- Diálogo de programas asociados a perfiles ----------------------------------------------------------------------------------
def _estado_de_prueba():
    from vislumbra.color import Ajuste
    from vislumbra.estado import Estado
    from vislumbra.perfiles import Configuracion, Perfil

    c = Configuracion()
    c.guardar(Perfil("Oscuro", Ajuste.uniforme(0.0, 7.5, 1.7)))
    c.guardar(Perfil("Código", Ajuste.uniforme(-20.0, 0.0, 1.0, 6000.0)))

    class M:
        def __init__(self, n):
            self.numero, self.clave, self.principal = n, f"m-{n}", n == 1

    return Estado(c, [M(1), M(2)])


@pytest.fixture
def dialogo_programas(ventana):
    estado = _estado_de_prueba()
    cambios = []
    d = dialogos.DialogoProgramas(ventana, estado, lambda: ["chrome.exe", "juego.exe"], lambda: cambios.append(1))
    yield d, estado, cambios
    d.destroy()


def test_el_dialogo_de_programas_empieza_vacio_con_los_abiertos_y_los_perfiles(dialogo_programas):
    d, estado, _ = dialogo_programas
    assert d.filas() == [] and d.lista.size() == 0
    assert list(d.combo_abiertos.cget("values")) == ["chrome.exe", "juego.exe"]
    assert list(d.combo_perfil.cget("values")) == ["Normal", "Oscuro", "Código"] and d.var_perfil.get() == "Normal"


def test_anadir_un_programa_escribiendo_su_nombre_o_una_ruta(dialogo_programas):
    d, estado, cambios = dialogo_programas
    d.var_exe.set(r"C:\Juegos\Mi Juego\Juego.EXE")
    d.var_perfil.set("Código")
    d._anadir()
    assert d.filas() == ["juego.exe  →  Código  ·  monitor donde esté"] and d.lista.get(0) == d.filas()[0]
    assert [(a.exe, a.perfil) for a in estado.programas] == [("juego.exe", "Código")]
    assert d.var_exe.get() == "" and d.lbl_error.cget("text") == "" and cambios == [1]


def test_elegir_un_programa_abierto_rellena_el_campo(dialogo_programas):
    d, *_ = dialogo_programas
    d.combo_abiertos.elegir("juego.exe")  # lo que hace pulsar un valor de la lista
    assert d.var_exe.get() == "juego.exe"


@pytest.mark.parametrize("texto, error", [("", "nombre del programa"), ("juego.bat", ".exe"), ("a|b.exe", "no válidos")])
def test_anadir_con_un_nombre_no_valido_muestra_el_error_y_no_guarda(dialogo_programas, texto, error):
    d, estado, cambios = dialogo_programas
    d.var_exe.set(texto)
    d._anadir()
    assert error in d.lbl_error.cget("text") and estado.programas == [] and cambios == []


def test_quitar_el_seleccionado_y_sin_seleccion(dialogo_programas):
    d, estado, cambios = dialogo_programas
    estado.asociar_programa("a.exe", "Oscuro")
    estado.asociar_programa("b.exe", "Código")
    d._refrescar_lista()
    d._quitar()
    assert "Elige primero" in d.lbl_error.cget("text") and len(estado.programas) == 2 and cambios == []
    d.lista.selection_set(0)
    d._quitar()
    assert [a.exe for a in estado.programas] == ["b.exe"] and d.lista.size() == 1 and cambios == [1]


def test_si_no_se_pueden_listar_los_procesos_el_dialogo_sigue_funcionando(ventana):
    def falla():
        raise OSError("sin lista")

    d = dialogos.DialogoProgramas(ventana, _estado_de_prueba(), falla, lambda: None)
    try:
        assert list(d.combo_abiertos.cget("values")) == []
    finally:
        d.destroy()


# --- Alcance y edición en su sitio ------------------------------------------------------------------------------------------------
def test_el_alcance_por_defecto_es_el_monitor_donde_este_el_programa_y_se_guarda_asi(dialogo_programas):
    d, estado, _ = dialogo_programas
    assert d.var_alcance.get() == dialogos.ETIQUETA_VENTANA and str(d.combo_monitor.cget("state")) == "disabled"
    d.var_exe.set("juego.exe")
    d.var_perfil.set("Oscuro")
    d._anadir()
    assert [(a.exe, a.alcance) for a in estado.programas] == [("juego.exe", "ventana")]


def test_elegir_un_monitor_concreto_activa_su_selector_y_guarda_su_clave(dialogo_programas):
    d, estado, _ = dialogo_programas
    assert list(d.combo_monitor.cget("values")) == ["Monitor 1 · principal", "Monitor 2"]
    d.var_alcance.set(dialogos.ETIQUETA_MONITOR)
    d._alcance_cambiado()
    assert str(d.combo_monitor.cget("state")) == "readonly"
    d.var_monitor.set("Monitor 2")
    d.var_exe.set("juego.exe")
    d.var_perfil.set("Código")
    d._anadir()
    assert estado.programas[0].alcance == "monitor:m-2"
    assert d.filas() == ["juego.exe  →  Código  ·  Monitor 2"]


def test_el_alcance_perfil_activo(dialogo_programas):
    d, estado, _ = dialogo_programas
    d.var_alcance.set(dialogos.ETIQUETA_ACTIVO)
    d.var_exe.set("juego.exe")
    d._anadir()
    assert estado.programas[0].alcance == "activo" and d.filas()[0].endswith("perfil activo")


def test_elegir_una_fila_carga_el_formulario_y_guardar_cambios_la_modifica_sin_borrarla(dialogo_programas):
    d, estado, cambios = dialogo_programas
    estado.asociar_programa("a.exe", "Oscuro", "ventana")
    estado.asociar_programa("b.exe", "Código", "monitor:m-2")
    d._refrescar_lista()
    assert str(d.btn_guardar.cget("state")) == "disabled"  # nada elegido todavía
    d.lista.selection_set(1)
    d._cargar_seleccion()
    assert d.var_exe.get() == "b.exe" and d.var_perfil.get() == "Código"
    assert d.var_alcance.get() == dialogos.ETIQUETA_MONITOR and d.var_monitor.get() == "Monitor 2"
    assert "Cambiar" in d.lbl_forma.cget("text")
    d.var_perfil.set("Oscuro")
    d.var_alcance.set(dialogos.ETIQUETA_ACTIVO)
    d.var_exe.set("B2.exe")  # también se puede cambiar el nombre
    d._guardar_cambios()
    assert [(a.exe, a.perfil, a.alcance) for a in estado.programas] == [("a.exe", "Oscuro", "ventana"), ("b2.exe", "Oscuro", "activo")]
    assert d.lista.size() == 2 and d.var_exe.get() == "" and d.lbl_forma.cget("text") == "Añadir un programa" and cambios == [1]


def test_guardar_cambios_sin_elegir_nada_o_con_un_nombre_repetido_da_error(dialogo_programas):
    d, estado, cambios = dialogo_programas
    d._guardar_cambios()
    assert "Elige primero" in d.lbl_error.cget("text") and cambios == []
    estado.asociar_programa("a.exe", "Oscuro")
    estado.asociar_programa("b.exe", "Oscuro")
    d._refrescar_lista()
    d.lista.selection_set(1)
    d._cargar_seleccion()
    d.var_exe.set("a.exe")
    d._guardar_cambios()
    assert "ya está" in d.lbl_error.cget("text") and [a.exe for a in estado.programas] == ["a.exe", "b.exe"] and cambios == []


def test_un_programa_cuyo_monitor_ya_no_esta_conectado_se_muestra_asi(dialogo_programas):
    d, estado, _ = dialogo_programas
    estado.asociar_programa("a.exe", "Oscuro", "monitor:otro-que-no-esta")
    assert d.filas() == ["a.exe  →  Oscuro  ·  monitor no conectado"]


def test_la_pestana_de_un_monitor_con_programa_muestra_su_nombre():
    from vislumbra.estado import Estado

    est = _estado_de_prueba()
    est.asociar_programa("juego.exe", "Código", "monitor:m-2")
    est.aplicar_programas(["juego.exe"], {})
    assert [(p.numero, p.perfil, p.programa) for p in est.pestanas()] == [(1, "Normal", None), (2, "Código", "juego.exe")]


# --- Diálogo de atajos --------------------------------------------------------------------------------------------------------
from types import SimpleNamespace as _Ev  # noqa: E402

from vislumbra import atajos as _atajos  # noqa: E402
from vislumbra.teclado import Resultado  # noqa: E402


class GestorDeDialogo:
    """Gestor de atajos simulado: cuenta pausas y reanudaciones y decide qué combinaciones están «en uso»."""

    def __init__(self, ocupadas=()):
        self.pausas = self.reanudaciones = 0
        self.ocupadas = set(ocupadas)
        self.probadas = []

    def pausar(self, espera=2.0):
        self.pausas += 1

    def reanudar(self, espera=2.0):
        self.reanudaciones += 1
        return {}

    def probar(self, comb, espera=2.0):
        self.probadas.append(comb.texto())
        return Resultado(False, 1409) if comb.texto() in self.ocupadas else Resultado(True)


@pytest.fixture
def dialogo_atajos(ventana):
    estado = _estado_de_prueba()
    gestor, cambios = GestorDeDialogo(), []
    d = dialogos.DialogoAtajos(ventana, estado, gestor, lambda: cambios.append(1), lambda: {})
    d.confirmar = lambda t, m: True
    mods = []
    d.leer_modificadores = lambda: frozenset(mods)

    def pulsar(vk, *modificadores, keysym=""):
        mods[:] = modificadores
        return d._tecla(_Ev(keycode=vk, keysym=keysym))

    d.pulsar = pulsar
    yield d, estado, gestor, cambios
    d.destroy()


def test_el_dialogo_muestra_las_acciones_y_los_perfiles_con_sus_combinaciones(dialogo_atajos):
    d, estado, _, _ = dialogo_atajos
    assert [k for k in d.filas_ui if k[0] == "accion"] == [("accion", a) for a in _atajos.ACCIONES if a != "apagado_multiple"]  # solo si se activa en Avanzado
    assert [k[1] for k in d.filas_ui if k[0] == "perfil"] == ["Normal", "Oscuro", "Código"]
    assert d.filas_ui[("accion", "siguiente")]["comb"].cget("text") == "Ctrl+Alt+P"
    assert d.filas_ui[("accion", "anterior")]["comb"].cget("text") == "Ctrl+Alt+Mayús+P"
    assert d.filas_ui[("accion", "preciso")]["comb"].cget("text") == "sin atajo"
    assert d.filas_ui[("perfil", "Código")]["comb"].cget("text") == "sin atajo"
    assert d.filas_ui[("accion", "emergencia")]["quitar"] is None  # la emergencia no se puede quitar
    assert d.var_aviso.get() == "Ninguno"


def test_grabar_una_combinacion_pausa_los_atajos_asigna_y_los_reanuda(dialogo_atajos):
    d, estado, gestor, cambios = dialogo_atajos
    clave = ("accion", "preciso")
    d.grabar(clave)
    assert gestor.pausas == 1 and gestor.reanudaciones == 0
    assert "Pulsa la combinación" in d.filas_ui[clave]["estado"].cget("text")
    assert d.pulsar(0x4D, "Ctrl", "Alt") == "break"  # Ctrl+Alt+M
    assert estado.atajos.acciones["preciso"].texto() == "Ctrl+Alt+M" and d.filas_ui[clave]["comb"].cget("text") == "Ctrl+Alt+M"
    assert gestor.reanudaciones == 1 and gestor.probadas == ["Ctrl+Alt+M"] and cambios == [1]
    assert d.filas_ui[clave]["estado"].cget("text") == "" and d._grabando is None


def test_grabar_un_atajo_de_perfil_incluido_normal(dialogo_atajos):
    d, estado, _, _ = dialogo_atajos
    d.grabar(("perfil", "Normal"))
    d.pulsar(0x31, "Ctrl", "Alt")
    assert estado.atajos.perfiles["Normal"].texto() == "Ctrl+Alt+1"
    d.grabar(("perfil", "Código"))
    d.pulsar(0x70 + 2, "Ctrl", "Alt", "Shift")  # F3
    assert estado.atajos.perfiles["Código"].texto() == "Ctrl+Alt+Shift+F3"


def test_los_modificadores_solos_no_terminan_la_grabacion(dialogo_atajos):
    d, estado, gestor, cambios = dialogo_atajos
    d.grabar(("accion", "preciso"))
    for vk in (0x11, 0x12, 0x10, 0x5B, 0xA2, 0xA4):  # Ctrl, Alt, Mayús, Win…
        assert d.pulsar(vk, "Ctrl") == "break"
    assert d._grabando == ("accion", "preciso") and gestor.reanudaciones == 0 and cambios == []


def test_una_tecla_no_admitida_se_avisa_y_se_sigue_grabando(dialogo_atajos):
    d, estado, gestor, _ = dialogo_atajos
    clave = ("accion", "preciso")
    d.grabar(clave)
    d.pulsar(0x6B, "Ctrl", "Alt")  # «+» del teclado numérico
    assert "no se admite" in d.filas_ui[clave]["estado"].cget("text") and d._grabando == clave
    d.pulsar(0x4D, "Ctrl", "Alt")
    assert estado.atajos.acciones["preciso"].texto() == "Ctrl+Alt+M"


def test_un_atajo_repetido_se_rechaza_con_el_nombre_de_quien_lo_usa_y_se_reanuda(dialogo_atajos):
    d, estado, gestor, cambios = dialogo_atajos
    clave = ("accion", "preciso")
    d.grabar(clave)
    d.pulsar(0x50, "Ctrl", "Alt")  # Ctrl+Alt+P: ya es «Siguiente perfil»
    assert "ya la usa «Siguiente perfil»" in d.filas_ui[clave]["estado"].cget("text")
    assert estado.atajos.acciones["preciso"] is None and gestor.reanudaciones == 1 and cambios == [] and gestor.probadas == []


def test_una_combinacion_ocupada_por_otra_aplicacion_se_rechaza(ventana):
    estado, gestor, cambios = _estado_de_prueba(), GestorDeDialogo(ocupadas={"Ctrl+Alt+L"}), []
    d = dialogos.DialogoAtajos(ventana, estado, gestor, lambda: cambios.append(1), lambda: {})
    d.leer_modificadores = lambda: frozenset({"Ctrl", "Alt"})
    try:
        d.grabar(("accion", "preciso"))
        d._tecla(_Ev(keycode=0x4C, keysym="l"))
        assert "En uso por otra aplicación" in d.filas_ui[("accion", "preciso")]["estado"].cget("text")
        assert estado.atajos.acciones["preciso"] is None and gestor.reanudaciones == 1 and cambios == []
    finally:
        d.destroy()


def test_una_combinacion_no_valida_se_rechaza(dialogo_atajos):
    d, estado, gestor, _ = dialogo_atajos
    d.grabar(("accion", "preciso"))
    d.pulsar(0x4D, "Shift")  # Mayús sola
    assert "Mayús sola" in d.filas_ui[("accion", "preciso")]["estado"].cget("text") and estado.atajos.acciones["preciso"] is None
    d.grabar(("accion", "preciso"))
    d.pulsar(0x4D)  # sin modificador
    assert "Ctrl, Alt o Win" in d.filas_ui[("accion", "preciso")]["estado"].cget("text") and gestor.reanudaciones == 2


def test_se_puede_grabar_f13_a_f24_sin_modificador(dialogo_atajos):
    d, estado, _, _ = dialogo_atajos
    d.grabar(("accion", "preciso"))
    d.pulsar(0x7C)  # F13
    assert estado.atajos.acciones["preciso"].texto() == "F13"


def test_escape_cancela_la_grabacion_sin_cerrar_el_dialogo_y_reanuda(dialogo_atajos):
    d, estado, gestor, cambios = dialogo_atajos
    d.grabar(("accion", "preciso"))
    assert d._escape() == "break" and d._grabando is None
    assert gestor.reanudaciones == 1 and cambios == [] and d.winfo_exists() and d.resultado is None
    assert d.filas_ui[("accion", "preciso")]["estado"].cget("text") == ""


def test_empezar_otra_grabacion_cancela_la_anterior_y_cerrar_reanuda(dialogo_atajos):
    d, _, gestor, _ = dialogo_atajos
    d.grabar(("accion", "preciso"))
    d.grabar(("accion", "comparar"))
    assert d._grabando == ("accion", "comparar") and gestor.pausas == 2 and gestor.reanudaciones == 1
    d._cerrar(None)  # se cierra grabando: los atajos se reanudan
    assert gestor.reanudaciones == 2


def test_sin_gestor_de_atajos_grabar_tambien_funciona(ventana):
    estado, cambios = _estado_de_prueba(), []
    d = dialogos.DialogoAtajos(ventana, estado, None, lambda: cambios.append(1), lambda: {})
    d.leer_modificadores = lambda: frozenset({"Ctrl", "Alt"})
    try:
        d.grabar(("accion", "preciso"))
        d._tecla(_Ev(keycode=0x4D, keysym="m"))
        assert estado.atajos.acciones["preciso"].texto() == "Ctrl+Alt+M" and cambios == [1]
    finally:
        d.destroy()


def test_quitar_un_atajo_y_la_emergencia_no_se_puede_quitar(dialogo_atajos):
    d, estado, _, cambios = dialogo_atajos
    d.quitar(("accion", "comparar"))
    assert estado.atajos.acciones["comparar"] is None and d.filas_ui[("accion", "comparar")]["comb"].cget("text") == "sin atajo" and cambios == [1]
    d.quitar(("accion", "emergencia"))
    assert "no quitar" in d.filas_ui[("accion", "emergencia")]["estado"].cget("text") and estado.atajos.acciones["emergencia"] is not None
    assert cambios == [1]


def test_restaurar_valores_por_defecto_pide_confirmacion_y_no_toca_los_perfiles(dialogo_atajos):
    d, estado, _, cambios = dialogo_atajos
    estado.asignar_atajo(("accion", "siguiente"), _atajos.parsear("Ctrl+Alt+F9"))
    estado.asignar_atajo(("perfil", "Oscuro"), _atajos.parsear("Ctrl+Alt+2"))
    d.confirmar = lambda t, m: False
    d._restaurar()
    assert estado.atajos.acciones["siguiente"].texto() == "Ctrl+Alt+F9" and cambios == []
    d.confirmar = lambda t, m: True
    d._restaurar()
    d.refrescar()
    assert estado.atajos.acciones["siguiente"].texto() == "Ctrl+Alt+P" and estado.atajos.perfiles["Oscuro"].texto() == "Ctrl+Alt+2"
    assert d.filas_ui[("accion", "siguiente")]["comb"].cget("text") == "Ctrl+Alt+P" and cambios == [1]


def test_el_aviso_de_altgr_se_muestra_al_asignar_una_combinacion_que_escribe_un_caracter(dialogo_atajos, monkeypatch):
    from vislumbra import teclado

    d, estado, _, _ = dialogo_atajos
    monkeypatch.setattr(teclado, "caracter_con_altgr", lambda c: "@" if c.tecla == "Q" else None)
    d.grabar(("accion", "preciso"))
    d.pulsar(0x51, "Ctrl", "Alt")  # Ctrl+Alt+Q
    assert "escribe «@» con AltGr" in d.lbl_mensaje.cget("text") and estado.atajos.acciones["preciso"].texto() == "Ctrl+Alt+Q"
    d.grabar(("accion", "preciso"))
    d.pulsar(0x4D, "Ctrl", "Alt")
    assert d.lbl_mensaje.cget("text") == ""


def test_el_aviso_al_usar_un_atajo_se_cambia_y_se_guarda(dialogo_atajos):
    d, estado, _, cambios = dialogo_atajos
    d.var_aviso.set("Sonido")
    d._aviso_cambiado()
    assert estado.atajos.aviso == "sonido" and cambios == [1]
    d.var_aviso.set("Notificación")
    d._aviso_cambiado()
    assert estado.atajos.aviso == "notificacion"


def test_las_combinaciones_en_uso_por_otra_aplicacion_se_marcan_en_la_fila(ventana):
    estado = _estado_de_prueba()
    d = dialogos.DialogoAtajos(ventana, estado, None, lambda: None, lambda: {("accion", "siguiente"): Resultado(False, 1409), ("accion", "comparar"): Resultado(True)})
    try:
        assert "En uso por otra aplicación" in d.filas_ui[("accion", "siguiente")]["estado"].cget("text")
        assert d.filas_ui[("accion", "comparar")]["estado"].cget("text") == ""
    finally:
        d.destroy()


def test_los_perfiles_se_listan_con_sus_atajos_al_abrir(ventana):
    estado = _estado_de_prueba()
    estado.asignar_atajo(("perfil", "Oscuro"), _atajos.parsear("Ctrl+Alt+2"))
    d = dialogos.DialogoAtajos(ventana, estado, None, lambda: None, lambda: {})
    try:
        assert d.filas_ui[("perfil", "Oscuro")]["comb"].cget("text") == "Ctrl+Alt+2"
        assert d.combinacion_de(("perfil", "Código")) is None
    finally:
        d.destroy()


# --- Ajustes: actualizaciones y atajos (fase 7). Nada toca la red: la comprobación es una función falsa ----------------------
def _resultado(estado="nueva", instalada="1.1.5", ultima="1.2.0", notas_larga=False):
    from vislumbra import actualizaciones as ac

    cuerpo = "Nuevo en esta versión. " * (80 if notas_larga else 1)
    novedades = (
        ac.Novedad(ultima, "2026-12-01", cuerpo, f"https://github.com/dedalexcr7/vislumbra/releases/tag/v{ultima}"),
        ac.Novedad("1.1.0", "2026-11-28", "Panel más fluido.", "https://github.com/dedalexcr7/vislumbra/releases/tag/v1.1.0"),
    )
    paquete = ac.Paquete(f"Vislumbra-{ultima}-windows-x64.zip", novedades[0].url, 22_000_000, "ab" * 32) if estado == "nueva" else None
    return ac.Resultado(estado, instalada, ultima, novedades[0].url, novedades, paquete)


class _Ajustes:
    """Diálogo de ajustes con todo lo de fuera sustituido: cuenta llamadas y guarda lo que ocurre."""

    def __init__(self, ventana, resultado=None, ultimo=None, version="1.1.5", seccion="general", puede=None, preparar=None, instalar=None):
        self.estado = _estado_de_prueba()
        self.llamadas, self.cambios, self.guardados, self.paginas, self.atajos, self.programas = 0, [], [], [], [], []
        self.resultado, self.espera = resultado if resultado is not None else _resultado(), None

        def comprobar():
            self.llamadas += 1
            if self.espera is not None:
                self.espera.wait(3)
            if isinstance(self.resultado, BaseException):
                raise self.resultado
            return self.resultado

        self.d = dialogos.DialogoAjustes(
            ventana, self.estado, lambda: self.cambios.append(1), version=version, comprobar=comprobar,
            ultimo=lambda: ultimo, al_resultado=self.guardados.append,
            abrir_pagina=lambda url: self.paginas.append(url) or True, abrir_atajos=lambda: self.atajos.append(1),
            abrir_programas=lambda: self.programas.append(1), seccion=seccion,
            puede_actualizar=puede or (lambda r: "esta prueba no puede instalar"), preparar=preparar or self._preparar_por_defecto,
            instalar=instalar or self._instalar_por_defecto, carpeta_instalacion="C:/Prueba/Vislumbra",
        )
        self.confirmaciones, self.acepta, self.preparadas, self.instaladas = [], True, [], []
        self.d.confirmar = lambda titulo, mensaje: self.confirmaciones.append((titulo, mensaje)) or self.acepta

    def _preparar_por_defecto(self, r, progreso, cancelado):
        self.preparadas.append(r)
        for hecho in (5_000_000, 11_000_000, 22_000_000):
            progreso(hecho, 22_000_000)
        return "carpeta-nueva"

    def _instalar_por_defecto(self, carpeta):
        self.instaladas.append(carpeta)
        return True

    def esperar(self, condicion, segundos=3.0):
        import time

        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            self.d.update()
            if condicion():
                return True
            time.sleep(0.01)
        return False


@pytest.fixture
def ajustes(ventana):
    creados = []

    def crear(**kw):
        a = _Ajustes(ventana, **kw)
        creados.append(a)
        return a

    yield crear
    for a in creados:
        if a.d.winfo_exists():
            a.d.destroy()


def test_ajustes_muestra_la_version_y_no_busca_nada_por_su_cuenta(ajustes):
    a = ajustes()
    assert a.llamadas == 0
    assert "1.1.5" in a.d.lbl_version.cget("text")
    assert not a.d.var_al_abrir.get()  # desmarcada por defecto
    assert "Aún no" in a.d.lbl_estado.cget("text")
    assert a.d.btn_descargar.winfo_manager() == ""  # sin versión nueva no hay botón de descarga
    assert a.d.seccion_actual == "general"  # se abre en General


def test_buscar_con_version_nueva_la_muestra_y_ofrece_descargarla(ajustes):
    a = ajustes()
    a.d.btn_buscar.invocar()
    assert a.d.btn_buscar.cget("state") == "disabled" and "Buscando" in a.d.lbl_estado.cget("text")
    assert a.esperar(lambda: a.d.btn_descargar.winfo_manager() != "")
    assert "1.2.0" in a.d.lbl_estado.cget("text") and a.d.btn_descargar.cget("text") == "Descargar la versión 1.2.0"
    assert a.d.btn_buscar.cget("state") == "normal" and a.llamadas == 1
    notas = a.d.notas.get("1.0", "end")
    assert "1.2.0 · 2026-12-01" in notas and "1.1.0 · 2026-11-28" in notas and "Panel más fluido." in notas
    assert a.guardados == [a.resultado]  # la app se queda con el último resultado
    assert a.d.btn_buscar._estilo == "normal" and a.d.btn_descargar._estilo == "activo"  # lo destacado es descargar
    a.d.btn_descargar.invocar()
    assert a.paginas == [a.resultado.url]


def test_buscar_estando_al_dia(ajustes):
    a = ajustes(resultado=_resultado("al_dia", instalada="1.2.0", ultima="1.2.0"))
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: "al día" in a.d.lbl_estado.cget("text"))
    assert a.d.btn_descargar.winfo_manager() == "" and "1.2.0" in a.d.lbl_estado.cget("text")


@pytest.mark.parametrize("error", [None, RuntimeError("fallo raro")])
def test_un_error_se_dice_con_claridad_y_se_puede_reintentar(ajustes, error):
    from vislumbra import actualizaciones as ac

    a = ajustes(resultado=error or ac.ErrorActualizacion("No se pudo conectar con GitHub (¿sin conexión?)."))
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.d.btn_buscar.cget("state") == "normal" and a.llamadas == 1)
    texto = a.d.lbl_estado.cget("text")
    assert ("sin conexión" in texto) if error is None else ("No se pudo comprobar" in texto)
    assert a.d.btn_descargar.winfo_manager() == "" and a.guardados == []
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.llamadas == 2)


def test_pulsar_buscar_otra_vez_mientras_busca_no_lanza_otra_consulta(ajustes):
    import threading

    a = ajustes()
    a.espera = threading.Event()
    a.d.btn_buscar.invocar()
    a.d.buscar()
    a.d.buscar()
    assert a.esperar(lambda: a.llamadas == 1) and a.llamadas == 1
    a.espera.set()
    assert a.esperar(lambda: a.d.btn_descargar.winfo_manager() != "")
    assert a.llamadas == 1


def test_al_abrir_enseña_el_ultimo_resultado_sin_volver_a_consultar(ajustes):
    a = ajustes(ultimo=_resultado())
    assert a.llamadas == 0 and a.d.btn_descargar.winfo_manager() != ""
    assert "1.2.0" in a.d.lbl_estado.cget("text") and "Panel más fluido." in a.d.notas.get("1.0", "end")


def test_la_casilla_de_buscar_al_abrir_se_guarda(ajustes):
    a = ajustes()
    a.d.var_al_abrir.set(True)
    a.d._al_abrir_cambiado()
    assert a.estado.actualizaciones_al_abrir is True and a.cambios == [1]
    a.d.var_al_abrir.set(False)
    a.d._al_abrir_cambiado()
    assert a.estado.actualizaciones_al_abrir is False and a.cambios == [1, 1]


def test_la_casilla_parte_del_valor_guardado(ventana):
    est = _estado_de_prueba()
    est.poner_actualizaciones_al_abrir(True)
    d = dialogos.DialogoAjustes(ventana, est, lambda: None, version="1.1.5", comprobar=lambda: None)
    try:
        assert d.var_al_abrir.get() is True
    finally:
        d.destroy()


def test_el_boton_de_atajos_abre_el_dialogo_de_atajos(ajustes):
    a = ajustes()
    a.d.btn_atajos.invocar()
    assert a.atajos == [1]


def test_cerrar_con_una_busqueda_en_marcha_no_da_errores(ajustes):
    import threading

    a = ajustes()
    a.espera = threading.Event()
    a.d.btn_buscar.invocar()
    a.d.botones[0].invocar()  # «Cerrar»
    assert not a.d.winfo_exists()
    a.espera.set()
    import time

    time.sleep(0.2)  # el hilo termina y no hay nada a lo que escribir: no debe fallar


def test_la_ventana_de_ajustes_no_cambia_de_ancho_con_resultados_largos(ajustes):
    from vislumbra import actualizaciones as ac

    a = ajustes()
    a.d.update_idletasks()
    ancho = a.d.winfo_reqwidth()
    a.resultado = _resultado(notas_larga=True, ultima="12.34.567")
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.d.btn_descargar.winfo_manager() != "")
    a.d.update_idletasks()
    assert a.d.winfo_reqwidth() == ancho
    a.resultado = ac.ErrorActualizacion("Un mensaje de error larguísimo " * 12)
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.llamadas == 2 and a.d.btn_buscar.cget("state") == "normal")
    a.d.update_idletasks()
    assert a.d.winfo_reqwidth() == ancho


# --- Ajustes por secciones: barra lateral con General, Actualizaciones y Avanzado ----------------------------------------------
def test_la_barra_lateral_tiene_las_tres_secciones_y_se_abre_en_general(ajustes):
    a = ajustes()
    assert [i.cget("text") for i in a.d.items_lateral.values()] == ["General", "Actualizaciones", "Avanzado"]
    assert list(a.d.secciones) == ["general", "actualizaciones", "avanzado"]
    assert a.d.seccion_actual == "general"
    visibles = [n for n, f in a.d.secciones.items() if f.winfo_manager()]
    assert visibles == ["general"]
    assert [n for n, i in a.d.items_lateral.items() if i.elegido] == ["general"]


def test_pulsar_una_seccion_la_muestra_y_oculta_las_demas(ajustes):
    a = ajustes()
    for nombre in ("actualizaciones", "avanzado", "general", "avanzado"):
        a.d.items_lateral[nombre].invocar()
        assert a.d.seccion_actual == nombre
        assert [n for n, f in a.d.secciones.items() if f.winfo_manager()] == [nombre]
        assert [n for n, i in a.d.items_lateral.items() if i.elegido] == [nombre]


@pytest.mark.parametrize("pedida, esperada", [("actualizaciones", "actualizaciones"), ("avanzado", "avanzado"), ("no-existe", "general"), (None, "general")])
def test_se_puede_abrir_directamente_en_una_seccion(ventana, pedida, esperada):
    d = dialogos.DialogoAjustes(ventana, _estado_de_prueba(), lambda: None, version="1.1.5", comprobar=lambda: None, seccion=pedida)
    try:
        assert d.seccion_actual == esperada
    finally:
        d.destroy()


def test_general_tiene_programas_y_atajos(ajustes):
    a = ajustes()
    a.d.btn_programas.invocar()
    a.d.btn_atajos.invocar()
    a.d.btn_atajos.invocar()
    assert a.programas == [1] and a.atajos == [1, 1]
    # los dos botones pertenecen a la sección General
    def dentro(widget, marco):
        while widget is not None:
            if widget is marco:
                return True
            widget = widget.master
        return False

    assert dentro(a.d.btn_programas, a.d.secciones["general"]) and dentro(a.d.btn_atajos, a.d.secciones["general"])
    assert dentro(a.d.btn_buscar, a.d.secciones["actualizaciones"]) and dentro(a.d.chk_al_abrir, a.d.secciones["actualizaciones"])


def test_avanzado_tiene_la_casilla_del_atajo_de_apagado_multiple_con_su_explicacion(ajustes):
    a = ajustes()
    a.d.items_lateral["avanzado"].invocar()
    assert a.d.chk_multiple.master is a.d.secciones["avanzado"] and a.d.var_multiple.get() is False  # desmarcada por defecto
    texto = a.d.lbl_multiple.cget("text")
    assert "menos la principal" in texto and "5 segundos" in texto and "cancelar" in texto and "principal siempre queda encendida" in texto
    assert "Atajos de teclado" in texto  # explica dónde aparece al activarlo


def test_general_tiene_el_tamano_de_la_interfaz_y_lo_guarda(ajustes):
    a = ajustes()
    assert a.d.combo_tamano.master is a.d.secciones["general"] and a.d.var_tamano.get() == "100 %"
    assert list(a.d.combo_tamano.cget("values")) == ["70 %", "85 %", "100 %", "125 %", "150 %", "200 %"]
    a.d.var_tamano.set("150 %")
    a.d._tamano_cambiado()
    assert a.estado.tamano_interfaz == 150 and len(a.cambios) >= 1


def test_la_casilla_del_apagado_multiple_se_guarda_y_avisa_a_la_app(ajustes):
    a = ajustes()
    a.d.chk_multiple._pulsar(None)
    assert a.estado.apagado_multiple is True and len(a.cambios) >= 1
    a.d.chk_multiple._pulsar(None)
    assert a.estado.apagado_multiple is False


def test_la_ventana_no_cambia_de_tamano_al_cambiar_de_seccion(ajustes):
    a = ajustes()
    a.d.update_idletasks()
    medida = (a.d.winfo_reqwidth(), a.d.winfo_reqheight())
    for nombre in ("actualizaciones", "avanzado", "general", "actualizaciones"):
        a.d.items_lateral[nombre].invocar()
        a.d.update_idletasks()
        assert (a.d.winfo_reqwidth(), a.d.winfo_reqheight()) == medida, nombre


def test_el_tamano_tampoco_cambia_con_resultados_largos_en_ninguna_seccion(ajustes):
    from vislumbra import actualizaciones as ac

    a = ajustes()
    a.d.update_idletasks()
    medida = (a.d.winfo_reqwidth(), a.d.winfo_reqheight())
    a.resultado = _resultado(notas_larga=True, ultima="12.34.567")
    a.d.items_lateral["actualizaciones"].invocar()
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.d.btn_descargar.winfo_manager() != "")
    a.d.items_lateral["general"].invocar()
    a.d.update_idletasks()
    assert (a.d.winfo_reqwidth(), a.d.winfo_reqheight()) == medida
    a.resultado = ac.ErrorActualizacion("Un mensaje de error larguísimo " * 12)
    a.d.items_lateral["actualizaciones"].invocar()
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.llamadas == 2 and a.d.btn_buscar.cget("state") == "normal")
    a.d.update_idletasks()
    assert (a.d.winfo_reqwidth(), a.d.winfo_reqheight()) == medida


def test_una_busqueda_en_marcha_sigue_aunque_se_cambie_de_seccion(ajustes):
    import threading

    a = ajustes()
    a.espera = threading.Event()
    a.d.items_lateral["actualizaciones"].invocar()
    a.d.btn_buscar.invocar()
    a.d.items_lateral["general"].invocar()
    a.espera.set()
    assert a.esperar(lambda: a.d.btn_descargar.winfo_manager() != "")  # el resultado llega aunque no se esté viendo
    a.d.items_lateral["actualizaciones"].invocar()
    assert "1.2.0" in a.d.lbl_estado.cget("text")


# --- Actualizar ahora: descargar, verificar y reemplazar (fase 8) --------------------------------------------------------
def con_nueva(a):
    a.d.items_lateral["actualizaciones"].invocar()
    a.d.btn_buscar.invocar()
    assert a.esperar(lambda: a.d.btn_buscar.cget("state") == "normal" and a.llamadas == 1)


def test_si_se_puede_actualizar_sola_aparece_actualizar_ahora_y_la_pagina_pasa_a_secundaria(ajustes):
    a = ajustes(puede=lambda r: None)
    con_nueva(a)
    assert a.d.btn_actualizar.winfo_manager() != "" and a.d.btn_actualizar.cget("text") == "Actualizar ahora"
    assert a.d.btn_descargar.winfo_manager() != "" and a.d.btn_descargar.cget("text") == "Ver en GitHub"
    assert "No se puede" not in a.d.lbl_estado.cget("text")


def test_si_no_se_puede_se_dice_por_que_y_se_ofrece_la_pagina(ajustes):
    a = ajustes(puede=lambda r: "solo funciona con la versión .exe")
    con_nueva(a)
    assert a.d.btn_actualizar.winfo_manager() == ""
    assert a.d.btn_descargar.cget("text") == "Descargar la versión 1.2.0" and a.d.btn_descargar.winfo_manager() != ""
    assert "No se puede actualizar sola: solo funciona con la versión .exe" in a.d.lbl_estado.cget("text")


def test_la_confirmacion_dice_version_tamano_y_carpeta_y_si_se_rechaza_no_se_descarga(ajustes):
    a = ajustes(puede=lambda r: None)
    con_nueva(a)
    a.acepta = False
    a.d.btn_actualizar.invocar()
    titulo, mensaje = a.confirmaciones[0]
    assert "1.2.0" in mensaje and "21,0 MB" in mensaje and "C:/Prueba/Vislumbra" in mensaje and "perfiles y ajustes se conservan" in mensaje
    assert a.preparadas == [] and a.instaladas == [] and a.d.btn_actualizar.cget("text") == "Actualizar ahora"


def test_actualizar_ahora_descarga_con_progreso_e_instala_y_cierra_la_ventana(ajustes):
    a = ajustes(puede=lambda r: None)
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: a.instaladas == ["carpeta-nueva"])
    assert a.preparadas == [a.resultado] and a.d.btn_actualizar.cget("text") in ("Cancelar", "Actualizar ahora")
    assert a.esperar(lambda: not a.d.winfo_exists())  # la app se cierra para reemplazar sus archivos: la ventana también


def test_durante_la_descarga_se_ve_el_progreso_y_el_boton_hace_de_cancelar(ajustes):
    import threading

    pasos = threading.Event()

    def lenta(r, progreso, cancelado):
        progreso(11_000_000, 22_000_000)
        pasos.wait(3)
        return "carpeta-nueva"

    a = ajustes(puede=lambda r: None, preparar=lenta)
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: "50 %" in a.d.lbl_progreso.cget("text"))
    assert a.d.btn_actualizar.cget("text") == "Cancelar" and a.d.progreso.winfo_manager() != ""
    assert a.d.btn_descargar.winfo_manager() == "" and a.d.btn_buscar.cget("state") == "disabled"
    assert "Descargando" in a.d.lbl_estado.cget("text") and "10,5 de 21,0 MB" in a.d.lbl_estado.cget("text")
    pasos.set()
    assert a.esperar(lambda: a.instaladas == ["carpeta-nueva"])


def test_cancelar_corta_la_descarga_y_deja_la_ventana_lista_para_reintentar(ajustes):
    from vislumbra import paquete as pq

    def espera_a_que_cancelen(r, progreso, cancelado):
        progreso(1_000_000, 22_000_000)
        while not cancelado():
            import time
            time.sleep(0.01)
        raise pq.Cancelado()

    a = ajustes(puede=lambda r: None, preparar=espera_a_que_cancelen)
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: a.d.btn_actualizar.cget("text") == "Cancelar" and "Descargando" in a.d.lbl_estado.cget("text"))
    a.d.btn_actualizar.invocar()  # Cancelar
    assert a.esperar(lambda: a.d.btn_actualizar.cget("text") == "Actualizar ahora")
    assert "cancel" in a.d.lbl_estado.cget("text").lower() and a.instaladas == [] and a.d.btn_buscar.cget("state") == "normal"
    assert a.d.progreso.winfo_manager() == "" and a.d.btn_descargar.winfo_manager() != ""


@pytest.mark.parametrize("fallo, texto", [
    ("paquete", "La huella SHA-256 del archivo no coincide"), ("raro", "No se pudo preparar la actualización"),
])
def test_un_error_al_descargar_se_dice_y_se_puede_reintentar(ajustes, fallo, texto):
    from vislumbra import paquete as pq

    def falla(r, progreso, cancelado):
        raise pq.ErrorPaquete("La huella SHA-256 del archivo no coincide con la que publica GitHub: se descarta.") if fallo == "paquete" else RuntimeError("x")

    a = ajustes(puede=lambda r: None, preparar=falla)
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: texto in a.d.lbl_estado.cget("text"))
    assert a.d.btn_actualizar.cget("text") == "Actualizar ahora" and a.d.btn_buscar.cget("state") == "normal" and a.instaladas == []
    a.d.btn_actualizar.invocar()  # se puede volver a intentar
    assert a.esperar(lambda: len(a.confirmaciones) == 2)


def test_si_la_app_no_puede_iniciar_la_actualizacion_la_ventana_sigue_y_lo_dice(ajustes):
    a = ajustes(puede=lambda r: None, instalar=lambda carpeta: False)
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: "No se inició" in a.d.lbl_estado.cget("text"))
    assert a.d.winfo_exists() and a.d.btn_actualizar.cget("text") == "Actualizar ahora" and a.d.btn_buscar.cget("state") == "normal"


def test_no_se_puede_buscar_mientras_se_descarga(ajustes):
    import threading

    espera = threading.Event()
    a = ajustes(puede=lambda r: None, preparar=lambda r, p, c: espera.wait(3) and "carpeta")
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: a.d.btn_actualizar.cget("text") == "Cancelar")
    a.d.buscar()
    assert a.llamadas == 1
    espera.set()
    a.esperar(lambda: a.instaladas)


def test_cerrar_la_ventana_durante_la_descarga_la_cancela_sin_errores(ajustes):
    import threading
    import time

    visto = {}
    parar = threading.Event()

    def lenta(r, progreso, cancelado):
        while not parar.is_set() and not cancelado():
            time.sleep(0.01)
        visto["cancelado"] = cancelado()
        return "carpeta"

    a = ajustes(puede=lambda r: None, preparar=lenta)
    con_nueva(a)
    a.d.btn_actualizar.invocar()
    assert a.esperar(lambda: a.d.btn_actualizar.cget("text") == "Cancelar")
    a.d.botones[0].invocar()  # «Cerrar»
    assert not a.d.winfo_exists()
    assert a.esperar(lambda: visto.get("cancelado") is True)
    time.sleep(0.2)
    assert a.instaladas == []  # no se instala nada de una ventana cerrada


def test_la_ventana_no_cambia_de_tamano_al_actualizar(ajustes):
    import threading

    espera = threading.Event()

    def lenta(r, progreso, cancelado):
        progreso(11_000_000, 22_000_000)
        espera.wait(3)
        raise RuntimeError("x")

    a = ajustes(puede=lambda r: "un motivo bastante largo " * 8, preparar=lenta)
    a.d.update_idletasks()
    medida = (a.d.winfo_reqwidth(), a.d.winfo_reqheight())
    con_nueva(a)  # sin poder actualizar y con un motivo larguísimo
    a.d.update_idletasks()
    assert (a.d.winfo_reqwidth(), a.d.winfo_reqheight()) == medida
    b = ajustes(puede=lambda r: None, preparar=lenta)
    b.d.update_idletasks()
    medida_b = (b.d.winfo_reqwidth(), b.d.winfo_reqheight())
    con_nueva(b)
    b.d.btn_actualizar.invocar()
    assert b.esperar(lambda: "50 %" in b.d.lbl_progreso.cget("text"))
    b.d.update_idletasks()
    assert (b.d.winfo_reqwidth(), b.d.winfo_reqheight()) == medida_b  # tampoco durante la descarga
    espera.set()
    assert b.esperar(lambda: b.d.btn_actualizar.cget("text") == "Actualizar ahora")
    b.d.update_idletasks()
    assert (b.d.winfo_reqwidth(), b.d.winfo_reqheight()) == medida_b


def test_los_dialogos_ya_no_son_siempre_encima_sino_hijos_del_panel(raiz):
    d = con_texto(raiz)
    assert not d.attributes("-topmost")
    assert str(d.wm_transient()) == str(raiz)  # se quedan sobre el panel, no sobre todas las aplicaciones
    d.destroy()


# --- Ajustes → General: acceso directo en el menú Inicio ---------------------------------------------------------------------
def test_ajustes_general_tiene_la_casilla_del_menu_inicio_con_su_explicacion(ventana):
    llamadas = []
    d = dialogos.DialogoAjustes(
        ventana, _estado_de_prueba(), lambda: None, version="1.2.4", comprobar=lambda: None,
        inicio_activo=lambda: False, poner_inicio=lambda activar: llamadas.append(activar),
    )
    try:
        assert d.chk_inicio.master is d.secciones["general"] and d.var_inicio.get() is False
        d.chk_inicio.invocar() if hasattr(d.chk_inicio, "invocar") else d.chk_inicio._pulsar(None)
        assert llamadas == [True] and d.var_inicio.get() is True and d.lbl_inicio.cget("text") == ""
        d.chk_inicio.invocar() if hasattr(d.chk_inicio, "invocar") else d.chk_inicio._pulsar(None)
        assert llamadas == [True, False] and d.var_inicio.get() is False
    finally:
        d.destroy()


def test_ajustes_menu_inicio_parte_marcada_si_ya_existe_y_si_falla_vuelve_atras(ventana):
    d = dialogos.DialogoAjustes(
        ventana, _estado_de_prueba(), lambda: None, version="1.2.4", comprobar=lambda: None,
        inicio_activo=lambda: True, poner_inicio=lambda activar: "Windows no permitió crear el acceso directo",
    )
    try:
        assert d.var_inicio.get() is True
        d.chk_inicio.invocar() if hasattr(d.chk_inicio, "invocar") else d.chk_inicio._pulsar(None)
        assert d.var_inicio.get() is True  # la casilla vuelve a su sitio
        assert "no permitió" in d.lbl_inicio.cget("text")
    finally:
        d.destroy()


def test_el_atajo_de_apagado_multiple_solo_aparece_en_atajos_si_esta_activado(dialogo_atajos, ventana):
    d, estado, gestor, _ = dialogo_atajos
    assert ("accion", "apagado_multiple") not in d.filas_ui
    estado.poner_apagado_multiple(True)
    d2 = dialogos.DialogoAtajos(ventana, estado, gestor, lambda: None, lambda: {})
    try:
        assert ("accion", "apagado_multiple") in d2.filas_ui
        assert d2.filas_ui[("accion", "apagado_multiple")]["comb"].cget("text") == "Ctrl+Alt+Mayús+A"
    finally:
        d2.destroy()


# --- I-15: el diálogo no puede quedar detrás del panel recién mostrado --------------------------------------------
def _orden_z(*manejadores):
    """De arriba abajo, el orden en que Windows apila estas ventanas."""
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetTopWindow.restype = ctypes.c_void_p
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    orden, h = [], user32.GetTopWindow(None)
    while h and len(orden) < len(manejadores):
        if h in manejadores:
            orden.append(h)
        h = user32.GetWindow(h, 2)  # GW_HWNDNEXT
    return orden


def test_un_dialogo_abierto_justo_tras_mostrar_el_panel_queda_delante(raiz):
    """``traer_al_frente`` deja el panel «siempre encima» 150 ms; un diálogo abierto en ese instante (Salir desde la bandeja con
    cambios sin guardar) quedaba detrás, con el panel bloqueado por su ``grab`` y sin que se viera."""
    from vislumbra import sistema

    raiz.deiconify()
    raiz.update()
    h_panel = sistema._manejador(raiz)
    if h_panel is None:
        pytest.skip("sin manejador de ventana (no es Windows)")
    assert sistema.traer_al_frente(raiz)
    raiz.update()
    d = con_texto(raiz)
    try:
        d.mostrar(raiz)
        d.update()
        h_dialogo = sistema._manejador(d)
        assert _orden_z(h_panel, h_dialogo) == [h_dialogo, h_panel]
    finally:
        d._cerrar(None)
        raiz.withdraw()
