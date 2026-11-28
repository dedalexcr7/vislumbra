# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.energia`` (incidencia I-14). No tocan la pantalla ni suspenden nada: los mensajes de
Windows se entregan a la ventana oculta a mano, con ``PostMessageW``."""

import queue
import threading

import pytest

from vislumbra import energia as en


# --- Función pura ---------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "mensaje, wparam, esperado",
    [
        (en.WM_POWERBROADCAST, en.PBT_APMSUSPEND, en.SUSPENDER),
        (en.WM_POWERBROADCAST, en.PBT_APMRESUMEAUTOMATIC, en.REANUDAR),
        (en.WM_POWERBROADCAST, en.PBT_APMRESUMESUSPEND, en.REANUDAR),
        (en.WM_POWERBROADCAST, 0x0A, None),  # PBT_APMPOWERSTATUSCHANGE: no interesa
        (en.WM_WTSSESSION_CHANGE, en.WTS_SESSION_LOCK, en.SESION_BLOQUEADA),
        (en.WM_WTSSESSION_CHANGE, en.WTS_SESSION_UNLOCK, en.SESION_DESBLOQUEADA),
        (en.WM_WTSSESSION_CHANGE, 0x01, None),
        (en.WM_DISPLAYCHANGE, 0, en.PANTALLAS),
        (0x0001, 0, None),
    ],
)
def test_traduccion_de_mensajes(mensaje, wparam, esperado):
    assert en.nombre_del_mensaje(mensaje, wparam) == esperado


# --- Ventana real, mensajes entregados a mano --------------------------------------------------------------
@pytest.fixture
def vigilante():
    cola: queue.Queue = queue.Queue()
    v = en.VigilanteEnergia(lambda nombre: cola.put((nombre, threading.current_thread().name)))
    assert v.iniciar(), v.error
    yield v, cola
    v.parar()


def test_la_ventana_oculta_recibe_los_avisos_y_los_entrega_desde_su_hilo(vigilante):
    v, cola = vigilante
    assert v.vivo
    for mensaje, wparam, esperado in (
        (en.WM_POWERBROADCAST, en.PBT_APMSUSPEND, en.SUSPENDER),
        (en.WM_POWERBROADCAST, en.PBT_APMRESUMEAUTOMATIC, en.REANUDAR),
        (en.WM_WTSSESSION_CHANGE, en.WTS_SESSION_UNLOCK, en.SESION_DESBLOQUEADA),
        (en.WM_DISPLAYCHANGE, 0, en.PANTALLAS),
    ):
        assert v.enviar_de_prueba(mensaje, wparam)
        assert cola.get(timeout=3) == (esperado, "vislumbra-energia")


def test_un_mensaje_que_no_interesa_no_avisa(vigilante):
    v, cola = vigilante
    v.enviar_de_prueba(en.WM_POWERBROADCAST, 0x0A)
    v.enviar_de_prueba(en.WM_DISPLAYCHANGE, 0)
    assert cola.get(timeout=3)[0] == en.PANTALLAS  # el primero se ignoró; el segundo llega
    assert cola.empty()


def test_un_fallo_de_quien_escucha_no_rompe_el_bucle():
    llegados = []

    def escucha(nombre):
        llegados.append(nombre)
        if len(llegados) == 1:
            raise RuntimeError("fallo del que escucha")

    v = en.VigilanteEnergia(escucha)
    assert v.iniciar()
    try:
        v.enviar_de_prueba(en.WM_DISPLAYCHANGE)
        v.enviar_de_prueba(en.WM_DISPLAYCHANGE)
        for _ in range(60):
            if len(llegados) == 2:
                break
            threading.Event().wait(0.05)
        assert llegados == [en.PANTALLAS, en.PANTALLAS] and v.vivo
    finally:
        v.parar()


def test_parar_termina_el_hilo_y_es_idempotente():
    v = en.VigilanteEnergia(lambda n: None)
    assert v.iniciar()
    hilo = v._hilo
    v.parar()
    assert not hilo.is_alive() and not v.vivo
    v.parar()  # una segunda vez no hace nada
    assert not v.enviar_de_prueba(en.WM_DISPLAYCHANGE)


def test_se_puede_crear_y_parar_varias_veces():
    for _ in range(3):
        v = en.VigilanteEnergia(lambda n: None)
        assert v.iniciar()
        v.parar()


def test_windows_acepta_los_avisos_opcionales_de_suspension_y_sesion(vigilante):
    v, _ = vigilante
    assert v.registro == {"suspension": True, "sesion": True}
