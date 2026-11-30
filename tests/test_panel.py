# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.panel``.

Las funciones puras no necesitan Tk. Las de humo crean una ventana oculta y se saltan si no
hay Tk o escritorio. Nunca tocan la pantalla (la gamma): usan un controlador falso.
"""

import tkinter as tk
from types import SimpleNamespace

import pytest

from vislumbra import color, escala, panel, widgets
from vislumbra.panel import Deslizador, GraficoCurva

IDENTIDAD = color.rampa_identidad()


# --- Funciones puras ------------------------------------------------------------------------------------
def test_x_y_posicion_son_inversas_y_se_limitan():
    for p in (0.0, 0.25, 0.5, 1.0):
        assert panel.x_a_posicion(panel.posicion_a_x(p, 220, 10), 220, 10) == pytest.approx(p)
    assert panel.x_a_posicion(-50, 220, 10) == 0.0 and panel.x_a_posicion(999, 220, 10) == 1.0
    assert 0.0 <= panel.x_a_posicion(5, 1, 10) <= 1.0  # ancho diminuto: no divide por cero


def test_puntos_de_la_curva_neutra_van_por_la_diagonal():
    pts = panel.puntos_curva(IDENTIDAD, 100, 100, 0)
    assert len(pts) == 64 and pts[0] == pytest.approx((0, 99)) and pts[-1] == pytest.approx((99, 0))
    assert all(abs(x - (99 - y)) < 1.0 for x, y in pts)


def test_puntos_de_cada_canal():
    r = color.construir_rampa_segura(color.Ajuste(g=color.AjusteCanal(gamma=2.0)))
    verde = panel.puntos_curva(r, 100, 100, 1)
    rojo = panel.puntos_curva(r, 100, 100, 0)
    assert verde[32][1] < rojo[32][1]  # gamma > 1 sube los medios: «y» menor (arriba)


def test_margen_de_windows_y_canales_iguales():
    assert panel.margen_windows(IDENTIDAD) == (0.0, 50.0)
    usado, limite = panel.margen_windows(color.construir_rampa_segura(color.Ajuste.uniforme(0, 7.5, 1.7)))
    assert 10 < usado < 30 and limite == 50.0  # «19 % de 50 %» en el plan
    assert panel.canales_iguales(IDENTIDAD)
    assert not panel.canales_iguales(color.construir_rampa_segura(color.Ajuste(r=color.AjusteCanal(gamma=1.5))))


# --- Humo con Tk ------------------------------------------------------------------------------------------
@pytest.fixture
def raiz(ventana):
    return ventana


def evento(x=0, state=0, delta=0):
    return SimpleNamespace(x=x, state=state, delta=delta)


def deslizador(raiz, parametro="gamma", valor=1.7, respuesta=None):
    llamadas = []

    def al_cambiar(p, v):
        llamadas.append((p, v))
        return respuesta(v) if respuesta else None

    d = Deslizador(raiz, parametro, al_cambiar)
    d.pista.winfo_width = lambda: 220  # la ventana está oculta: se fija el ancho a mano
    d.poner_valor(valor)
    return d, llamadas


def test_el_campo_muestra_el_valor_con_coma(raiz):
    d, _ = deslizador(raiz)
    assert d.texto.get() == "1,70"
    d.poner_valor(6500.0)  # fuera de rango para gamma: se limita
    assert d.texto.get() == "4,00"
    d.destroy()


def test_rueda_y_mayus(raiz):
    d, llamadas = deslizador(raiz)
    d._al_rueda(evento(delta=120))
    d._al_rueda(evento(delta=-120))
    d._al_rueda(evento(delta=120, state=panel.SHIFT))
    assert [round(v, 2) for _, v in llamadas] == [1.75, 1.7, 1.71]
    d.destroy()


def test_flechas_y_botones(raiz):
    d, llamadas = deslizador(raiz, "temperatura", 6500.0)
    d.pista.event_generate("<Right>")
    d.pista.event_generate("<Left>")
    d._paso(1, False)
    assert [v for _, v in llamadas][-1] == 6600.0
    d.destroy()


def test_escribir_un_numero_con_coma(raiz):
    d, llamadas = deslizador(raiz)
    d.texto.set("1,9")
    d._desde_texto()
    assert llamadas == [("gamma", 1.9)] and d.texto.get() == "1,90"
    d.texto.set("abc")
    d._desde_texto()
    assert len(llamadas) == 1 and d.texto.get() == "1,90"  # no es un número: se queda como estaba
    d.texto.set("99")
    d._desde_texto()
    assert llamadas[-1] == ("gamma", 4.0)  # se limita al rango
    d.destroy()


def test_enter_con_el_mismo_valor_no_llama(raiz):
    d, llamadas = deslizador(raiz)
    d.texto.set("1,7")
    d._desde_texto()
    assert llamadas == []
    d.destroy()


def test_doble_clic_vuelve_al_neutro(raiz):
    d, llamadas = deslizador(raiz)
    d._al_doble_clic(evento())
    assert llamadas[-1] == ("gamma", 1.0) and d.valor == 1.0
    d.destroy()


def test_el_tope_coloca_el_deslizador_en_el_valor_devuelto(raiz):
    d, llamadas = deslizador(raiz, respuesta=lambda v: min(v, 2.2))
    d._pedir(3.5)
    assert llamadas == [("gamma", 3.5)] and d.valor == 2.2 and d.texto.get() == "2,20"
    d.destroy()


def test_arrastrar_y_arrastrar_con_mayus(raiz):
    d, llamadas = deslizador(raiz, valor=1.0)
    d._al_pulsar(evento(x=110))  # centro de la pista: neutro
    assert d.valor == pytest.approx(1.0, abs=0.01)
    d._al_arrastrar(evento(x=210))
    assert d.valor == 4.0
    d._al_soltar(evento())
    d.poner_valor(1.0)
    d._al_pulsar(evento(x=110))
    d._al_arrastrar(evento(x=160, state=panel.SHIFT))  # fija la referencia: sin cambio
    d._al_arrastrar(evento(x=210, state=panel.SHIFT))  # 0,25 de recorrido -> 0,025 de posición
    assert d.valor == pytest.approx(escala.posicion_a_valor("gamma", 0.525), abs=0.01)
    d._al_soltar(evento())
    d.destroy()


def test_modo_preciso_usa_pasos_finos_y_recentra(raiz):
    d, llamadas = deslizador(raiz)
    d.poner_preciso(True)
    d._al_rueda(evento(delta=120))
    assert llamadas[-1] == ("gamma", 1.71)  # paso fino aunque no se pulse Mayús
    # La pista cubre ±0,25 alrededor del valor: el centro del recorrido es el valor actual.
    assert d._posicion() == pytest.approx(0.5)
    d._al_pulsar(evento(x=210))
    d._al_soltar(evento())
    assert d.valor == pytest.approx(1.96, abs=0.01) and d._posicion() == pytest.approx(0.5)  # recentrado
    d.poner_preciso(False)
    assert d._posicion() == pytest.approx(escala.valor_a_posicion("gamma", d.valor))
    d.destroy()


def test_dibujar_no_falla_con_ningun_valor(raiz):
    for nombre, par in escala.PARAMETROS.items():
        d, _ = deslizador(raiz, nombre, par.neutro)
        for v in (par.minimo, par.maximo, par.neutro):
            d.poner_valor(v)
        d.poner_preciso(True)
        d.poner_valor(par.minimo)
        d.destroy()


def trazos(g):
    """Colores de las curvas que lleva la imagen del gráfico (el gráfico es una imagen de Pillow, no líneas de Tk)."""
    return [c for c, _ in g._clave[2]]


def test_grafico_dibuja_una_curva_o_tres(raiz):
    g = GraficoCurva(raiz)
    assert len(g.find_all()) == 1 and g.type(g.find_all()[0]) == "image"
    g.dibujar(IDENTIDAD)
    assert len(trazos(g)) == 1  # una sola línea: los canales son iguales
    desigual = color.construir_rampa_segura(color.Ajuste(r=color.AjusteCanal(gamma=1.5)))
    g.dibujar(desigual)
    assert trazos(g) == [widgets.CANAL[c] for c in "rgb"]
    g.dibujar(None)
    assert trazos(g) == [] and len(g.find_all()) == 1
    g.destroy()


# --- La ventana ------------------------------------------------------------------------------------------------
from dataclasses import dataclass  # noqa: E402

from vislumbra.estado import Estado, PestanaApagada  # noqa: E402
from vislumbra.panel import Panel  # noqa: E402
from vislumbra.perfiles import Configuracion, Perfil  # noqa: E402


@dataclass(frozen=True)
class Mon:
    numero: int
    clave: str
    principal: bool = False


MONS = [Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")]


class ControladorFalso:
    def __init__(self):
        self.rampas = 0
        self.persistencias = 0
        self.ocultados = 0
        self.salidas = 0

    def rampas_cambiaron(self):
        self.rampas += 1

    def persistir(self):
        self.persistencias += 1

    def ocultar_panel(self):
        self.ocultados += 1

    def salir(self):
        self.salidas += 1


class Reloj:
    t = 1000.0

    def __call__(self):
        return self.t


def configuracion():
    c = Configuracion()
    c.guardar(Perfil("Oscuro", color.Ajuste.uniforme(0.0, 7.5, 1.7)))
    c.guardar(Perfil("Código", color.Ajuste.uniforme(-20.0, 0.0, 1.0, 6000.0)))
    return c


@pytest.fixture
def montaje(ventana):
    estado = Estado(configuracion(), MONS)
    ctl, reloj = ControladorFalso(), Reloj()
    p = Panel(ventana, estado, ctl, reloj)
    p.confirmar = lambda titulo, mensaje: True
    p.preguntar_texto = lambda titulo, mensaje, inicial: None
    p.preguntar_guardar = lambda: None
    return p, estado, ctl, reloj


def con_oscuro(p, estado):
    estado.cambiar_activo("Oscuro")
    p.refrescar()


def con_oscuro_editando(p, estado):
    """«Oscuro» activo y pulsado «Editar»: sin eso la zona de edición está en gris (fase 10)."""
    con_oscuro(p, estado)
    p._editar()


def visible(widget):
    return widget.winfo_manager() != ""


def evento_con_widget(w):
    return SimpleNamespace(widget=w)


def test_el_panel_se_construye_con_tres_monitores_y_con_uno(montaje):
    p, estado, ctl, _ = montaje
    assert visible(p.marco_pestanas) and len(p.marco_pestanas.winfo_children()) == 3
    assert p.lbl_editando.cget("text") == "Editando «Normal»" and not visible(p.lbl_sin_guardar)
    assert p.var_activo.get() == "Normal" and list(p.combo_activo.cget("values")) == ["Normal", "Oscuro", "Código"]
    estado.actualizar_monitores(MONS[:1])
    p.refrescar()
    assert not visible(p.marco_pestanas)
    assert p.raiz.title() == "Vislumbra"


def test_normal_no_se_edita_y_la_zona_esta_en_gris(montaje):
    p, estado, *_ = montaje
    assert str(p.btns["nuevo"].cget("state")) == "normal" and str(p.btns["editar"].cget("state")) == "disabled"
    assert visible(p.btns["nuevo"]) and visible(p.btns["editar"]) and not visible(p.btns["guardar"]) and not visible(p.btns["descartar"])
    assert str(p.chk_vincular.cget("state")) == "disabled" and not p.btn_restablecer.cget("state") == "normal"
    assert all(not d.activado for d in p.deslizadores.values())


def test_mover_un_deslizador_con_la_zona_en_gris_no_cambia_nada(montaje):
    p, estado, ctl, _ = montaje
    p.deslizadores["gamma"]._pedir(1.4)  # el deslizador apagado ni llama al panel
    assert estado.activo == "Normal" and ctl.rampas == 0 and not estado.sin_guardar()
    assert p._mover("gamma", 1.4) == 1.0  # y si se llamara, el panel no ajusta Normal
    assert estado.activo == "Normal" and estado.perfil_editado().ajuste == color.Ajuste() and "Nuevo perfil" in p.lbl_aviso.cget("text")
    p.deslizadores["gamma"].campo.focus_force()
    p.deslizadores["gamma"].texto.set("2,0")
    p.deslizadores["gamma"]._desde_texto()
    assert estado.activo == "Normal"


def test_nuevo_perfil_empieza_neutro_sin_guardar_y_activa_la_edicion(montaje):
    p, estado, ctl, _ = montaje
    p._nuevo_perfil()
    assert estado.activo == "Perfil 1" and ctl.rampas == 1 and estado.editando == "perfil 1"
    assert all(d.activado for d in p.deslizadores.values()) and p.deslizadores["gamma"].texto.get() == "1,00"
    assert not visible(p.btns["nuevo"]) and visible(p.btns["guardar"]) and visible(p.btns["descartar"]) and visible(p.btns["borrar"])
    assert str(p.btns["guardar"].cget("state")) == "normal"  # un perfil nuevo siempre está sin guardar
    p.deslizadores["gamma"]._pedir(1.4)
    assert visible(p.lbl_sin_guardar) and p.deslizadores["gamma"].texto.get() == "1,40"
    assert "Perfil 1" in list(p.combo_activo.cget("values")) and p.var_activo.get() == "Perfil 1"
    assert "Perfil 1" in p.lbl_resumen.cget("text")


def test_editar_un_perfil_propio_activa_la_zona_y_guardar_la_vuelve_a_poner_en_gris(montaje):
    p, estado, *_ = montaje
    con_oscuro(p, estado)
    assert str(p.btns["editar"].cget("state")) == "normal" and not p.deslizadores["gamma"].activado
    p._editar()
    assert p.deslizadores["gamma"].activado and visible(p.btns["guardar"]) and not visible(p.btns["editar"])
    p.deslizadores["gamma"]._pedir(2.0)
    p._guardar()
    assert not p.deslizadores["gamma"].activado and visible(p.btns["editar"]) and estado.editando is None


def test_descartar_un_perfil_nuevo_deja_la_zona_en_gris_y_vuelve_a_normal(montaje):
    p, estado, *_ = montaje
    p._nuevo_perfil()
    p._descartar()
    assert estado.activo == "Normal" and estado.editando is None and not p.deslizadores["gamma"].activado
    assert "Perfil 1" not in estado.nombres()


def test_cambiar_de_perfil_editando_con_cambios_pregunta_y_cancelar_no_cambia_nada(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro_editando(p, estado)
    p.deslizadores["gamma"]._pedir(2.0)
    p.preguntar_guardar = lambda: None  # Cancelar
    p._cambiar_activo(+1)
    assert estado.activo == "Oscuro" and estado.editando == "oscuro" and estado.sin_guardar("Oscuro")
    p.preguntar_guardar = lambda: True  # Guardar
    p._cambiar_activo(+1)
    assert estado.activo != "Oscuro" and estado.editando is None and estado.conf.obtener("Oscuro").ajuste.r.gamma == 2.0
    assert ctl.persistencias >= 1


def test_cambiar_de_perfil_editando_con_descartar_o_sin_cambios(montaje):
    p, estado, *_ = montaje
    con_oscuro_editando(p, estado)
    p.deslizadores["gamma"]._pedir(2.0)
    p.preguntar_guardar = lambda: False  # Descartar
    p._elegir_activo("Código")
    assert estado.activo == "Código" and not estado.sin_guardar() and estado.conf.obtener("Oscuro").ajuste.r.gamma == 1.7
    p._elegir_activo("Oscuro")
    p._editar()
    p.preguntar_guardar = lambda: pytest.fail("sin cambios pendientes no debe preguntar")
    p._cambiar_activo(+1)
    assert estado.editando is None


def test_mirar_otro_monitor_con_el_mismo_perfil_no_saca_de_la_edicion(montaje):
    p, estado, *_ = montaje
    con_oscuro_editando(p, estado)
    p.deslizadores["gamma"]._pedir(2.0)
    p.preguntar_guardar = lambda: pytest.fail("el mismo perfil: no se sale de la edición")
    p._mirar(3)
    assert estado.editando == "oscuro"


def test_el_campo_numerico_la_rueda_y_el_doble_clic_llegan_al_estado(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro_editando(p, estado)
    d = p.deslizadores["gamma"]
    d.texto.set("2,0")
    d._desde_texto()
    assert estado.valor("gamma") == 2.0
    d._al_rueda(evento(delta=120))
    assert estado.valor("gamma") == 2.05
    d._al_doble_clic(evento())
    assert estado.valor("gamma") == 1.0 and ctl.rampas == 3


def test_el_tope_se_muestra_y_deja_el_deslizador_donde_quedo(montaje):
    p, estado, *_ = montaje
    con_oscuro_editando(p, estado)
    p.deslizadores["temperatura"]._pedir(3300.0)
    p.deslizadores["brillo"]._pedir(-45.0)
    assert "Tope" in p.lbl_aviso.cget("text") and "Windows" in p.lbl_aviso.cget("text")
    assert -45.0 < p.deslizadores["brillo"].valor < 0.0 and p.deslizadores["brillo"].valor == estado.valor("brillo")


def test_cambiar_de_perfil_activo_con_las_flechas_y_el_desplegable(montaje):
    p, estado, ctl, _ = montaje
    p._cambiar_activo(+1)
    assert estado.activo == "Oscuro" and p.deslizadores["gamma"].valor == 1.7 and ctl.persistencias == 1 and ctl.rampas == 1
    p._elegir_activo("Código")
    assert estado.activo == "Código" and p.deslizadores["temperatura"].valor == 6000.0 and ctl.persistencias == 2


def test_las_pestanas_cambian_el_monitor_mirado_y_el_perfil_fijo(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro(p, estado)
    p._mirar(3)
    assert estado.mirado == 3 and p.lbl_monitor.cget("text") == "Monitor 3"
    p.var_asignacion.set("fijo")
    p.var_fijo.set("Código")
    p._asignacion_cambiada()
    assert estado.asignacion("m-3") == "Código" and p.lbl_editando.cget("text") == "Editando «Código»"
    assert "«Código» en el 3" in p.lbl_resumen.cget("text") and ctl.persistencias == 1
    p.var_asignacion.set("activo")
    p._asignacion_cambiada()
    assert estado.asignacion("m-3") is None


def test_guardar_guardar_como_renombrar_y_borrar(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro_editando(p, estado)
    p.deslizadores["gamma"]._pedir(2.0)
    assert visible(p.lbl_sin_guardar)
    p._guardar()
    assert not visible(p.lbl_sin_guardar) and estado.conf.obtener("Oscuro").ajuste.r.gamma == 2.0 and ctl.persistencias == 1
    p._editar()  # guardar termina la edición: para seguir ajustando hay que volver a pulsar «Editar»
    p.deslizadores["gamma"]._pedir(2.5)
    p.preguntar_texto = lambda t, m, i: "Variante"
    p._guardar_como()
    assert estado.activo == "Variante" and estado.conf.existe("Variante") and estado.conf.obtener("Oscuro").ajuste.r.gamma == 2.0
    p.preguntar_texto = lambda t, m, i: "Noche"
    p._renombrar()
    assert estado.activo == "Noche" and p.lbl_editando.cget("text") == "Editando «Noche»"
    p.confirmar = lambda t, m: False
    p._borrar()
    assert estado.conf.existe("Noche")
    p.confirmar = lambda t, m: True
    p._borrar()
    assert not estado.conf.existe("Noche") and estado.activo == "Normal"


def test_los_nombres_no_validos_se_muestran_como_error(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro(p, estado)
    p.deslizadores["gamma"]._pedir(2.0)
    p.preguntar_texto = lambda t, m, i: "Código"  # ya existe
    p._guardar_como()
    assert "ya existe" in p.lbl_aviso.cget("text").lower() and estado.activo == "Oscuro" and ctl.persistencias == 0
    p.preguntar_texto = lambda t, m, i: None  # cancelar el diálogo
    p._renombrar()
    assert estado.activo == "Oscuro"


def test_vincular_con_canales_distintos_pide_confirmacion(montaje):
    p, estado, *_ = montaje
    con_oscuro_editando(p, estado)
    p.var_vinculado.set(False)
    p._vincular_cambiado()
    assert not estado.perfil_editado().vinculado and all(visible(b) for b in p.btn_canal.values())
    p._elegir_canal("b")
    p.deslizadores["gamma"]._pedir(1.2)
    assert p.deslizadores["gamma"].valor == 1.2 and estado.canales_distintos()
    p.var_vinculado.set(True)
    p.confirmar = lambda t, m: False  # el usuario dice que no
    p._vincular_cambiado()
    assert not estado.perfil_editado().vinculado and not p.var_vinculado.get()
    p.var_vinculado.set(True)
    p.confirmar = lambda t, m: True
    p._vincular_cambiado()
    assert estado.perfil_editado().vinculado and not visible(p.btn_canal["r"])


def test_ab_activo_y_espacio(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro(p, estado)
    p.var_ab.set(True)
    p._alternar_ab()
    assert estado.ab and set(estado.rampas().values()) == {None}
    p._tecla_espacio(evento_con_widget(p.raiz))
    assert not estado.ab
    p._tecla_espacio(evento_con_widget(p.deslizadores["gamma"].campo))  # escribiendo: la barra espaciadora no cuenta
    assert not estado.ab
    p.var_on.set(False)
    p._alternar_activo()
    assert not estado.activo_on and "desactivado" in p.lbl_aviso.cget("text")
    p._alternar_ab()  # con la app desactivada no hay nada que comparar
    assert not estado.ab


def test_ajuste_fuerte_banner_mantener_y_reversion(montaje):
    p, estado, ctl, reloj = montaje
    con_oscuro_editando(p, estado)
    p.deslizadores["gamma"]._pedir(3.5)
    assert visible(p.marco_fuerte) and "10 s" in p.lbl_fuerte.cget("text")
    reloj.t += 4
    p._tick()
    assert "6 s" in p.lbl_fuerte.cget("text")
    p._mantener()
    assert not visible(p.marco_fuerte) and estado.valor("gamma") == 3.5
    p.deslizadores["gamma"]._pedir(1.7)
    p.deslizadores["gamma"]._pedir(3.6)
    reloj.t += 11
    antes = ctl.rampas
    p._tick()
    assert estado.valor("gamma") == 1.7 and not visible(p.marco_fuerte) and ctl.rampas == antes + 1
    assert "deshizo" in p.lbl_aviso.cget("text")


def test_restablecer_y_deshacer(montaje):
    p, estado, ctl, reloj = montaje
    con_oscuro(p, estado)
    p._restablecer()
    assert estado.valor("gamma") == 1.0 and visible(p.btn_deshacer)
    p._deshacer()
    assert estado.valor("gamma") == 1.7 and not visible(p.btn_deshacer)
    p._restablecer()
    reloj.t += 11
    p._tick()
    assert not visible(p.btn_deshacer)


def test_modo_preciso_llega_a_los_deslizadores(montaje):
    p, estado, *_ = montaje
    p.var_preciso.set(True)
    p._preciso_cambiado()
    assert estado.preciso and all(d.preciso for d in p.deslizadores.values())
    p.refrescar()
    assert all(d.preciso for d in p.deslizadores.values())


def test_los_mensajes_caducan(montaje):
    p, _, _, reloj = montaje
    p.mensaje("hola", segundos=5)
    assert p.lbl_aviso.cget("text") == "hola"
    reloj.t += 6
    p._tick()
    assert p.lbl_aviso.cget("text") == ""


def test_confirmar_salida(montaje):
    p, estado, ctl, _ = montaje
    assert p.confirmar_salida() is True  # nada sin guardar: no pregunta
    con_oscuro_editando(p, estado)
    p.deslizadores["gamma"]._pedir(2.0)
    p.preguntar_guardar = lambda: None  # Cancelar
    assert p.confirmar_salida() is False and estado.sin_guardar()
    p.preguntar_guardar = lambda: True  # Guardar
    assert p.confirmar_salida() is True and not estado.sin_guardar() and ctl.persistencias == 1
    assert estado.conf.obtener("Oscuro").ajuste.r.gamma == 2.0
    p._editar()
    p.deslizadores["gamma"]._pedir(3.0)
    p.preguntar_guardar = lambda: False  # Descartar
    assert p.confirmar_salida() is True and not estado.sin_guardar() and estado.conf.obtener("Oscuro").ajuste.r.gamma == 2.0


def test_ocultar_mostrar_y_cerrar_con_la_x(montaje):
    p, _, ctl, _ = montaje
    p.mostrar()
    assert p.visible
    p.ocultar()
    assert not p.visible
    p.raiz.tk.call(p.raiz.protocol("WM_DELETE_WINDOW"))  # lo que hace la ✕
    assert ctl.ocultados == 1


def test_la_curva_y_el_margen_se_actualizan(montaje):
    p, estado, *_ = montaje
    con_oscuro_editando(p, estado)
    antes = p.lbl_margen.cget("text")
    assert "Margen de Windows" in antes and "de 50 %" in antes
    p.deslizadores["gamma"]._pedir(3.0)
    assert p.lbl_margen.cget("text") != antes


# --- Aspecto de la maqueta ---------------------------------------------------------------------------------
def test_la_ventana_no_tiene_barra_de_titulo_y_se_arrastra_desde_la_cabecera(montaje):
    p, *_ = montaje
    assert p.raiz.overrideredirect()  # sin barra de Windows: tampoco hay botón en la barra de tareas
    p.raiz.winfo_x, p.raiz.winfo_y = lambda: 100, lambda: 100  # la ventana está oculta: se fija la posición a mano
    p._arrastre_inicio(SimpleNamespace(x_root=300, y_root=200))
    p._arrastre_mover(SimpleNamespace(x_root=340, y_root=230))
    assert p.raiz.geometry().endswith("+140+130")


def test_la_pildora_de_activo_y_el_boton_ab_cambian_de_texto(montaje):
    p, estado, *_ = montaje
    con_oscuro(p, estado)
    assert p.btn_on.cget("text") == "Activo" and p.btn_ab.cget("text") == "A/B: viendo el ajuste"
    p._clic_activo()
    assert not estado.activo_on and p.btn_on.cget("text") == "Desactivado"
    p._clic_activo()
    p._alternar_ab()
    assert p.btn_ab.cget("text") == "A/B: viendo la pantalla normal"
    p._alternar_ab()
    assert p.btn_ab.cget("text") == "A/B: viendo el ajuste"


def test_los_perfiles_fijos_se_eligen_con_botones_en_vez_de_un_desplegable(montaje):
    p, estado, ctl, _ = montaje
    con_oscuro(p, estado)
    p._mirar(3)
    assert not visible(p.marco_fijos)
    p._clic_asignacion("fijo")
    assert visible(p.marco_fijos) and estado.asignacion("m-3") == "Oscuro"
    botones = [b for fila in p.marco_fijos.winfo_children() for b in fila.winfo_children()]
    assert [b.cget("text") for b in botones] == ["Normal", "Oscuro", "Código"]
    p._elegir_fijo("Código")
    assert estado.asignacion("m-3") == "Código" and ctl.persistencias == 2


def test_el_minimo_y_el_maximo_se_ven_siempre_bajo_cada_deslizador(montaje):
    p, *_ = montaje
    for nombre, d in p.deslizadores.items():
        par = escala.PARAMETROS[nombre]
        textos = [d.pista.itemcget(i, "text") for i in d.pista.find_all() if d.pista.type(i) == "text"]
        assert textos == [escala.formatear(nombre, par.minimo, con_unidad=True), escala.formatear(nombre, par.maximo, con_unidad=True)]


def test_la_temperatura_lleva_degradado_y_las_demas_pistas_no(montaje):
    p, *_ = montaje
    colores = lambda d: {d.pista.itemcget(i, "fill") for i in d.pista.find_all() if d.pista.type(i) == "line"}  # noqa: E731
    assert len(colores(p.deslizadores["temperatura"])) > 10
    assert len(colores(p.deslizadores["gamma"])) <= 3


def test_la_curva_es_azul_cuando_los_canales_son_iguales(ventana):
    g = GraficoCurva(ventana)
    g.dibujar(IDENTIDAD)
    assert trazos(g) == [widgets.CANAL["b"]]
    g.destroy()


def test_el_color_del_margen_avisa_cerca_del_limite():
    assert panel.color_margen(0.3) == widgets.ACENTO
    assert panel.color_margen(0.85) == widgets.AVISO_MARGEN
    assert panel.color_margen(0.97) == widgets.PELIGRO


def test_programas_ya_no_esta_en_el_panel_pero_abre_el_dialogo_con_los_procesos_abiertos(montaje):
    p, estado, ctl, _ = montaje
    llamadas = []
    p.abrir_dialogo_programas = lambda *args: llamadas.append(args)
    p.procesos_abiertos = lambda: ["juego.exe"]
    assert not hasattr(p, "btn_programas")  # «Programas…» está en Ajustes → General (y en la bandeja), no en el panel
    p.abrir_programas()
    raiz, est, abiertos, al_cambiar = llamadas[0]
    assert est is estado and abiertos() == ["juego.exe"] and al_cambiar == ctl.persistir


def test_el_boton_atajos_abre_el_dialogo_con_el_gestor_y_los_resultados(montaje):
    p, estado, ctl, _ = montaje
    llamadas = []
    p.abrir_dialogo_atajos = lambda *args: llamadas.append(args)
    ctl.gestor_atajos = "gestor-falso"
    ctl.resultados_atajos = {"x": 1}
    assert not hasattr(p, "btn_atajos")  # «Atajos…» ya no está en el panel: va en Ajustes
    p.abrir_atajos()
    raiz, est, gestor, al_cambiar, resultados = llamadas[0]
    assert est is estado and gestor == "gestor-falso" and al_cambiar == ctl.persistir and resultados() == {"x": 1}


def test_el_boton_atajos_sin_gestor_pasa_none(montaje):
    p, estado, ctl, _ = montaje
    llamadas = []
    p.abrir_dialogo_atajos = lambda *args: llamadas.append(args)
    p.abrir_atajos()
    assert llamadas[0][2] is None and llamadas[0][4]() == {}


def test_alternar_preciso_actua_como_la_casilla(montaje):
    p, estado, *_ = montaje
    p.alternar_preciso()
    assert estado.preciso and p.var_preciso.get() and all(d.preciso for d in p.deslizadores.values())
    p.alternar_preciso()
    assert not estado.preciso and not p.var_preciso.get()


# --- Repintado: refrescar no debe recrear lo que no cambia (I-13) ---------------------------------------------
def pestanas(p):
    return list(p.marco_pestanas.winfo_children())


def test_refrescar_no_recrea_las_pestanas_de_monitor(montaje):
    p, estado, _, _ = montaje
    antes = pestanas(p)
    p.refrescar()
    assert pestanas(p) == antes
    p.deslizadores["brillo"]._pedir(5.0)  # primer cambio con «Normal»: crea «Perfil 1» y refresca
    assert pestanas(p) == antes
    p._cambiar_activo(+1)
    p._mirar(3)
    assert pestanas(p) == antes


def test_las_pestanas_actualizadas_en_su_sitio_muestran_el_perfil_y_la_seleccion(montaje):
    p, estado, _, _ = montaje
    p._nuevo_perfil()
    p.deslizadores["brillo"]._pedir(5.0)
    subtitulos = [[w.cget("text") for w in t.winfo_children() if isinstance(w, tk.Label)] for t in pestanas(p)]
    assert [s[1] for s in subtitulos] == ["Perfil 1 (activo)"] * 3
    p._mirar(3)
    elegida = [t.borde for t in pestanas(p)]
    assert elegida[2] == widgets.ACENTO and elegida[0] != widgets.ACENTO
    assert pestanas(p)[2].fondo == widgets.PESTANA_ACTIVA and pestanas(p)[0].fondo == widgets.PESTANA
    for t in pestanas(p):  # el fondo de las etiquetas sigue al de su tarjeta
        assert all(w.cget("bg") == t.fondo for w in t.winfo_children() if isinstance(w, tk.Label))


def test_las_pestanas_se_recrean_si_cambia_la_lista_de_monitores(montaje):
    p, estado, _, _ = montaje
    antes = pestanas(p)
    estado.actualizar_monitores(MONS[:2])
    p.refrescar()
    despues = pestanas(p)
    assert len(despues) == 2 and not set(despues) & set(antes)
    estado.actualizar_monitores(MONS[:1])
    p.refrescar()
    assert not visible(p.marco_pestanas)
    estado.actualizar_monitores(MONS)
    p.refrescar()
    assert visible(p.marco_pestanas) and len(pestanas(p)) == 3


def test_refrescar_no_recrea_los_botones_de_perfil_fijo_pero_los_reestiliza(montaje):
    p, estado, _, _ = montaje
    con_oscuro(p, estado)
    p._mirar(3)
    p._clic_asignacion("fijo")
    botones = [b for fila in p.marco_fijos.winfo_children() for b in fila.winfo_children()]
    p.refrescar()
    assert [b for fila in p.marco_fijos.winfo_children() for b in fila.winfo_children()] == botones
    p._elegir_fijo("Código")
    ahora = [b for fila in p.marco_fijos.winfo_children() for b in fila.winfo_children()]
    assert ahora == botones
    assert [b._estilo for b in ahora] == ["chip", "chip", "activo"]
    p.preguntar_texto = lambda t, m, i: "Extra"
    p._guardar_como()
    assert "Extra" in [b.cget("text") for fila in p.marco_fijos.winfo_children() for b in fila.winfo_children()]


# --- La ventana no cambia de ancho con nombres largos (I-13) ---------------------------------------------------
NOMBRES_LARGOS = ("Muy oscuro", "Perfil para juegos oscuros", "W" * 40, "ñandú " * 6)


def ancho_pedido(p):
    p.raiz.update_idletasks()
    return p.raiz.winfo_reqwidth()


def test_un_nombre_de_perfil_largo_no_ensancha_la_ventana(montaje):
    p, estado, _, _ = montaje
    base = ancho_pedido(p)
    for nombre in NOMBRES_LARGOS:
        estado.conf.guardar(Perfil(nombre[:40].strip(), color.Ajuste.uniforme(0.0, 5.0, 1.5)))
        estado.cambiar_activo(nombre[:40].strip())
        p.refrescar()
        assert ancho_pedido(p) == base, nombre
        estado.fijar_monitor(3, nombre[:40].strip())
        p._mirar(3)
        assert ancho_pedido(p) == base, nombre
        p.refrescar()
        estado.fijar_monitor(3, None)
    p.var_on.set(False)  # «Desactivado» es el texto más ancho del botón de la cabecera
    p._alternar_activo()
    assert ancho_pedido(p) == base


def test_el_nombre_recortado_lleva_puntos_suspensivos_y_el_completo_sigue_en_el_estado(montaje):
    p, estado, _, _ = montaje
    largo = "W" * 40
    estado.conf.guardar(Perfil(largo, color.Ajuste.uniforme(0.0, 5.0, 1.5)))
    estado.cambiar_activo(largo)
    p.refrescar()
    titulo = p.lbl_editando.cget("text")
    assert titulo.startswith("Editando «") and titulo.endswith("…»") and largo not in titulo
    assert p.var_activo.get() == largo and p._texto_activo.get().endswith("…")
    estado.cambiar_activo("Oscuro")
    p.refrescar()
    assert p.lbl_editando.cget("text") == "Editando «Oscuro»" and p._texto_activo.get() == "Oscuro"


# --- Ajustes: el engranaje del panel (fase 7) ------------------------------------------------------------------------
def test_el_panel_tiene_un_engranaje_abajo_a_la_derecha_que_abre_ajustes(montaje):
    p, estado, ctl, _ = montaje
    assert visible(p.btn_ajustes) and p.btn_ajustes.master is p.fila_aviso
    llamadas = []
    p.abrir_dialogo_ajustes = lambda *args, **kw: llamadas.append((args, kw))
    p.btn_ajustes.invocar()
    (raiz, est, al_cambiar), kw = llamadas[0]
    assert est is estado and al_cambiar == ctl.persistir
    assert kw["version"] == __import__("vislumbra").__version__ and kw["ultimo"]() is None
    kw["al_resultado"]("algo")  # sin ``recordar_actualizacion`` en el controlador no pasa nada
    assert kw["abrir_atajos"] == p.abrir_atajos and kw["abrir_programas"] == p.abrir_programas


def test_ajustes_usa_lo_que_ofrece_el_controlador(montaje):
    p, estado, ctl, _ = montaje
    guardados = []
    ctl.version = "9.9.9"
    ctl.comprobar_actualizacion = lambda: "resultado"
    ctl.ultima_actualizacion = "el último"
    ctl.recordar_actualizacion = guardados.append
    llamadas = []
    p.abrir_dialogo_ajustes = lambda *args, **kw: llamadas.append(kw)
    p.abrir_ajustes()
    kw = llamadas[0]
    assert kw["version"] == "9.9.9" and kw["comprobar"]() == "resultado" and kw["ultimo"]() == "el último"
    kw["al_resultado"]("r")
    assert guardados == ["r"]
    abiertos = []
    p.abrir_dialogo_atajos = lambda *args: abiertos.append(args)
    kw["abrir_atajos"]()
    assert abiertos  # el botón de Atajos de Ajustes abre el diálogo de atajos de siempre


def test_el_engranaje_y_un_aviso_largo_no_cambian_el_tamano_de_la_ventana(montaje):
    p, *_ = montaje
    p.raiz.update_idletasks()
    ancho, alto = p.raiz.winfo_reqwidth(), p.raiz.winfo_reqheight()
    p.mensaje("Un aviso larguísimo que no cabe en una sola línea del panel y tendría que partirse. " * 3)
    p.raiz.update_idletasks()
    assert p.raiz.winfo_reqwidth() == ancho
    assert p.raiz.winfo_reqheight() >= alto  # un aviso largo puede crecer en alto, nunca en ancho


# --- Aviso de versión nueva en el engranaje (fase 8) ---------------------------------------------------------------
def test_el_engranaje_muestra_un_punto_cuando_hay_version_nueva(montaje):
    p, *_ = montaje
    assert p.btn_ajustes.insignia is False
    p.marcar_actualizacion("1.2.0")
    assert p.btn_ajustes.insignia is True
    p.marcar_actualizacion(None)
    assert p.btn_ajustes.insignia is False


def test_ajustes_se_abre_en_actualizaciones_si_hay_version_nueva(montaje):
    from vislumbra import actualizaciones as ac

    p, estado, ctl, _ = montaje
    llamadas = []
    p.abrir_dialogo_ajustes = lambda *args, **kw: llamadas.append(kw)
    p.abrir_ajustes()
    assert llamadas[-1]["seccion"] == "general"
    n = ac.Novedad("1.2.0", "2026-12-01", "x", ac.PAGINA_RELEASES)
    ctl.ultima_actualizacion = ac.Resultado(ac.NUEVA, "1.1.6", "1.2.0", ac.PAGINA_RELEASES, (n,))
    p.abrir_ajustes()
    assert llamadas[-1]["seccion"] == "actualizaciones"
    ctl.ultima_actualizacion = ac.Resultado(ac.AL_DIA, "1.2.0", "1.2.0", ac.PAGINA_RELEASES, (n,))
    p.abrir_ajustes()
    assert llamadas[-1]["seccion"] == "general"


def test_ajustes_recibe_del_controlador_lo_necesario_para_actualizar(montaje):
    p, estado, ctl, _ = montaje
    llamadas = []
    p.abrir_dialogo_ajustes = lambda *args, **kw: llamadas.append(kw)
    p.abrir_ajustes()
    kw = llamadas[0]
    assert "no está disponible" in kw["puede_actualizar"](object())  # sin soporte en el controlador: se dice, no se rompe
    assert kw["instalar"]("carpeta") is False and kw["carpeta_instalacion"] == ""
    ctl.puede_actualizar = lambda r: None
    ctl.preparar_actualizacion = lambda r, progreso, cancelado: "preparada"
    ctl.instalar_actualizacion = lambda carpeta: True
    ctl.carpeta_instalacion = "C:/Prueba"
    p.abrir_ajustes()
    kw = llamadas[1]
    assert kw["puede_actualizar"](1) is None and kw["preparar"](1, None, None) == "preparada" and kw["instalar"]("x") is True
    assert kw["carpeta_instalacion"] == "C:/Prueba"


# --- Barra de tareas, minimizar y primer plano (fase 9) --------------------------------------------------------------------
@pytest.fixture
def barra(montaje, monkeypatch):
    """El panel con las llamadas a Windows sustituidas por espías: no se muestra nada de verdad."""
    p, estado, ctl, reloj = montaje
    llamadas = []
    estado_ventana = {"minimizada": False, "descubierta": False}

    def espia(nombre, valor=True):
        def f(*args, **kw):
            llamadas.append(nombre)
            return valor
        return f

    en_barra = {"si": False}
    monkeypatch.setattr(panel.sistema, "poner_en_barra_de_tareas", lambda v: llamadas.append("barra") or en_barra.update(si=True) or True)
    monkeypatch.setattr(panel.sistema, "en_barra_de_tareas", lambda v: en_barra["si"])
    monkeypatch.setattr(panel.sistema, "traer_al_frente", espia("frente"))
    monkeypatch.setattr(panel.sistema, "minimizar", espia("minimizar"))
    monkeypatch.setattr(panel.sistema, "restaurar", lambda v: llamadas.append("restaurar") or estado_ventana.update(minimizada=False) or True)
    monkeypatch.setattr(panel.sistema, "esta_minimizada", lambda v: estado_ventana["minimizada"])
    monkeypatch.setattr(panel.sistema, "esta_descubierta", lambda v: estado_ventana["descubierta"])
    monkeypatch.setattr(panel.sistema, "redondear_ventana", espia("redondear"))
    yield p, llamadas, estado_ventana
    p.raiz.withdraw()


def test_el_panel_ya_no_es_siempre_encima(montaje):
    p, *_ = montaje
    assert not p.raiz.attributes("-topmost")


def test_la_cabecera_tiene_minimizar_ademas_de_cerrar(barra):
    p, llamadas, _ = barra
    assert p.btn_minimizar.winfo_manager() != ""
    p.btn_minimizar.invocar()
    assert llamadas == ["minimizar"]


def test_mostrar_pone_el_panel_en_la_barra_de_tareas_y_lo_trae_al_frente(barra):
    p, llamadas, _ = barra
    p.mostrar()
    assert p.visible and "barra" in llamadas and llamadas[-1] == "frente"
    assert llamadas.index("barra") < llamadas.index("frente")


def test_mostrar_con_el_panel_minimizado_lo_restaura(barra):
    p, llamadas, ventana = barra
    p.mostrar()
    ventana["minimizada"] = True
    llamadas.clear()
    p.mostrar()
    assert "restaurar" in llamadas and llamadas[-1] == "frente"


def test_cerrar_lo_manda_a_la_bandeja_y_deja_de_estar_visible(barra):
    p, *_ = barra
    p.mostrar()
    p.ocultar()
    assert not p.visible


def test_minimizar_lo_deja_en_la_barra_de_tareas_pero_no_oculto(barra):
    p, llamadas, ventana = barra
    p.mostrar()
    p.minimizar()
    ventana["minimizada"] = True
    assert p.visible and p.minimizada and llamadas.count("minimizar") == 1


def test_alternar_oculto_lo_muestra(barra):
    p, llamadas, _ = barra
    assert not p.visible
    p.alternar()
    assert p.visible and "frente" in llamadas


def test_alternar_con_el_panel_a_la_vista_lo_oculta(barra):
    p, llamadas, ventana = barra
    p.mostrar()
    ventana["descubierta"] = True
    p.alternar()
    assert not p.visible


def test_alternar_con_el_panel_tapado_por_otra_ventana_lo_trae_al_frente_en_vez_de_ocultarlo(barra):
    p, llamadas, ventana = barra
    p.mostrar()
    ventana["descubierta"] = False  # otra ventana lo tapa
    llamadas.clear()
    p.alternar()
    assert p.visible and llamadas[-1] == "frente"


def test_alternar_con_el_panel_minimizado_lo_restaura(barra):
    p, llamadas, ventana = barra
    p.mostrar()
    ventana["minimizada"] = True
    llamadas.clear()
    p.alternar()
    assert p.visible and "restaurar" in llamadas


def test_minimizado_el_panel_no_se_recoloca_al_cambiar_de_tamano(barra, monkeypatch):
    from types import SimpleNamespace

    p, _, ventana = barra
    p.mostrar()
    ventana["minimizada"] = True  # Windows lo lleva a (-32000, -32000): no hay que «corregirlo»
    monkeypatch.setattr(panel.sistema, "limitar_al_area", lambda *a: (_ for _ in ()).throw(AssertionError("no debe recolocarlo")))
    p._al_cambiar_tamano(SimpleNamespace(widget=p.raiz))


def test_el_panel_lleva_el_icono_de_la_app(montaje):
    p, *_ = montaje
    assert len(p._iconos) >= 1  # para la barra de tareas y Alt+Tab


# --- Mostrarlo ya pintado: no se ve cómo se dibuja (el panel aparece completo) ---------------------------------------------------
def test_al_mostrarlo_desde_la_bandeja_se_pinta_con_la_ventana_invisible_y_se_revela_ya_completa(barra):
    p, llamadas, ventana = barra
    alfa_al_pintar = []
    original = p.raiz.update

    def update_espiado():
        alfa_al_pintar.append(float(p.raiz.attributes("-alpha")))
        original()

    p.raiz.update = update_espiado
    try:
        assert not p.visible
        p.mostrar()
    finally:
        del p.raiz.update
    assert alfa_al_pintar and all(a == 0.0 for a in alfa_al_pintar)  # mientras Tk pinta, no se ve nada a medias
    assert float(p.raiz.attributes("-alpha")) == 1.0 and p.visible  # al terminar, aparece entera


def test_si_ya_estaba_visible_no_se_vuelve_a_ocultar_para_pintar(barra):
    p, llamadas, ventana = barra
    p.mostrar()
    alfas = []
    original = p.raiz.update
    p.raiz.update = lambda: (alfas.append(float(p.raiz.attributes("-alpha"))), original())
    try:
        p.mostrar()  # ya visible (por ejemplo, tapado por otra ventana): solo se trae al frente
        ventana["minimizada"] = True
        p.mostrar()  # minimizado: se restaura, sin pasar por la invisibilidad
    finally:
        del p.raiz.update
    assert alfas == [] and float(p.raiz.attributes("-alpha")) == 1.0


def test_ocultar_siempre_deja_la_ventana_con_su_opacidad_normal(barra):
    p, *_ = barra
    p.mostrar()
    p.ocultar()
    p.mostrar()
    p.ocultar()
    assert float(p.raiz.attributes("-alpha")) == 1.0


# --- Restaurarla desde minimizado (botón de la barra de tareas, Alt+Tab…): reaparece ya pintada ----------------------------------
def _dentro_de_tk(p, accion):
    """Ejecuta ``accion`` dentro de un callback de Tk, como en la app real (botón, cola, atajos). Minimizar con Win32 fuera de uno
    hace que Tk entre en Python con el GIL liberado y el intérprete se cierra de golpe: solo ocurre en pruebas."""
    resultado = []
    p.raiz.after(0, lambda: resultado.append(accion()))
    p.raiz.update()
    return resultado[0]


def test_minimizada_queda_invisible_y_al_restaurarla_se_pinta_antes_de_verse(montaje):
    p, *_ = montaje  # ventana de verdad: aquí se prueba el comportamiento real de Windows con Tk
    p.mostrar()
    p.raiz.update()
    try:
        assert _dentro_de_tk(p, lambda: panel.sistema.minimizar(p.raiz))  # como al minimizar desde cualquier sitio
        p.raiz.update()
        _dentro_de_tk(p, p._tick)  # la que hace el panel cada 250 ms
        assert p._invisible_minimizada and float(p.raiz.attributes("-alpha")) == 0.0
        alfa_al_pintar = []
        original = p.raiz.update

        def update_espiado():
            alfa_al_pintar.append(float(p.raiz.attributes("-alpha")))
            original()

        p.raiz.update = update_espiado
        try:
            # lo que hace Windows al pulsar el botón de la barra de tareas
            assert _dentro_de_tk(p, lambda: panel.sistema.restaurar(p.raiz))
        finally:
            del p.raiz.update
        assert alfa_al_pintar and all(a == 0.0 for a in alfa_al_pintar)  # mientras Tk pinta, no se ve nada a medias
        assert float(p.raiz.attributes("-alpha")) == 1.0 and not p._invisible_minimizada
    finally:
        p.ocultar()


def test_ocultar_una_minimizada_no_la_deja_invisible_para_siempre(montaje):
    p, *_ = montaje
    p.mostrar()
    p.raiz.update()
    _dentro_de_tk(p, lambda: panel.sistema.minimizar(p.raiz))
    _dentro_de_tk(p, p._tick)
    assert p._invisible_minimizada
    p.ocultar()
    p.raiz.update()
    assert float(p.raiz.attributes("-alpha")) == 1.0 and not p._invisible_minimizada
    p.mostrar()
    p.raiz.update()
    assert float(p.raiz.attributes("-alpha")) == 1.0 and p.visible
    p.ocultar()


# --- Casillas de encendido en las pestañas de monitor (fase 9) -----------------------------------------------------------------------
def pulsar_casilla(p, llave):
    p._casillas[llave][1]._pulsar(None)


def test_cada_pestana_tiene_su_casilla_marcada_abajo_a_la_derecha(montaje):
    p, *_ = montaje
    assert set(p._casillas) == {1, 2, 3} and all(v.get() for v, _ in p._casillas.values())
    info = p._casillas[1][1].place_info()
    assert info["anchor"] == "se" and float(info["relx"]) == 1.0 and float(info["rely"]) == 1.0  # no tapa el nombre


def test_pulsar_la_casilla_apaga_ese_monitor_sin_cambiar_el_que_se_edita(montaje):
    p, estado, ctl, _ = montaje
    pedidos = []
    ctl.poner_pantalla = lambda clave, encendida: pedidos.append((clave, encendida))
    estado.mirar(2)
    pulsar_casilla(p, 3)
    assert pedidos == [("m-3", False)] and estado.mirado == 2


def test_si_windows_no_deja_apagarlo_la_casilla_vuelve_y_se_avisa(montaje):
    p, _, ctl, _ = montaje
    ctl.poner_pantalla = lambda clave, encendida: "No se puede apagar la última pantalla activa."
    pulsar_casilla(p, 1)
    assert p._casillas[1][0].get() is True and "última" in p.lbl_aviso.cget("text")


def test_sin_soporte_del_controlador_no_se_apaga_nada(montaje):
    p, *_ = montaje  # el doble no tiene ``poner_pantalla``
    pulsar_casilla(p, 1)
    assert p._casillas[1][0].get() is True and "no está disponible" in p.lbl_aviso.cget("text")


def test_un_monitor_apagado_sigue_como_pestana_atenuada_y_se_enciende_con_su_casilla(montaje):
    p, estado, ctl, _ = montaje
    pedidos = []
    ctl.poner_pantalla = lambda clave, encendida: pedidos.append((clave, encendida))
    estado.actualizar_monitores(MONS[:2])
    estado.actualizar_apagadas([PestanaApagada("m-3", "LG HD")])
    p.refrescar()
    assert len(pestanas(p)) == 3 and set(p._casillas) == {1, 2, "m-3"}
    marco, lbl_titulo, lbl_sub = p._pestanas["m-3"]
    assert lbl_titulo.cget("text") == "Monitor 3" and lbl_sub.cget("text") == "apagado" and p._casillas["m-3"][0].get() is False  # conserva su nombre y su lugar
    estado.mirar(1)
    marco.event_generate("<Button-1>")  # pulsar la pestaña apagada no la elige para editar
    assert estado.mirado == 1
    pulsar_casilla(p, "m-3")
    assert pedidos == [("m-3", True)]


def test_la_ultima_pantalla_activa_tiene_la_casilla_oscurecida(montaje):
    p, estado, *_ = montaje
    estado.actualizar_monitores(MONS[:1])
    estado.actualizar_apagadas([PestanaApagada("m-2", "LG HD"), PestanaApagada("m-3", "Otra")])
    p.refrescar()
    assert visible(p.marco_pestanas)  # con un solo monitor activo pero apagados, siguen las pestañas
    assert p._casillas[1][1].cget("state") == "disabled" and p._casillas["m-2"][1].cget("state") == "normal"
    pedidos = []
    p.ctl.poner_pantalla = lambda clave, encendida: pedidos.append((clave, encendida))
    pulsar_casilla(p, 1)
    assert pedidos == []  # desactivada: no hace nada


def test_con_dos_activos_ninguna_casilla_esta_oscurecida(montaje):
    p, estado, *_ = montaje
    estado.actualizar_monitores(MONS[:2])
    p.refrescar()
    assert all(c.cget("state") == "normal" for _, c in p._casillas.values())


def test_refrescar_no_recrea_las_pestanas_con_apagados(montaje):
    p, estado, *_ = montaje
    estado.actualizar_monitores(MONS[:2])
    estado.actualizar_apagadas([PestanaApagada("m-3", "LG HD")])
    p.refrescar()
    antes = pestanas(p)
    p.refrescar()
    assert pestanas(p) == antes


def test_un_nombre_propio_muy_largo_se_recorta_en_la_pestana(montaje):
    p, estado, *_ = montaje
    estado.actualizar_monitores(MONS[:2])
    estado.actualizar_apagadas([PestanaApagada("m-3", "LG HD")])
    estado.renombrar_monitor("m-3", "W" * 24)
    p.refrescar()
    texto = p._pestanas["m-3"][1].cget("text")
    assert texto.endswith("…") and len(texto) < 24  # no cabe en 4 pestañas: se recorta (el nombre real no cambia)
    assert estado.nombre_visible("m-3") == "W" * 24


# --- Nombres y lugares fijos de los monitores; clic derecho → Renombrar --------------------------------------------------------------
def test_al_apagar_un_monitor_los_demas_conservan_su_nombre_y_el_apagado_su_lugar(montaje):
    p, estado, *_ = montaje
    assert [p._pestanas[n][1].cget("text") for n in (1, 2, 3)] == ["Monitor 1", "Monitor 2 · principal", "Monitor 3"]
    estado.actualizar_monitores([Mon(1, "m-1", True), Mon(2, "m-3")])  # se apaga el 2 (que era la principal): Windows renumera
    estado.actualizar_apagadas([PestanaApagada("m-2", "x")])
    p.refrescar()
    columnas = {w.grid_info()["column"]: w for w in p.marco_pestanas.winfo_children()}
    titulos = [next(h for h in columnas[c].winfo_children() if isinstance(h, tk.Label)).cget("text") for c in sorted(columnas)]
    assert titulos == ["Monitor 1 · principal", "Monitor 2", "Monitor 3"]  # el apagado sigue en el medio, con su nombre de siempre


def test_clic_derecho_en_una_pestana_ofrece_renombrar_y_guarda_el_nombre(montaje, monkeypatch):
    p, estado, ctl, _ = montaje
    menus = []

    class MenuFalso:
        def __init__(self, *a, **kw): self.items = []
        def add_command(self, label, command): self.items.append((label, command))
        def tk_popup(self, x, y): menus.append(self)
        def grab_release(self): pass

    monkeypatch.setattr(panel.tk, "Menu", MenuFalso)
    p._menu_monitor(SimpleNamespace(x_root=10, y_root=10), "m-1")
    assert [l for l, _ in menus[0].items] == ["Renombrar…"]  # sin nombre propio, no hay «Quitar nombre»
    p.preguntar_texto = lambda titulo, mensaje, inicial: "Principal izquierda"
    menus[0].items[0][1]()
    assert estado.nombre_visible("m-1") == "Principal izquierda" and ctl.persistencias >= 1
    assert p._pestanas[1][1].cget("text") == "Principal izquierda"  # la pestaña ya lo muestra
    p._menu_monitor(SimpleNamespace(x_root=10, y_root=10), "m-1")
    assert [l for l, _ in menus[1].items] == ["Renombrar…", "Quitar nombre"]
    menus[1].items[1][1]()
    assert estado.nombre_visible("m-1") == "Monitor 1" and not estado.tiene_nombre_propio("m-1")


def test_cancelar_el_dialogo_de_renombrar_no_cambia_nada(montaje):
    p, estado, ctl, _ = montaje
    p.preguntar_texto = lambda titulo, mensaje, inicial: None
    antes = ctl.persistencias
    p._renombrar_monitor("m-1")
    assert estado.nombre_visible("m-1") == "Monitor 1" and ctl.persistencias == antes


def test_un_nombre_repetido_se_rechaza_con_un_aviso(montaje):
    p, estado, *_ = montaje
    estado.renombrar_monitor("m-2", "Derecha")
    p._poner_nombre_monitor("m-1", "derecha")
    assert "ya hay otro monitor" in p.lbl_aviso.cget("text").lower() and not estado.tiene_nombre_propio("m-1")


def test_el_nombre_propio_tambien_se_ve_en_la_fila_del_monitor_que_se_edita(montaje):
    p, estado, *_ = montaje
    estado.renombrar_monitor("m-1", "Izquierda")
    estado.mirar(1)
    p.refrescar()
    assert p.lbl_monitor.cget("text") == "Izquierda"


# --- Casilla «Solo la principal» junto a «Activo» (apagado múltiple) ---------------------------------------------------------------------
def test_la_casilla_del_apagado_multiple_solo_se_ve_si_se_activo_en_avanzado(montaje):
    p, estado, *_ = montaje
    assert not visible(p.chk_multiple)  # desactivado por defecto
    estado.poner_apagado_multiple(True)
    p.refrescar()
    assert visible(p.chk_multiple) and p.chk_multiple.master is p.btn_on.master  # en la cabecera, junto a «Activo»
    estado.poner_apagado_multiple(False)
    p.refrescar()
    assert not visible(p.chk_multiple)


def test_la_casilla_va_marcada_mientras_haya_pantallas_apagadas(montaje):
    p, estado, *_ = montaje
    estado.poner_apagado_multiple(True)
    p.refrescar()
    assert p.var_multiple.get() is False
    estado.actualizar_monitores(MONS[:1])
    estado.actualizar_apagadas([PestanaApagada("m-2", "x"), PestanaApagada("m-3", "y")])
    p.refrescar()
    assert p.var_multiple.get() is True


def test_pulsar_la_casilla_pide_al_controlador_el_apagado_y_refleja_el_estado_real(montaje):
    p, estado, ctl, _ = montaje
    estado.poner_apagado_multiple(True)
    p.refrescar()
    llamadas = []
    ctl.alternar_apagado_multiple = lambda: llamadas.append(1)  # cuenta atrás: aún no hay nada apagado
    p.chk_multiple._pulsar(None)
    assert llamadas == [1] and p.var_multiple.get() is False  # sigue desmarcada hasta que se apague de verdad


def test_sin_soporte_del_controlador_la_casilla_avisa(montaje):
    p, estado, *_ = montaje
    estado.poner_apagado_multiple(True)
    p.refrescar()
    p.chk_multiple._pulsar(None)
    assert "no está disponible" in p.lbl_aviso.cget("text").lower()


def test_mostrar_la_casilla_no_ensancha_la_ventana_ni_el_nombre_largo_tampoco(montaje):
    p, estado, *_ = montaje
    sin_casilla = ancho_pedido(p)
    estado.poner_apagado_multiple(True)
    p.refrescar()
    base = ancho_pedido(p)
    assert base == sin_casilla  # aparece sin cambiar el ancho de la ventana
    estado.conf.guardar(Perfil("W" * 40, color.Ajuste.uniforme(0.0, 5.0, 1.5)))
    estado.cambiar_activo("W" * 40)
    p.refrescar()
    assert ancho_pedido(p) == base


def test_cerrar_ajustes_pone_al_dia_el_panel(montaje):
    p, estado, *_ = montaje
    p.abrir_dialogo_ajustes = lambda *a, **kw: estado.poner_apagado_multiple(True)  # el usuario la activa en Avanzado
    p.abrir_ajustes()
    assert visible(p.chk_multiple)


@pytest.mark.parametrize("escala", [1.0, 1.25, 1.5, 2.0])
def test_la_casilla_de_la_pestana_no_tapa_el_titulo(montaje, escala):
    """Antes la casilla (24 px de alto) tapaba por abajo el final de «Monitor 2 · principal»."""
    antes = widgets._ESCALA
    widgets._ESCALA = escala
    try:
        p, estado, _, _ = montaje
        p._estructura_pestanas = ()  # fuerza a crear las pestañas con esta escala
        p.refrescar()
        p.raiz.update_idletasks()
        for marco in pestanas(p):
            titulo, subtitulo = [w for w in marco.winfo_children() if isinstance(w, tk.Label)]
            casilla = [w for w in marco.winfo_children() if isinstance(w, widgets.Casilla)][0]
            # La ventana está oculta (sin geometría real): la casilla va abajo a la derecha y la tarjeta mide título + subtítulo,
            # así que la casilla solo queda bajo el título si no es más alta que la línea del subtítulo.
            assert casilla.winfo_reqheight() <= subtitulo.winfo_reqheight(), (escala, casilla.winfo_reqheight(), subtitulo.winfo_reqheight())
    finally:
        widgets._ESCALA = antes


def test_el_grafico_solo_se_repinta_si_cambia_la_forma(montaje):
    p, estado, _, _ = montaje
    g = p.grafico
    img = g._imagen
    p.refrescar()
    assert g._imagen is img  # misma forma: ni redibuja ni crea otra imagen
    p._nuevo_perfil()
    p.deslizadores["brillo"]._pedir(5.0)
    assert g._imagen is not img


@pytest.fixture
def area_grande(monkeypatch):
    """El área de trabajo de esta máquina no debe decidir las pruebas: una pantalla enorme (o una pequeña con ``monkeypatch`` propio)."""
    monkeypatch.setattr(panel.sistema, "area_de_trabajo", lambda: (0, 0, 6000, 6000))


# --- Tamaño de la interfaz: se reconstruye al cerrar Ajustes (fase 10, etapa 3) ---------------------------------------
def test_aplicar_tamano_sin_cambios_no_hace_nada(montaje, area_grande):
    p, estado, _, _ = montaje
    marco = p.marco
    assert p.aplicar_tamano() is False and p.marco is marco


def test_aplicar_tamano_reconstruye_con_la_escala_nueva_y_conserva_el_estado(montaje, area_grande):
    p, estado, _, _ = montaje
    antes = widgets._ESCALA
    try:
        base = widgets._ESCALA
        con_oscuro(p, estado)
        marco, ancho_100 = p.marco, widgets.px(10)
        estado.poner_tamano_interfaz(150)
        assert p.aplicar_tamano() is True
        assert p.marco is not marco and not marco.winfo_exists()
        assert widgets._ESCALA == pytest.approx(base * 1.5) and widgets.px(10) != ancho_100
        p.raiz.update_idletasks()
        assert p.var_activo.get() == "Oscuro" and len(pestanas(p)) == 3  # el perfil activo y las pestañas siguen ahí
        assert p.raiz.winfo_reqwidth() >= widgets.px(p.ANCHO) - 2
        assert float(p.raiz.attributes("-alpha")) == 1.0  # no queda invisible
        estado.poner_tamano_interfaz(100)
        assert p.aplicar_tamano() is True and widgets._ESCALA == pytest.approx(base)
    finally:
        widgets._ESCALA = antes


def test_cerrar_ajustes_aplica_el_tamano(montaje, area_grande):
    p, estado, _, _ = montaje
    antes = widgets._ESCALA
    try:
        p.abrir_dialogo_ajustes = lambda *a, **kw: estado.poner_tamano_interfaz(125)  # el diálogo cambia el ajuste y se cierra
        marco = p.marco
        p.abrir_ajustes()
        assert p.marco is not marco and p._tamano_aplicado == 125
    finally:
        widgets._ESCALA = antes


# --- Límite por pantalla y esquina agarrable ---------------------------------------------------------------------------
def test_porcentaje_arrastrado_conserva_proporciones_y_se_limita():
    f = widgets.porcentaje_arrastrado
    assert f(100, 500, 800, 0, 0, 70, 300) == 100
    assert f(100, 500, 800, 50, 80, 70, 300) == 110  # +10 % de ancho y de alto
    assert f(100, 500, 800, 50, 0, 70, 300) == 105  # media entre +10 % y 0 %
    assert f(100, 500, 800, -400, -700, 70, 300) == 70  # no baja del mínimo
    assert f(100, 500, 800, 900, 1400, 70, 150) == 150  # ni pasa del tope
    assert f(100, 500, 800, 13, 0, 70, 300, paso=1) == 101


def test_el_limite_de_tamano_depende_del_alto_de_la_pantalla(montaje, monkeypatch):
    p, estado, _, _ = montaje
    monkeypatch.setattr(panel.sistema, "area_de_trabajo", lambda: (0, 0, 6000, 6000))
    grande = p.limite_tamano()
    assert grande > 100
    monkeypatch.setattr(panel.sistema, "area_de_trabajo", lambda: (0, 0, 1920, 600))
    assert p.limite_tamano() == 100  # nunca por debajo de 100: lo de Windows siempre se permite
    por_unidad = p.raiz.winfo_reqheight() / (widgets.px(1000) / 1000)
    monkeypatch.setattr(panel.sistema, "area_de_trabajo", lambda: (0, 0, 1920, int(por_unidad * widgets.escala_windows() * 1.4) + 8))
    assert 130 <= p.limite_tamano() <= 140  # cabe 1,4 veces la escala de Windows


def test_un_tamano_mayor_que_la_pantalla_se_recorta_y_se_guarda_recortado(montaje, monkeypatch):
    p, estado, ctl, _ = montaje
    antes = widgets._ESCALA
    try:
        monkeypatch.setattr(panel.sistema, "area_de_trabajo", lambda: (0, 0, 6000, 6000))
        tope = p.limite_tamano()
        monkeypatch.setattr(p, "limite_tamano", lambda: 120)
        guardados = []
        ctl.persistir = lambda: guardados.append(estado.tamano_interfaz)
        estado.poner_tamano_interfaz(200)
        assert tope >= 120 and p.aplicar_tamano() is True
        assert estado.tamano_interfaz == 120 and p._tamano_aplicado == 120 and guardados == [120]
    finally:
        widgets._ESCALA = antes


def test_reducir_siempre_esta_permitido(montaje, area_grande):
    p, estado, _, _ = montaje
    antes = widgets._ESCALA
    try:
        estado.poner_tamano_interfaz(70)
        assert p.aplicar_tamano() is True and p._tamano_aplicado == 70
    finally:
        widgets._ESCALA = antes


def test_arrastrar_la_esquina_enseña_una_guia_y_reconstruye_una_vez_al_soltar(montaje, area_grande):
    p, estado, ctl, _ = montaje
    antes = widgets._ESCALA
    try:
        guardados = []
        ctl.persistir = lambda: guardados.append(estado.tamano_interfaz)
        ancho, alto = p.raiz.winfo_reqwidth(), p.raiz.winfo_reqheight()
        p.raiz.winfo_width = lambda: ancho
        p.raiz.winfo_height = lambda: alto
        assert p.agarre.winfo_manager() == "place"  # está puesto en la esquina
        marco = p.marco
        p._agarre_inicio(SimpleNamespace(x_root=1000, y_root=1000))
        p._agarre_mover(SimpleNamespace(x_root=1000 + ancho // 4, y_root=1000 + alto // 4))  # +25 %
        assert p._guia is not None and p._guia.winfo_exists()
        assert p.marco is marco and estado.tamano_interfaz == 100  # mientras se arrastra no se reconstruye nada
        p._agarre_mover(SimpleNamespace(x_root=1000 - ancho // 3, y_root=1000 - alto // 3))  # -33 %
        assert p._agarre_pct == 70  # no baja del mínimo
        p._agarre_mover(SimpleNamespace(x_root=1000 + ancho // 4, y_root=1000 + alto // 4))
        p._agarre_fin(None)
        assert p._guia is None and p._agarre_ini is None
        assert estado.tamano_interfaz == 125 and p._tamano_aplicado == 125 and p.marco is not marco
        assert guardados == [125]
        p._agarre_fin(None)  # soltar otra vez no hace nada
        p._agarre_mover(SimpleNamespace(x_root=5000, y_root=5000))
        assert estado.tamano_interfaz == 125 and p._guia is None and guardados == [125]
    finally:
        widgets._ESCALA = antes


def test_soltar_sin_mover_no_reconstruye_ni_guarda(montaje, area_grande):
    p, estado, ctl, _ = montaje
    guardados = []
    ctl.persistir = lambda: guardados.append(1)
    marco = p.marco
    p._agarre_inicio(SimpleNamespace(x_root=10, y_root=10))
    p._agarre_fin(None)
    assert p.marco is marco and guardados == []


@pytest.mark.parametrize("porcentaje", [100, 125, 150])
def test_entrar_y_salir_de_la_edicion_no_cambia_el_alto_de_la_ventana(montaje, area_grande, porcentaje):
    antes = widgets._ESCALA
    try:
        p, estado, _, _ = montaje
        estado.poner_tamano_interfaz(porcentaje)
        p.aplicar_tamano() if porcentaje != 100 else None  # se reconstruye a esa escala: los botones se miden con ella
        con_oscuro(p, estado)
        p.raiz.update_idletasks()
        gris = p.raiz.winfo_reqheight()
        p._editar()
        p.raiz.update_idletasks()
        assert abs(p.raiz.winfo_reqheight() - gris) <= 2  # la segunda línea no aparece ni desaparece (I-13)
        p._descartar()
        p.raiz.update_idletasks()
        assert abs(p.raiz.winfo_reqheight() - gris) <= 2
    finally:
        widgets._ESCALA = antes
