# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.app`` con sesión, monitores y bandeja falsos: no tocan la pantalla.

Usan una ventana de Tk oculta, objetos del sistema con nombres aleatorios y la carpeta temporal
(nunca el ``%APPDATA%`` real). La cola se procesa a mano con ``_procesar_cola`` (sin ``mainloop``).
"""

import threading
import time
import uuid

import pytest

from pathlib import Path

from vislumbra import app as app_mod
from vislumbra import instalacion as instalacion_mod
from vislumbra import atajos, teclado
from vislumbra import color, display, perfiles, tray
from vislumbra.app import App
from vislumbra.color import Ajuste
from vislumbra.teclado import Resultado
from vislumbra.perfiles import Configuracion, Perfil

IDENTIDAD = color.rampa_identidad()


def monitores(n=3):
    return [
        display.Monitor(i, rf"\\.\PRUEBA{i}", "Adaptador de pruebas", None, i == 2, id_monitor=f"clave-{i}")
        for i in range(1, n + 1)
    ]


class SesionFalsa:
    def __init__(self, ms):
        self.monitores = list(ms)
        self.pantalla = {m.numero: list(IDENTIDAD) for m in ms}
        self.originales = {m.numero: list(IDENTIDAD) for m in ms}
        self.modificados = []
        self.cerrada = 0
        self.restauradas: list = []  # los ``solo`` con que se pidió ``restaurar``
        self.iniciada = False
        self.neutralizados: list = []
        self.fallo_neutra = False

    def iniciar(self):
        self.iniciada = True

    def cerrar(self):
        self.cerrada += 1
        for n in self.pantalla:
            self.pantalla[n] = list(self.originales[n])

    def restaurar(self, solo=None):
        self.restauradas.append(None if solo is None else list(solo))
        for n in (self.pantalla if solo is None else solo):
            self.pantalla[n] = list(self.originales[n])

    def originales_modificados(self):
        return self.modificados

    def original(self, numero):
        return list(self.originales[numero])

    def fijar_original(self, numero, rampa):
        self.originales[numero] = list(rampa)

    def partir_de_neutra(self, numeros):
        self.neutralizados = list(numeros)
        if self.fallo_neutra:
            raise display.ErrorPantalla("Windows no deja")
        for n in numeros:
            self.originales[n] = list(IDENTIDAD)
        self.modificados = [m for m in self.modificados if m.numero not in numeros]

    def aplicar_por_monitor(self, rampas):
        for n, r in rampas.items():
            self.pantalla[n] = list(self.originales[n] if r is None else r)
        return []


class ArranqueFalso:
    """«Iniciar con Windows» simulado: estas pruebas nunca tocan la carpeta Inicio real."""

    ErrorArranque = app_mod.arranque.ErrorArranque

    def __init__(self):
        self.activado = False
        self.falla = False
        self.apunta = True

    def esta_activado(self):
        return self.activado

    def apunta_a_algo_que_existe(self):
        return self.apunta

    def activar(self):
        if self.falla:
            raise self.ErrorArranque("no se pudo crear el acceso directo")
        self.activado = True

    def desactivar(self):
        self.activado = False


class PantallasFalsas:
    """Apagar y encender pantallas simulado: estas pruebas nunca tocan las pantallas de verdad."""

    def __init__(self):
        self.apagadas_: dict[str, object] = {}
        self.error = None  # el mensaje con el que falla la siguiente operación
        self.llamadas: list[tuple] = []
        self.al_cambiar = None  # lo que debe pasar con la lista de monitores (la pone el entorno)

    def apagadas(self):
        return list(self.apagadas_.values())

    def hay_pendientes(self):
        return bool(self.apagadas_)

    def apagar(self, gdi, clave, nombre):
        self.llamadas.append(("apagar", gdi, clave, nombre))
        if self.error:
            raise app_mod.pantallas.ErrorPantallas(self.error)
        self.apagadas_[clave] = app_mod.pantallas.Apagada(clave, gdi, nombre)
        if self.al_cambiar:
            self.al_cambiar()

    def encender(self, clave):
        self.llamadas.append(("encender", clave))
        if self.error:
            raise app_mod.pantallas.ErrorPantallas(self.error)
        self.apagadas_.pop(clave, None)
        if self.al_cambiar:
            self.al_cambiar()

    def encender_todo(self):
        self.llamadas.append(("encender_todo",))
        hubo = bool(self.apagadas_)
        self.apagadas_.clear()
        if hubo and self.al_cambiar:
            self.al_cambiar()
        return hubo


class GestorFalso:
    """Atajos globales simulados: nunca registran combinaciones de verdad."""

    vivo = True

    def __init__(self, al_atajo):
        self.al_atajo = al_atajo
        self.mapa: dict = {}
        self.aplicaciones = 0
        self.fallan: set = set()
        self.parado = False
        self.iniciado = False

    def iniciar(self):
        self.iniciado = True

    def aplicar(self, mapa, espera=2.0):
        self.mapa = dict(mapa)
        self.aplicaciones += 1
        return {k: (Resultado(False, 1409) if k in self.fallan else Resultado(True)) for k in mapa}

    def pausar(self, espera=2.0):
        pass

    def reanudar(self, espera=2.0):
        return {}

    def probar(self, comb, espera=2.0):
        return Resultado(True)

    def parar(self, espera=2.0):
        self.parado = True

    def pulsar(self, clave):
        """Lo que haría el hilo de atajos de Windows al pulsar la combinación."""
        self.al_atajo(clave)


class EnergiaFalsa:
    """Avisos de suspensión, sesión y pantallas simulados: ninguna ventana de Windows de verdad."""

    def __init__(self, al_evento):
        self.al_evento = al_evento
        self.iniciada = False
        self.parada = False
        self.registro = {"suspension": True, "sesion": True}

    def iniciar(self, espera=3.0):
        self.iniciada = True
        return True

    def parar(self, espera=2.0):
        self.parada = True

    @property
    def vivo(self):
        return self.iniciada and not self.parada

    def disparar(self, nombre):
        """Lo que haría Windows (desde el hilo de esa ventana)."""
        self.al_evento(nombre)


class Entorno:
    """Todo lo que hace falta para probar una ``App``."""

    def __init__(self, ventana, tmp_path, n_monitores=3, conf=None):
        self.ms = monitores(n_monitores)
        self.de_fabrica: dict[int, list[int]] = {}  # rampa que ya tiene puesta un monitor cuando una sesión nueva lo lee
        self.sesiones: list[SesionFalsa] = []
        self.prefijo = rf"Local\VislumbraPrueba{uuid.uuid4().hex}"
        self.ruta_config = tmp_path / "config.json"
        self.ruta_peticion = tmp_path / "peticion.txt"
        if conf is not None:
            perfiles.guardar_en(conf, self.ruta_config)
        self.ventana = ventana
        self.apps: list[App] = []
        self.arranque = ArranqueFalso()
        self.pantallas = PantallasFalsas()
        self.rampas_devueltas: list[tuple[str, list[int]]] = []  # (clave, rampa) devueltas a un monitor tras una sesión que murió
        self.identidades: list[list[str]] = []  # claves de los monitores a los que se les puso la rampa neutra al volver
        self.menu_inicio = ArranqueFalso()  # el acceso del menú Inicio tiene la misma interfaz: tampoco toca la carpeta real
        self.gestores: list[GestorFalso] = []
        self.procesos: frozenset[str] = frozenset()
        self.ventanas: dict[str, str] = {}
        self.listar_falla = False  # simula Windows sin poder enumerar pantallas (al reanudar)
        self.actualizacion = None  # lo que "devuelve GitHub" (un Resultado) o una excepción
        self.comprobaciones = 0
        # instalación falsa: una carpeta de verdad con el ayudante al lado, y las llamadas a descargar y lanzar anotadas
        self.carpeta_app = tmp_path / "Descargas" / "Vislumbra"
        self.carpeta_app.mkdir(parents=True)
        (self.carpeta_app / "Vislumbra.exe").write_bytes(b"MZ")
        (self.carpeta_app / "Actualizador.exe").write_bytes(b"MZ-ayudante")
        (self.carpeta_app / "vislumbra-cli.exe").write_bytes(b"MZ-cli")
        iconos = self.carpeta_app / "_internal" / "assets" / "iconos"
        iconos.mkdir(parents=True)
        for nombre in instalacion_mod.ICONOS:
            (iconos / nombre).write_bytes(b"png")
        self.instalacion = instalacion_mod.Instalacion(self.carpeta_app, "Vislumbra.exe", tmp_path / "temporal" / "Vislumbra-actualizacion")
        self.descargas, self.extracciones, self.lanzamientos = [], [], []
        self.descarga_falla: Exception | None = None
        self.lanzamiento_falla: OSError | None = None
        self.inicio_falla = 0  # cuántas sesiones nuevas fallan al iniciar
        self.activo_inicial = "Oscuro"  # la app arranca en «Normal» (fase 10): casi todas las pruebas parten de «Oscuro», puesto tras iniciar; ``None`` = sin tocar
        self.energias: list[EnergiaFalsa] = []

    def listar(self):
        if self.listar_falla:
            raise display.ErrorPantalla("Windows aún no enumera las pantallas.")
        return list(self.ms)

    def comprobar_actualizacion(self):
        """Sustituye a la petición a GitHub: las pruebas nunca tocan la red."""
        self.comprobaciones += 1
        if isinstance(self.actualizacion, BaseException):
            raise self.actualizacion
        return self.actualizacion

    def descargar(self, p, carpeta, progreso=None, cancelado=lambda: False):
        self.descargas.append((p, Path(carpeta)))
        if self.descarga_falla is not None:
            raise self.descarga_falla
        Path(carpeta).mkdir(parents=True, exist_ok=True)
        zip_ = Path(carpeta) / p.nombre
        zip_.write_bytes(b"zip-falso")
        if progreso:
            progreso(p.tamano // 2, p.tamano)
            progreso(p.tamano, p.tamano)
        return zip_

    def extraer(self, ruta_zip, destino):
        self.extracciones.append((Path(ruta_zip), Path(destino)))
        nueva = Path(destino) / "Vislumbra"
        nueva.mkdir(parents=True, exist_ok=True)
        (nueva / "Vislumbra.exe").write_bytes(b"MZ-nuevo")
        return nueva

    def lanzar_ayudante(self, orden):
        if self.lanzamiento_falla is not None:
            raise self.lanzamiento_falla
        self.lanzamientos.append(list(orden))

    def crear_energia(self, al_evento):
        e = EnergiaFalsa(al_evento)
        self.energias.append(e)
        return e

    @property
    def energia(self):
        return self.energias[-1]

    def crear_sesion(self, ms):
        s = SesionFalsa(ms)
        for n, r in self.de_fabrica.items():
            if n in s.pantalla:
                s.pantalla[n], s.originales[n] = list(r), list(r)
        if self.inicio_falla > 0:
            self.inicio_falla -= 1

            def falla():
                raise display.ErrorPantalla("no se pudo leer la rampa original")

            s.iniciar = falla
        self.sesiones.append(s)
        return s

    @property
    def sesion(self):
        return self.sesiones[-1]

    def leer(self, m):
        return list(self.sesion.pantalla[m.numero])

    def crear_gestor(self, al_atajo):
        g = GestorFalso(al_atajo)
        self.gestores.append(g)
        return g

    @property
    def gestor(self):
        return self.gestores[-1]

    def nueva(self, ventana=None, oculto=False):
        a = App(
            raiz=ventana or self.ventana, ruta_config=self.ruta_config, ruta_peticion_=self.ruta_peticion,
            listar=self.listar, leer=self.leer, crear_sesion=self.crear_sesion,
            prefijo_sistema=self.prefijo, con_bandeja=False, intervalo_vigilancia=0.05,
            oculto=oculto, arranque=self.arranque, menu_inicio=self.menu_inicio, gestor_pantallas=self.pantallas, leer_procesos=lambda: self.procesos, leer_ventanas=lambda exes: {k: v for k, v in self.ventanas.items() if k in exes},
            intervalo_procesos=0.05, crear_gestor=self.crear_gestor,
            crear_energia=self.crear_energia, cuenta_apagado=2, paso_cuenta_ms=20, restaurar_identidad=lambda ms: self.identidades.append([m.clave for m in ms]),
            restaurar_rampa=lambda m, r: self.rampas_devueltas.append((m.clave, list(r))), reintento_ms=20, espera_comprobacion_ms=20,
            comprobar_actualizacion=self.comprobar_actualizacion, espera_actualizacion_ms=20,
            instalacion=self.instalacion, descargar_paquete=self.descargar, extraer_paquete=self.extraer, lanzador_ayudante=self.lanzar_ayudante,
        )
        iniciar_real = a.iniciar

        def iniciar(*args, **kw):
            ok = iniciar_real(*args, **kw)
            if ok and self.activo_inicial and a.estado.activo != self.activo_inicial:
                a.estado.cambiar_activo(self.activo_inicial)
                a.panel.refrescar()
                a.rampas_cambiaron()
            return ok

        a.iniciar = iniciar
        self.apps.append(a)
        return a

    def cerrar(self):
        for a in self.apps:
            a._parar_todo()


def configuracion():
    c = Configuracion()
    c.guardar(Perfil("Oscuro", Ajuste.uniforme(0.0, 7.5, 1.7)))
    c.guardar(Perfil("Código", Ajuste.uniforme(-20.0, 0.0, 1.0, 6000.0)))
    c.perfil_activo = "Oscuro"
    return c


@pytest.fixture
def entorno(ventana, tmp_path):
    e = Entorno(ventana, tmp_path, conf=configuracion())
    yield e
    e.cerrar()


def esperar(condicion, segundos=3.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.01)
    return False


def procesar(app, hasta=lambda: True, segundos=3.0):
    """Procesa la cola de Tk a mano hasta que se cumpla ``hasta``."""
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        app._procesar_cola()
        app.raiz.update()  # también atiende los temporizadores de Tk (reintentos y comprobaciones)
        if hasta():
            return True
        time.sleep(0.01)
    return False


RAMPA_OSCURO = color.construir_rampa_segura(Ajuste.uniforme(0.0, 7.5, 1.7))


# --- Arranque ------------------------------------------------------------------------------------------------------
def test_al_arrancar_el_activo_es_normal_aunque_se_guardara_otro_y_se_muestra_el_panel(entorno):
    entorno.activo_inicial = None  # lo que se guardó («Oscuro») NO se restaura: se arranca en «Normal»
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.sesion.iniciada
    assert esperar(lambda: all(entorno.sesion.pantalla[n] == IDENTIDAD for n in (1, 2, 3)))
    assert a.estado.activo == "Normal" and a.panel.visible and a.aplicador.vivo
    assert hasattr(a.raiz, "winfo_exists") and a.panel.var_activo.get() == "Normal"


def test_al_arrancar_los_monitores_con_perfil_fijo_aplican_el_suyo(ventana, tmp_path):
    conf = configuracion()
    conf.monitores = {"clave-3": "Código"}
    e = Entorno(ventana, tmp_path, conf=conf)
    e.activo_inicial = None
    try:
        a = e.nueva()
        assert a.iniciar() is True
        assert esperar(lambda: e.sesion.pantalla[3] == RAMPA_CODIGO)
        assert e.sesion.pantalla[1] == IDENTIDAD and e.sesion.pantalla[2] == IDENTIDAD and a.estado.activo == "Normal"
    finally:
        e.cerrar()


def test_sin_configuracion_todo_empieza_en_normal_y_no_se_escribe_nada(ventana, tmp_path):
    e = Entorno(ventana, tmp_path)
    e.activo_inicial = None
    try:
        a = e.nueva()
        assert a.iniciar() is True
        time.sleep(0.2)
        assert a.estado.activo == "Normal" and all(r is None for r in a.estado.rampas().values())
        assert all(e.sesion.pantalla[n] == IDENTIDAD for n in (1, 2, 3))
    finally:
        e.cerrar()


def test_una_configuracion_danada_se_aparta_y_se_avisa(ventana, tmp_path):
    e = Entorno(ventana, tmp_path)
    e.activo_inicial = None
    e.ruta_config.write_text("esto no es json", encoding="utf-8")
    try:
        a = e.nueva()
        a.iniciar()
        assert a.estado.activo == "Normal" and len(a.avisos_arranque) == 1
        assert "no era válida" in a.panel.lbl_aviso.cget("text")
        assert list(tmp_path.glob("config.dañado-*.json"))
    finally:
        e.cerrar()


def test_un_monitor_con_rampa_original_modificada_se_avisa(entorno):
    original = entorno.nueva()
    original._crear_sesion = lambda ms: _con_modificado(entorno, ms)
    original.iniciar()
    assert "ya tenía una rampa modificada" in original.panel.lbl_aviso.cget("text")


def _con_modificado(entorno, ms):
    s = entorno.crear_sesion(ms)
    s.modificados = [ms[0]]
    return s


def test_sin_monitores_no_arranca_y_no_deja_nada_a_medias(entorno):
    entorno.ms = []
    a = entorno.nueva()
    with pytest.raises(display.MonitorNoEncontrado):
        a.iniciar()
    assert not app_mod.hay_app_abierta(entorno.prefijo)


# --- Instancia única, eventos y peticiones --------------------------------------------------------------------------------
def test_una_segunda_instancia_muestra_el_panel_de_la_primera_y_sale(entorno, ventana):
    a = entorno.nueva()
    a.iniciar()
    a.panel.ocultar()
    assert not a.panel.visible
    segunda = entorno.nueva()
    assert segunda.iniciar() is False  # no crea nada: no hay sesión ni hilos
    assert len(entorno.sesiones) == 1
    assert procesar(a, lambda: a.panel.visible)


def test_hay_app_abierta_mientras_esta_en_marcha_y_deja_de_haberla_al_cerrar(entorno):
    assert not app_mod.hay_app_abierta(entorno.prefijo)
    a = entorno.nueva()
    a.iniciar()
    assert app_mod.hay_app_abierta(entorno.prefijo)
    a._parar_todo()
    assert not app_mod.hay_app_abierta(entorno.prefijo)


def test_reset_desde_la_terminal_desactiva_la_app_y_suelta_la_pantalla(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    assert app_mod.pedir_desactivar(entorno.prefijo) is True
    assert procesar(a, lambda: not a.estado.activo_on)
    assert esperar(lambda: all(entorno.sesion.pantalla[n] == IDENTIDAD for n in (1, 2, 3)))
    assert "Desactivado por --reset" in a.panel.lbl_aviso.cget("text") and not a.panel.var_on.get()


def test_pedir_desactivar_sin_app_abierta_devuelve_false(entorno):
    assert app_mod.pedir_desactivar(entorno.prefijo) is False


def test_perfil_siguiente_desde_la_terminal(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert app_mod.pedir_perfil(app_mod.PETICION_SIGUIENTE, entorno.ruta_peticion, entorno.prefijo) is True
    assert procesar(a, lambda: a.estado.activo == "Código")
    assert not entorno.ruta_peticion.exists()  # la petición se borra al leerla
    assert perfiles.cargar(entorno.ruta_config)[0].perfil_activo == "Código"  # y el cambio se guarda
    assert esperar(lambda: entorno.sesion.pantalla[1] == color.construir_rampa_segura(Ajuste.uniforme(-20.0, 0.0, 1.0, 6000.0)))
    assert "Perfil cambiado desde la terminal" in a.panel.lbl_aviso.cget("text")


def test_perfil_por_nombre_desde_la_terminal_y_nombre_inexistente(entorno):
    a = entorno.nueva()
    a.iniciar()
    app_mod.pedir_perfil("perfil:Normal", entorno.ruta_peticion, entorno.prefijo)
    assert procesar(a, lambda: a.estado.activo == "Normal")
    app_mod.pedir_perfil("perfil:NoExiste", entorno.ruta_peticion, entorno.prefijo)
    assert procesar(a, lambda: "no existe" in a.panel.lbl_aviso.cget("text"))
    assert a.estado.activo == "Normal"
    app_mod.pedir_perfil("cualquier cosa", entorno.ruta_peticion, entorno.prefijo)
    assert procesar(a, lambda: "no reconocida" in a.panel.lbl_aviso.cget("text"))


def test_pedir_perfil_sin_app_abierta_no_escribe_nada(entorno):
    assert app_mod.pedir_perfil("siguiente", entorno.ruta_peticion, entorno.prefijo) is False
    assert not entorno.ruta_peticion.exists()


# --- Bandeja ----------------------------------------------------------------------------------------------------------------------
def test_acciones_de_la_bandeja(entorno):
    a = entorno.nueva()
    a.iniciar()
    a._atender_bandeja(tray.SIGUIENTE, None)
    assert a.estado.activo == "Código"
    a._atender_bandeja(tray.PERFIL, "Oscuro")
    assert a.estado.activo == "Oscuro"
    a._atender_bandeja(tray.COMPARAR, None)
    assert a.estado.ab and a._info.ab
    a._atender_bandeja(tray.COMPARAR, None)
    a._atender_bandeja(tray.ALTERNAR_ACTIVO, None)
    assert not a.estado.activo_on and not a._info.activo_on
    a._atender_bandeja(tray.COMPARAR, None)  # desactivado: no hay nada que comparar
    assert not a.estado.ab
    a._atender_bandeja(tray.PERFIL, "NoExiste")
    assert "no existe" in a.panel.lbl_aviso.cget("text")
    a._atender_bandeja(tray.MOSTRAR_OCULTAR, None)
    assert not a.panel.visible
    a._atender_bandeja(tray.MOSTRAR_OCULTAR, None)
    assert a.panel.visible


def test_las_acciones_de_la_bandeja_pasan_por_la_cola(entorno):
    a = entorno.nueva()
    a.iniciar()
    a._accion_de_bandeja(tray.SIGUIENTE, None)  # lo que haría el hilo de pystray
    assert a.estado.activo == "Oscuro"  # aún no se ha procesado
    assert procesar(a, lambda: a.estado.activo == "Código")


def test_la_info_de_la_bandeja_refleja_los_monitores_y_perfiles(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a._info.grupos == (("Oscuro", (1, 2, 3)),) and a._info.perfiles == ("Normal", "Oscuro", "Código")
    assert tray.texto_emergente(a._info) == "Vislumbra · activo · Oscuro (1, 2, 3)"


# --- Avisos del hilo aplicador --------------------------------------------------------------------------------------------------
def test_avisos_del_aplicador_se_muestran_en_el_panel(entorno):
    a = entorno.nueva()
    a.iniciar()
    a._atender_aviso(Aviso("rechazo", "Windows ha rechazado la rampa.", (1,)))
    assert "Windows no aceptó la rampa: Windows ha rechazado" in a.panel.lbl_aviso.cget("text")
    a._atender_aviso(Aviso("conflicto", "Algo cambia la rampa del monitor 1.", (1,)))
    assert "Algo cambia" in a.panel.lbl_aviso.cget("text")
    a._atender_aviso(Aviso("aplicado", monitores=(1,)))
    a._atender_aviso(Aviso("lectura", "no coincide"))
    assert a.panel.lbl_aviso.cget("text") == "no coincide"


Aviso = app_mod.Aviso


def test_si_otro_programa_cambia_la_rampa_la_app_la_vuelve_a_aplicar(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    entorno.sesion.pantalla[1] = list(IDENTIDAD)  # un juego la reinicia
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)


def test_cambio_en_la_lista_de_monitores_recrea_la_sesion(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    primera = entorno.sesion
    entorno.ms = monitores(2)  # se desconectó el tercero
    assert procesar(a, lambda: len(entorno.sesiones) == 2)
    assert primera.cerrada >= 1 and entorno.sesion is not primera and entorno.sesion.iniciada
    assert [m.numero for m in a.estado.monitores] == [1, 2] and a.aplicador.vivo
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    assert "Cambió la lista de monitores" in a.panel.lbl_aviso.cget("text")


def test_si_se_quedan_sin_monitores_la_app_se_pone_en_pausa(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.ms = []
    assert procesar(a, lambda: "en pausa" in a.panel.lbl_aviso.cget("text"))


# --- I-14: la app se recupera tras suspender, bloquear la sesión o cambiar las pantallas ------------------------------------
def test_sin_monitores_reintenta_solo_y_vuelve_a_aplicar_cuando_aparecen(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.ms = []
    assert procesar(a, lambda: "en pausa" in a.panel.lbl_aviso.cget("text"))
    assert not a.aplicador.vivo  # el aplicador se detiene al cambiar la lista y no se reinicia hasta que haya monitores
    entorno.ms = monitores(3)  # Windows termina de enumerar las pantallas tras reanudar
    assert procesar(a, lambda: a.aplicador.vivo and len(entorno.sesiones) == 2)
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    assert [m.numero for m in a.estado.monitores] == [1, 2, 3]


def test_si_no_se_pueden_enumerar_las_pantallas_se_sigue_reintentando(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.listar_falla = True
    a._atender_aviso(app_mod.Aviso("monitores", "Cambió la lista de monitores."))
    texto = a.panel.lbl_aviso.cget("text")
    assert "No se pudo" in texto and "reintent" in texto
    assert not a.aplicador.vivo
    entorno.listar_falla = False
    assert procesar(a, lambda: a.aplicador.vivo and len(entorno.sesiones) >= 2)
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)


def test_si_la_sesion_nueva_no_arranca_se_reintenta_y_no_se_deja_nada_a_medias(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.inicio_falla = 2  # dos intentos fallan al leer la rampa original; el tercero va bien
    a._atender_aviso(app_mod.Aviso("monitores", "Cambió la lista de monitores."))
    assert procesar(a, lambda: a.aplicador.vivo and len(entorno.sesiones) == 4)
    assert entorno.sesiones[1].cerrada >= 1 and entorno.sesiones[2].cerrada >= 1  # las fallidas se cierran
    assert entorno.sesion.iniciada and esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)


def test_cerrar_la_app_cancela_el_reintento_pendiente(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.ms = []
    assert procesar(a, lambda: "en pausa" in a.panel.lbl_aviso.cget("text"))
    a._parar_todo()
    assert a._reintento is None
    antes = len(entorno.sesiones)
    time.sleep(0.1)
    entorno.ms = monitores(3)
    time.sleep(0.1)
    assert len(entorno.sesiones) == antes  # nada se recrea tras cerrar


def test_la_app_escucha_los_avisos_de_energia_y_los_para_al_cerrar(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert entorno.energia.iniciada and entorno.energia.vivo
    a._parar_todo()
    assert entorno.energia.parada


def test_al_reanudar_se_vuelven_a_registrar_los_atajos_y_se_comprueba_el_aplicador(entorno):
    a = entorno.nueva()
    a.iniciar()
    registros = entorno.gestor.aplicaciones
    entorno.energia.disparar("reanudar")
    assert procesar(a, lambda: entorno.gestor.aplicaciones > registros)


def test_al_reanudar_con_el_aplicador_parado_se_recrea_la_sesion(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.aplicador.parar()  # lo que dejaría un fallo al reanudar
    assert not a.aplicador.vivo
    entorno.energia.disparar("reanudar")
    assert procesar(a, lambda: a.aplicador.vivo and len(entorno.sesiones) == 2)
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)


def test_al_reanudar_con_el_hilo_de_atajos_muerto_se_crea_otro(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.gestor.vivo = False
    entorno.energia.disparar("sesion_desbloqueada")
    assert procesar(a, lambda: len(entorno.gestores) == 2)
    assert entorno.gestor.iniciado and entorno.gestor.aplicaciones >= 1


def test_varios_avisos_seguidos_se_resumen_en_una_sola_comprobacion(entorno):
    a = entorno.nueva()
    a.iniciar()
    llamadas = []
    original = a._comprobar_tras_evento
    a._comprobar_tras_evento = lambda: (llamadas.append(1), original())
    for nombre in ("reanudar", "reanudar", "pantallas", "sesion_desbloqueada"):
        entorno.energia.disparar(nombre)
    procesar(a, lambda: bool(llamadas), 2.0)
    time.sleep(0.15)
    a._procesar_cola()
    assert len(llamadas) == 1


def test_suspender_o_bloquear_no_provocan_cambios(entorno):
    a = entorno.nueva()
    a.iniciar()
    sesiones, registros = len(entorno.sesiones), entorno.gestor.aplicaciones
    entorno.energia.disparar("suspender")
    entorno.energia.disparar("sesion_bloqueada")
    procesar(a, lambda: False, 0.3)
    assert len(entorno.sesiones) == sesiones and entorno.gestor.aplicaciones == registros and a.aplicador.vivo


def test_sin_avisos_de_energia_la_app_funciona_igual(entorno):
    class Sin:
        registro: dict = {}

        def __init__(self, al_evento):
            pass

        def iniciar(self, espera=3.0):
            return False

        def parar(self, espera=2.0):
            pass

    entorno.crear_energia = Sin
    a = entorno.nueva()
    assert a.iniciar() is True and a.aplicador.vivo


# --- Fase 7: actualizaciones (nada toca la red: la comprobación es una función falsa) --------------------------------------
def resultado_de_actualizacion(estado="nueva", ultima="9.0.0"):
    from vislumbra import actualizaciones as ac

    n = ac.Novedad(ultima, "2026-12-01", "Notas", f"https://github.com/dedalexcr7/vislumbra/releases/tag/v{ultima}")
    return ac.Resultado(estado, "1.1.5", ultima, n.url, (n,))


def con_bandeja_falsa(a):
    avisos = []
    a.bandeja = type("B", (), {"avisar": lambda s, t, m: avisos.append((t, m)), "actualizar": lambda s: None, "detener": lambda s: None})()
    return avisos


def test_por_defecto_la_app_no_se_conecta_a_nada_al_abrir(entorno):
    entorno.actualizacion = resultado_de_actualizacion()
    a = entorno.nueva()
    a.iniciar()
    assert a.estado.actualizaciones_al_abrir is False
    procesar(a, lambda: False, 0.3)
    assert entorno.comprobaciones == 0 and a.ultima_actualizacion is None


def abierta_con_la_casilla(entorno, valor=True):
    c = configuracion()
    c.actualizaciones_al_abrir = valor
    perfiles.guardar_en(c, entorno.ruta_config)
    return entorno.nueva()


def test_con_la_casilla_marcada_busca_una_vez_al_abrir_y_avisa_si_hay_version_nueva(entorno):
    entorno.actualizacion = resultado_de_actualizacion()
    a = abierta_con_la_casilla(entorno)
    a.iniciar()
    avisos = con_bandeja_falsa(a)
    assert procesar(a, lambda: a.ultima_actualizacion is not None)
    assert entorno.comprobaciones == 1 and a.ultima_actualizacion.ultima == "9.0.0"
    assert avisos and "versión nueva" in avisos[0][0].lower() and "9.0.0" in avisos[0][1]
    assert "9.0.0" in a.panel.lbl_aviso.cget("text")
    assert a.panel.btn_ajustes.insignia is True and a._info.actualizacion == "9.0.0"  # indicadores que no dependen de Windows
    procesar(a, lambda: False, 0.2)
    assert entorno.comprobaciones == 1  # una sola vez, no periódica


def test_si_esta_al_dia_no_molesta(entorno):
    entorno.actualizacion = resultado_de_actualizacion("al_dia", "1.1.5")
    a = abierta_con_la_casilla(entorno)
    a.iniciar()
    avisos = con_bandeja_falsa(a)
    assert procesar(a, lambda: a.ultima_actualizacion is not None)
    assert avisos == []  # nada de notificaciones de Windows...
    assert "al día" in a.panel.lbl_aviso.cget("text") and "1.1.5" in a.panel.lbl_aviso.cget("text")  # ...pero se ve que la búsqueda ocurrió
    assert a.panel.btn_ajustes.insignia is False and a._info.actualizacion is None


@pytest.mark.parametrize("fallo", ["actualizaciones", "raro"])
def test_si_la_busqueda_automatica_falla_no_dice_nada_ni_rompe_la_app(entorno, fallo):
    from vislumbra import actualizaciones as ac

    entorno.actualizacion = ac.ErrorActualizacion("No se pudo conectar con GitHub.") if fallo == "actualizaciones" else RuntimeError("raro")
    a = abierta_con_la_casilla(entorno)
    a.iniciar()
    avisos = con_bandeja_falsa(a)
    assert procesar(a, lambda: entorno.comprobaciones == 1)
    procesar(a, lambda: False, 0.2)
    assert avisos == [] and a.ultima_actualizacion is None and a.aplicador.vivo
    assert a.panel.lbl_aviso.cget("text") == ""


def test_cerrar_antes_de_que_pase_la_espera_cancela_la_busqueda(entorno):
    a = abierta_con_la_casilla(entorno)
    a._espera_actualizacion_ms = 400
    a.iniciar()
    a._parar_todo()
    time.sleep(0.6)
    assert entorno.comprobaciones == 0


def test_la_app_ofrece_a_ajustes_la_comprobacion_la_version_y_el_ultimo_resultado(entorno):
    import vislumbra

    entorno.actualizacion = resultado_de_actualizacion()
    a = entorno.nueva()
    a.iniciar()
    assert a.version == vislumbra.__version__
    assert a.comprobar_actualizacion() is entorno.actualizacion and entorno.comprobaciones == 1
    assert a.ultima_actualizacion is None
    a.recordar_actualizacion(entorno.actualizacion)
    assert a.ultima_actualizacion is entorno.actualizacion


def test_la_entrada_ajustes_de_la_bandeja_abre_la_ventana(entorno):
    a = entorno.nueva()
    a.iniciar()
    llamadas = []
    a.panel.abrir_dialogo_ajustes = lambda *args, **kw: llamadas.append((args, kw))
    a._atender_bandeja(tray.AJUSTES, None)
    assert len(llamadas) == 1 and a.panel.visible


def test_la_casilla_de_actualizaciones_se_guarda_al_persistir(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.poner_actualizaciones_al_abrir(True)
    a.persistir()
    c, avisos = perfiles.cargar(entorno.ruta_config)
    assert c.actualizaciones_al_abrir is True and avisos == []


def test_ninguna_prueba_de_la_app_usa_la_red_por_defecto():
    """Si alguien crea una ``App`` sin pasar la comprobación falsa, no se conecta hasta que se pida (casilla o botón)."""
    from vislumbra import actualizaciones as ac

    a = App(con_bandeja=False)
    assert a._comprobador.__name__ == "<lambda>" or a._comprobador is not ac.abrir_https


# --- Persistencia y cierre ---------------------------------------------------------------------------------------------------------
def test_persistir_escribe_el_perfil_activo_y_las_asignaciones(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.cambiar_activo("Normal")
    a.estado.fijar_monitor(3, "Código")
    a.persistir()
    c, avisos = perfiles.cargar(entorno.ruta_config)
    assert avisos == [] and c.perfil_activo == "Normal" and c.monitores["clave-3"] == "Código"


def test_persistir_no_escribe_perfiles_sin_guardar(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.panel.deslizadores["gamma"]._pedir(2.0)  # edita «Oscuro» sin guardar
    a.persistir()
    c, _ = perfiles.cargar(entorno.ruta_config)
    assert c.obtener("Oscuro").ajuste.r.gamma == 1.7


def test_un_error_al_guardar_se_muestra_y_no_rompe_la_app(entorno, monkeypatch):
    a = entorno.nueva()
    a.iniciar()

    def falla(*_):
        raise OSError("disco lleno")

    monkeypatch.setattr(perfiles, "guardar_en", falla)
    a.persistir()
    assert "No se pudo guardar" in a.panel.lbl_aviso.cget("text")


def test_salir_restaura_la_pantalla_y_libera_todo(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    hilo = a._hilo_eventos
    a.salir()
    s = entorno.sesion
    assert s.cerrada >= 1 and all(s.pantalla[n] == IDENTIDAD for n in (1, 2, 3))
    assert not a.aplicador.vivo and not hilo.is_alive() and not app_mod.hay_app_abierta(entorno.prefijo)
    a._parar_todo()  # idempotente
    nueva = entorno.nueva()
    assert nueva.iniciar() is True  # el mutex quedó libre


def test_salir_con_cambios_sin_guardar_pregunta(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.panel._editar()  # con la zona en gris los deslizadores no responden
    a.panel.deslizadores["gamma"]._pedir(2.0)
    a.panel.preguntar_guardar = lambda: None  # Cancelar
    a.salir()
    assert a.aplicador.vivo and app_mod.hay_app_abierta(entorno.prefijo)
    a.panel.preguntar_guardar = lambda: True  # Guardar
    a.salir()
    assert not a.aplicador.vivo
    assert perfiles.cargar(entorno.ruta_config)[0].obtener("Oscuro").ajuste.r.gamma == 2.0


def test_salir_descartando_no_guarda_los_cambios(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.panel.deslizadores["gamma"]._pedir(2.0)
    a.panel.preguntar_guardar = lambda: False  # Descartar
    a.salir()
    assert perfiles.cargar(entorno.ruta_config)[0].obtener("Oscuro").ajuste.r.gamma == 1.7


def test_ctrl_c_o_cierre_de_consola_dentro_de_tk_cierra_sin_preguntar(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.panel.deslizadores["gamma"]._pedir(2.0)
    a._excepcion_tk(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert not a.aplicador.vivo and entorno.sesion.cerrada >= 1
    assert all(entorno.sesion.pantalla[n] == IDENTIDAD for n in (1, 2, 3))


def test_un_error_interno_en_tk_se_muestra_y_la_app_sigue(entorno, capsys):
    a = entorno.nueva()
    a.iniciar()
    a._excepcion_tk(ValueError, ValueError("fallo raro"), None)
    assert "Error interno: fallo raro" in a.panel.lbl_aviso.cget("text") and a.aplicador.vivo
    assert "Error interno" in capsys.readouterr().err


def test_ocultar_el_panel_avisa_solo_la_primera_vez(entorno):
    a = entorno.nueva()
    a.iniciar()
    avisos = []

    class BandejaFalsa:
        def avisar(self, titulo, mensaje):
            avisos.append(titulo)

        def actualizar(self):
            pass

        def detener(self):
            pass

    a.bandeja = BandejaFalsa()
    a.ocultar_panel()
    a.panel.mostrar()
    a.ocultar_panel()
    assert avisos == ["Vislumbra sigue en marcha"] and not a.panel.visible


def test_si_falla_la_restauracion_el_cierre_libera_igualmente_todo(entorno, capsys):
    a = entorno.nueva()
    a.iniciar()

    def falla():
        raise RuntimeError("no se puede")

    entorno.sesion.cerrar = falla
    a._parar_todo()
    assert not a.aplicador.vivo and not app_mod.hay_app_abierta(entorno.prefijo)
    assert "no se pudo restaurar la pantalla" in capsys.readouterr().err


# --- Iniciar con Windows y arranque oculto -----------------------------------------------------------------------------------
def test_con_oculto_la_app_arranca_sin_mostrar_el_panel_pero_aplica_lo_guardado(entorno):
    a = entorno.nueva(oculto=True)
    assert a.iniciar() is True
    assert not a.panel.visible
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)


def test_con_oculto_una_segunda_instancia_no_muestra_el_panel_de_la_primera(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.panel.ocultar()
    segunda = entorno.nueva(oculto=True)
    assert segunda.iniciar() is False
    time.sleep(0.3)
    a._procesar_cola()
    assert not a.panel.visible


def test_la_bandeja_activa_y_desactiva_el_arranque_con_windows(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a._info.arranque is False
    a._atender_bandeja(tray.ARRANQUE, None)
    assert entorno.arranque.activado and a._info.arranque is True
    assert "se iniciará con Windows" in a.panel.lbl_aviso.cget("text")
    a._atender_bandeja(tray.ARRANQUE, None)
    assert not entorno.arranque.activado and a._info.arranque is False
    assert "ya no se iniciará" in a.panel.lbl_aviso.cget("text")


def test_si_falla_el_arranque_se_avisa_y_no_cambia_el_estado(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.arranque.falla = True
    a._atender_bandeja(tray.ARRANQUE, None)
    assert "no se pudo crear" in a.panel.lbl_aviso.cget("text") and a._info.arranque is False


def test_al_arrancar_se_refleja_el_estado_y_se_avisa_si_el_acceso_esta_roto(entorno):
    entorno.arranque.activado = True
    entorno.arranque.apunta = False
    a = entorno.nueva()
    a.iniciar()
    assert a._info.arranque is True and "ya no existe" in a.panel.lbl_aviso.cget("text")


# --- Perfil automático por programa ----------------------------------------------------------------------------------------
RAMPA_CODIGO = color.construir_rampa_segura(Ajuste.uniforme(-20.0, 0.0, 1.0, 6000.0))


def con_juego(a):
    a.estado.asociar_programa("Juego.exe", "Código")
    a.persistir()  # actualiza los programas vigilados y guarda


def test_al_abrirse_el_programa_asociado_se_activa_su_perfil_y_al_cerrarse_vuelve_el_de_antes(entorno):
    a = entorno.nueva()
    a.iniciar()
    con_juego(a)
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    assert a.estado.activo == "Código" and a._exe_auto == "juego.exe"
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_CODIGO)
    assert "Perfil automático: juego.exe → «Código»" in a.panel.lbl_aviso.cget("text") and a.panel.var_activo.get() == "Código"
    a._procesos_cambiaron(frozenset())
    assert a.estado.activo == "Oscuro" and a._exe_auto is None
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    assert "vuelve el perfil «Oscuro»" in a.panel.lbl_aviso.cget("text")


def test_un_programa_asociado_espera_mientras_se_edita_avisa_una_vez_y_se_aplica_al_terminar(entorno):
    a = entorno.nueva()
    a.iniciar()
    con_juego(a)
    entorno.procesos = frozenset({"juego.exe"})  # el hilo de procesos también lo ve abierto
    a.estado.editar()
    a.panel.refrescar()
    assert a.estado.editando == "oscuro"
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    assert a.estado.activo == "Oscuro" and not a.estado.automatico  # no cambió nada
    assert "se aplicará al terminar de editar" in a.panel.lbl_aviso.cget("text")
    a.panel.lbl_aviso.configure(text="")
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    assert a.panel.lbl_aviso.cget("text") == ""  # el aviso no se repite
    procesar(a, lambda: False, segundos=0.2)
    assert a.estado.activo == "Oscuro"  # sigue esperando mientras se edita
    a.estado.terminar_edicion()  # al salir de la edición, la cola lo reaplica sola (sin esperar a otro cambio de procesos)
    assert procesar(a, lambda: a.estado.activo == "Código")
    assert a._exe_auto == "juego.exe" and "Perfil automático: juego.exe" in a.panel.lbl_aviso.cget("text")


def test_el_hilo_detecta_el_programa_solo(entorno):
    a = entorno.nueva()
    a.iniciar()
    con_juego(a)
    entorno.procesos = frozenset({"juego.exe", "chrome.exe"})  # chrome no está asociado: se ignora
    assert procesar(a, lambda: a.estado.activo == "Código")
    entorno.procesos = frozenset({"chrome.exe"})
    assert procesar(a, lambda: a.estado.activo == "Oscuro")


def test_un_programa_que_ya_estaba_abierto_al_arrancar_se_detecta(ventana, tmp_path):
    conf = configuracion()
    conf.asociar("juego.exe", "Código")
    e = Entorno(ventana, tmp_path, conf=conf)
    e.procesos = frozenset({"juego.exe"})
    try:
        a = e.nueva()
        a.iniciar()
        assert procesar(a, lambda: a.estado.activo == "Código")
        assert esperar(lambda: e.sesion.pantalla[1] == RAMPA_CODIGO)
    finally:
        e.cerrar()


def test_el_perfil_automatico_no_se_guarda_como_el_activo(entorno):
    a = entorno.nueva()
    a.iniciar()
    con_juego(a)
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    a.persistir()
    c, _ = perfiles.cargar(entorno.ruta_config)
    assert c.perfil_activo == "Oscuro" and [(x.exe, x.perfil) for x in c.programas] == [("juego.exe", "Código")]


def test_si_el_usuario_cambia_de_perfil_durante_el_juego_se_respeta_al_cerrarlo(entorno):
    a = entorno.nueva()
    a.iniciar()
    con_juego(a)
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    a._atender_bandeja(tray.PERFIL, "Normal")  # a mano
    a._procesos_cambiaron(frozenset())
    assert a.estado.activo == "Normal"


def test_con_activo_apagado_cambia_el_perfil_pero_la_pantalla_sigue_original(entorno):
    a = entorno.nueva()
    a.iniciar()
    con_juego(a)
    a._atender_bandeja(tray.ALTERNAR_ACTIVO, None)
    assert esperar(lambda: entorno.sesion.pantalla[1] == IDENTIDAD)
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    assert a.estado.activo == "Código"
    time.sleep(0.3)
    assert entorno.sesion.pantalla[1] == IDENTIDAD and not a.estado.activo_on


def test_un_programa_sin_asociar_o_con_perfil_borrado_no_cambia_nada(entorno):
    a = entorno.nueva()
    a.iniciar()
    a._procesos_cambiaron(frozenset({"juego.exe"}))  # no hay asociación
    assert a.estado.activo == "Oscuro" and a._exe_auto is None
    con_juego(a)
    a.estado._sustituir_referencias("Código", None)  # el perfil se borra: la asociación desaparece
    a._procesos_cambiaron(frozenset({"juego.exe"}))
    assert a.estado.activo == "Oscuro"


def test_dos_programas_abiertos_mandan_el_ultimo(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.asociar_programa("a.exe", "Código")
    a.estado.asociar_programa("b.exe", "Normal")
    a.persistir()
    a._procesos_cambiaron(frozenset({"a.exe"}))
    assert a.estado.activo == "Código"
    a._procesos_cambiaron(frozenset({"a.exe", "b.exe"}))
    assert a.estado.activo == "Normal"
    a._procesos_cambiaron(frozenset({"a.exe"}))
    assert a.estado.activo == "Código"
    a._procesos_cambiaron(frozenset())
    assert a.estado.activo == "Oscuro"


def test_la_bandeja_abre_el_dialogo_de_programas(entorno):
    a = entorno.nueva(oculto=True)
    a.iniciar()
    llamadas = []
    a.panel.abrir_dialogo_programas = lambda *args: llamadas.append(args)
    a._atender_bandeja(tray.PROGRAMAS, None)
    assert a.panel.visible and len(llamadas) == 1 and llamadas[0][1] is a.estado


def test_cambiar_los_programas_desde_el_dialogo_actualiza_lo_vigilado_y_se_guarda(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a._vigilados == frozenset()
    a.estado.asociar_programa("juego.exe", "Código")
    a.panel.ctl.persistir()  # lo que llama el diálogo al añadir
    assert a._vigilados == {"juego.exe"}
    assert perfiles.cargar(entorno.ruta_config)[0].programas[0].exe == "juego.exe"


def test_al_cerrar_para_el_hilo_de_procesos(entorno):
    a = entorno.nueva()
    a.iniciar()
    hilo = a._hilo_procesos
    assert hilo.is_alive()
    a._parar_todo()
    assert not hilo.is_alive()


# --- Programas por monitor (alcance «ventana» y «monitor concreto») -----------------------------------------------------------
def monitores_fijos(a):
    """El caso del autor: todos los monitores con perfil fijo."""
    a.estado.fijar_monitor(1, "Código")
    a.estado.fijar_monitor(2, "Oscuro")
    a.estado.fijar_monitor(3, "Normal")
    a.rampas_cambiaron()
    assert esperar(lambda: entorno_pantalla(a)[1] == RAMPA_CODIGO)


def entorno_pantalla(a):
    return a.sesion.pantalla


def test_un_programa_con_alcance_ventana_solo_cambia_el_monitor_donde_esta(entorno):
    a = entorno.nueva()
    a.iniciar()
    monitores_fijos(a)
    a.estado.asociar_programa("juego.exe", "Oscuro", "ventana")
    a.persistir()
    entorno.ventanas = {"juego.exe": r"\\.\PRUEBA3"}
    entorno.procesos = frozenset({"juego.exe"})
    assert procesar(a, lambda: a.estado.perfil_de_monitor(3).nombre == "Oscuro")
    assert esperar(lambda: entorno.sesion.pantalla[3] == RAMPA_OSCURO)
    assert entorno.sesion.pantalla[1] == RAMPA_CODIGO and a.estado.activo == "Oscuro" and not a.estado.automatico
    assert "Perfil automático: juego.exe → «Oscuro» en el monitor 3" in a.panel.lbl_aviso.cget("text")
    entorno.procesos = frozenset()
    assert procesar(a, lambda: a.estado.perfil_de_monitor(3).es_normal)
    assert esperar(lambda: entorno.sesion.pantalla[3] == IDENTIDAD)
    assert "vuelven los perfiles de antes" in a.panel.lbl_aviso.cget("text")


def test_minimizar_no_quita_el_perfil_y_arrastrar_la_ventana_lo_mueve(entorno):
    a = entorno.nueva()
    a.iniciar()
    monitores_fijos(a)
    a.estado.asociar_programa("juego.exe", "Oscuro", "ventana")
    a.persistir()
    a._procesos_cambiaron(frozenset({"juego.exe"}), {"juego.exe": r"\\.\PRUEBA3"})
    assert a.estado.perfil_de_monitor(3).nombre == "Oscuro"
    a._procesos_cambiaron(frozenset({"juego.exe"}), {})  # minimizado o alt-tab: sin ventana visible
    assert a.estado.perfil_de_monitor(3).nombre == "Oscuro"
    a._procesos_cambiaron(frozenset({"juego.exe"}), {"juego.exe": r"\\.\PRUEBA1"})  # lo arrastraron al monitor 1
    assert a.estado.perfil_de_monitor(1).nombre == "Oscuro" and a.estado.perfil_de_monitor(3).es_normal


def test_un_monitor_concreto_se_aplica_aunque_la_ventana_este_en_otro(entorno):
    a = entorno.nueva()
    a.iniciar()
    monitores_fijos(a)
    clave3 = a.estado.monitores[2].clave
    a.estado.asociar_programa("juego.exe", "Oscuro", "monitor:" + clave3)
    a.persistir()
    a._procesos_cambiaron(frozenset({"juego.exe"}), {"juego.exe": r"\\.\PRUEBA1"})
    assert a.estado.perfil_de_monitor(3).nombre == "Oscuro" and a.estado.perfil_de_monitor(1).nombre == "Código"


def test_lo_que_ponen_los_programas_por_monitor_no_se_guarda(entorno):
    a = entorno.nueva()
    a.iniciar()
    monitores_fijos(a)
    a.estado.asociar_programa("juego.exe", "Oscuro", "ventana")
    a.persistir()
    a._procesos_cambiaron(frozenset({"juego.exe"}), {"juego.exe": r"\\.\PRUEBA3"})
    a.persistir()
    c, _ = perfiles.cargar(entorno.ruta_config)
    assert c.monitores[a.estado.monitores[2].clave] == "Normal"  # el fijo del monitor 3, no el del programa
    assert [(x.exe, x.alcance) for x in c.programas] == [("juego.exe", "ventana")]


def test_el_hilo_lee_las_ventanas_solo_de_los_programas_con_alcance_ventana(entorno):
    a = entorno.nueva()
    a.iniciar()
    monitores_fijos(a)
    a.estado.asociar_programa("juego.exe", "Oscuro", "ventana")
    a.estado.asociar_programa("global.exe", "Código", "activo")
    a.persistir()
    assert a._vigilados_ventana == {"juego.exe"} and a._vigilados == {"juego.exe", "global.exe"}
    entorno.ventanas = {"juego.exe": r"\\.\PRUEBA2"}
    entorno.procesos = frozenset({"juego.exe"})
    assert procesar(a, lambda: a.estado.perfil_de_monitor(2).nombre == "Oscuro" and "juego.exe" in a.panel.lbl_aviso.cget("text"))


def test_un_programa_que_cambia_de_monitor_se_detecta_por_el_hilo(entorno):
    a = entorno.nueva()
    a.iniciar()
    monitores_fijos(a)
    a.estado.asociar_programa("juego.exe", "Oscuro", "ventana")
    a.persistir()
    entorno.procesos = frozenset({"juego.exe"})
    entorno.ventanas = {"juego.exe": r"\\.\PRUEBA3"}
    assert procesar(a, lambda: a.estado.perfil_de_monitor(3).nombre == "Oscuro")
    entorno.ventanas = {"juego.exe": r"\\.\PRUEBA1"}
    assert procesar(a, lambda: a.estado.perfil_de_monitor(1).nombre == "Oscuro")


# --- Atajos de teclado globales ------------------------------------------------------------------------------------------------
def pulsar(a, entorno, clave):
    """Un atajo: el hilo de atajos avisa y la interfaz lo atiende."""
    entorno.gestor.pulsar(clave)
    procesar(a)


def test_al_arrancar_se_registran_los_atajos_por_defecto(entorno):
    a = entorno.nueva()
    a.iniciar()
    g = entorno.gestor
    assert g.iniciado and g.aplicaciones == 1
    assert {k: c.texto() for k, c in g.mapa.items()} == {
        ("accion", "siguiente"): "Ctrl+Alt+P", ("accion", "anterior"): "Ctrl+Alt+Shift+P", ("accion", "comparar"): "Ctrl+Alt+B",
        ("accion", "activo"): "Ctrl+Alt+V", ("accion", "panel"): "Ctrl+Alt+Shift+V", ("accion", "emergencia"): "Ctrl+Alt+0",
    }
    assert a.gestor_atajos is g and "en uso" not in a.panel.lbl_aviso.cget("text")


def test_siguiente_y_anterior_perfil(entorno):
    a = entorno.nueva()
    a.iniciar()
    pulsar(a, entorno, ("accion", "siguiente"))
    assert a.estado.activo == "Código"
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_CODIGO)
    pulsar(a, entorno, ("accion", "anterior"))
    assert a.estado.activo == "Oscuro" and esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    pulsar(a, entorno, ("accion", "anterior"))
    assert a.estado.activo == "Normal"
    assert perfiles.cargar(entorno.ruta_config)[0].perfil_activo == "Normal"  # como el menú de la bandeja: se guarda


def test_comparar_activo_y_panel(entorno):
    a = entorno.nueva()
    a.iniciar()
    pulsar(a, entorno, ("accion", "comparar"))
    assert a.estado.ab and esperar(lambda: entorno.sesion.pantalla[1] == IDENTIDAD)
    pulsar(a, entorno, ("accion", "comparar"))
    assert not a.estado.ab and esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    pulsar(a, entorno, ("accion", "activo"))
    assert not a.estado.activo_on and esperar(lambda: entorno.sesion.pantalla[1] == IDENTIDAD)
    pulsar(a, entorno, ("accion", "activo"))
    assert a.estado.activo_on
    visible = a.panel.visible
    pulsar(a, entorno, ("accion", "panel"))
    assert a.panel.visible is (not visible)


def test_el_atajo_de_modo_preciso(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert not a.estado.preciso
    pulsar(a, entorno, ("accion", "preciso"))
    assert a.estado.preciso and a.panel.var_preciso.get() and all(d.preciso for d in a.panel.deslizadores.values())
    pulsar(a, entorno, ("accion", "preciso"))
    assert not a.estado.preciso


def test_un_atajo_de_perfil_y_con_activo_apagado_reactiva_la_aplicacion(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.asignar_atajo(("perfil", "Código"), atajos.parsear("Ctrl+Alt+2"))
    a.persistir()
    assert ("perfil", "Código") in entorno.gestor.mapa  # se registró al cambiar los atajos
    pulsar(a, entorno, ("accion", "activo"))
    assert not a.estado.activo_on
    pulsar(a, entorno, ("perfil", "Código"))
    assert a.estado.activo == "Código" and a.estado.activo_on
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_CODIGO)


def test_un_atajo_de_perfil_cambia_a_normal_tambien(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.asignar_atajo(("perfil", "Normal"), atajos.parsear("Ctrl+Alt+1"))
    a.persistir()
    pulsar(a, entorno, ("perfil", "Normal"))
    assert a.estado.activo == "Normal" and esperar(lambda: entorno.sesion.pantalla[1] == IDENTIDAD)


def test_la_emergencia_suelta_la_pantalla_sin_esperar_a_la_interfaz(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)
    t = threading.Thread(target=entorno.gestor.pulsar, args=(("accion", "emergencia"),))  # desde el hilo de atajos
    t.start()
    t.join(5)
    # La cola de Tk NO se ha procesado todavía: la pantalla ya está suelta.
    assert all(entorno.sesion.pantalla[n] == IDENTIDAD for n in (1, 2, 3))
    assert a.estado.activo_on and a.aplicador.en_emergencia
    procesar(a)
    assert not a.estado.activo_on and not a.aplicador.en_emergencia
    assert "EMERGENCIA" in a.panel.lbl_aviso.cget("text") and a.panel.var_on.get() is False
    time.sleep(0.4)
    assert all(entorno.sesion.pantalla[n] == IDENTIDAD for n in (1, 2, 3))  # y no se reaplica


def test_despues_de_la_emergencia_se_puede_volver_a_activar(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.gestor.pulsar(("accion", "emergencia"))
    procesar(a)
    a._atender_bandeja(tray.ALTERNAR_ACTIVO, None)
    assert a.estado.activo_on and esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)


def test_la_emergencia_avisa_siempre_en_la_bandeja_aunque_el_aviso_de_atajos_este_apagado(entorno):
    a = entorno.nueva()
    a.iniciar()
    avisos = []
    a.bandeja = type("B", (), {"avisar": lambda s, t, m: avisos.append(t), "actualizar": lambda s: None, "detener": lambda s: None})()
    assert a.estado.atajos.aviso == "ninguno"
    entorno.gestor.pulsar(("accion", "emergencia"))
    procesar(a)
    assert "Emergencia" in avisos


def test_los_atajos_que_otra_aplicacion_tiene_se_avisan_en_el_panel_y_en_la_bandeja(entorno):
    a = entorno.nueva()
    a.iniciar()
    avisos = []
    a.bandeja = type("B", (), {"avisar": lambda s, t, m: avisos.append((t, m)), "actualizar": lambda s: None, "detener": lambda s: None})()
    entorno.gestor.fallan = {("accion", "siguiente"), ("accion", "emergencia")}
    a._registrar_atajos(forzar=True)
    texto = a.panel.lbl_aviso.cget("text")
    assert "Siguiente perfil (Ctrl+Alt+P)" in texto and "Emergencia" in texto and "otra aplicación" in texto
    assert avisos and avisos[0][0] == "Atajo de emergencia no disponible" and "Ctrl+Alt+0" in avisos[0][1]
    assert not a.resultados_atajos[("accion", "siguiente")].ok and a.resultados_atajos[("accion", "comparar")].ok


def test_un_atajo_en_uso_no_impide_arrancar(ventana, tmp_path):
    e = Entorno(ventana, tmp_path, conf=configuracion())
    try:
        a = e.nueva()
        original = e.crear_gestor

        def con_fallos(al_atajo):
            g = original(al_atajo)
            g.fallan = {("accion", "comparar")}
            return g

        a._crear_gestor = con_fallos
        assert a.iniciar() is True
        assert "Comparar (A/B)" in a.panel.lbl_aviso.cget("text") and a.aplicador.vivo
    finally:
        e.cerrar()


def test_sin_gestor_de_atajos_la_app_sigue_funcionando(ventana, tmp_path):
    e = Entorno(ventana, tmp_path, conf=configuracion())
    try:
        a = e.nueva()

        def mal(al_atajo):
            raise teclado.ErrorTeclado("no arrancó")

        a._crear_gestor = mal
        assert a.iniciar() is True and a.gestor_atajos is None
        assert "no están disponibles" in a.panel.lbl_aviso.cget("text")
        a.persistir()  # sin gestor: no falla
    finally:
        e.cerrar()


def test_el_aviso_de_notificacion_y_de_sonido(entorno, monkeypatch):
    import winsound

    a = entorno.nueva()
    a.iniciar()
    avisos, pitidos = [], []
    a.bandeja = type("B", (), {"avisar": lambda s, t, m: avisos.append((t, m)), "actualizar": lambda s: None, "detener": lambda s: None})()
    monkeypatch.setattr(winsound, "MessageBeep", lambda *x: pitidos.append(x))
    pulsar(a, entorno, ("accion", "siguiente"))
    assert avisos == [] and pitidos == []  # por defecto: ninguno
    a.estado.poner_aviso_atajos("notificacion")
    pulsar(a, entorno, ("accion", "siguiente"))
    assert avisos == [("Siguiente perfil", "Perfil activo: Normal")]
    a.estado.poner_aviso_atajos("sonido")
    pulsar(a, entorno, ("accion", "siguiente"))
    assert len(pitidos) == 1 and len(avisos) == 1


def test_persistir_solo_vuelve_a_registrar_si_cambiaron_los_atajos(entorno):
    a = entorno.nueva()
    a.iniciar()
    g = entorno.gestor
    a.persistir()
    a.persistir()
    assert g.aplicaciones == 1
    a.estado.asignar_atajo(("accion", "preciso"), atajos.parsear("Ctrl+Alt+M"))
    a.persistir()
    assert g.aplicaciones == 2 and ("accion", "preciso") in g.mapa
    a.estado.asignar_atajo(("accion", "preciso"), None)
    a.persistir()
    assert g.aplicaciones == 3 and ("accion", "preciso") not in g.mapa


def test_renombrar_o_borrar_un_perfil_con_atajo_actualiza_lo_registrado(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.asignar_atajo(("perfil", "Oscuro"), atajos.parsear("Ctrl+Alt+2"))
    a.persistir()
    a.estado.cambiar_activo("Oscuro")
    a.estado.mirar(2)
    a.estado.renombrar("Noche")
    a.persistir()
    assert ("perfil", "Noche") in entorno.gestor.mapa and ("perfil", "Oscuro") not in entorno.gestor.mapa
    a.estado.borrar()
    a.persistir()
    assert ("perfil", "Noche") not in entorno.gestor.mapa


def test_los_atajos_se_guardan_en_la_configuracion_y_se_leen_al_arrancar(ventana, tmp_path):
    conf = configuracion()
    conf.atajos.asignar_accion("preciso", atajos.parsear("Ctrl+Alt+M"))
    conf.atajos.asignar_perfil("Código", atajos.parsear("Ctrl+Alt+2"))
    e = Entorno(ventana, tmp_path, conf=conf)
    try:
        a = e.nueva()
        a.iniciar()
        assert ("accion", "preciso") in e.gestor.mapa and ("perfil", "Código") in e.gestor.mapa
    finally:
        e.cerrar()


def test_un_atajo_malo_en_el_archivo_se_avisa_al_arrancar(ventana, tmp_path):
    import json

    e = Entorno(ventana, tmp_path, conf=configuracion())
    datos = json.loads(e.ruta_config.read_text(encoding="utf-8"))
    datos["atajos"]["acciones"]["siguiente"] = "Shift+P"
    e.ruta_config.write_text(json.dumps(datos), encoding="utf-8")
    try:
        a = e.nueva()
        a.iniciar()
        assert len(a.avisos_arranque) == 1 and "Mayús sola" in a.avisos_arranque[0]
        assert ("accion", "siguiente") not in e.gestor.mapa and a.estado.activo == "Oscuro"
    finally:
        e.cerrar()


def test_al_cerrar_se_paran_los_atajos(entorno):
    a = entorno.nueva()
    a.iniciar()
    g = entorno.gestor
    a._parar_todo()
    assert g.parado and a.gestor_atajos is None


def test_la_bandeja_abre_el_dialogo_de_atajos(entorno):
    a = entorno.nueva(oculto=True)
    a.iniciar()
    llamadas = []
    a.panel.abrir_dialogo_atajos = lambda *args: llamadas.append(args)
    a._atender_bandeja(tray.ATAJOS, None)
    assert a.panel.visible and len(llamadas) == 1 and llamadas[0][1] is a.estado and llamadas[0][2] is entorno.gestor
    assert llamadas[0][3] == a.panel.ctl.persistir


def test_la_info_de_la_bandeja_lleva_las_combinaciones_y_se_actualiza_al_cambiarlas(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a._info.atajos[("accion", "siguiente")] == "Ctrl+Alt+P" and ("accion", "preciso") not in a._info.atajos
    a.estado.asignar_atajo(("perfil", "Oscuro"), atajos.parsear("Ctrl+Alt+2"))
    a.persistir()
    assert a._info.atajos[("perfil", "Oscuro")] == "Ctrl+Alt+2"
    a.estado.asignar_atajo(("accion", "siguiente"), atajos.parsear("Ctrl+Alt+Shift+F9"))
    a.persistir()
    assert a._info.atajos[("accion", "siguiente")] == "Ctrl+Alt+Mayús+F9"


def test_con_la_ventana_de_energia_de_verdad_un_aviso_de_reanudar_recupera_la_app(entorno):
    from vislumbra import energia as en

    def real(al_evento):
        v = en.VigilanteEnergia(al_evento)
        entorno.energias.append(v)
        return v

    entorno.crear_energia = real
    a = entorno.nueva()
    a.iniciar()
    assert entorno.energia.vivo
    a.aplicador.parar()  # lo que dejaría un fallo al reanudar
    assert entorno.energia.enviar_de_prueba(en.WM_POWERBROADCAST, en.PBT_APMRESUMEAUTOMATIC)
    assert procesar(a, lambda: a.aplicador.vivo and len(entorno.sesiones) == 2)
    a._parar_todo()
    assert not entorno.energia.vivo


def test_el_resultado_de_una_busqueda_manual_tambien_enciende_o_apaga_los_indicadores(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.recordar_actualizacion(resultado_de_actualizacion())
    assert a.panel.btn_ajustes.insignia is True and a._info.actualizacion == "9.0.0"
    a.recordar_actualizacion(resultado_de_actualizacion("al_dia", "1.1.5"))
    assert a.panel.btn_ajustes.insignia is False and a._info.actualizacion is None


def test_la_entrada_de_version_nueva_de_la_bandeja_abre_ajustes_en_actualizaciones(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.recordar_actualizacion(resultado_de_actualizacion())
    llamadas = []
    a.panel.abrir_dialogo_ajustes = lambda *args, **kw: llamadas.append(kw)
    a._atender_bandeja(tray.ACTUALIZACION, None)
    assert llamadas and llamadas[0]["seccion"] == "actualizaciones" and a.panel.visible


# --- Fase 8: descargar e instalar la versión nueva ------------------------------------------------------------------------
def resultado_con_paquete(ultima="9.0.0"):
    from vislumbra import actualizaciones as ac

    r = resultado_de_actualizacion("nueva", ultima)
    p = ac.Paquete(f"Vislumbra-{ultima}-windows-x64.zip", f"{ac.PREFIJO_PAGINA}releases/download/v{ultima}/x.zip", 1000, "ab" * 32)
    return ac.Resultado(r.estado, r.instalada, r.ultima, r.url, r.novedades, p)


def test_la_app_dice_cuando_se_puede_actualizar_sola_y_cuando_no(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a.puede_actualizar(resultado_con_paquete()) is None
    sin_paquete = resultado_de_actualizacion()  # sin paquete instalable
    assert "paquete" in a.puede_actualizar(sin_paquete)
    from vislumbra import actualizaciones as ac

    con_motivo = ac.Resultado("nueva", "1.1.6", "9.0.0", sin_paquete.url, sin_paquete.novedades, None, "La release no la publicó el propietario del proyecto.")
    assert a.puede_actualizar(con_motivo) == "la release no la publicó el propietario del proyecto."
    assert a.carpeta_instalacion == str(entorno.carpeta_app)


def test_sin_ser_el_exe_no_se_puede_actualizar_sola(entorno):
    entorno.instalacion = instalacion_mod.Instalacion(None)
    a = entorno.nueva()
    a.iniciar()
    assert ".exe" in a.puede_actualizar(resultado_con_paquete()) and a.carpeta_instalacion == ""


def test_preparar_descarga_verifica_y_deja_la_carpeta_nueva_lista(entorno):
    a = entorno.nueva()
    a.iniciar()
    r, avances = resultado_con_paquete(), []
    carpeta = a.preparar_actualizacion(r, lambda hecho, total: avances.append((hecho, total)), lambda: False)
    assert carpeta == entorno.instalacion.temporal / "9.0.0" / "nueva" / "Vislumbra" and (carpeta / "Vislumbra.exe").read_bytes() == b"MZ-nuevo"
    assert entorno.descargas[0][0] is r.paquete and avances[-1] == (1000, 1000)
    assert entorno.extracciones[0][0].name == r.paquete.nombre
    assert not entorno.extracciones[0][0].exists()  # el zip ya no hace falta y se borra


def test_si_la_descarga_falla_no_queda_nada_en_la_carpeta_temporal(entorno):
    from vislumbra import paquete as pq

    entorno.descarga_falla = pq.ErrorPaquete("La huella SHA-256 del archivo no coincide con la que publica GitHub: se descarta.")
    a = entorno.nueva()
    a.iniciar()
    with pytest.raises(pq.ErrorPaquete, match="huella"):
        a.preparar_actualizacion(resultado_con_paquete(), None, lambda: False)
    assert not (entorno.instalacion.temporal / "9.0.0").exists()


def test_preparar_empieza_limpiando_un_intento_anterior(entorno):
    viejo = entorno.instalacion.temporal / "9.0.0" / "nueva" / "Vislumbra"
    viejo.mkdir(parents=True)
    (viejo / "resto.txt").write_text("de otro intento")
    a = entorno.nueva()
    a.iniciar()
    carpeta = a.preparar_actualizacion(resultado_con_paquete(), None, lambda: False)
    assert not (carpeta / "resto.txt").exists()


def test_instalar_lanza_el_ayudante_desde_una_copia_en_temp_y_cierra_la_app_restaurando_la_pantalla(entorno):
    import os

    a = entorno.nueva()
    a.iniciar()
    assert esperar(lambda: entorno.sesion.pantalla[1] == RAMPA_OSCURO)  # hay un perfil aplicado
    carpeta_nueva = a.preparar_actualizacion(resultado_con_paquete(), None, lambda: False)
    assert a.instalar_actualizacion(carpeta_nueva) is True
    orden = entorno.lanzamientos[0]
    ayudante = Path(orden[0])
    assert ayudante.name == "Actualizador.exe" and ayudante.read_bytes() == b"MZ-ayudante"
    assert entorno.carpeta_app not in ayudante.parents  # se ejecuta desde fuera de la carpeta que va a reemplazar
    assert orden[1:] == [
        "--pid", str(os.getpid()), "--instalacion", str(entorno.carpeta_app), "--nueva", str(carpeta_nueva), "--exe", "Vislumbra.exe",
        "--registro", orden[orden.index("--registro") + 1], "--",
    ]
    assert Path(orden[orden.index("--registro") + 1]).name == "vislumbra.log"
    assert a._cerrando and not a.aplicador.vivo and entorno.sesion.cerrada >= 1  # la app se cierra y restaura la pantalla
    assert entorno.sesion.pantalla[1] == IDENTIDAD


def test_instalar_guarda_antes_lo_que_haya_pendiente(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.estado.cambiar_activo("Código")
    carpeta_nueva = a.preparar_actualizacion(resultado_con_paquete(), None, lambda: False)
    assert a.instalar_actualizacion(carpeta_nueva) is True
    c, _ = perfiles.cargar(entorno.ruta_config)
    assert c.perfil_activo == "Código"


def test_si_hay_cambios_sin_guardar_y_se_cancela_no_se_actualiza(entorno):
    a = entorno.nueva()
    a.iniciar()
    a.panel._editar()
    a.panel.deslizadores["gamma"]._pedir(2.0)  # un perfil con cambios sin guardar
    a.panel.preguntar_guardar = lambda: None  # «Cancelar»
    carpeta_nueva = a.preparar_actualizacion(resultado_con_paquete(), None, lambda: False)
    assert a.instalar_actualizacion(carpeta_nueva) is False
    assert entorno.lanzamientos == [] and not a._cerrando and a.aplicador.vivo


def test_si_no_se_puede_lanzar_el_ayudante_la_app_sigue_y_lo_dice(entorno):
    entorno.lanzamiento_falla = OSError("el antivirus lo bloquea")
    a = entorno.nueva()
    a.iniciar()
    carpeta_nueva = a.preparar_actualizacion(resultado_con_paquete(), None, lambda: False)
    assert a.instalar_actualizacion(carpeta_nueva) is False
    assert not a._cerrando and a.aplicador.vivo and "No se pudo iniciar la actualización" in a.panel.lbl_aviso.cget("text")


def test_sin_poder_actualizar_sola_instalar_no_hace_nada(entorno):
    entorno.instalacion = instalacion_mod.Instalacion(None)
    a = entorno.nueva()
    a.iniciar()
    assert a.instalar_actualizacion(Path("x")) is False and entorno.lanzamientos == [] and not a._cerrando


def test_la_app_nueva_avisa_de_que_se_actualizo(entorno):
    (entorno.ruta_config.parent / "version.txt").write_text("1.1.0", encoding="utf-8")
    a = entorno.nueva()
    a.iniciar()
    import vislumbra

    assert f"de la versión 1.1.0 a la {vislumbra.__version__}" in a.panel.lbl_aviso.cget("text")
    assert (entorno.ruta_config.parent / "version.txt").read_text(encoding="utf-8").strip() == vislumbra.__version__


def test_el_aviso_de_actualizacion_no_sale_la_primera_vez_ni_si_es_la_misma_ni_si_bajo(entorno):
    import vislumbra

    version = entorno.ruta_config.parent / "version.txt"
    for previo in (None, vislumbra.__version__, "99.0.0"):
        if previo is None:
            version.unlink(missing_ok=True)
        else:
            version.write_text(previo, encoding="utf-8")
        a = entorno.nueva()
        a.iniciar()
        assert "se actualizó" not in a.panel.lbl_aviso.cget("text")
        a._parar_todo()
    assert version.read_text(encoding="utf-8").strip() == vislumbra.__version__


def test_al_arrancar_se_limpian_los_restos_de_una_actualizacion_anterior(entorno, tmp_path):
    resto_staging = entorno.instalacion.temporal / "1.2.0" / "nueva"
    resto_staging.mkdir(parents=True)
    (resto_staging / "x.bin").write_text("resto")
    a = entorno.nueva()
    a.iniciar()
    a._limpiar_restos()  # el arranque lo hace en un hilo: aquí se llama a mano para comprobarlo
    assert not entorno.instalacion.temporal.exists()


def test_la_busqueda_automatica_empieza_pronto_y_se_ve_que_busca(entorno):
    assert app_mod.ESPERA_ACTUALIZACION_MS <= 5000  # antes eran 15 s sin decir nada
    entorno.actualizacion = resultado_de_actualizacion()
    a = abierta_con_la_casilla(entorno)
    a._espera_actualizacion_ms = 20
    a.iniciar()
    assert procesar(a, lambda: "Buscando actualizaciones" in a.panel.lbl_aviso.cget("text") or a.ultima_actualizacion is not None)
    assert procesar(a, lambda: a.ultima_actualizacion is not None) and a.panel.btn_ajustes.insignia is True


# --- Fase 9: el panel como una aplicación más de la barra de tareas -------------------------------------------------------
def test_el_clic_de_la_bandeja_y_el_atajo_del_panel_alternan_con_la_logica_de_primer_plano(entorno):
    a = entorno.nueva()
    a.iniciar()
    llamadas = []
    a.panel.alternar = lambda: llamadas.append(1)
    a._atender_bandeja(tray.MOSTRAR_OCULTAR, None)
    a._atender_atajo(("accion", "panel"))
    assert llamadas == [1, 1]


# --- Acceso directo en el menú Inicio (Ajustes → General) -----------------------------------------------------------------------
def test_el_menu_inicio_se_crea_y_se_borra_desde_la_app(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a.menu_inicio_activo() is False
    assert a.poner_menu_inicio(True) is None and entorno.menu_inicio.activado and a.menu_inicio_activo() is True
    assert a.poner_menu_inicio(False) is None and not entorno.menu_inicio.activado and a.menu_inicio_activo() is False


def test_si_falla_el_menu_inicio_se_devuelve_el_motivo_y_nada_cambia(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.menu_inicio.falla = True
    assert "no se pudo crear" in a.poner_menu_inicio(True)
    assert not entorno.menu_inicio.activado


# --- Apagar y encender pantallas con las casillas (fase 9) ------------------------------------------------------------------
def conectar_lista(entorno):
    """Lo que Windows haría: al apagar o encender, la lista de monitores activos cambia."""
    todos = list(entorno.ms)

    def al_cambiar():
        entorno.ms = [m for m in todos if m.clave not in entorno.pantallas.apagadas_]

    entorno.pantallas.al_cambiar = al_cambiar
    return todos


def test_apagar_un_monitor_con_su_casilla_actualiza_la_lista_sin_avisos(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    antes = len(entorno.sesiones)
    assert a.poner_pantalla("clave-3", False) is None
    assert entorno.pantallas.llamadas[-1] == ("apagar", r"\\.\PRUEBA3", "clave-3", "Monitor 3")
    assert [m.numero for m in a.estado.monitores] == [1, 2] and [p.clave for p in a.estado.apagadas] == ["clave-3"]
    assert len(entorno.sesiones) == antes + 1  # sesión nueva con los monitores que quedan
    assert a.panel.lbl_aviso.cget("text") == ""  # lo hizo el usuario: sin avisos de «cambió la lista de monitores»


def test_antes_de_apagar_se_restaura_la_rampa_de_ese_monitor(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    primera = a.sesion
    a.poner_pantalla("clave-3", False)
    assert primera.restauradas == [[3]]


def test_encender_vuelve_a_poner_el_monitor_y_conserva_su_perfil_fijo(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.estado.fijar_monitor(3, "Código")
    a.poner_pantalla("clave-3", False)
    assert a.poner_pantalla("clave-3", True) is None
    assert [m.numero for m in a.estado.monitores] == [1, 2, 3] and not a.estado.apagadas
    assert a.estado.perfil_de_monitor(3).nombre == "Código"


def test_si_no_se_puede_apagar_se_devuelve_el_motivo_y_nada_cambia(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    entorno.pantallas.error = "No se puede apagar la última pantalla activa."
    assert "última" in a.poner_pantalla("clave-3", False)
    assert [m.numero for m in a.estado.monitores] == [1, 2, 3] and not a.estado.apagadas


def test_un_monitor_que_ya_no_esta_activo_da_error(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert "ya no está" in a.poner_pantalla("clave-9", False)


def test_al_cerrar_la_app_se_vuelven_a_encender_las_pantallas(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.poner_pantalla("clave-3", False)
    a._parar_todo()
    assert ("encender_todo",) in entorno.pantallas.llamadas and not entorno.pantallas.apagadas_


def test_al_abrir_si_quedaron_pantallas_apagadas_se_reconectan_y_se_avisa(entorno):
    entorno.pantallas.apagadas_["clave-3"] = app_mod.pantallas.Apagada("clave-3", "2.0.1", "LG HD")
    a = entorno.nueva()
    a.iniciar()
    assert not entorno.pantallas.apagadas_ and not a.estado.apagadas
    assert any("volvieron a encender" in t for t in a.avisos_arranque)
    assert "volvieron a encender" in a.panel.lbl_aviso.cget("text")


def test_la_emergencia_tambien_reconecta_las_pantallas(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.poner_pantalla("clave-3", False)
    a._atender_emergencia()
    assert not entorno.pantallas.apagadas_ and [m.numero for m in a.estado.monitores] == [1, 2, 3] and not a.estado.apagadas


def test_reset_desde_la_terminal_con_la_app_abierta_tambien_las_reconecta(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.poner_pantalla("clave-3", False)
    a._desactivar_por_reset()
    assert not entorno.pantallas.apagadas_ and not a.estado.apagadas


def test_un_aviso_de_monitores_justo_despues_de_apagar_no_recrea_otra_vez(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.poner_pantalla("clave-3", False)
    n = len(entorno.sesiones)
    a._atender_aviso(app_mod.Aviso("monitores", "Cambió la lista de monitores."))  # el aplicador avisa del mismo cambio
    assert len(entorno.sesiones) == n


def test_la_app_guarda_el_estado_de_las_pantallas_junto_a_la_configuracion(entorno, tmp_path):
    from vislumbra import pantallas as mod
    assert mod.NOMBRE_ARCHIVO == "pantallas.json"
    a = App(raiz=entorno.ventana, ruta_config=tmp_path / "config.json", ruta_peticion_=entorno.ruta_peticion, listar=entorno.listar,
            leer=entorno.leer, crear_sesion=entorno.crear_sesion, prefijo_sistema=entorno.prefijo, con_bandeja=False)
    assert a._pantallas.ruta == tmp_path / "pantallas.json"


# --- Atajo de apagado múltiple: cuenta atrás, cancelar, apagar las demás (la principal queda) y volver a encender ----------------------------
def test_el_atajo_apaga_todas_menos_la_principal_tras_la_cuenta_atras(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a._atender_atajo(("accion", "apagado_multiple"))
    assert "Se apagarán las demás pantallas" in a.panel.lbl_aviso.cget("text") and not entorno.pantallas.apagadas_  # aún no
    assert procesar(a, lambda: len(entorno.pantallas.apagadas_) == 2)
    assert [m.numero for m in a.estado.monitores] == [2] and a.estado.monitores[0].principal  # la principal sigue encendida
    assert {p.clave for p in a.estado.apagadas} == {"clave-1", "clave-3"} and a._cuenta_en_marcha is None


def test_pulsar_el_atajo_durante_la_cuenta_atras_la_cancela(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a._atender_atajo(("accion", "apagado_multiple"))
    a._atender_atajo(("accion", "apagado_multiple"))  # segunda pulsación: cancelar
    assert "cancelado" in a.panel.lbl_aviso.cget("text") and a._cuenta_en_marcha is None
    procesar(a, lambda: False, 0.3)
    assert not entorno.pantallas.apagadas_ and len(a.estado.monitores) == 3


def test_con_pantallas_apagadas_el_atajo_las_enciende_al_instante(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a._atender_atajo(("accion", "apagado_multiple"))
    assert procesar(a, lambda: len(entorno.pantallas.apagadas_) == 2)
    a._atender_atajo(("accion", "apagado_multiple"))  # sin cuenta atrás
    assert not entorno.pantallas.apagadas_ and [m.numero for m in a.estado.monitores] == [1, 2, 3] and not a.estado.apagadas
    assert a._cuenta_en_marcha is None


def test_con_una_sola_pantalla_el_atajo_no_hace_nada(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.ms = entorno.ms[1:2]  # solo la principal
    a._recrear_sesion(avisar=False)
    a._atender_atajo(("accion", "apagado_multiple"))
    assert "No hay otras pantallas" in a.panel.lbl_aviso.cget("text") and a._cuenta_en_marcha is None


def test_cerrar_la_app_durante_la_cuenta_atras_la_cancela_y_no_apaga_nada(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a._atender_atajo(("accion", "apagado_multiple"))
    a._parar_todo()
    assert a._cuenta_en_marcha is None
    time.sleep(0.2)
    assert not entorno.pantallas.apagadas_


def test_al_apagar_con_la_casilla_el_nombre_que_se_guarda_es_el_visible(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.estado.renombrar_monitor("clave-3", "Derecha")
    a.poner_pantalla("clave-3", False)
    assert entorno.pantallas.llamadas[-1][3] == "Derecha"  # nunca «Generic PnP Monitor»
    assert a.estado.nombre_visible("clave-3") == "Derecha"
    assert a.estado.conf_persistible().monitores_visibles["clave-3"]["nombre"] == "Derecha"


# --- Un monitor que se apagó vuelve con la rampa NEUTRA (antes quedaba con la de un perfil y «Normal» la copiaba) -------------------------
def test_un_monitor_apagado_vuelve_con_la_rampa_neutra_antes_de_crear_la_sesion_nueva(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.poner_pantalla("clave-3", False)
    assert entorno.identidades == []  # al apagar no hace falta
    a.poner_pantalla("clave-3", True)
    assert entorno.identidades == [["clave-3"]] and "clave-3" not in a._propias


def test_un_monitor_que_nunca_apagamos_no_se_toca_al_cambiar_la_lista(entorno):
    a = entorno.nueva()
    a.iniciar()
    entorno.ms = monitores(3)  # nada que ver con las casillas
    a._recrear_sesion(avisar=False)
    assert entorno.identidades == []  # un monitor nuevo o con rampa de otra herramienta se respeta


def test_al_abrir_con_pantallas_apagadas_de_otra_ejecucion_vuelven_neutras(entorno):
    entorno.pantallas.apagadas_["clave-3"] = app_mod.pantallas.Apagada("clave-3", "2.0.1", "Derecha")
    a = entorno.nueva()
    a.iniciar()
    assert entorno.identidades and entorno.identidades[0] == ["clave-3"]


def test_la_emergencia_y_el_reset_tambien_dejan_neutras_las_que_vuelven(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.poner_pantalla("clave-3", False)
    a._atender_emergencia()
    assert entorno.identidades == [["clave-3"]]


def test_al_apagar_el_aplicador_se_para_antes_de_restaurar_la_rampa(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    vivo_al_restaurar = []
    original = a.sesion.restaurar
    a.sesion.restaurar = lambda solo=None: (vivo_al_restaurar.append(a.aplicador.vivo), original(solo))[1]
    a.poner_pantalla("clave-3", False)
    assert vivo_al_restaurar == [False]  # si no, su vigilancia habría vuelto a poner la rampa del perfil


def test_la_casilla_del_panel_hace_lo_mismo_que_el_atajo(entorno):
    a = entorno.nueva()
    a.iniciar()
    conectar_lista(entorno)
    a.alternar_apagado_multiple()
    assert "Se apagarán las demás pantallas" in a.panel.lbl_aviso.cget("text")
    assert procesar(a, lambda: len(entorno.pantallas.apagadas_) == 2)


# --- Sesión que murió sin restaurar (etapa 1, idea 2) -----------------------------------------------------------------
def _marcador(entorno):
    from vislumbra.sesionviva import SesionViva

    return SesionViva(entorno.ruta_config.parent / "sesion.json")


def _dejar_sesion_muerta(entorno, pantalla: dict, anotado: dict, originales: dict | None = None):
    """Lo que queda tras un cierre a la fuerza: la pantalla con ``pantalla`` puesto y el marcador con lo que se anotó."""
    previa = SesionFalsa(entorno.ms)
    for n, r in pantalla.items():
        previa.pantalla[n] = list(r)
    entorno.sesiones.append(previa)  # lo que leerá la app al abrir
    _marcador(entorno).registrar(anotado, originales)


def test_una_sesion_que_murio_deja_la_rampa_neutra_al_abrir(entorno):
    entorno.activo_inicial = None
    _dejar_sesion_muerta(entorno, {2: RAMPA_OSCURO}, {"clave-2": RAMPA_OSCURO})
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.identidades == [["clave-2"]] and entorno.rampas_devueltas == []
    assert any("no se cerró bien" in t and "1 monitor" in t for t in a.avisos_arranque)
    assert not _marcador(entorno).existe()


def test_una_sesion_que_murio_devuelve_la_rampa_ajena_que_traia_el_monitor(entorno):
    entorno.activo_inicial = None
    ajena = color.construir_rampa_segura(Ajuste.uniforme(0.0, 0.0, 1.3))
    _dejar_sesion_muerta(entorno, {1: RAMPA_OSCURO}, {"clave-1": RAMPA_OSCURO}, {"clave-1": ajena})
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.rampas_devueltas == [("clave-1", ajena)] and entorno.identidades == []


def test_si_la_rampa_ya_no_es_la_que_puso_vislumbra_no_se_toca(entorno):
    entorno.activo_inicial = None
    otra = color.construir_rampa_segura(Ajuste.uniforme(0.0, 0.0, 1.3))
    _dejar_sesion_muerta(entorno, {2: otra}, {"clave-2": RAMPA_OSCURO})  # alguien cambió la rampa después
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.identidades == [] and entorno.rampas_devueltas == []
    assert not any("no se cerró bien" in t for t in a.avisos_arranque)
    assert not _marcador(entorno).existe()  # el marcador viejo no se arrastra


def test_si_el_monitor_ya_esta_en_su_rampa_original_no_se_avisa(entorno):
    entorno.activo_inicial = None
    _dejar_sesion_muerta(entorno, {2: IDENTIDAD}, {"clave-2": RAMPA_OSCURO})
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.identidades == [] and not any("no se cerró bien" in t for t in a.avisos_arranque)


def test_solo_se_devuelven_los_monitores_que_siguen_con_la_rampa_de_vislumbra(entorno):
    entorno.activo_inicial = None
    otra = color.construir_rampa_segura(Ajuste.uniforme(0.0, 0.0, 1.3))
    _dejar_sesion_muerta(entorno, {1: RAMPA_OSCURO, 2: otra, 3: RAMPA_OSCURO},
                         {"clave-1": RAMPA_OSCURO, "clave-2": RAMPA_OSCURO, "clave-3": RAMPA_OSCURO})
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.identidades == [["clave-1"], ["clave-3"]]
    assert any("2 monitor" in t for t in a.avisos_arranque)


def test_un_marcador_ilegible_no_impide_abrir(entorno):
    entorno.activo_inicial = None
    (entorno.ruta_config.parent / "sesion.json").write_text("{ roto", encoding="utf-8")
    entorno.sesiones.append(SesionFalsa(entorno.ms))
    a = entorno.nueva()
    assert a.iniciar() is True
    assert entorno.identidades == [] and not _marcador(entorno).existe()


def test_si_no_se_puede_devolver_la_rampa_se_sigue_abriendo(entorno):
    entorno.activo_inicial = None
    _dejar_sesion_muerta(entorno, {2: RAMPA_OSCURO}, {"clave-2": RAMPA_OSCURO})
    a = entorno.nueva()

    def falla(_ms):
        raise display.ErrorPantalla("Windows no deja")

    a._restaurar_identidad = falla
    assert a.iniciar() is True
    assert not any("no se cerró bien" in t for t in a.avisos_arranque)  # no se dice que se arregló lo que no se arregló


def test_con_un_ajuste_aplicado_hay_marcador_y_al_cerrar_bien_desaparece(entorno):
    a = entorno.nueva()  # arranca en «Oscuro» (la fixture lo pone tras iniciar)
    assert a.iniciar() is True
    assert esperar(lambda: all(entorno.sesion.pantalla[n] == RAMPA_OSCURO for n in (1, 2, 3)))
    assert esperar(lambda: _marcador(entorno).existe())
    assert set(_marcador(entorno).leer()) == {huella_de(f"clave-{n}") for n in (1, 2, 3)}
    a._parar_todo()
    assert not _marcador(entorno).existe()
    assert entorno.sesion.pantalla[1] == IDENTIDAD


def test_en_normal_no_hay_marcador(entorno):
    entorno.activo_inicial = None
    a = entorno.nueva()
    assert a.iniciar() is True
    assert not _marcador(entorno).existe()


def test_si_no_se_pudo_restaurar_al_cerrar_el_marcador_se_conserva(entorno):
    a = entorno.nueva()
    assert a.iniciar() is True
    assert esperar(lambda: _marcador(entorno).existe())

    def falla():
        raise display.ErrorPantalla("no se pudo restaurar")

    a.sesion.cerrar = falla
    a._parar_todo()
    assert _marcador(entorno).existe()  # la próxima vez que se abra, se repara


def huella_de(clave):
    from vislumbra.sesionviva import huella

    return huella(clave)


# --- Partir de la rampa neutra (etapa 1, idea 1) ----------------------------------------------------------------------------------
def _app_con_rampa_ajena(entorno):
    a = entorno.nueva()
    a._crear_sesion = lambda ms: _con_modificado(entorno, ms)
    a.iniciar()
    return a


def test_con_una_rampa_ajena_el_menu_lo_ofrece_y_el_aviso_dice_donde(entorno):
    a = _app_con_rampa_ajena(entorno)
    assert a._info.rampas_ajenas == 1
    assert "Partir de la rampa neutra" in a.panel.lbl_aviso.cget("text")
    assert any(i.accion == tray.PARTIR_NEUTRA for i in tray.construir_menu(a._info))


def test_sin_rampa_ajena_el_menu_no_lo_ofrece(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert a._info.rampas_ajenas == 0


def test_elegir_partir_de_la_neutra_actualiza_la_sesion_y_quita_la_entrada(entorno):
    a = _app_con_rampa_ajena(entorno)
    a._atender_bandeja(tray.PARTIR_NEUTRA, None)
    assert entorno.sesion.neutralizados == [1] and a._info.rampas_ajenas == 0
    assert "parten ahora de la rampa neutra" in a.panel.lbl_aviso.cget("text")
    a._atender_bandeja(tray.PARTIR_NEUTRA, None)  # una segunda vez no hace nada
    assert entorno.sesion.neutralizados == [1]


def test_si_no_se_puede_partir_de_la_neutra_la_entrada_sigue_y_se_dice(entorno):
    a = _app_con_rampa_ajena(entorno)
    entorno.sesion.fallo_neutra = True
    a._atender_bandeja(tray.PARTIR_NEUTRA, None)
    assert a._info.rampas_ajenas == 1 and "Windows no deja" in a.panel.lbl_aviso.cget("text")


# --- Instalación incompleta (etapa 1, idea 15) --------------------------------------------------------------------------------------
def test_con_la_instalacion_completa_no_se_avisa_de_nada(entorno):
    a = entorno.nueva()
    a.iniciar()
    assert not any("incompleta" in t for t in a.avisos_arranque)


def test_si_falta_algo_de_la_instalacion_se_avisa_y_se_sigue_abriendo(entorno):
    (entorno.carpeta_app / "vislumbra-cli.exe").unlink()
    a = entorno.nueva()
    assert a.iniciar() is True
    (texto,) = [t for t in a.avisos_arranque if "incompleta" in t]
    assert "vislumbra-cli.exe" in texto and "descomprímelo entero" in texto


def test_sin_exe_no_se_comprueba_la_instalacion(entorno):
    a = entorno.nueva()
    a._instalacion = instalacion_mod.Instalacion(None)
    a.iniciar()
    assert not any("incompleta" in t for t in a.avisos_arranque)


def _no_deja(*_):
    raise display.ErrorPantalla("Windows no deja")


def test_un_monitor_que_no_se_pudo_devolver_no_toma_el_ajuste_como_original(entorno):
    entorno.activo_inicial = None
    _dejar_sesion_muerta(entorno, {2: RAMPA_OSCURO}, {"clave-2": RAMPA_OSCURO})
    entorno.de_fabrica = {2: RAMPA_OSCURO}
    a = entorno.nueva()
    a._restaurar_identidad = _no_deja
    assert a.iniciar() is True
    assert entorno.sesion.originales[2] == IDENTIDAD
    assert set(_marcador(entorno).leer()) == {huella_de("clave-2")}  # la constancia no se pierde
    a._parar_todo()
    assert entorno.sesion.pantalla[2] == IDENTIDAD and not _marcador(entorno).existe()


def test_un_monitor_ausente_conserva_su_anotacion_hasta_que_vuelve(entorno):
    entorno.activo_inicial = None
    _dejar_sesion_muerta(entorno, {}, {"clave-3": RAMPA_OSCURO})
    todos, entorno.ms = entorno.ms, entorno.ms[:2]
    a = entorno.nueva()
    assert a.iniciar() is True
    assert set(_marcador(entorno).leer()) == {huella_de("clave-3")}
    entorno.ms = todos
    a._leer = lambda m: list(RAMPA_OSCURO) if m.numero == 3 else list(IDENTIDAD)
    a._recrear_sesion()
    assert entorno.identidades == [["clave-3"]]
    a._parar_todo()
    assert not _marcador(entorno).existe()


def test_la_anotacion_de_un_monitor_ausente_sobrevive_al_cierre(entorno):
    entorno.activo_inicial = None
    _dejar_sesion_muerta(entorno, {}, {"clave-9": RAMPA_OSCURO})
    a = entorno.nueva()
    assert a.iniciar() is True
    a._parar_todo()
    assert set(_marcador(entorno).leer()) == {huella_de("clave-9")}


def test_si_config_no_se_pudo_leer_no_se_sobrescribe(entorno, monkeypatch):
    antes = entorno.ruta_config.read_bytes()
    abrir, leer = Path.open, Path.read_text

    def falla(self, real, args, kw):
        if self.name == "config.json":
            raise PermissionError("en uso")
        return real(self, *args, **kw)

    monkeypatch.setattr(Path, "open", lambda self, *a, **k: falla(self, abrir, a, k))
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: falla(self, leer, a, k))
    entorno.activo_inicial = None
    a = entorno.nueva()
    assert a.iniciar() is True
    monkeypatch.undo()
    a.persistir()
    assert entorno.ruta_config.read_bytes() == antes
    assert "no se guard" in a.panel.lbl_aviso.cget("text")
