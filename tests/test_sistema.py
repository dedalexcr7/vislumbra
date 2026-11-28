# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.sistema`` con nombres aleatorios: no interfieren con una app abierta."""

import threading
import time
import uuid

import pytest

from vislumbra import sistema
from vislumbra.sistema import Evento, Mutex


@pytest.fixture
def nom():
    return sistema.nombres(rf"Local\VislumbraPrueba{uuid.uuid4().hex}")


def test_los_nombres_usan_el_prefijo_y_son_distintos():
    n = sistema.nombres()
    assert all(v.startswith("Local\\Vislumbra") for v in n.values())
    assert len(set(n.values())) == len(n) == 4


def test_instancia_unica_con_mutex(nom):
    primero = Mutex(nom["mutex"])
    segundo = Mutex(nom["mutex"])
    try:
        assert primero.ya_existia is False
        assert segundo.ya_existia is True
    finally:
        segundo.cerrar()
        primero.cerrar()
    tercero = Mutex(nom["mutex"])  # al cerrar todos, el nombre queda libre
    assert tercero.ya_existia is False
    tercero.cerrar()


def test_cerrar_dos_veces_no_falla(nom):
    m = Mutex(nom["mutex"])
    m.cerrar()
    m.cerrar()
    e = Evento(nom["mostrar"])
    e.cerrar()
    e.cerrar()


def test_abrir_un_evento_que_no_existe_da_none(nom):
    assert Evento.abrir(nom["mostrar"]) is None


def test_un_evento_con_nombre_se_activa_desde_otra_apertura(nom):
    dueno = Evento(nom["mostrar"])
    otro = Evento.abrir(nom["mostrar"])
    try:
        assert otro is not None
        assert sistema.esperar_alguno([dueno], 0) is None  # nadie lo activó
        otro.activar()
        assert sistema.esperar_alguno([dueno], 1000) == 0
        assert sistema.esperar_alguno([dueno], 0) is None  # reinicio automático
    finally:
        otro.cerrar()
        dueno.cerrar()


def test_esperar_alguno_devuelve_cual_se_activo(nom):
    eventos = [Evento(nom[k]) for k in ("mostrar", "desactivar", "peticion")]
    try:
        eventos[2].activar()
        assert sistema.esperar_alguno(eventos, 1000) == 2
        eventos[1].activar()
        assert sistema.esperar_alguno(eventos, 1000) == 1
    finally:
        for e in eventos:
            e.cerrar()


def test_esperar_se_despierta_desde_otro_hilo():
    e = Evento()  # sin nombre
    try:
        threading.Timer(0.1, e.activar).start()
        t0 = time.monotonic()
        assert sistema.esperar_alguno([e], 5000) == 0
        assert time.monotonic() - t0 < 2
    finally:
        e.cerrar()


def test_limpiar_un_evento_activado(nom):
    e = Evento(nom["peticion"])
    e.activar()
    e.limpiar()
    assert sistema.esperar_alguno([e], 0) is None
    e.cerrar()


def test_area_de_trabajo_tiene_sentido():
    izq, arriba, der, abajo = sistema.area_de_trabajo()
    assert der > izq and abajo > arriba


def test_colocar_abajo_a_la_derecha():
    assert sistema.colocar_abajo_derecha((0, 0, 1920, 1040), 400, 600, margen=10) == (1510, 430)
    # Si la ventana no cabe, se pega a la esquina superior izquierda del área.
    assert sistema.colocar_abajo_derecha((0, 0, 300, 300), 400, 600) == (0, 0)
    assert sistema.colocar_abajo_derecha((100, 50, 500, 450), 100, 100, margen=0) == (400, 350)


def test_redondear_ventana_no_falla_con_una_ventana_invalida():
    class Falsa:
        def wm_frame(self):
            raise RuntimeError("sin ventana")

    assert sistema.redondear_ventana(Falsa(), "#34332d") is False


def test_limitar_al_area_mueve_la_ventana_lo_justo():
    area = (0, 0, 1000, 800)
    assert sistema.limitar_al_area(100, 100, 300, 300, area) == (100, 100)  # ya cabe
    assert sistema.limitar_al_area(900, 100, 300, 300, area) == (700, 100)  # se sale por la derecha
    assert sistema.limitar_al_area(100, 700, 300, 300, area) == (100, 500)  # y por abajo
    assert sistema.limitar_al_area(-50, -20, 300, 300, area) == (0, 0)
    assert sistema.limitar_al_area(5, 5, 2000, 2000, area) == (0, 0)  # no cabe: manda la esquina superior izquierda


def test_menus_oscuros_devuelve_un_booleano_y_no_falla():
    assert isinstance(sistema.menus_oscuros(), bool)


# --- La ventana en la barra de tareas, minimizar y primer plano (ventanas reales, pero invisibles: alfa 0) ----------
@pytest.fixture
def ventana_real(raiz_tk):
    import tkinter as tk

    v = tk.Toplevel(raiz_tk)
    v.overrideredirect(True)  # como el panel: sin barra de título
    v.attributes("-alpha", 0.0)  # real pero invisible: la prueba no parpadea en la pantalla
    v.geometry("200x100+40+40")
    v.withdraw()
    yield v
    v.destroy()


def estilo_extendido(v):
    import ctypes

    f = ctypes.WinDLL("user32").GetWindowLongW
    f.argtypes = [ctypes.c_void_p, ctypes.c_int]
    f.restype = ctypes.c_long
    return f(ctypes.c_void_p(int(v.wm_frame(), 16)), -20) & 0xFFFFFFFF


def actualizar(raiz_tk, veces=5):
    for _ in range(veces):
        raiz_tk.update()


def test_poner_en_barra_de_tareas_cambia_el_estilo_de_la_ventana(ventana_real):
    assert not estilo_extendido(ventana_real) & 0x40000  # una ventana sin borde no es «ventana de aplicación»: sin botón en la barra
    assert sistema.en_barra_de_tareas(ventana_real) is False
    assert sistema.poner_en_barra_de_tareas(ventana_real) is True
    assert sistema.en_barra_de_tareas(ventana_real) is True
    despues = estilo_extendido(ventana_real)
    assert despues & 0x40000 and not despues & 0x80  # ahora es una ventana normal de la barra de tareas
    assert sistema.poner_en_barra_de_tareas(ventana_real) is True  # se puede repetir


def test_minimizar_y_restaurar_con_ventana_sin_borde(ventana_real, raiz_tk):
    sistema.poner_en_barra_de_tareas(ventana_real)
    ventana_real.deiconify()
    actualizar(raiz_tk)
    assert not sistema.esta_minimizada(ventana_real)
    assert sistema.restaurar(ventana_real) is False  # no estaba minimizada: no hace nada
    assert sistema.minimizar(ventana_real) is True
    actualizar(raiz_tk)
    assert sistema.esta_minimizada(ventana_real)
    assert sistema.restaurar(ventana_real) is True
    actualizar(raiz_tk)
    assert not sistema.esta_minimizada(ventana_real)


def test_una_ventana_oculta_no_esta_minimizada_ni_descubierta(ventana_real):
    assert not sistema.esta_minimizada(ventana_real) and not sistema.esta_descubierta(ventana_real)


def test_una_ventana_minimizada_no_esta_descubierta(ventana_real, raiz_tk):
    sistema.poner_en_barra_de_tareas(ventana_real)
    ventana_real.deiconify()
    actualizar(raiz_tk)
    sistema.minimizar(ventana_real)
    actualizar(raiz_tk)
    assert not sistema.esta_descubierta(ventana_real)


def test_traer_al_frente_no_la_deja_siempre_encima(ventana_real, raiz_tk):
    import time

    sistema.poner_en_barra_de_tareas(ventana_real)
    ventana_real.deiconify()
    assert sistema.traer_al_frente(ventana_real) is True
    fin = time.time() + 1.0
    while time.time() < fin:
        raiz_tk.update()
        time.sleep(0.02)
    assert not estilo_extendido(ventana_real) & 0x8  # WS_EX_TOPMOST quitado: solo se sube una vez y vuelve a su sitio
    assert not ventana_real.attributes("-topmost")


@pytest.mark.parametrize("funcion", ["poner_en_barra_de_tareas", "en_barra_de_tareas", "minimizar", "restaurar", "esta_minimizada", "esta_descubierta", "traer_al_frente"])
def test_con_algo_que_no_es_una_ventana_no_fallan(funcion):
    assert getattr(sistema, funcion)(None) is False
    assert getattr(sistema, funcion)(object()) is False


def test_el_identificador_de_aplicacion_se_puede_poner():
    assert sistema.id_de_aplicacion("Vislumbra.Prueba") is True
    assert sistema.id_de_aplicacion("") is False
    sistema.id_de_aplicacion()  # deja el normal
