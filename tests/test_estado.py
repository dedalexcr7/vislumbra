# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.estado`` (modelo del panel, sin Tk ni pantalla)."""

from dataclasses import dataclass

import pytest

from vislumbra import color
from vislumbra.color import Ajuste, AjusteCanal
from vislumbra.estado import SEGUNDOS_CONFIRMACION, Estado, PestanaApagada
from vislumbra.perfiles import NORMAL, Configuracion, ErrorPerfil, Perfil, PerfilNoEncontrado


@dataclass(frozen=True)
class Mon:
    numero: int
    clave: str
    principal: bool = False


MONS = [Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")]


def configuracion():
    c = Configuracion()
    c.guardar(Perfil("Oscuro", Ajuste.uniforme(0.0, 7.5, 1.7)))
    c.guardar(Perfil("Código", Ajuste.uniforme(-20.0, 0.0, 1.0, 6000.0)))
    return c


@pytest.fixture
def e():
    return Estado(configuracion(), MONS)


def con_oscuro_activo():
    est = Estado(configuracion(), MONS)
    est.cambiar_activo("Oscuro")
    return est


# --- Monitor mirado y perfil editado --------------------------------------------------------------
def test_se_mira_el_monitor_principal_al_empezar(e):
    assert e.mirado == 2 and e.perfil_editado().es_normal


def test_el_perfil_editado_depende_del_monitor_mirado():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Código")
    est.mirar(1)
    assert est.perfil_editado().nombre == "Oscuro"
    est.mirar(3)
    assert est.perfil_editado().nombre == "Código"
    assert est.valor("brillo") == -20.0 and est.valor("temperatura") == 6000.0
    est.mirar(99)  # monitor inexistente: no cambia
    assert est.mirado == 3


def test_fijo_no_cambia_al_cambiar_el_activo():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Código")
    est.cambiar_activo("Normal")
    assert est.perfil_de_monitor(1).es_normal and est.perfil_de_monitor(3).nombre == "Código"
    est.fijar_monitor(3, None)
    assert est.perfil_de_monitor(3).es_normal


def test_pestanas_y_resumen():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Código")
    assert [(p.numero, p.perfil, p.fijo, p.principal) for p in est.pestanas()] == [
        (1, "Oscuro", False, False), (2, "Oscuro", False, True), (3, "Código", True, False)]
    assert est.resumen() == "«Oscuro» en los monitores 1 y 2 · «Código» en el 3"
    est.cambiar_activo("Normal")
    assert est.resumen() == "«Normal» en los monitores 1 y 2 · «Código» en el 3"
    assert Estado(configuracion(), MONS[:1]).resumen() == "«Normal» en el monitor 1"


def test_mover_activo_con_las_flechas_da_la_vuelta(e):
    assert [e.mover_activo(+1) for _ in range(4)] == ["Oscuro", "Código", NORMAL, "Oscuro"]
    assert e.mover_activo(-1) == NORMAL


# --- Rampas por monitor -------------------------------------------------------------------------------
def test_un_monitor_en_normal_no_recibe_rampa(e):
    assert e.rampas() == {1: None, 2: None, 3: None}


def test_editar_un_perfil_cambia_las_rampas_de_todos_los_monitores_que_lo_usan():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Código")
    antes = est.rampas()
    est.mirar(1)
    est.mover("gamma", 2.0)
    despues = est.rampas()
    assert despues[1] == despues[2] != antes[1]  # el 1 y el 2 usan «Oscuro»
    assert despues[3] == antes[3]  # el 3 tiene su perfil fijo
    assert despues[1] == color.construir_rampa_segura(Ajuste.uniforme(0.0, 7.5, 2.0))


def test_editar_el_perfil_fijo_de_un_monitor_no_toca_a_los_demas():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Código")
    est.mirar(3)
    antes = est.rampas()
    est.mover("brillo", -30.0)
    despues = est.rampas()
    assert despues[3] != antes[3] and despues[1] == antes[1] and despues[2] == antes[2]


def test_ab_y_activo_devuelven_las_rampas_originales():
    est = con_oscuro_activo()
    assert all(r is not None for r in est.rampas().values())
    assert est.alternar_ab() is True
    assert est.rampas() == {1: None, 2: None, 3: None}
    est.alternar_ab()
    assert all(r is not None for r in est.rampas().values())
    est.poner_activo(False)
    assert est.rampas() == {1: None, 2: None, 3: None}
    est.poner_activo(True)
    assert all(r is not None for r in est.rampas().values())


# --- Editar Normal ----------------------------------------------------------------------------------------
def test_mover_un_deslizador_con_normal_crea_perfil_n_y_lo_asigna(e):
    r = e.mover("gamma", 1.4)
    assert r.perfil_creado == "Perfil 1" and r.valor == 1.4
    assert e.activo == "Perfil 1" and e.perfil_editado().nombre == "Perfil 1"
    assert e.sin_guardar("Perfil 1") and e.nombres()[-1] == "Perfil 1"
    assert all(e.perfil_de_monitor(n).nombre == "Perfil 1" for n in (1, 2, 3))  # seguían al activo
    assert e.conf.nombres() == [NORMAL, "Oscuro", "Código"]  # nada guardado todavía
    assert e.rampas()[1] is not None


def test_si_el_monitor_era_fijo_a_normal_solo_el_pasa_a_perfil_n():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Normal")
    est.mirar(3)
    est.mover("brillo", 10.0)
    assert est.perfil_de_monitor(3).nombre == "Perfil 1" and est.activo == "Oscuro"
    assert est.asignacion("m-3") == "Perfil 1"


def test_mover_a_neutro_con_normal_no_crea_nada(e):
    r = e.mover("gamma", 1.0)
    assert r.perfil_creado is None and e.perfil_editado().es_normal and not e.sin_guardar()


def test_perfil_n_elige_un_nombre_libre(e):
    e.conf.guardar(Perfil("Perfil 1", Ajuste()))
    assert e.mover("brillo", 5.0).perfil_creado == "Perfil 2"


# --- Sin guardar, guardar, guardar como, descartar ---------------------------------------------------------
def test_los_cambios_quedan_sin_guardar_hasta_guardar():
    est = con_oscuro_activo()
    est.mover("gamma", 2.0)
    assert est.sin_guardar("Oscuro") and est.sin_guardar() and est.nombres_sin_guardar() == ["Oscuro"]
    assert est.conf.obtener("Oscuro").ajuste.r.gamma == 1.7  # lo guardado no cambió
    assert est.guardar() == "Oscuro"
    assert not est.sin_guardar() and est.conf.obtener("Oscuro").ajuste.r.gamma == 2.0


def test_volver_al_valor_guardado_quita_el_sin_guardar():
    est = con_oscuro_activo()
    est.mover("gamma", 2.0)
    est.mover("gamma", 1.7)
    assert not est.sin_guardar()


def test_descartar_devuelve_lo_guardado():
    est = con_oscuro_activo()
    est.mover("gamma", 2.0)
    est.descartar()
    assert not est.sin_guardar() and est.valor("gamma") == 1.7


def test_descartar_un_perfil_nuevo_lo_elimina_y_vuelve_a_normal(e):
    e.mover("gamma", 1.4)
    e.descartar()
    assert e.activo == NORMAL and e.nombres() == [NORMAL, "Oscuro", "Código"] and not e.sin_guardar()


def test_guardar_perfil_nuevo_lo_incorpora_a_la_configuracion(e):
    e.mover("gamma", 1.4)
    e.guardar()
    assert e.conf.existe("Perfil 1") and not e.sin_guardar()
    assert e.conf.obtener("Perfil 1").ajuste.r.gamma == 1.4


def test_guardar_todos_guarda_todos_los_perfiles_con_cambios():
    est = con_oscuro_activo()
    est.mover("gamma", 2.0)
    est.fijar_monitor(3, "Código")
    est.mirar(3)
    est.mover("brillo", -30.0)
    assert sorted(est.nombres_sin_guardar()) == ["Código", "Oscuro"]
    assert sorted(est.guardar_todos()) == ["Código", "Oscuro"]
    assert not est.sin_guardar() and est.conf.obtener("Oscuro").ajuste.r.gamma == 2.0
    assert est.conf.obtener("Código").ajuste.r.brillo == -30.0


def test_guardar_todos_incluye_los_perfiles_nuevos(e):
    e.mover("gamma", 1.4)
    assert e.guardar_todos() == ["Perfil 1"] and e.conf.existe("Perfil 1") and e.conf_persistible().perfil_activo == "Perfil 1"


def test_guardar_como_crea_otro_y_deja_el_original_en_lo_guardado():
    est = con_oscuro_activo()
    est.mover("gamma", 2.0)
    assert est.guardar_como("Variante") == "Variante"
    assert est.conf.obtener("Variante").ajuste.r.gamma == 2.0
    assert est.conf.obtener("Oscuro").ajuste.r.gamma == 1.7 and not est.sin_guardar()
    assert est.activo == "Variante"  # el monitor mirado seguía al activo


def test_guardar_como_desde_un_monitor_fijo_solo_cambia_ese_monitor():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Código")
    est.mirar(3)
    est.mover("brillo", -30.0)
    est.guardar_como("Código 2")
    assert est.asignacion("m-3") == "Código 2" and est.activo == "Oscuro"
    assert est.conf.obtener("Código").ajuste.r.brillo == -20.0


def test_guardar_como_desde_un_perfil_nuevo_no_deja_el_nuevo(e):
    e.mover("gamma", 1.4)
    e.guardar_como("Mío")
    assert e.nombres() == [NORMAL, "Oscuro", "Código", "Mío"] and e.activo == "Mío" and not e.sin_guardar()


@pytest.mark.parametrize("nombre", ["Oscuro", "oscuro", "", "Normal", "x" * 50])
def test_guardar_como_con_nombre_no_valido(nombre):
    est = con_oscuro_activo()
    est.mover("gamma", 2.0)
    with pytest.raises(ErrorPerfil):
        est.guardar_como(nombre)
    assert est.sin_guardar("Oscuro")


def test_no_se_puede_guardar_renombrar_ni_borrar_normal(e):
    for operacion in (e.guardar, e.borrar, lambda: e.renombrar("X")):
        with pytest.raises(ErrorPerfil, match="fijo"):
            operacion()


def test_renombrar_actualiza_activo_fijos_y_cambios_sin_guardar():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Oscuro")
    est.mover("gamma", 2.0)
    assert est.renombrar("Noche") == "Noche"
    assert est.activo == "Noche" and est.asignacion("m-3") == "Noche"
    assert est.sin_guardar("Noche") and est.valor("gamma") == 2.0
    assert "Oscuro" not in est.nombres() and est.conf.obtener("Noche").ajuste.r.gamma == 1.7


def test_renombrar_un_perfil_nuevo(e):
    e.mover("gamma", 1.4)
    e.renombrar("Cine")
    assert e.activo == "Cine" and e.sin_guardar("Cine") and e.nombres()[-1] == "Cine"
    with pytest.raises(ErrorPerfil, match="ya existe"):
        e.renombrar("código")


def test_borrar_pasa_los_fijos_a_activo_y_el_activo_a_normal():
    est = con_oscuro_activo()
    est.fijar_monitor(3, "Oscuro")
    assert est.borrar() == "Oscuro"
    assert est.activo == NORMAL and est.asignacion("m-3") is None
    assert est.conf.nombres() == [NORMAL, "Código"]


def test_conf_persistible_no_incluye_lo_que_no_esta_guardado(e):
    e.mover("gamma", 1.4)  # «Perfil 1» activo, sin guardar
    e.fijar_monitor(3, "Código")
    c = e.conf_persistible()
    assert c.perfil_activo == NORMAL and c.nombres() == [NORMAL, "Oscuro", "Código"]
    assert c.monitores["m-3"] == "Código"
    e.guardar()
    assert e.conf_persistible().perfil_activo == "Perfil 1"


# --- Vincular canales ----------------------------------------------------------------------------------------
def test_desvincular_permite_editar_un_canal_y_vincular_usa_el_visible():
    est = con_oscuro_activo()
    assert est.vincular(False) is True and not est.perfil_editado().vinculado
    est.poner_canal("b")
    est.mover("gamma", 1.2)
    a = est.perfil_editado().ajuste
    assert (a.r.gamma, a.g.gamma, a.b.gamma) == (1.7, 1.7, 1.2) and est.canales_distintos()
    assert est.valor("gamma") == 1.2  # canal visible
    est.poner_canal("r")
    assert est.valor("gamma") == 1.7
    est.poner_canal("b")
    assert est.vincular(True) is True
    a = est.perfil_editado().ajuste
    assert a.r == a.g == a.b and a.r.gamma == 1.2 and not est.canales_distintos()


def test_con_canales_vinculados_un_cambio_va_a_los_tres():
    est = con_oscuro_activo()
    est.mover("contraste", 12.0)
    a = est.perfil_editado().ajuste
    assert a.r == a.g == a.b and a.r.contraste == 12.0


def test_la_temperatura_es_global_aunque_los_canales_esten_desvinculados():
    est = con_oscuro_activo()
    est.vincular(False)
    est.poner_canal("g")
    est.mover("temperatura", 5000.0)
    assert est.perfil_editado().ajuste.temperatura == 5000.0 and est.valor("temperatura") == 5000.0


def test_vincular_no_hace_nada_en_normal_ni_si_ya_esta_igual(e):
    assert e.vincular(False) is False and e.perfil_editado().es_normal
    est = con_oscuro_activo()
    assert est.vincular(True) is False


# --- Tope ------------------------------------------------------------------------------------------------------
def test_un_movimiento_invalido_se_detiene_en_el_ultimo_valor_valido():
    est = Estado(configuracion(), MONS)
    est.cambiar_activo("Oscuro")
    est.mover("temperatura", 3300.0)  # 31 652 de desviación: válido, pero casi en el límite de Windows
    r = est.mover("brillo", -45.0)
    assert r.tope and "Windows" in r.tope
    assert -45.0 < r.valor < 0.0
    assert est.valor("brillo") == r.valor
    color.construir_rampa_segura(est.perfil_editado().ajuste)  # lo que quedó se puede aplicar
    # Un paso más allá del valor del tope también se rechaza
    mas = est.mover("brillo", r.valor - 1.0)
    assert mas.valor == pytest.approx(r.valor, abs=0.11)


def test_un_movimiento_valido_no_tiene_tope(e):
    r = e.mover("gamma", 2.5)
    assert r.tope is None and r.valor == 2.5


def test_los_valores_se_limitan_al_rango(e):
    assert e.mover("gamma", 99.0).valor <= 4.0
    assert e.mover("brillo", -5000.0).valor >= -100.0


def test_el_tope_no_crea_un_perfil_si_no_se_pudo_mover(e):
    # Desde Normal, un valor imposible se queda en el neutro y no crea nada.
    e.mover("brillo", 0.0)
    assert not e.sin_guardar() and e.nombres() == [NORMAL, "Oscuro", "Código"]


# --- Ajuste fuerte ------------------------------------------------------------------------------------------------
def test_un_ajuste_fuerte_se_deshace_a_los_10_s_si_no_se_confirma():
    est = con_oscuro_activo()
    est.mover("gamma", 2.5, ahora=0.0)
    assert est.pendiente is None  # 33 %: no es fuerte
    est.mover("gamma", 3.5, ahora=100.0)  # ~43 %
    assert est.pendiente is not None and est.segundos_restantes(104.0) == pytest.approx(6.0)
    assert est.vencer(109.0) is False
    assert est.vencer(100.0 + SEGUNDOS_CONFIRMACION) is True
    assert est.valor("gamma") == 2.5 and est.pendiente is None and "deshizo" in est.aviso


def test_mantener_confirma_el_ajuste_fuerte():
    est = con_oscuro_activo()
    est.mover("gamma", 3.5, ahora=0.0)
    est.mantener()
    assert est.pendiente is None and est.vencer(1000.0) is False and est.valor("gamma") == 3.5


def test_seguir_moviendo_con_ajuste_fuerte_renueva_el_plazo_sin_perder_el_original():
    est = con_oscuro_activo()
    est.mover("gamma", 3.5, ahora=0.0)
    est.mover("gamma", 3.6, ahora=8.0)
    assert est.vencer(12.0) is False
    assert est.vencer(18.0) is True and est.valor("gamma") == 1.7


def test_volver_a_un_valor_suave_cancela_la_confirmacion():
    est = con_oscuro_activo()
    est.mover("gamma", 3.5, ahora=0.0)
    est.mover("gamma", 2.0, ahora=1.0)
    assert est.pendiente is None


def test_ajuste_fuerte_desde_normal_vuelve_al_perfil_neutro_nuevo(e):
    e.mover("gamma", 3.6, ahora=0.0)
    assert e.pendiente is not None
    e.vencer(10.0)
    assert e.valor("gamma") == 1.0


def test_guardar_confirma_el_ajuste_fuerte():
    est = con_oscuro_activo()
    est.mover("gamma", 3.5, ahora=0.0)
    est.guardar()
    assert est.pendiente is None and est.conf.obtener("Oscuro").ajuste.r.gamma == 3.5


# --- Restablecer y deshacer -----------------------------------------------------------------------------------------
def test_restablecer_pone_neutro_y_se_puede_deshacer_durante_10_s():
    est = con_oscuro_activo()
    assert est.restablecer(ahora=0.0) is True
    assert est.valor("gamma") == 1.0 and est.valor("contraste") == 0.0 and est.sin_guardar("Oscuro")
    assert est.puede_deshacer(5.0) and not est.puede_deshacer(10.0)
    assert est.deshacer(5.0) is True
    assert est.valor("gamma") == 1.7 and not est.sin_guardar()
    assert est.deshacer(6.0) is False


def test_deshacer_fuera_de_plazo_no_hace_nada():
    est = con_oscuro_activo()
    est.restablecer(ahora=0.0)
    assert est.deshacer(11.0) is False and est.valor("gamma") == 1.0


def test_restablecer_en_normal_no_hace_nada(e):
    assert e.restablecer() is False


# --- Modo preciso y monitores nuevos -------------------------------------------------------------------------------------
def test_el_modo_preciso_es_un_interruptor_que_no_cambia_los_valores(e):
    e.mover("gamma", 1.7)
    antes = e.valores()
    e.preciso = True
    assert e.valores() == antes and e.preciso


def test_un_monitor_nuevo_sigue_al_perfil_activo():
    est = con_oscuro_activo()
    est.actualizar_monitores(MONS + [Mon(4, "m-4")])
    assert est.perfil_de_monitor(4).nombre == "Oscuro" and est.rampas()[4] is not None
    est.actualizar_monitores([MONS[0]])
    assert est.mirado == 1  # el mirado desapareció


def test_valores_devuelve_los_cuatro_parametros():
    est = con_oscuro_activo()
    assert est.valores() == {"brillo": 0.0, "contraste": 7.5, "gamma": 1.7, "temperatura": 6500.0}


# --- Perfil automático por programa --------------------------------------------------------------------------------
def con_programas():
    est = con_oscuro_activo()
    est.asociar_programa("juego.exe", "Código")
    est.asociar_programa(r"D:\Games\Otro.exe", "Normal")
    return est


def test_asociar_y_quitar_programas():
    est = con_programas()
    assert est.exes_vigilados() == {"juego.exe", "otro.exe"}
    assert est.perfil_de_programa("juego.exe") == "Código" and est.perfil_de_programa("nada.exe") is None
    est.quitar_programa("JUEGO")
    assert est.exes_vigilados() == {"otro.exe"}
    with pytest.raises(ErrorPerfil):
        est.asociar_programa("x.bat", "Oscuro")
    with pytest.raises(PerfilNoEncontrado):
        est.asociar_programa("x.exe", "Nada")


def test_al_abrirse_el_programa_se_activa_su_perfil_y_al_cerrarse_vuelve_el_de_antes():
    est = con_programas()
    assert est.set_automatico("Código") is True and est.activo == "Código" and est.automatico
    assert est.perfil_de_monitor(1).nombre == "Código"
    assert est.set_automatico(None) is True and est.activo == "Oscuro" and not est.automatico
    assert est.set_automatico(None) is False  # sin programa y sin automático: nada


def test_el_perfil_automatico_no_se_guarda_como_el_activo_del_usuario():
    est = con_programas()
    est.set_automatico("Código")
    assert est.conf_persistible().perfil_activo == "Oscuro"  # si el PC se apaga en mitad del juego
    assert [a.exe for a in est.conf_persistible().programas] == ["juego.exe", "otro.exe"]


def test_si_el_usuario_cambia_de_perfil_durante_el_programa_se_respeta_al_cerrarlo():
    est = con_programas()
    est.set_automatico("Código")
    est.cambiar_activo("Normal")  # a mano
    assert est.conf_persistible().perfil_activo == "Normal"
    assert est.set_automatico(None) is False and est.activo == "Normal" and not est.automatico


def test_dos_programas_a_la_vez_el_segundo_manda_y_al_cerrarlo_vuelve_el_primero():
    est = con_programas()
    est.set_automatico("Código")
    est.set_automatico("Normal")  # se abrió otro programa asociado a Normal
    assert est.activo == "Normal"
    est.set_automatico("Código")  # se cerró el segundo: manda el primero otra vez
    assert est.activo == "Código"
    est.set_automatico(None)
    assert est.activo == "Oscuro"  # el de antes de todo


def test_cambio_a_mano_y_luego_otro_programa_toma_la_eleccion_manual_como_la_de_antes():
    est = con_programas()
    est.set_automatico("Código")
    est.cambiar_activo("Oscuro")
    est.set_automatico("Normal")
    est.set_automatico(None)
    assert est.activo == "Oscuro"


def test_con_perfil_inexistente_no_hace_nada():
    est = con_oscuro_activo()
    assert est.set_automatico("NoExiste") is False and not est.automatico and est.activo == "Oscuro"


def test_si_el_perfil_de_antes_se_borro_mientras_tanto_se_vuelve_a_normal():
    est = con_programas()
    est.set_automatico("Código")
    est.cambiar_activo("Oscuro")
    est.borrar()  # se borra «Oscuro» (el de antes) estando editado
    est.cambiar_activo("Código")
    est._auto.aplicado = "Código"
    est.set_automatico(None)
    assert est.activo == "Normal"


def test_renombrar_y_borrar_un_perfil_arregla_los_programas_y_el_automatico():
    est = con_programas()
    est.set_automatico("Código")
    est.mirar(2)
    est.renombrar("Programar")  # «Código» es el que se ve (activo automático)
    assert est.activo == "Programar" and est.perfil_de_programa("juego.exe") == "Programar"
    est.set_automatico(None)
    assert est.activo == "Oscuro"
    est.cambiar_activo("Programar")
    est.borrar()
    assert est.perfil_de_programa("juego.exe") is None and est.exes_vigilados() == {"otro.exe"}


def test_los_programas_con_perfiles_sin_guardar_no_se_persisten(e):
    e.mover("gamma", 1.4)  # «Perfil 1», sin guardar
    e.asociar_programa("juego.exe", "Perfil 1")
    assert e.conf_persistible().programas == []
    e.guardar()
    assert [a.exe for a in e.conf_persistible().programas] == ["juego.exe"]


# --- Programas por monitor (alcance) ---------------------------------------------------------------------------------------
@dataclass(frozen=True)
class MonD:
    numero: int
    clave: str
    principal: bool = False
    dispositivo: str = ""


MONS_D = [MonD(1, "m-1", False, "D1"), MonD(2, "m-2", True, "D6"), MonD(3, "m-3", False, "D7")]


def con_todo_fijo():
    """El caso del autor: todos los monitores con perfil fijo y el principal con el activo."""
    est = Estado(configuracion(), MONS_D)
    est.cambiar_activo("Oscuro")
    est.fijar_monitor(1, "Código")
    est.fijar_monitor(3, "Normal")
    return est


def test_un_programa_con_alcance_ventana_solo_cambia_el_monitor_donde_esta():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Normal", "ventana")
    assert est.aplicar_programas(["juego.exe"], {"juego.exe": "D7"}) is True
    assert est.perfil_de_monitor(3).es_normal and est.perfil_de_monitor(1).nombre == "Código"
    est.asociar_programa("juego.exe", "Oscuro", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    assert est.perfil_de_monitor(1).nombre == "Oscuro" and est.perfil_de_monitor(2).nombre == "Oscuro"
    assert est.activo == "Oscuro" and not est.automatico  # no cambia el perfil activo
    assert est.descripcion_programas() == "juego.exe → «Oscuro» en el monitor 1"
    assert [(p.numero, p.perfil, p.programa) for p in est.pestanas()] == [(1, "Oscuro", "juego.exe"), (2, "Oscuro", None), (3, "Normal", None)]


def test_al_cerrarse_el_programa_el_monitor_vuelve_a_su_perfil_fijo():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    assert est.perfil_de_monitor(1).nombre == "Oscuro"
    assert est.aplicar_programas([], {}) is True
    assert est.perfil_de_monitor(1).nombre == "Código" and est.descripcion_programas() == ""
    assert est.aplicar_programas([], {}) is False  # sin cambios


def test_si_la_ventana_se_mueve_a_otro_monitor_el_perfil_la_sigue():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D7"})
    assert est.perfil_de_monitor(1).nombre == "Código" and est.perfil_de_monitor(3).nombre == "Oscuro"


def test_un_monitor_concreto_no_depende_de_donde_este_la_ventana():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "monitor:m-3")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    assert est.perfil_de_monitor(3).nombre == "Oscuro" and est.perfil_de_monitor(1).nombre == "Código"
    est.aplicar_programas(["juego.exe"], {})  # sin ventana visible: igual
    assert est.perfil_de_monitor(3).nombre == "Oscuro"


def test_un_monitor_concreto_que_no_esta_conectado_no_hace_nada():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "monitor:otro")
    assert est.aplicar_programas(["juego.exe"], {}) is False


def test_ventana_sin_saber_donde_esta_no_cambia_nada():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "ventana")
    assert est.aplicar_programas(["juego.exe"], {}) is False
    assert est.aplicar_programas(["juego.exe"], {"juego.exe": "D99"}) is False  # monitor desconocido


def test_sobre_un_mismo_monitor_manda_el_ultimo_que_se_abrio():
    est = con_todo_fijo()
    est.asociar_programa("a.exe", "Oscuro", "ventana")
    est.asociar_programa("b.exe", "Normal", "ventana")
    est.aplicar_programas(["a.exe", "b.exe"], {"a.exe": "D1", "b.exe": "D1"})
    assert est.perfil_de_monitor(1).es_normal
    est.aplicar_programas(["a.exe"], {"a.exe": "D1"})
    assert est.perfil_de_monitor(1).nombre == "Oscuro"


def test_dos_programas_en_monitores_distintos_cada_uno_el_suyo():
    est = con_todo_fijo()
    est.asociar_programa("a.exe", "Oscuro", "ventana")
    est.asociar_programa("b.exe", "Normal", "ventana")
    est.aplicar_programas(["a.exe", "b.exe"], {"a.exe": "D1", "b.exe": "D6"})
    assert est.perfil_de_monitor(1).nombre == "Oscuro" and est.perfil_de_monitor(2).es_normal


def test_los_alcances_se_combinan_con_el_perfil_activo_global():
    est = con_todo_fijo()
    est.asociar_programa("global.exe", "Código", "activo")
    est.asociar_programa("local.exe", "Normal", "ventana")
    est.aplicar_programas(["global.exe", "local.exe"], {"local.exe": "D7"})
    assert est.activo == "Código" and est.automatico and est.perfil_de_monitor(3).es_normal
    assert est.descripcion_programas() == "local.exe → «Normal» en el monitor 3 · global.exe → «Código»"
    est.aplicar_programas([], {})
    assert est.activo == "Oscuro" and est.perfil_de_monitor(3).es_normal is True  # el fijo de 3 es Normal


def test_las_sobreposiciones_no_se_guardan_ni_cambian_el_activo_guardado():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Normal", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    c = est.conf_persistible()
    assert c.perfil_activo == "Oscuro" and c.monitores["m-1"] == "Código"
    assert [(a.exe, a.perfil, a.alcance) for a in c.programas] == [("juego.exe", "Normal", "ventana")]


def test_editar_el_perfil_de_un_monitor_con_sobreposicion_edita_ese_perfil():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    est.mirar(1)
    assert est.perfil_editado().nombre == "Oscuro"
    est.mover("gamma", 2.0)
    assert est.valor("gamma") == 2.0 and est.sin_guardar("Oscuro")


def test_editar_un_monitor_con_sobreposicion_a_normal_crea_perfil_n_en_la_sobreposicion():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Normal", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    est.mirar(1)
    r = est.mover("gamma", 1.4)
    assert r.perfil_creado == "Perfil 1" and est.perfil_de_monitor(1).nombre == "Perfil 1"
    assert est.asignacion("m-1") == "Código" and est.activo == "Oscuro"  # lo demás sin tocar


def test_renombrar_o_borrar_un_perfil_arregla_las_sobreposiciones():
    est = con_todo_fijo()
    est.asociar_programa("juego.exe", "Oscuro", "ventana")
    est.aplicar_programas(["juego.exe"], {"juego.exe": "D1"})
    est.mirar(1)
    est.renombrar("Noche")
    assert est.perfil_de_monitor(1).nombre == "Noche" and est.programas[0].perfil == "Noche"
    est.borrar()
    assert est.perfil_de_monitor(1).nombre == "Código" and est.programas == []


def test_modificar_un_programa_sin_borrarlo():
    est = con_todo_fijo()
    est.asociar_programa("a.exe", "Oscuro", "ventana")
    est.asociar_programa("b.exe", "Código", "activo")
    assert est.modificar_programa("a.exe", "A2.EXE", "Normal", "monitor:m-3") == "a2.exe"
    assert [(a.exe, a.perfil, a.alcance) for a in est.programas] == [("a2.exe", "Normal", "monitor:m-3"), ("b.exe", "Código", "activo")]  # mismo sitio
    est.modificar_programa("b.exe", "b.exe", "Oscuro", "ventana")
    assert est.programas[1].perfil == "Oscuro" and est.programas[1].alcance == "ventana"
    with pytest.raises(ErrorPerfil, match="ya está"):
        est.modificar_programa("b.exe", "a2.exe", "Oscuro", "activo")
    with pytest.raises(ErrorPerfil, match="no está"):
        est.modificar_programa("nada.exe", "x.exe", "Oscuro", "activo")
    with pytest.raises(PerfilNoEncontrado):
        est.modificar_programa("b.exe", "b.exe", "Nada", "activo")
    with pytest.raises(ErrorPerfil):
        est.modificar_programa("b.exe", "malo.bat", "Oscuro", "activo")
    assert est.exes_con_ventana() == {"b.exe"}


# --- Atajos de teclado -----------------------------------------------------------------------------------------------------
def test_asignar_y_quitar_atajos_de_accion_y_de_perfil():
    from vislumbra.atajos import ErrorAtajo, parsear

    est = con_oscuro_activo()
    est.asignar_atajo(("accion", "preciso"), parsear("Ctrl+Alt+M"))
    est.asignar_atajo(("perfil", "código"), parsear("Ctrl+Alt+2"))  # sin distinguir mayúsculas: se guarda con su nombre
    est.asignar_atajo(("perfil", "Normal"), parsear("Ctrl+Alt+1"))  # Normal admite atajo
    assert est.atajos.perfiles["Código"].texto() == "Ctrl+Alt+2" and est.atajos.acciones["preciso"].texto() == "Ctrl+Alt+M"
    assert set(est.mapa_atajos()) >= {("accion", "siguiente"), ("perfil", "Código"), ("perfil", "Normal"), ("accion", "preciso")}
    est.asignar_atajo(("perfil", "Código"), None)
    assert "Código" not in est.atajos.perfiles
    with pytest.raises(ErrorAtajo, match="ya la usa «Siguiente perfil»"):
        est.asignar_atajo(("perfil", "Oscuro"), parsear("Ctrl+Alt+P"))
    with pytest.raises(ErrorAtajo, match="no quitar"):
        est.asignar_atajo(("accion", "emergencia"), None)
    with pytest.raises(PerfilNoEncontrado):
        est.asignar_atajo(("perfil", "Nada"), parsear("Ctrl+Alt+7"))
    with pytest.raises(ErrorAtajo):
        est.asignar_atajo(("cosa", "x"), parsear("Ctrl+Alt+7"))


def test_renombrar_y_borrar_un_perfil_arrastra_su_atajo():
    from vislumbra.atajos import parsear

    est = con_oscuro_activo()
    est.asignar_atajo(("perfil", "Oscuro"), parsear("Ctrl+Alt+2"))
    est.mirar(2)
    est.renombrar("Noche")
    assert list(est.atajos.perfiles) == ["Noche"] and est.conf_persistible().atajos.perfiles["Noche"].texto() == "Ctrl+Alt+2"
    est.borrar()
    assert est.atajos.perfiles == {}


def test_un_atajo_de_un_perfil_sin_guardar_no_se_persiste_ni_se_registra_hasta_guardarlo(e):
    from vislumbra.atajos import parsear

    e.mover("gamma", 1.4)  # «Perfil 1», sin guardar
    e.asignar_atajo(("perfil", "Perfil 1"), parsear("Ctrl+Alt+7"))
    assert ("perfil", "Perfil 1") in e.mapa_atajos() and "Perfil 1" not in e.conf_persistible().atajos.perfiles
    e.guardar()
    assert "Perfil 1" in e.conf_persistible().atajos.perfiles


def test_descartar_un_perfil_nuevo_quita_su_atajo(e):
    from vislumbra.atajos import parsear

    e.mover("gamma", 1.4)
    e.asignar_atajo(("perfil", "Perfil 1"), parsear("Ctrl+Alt+7"))
    e.descartar()
    assert e.atajos.perfiles == {}


def test_restaurar_atajos_y_aviso():
    from vislumbra.atajos import ErrorAtajo, parsear

    est = con_oscuro_activo()
    est.asignar_atajo(("accion", "siguiente"), parsear("Ctrl+Alt+F9"))
    est.asignar_atajo(("perfil", "Oscuro"), parsear("Ctrl+Alt+2"))
    assert est.restaurar_atajos() == [] and est.atajos.acciones["siguiente"].texto() == "Ctrl+Alt+P"
    assert "Oscuro" in est.atajos.perfiles  # los de perfil no se tocan
    est.poner_aviso_atajos("sonido")
    assert est.conf_persistible().atajos.aviso == "sonido"
    with pytest.raises(ErrorAtajo):
        est.poner_aviso_atajos("gritar")


def test_el_estado_no_modifica_los_atajos_de_la_configuracion_guardada_hasta_persistir():
    from vislumbra.atajos import parsear

    conf = configuracion()
    est = Estado(conf, MONS)
    est.asignar_atajo(("accion", "preciso"), parsear("Ctrl+Alt+M"))
    assert conf.atajos.acciones["preciso"] is None


def test_la_casilla_de_actualizaciones_se_hereda_se_cambia_y_se_persiste():
    c = configuracion()
    c.actualizaciones_al_abrir = True
    est = Estado(c, MONS)
    assert est.actualizaciones_al_abrir is True
    est.poner_actualizaciones_al_abrir(False)
    assert est.actualizaciones_al_abrir is False and c.actualizaciones_al_abrir is True  # lo guardado no cambia hasta persistir
    assert est.conf_persistible().actualizaciones_al_abrir is False
    est.poner_actualizaciones_al_abrir(True)
    assert est.conf_persistible().actualizaciones_al_abrir is True
    with pytest.raises(TypeError):
        est.poner_actualizaciones_al_abrir("si")


# --- Pantallas apagadas (fase 9) --------------------------------------------------------------------------------------------------
def test_con_un_monitor_y_ninguno_apagado_no_hay_pestanas():
    est = Estado(configuracion(), [Mon(1, "m-1", True)])
    assert not est.hay_pestanas
    est.actualizar_apagadas([PestanaApagada("m-2", "LG HD")])
    assert est.hay_pestanas  # hay que poder volver a encender el apagado


def test_las_pestanas_llevan_la_clave_de_su_monitor():
    est = Estado(configuracion(), [Mon(1, "m-1"), Mon(2, "m-2", True)])
    assert [p.clave for p in est.pestanas()] == ["m-1", "m-2"] and est.hay_pestanas


def test_un_apagado_no_cuenta_como_monitor_y_conserva_su_perfil_fijo():
    conf = configuracion()
    est = Estado(conf, [Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")])
    est.fijar_monitor(3, "Código")
    est.actualizar_monitores([Mon(1, "m-1"), Mon(2, "m-2", True)])  # el 3 se apaga
    est.actualizar_apagadas([PestanaApagada("m-3", "LG HD")])
    assert len(est.monitores) == 2 and [a.clave for a in est.apagadas] == ["m-3"]
    assert est.asignacion("m-3") == "Código"  # lo fijado sigue guardado
    est.actualizar_monitores([Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")])  # vuelve
    est.actualizar_apagadas([])
    assert est.perfil_de_monitor(3).nombre == "Código" and not est.apagadas


# --- Atajo de apagado múltiple (Ajustes → Avanzado) ---------------------------------------------------------------------------------
def test_el_atajo_de_apagado_multiple_solo_se_registra_si_esta_activado():
    est = Estado(configuracion(), [Mon(1, "m-1", True), Mon(2, "m-2")])
    assert est.apagado_multiple is False and ("accion", "apagado_multiple") not in est.mapa_atajos()
    assert ("accion", "emergencia") in est.mapa_atajos()  # los demás siguen igual
    est.poner_apagado_multiple(True)
    assert est.mapa_atajos()[("accion", "apagado_multiple")].texto() == "Ctrl+Alt+Shift+A"
    est.poner_apagado_multiple(False)
    assert ("accion", "apagado_multiple") not in est.mapa_atajos()


def test_el_ajuste_del_apagado_multiple_se_guarda_y_exige_un_booleano():
    est = Estado(configuracion(), [Mon(1, "m-1", True)])
    est.poner_apagado_multiple(True)
    assert est.conf_persistible().apagado_multiple is True
    with pytest.raises(TypeError):
        est.poner_apagado_multiple("sí")


def test_el_tamano_de_la_interfaz_se_guarda_y_solo_admite_valores_del_rango():
    est = Estado(configuracion(), [Mon(1, "m-1", True)])
    assert est.tamano_interfaz == 100
    est.poner_tamano_interfaz(93)  # cualquier valor del rango (se arrastra la esquina), no solo los de la lista
    assert est.conf_persistible().tamano_interfaz == 93
    est.poner_tamano_interfaz(150)
    for malo in (69, 301, True, "150", 120.5):
        with pytest.raises(ValueError):
            est.poner_tamano_interfaz(malo)
    assert est.tamano_interfaz == 150


# --- Nombres y lugares fijos de los monitores -----------------------------------------------------------------------------------------
def test_cada_monitor_tiene_un_numero_fijo_que_no_cambia_al_apagar_otro():
    est = Estado(configuracion(), [Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")])
    assert [est.numero_visible(c) for c in ("m-1", "m-2", "m-3")] == [1, 2, 3]
    est.actualizar_monitores([Mon(1, "m-1"), Mon(2, "m-3")])  # el «2» se apaga: Windows pasa el 3 a ser el 2
    est.actualizar_apagadas([PestanaApagada("m-2", "x")])
    assert est.nombre_visible("m-3") == "Monitor 3" and est.nombre_visible("m-2") == "Monitor 2" and est.numero_visible("m-1") == 1


def test_un_monitor_nuevo_recibe_el_primer_numero_libre():
    est = Estado(configuracion(), [Mon(1, "m-1"), Mon(2, "m-2")])
    est.actualizar_monitores([Mon(1, "m-1"), Mon(2, "m-2"), Mon(3, "m-9")])
    assert est.numero_visible("m-9") == 3


def test_renombrar_un_monitor_lo_guarda_y_con_texto_vacio_vuelve_al_de_siempre():
    est = Estado(configuracion(), [Mon(1, "m-1"), Mon(2, "m-2", True)])
    assert est.renombrar_monitor("m-2", "  Principal   derecha ") == "Principal derecha"  # espacios normalizados
    assert est.conf_persistible().monitores_visibles["m-2"] == {"numero": 2, "nombre": "Principal derecha"}
    assert est.renombrar_monitor("m-2", "") == "Monitor 2" and not est.tiene_nombre_propio("m-2")


def test_un_nombre_de_monitor_no_puede_repetirse_ni_ser_demasiado_largo():
    est = Estado(configuracion(), [Mon(1, "m-1"), Mon(2, "m-2", True)])
    est.renombrar_monitor("m-1", "Izquierda")
    with pytest.raises(ErrorPerfil, match="ya hay otro"):
        est.renombrar_monitor("m-2", "izquierda")
    with pytest.raises(ErrorPerfil, match="no puede pasar"):
        est.renombrar_monitor("m-2", "x" * 25)
    est.renombrar_monitor("m-1", "Izquierda")  # el mismo nombre en el mismo monitor no es un duplicado
    assert est.nombre_visible("m-1") == "Izquierda"


def test_los_nombres_y_lugares_se_leen_de_la_configuracion_guardada():
    conf = configuracion()
    conf.monitores_visibles = {"m-1": {"numero": 5, "nombre": "TV"}, "m-2": {"numero": 5, "nombre": ""}}  # número repetido
    est = Estado(conf, [Mon(1, "m-1"), Mon(2, "m-2", True)])
    assert est.nombre_visible("m-1") == "TV" and est.numero_visible("m-1") == 5
    assert est.numero_visible("m-2") != 5  # el repetido se reasigna


def test_el_resumen_y_los_programas_usan_los_nombres_propios():
    est = Estado(configuracion(), [Mon(1, "m-1"), Mon(2, "m-2", True), Mon(3, "m-3")])
    est.fijar_monitor(3, "Código")
    assert est.resumen() == "«Normal» en los monitores 1 y 2 · «Código» en el 3"  # sin nombres propios, como siempre
    est.renombrar_monitor("m-3", "TV")
    assert est.resumen() == "«Normal» en los monitores 1 y 2 · «Código» en TV"


# --- Edición opcional y arranque en «Normal» (fase 10, etapa 4) --------------------------------------------------
def test_el_perfil_activo_arranca_en_normal_aunque_se_guardara_otro():
    conf = configuracion()
    conf.perfil_activo = "Oscuro"
    est = Estado(conf, MONS)
    assert est.activo == NORMAL and est.perfil_editado().es_normal


def test_los_monitores_fijos_aplican_el_suyo_al_arrancar():
    conf = configuracion()
    conf.perfil_activo = "Oscuro"
    conf.monitores = {"m-3": "Código"}
    est = Estado(conf, MONS)
    assert est.activo == NORMAL
    assert est.perfil_de_monitor(1).es_normal and est.perfil_de_monitor(3).nombre == "Código"


def test_normal_no_se_puede_editar_y_no_se_edita_al_arrancar(e):
    assert e.editando is None and e.puede_editar() is False and e.editar() is False and e.editando is None


def test_nuevo_perfil_empieza_neutro_sin_guardar_y_en_edicion(e):
    nombre = e.nuevo_perfil()
    assert nombre == "Perfil 1" and e.editando == "perfil 1" and e.activo == "Perfil 1"
    assert e.perfil_editado().ajuste == Ajuste() and e.sin_guardar("Perfil 1")
    assert not e.conf.existe("Perfil 1")  # hasta pulsar Guardar no está en lo guardado
    assert e.puede_editar() is False  # ya se está editando


def test_editar_un_perfil_propio_y_guardarlo_sale_de_la_edicion():
    est = con_oscuro_activo()
    assert est.puede_editar() is True and est.editar() is True and est.editando == "oscuro"
    assert est.editar() is False  # ya editando
    est.mover("gamma", 2.0)
    assert est.sin_guardar("Oscuro")
    est.guardar()
    assert est.editando is None and not est.sin_guardar() and est.puede_editar() is True


def test_descartar_sale_de_la_edicion_y_un_perfil_nuevo_desaparece():
    est = Estado(configuracion(), MONS)
    est.nuevo_perfil()
    est.descartar()
    assert est.editando is None and est.activo == NORMAL and "Perfil 1" not in est.nombres()
    est2 = con_oscuro_activo()
    est2.editar()
    est2.mover("gamma", 2.0)
    est2.descartar()
    assert est2.editando is None and est2.perfil_editado().ajuste == Ajuste.uniforme(0.0, 7.5, 1.7)


def test_cambiar_de_perfil_monitor_o_asignacion_termina_la_edicion_y_conserva_lo_pendiente():
    est = con_oscuro_activo()
    est.editar()
    est.mover("gamma", 2.0)
    est.cambiar_activo("Código")
    assert est.editando is None and est.sin_guardar("Oscuro")  # lo pendiente no se pierde
    est.cambiar_activo("Oscuro")
    assert est.editando is None  # volver no reanuda la edición sola
    est.editar()
    est.mirar(3)
    assert est.editando == "oscuro"  # otro monitor que usa el mismo perfil: la edición sigue
    est.fijar_monitor(3, "Código")
    assert est.editando is None  # el monitor mirado pasa a otro perfil
    est2 = con_oscuro_activo()
    est2.editar()
    est2.fijar_monitor(2, "Código")  # el monitor mirado es el principal (2)
    assert est2.editando is None


def test_renombrar_no_saca_de_la_edicion_y_borrar_si():
    est = con_oscuro_activo()
    est.editar()
    est.renombrar("Noche")
    assert est.editando == "noche"
    est.borrar()
    assert est.editando is None and est.perfil_editado().es_normal


def test_el_cambio_automatico_por_programa_se_aplaza_mientras_se_edita_y_avisa():
    conf = configuracion()
    est = Estado(conf, MONS)
    est.asociar_programa("juego.exe", "Código")
    est.cambiar_activo("Oscuro")
    est.editar()
    assert est.aplicar_programas(["juego.exe"], {}) is False
    assert est.activo == "Oscuro" and est.aviso_aplazado is True and not est.automatico
    est.terminar_edicion()  # al terminar, el siguiente recuento lo aplica
    assert est.aplicar_programas(["juego.exe"], {}) is True
    assert est.activo == "Código" and est.aviso_aplazado is False


def test_sin_cambio_pendiente_no_hay_aviso_aunque_se_edite():
    est = con_oscuro_activo()
    est.editar()
    assert est.aplicar_programas([], {}) is False and est.aviso_aplazado is False


def test_normal_queda_siempre_neutro_aunque_se_intente_editar(e):
    assert e.editar() is False and e.vincular(False) is False and e.restablecer() is False
    assert e.perfil_editado().es_normal and e.perfil_editado().ajuste == Ajuste()
    assert all(r is None for r in e.rampas().values())  # nada llega a ninguna rampa
