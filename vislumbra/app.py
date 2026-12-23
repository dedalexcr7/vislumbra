# SPDX-License-Identifier: GPL-3.0-or-later
"""La app: conecta el estado, el panel, la bandeja y el hilo aplicador.

Hilos (ver ``docs/plan-fase-2.md`` §5):

- **Principal**: Tk. Es el único que toca widgets y la sesión de gamma (por las señales).
- **pystray**: los clics del menú; solo meten acciones en ``cola``.
- **Eventos**: espera los eventos con nombre («mostrar», «desactivar», «petición») y los mete en ``cola``.
- **Aplicador**: escribe las rampas y vigila (``aplicador.py``).

Tk revisa ``cola`` cada 50 ms. Todo cierre pasa por ``_parar_todo``, que es idempotente y restaura la pantalla.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import traceback
from collections.abc import Callable
from pathlib import Path

from . import (
    __version__, actualizaciones, arranque, atajos, bitacora, color, display, energia, instalacion as instalacion_mod, menu_inicio as menu_inicio_mod, pantallas, paquete, perfiles, procesos,
    programas, sesionviva, sistema, teclado, tray,
)
from .aplicador import Aplicador, Aviso
from .estado import Estado, PestanaApagada
from .panel import AVISO, PELIGRO, TEXTO_SUAVE, Panel

NOMBRE_PETICION = "peticion.txt"
PETICION_SIGUIENTE = "siguiente"
PETICION_PERFIL = "perfil:"
INTERVALO_COLA_MS = 50
ESPERA_RESET_MS = 600  # lo que espera ``--reset`` a que la app suelte la pantalla antes de aplicar la identidad
REINTENTO_RECREAR_MS = 3000  # si al recuperar las pantallas (tras suspender, etc.) algo falla, se vuelve a intentar cada tanto
CUENTA_ATRAS_APAGADO = 5  # segundos del atajo de apagado múltiple (se puede cancelar volviendo a pulsarlo)
ESPERA_COMPROBACION_MS = 2000  # tras un aviso de energía se espera a que Windows termine de despertar las pantallas
ESPERA_ACTUALIZACION_MS = 3000  # la búsqueda automática de versión nueva (si la casilla está marcada) espera solo a que la app esté lista


def ruta_peticion() -> Path:
    return perfiles.carpeta_config() / NOMBRE_PETICION


class App:
    def __init__(
        self,
        *,
        raiz: tk.Misc | None = None,
        ruta_config: Path | None = None,
        ruta_peticion_: Path | None = None,
        listar: Callable[[], list[display.Monitor]] = display.listar_monitores,
        leer=display.leer_rampa,
        crear_sesion: Callable[[list[display.Monitor]], object] = display.SesionGamma,
        prefijo_sistema: str = sistema.PREFIJO,
        con_bandeja: bool = True,
        reloj: Callable[[], float] = time.monotonic,
        intervalo_vigilancia: float | None = None,
        oculto: bool = False,
        arranque=arranque,
        menu_inicio=menu_inicio_mod,
        gestor_pantallas: pantallas.Pantallas | None = None,
        leer_procesos: Callable[[], frozenset[str]] = procesos.nombres_en_ejecucion,
        leer_ventanas: Callable[[frozenset[str]], dict[str, str]] = procesos.monitores_de_ventanas,
        intervalo_procesos: float = 1.0,
        crear_gestor: Callable[[Callable], teclado.GestorAtajos] = teclado.GestorAtajos,
        crear_energia: Callable[[Callable[[str], None]], energia.VigilanteEnergia] = energia.VigilanteEnergia,
        reintento_ms: int = REINTENTO_RECREAR_MS,
        cuenta_apagado: int = CUENTA_ATRAS_APAGADO,
        restaurar_identidad: Callable[[list[display.Monitor]], None] = display.restaurar_identidad,
        restaurar_rampa: Callable[[display.Monitor, list[int]], None] = display.restaurar_rampa,
        paso_cuenta_ms: int = 1000,
        espera_comprobacion_ms: int = ESPERA_COMPROBACION_MS,
        comprobar_actualizacion: Callable[[], actualizaciones.Resultado] | None = None,
        espera_actualizacion_ms: int = ESPERA_ACTUALIZACION_MS,
        instalacion: instalacion_mod.Instalacion | None = None,
        descargar_paquete: Callable = paquete.descargar,
        extraer_paquete: Callable = paquete.extraer,
        lanzador_ayudante: Callable[[list[str]], object] | None = None,
    ):
        self._raiz_dada = raiz
        self.ruta_config = ruta_config
        self.ruta_peticion = ruta_peticion_ or ruta_peticion()
        self._listar, self._leer, self._crear_sesion = listar, leer, crear_sesion
        self._nombres = sistema.nombres(prefijo_sistema)
        self._con_bandeja = con_bandeja
        self._reloj = reloj
        self._intervalo_vigilancia = intervalo_vigilancia
        self._oculto = oculto  # al iniciar sesión: solo el icono, sin abrir el panel
        self._arranque = arranque
        self._menu_inicio = menu_inicio
        self._cambio_propio_hasta = 0.0
        self._restaurar_identidad = restaurar_identidad
        self._restaurar_rampa = restaurar_rampa
        # Marcador de sesión viva (etapa 1): vive junto a la configuración, igual que el estado de las pantallas apagadas.
        carpeta = Path(ruta_config).parent if ruta_config is not None else perfiles.carpeta_config()
        self._viva = sesionviva.SesionViva(carpeta / sesionviva.NOMBRE_ARCHIVO)
        self._fijados: set[str] = set()  # huellas de monitores pendientes cuya original se corrigió: restaurarlos los resuelve
        self._no_guardar = False  # ``config.json`` existe pero no se pudo leer: no se sobrescribe en toda la sesión
        self._ajenos_pendientes: list[display.Monitor] = []  # monitores que traían una rampa ajena y aún se conserva como «la original»
        self._originales_ajenos: dict[str, list[int]] = {}  # clave del monitor -> rampa no neutra que traía al abrir
        self._propias: set[str] = set()  # monitores que apagó Vislumbra: al volver, su rampa se pone neutra (no se toma como «la original»)
        self._cuenta_apagado = cuenta_apagado, paso_cuenta_ms
        self._cuenta_en_marcha: str | None = None  # id del ``after`` de la cuenta atrás del atajo de apagado múltiple
        # Apagar y encender pantallas (fase 9): su estado vive junto a la configuración, no en el repositorio.
        self._pantallas = gestor_pantallas or pantallas.Pantallas(None if ruta_config is None else Path(ruta_config).with_name(pantallas.NOMBRE_ARCHIVO))
        self._arranque_activo = False
        self._leer_procesos, self._intervalo_procesos = leer_procesos, intervalo_procesos
        self._leer_ventanas = leer_ventanas
        self._crear_gestor = crear_gestor
        self._crear_energia = crear_energia
        self._reintento_ms, self._espera_comprobacion_ms = reintento_ms, espera_comprobacion_ms
        self._energia = None  # avisos de suspensión, sesión y pantallas (hilo propio)
        # Única conexión de la app (``actualizaciones.py``): solo con el botón de Ajustes o, si la casilla está marcada, una vez al abrir.
        self._comprobador = comprobar_actualizacion or (lambda: actualizaciones.comprobar(__version__))
        self._espera_actualizacion_ms = espera_actualizacion_ms
        self._busqueda_auto = None  # temporizador de Tk de la búsqueda automática
        self.version = __version__
        # Actualización automática (fase 8): dónde está instalada la app y las piezas para descargar y lanzar el ayudante.
        self._instalacion = instalacion if instalacion is not None else instalacion_mod.detectar()
        self._descargar, self._extraer = descargar_paquete, extraer_paquete
        self._lanzador = lanzador_ayudante or self._lanzar_proceso_desacoplado
        self.ultima_actualizacion: actualizaciones.Resultado | None = None  # último resultado conocido (solo en memoria)
        self._reintento = None  # temporizador de Tk: nuevo intento de recuperar las pantallas
        self._comprobacion = None  # temporizador de Tk: comprobación tras un aviso de energía
        self._gestor = None  # atajos globales (hilo propio, RegisterHotKey)
        self._mapa_registrado: dict | None = None
        self.resultados_atajos: dict = {}
        self._monitores_prog = programas.SeguimientoMonitores()
        self._vigilados_ventana: frozenset[str] = frozenset()
        self._seguimiento = programas.SeguimientoProgramas()
        self._ultimos_procesos: tuple[frozenset[str], dict[str, str]] = (frozenset(), {})  # para reaplicar al terminar una edición
        self._aviso_aplazado_dado = False  # el aviso «se aplicará al terminar de editar» sale una vez por cambio
        self._vigilados: frozenset[str] = frozenset()
        self._exe_auto: str | None = None
        self._hilo_procesos: threading.Thread | None = None
        self._parar_procesos = threading.Event()
        self.cola: queue.Queue = queue.Queue()
        self.raiz = self.estado = self.panel = self.sesion = self.aplicador = self.bandeja = None
        self._mutex = None
        self._eventos: dict[str, sistema.Evento] = {}
        self._hilo_eventos: threading.Thread | None = None
        self._info = tray.InfoBandeja()
        self._corriendo = False
        self._cerrando = False
        self._avisado_ocultar = False
        self.avisos_arranque: list[str] = []

    # -- arranque -------------------------------------------------------------------------------------------------------------
    def iniciar(self) -> bool:
        """Prepara todo. ``False`` si ya hay otra instancia (se le pide que muestre su panel)."""
        self._mutex = sistema.Mutex(self._nombres["mutex"])
        if self._mutex.ya_existia:
            self._mutex.cerrar()
            existente = None if self._oculto else sistema.Evento.abrir(self._nombres["mostrar"])
            if existente is not None:
                existente.activar()
                existente.cerrar()
            return False
        try:
            self._montar()
        except BaseException:
            self._parar_todo()
            raise
        return True

    def _montar(self) -> None:
        conf, avisos = perfiles.cargar(self.ruta_config)
        self._no_guardar = conf.no_guardar
        self.avisos_arranque = list(avisos)
        self._reconectar_pendientes()
        monitores = self._listar()
        if not monitores:
            raise display.MonitorNoEncontrado("no se ha encontrado ningún monitor activo.")
        self._comprobar_instalacion()
        self._recuperar_sesion_muerta(monitores)  # antes de crear la sesión: así la rampa que queda ya es la buena
        for clave in ("mostrar", "desactivar", "peticion"):
            self._eventos[clave] = sistema.Evento(self._nombres[clave])
        self._eventos["parar"] = sistema.Evento()  # local: despierta al hilo de eventos al cerrar
        self.sesion = self._crear_sesion(monitores)
        self.sesion.iniciar()
        self._resolver_pendientes()
        self._anotar_originales()
        self.estado = Estado(conf, monitores)
        self._sincronizar_apagadas()
        if self._raiz_dada is None:
            sistema.activar_dpi()
            sistema.id_de_aplicacion()  # la barra de tareas agrupa y muestra el icono de Vislumbra, también con Python
            self.raiz = tk.Tk()
            self.raiz.withdraw()
        else:
            self.raiz = self._raiz_dada
        self.raiz.report_callback_exception = self._excepcion_tk
        self.panel = Panel(self.raiz, self.estado, self, self._reloj)
        self._crear_aplicador()
        self._corriendo = True
        self._hilo_eventos = threading.Thread(target=self._bucle_eventos, name="vislumbra-eventos", daemon=True)
        self._hilo_eventos.start()
        self._vigilados = self.estado.exes_vigilados()
        self._vigilados_ventana = self.estado.exes_con_ventana()
        self._hilo_procesos = threading.Thread(target=self._bucle_procesos, name="vislumbra-procesos", daemon=True)
        self._hilo_procesos.start()
        self._actualizar_info()
        if self._con_bandeja:
            self.bandeja = tray.Bandeja(self._accion_de_bandeja, lambda: self._info)
            self.bandeja.iniciar()
        for texto in self.avisos_arranque:
            self.panel.mensaje(texto, AVISO, 20)
        for m in self.sesion.originales_modificados():
            self.panel.mensaje(
                f"{self.estado.nombre_visible(m.clave)} ya tenía una rampa modificada (otra herramienta o un perfil de color); "
                "al salir se restaurará esa. Si prefieres partir de la neutra, elige «Partir de la rampa neutra» en el menú de la bandeja.",
                AVISO, 20,
            )
        self._arranque_activo = self._arranque.esta_activado()
        if self._arranque_activo and not self._arranque.apunta_a_algo_que_existe():
            self.panel.mensaje("El acceso directo de «Iniciar con Windows» apunta a un programa que ya no existe: "
                               "desactívalo y vuelve a activarlo desde el menú de la bandeja.", AVISO, 30)
        self._actualizar_info()
        self._iniciar_atajos()
        self._iniciar_energia()
        self._avisar_si_se_actualizo()
        threading.Thread(target=self._limpiar_restos, name="vislumbra-limpieza", daemon=True).start()
        if self.estado.actualizaciones_al_abrir:
            self._busqueda_auto = self.raiz.after(self._espera_actualizacion_ms, self._buscar_actualizacion_auto)
        self.rampas_cambiaron()  # aplica lo guardado: el perfil activo y los fijos
        if not self._oculto:
            self.panel.mostrar()
        self.raiz.after(INTERVALO_COLA_MS, self._procesar_cola)

    def _crear_aplicador(self) -> None:
        extra = {} if self._intervalo_vigilancia is None else {"intervalo_vigilancia": self._intervalo_vigilancia}
        self.aplicador = Aplicador(
            self.sesion, lambda aviso: self.cola.put(("aviso", aviso)), leer=self._leer, listar=self._listar, reloj=self._reloj,
            al_cambiar_estado=self._anotar_sesion, **extra,
        )
        self.aplicador.iniciar()

    def _comprobar_instalacion(self) -> None:
        """Con el ``.exe``: avisa si a la carpeta de la app le falta algo (copiada a medias, un antivirus…). Solo avisa: sigue abriendo."""
        carpeta = self._instalacion.carpeta
        if carpeta is None:
            return
        faltan = instalacion_mod.faltantes(carpeta, self._instalacion.exe)
        if faltan:
            self._registrar("Instalación incompleta: falta " + "; ".join(faltan) + ".")
            self.avisos_arranque.append(
                "La instalación de Vislumbra está incompleta: falta " + ", ".join(faltan) + ". Descarga otra vez el zip de la última "
                "versión y descomprímelo entero (no copies solo el .exe), o restaura lo que haya borrado el antivirus."
            )

    # -- sesión que murió sin restaurar (etapa 1, idea 2) ---------------------------------------------------------------------------
    def _recuperar_sesion_muerta(self, monitores: list[display.Monitor]) -> None:
        """Si hay un marcador, la sesión anterior terminó sin restaurar. A cada monitor cuya rampa sigue siendo **exactamente la que
        Vislumbra puso** se le devuelve la que traía antes (la neutra, salvo que fuese otra). Lo que no coincide no es nuestro y no se toca.
        Lo que no se pueda resolver (monitor ausente, o que no deja leer o escribir) sigue anotado."""
        if not self._viva.existe():
            return
        anotado = self._viva.leer()
        devueltos, fallidos = self._devolver_rampas(monitores, anotado)
        presentes = {sesionviva.huella(m.clave) for m in monitores}
        self._viva.conservar({h: n for h, n in anotado.items() if h in fallidos or h not in presentes})
        self._registrar(f"Sesión anterior sin cerrar: {devueltos} monitor(es) con la rampa devuelta, {len(self._viva.pendientes)} pendiente(s).")
        if devueltos:
            self.avisos_arranque.append(
                "La vez anterior Vislumbra no se cerró bien (cuelgue, corte de luz o cierre a la fuerza) y dejó puesta una rampa. "
                f"Se ha devuelto la rampa original a {devueltos} monitor(es)."
            )

    def _devolver_rampas(self, monitores: list[display.Monitor], anotado: dict) -> tuple[int, set[str]]:
        """Devuelve su rampa a los monitores que aún tienen la anotada. Da cuántos se devolvieron y las huellas de los que fallaron."""
        devueltos, fallidos = 0, set()
        for m in monitores:
            h = sesionviva.huella(m.clave)
            nota = anotado.get(h)
            if nota is None:
                continue
            destino = nota.original if nota.original is not None else color.rampa_identidad()
            try:
                actual = self._leer(m)
                if not display.rampas_coinciden(actual, nota.aplicada) or display.rampas_coinciden(actual, destino):
                    continue
                if nota.original is None:
                    self._restaurar_identidad([m])
                else:
                    self._restaurar_rampa(m, nota.original)
            except display.ErrorPantalla as e:
                self._registrar(f"No se pudo devolver la rampa original a un monitor tras una sesión que no cerró bien: {e}")
                fallidos.add(h)
                continue
            devueltos += 1
        return devueltos, fallidos

    def _resolver_pendientes(self) -> None:
        """Con la sesión ya iniciada: si de un monitor pendiente se leyó como «original» la rampa que dejó la sesión muerta, se le
        pone la suya de verdad (y al restaurar volverá a ella). Si lo leído es otra cosa, la anotación ya no vale y se olvida."""
        self._fijados = set()
        pendientes = dict(self._viva.pendientes)
        if not pendientes:
            return
        for m in self.sesion.monitores:
            h = sesionviva.huella(m.clave)
            nota = pendientes.get(h)
            if nota is None:
                continue
            destino = nota.original if nota.original is not None else color.rampa_identidad()
            leida = self.sesion.original(m.numero)
            if display.rampas_coinciden(leida, nota.aplicada) and not display.rampas_coinciden(leida, destino):
                self.sesion.fijar_original(m.numero, destino)
                self._fijados.add(h)
            else:
                del pendientes[h]
        self._viva.conservar(pendientes)

    def _anotar_originales(self) -> None:
        """Guarda las rampas no neutras que traían los monitores al abrir (otra herramienta o un perfil de color)."""
        propias = {}
        self._ajenos_pendientes = list(self.sesion.originales_modificados())
        for m in self._ajenos_pendientes:
            propias[m.clave] = self.sesion.original(m.numero)
        self._originales_ajenos = propias

    def _anotar_sesion(self, aplicadas: dict[int, list[int]]) -> None:
        """Hilo del aplicador: deja anotado qué rampas hay puestas (``sesion.json``). Un fallo de disco no estorba."""
        claves = {m.numero: m.clave for m in self.sesion.monitores}
        try:
            self._viva.registrar({claves[n]: r for n, r in aplicadas.items() if n in claves}, self._originales_ajenos)
        except OSError:
            pass

    def ejecutar(self) -> int:
        """Arranca y atiende hasta que se sale. Devuelve el código de salida."""
        if not self.iniciar():
            return 0
        try:
            self.raiz.mainloop()
        finally:
            self._parar_todo()
            if self._raiz_dada is None:
                try:
                    self.raiz.destroy()
                except tk.TclError:
                    pass
        return 0

    # -- Controlador del panel -----------------------------------------------------------------------------------------------------
    def rampas_cambiaron(self) -> None:
        if self.aplicador is not None and not self._cerrando:
            self.aplicador.pedir(self.estado.rampas())
        self._actualizar_info()

    def persistir(self) -> None:
        self._vigilados = self.estado.exes_vigilados()  # por si cambiaron los programas asociados
        self._vigilados_ventana = self.estado.exes_con_ventana()
        self._registrar_atajos()  # por si cambiaron los atajos o los perfiles que tienen atajo
        if self._no_guardar:
            if self.panel is not None:
                self.panel.mensaje("La configuración no se guarda: al abrir no se pudo leer. Cierra Vislumbra y vuelve a abrirla.", AVISO, 15)
            return
        try:
            perfiles.guardar_en(self.estado.conf_persistible(), self.ruta_config)
        except OSError as e:
            if self.panel is not None:
                self.panel.mensaje(f"No se pudo guardar la configuración: {e}", PELIGRO, 15)

    def ocultar_panel(self) -> None:
        self.panel.ocultar()
        if not self._avisado_ocultar and self.bandeja is not None:
            self._avisado_ocultar = True
            self.bandeja.avisar("Vislumbra sigue en marcha", "Está en la bandeja del sistema. Clic en el icono para abrir el panel.")

    def salir(self) -> None:
        """Salida ordenada: preguntar por lo no guardado, guardar, parar el hilo, restaurar y cerrar."""
        if self._cerrando:
            return
        if self.estado.sin_guardar():
            self.panel.mostrar()
        if not self.panel.confirmar_salida():
            return
        self._cerrando = True
        self.persistir()
        self._parar_todo()

    # -- estado de la bandeja ------------------------------------------------------------------------------------------------------
    def _actualizar_info(self) -> None:
        e = self.estado
        self._info = tray.InfoBandeja(
            activo_on=e.activo_on, perfil_activo=e.activo, perfiles=tuple(e.nombres()), ab=e.ab and e.activo_on,
            grupos=tuple(e.grupos()), arranque=self._arranque_activo,
            atajos={k: c.mostrar() for k, c in e.atajos.elementos()}, actualizacion=self._version_nueva(),
            rampas_ajenas=len(self._ajenos_pendientes),
        )
        if self.bandeja is not None:
            self.bandeja.actualizar()

    # -- hilos ----------------------------------------------------------------------------------------------------------------------------
    def _accion_de_bandeja(self, accion: str | None, argumento: str | None) -> None:
        self.cola.put(("bandeja", accion, argumento))  # hilo de pystray: solo encola

    def _bucle_eventos(self) -> None:
        nombres = ("mostrar", "desactivar", "peticion", "parar")
        eventos = [self._eventos[n] for n in nombres]
        while True:
            try:
                i = sistema.esperar_alguno(eventos, None)
            except sistema.ErrorSistema:
                return
            if nombres[i] == "parar":
                return
            self.cola.put((nombres[i],))

    def _procesar_cola(self) -> None:
        try:
            while True:
                try:
                    tarea = self.cola.get_nowait()
                except queue.Empty:
                    break
                self._despachar(tarea)
            e = self.estado
            if e is not None and e.aviso_aplazado and e.editando is None:  # terminó la edición: se aplica lo que un programa pidió
                self._procesos_cambiaron(*self._ultimos_procesos)
        finally:
            if self._corriendo:
                self.raiz.after(INTERVALO_COLA_MS, self._procesar_cola)

    def _despachar(self, tarea: tuple) -> None:
        tipo = tarea[0]
        if tipo == "mostrar":
            self.panel.mostrar()
        elif tipo == "desactivar":
            self._desactivar_por_reset()
        elif tipo == "peticion":
            self._atender_peticion()
        elif tipo == "aviso":
            self._atender_aviso(tarea[1])
        elif tipo == "bandeja":
            self._atender_bandeja(tarea[1], tarea[2])
        elif tipo == "atajo":
            self._atender_atajo(tarea[1])
        elif tipo == "emergencia":
            self._atender_emergencia()
        elif tipo == "energia":
            self._atender_energia(tarea[1])
        elif tipo == "actualizacion":
            self._atender_actualizacion(tarea[1])
        elif tipo == "actualizacion_fallida":  # en silencio: solo se quita el «Buscando…» si sigue en pantalla
            if self.panel.lbl_aviso.cget("text") == "Buscando actualizaciones…":
                self.panel.mensaje("", TEXTO_SUAVE, 0)
        elif tipo == "procesos":
            self._procesos_cambiaron(tarea[1], tarea[2] if len(tarea) > 2 else None)

    # -- acciones --------------------------------------------------------------------------------------------------------------------------
    def _refrescar_todo(self, persistir: bool = False) -> None:
        self.panel.refrescar()
        self.rampas_cambiaron()
        if persistir:
            self.persistir()

    def _atender_bandeja(self, accion: str | None, argumento: str | None) -> None:
        e = self.estado
        try:
            if accion == tray.MOSTRAR_OCULTAR:
                self.panel.alternar()  # trae el panel al frente si está oculto, minimizado o tapado; si se ve entero, lo oculta
            elif accion == tray.ALTERNAR_ACTIVO:
                e.poner_activo(not e.activo_on)
                self._refrescar_todo()
            elif accion == tray.PERFIL and argumento is not None:
                e.cambiar_activo(argumento)
                self._refrescar_todo(persistir=True)
            elif accion == tray.SIGUIENTE:
                e.mover_activo(+1)
                self._refrescar_todo(persistir=True)
            elif accion == tray.COMPARAR:
                if e.activo_on:
                    e.alternar_ab()
                    self._refrescar_todo()
            elif accion == tray.ATAJOS:
                self.panel.mostrar()
                self.panel.abrir_atajos()
            elif accion in (tray.AJUSTES, tray.ACTUALIZACION):
                self.panel.mostrar()
                self.panel.abrir_ajustes()  # con una versión nueva conocida se abre en Actualizaciones
            elif accion == tray.PROGRAMAS:
                self.panel.mostrar()
                self.panel.abrir_programas()
            elif accion == tray.ARRANQUE:
                self._alternar_arranque()
            elif accion == tray.PARTIR_NEUTRA:
                self._partir_de_neutra()
            elif accion == tray.SALIR:
                self.salir()
        except perfiles.ErrorPerfil as err:
            self.panel.mensaje(str(err), PELIGRO)

    def _partir_de_neutra(self) -> None:
        """Menú de la bandeja: los monitores que traían una rampa ajena pasan a tomar la neutra como «la original»."""
        monitores = list(self._ajenos_pendientes)
        if not monitores:
            return
        try:
            self.sesion.partir_de_neutra([m.numero for m in monitores])
        except display.ErrorPantalla as e:
            self.panel.mensaje(str(e), PELIGRO, 20)
            return
        self._registrar(f"Se tomó la rampa neutra como original en {len(monitores)} monitor(es) que traían otra.")
        self._anotar_originales()
        self._actualizar_info()
        self.panel.mensaje(f"Hecho: {len(monitores)} monitor(es) parten ahora de la rampa neutra (al salir volverán a ella).", AVISO, 15)

    def _alternar_arranque(self) -> None:
        """«Iniciar con Windows»: crea o borra el acceso directo de la carpeta Inicio (sin registro)."""
        try:
            if self._arranque.esta_activado():
                self._arranque.desactivar()
                texto = "Vislumbra ya no se iniciará con Windows."
            else:
                self._arranque.activar()
                texto = "Vislumbra se iniciará con Windows (acceso directo en la carpeta Inicio, solo el icono)."
            self.panel.mensaje(texto, TEXTO_SUAVE, 10)
        except self._arranque.ErrorArranque as err:
            self.panel.mensaje(str(err), PELIGRO, 15)
        self._arranque_activo = self._arranque.esta_activado()
        self._actualizar_info()

    def menu_inicio_activo(self) -> bool:
        return self._menu_inicio.esta_activado()

    def poner_menu_inicio(self, activar: bool) -> str | None:
        """Casilla de Ajustes → General: crea o borra el acceso directo del menú Inicio (sin registro). ``None`` si salió bien;
        si no, el motivo, para mostrarlo junto a la casilla."""
        try:
            if activar:
                self._menu_inicio.activar()
            else:
                self._menu_inicio.desactivar()
        except self._arranque.ErrorArranque as err:
            return str(err)
        return None

    # -- apagar y encender pantallas (fase 9) ---------------------------------------------------------------------------------
    def poner_pantalla(self, clave: str, encendida: bool) -> str | None:
        """Casilla de una pestaña de monitor: lo enciende o lo apaga al instante, sin confirmación. ``None`` si salió bien; si
        no, el motivo, que el panel muestra. La última pantalla activa nunca se apaga (lo comprueba ``pantallas``)."""
        try:
            if encendida:
                self._pantallas.encender(clave)
            else:
                m = next((m for m in self.sesion.monitores if m.clave == clave), None)
                if m is None:
                    return "Ese monitor ya no está activo."
                if self.aplicador is not None:
                    self.aplicador.parar()  # si no, su vigilancia volvería a poner la rampa del perfil justo después de restaurarla
                try:
                    self.sesion.restaurar(solo=[m.numero])  # su rampa original, antes de apagarlo
                except display.ErrorPantalla as e:
                    self._registrar(f"No se pudo restaurar la rampa del monitor {m.numero} antes de apagarlo: {e}")
                self._propias.add(clave)
                self._pantallas.apagar(m.dispositivo, clave, self.estado.nombre_visible(clave))
        except pantallas.ErrorPantallas as err:
            return str(err)
        finally:
            self._pantallas_cambiaron()
        return None

    def _neutralizar_los_que_vuelven(self, monitores: list[display.Monitor], antes: set[str]) -> None:
        """Un monitor que Vislumbra apagó puede volver con la rampa que tenía (la de un perfil). La sesión nueva la tomaría como
        «la original» y «Normal», «Desactivado» y salir devolverían esa en vez de la neutra: el monitor quedaba «bugueado»."""
        vuelven = [m for m in monitores if m.clave in self._propias and m.clave not in antes]
        if not vuelven:
            return
        try:
            self._restaurar_identidad(vuelven)
        except display.ErrorPantalla as e:
            self._registrar(f"No se pudo dejar neutra la rampa de un monitor que volvió: {e}")
        self._propias.difference_update(m.clave for m in vuelven)

    def _pantallas_cambiaron(self) -> None:
        self._cambio_propio_hasta = self._reloj() + 3.0  # el aplicador puede avisar de este mismo cambio un instante después
        self._sincronizar_apagadas()
        self._recrear_sesion(avisar=False)

    def _sincronizar_apagadas(self) -> None:
        self.estado.actualizar_apagadas([PestanaApagada(p.clave, p.nombre) for p in self._pantallas.apagadas()])  # el nombre que se ve lo pone el estado

    def _reconectar_pendientes(self, motivo: str = "") -> bool:
        """Vuelve a encender lo que Vislumbra apagó y no llegó a reconectar (la app murió, o emergencia o ``--reset``)."""
        try:
            if not self._pantallas.hay_pendientes():
                return False
            self._propias.update(a.clave for a in self._pantallas.apagadas())
            self._pantallas.encender_todo()
            self._neutralizar_los_que_vuelven(self._listar(), set())
        except pantallas.ErrorPantallas as e:
            self._registrar(f"No se pudieron reconectar las pantallas: {e}")
            self.avisos_arranque.append(f"No se pudieron volver a encender las pantallas apagadas: {e}")
            return False
        self._registrar("Pantallas apagadas por Vislumbra: vueltas a encender." + (f" ({motivo})" if motivo else ""))
        if motivo:
            return True
        self.avisos_arranque.append("Se volvieron a encender las pantallas que Vislumbra tenía apagadas (la app no llegó a reconectarlas).")
        return True

    def _reconectar_y_refrescar(self, motivo: str) -> None:
        if self._reconectar_pendientes(motivo):
            self._pantallas_cambiaron()

    def _desactivar_por_reset(self) -> None:
        """``--reset`` desde la terminal: la app suelta la pantalla y se queda desactivada."""
        self._reconectar_y_refrescar("--reset")
        self.estado.poner_activo(False)
        self._refrescar_todo()
        self.panel.mensaje("Desactivado por --reset: pantalla original. Pulsa «Activo» para volver a aplicar.", AVISO, 20)
        if self.bandeja is not None:
            self.bandeja.avisar("Vislumbra desactivado", "Se aplicó --reset desde la terminal.")

    def _atender_peticion(self) -> None:
        """``--perfil`` desde la terminal: lee y borra ``peticion.txt`` y cambia el perfil activo."""
        try:
            texto = self.ruta_peticion.read_text(encoding="utf-8").strip()
            self.ruta_peticion.unlink(missing_ok=True)
        except OSError:
            return
        try:
            if texto == PETICION_SIGUIENTE:
                nombre = self.estado.mover_activo(+1)
            elif texto.startswith(PETICION_PERFIL):
                self.estado.cambiar_activo(texto[len(PETICION_PERFIL):])
                nombre = self.estado.activo
            else:
                self.panel.mensaje("Petición de la terminal no reconocida.", PELIGRO)
                return
        except perfiles.ErrorPerfil as err:
            self.panel.mensaje(str(err), PELIGRO)
            return
        self._refrescar_todo(persistir=True)
        self.panel.mensaje(f"Perfil cambiado desde la terminal: «{nombre}».", TEXTO_SUAVE)
        if self.bandeja is not None:
            self.bandeja.avisar("Perfil cambiado", f"Perfil activo: {nombre}")

    def _atender_aviso(self, a: Aviso) -> None:
        if a.tipo == "aplicado":
            return
        if a.tipo == "monitores":
            if self._reloj() < self._cambio_propio_hasta:  # lo que acabamos de cambiar con una casilla ya está atendido
                try:
                    if Aplicador._firma(self._listar()) == Aplicador._firma(self.sesion.monitores):
                        return
                except (display.ErrorPantalla, OSError):
                    pass
            self._recrear_sesion()
            return
        color_ = PELIGRO if a.tipo in ("rechazo", "error") else AVISO
        prefijo = "Windows no aceptó la rampa: " if a.tipo == "rechazo" else ""
        self.panel.mensaje(prefijo + a.mensaje, color_, 15)
        if a.tipo == "conflicto" and self.bandeja is not None:
            self.bandeja.avisar("Conflicto con otra herramienta de color", a.mensaje)

    def _recrear_sesion(self, avisar: bool = True) -> None:
        """Cambió la lista de monitores (o hay que recuperarse de una suspensión): se restaura lo que se pueda y se
        vuelve a empezar con la lista nueva. Si Windows aún no tiene las pantallas listas, la app queda en pausa y
        **lo reintenta sola** cada pocos segundos (I-14: antes se quedaba parada para siempre)."""
        if self._cerrando:
            return
        self._cancelar_reintento()
        self._registrar("Recreando la sesión de pantalla.")
        if self.aplicador is not None:
            self.aplicador.parar()
        try:
            self.sesion.cerrar()
        except display.ErrorPantalla as e:
            self.panel.mensaje(str(e), PELIGRO)
        try:
            monitores = self._listar()
            if not monitores:
                raise display.MonitorNoEncontrado("no se encuentra ningún monitor activo.")
            self._neutralizar_los_que_vuelven(monitores, {m.clave for m in self.sesion.monitores})
            self._devolver_rampas(monitores, self._viva.pendientes)  # un monitor pendiente puede haber vuelto
            nueva = self._crear_sesion(monitores)
            try:
                nueva.iniciar()
            except BaseException:
                try:
                    nueva.cerrar()
                except Exception:  # noqa: BLE001 - lo importante es el error original
                    pass
                raise
        except (display.ErrorPantalla, OSError) as e:
            if isinstance(e, display.MonitorNoEncontrado):
                texto = "No se encuentra ningún monitor activo. Vislumbra está en pausa; se reintentará solo."
            else:
                texto = f"No se pudo recuperar la pantalla ({e}). Vislumbra está en pausa; se reintentará solo."
            self._registrar(texto)
            self.panel.mensaje(texto, PELIGRO, 30)
            self._programar_reintento()
            return
        self.sesion = nueva
        self._resolver_pendientes()
        self._anotar_originales()
        self.estado.actualizar_monitores(monitores)
        self._crear_aplicador()
        self._refrescar_todo()
        self._registrar(f"Sesión recreada con {len(monitores)} monitor(es).")
        if not avisar:
            return
        self.panel.mensaje("Cambió la lista de monitores: se han vuelto a aplicar los perfiles.", AVISO, 15)
        if self.bandeja is not None:
            self.bandeja.avisar("Cambió la lista de monitores", "Vislumbra ha vuelto a aplicar los perfiles guardados.")

    def _programar_reintento(self) -> None:
        self._reintento = self.raiz.after(self._reintento_ms, self._reintentar)

    def _reintentar(self) -> None:
        self._reintento = None
        self._recrear_sesion()

    def _cancelar_reintento(self) -> None:
        if self._reintento is not None:
            try:
                self.raiz.after_cancel(self._reintento)
            except tk.TclError:
                pass
            self._reintento = None

    # -- actualizaciones (fase 7) ----------------------------------------------------------------------------------------------
    def comprobar_actualizacion(self) -> actualizaciones.Resultado:
        """Lo que usa la ventana de Ajustes (en su propio hilo): pregunta a GitHub. Lanza ``ErrorActualizacion``."""
        return self._comprobador()

    def recordar_actualizacion(self, resultado: actualizaciones.Resultado) -> None:
        self.ultima_actualizacion = resultado
        self._indicar_actualizacion()

    def _version_nueva(self) -> str | None:
        r = self.ultima_actualizacion
        return r.ultima if r is not None and r.estado == actualizaciones.NUEVA else None

    def _indicar_actualizacion(self) -> None:
        """Punto en el engranaje y entrada en la bandeja mientras haya una versión nueva conocida."""
        if self.panel is not None:
            self.panel.marcar_actualizacion(self._version_nueva())
        self._actualizar_info()

    # -- actualizar sola: descargar, verificar y reemplazar (fase 8) ----------------------------------------------------------
    @property
    def carpeta_instalacion(self) -> str:
        return str(self._instalacion.carpeta or "")

    def puede_actualizar(self, r: actualizaciones.Resultado) -> str | None:
        """``None`` si se puede actualizar sola; si no, el motivo (en minúsculas, para seguir a «No se puede actualizar sola: »)."""
        if r.paquete is None:
            motivo = r.motivo_sin_paquete or "la release no incluye un paquete instalable"
        else:
            motivo = self._instalacion.motivo_no_disponible()
        return None if motivo is None else motivo[:1].lower() + motivo[1:]

    def preparar_actualizacion(self, r: actualizaciones.Resultado, progreso, cancelado) -> Path:
        """Hilo de la ventana de Ajustes: descarga el zip (comprobando tamaño y SHA-256), verifica y descomprime la versión
        nueva en la carpeta temporal y devuelve su carpeta. Lanza ``ErrorPaquete`` o ``Cancelado``; si falla no deja restos."""
        estacion = self._instalacion.temporal / r.ultima
        shutil.rmtree(estacion, ignore_errors=True)
        self._registrar(f"Actualización: descargando la versión {r.ultima} ({r.paquete.tamano} bytes).")
        try:
            zip_ = self._descargar(r.paquete, estacion / "descarga", progreso, cancelado)
            carpeta = self._extraer(zip_, estacion / "nueva")
            Path(zip_).unlink(missing_ok=True)
        except BaseException as e:
            shutil.rmtree(estacion, ignore_errors=True)
            self._registrar(f"Actualización: no se completó ({type(e).__name__}: {e}).")
            raise
        self._registrar(f"Actualización: versión {r.ultima} descargada y verificada; lista para instalar.")
        return carpeta

    def instalar_actualizacion(self, carpeta_nueva: Path) -> bool:
        """Hilo principal: lanza el ayudante (desde una copia en ``%TEMP%``) y cierra la app, que restaura la pantalla. El
        ayudante espera a que termine, reemplaza los archivos y la vuelve a abrir. ``False`` si no se pudo o se canceló."""
        if self._cerrando or self._instalacion.carpeta is None:
            return False
        if self.estado.sin_guardar():
            self.panel.mostrar()
        if not self.panel.confirmar_salida():
            self._registrar("Actualización cancelada: había cambios sin guardar y se eligió cancelar.")
            return False
        try:
            self._lanzar_ayudante(Path(carpeta_nueva))
        except OSError as e:
            self._registrar(f"Actualización: no se pudo lanzar el ayudante ({e}).")
            self.panel.mensaje(f"No se pudo iniciar la actualización: {e}", PELIGRO, 20)
            return False
        self._registrar("Actualización: la app se cierra y el ayudante reemplaza los archivos.")
        self._cerrando = True
        self.persistir()
        self._parar_todo()
        return True

    def _lanzar_ayudante(self, carpeta_nueva: Path) -> None:
        origen = self._instalacion.ayudante
        destino = Path(tempfile.mkdtemp(prefix="vislumbra-actualizador-")) / instalacion_mod.NOMBRE_AYUDANTE
        shutil.copy2(origen, destino)  # no se ejecuta desde la carpeta que va a reemplazar
        self._lanzador([
            str(destino), "--pid", str(os.getpid()), "--instalacion", str(self._instalacion.carpeta), "--nueva", str(carpeta_nueva),
            "--exe", self._instalacion.exe, "--registro", str(bitacora.ruta_registro()), "--",  # sin argumentos: la app se abre normal
        ])

    @staticmethod
    def _lanzar_proceso_desacoplado(orden: list[str]) -> None:
        subprocess.Popen(
            orden, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )

    def _limpiar_restos(self) -> None:
        """Al arrancar: borra lo que dejó una actualización anterior (la descarga y las copias del ayudante en ``%TEMP%``)."""
        shutil.rmtree(self._instalacion.temporal, ignore_errors=True)
        for resto in Path(tempfile.gettempdir()).glob("vislumbra-actualizador-*"):
            shutil.rmtree(resto, ignore_errors=True)  # si el ayudante aún corre, su carpeta sigue bloqueada y se queda

    def _avisar_si_se_actualizo(self) -> None:
        """Si la versión que arranca es más nueva que la de la vez anterior, lo dice (y lo anota): confirma que la actualización
        sola (o a mano) salió bien. Se recuerda la versión en ``version.txt`` junto a la configuración."""
        carpeta = self.ruta_config.parent if self.ruta_config is not None else perfiles.carpeta_config()
        archivo = Path(carpeta) / "version.txt"
        try:
            anterior = archivo.read_text(encoding="utf-8").strip()
        except OSError:
            anterior = ""
        if anterior != __version__:
            try:
                archivo.parent.mkdir(parents=True, exist_ok=True)
                archivo.write_text(__version__ + "\n", encoding="utf-8")
            except OSError:
                pass
        if anterior and actualizaciones.es_mas_nueva(__version__, anterior):
            self._registrar(f"Vislumbra se actualizó de la versión {anterior} a la {__version__}.")
            self.panel.mensaje(f"Vislumbra se actualizó de la versión {anterior} a la {__version__}.", TEXTO_SUAVE, 20)

    def _buscar_actualizacion_auto(self) -> None:
        """Casilla «Buscar al abrir la app»: una sola vez, en un hilo, sin molestar si falla."""
        self._busqueda_auto = None
        if self._cerrando:
            return
        self._registrar("Buscando actualizaciones (casilla «Buscar al abrir la app» marcada).")
        self.panel.mensaje("Buscando actualizaciones…", TEXTO_SUAVE, 6)  # que se vea que la búsqueda ocurre
        threading.Thread(target=self._consultar_actualizacion_auto, name="vislumbra-actualizaciones", daemon=True).start()

    def _consultar_actualizacion_auto(self) -> None:
        try:
            resultado = self._comprobador()
        except actualizaciones.ErrorActualizacion as e:
            self._registrar(f"Búsqueda automática de actualizaciones sin resultado: {e}")
            self.cola.put(("actualizacion_fallida",))
            return
        except Exception as e:  # noqa: BLE001 - no debe molestar ni romper nada
            self._registrar(f"Búsqueda automática de actualizaciones sin resultado ({type(e).__name__}).")
            self.cola.put(("actualizacion_fallida",))
            return
        self.cola.put(("actualizacion", resultado))  # hilo secundario: solo encola

    def _atender_actualizacion(self, r: actualizaciones.Resultado) -> None:
        if self._cerrando:
            return
        self.ultima_actualizacion = r
        self._indicar_actualizacion()
        if r.estado != actualizaciones.NUEVA:
            self._registrar(f"Búsqueda automática de actualizaciones: al día ({r.instalada}).")
            self.panel.mensaje(f"Vislumbra está al día ({r.instalada}).", TEXTO_SUAVE, 8)  # que se vea que la búsqueda ocurrió
            return
        texto = f"Hay una versión nueva: {r.ultima} (tienes la {r.instalada}). Ábrela en Ajustes (el engranaje) → Actualizaciones."
        self._registrar(f"Versión nueva disponible: {r.ultima}.")
        self.panel.mensaje(texto, AVISO, 30)
        if self.bandeja is not None:
            self.bandeja.avisar("Hay una versión nueva de Vislumbra", f"Vislumbra {r.ultima} está disponible (tienes la {r.instalada}).")

    # -- avisos del sistema: suspensión, sesión y pantallas (I-14) ----------------------------------------------------------
    def _iniciar_energia(self) -> None:
        try:
            self._energia = self._crear_energia(self._al_evento_energia)
            ok = self._energia.iniciar()
        except Exception as e:  # noqa: BLE001 - es una ayuda: sin ella la app sigue funcionando
            self._energia = None
            self._registrar(f"No se pudieron escuchar los avisos de suspensión y sesión: {e}")
            return
        if not ok:
            self._registrar(f"No se pudieron escuchar los avisos de suspensión y sesión: {getattr(self._energia, 'error', '')}")
            try:
                self._energia.parar()
            except Exception:  # noqa: BLE001
                pass
            self._energia = None
            return
        self._registrar(f"Escuchando avisos del sistema {getattr(self._energia, 'registro', {})}.")

    def _al_evento_energia(self, nombre: str) -> None:
        self.cola.put(("energia", nombre))  # hilo de la ventana de energía: solo encola

    def _atender_energia(self, nombre: str) -> None:
        """Hilo principal. Se deja constancia en el registro; tras volver de suspender, desbloquear la sesión o cambiar
        las pantallas se espera un poco (varios avisos seguidos cuentan como uno) y se comprueba que todo siga vivo."""
        self._registrar(f"Aviso del sistema: {nombre}. {self._estado_vivo()}")
        if nombre in (energia.REANUDAR, energia.SESION_DESBLOQUEADA, energia.PANTALLAS) and not self._cerrando:
            if self._comprobacion is not None:
                try:
                    self.raiz.after_cancel(self._comprobacion)
                except tk.TclError:
                    pass
            self._comprobacion = self.raiz.after(self._espera_comprobacion_ms, self._comprobar_tras_evento)

    def _comprobar_tras_evento(self) -> None:
        self._comprobacion = None
        if self._cerrando:
            return
        self._registrar(f"Comprobación tras el aviso. {self._estado_vivo()}")
        ap = self.aplicador
        recrear = ap is None or not ap.vivo or ap.monitores_cambiaron or self._reintento is not None
        if not recrear:
            try:
                recrear = Aplicador._firma(self._listar()) != Aplicador._firma(self.sesion.monitores)
            except (display.ErrorPantalla, OSError) as e:
                self._registrar(f"No se pudo listar las pantallas ahora ({e}); sigue la vigilancia normal.")
        if recrear:
            self._recrear_sesion()
        g = self._gestor
        if g is not None and not getattr(g, "vivo", True):
            self._registrar("El hilo de atajos había muerto: se crea otro.")
            try:
                g.parar()
            except Exception:  # noqa: BLE001
                pass
            self._gestor, self._mapa_registrado = None, None
            self._iniciar_atajos()
        else:
            self._registrar_atajos(forzar=True)  # por si Windows soltó alguna combinación

    def _estado_vivo(self) -> str:
        ap, g = self.aplicador, self._gestor
        partes = [
            f"aplicador {'vivo' if ap is not None and ap.vivo else 'parado'}",
            "lista de monitores cambiada" if ap is not None and ap.monitores_cambiaron else "monitores sin cambios",
            "atajos " + ("sin hilo" if g is None else "vivos" if getattr(g, "vivo", True) else "muertos"),
            f"reintento {'pendiente' if self._reintento is not None else 'ninguno'}",
        ]
        return "Estado: " + ", ".join(partes) + "."

    @staticmethod
    def _registrar(texto: str) -> None:
        """Una línea con la hora en la salida de errores; sin consola va a ``vislumbra.log`` (ver ``bitacora.py``)."""
        print(f"[{time.strftime('%H:%M:%S')}] {texto}", file=sys.stderr)

    # -- cierre -------------------------------------------------------------------------------------------------------------------------------
    # -- atajos de teclado globales ---------------------------------------------------------------------------------------------
    @property
    def gestor_atajos(self):
        return self._gestor

    def _iniciar_atajos(self) -> None:
        try:
            self._gestor = self._crear_gestor(self._al_atajo)
            self._gestor.iniciar()
        except teclado.ErrorTeclado as e:
            self._gestor = None
            self.panel.mensaje(f"Los atajos de teclado no están disponibles: {e}", PELIGRO, 30)
            return
        self._registrar_atajos(forzar=True)

    def _registrar_atajos(self, forzar: bool = False) -> None:
        """Registra en Windows los atajos del estado (solo si cambiaron). Los que fallan se avisan, sin impedir nada."""
        if self._gestor is None or self._cerrando:
            return
        mapa = self.estado.mapa_atajos()
        if not forzar and mapa == self._mapa_registrado:
            return
        try:
            resultados = self._gestor.aplicar(mapa)
        except teclado.ErrorTeclado as e:
            self.panel.mensaje(f"No se pudieron registrar los atajos: {e}", PELIGRO, 30)
            return
        self._mapa_registrado = dict(mapa)
        self.resultados_atajos = resultados
        self._actualizar_info()  # el menú de la bandeja muestra las combinaciones
        fallidos = [(k, r) for k, r in resultados.items() if not r.ok]
        if not fallidos:
            return
        partes = [f"{atajos.Atajos.etiqueta(k)} ({mapa[k].mostrar()})" for k, _ in fallidos]
        self.panel.mensaje("Atajos en uso por otra aplicación: " + ", ".join(partes) + ". Cámbialos en «Atajos…».", PELIGRO, 30)
        if ("accion", "emergencia") in dict(fallidos) and self.bandeja is not None:
            self.bandeja.avisar("Atajo de emergencia no disponible", f"{mapa[('accion', 'emergencia')].mostrar()} lo usa otra aplicación. Cámbialo en «Atajos…».")

    def _al_atajo(self, clave: tuple[str, str]) -> None:
        """Hilo de atajos. La emergencia suelta la pantalla aquí mismo, sin esperar a la interfaz."""
        if clave == ("accion", "emergencia"):
            if self.aplicador is not None:
                self.aplicador.emergencia()
            self.cola.put(("emergencia",))
        else:
            self.cola.put(("atajo", clave))

    def _atender_atajo(self, clave: tuple[str, str]) -> None:
        """Hilo principal: un atajo hace lo mismo que la entrada equivalente de la bandeja."""
        e = self.estado
        tipo, nombre = clave
        if tipo == atajos.ACCION:
            directas = {
                "siguiente": (tray.SIGUIENTE, None), "comparar": (tray.COMPARAR, None),
                "activo": (tray.ALTERNAR_ACTIVO, None), "panel": (tray.MOSTRAR_OCULTAR, None),
            }
            if nombre in directas:
                self._atender_bandeja(*directas[nombre])
            elif nombre == "anterior":
                e.mover_activo(-1)
                self._refrescar_todo(persistir=True)
            elif nombre == "preciso":
                self.panel.alternar_preciso()
            elif nombre == "apagado_multiple":
                self._atajo_apagado_multiple()
                return  # tiene sus propios avisos
        elif tipo == atajos.PERFIL:
            if not e.activo_on:  # si no, no se vería nada: el atajo reactiva la aplicación
                e.poner_activo(True)
            self._atender_bandeja(tray.PERFIL, nombre)
        self._avisar_atajo(clave)

    # -- atajo de apagado múltiple (Ajustes → Avanzado) -----------------------------------------------------------------------
    def alternar_apagado_multiple(self) -> None:
        """Casilla «Solo la principal» del panel: lo mismo que el atajo (cuenta atrás, cancelar, encender)."""
        self._atajo_apagado_multiple()

    def _atajo_apagado_multiple(self) -> None:
        """Apaga **todas las pantallas menos la principal**, tras una cuenta atrás que se cancela volviendo a pulsar el atajo.
        Con pantallas ya apagadas por Vislumbra, el atajo las vuelve a encender al instante."""
        if self._cuenta_en_marcha is not None:
            self.raiz.after_cancel(self._cuenta_en_marcha)
            self._cuenta_en_marcha = None
            self._decir("Apagado cancelado.", "Las pantallas siguen encendidas.")
            return
        if self._pantallas.hay_pendientes():
            try:
                self._pantallas.encender_todo()
            except pantallas.ErrorPantallas as err:
                self._decir("No se pudieron encender las pantallas", str(err), PELIGRO)
                return
            self._pantallas_cambiaron()
            self._decir("Pantallas encendidas.", "Se volvieron a encender las que estaban apagadas.")
            return
        if not any(not m.principal for m in self.sesion.monitores):
            self._decir("No hay otras pantallas que apagar.", "Solo hay una pantalla activa.")
            return
        segundos, _ = self._cuenta_apagado
        self._cuenta_en_marcha = ""  # en marcha: el primer paso lo pone en el ``after`` de verdad
        self._paso_cuenta_apagado(segundos)

    def _paso_cuenta_apagado(self, restan: int) -> None:
        if restan <= 0:
            self._cuenta_en_marcha = None
            self._apagar_las_demas()
            return
        total, paso_ms = self._cuenta_apagado
        texto = f"Se apagarán las demás pantallas en {restan} s. Púlsalo otra vez (atajo o casilla) para cancelar."
        self.panel.mensaje(texto, AVISO, max(2.0, paso_ms / 1000 * 2))
        if restan == total and self.bandeja is not None:
            self.bandeja.avisar("Apagado de pantallas", f"Se apagarán las demás pantallas en {total} s. La principal queda encendida. Púlsalo otra vez para cancelar.")
        self._cuenta_en_marcha = self.raiz.after(paso_ms, lambda: self._paso_cuenta_apagado(restan - 1))

    def _apagar_las_demas(self) -> None:
        claves = [m.clave for m in self.sesion.monitores if not m.principal]
        errores = []
        for clave in claves:
            error = self.poner_pantalla(clave, False)
            if error:
                errores.append(error)
        if errores:
            self._decir("No se pudieron apagar todas las pantallas", errores[0], PELIGRO)
        else:
            self._decir("Pantallas apagadas. La principal sigue encendida.", "Púlsalo otra vez (atajo o casilla) para encenderlas.")

    def _decir(self, titulo: str, detalle: str, color_: str = AVISO) -> None:
        """Un aviso en el panel y, como puede estar oculto, también en la bandeja."""
        self.panel.mensaje(f"{titulo} {detalle}".strip(), color_, 10)
        if self.bandeja is not None:
            self.bandeja.avisar(titulo, detalle)

    def _avisar_atajo(self, clave: tuple[str, str]) -> None:
        modo = self.estado.atajos.aviso
        if modo == "sonido":
            try:
                import winsound

                winsound.MessageBeep(winsound.MB_OK)
            except (ImportError, RuntimeError):
                pass
        elif modo == "notificacion" and self.bandeja is not None:
            self.bandeja.avisar(atajos.Atajos.etiqueta(clave), f"Perfil activo: {self.estado.activo}")

    def _atender_emergencia(self) -> None:
        """Hilo principal, tras ``Aplicador.emergencia()``: la interfaz se pone al día (Activo apagado) y se avisa siempre.
        Si había pantallas apagadas, también se vuelven a encender todas."""
        self._reconectar_y_refrescar("emergencia")
        self.estado.poner_activo(False)
        if self.aplicador is not None:
            self.aplicador.reanudar()
        self._refrescar_todo()
        texto = "EMERGENCIA: pantalla original. Vislumbra está desactivado; pulsa «Activo» para volver a aplicar."
        self.panel.mensaje(texto, PELIGRO, 60)
        if self.bandeja is not None:
            self.bandeja.avisar("Emergencia", texto)

    # -- perfil automático por programa -----------------------------------------------------------------------------------------
    def _bucle_procesos(self) -> None:
        """Cada segundo mira qué programas asociados están abiertos (y en qué monitor está su ventana) y avisa solo
        cuando cambia algo (hilo aparte)."""
        ultima = None
        while True:
            try:
                abiertos = frozenset(self._leer_procesos()) & self._vigilados
                con_ventana = abiertos & self._vigilados_ventana
                ventanas = dict(self._leer_ventanas(con_ventana)) if con_ventana else {}
                muestra = (abiertos, tuple(sorted(ventanas.items())))
            except OSError:
                muestra = None
            if muestra is not None and muestra != ultima:
                ultima = muestra
                self.cola.put(("procesos", muestra[0], ventanas))
            if self._parar_procesos.wait(self._intervalo_procesos):
                return

    def _procesos_cambiaron(self, abiertos: frozenset[str], ventanas: dict[str, str] | None = None) -> None:
        """Hilo principal: un programa asociado se abrió, se cerró o cambió de monitor; se recalculan los perfiles."""
        e = self.estado
        abiertos = frozenset(abiertos) & e.exes_vigilados()
        self._ultimos_procesos = (abiertos, dict(ventanas or {}))
        self._seguimiento.actualizar(abiertos)
        recordadas = self._monitores_prog.actualizar(abiertos, ventanas or {})
        activo_antes = e.activo
        cambio = e.aplicar_programas(self._seguimiento.orden, recordadas)
        self._exe_auto = e.programa_global
        if e.aviso_aplazado:  # se está editando: el cambio espera (fase 10) y se avisa una vez
            if not self._aviso_aplazado_dado:
                self._aviso_aplazado_dado = True
                self.panel.mensaje("Un programa asociado quiere cambiar el perfil: se aplicará al terminar de editar.", AVISO, 12)
            return
        self._aviso_aplazado_dado = False
        if not cambio:
            return
        self._refrescar_todo()  # sin persistir: lo que ponen los programas no es del usuario
        texto = e.descripcion_programas()
        if texto:
            mensaje = f"Perfil automático: {texto}."
        elif e.activo != activo_antes:
            mensaje = f"Se cerró el programa: vuelve el perfil «{e.activo}»."
        else:
            mensaje = "Se cerró el programa: vuelven los perfiles de antes."
        self.panel.mensaje(mensaje, TEXTO_SUAVE, 10)
        if self.bandeja is not None:
            self.bandeja.avisar("Perfil cambiado", mensaje)

    def _excepcion_tk(self, tipo, valor, traza) -> None:
        if issubclass(tipo, (KeyboardInterrupt, SystemExit)):  # Ctrl+C o cierre de la consola: la sesión ya restauró
            self._cerrando = True
            self._parar_todo()
            return
        print("Error interno:", file=sys.stderr)
        traceback.print_exception(tipo, valor, traza, file=sys.stderr)
        if self.panel is not None:
            try:
                self.panel.mensaje(f"Error interno: {valor}", PELIGRO, 15)
            except tk.TclError:
                pass

    def _parar_todo(self) -> None:
        """Cierre ordenado e idempotente: aplicador, sesión (restaura), bandeja, hilo de eventos, mutex y bucle de Tk.

        Cada paso va aparte: si uno falla, los demás se hacen igualmente (lo importante es restaurar y liberar).
        """
        self._cerrando = True
        self._corriendo = False

        def paso(que: str, accion) -> None:
            try:
                accion()
            except Exception as e:  # noqa: BLE001 - al cerrar no debe quedar nada a medias
                print(f"Aviso: no se pudo {que}: {e}", file=sys.stderr)

        paso("cancelar el reintento", self._cancelar_reintento)
        if self._cuenta_en_marcha:
            paso("cancelar la cuenta atrás del apagado", lambda: self.raiz.after_cancel(self._cuenta_en_marcha))
            self._cuenta_en_marcha = None
        if self._busqueda_auto is not None:
            paso("cancelar la búsqueda de actualizaciones", lambda: self.raiz.after_cancel(self._busqueda_auto))
            self._busqueda_auto = None
        if self._comprobacion is not None:
            paso("cancelar la comprobación", lambda: self.raiz.after_cancel(self._comprobacion))
            self._comprobacion = None
        if self._energia is not None:
            paso("parar los avisos de energía", self._energia.parar)
            self._energia = None

        if self._gestor is not None:
            paso("parar los atajos", self._gestor.parar)
            self._gestor = None
        self._parar_procesos.set()
        if self._hilo_procesos is not None:
            paso("esperar al hilo de procesos", lambda: self._hilo_procesos.join(2.0))
            self._hilo_procesos = None
        if self.aplicador is not None:
            paso("parar el aplicador", self.aplicador.parar)
        if self.sesion is not None:
            def cerrar_sesion():
                self.sesion.cerrar()
                # solo si la pantalla quedó restaurada: si no, el marcador permite repararla al abrir. Lo pendiente de otros monitores se queda.
                self._viva.conservar({h: n for h, n in self._viva.pendientes.items() if h not in self._fijados})

            paso("restaurar la pantalla", cerrar_sesion)
        paso("volver a encender las pantallas apagadas", self._pantallas.encender_todo)  # al cerrar, todo vuelve a la normalidad
        if self.bandeja is not None:
            paso("quitar el icono de la bandeja", self.bandeja.detener)
            self.bandeja = None
        if "parar" in self._eventos:
            paso("avisar al hilo de eventos", self._eventos["parar"].activar)
        if self._hilo_eventos is not None:
            paso("esperar al hilo de eventos", lambda: self._hilo_eventos.join(2.0))
            self._hilo_eventos = None
        for ev in list(self._eventos.values()):
            paso("cerrar un evento", ev.cerrar)
        self._eventos = {}
        if self._mutex is not None:
            paso("liberar la instancia única", self._mutex.cerrar)
            self._mutex = None
        if self.raiz is not None:
            paso("salir del bucle de la interfaz", self.raiz.quit)


# --- Lado de la terminal ------------------------------------------------------------------------------------------------------------
def hay_app_abierta(prefijo: str = sistema.PREFIJO) -> bool:
    """¿Hay otra instancia en marcha? Se comprueba abriendo uno de sus eventos con nombre (no crea nada)."""
    ev = sistema.Evento.abrir(sistema.nombres(prefijo)["mostrar"])
    if ev is None:
        return False
    ev.cerrar()
    return True


def _activar(clave: str, prefijo: str) -> bool:
    ev = sistema.Evento.abrir(sistema.nombres(prefijo)[clave])
    if ev is None:
        return False
    ev.activar()
    ev.cerrar()
    return True


def pedir_desactivar(prefijo: str = sistema.PREFIJO) -> bool:
    """Le pide a la app abierta que suelte la pantalla (para ``--reset``). ``False`` si no hay app."""
    return _activar("desactivar", prefijo)


def pedir_perfil(peticion: str, ruta: Path | None = None, prefijo: str = sistema.PREFIJO) -> bool:
    """Escribe ``peticion.txt`` y avisa a la app abierta. ``False`` si no hay app."""
    if not hay_app_abierta(prefijo):
        return False
    destino = ruta or ruta_peticion()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(peticion + "\n", encoding="utf-8")
    return _activar("peticion", prefijo)
