# SPDX-License-Identifier: GPL-3.0-or-later
"""Modelo del panel, sin Tk ni pantalla: qué se edita, qué rampa va a cada monitor.

``Estado`` guarda lo que el usuario ve y toca: el monitor que mira, el perfil que edita
(el que usa ese monitor), los cambios sin guardar, el tope de los deslizadores, el
«ajuste fuerte», A/B, «Activo» y el modo preciso. La interfaz lee de aquí y el aplicador
recibe de aquí ``rampas()``.

Reglas (``docs/plan-fase-2.md`` §2 y §4):
- Un cambio se aplica en vivo a **todos** los monitores que usan ese perfil.
- «Normal» no se edita: mover un deslizador crea «Perfil N» (sin guardar) y lo asigna
  en lugar de Normal. Un monitor en Normal no recibe rampa (se le devuelve la original).
- Si un movimiento daría una rampa que el validador rechaza, el valor se queda en el
  último válido (por bisección) y se explica el motivo.
- Los tiempos (10 s) se pasan como parámetro ``ahora`` (reloj monótono), para probarlos.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from . import color, escala
from .atajos import Atajos, Combinacion, ErrorAtajo
from .color import Ajuste, ErrorColor, Rampa
from .perfiles import MAX_NOMBRE_MONITOR, NORMAL, TAMANO_MAX, TAMANO_MIN, Configuracion, ErrorPerfil, Perfil, PerfilNoEncontrado, _clave
from .programas import (
    ALCANCE_ACTIVO, ALCANCE_VENTANA, Asociacion, ErrorPrograma, clave_de_alcance, normalizar_alcance, normalizar_exe,
)

SEGUNDOS_CONFIRMACION = 10.0
UMBRAL_FUERTE = 0.40 * color.MAXIMO  # desviación de la identidad a partir de la cual el ajuste es «fuerte»
PARAMETROS_CANAL = ("brillo", "contraste", "gamma")
BISECCIONES = 24


class MonitorLike(Protocol):
    numero: int
    clave: str
    principal: bool


@dataclass(frozen=True)
class ResultadoMover:
    valor: float  # el valor que quedó (puede ser menor que el pedido si hubo tope)
    tope: str | None = None  # motivo, si el deslizador se detuvo
    perfil_creado: str | None = None  # «Perfil N», si se estaba editando Normal


@dataclass
class _Pendiente:
    clave: str  # perfil afectado
    antes: Perfil
    limite: float


@dataclass
class _Automatico:
    """Perfil activado solo por un programa: el que había antes y el que se puso."""

    antes: str
    aplicado: str


@dataclass(frozen=True)
class Pestana:
    numero: int
    principal: bool
    perfil: str
    fijo: bool
    programa: str | None = None  # el programa que le puso el perfil ahora mismo, si lo hay
    clave: str = ""  # clave estable del monitor (para su casilla de apagar)


@dataclass(frozen=True)
class PestanaApagada:
    """Un monitor que Vislumbra apagó: sigue como pestaña atenuada para poder volver a encenderlo."""

    clave: str
    nombre: str


class Estado:
    def __init__(self, conf: Configuracion, monitores: list[MonitorLike]):
        self.conf = conf  # lo guardado en disco (perfiles); no cambia hasta guardar
        self.monitores = list(monitores)
        self.apagadas: list[PestanaApagada] = []  # monitores apagados por Vislumbra (fase 9)
        self._visibles: dict[str, dict] = {k: dict(v) for k, v in conf.monitores_visibles.items()}  # clave -> {numero, nombre}
        self._numerar_visibles()
        # Arranque (fase 10): el perfil activo empieza siempre en «Normal»; los monitores con perfil fijo aplican el suyo.
        # Lo que se guardó como activo no se restaura (``conf.perfil_activo`` solo se escribe).
        self.activo: str = NORMAL
        self._fijos: dict[str, str | None] = dict(conf.monitores)
        self.programas: list[Asociacion] = list(conf.programas)  # programa -> perfil que se activa solo
        self._auto: _Automatico | None = None
        self.atajos: Atajos = conf.atajos.copia()  # atajos globales (se editan en el diálogo «Atajos…»)
        self.actualizaciones_al_abrir: bool = conf.actualizaciones_al_abrir  # casilla de Ajustes
        self.apagado_multiple: bool = conf.apagado_multiple  # casilla de Ajustes → Avanzado: ¿está activo el atajo de apagar las demás?
        self.tamano_interfaz: int = conf.tamano_interfaz  # Ajustes → General: % que multiplica la escala de Windows
        self._sobre: dict[str, tuple[str, str]] = {}  # clave de monitor -> (programa, perfil) puesto por un programa
        self.programa_global: str | None = None  # el programa que cambió el perfil activo, si lo hay
        self._trabajo: dict[str, Perfil] = {}  # copias con cambios sin guardar, por nombre
        self._nuevos: list[str] = []  # claves de perfiles creados y aún sin guardar (en orden)
        self._editando: str | None = None  # clave del perfil en edición (fase 10); ver la propiedad ``editando``
        self.aviso_aplazado = False  # un programa asociado pidió cambiar el perfil mientras se editaba
        self.mirado: int = self._monitor_inicial()
        self.canal = "r"
        self.activo_on = True
        self.ab = False  # A/B: ver la pantalla normal un momento
        self.preciso = False
        self.pendiente: _Pendiente | None = None  # ajuste fuerte esperando confirmación
        self._deshacer: tuple[str, Perfil, float] | None = None  # «Restablecer» reversible
        self.aviso: str | None = None

    # -- monitores -------------------------------------------------------------------------
    def _monitor_inicial(self) -> int:
        if not self.monitores:
            return 0
        return next((m.numero for m in self.monitores if m.principal), self.monitores[0].numero)

    def _monitor(self, numero: int) -> MonitorLike:
        return next(m for m in self.monitores if m.numero == numero)

    def mirar(self, numero: int) -> None:
        if any(m.numero == numero for m in self.monitores):
            self.mirado = numero

    def actualizar_apagadas(self, apagadas: list[PestanaApagada]) -> None:
        self.apagadas = list(apagadas)
        self._numerar_visibles()

    # -- nombre y lugar de cada monitor: no cambian al apagar o encender otros --------------------------------------------------
    def _numerar_visibles(self) -> None:
        """Cada monitor conocido tiene un número fijo (su lugar) y, si el usuario quiere, un nombre. El número se asigna **una vez**
        (por orden de aparición) y se guarda: así «Monitor 2» sigue siendo el 2 aunque se apague otro y cambie la numeración de Windows."""
        usados: set[int] = set()
        for clave in sorted(self._visibles, key=lambda c: self._visibles[c]["numero"]):  # números repetidos: el segundo se reasigna
            if self._visibles[clave]["numero"] in usados:
                self._visibles[clave]["numero"] = 0
            else:
                usados.add(self._visibles[clave]["numero"])
        conocidos = [m.clave for m in self.monitores] + [a.clave for a in self.apagadas]
        pendientes = [c for c in self._visibles if self._visibles[c]["numero"] == 0] + [c for c in conocidos if c not in self._visibles]
        for clave in dict.fromkeys(pendientes):
            n = next(i for i in range(1, 1000) if i not in usados)
            usados.add(n)
            self._visibles.setdefault(clave, {"nombre": ""})["numero"] = n
            self._visibles[clave].setdefault("nombre", "")

    def numero_visible(self, clave: str) -> int:
        self._numerar_visibles()
        return self._visibles[clave]["numero"]

    def nombre_visible(self, clave: str) -> str:
        """El nombre que puso el usuario o, si no, «Monitor N» con su número fijo."""
        self._numerar_visibles()
        v = self._visibles[clave]
        return v["nombre"] or f"Monitor {v['numero']}"

    def tiene_nombre_propio(self, clave: str) -> bool:
        return bool(self._visibles.get(clave, {}).get("nombre"))

    def renombrar_monitor(self, clave: str, nombre: str) -> str:
        """Pone (o, con un texto vacío, quita) el nombre de un monitor. Devuelve el nombre que queda. Se guarda con ``persistir``."""
        if not isinstance(nombre, str):
            raise TypeError("el nombre debe ser un texto.")
        self._numerar_visibles()
        if clave not in self._visibles:
            raise ErrorPerfil("ese monitor no existe.")
        nombre = " ".join(nombre.split())
        if len(nombre) > MAX_NOMBRE_MONITOR:
            raise ErrorPerfil(f"el nombre del monitor no puede pasar de {MAX_NOMBRE_MONITOR} caracteres.")
        self._visibles[clave]["nombre"] = ""  # para comparar con los demás sin contarse a sí mismo
        if nombre and any(self.nombre_visible(otra).casefold() == nombre.casefold() for otra in self._visibles if otra != clave):
            raise ErrorPerfil(f"ya hay otro monitor llamado «{nombre}».")
        self._visibles[clave]["nombre"] = nombre
        return self.nombre_visible(clave)

    @property
    def hay_pestanas(self) -> bool:
        """Con un solo monitor y ninguno apagado no hay nada que elegir: no se muestran pestañas ni casillas."""
        return len(self.monitores) + len(self.apagadas) > 1

    def actualizar_monitores(self, monitores: list[MonitorLike]) -> None:
        """Cambió la lista de monitores: lo asignado se conserva por clave; los nuevos siguen al activo."""
        self.monitores = list(monitores)
        self._numerar_visibles()
        if not any(m.numero == self.mirado for m in self.monitores):
            self.mirado = self._monitor_inicial()

    # -- perfiles ---------------------------------------------------------------------------
    def _existe(self, nombre: str) -> bool:
        return self.conf.existe(nombre) or _clave(nombre) in self._nuevos

    def _perfil(self, nombre: str) -> Perfil:
        k = _clave(nombre)
        if k in self._trabajo:
            return self._trabajo[k]
        return self.conf.obtener(nombre)

    def _guardado(self, nombre: str) -> Perfil | None:
        return self.conf.obtener(nombre) if self.conf.existe(nombre) else None

    def nombres(self) -> list[str]:
        return self.conf.nombres() + [self._trabajo[k].nombre for k in self._nuevos]

    def asignacion(self, clave: str) -> str | None:
        fijo = self._fijos.get(clave)
        return fijo if fijo is not None and self._existe(fijo) else None

    def perfil_de_monitor(self, numero: int) -> Perfil:
        clave = self._monitor(numero).clave
        if clave in self._sobre and self._existe(self._sobre[clave][1]):  # un programa abierto en ese monitor
            return self._perfil(self._sobre[clave][1])
        fijo = self.asignacion(clave)
        return self._perfil(fijo if fijo is not None else self.activo)

    # -- edición opcional (fase 10) ------------------------------------------------------------------
    @property
    def editando(self) -> str | None:
        """Clave del perfil que se está editando, o ``None``. **«Normal» nunca se edita.**

        La edición es del perfil que usa el monitor mirado: si deja de serlo (se cambia de perfil, de monitor o de
        asignación, o el perfil desaparece), la edición termina sola. Los cambios sin guardar se conservan y se
        preguntan al salir, como siempre.
        """
        if self._editando is not None:
            try:
                actual = self.perfil_editado()
            except StopIteration:  # sin monitores
                actual = None
            if actual is None or actual.es_normal or _clave(actual.nombre) != self._editando or not self._existe(actual.nombre):
                self._editando = None
        return self._editando

    def puede_editar(self) -> bool:
        """«Editar» está disponible si el perfil del monitor mirado es uno propio (no «Normal») y no se edita ya."""
        try:
            p = self.perfil_editado()
        except StopIteration:
            return False
        return not p.es_normal and self.editando is None

    def nuevo_perfil(self) -> str:
        """«Nuevo perfil»: crea «Perfil N» con valores neutros, sin guardar, lo asigna al monitor mirado y empieza a editarlo."""
        creado = self._nombre_libre()
        self._nuevos.append(_clave(creado))
        self._trabajo[_clave(creado)] = Perfil(creado, Ajuste())
        self._reasignar_editado(creado)
        self._editando = _clave(creado)
        return creado

    def editar(self) -> bool:
        """«Editar»: empieza a editar el perfil propio del monitor mirado. ``False`` si no se puede (Normal o ya editando)."""
        if not self.puede_editar():
            return False
        self._editando = _clave(self.perfil_editado().nombre)
        return True

    def terminar_edicion(self) -> None:
        """Sale de la edición **sin tocar** los cambios sin guardar (siguen en la lista de pendientes)."""
        self._editando = None

    def perfil_editado(self) -> Perfil:
        return self.perfil_de_monitor(self.mirado)

    def pestanas(self) -> list[Pestana]:
        return [
            Pestana(m.numero, m.principal, self.perfil_de_monitor(m.numero).nombre,
                    self.asignacion(m.clave) is not None, self._sobre.get(m.clave, (None,))[0], m.clave)
            for m in self.monitores
        ]

    def grupos(self) -> list[tuple[str, tuple[int, ...]]]:
        """Perfil de cada monitor, agrupado: [("Oscuro", (1, 2)), ("Código", (3,))]."""
        grupos: dict[str, list[int]] = {}
        for m in self.monitores:
            grupos.setdefault(self.perfil_de_monitor(m.numero).nombre, []).append(self.numero_visible(m.clave))
        return [(nombre, tuple(sorted(nums))) for nombre, nums in grupos.items()]

    def resumen(self) -> str:
        """«Oscuro» en los monitores 1 y 2 · «Código» en el 3"""
        partes = []
        claves = {self.numero_visible(m.clave): m.clave for m in self.monitores}
        for i, (nombre, nums) in enumerate(self.grupos()):
            if any(self.tiene_nombre_propio(claves[n]) for n in nums):  # con nombres propios: se dicen tal cual
                nombres = [self.nombre_visible(claves[n]) for n in nums]
                donde = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + f" y {nombres[-1]}"
            elif len(nums) == 1:
                donde = f"el monitor {nums[0]}" if i == 0 else f"el {nums[0]}"
            else:
                lista = ", ".join(map(str, nums[:-1])) + f" y {nums[-1]}"
                donde = f"los monitores {lista}" if i == 0 else f"los {lista}"
            partes.append(f"«{nombre}» en {donde}")
        return " · ".join(partes)

    def cambiar_activo(self, nombre: str) -> None:
        if not self._existe(nombre):
            raise PerfilNoEncontrado(f"el perfil «{nombre}» no existe.")
        self.activo = self._perfil(nombre).nombre

    def mover_activo(self, delta: int) -> str:
        """‹ y ›: el perfil activo anterior (−1) o siguiente (+1), con vuelta."""
        nombres = self.nombres()
        i = next((i for i, n in enumerate(nombres) if _clave(n) == _clave(self.activo)), 0)
        self.activo = nombres[(i + delta) % len(nombres)]
        return self.activo

    def fijar_monitor(self, numero: int, nombre: str | None) -> None:
        """``None``: el monitor sigue al perfil activo; si no, queda fijo a ``nombre``."""
        if nombre is not None and not self._existe(nombre):
            raise PerfilNoEncontrado(f"el perfil «{nombre}» no existe.")
        self._fijos[self._monitor(numero).clave] = None if nombre is None else self._perfil(nombre).nombre

    # -- sin guardar --------------------------------------------------------------------------
    def sin_guardar(self, nombre: str | None = None) -> bool:
        if nombre is None:
            return bool(self._trabajo)
        return _clave(nombre) in self._trabajo

    def nombres_sin_guardar(self) -> list[str]:
        return [p.nombre for p in self._trabajo.values()]

    def _poner(self, nombre: str, perfil: Perfil) -> None:
        """Deja ``perfil`` como la versión de trabajo; si coincide con lo guardado, no hay cambios."""
        k = _clave(nombre)
        guardado = self._guardado(nombre)
        if k not in self._nuevos and guardado is not None and perfil == guardado:
            self._trabajo.pop(k, None)
        else:
            self._trabajo[k] = perfil

    def _nombre_libre(self) -> str:
        n = 1
        while self._existe(f"Perfil {n}"):
            n += 1
        return f"Perfil {n}"

    def _validar_nombre(self, nombre: str, excepto: str | None = None) -> str:
        limpio = self.conf.validar_nombre(nombre, excepto=excepto)
        if _clave(limpio) in self._nuevos and (excepto is None or _clave(limpio) != _clave(excepto)):
            raise ErrorPerfil(f"ya existe un perfil llamado «{limpio}».")
        return limpio

    def _reasignar_editado(self, nuevo: str, era_fijo: bool | None = None) -> None:
        """Hace que el monitor mirado use ``nuevo``: cambia el activo si lo seguía, o su perfil fijo."""
        clave = self._monitor(self.mirado).clave
        if clave in self._sobre:  # el perfil lo puso un programa: se cambia en esa sobreposición
            self._sobre[clave] = (self._sobre[clave][0], nuevo)
            return
        if era_fijo is None:
            era_fijo = self.asignacion(clave) is not None
        if era_fijo:
            self._fijos[clave] = nuevo
        else:
            self.activo = nuevo

    def _sustituir_referencias(self, viejo: str, nuevo: str | None) -> None:
        """Cambia ``viejo`` por ``nuevo`` en el activo, los monitores fijos y los programas (``None``: Normal / activo / quitar)."""
        if _clave(self.activo) == _clave(viejo):
            self.activo = nuevo or NORMAL
        for k, v in list(self._fijos.items()):
            if v is not None and _clave(v) == _clave(viejo):
                self._fijos[k] = nuevo
        if nuevo:
            self.atajos.renombrar_perfil(viejo, nuevo)
        else:
            self.atajos.quitar_perfil(viejo)
        nuevas = []
        for a in self.programas:
            if _clave(a.perfil) == _clave(viejo):
                if nuevo is None:
                    continue  # el perfil desapareció: se quita la asociación
                a = replace(a, perfil=nuevo)
            nuevas.append(a)
        self.programas = nuevas
        for k, (exe, perf) in list(self._sobre.items()):
            if _clave(perf) == _clave(viejo):
                if nuevo is None:
                    del self._sobre[k]
                else:
                    self._sobre[k] = (exe, nuevo)
        if self._auto is not None:
            if _clave(self._auto.antes) == _clave(viejo):
                self._auto.antes = nuevo or NORMAL
            if _clave(self._auto.aplicado) == _clave(viejo):
                self._auto.aplicado = nuevo or NORMAL

    # -- atajos de teclado -------------------------------------------------------------------------------------------
    def asignar_atajo(self, clave: tuple[str, str], comb: Combinacion | None) -> None:
        """Asigna o quita (``None``) un atajo. ``clave``: ``("accion", "siguiente")`` o ``("perfil", "Código")``.

        Lanza ``ErrorAtajo`` si no es válido, está repetido (dice quién la usa) o se intenta quitar la emergencia.
        """
        tipo, nombre = clave
        if tipo == "accion":
            self.atajos.asignar_accion(nombre, comb)
        elif tipo == "perfil":
            if not self._existe(nombre):
                raise PerfilNoEncontrado(f"el perfil «{nombre}» no existe.")
            self.atajos.asignar_perfil(self._perfil(nombre).nombre, comb)
        else:
            raise ErrorAtajo("tipo de atajo desconocido.")

    def poner_actualizaciones_al_abrir(self, valor: bool) -> None:
        """Casilla «Buscar al abrir la app» de Ajustes (se guarda con ``persistir``)."""
        if not isinstance(valor, bool):
            raise TypeError("la casilla debe ser verdadero o falso.")
        self.actualizaciones_al_abrir = valor

    def poner_apagado_multiple(self, valor: bool) -> None:
        """Casilla «Activar atajo de apagado múltiple» de Ajustes → Avanzado (se guarda con ``persistir``)."""
        if not isinstance(valor, bool):
            raise TypeError("la casilla debe ser verdadero o falso.")
        self.apagado_multiple = valor

    def poner_tamano_interfaz(self, porcentaje: int) -> None:
        """«Tamaño de la interfaz» de Ajustes (se guarda con ``persistir``; el panel lo aplica al cerrar Ajustes)."""
        if isinstance(porcentaje, bool) or not isinstance(porcentaje, int) or not TAMANO_MIN <= porcentaje <= TAMANO_MAX:
            raise ValueError(f"tamaño de interfaz no admitido: {porcentaje!r}.")
        self.tamano_interfaz = porcentaje

    def restaurar_atajos(self) -> list[str]:
        """Pone los atajos de las acciones en sus valores por defecto (los de perfil no se tocan)."""
        return self.atajos.restaurar_defectos()

    def poner_aviso_atajos(self, aviso: str) -> None:
        if aviso not in ("ninguno", "sonido", "notificacion"):
            raise ErrorAtajo("aviso no válido.")
        self.atajos.aviso = aviso

    def mapa_atajos(self) -> dict[tuple[str, str], Combinacion]:
        """Lo que hay que registrar en Windows: solo atajos de perfiles que existen y, el de apagar las demás pantallas,
        únicamente si está activado en Ajustes → Avanzado."""
        return {
            k: c for k, c in self.atajos.elementos()
            if (k == ("accion", "apagado_multiple") and self.apagado_multiple) or (k[0] == "accion" and k[1] != "apagado_multiple") or (k[0] != "accion" and self._existe(k[1]))
        }

    # -- programas: perfil automático ----------------------------------------------------------------------------
    def asociar_programa(self, exe: str, nombre: str, alcance: str = ALCANCE_ACTIVO) -> str:
        """Asocia un programa a un perfil (reemplaza la asociación anterior de ese programa); devuelve su nombre normalizado."""
        normal = self._exe_valido(exe)
        self.programas = [a for a in self.programas if a.exe != normal] + [self._asociacion(normal, nombre, alcance)]
        return normal

    def modificar_programa(self, exe_viejo: str, exe_nuevo: str, nombre: str, alcance: str) -> str:
        """Cambia una asociación **en su sitio**: puede cambiar el nombre del programa, el perfil y el alcance."""
        viejo, nuevo = self._exe_valido(exe_viejo), self._exe_valido(exe_nuevo)
        posicion = next((i for i, a in enumerate(self.programas) if a.exe == viejo), None)
        if posicion is None:
            raise ErrorPerfil(f"«{viejo}» no está en la lista de programas.")
        if nuevo != viejo and any(a.exe == nuevo for a in self.programas):
            raise ErrorPerfil(f"«{nuevo}» ya está en la lista de programas.")
        self.programas[posicion] = self._asociacion(nuevo, nombre, alcance)
        return nuevo

    @staticmethod
    def _exe_valido(exe: str) -> str:
        try:
            return normalizar_exe(exe)
        except ErrorPrograma as err:
            raise ErrorPerfil(str(err)) from None

    def _asociacion(self, exe: str, nombre: str, alcance: str) -> Asociacion:
        if not self._existe(nombre):
            raise PerfilNoEncontrado(f"el perfil «{nombre}» no existe.")
        return Asociacion(exe, self._perfil(nombre).nombre, normalizar_alcance(alcance))

    def quitar_programa(self, exe: str) -> None:
        try:
            normal = normalizar_exe(exe)
        except ErrorPrograma as err:
            raise ErrorPerfil(str(err)) from None
        self.programas = [a for a in self.programas if a.exe != normal]

    def exes_vigilados(self) -> frozenset[str]:
        return frozenset(a.exe for a in self.programas)

    def exes_con_ventana(self) -> frozenset[str]:
        """Los programas cuyo perfil va al monitor donde está su ventana (hay que mirar las ventanas)."""
        return frozenset(a.exe for a in self.programas if a.alcance == ALCANCE_VENTANA)

    def perfil_de_programa(self, exe: str) -> str | None:
        a = next((a for a in self.programas if a.exe == exe), None)
        return a.perfil if a is not None and self._existe(a.perfil) else None

    @property
    def automatico(self) -> bool:
        """¿El perfil activo lo puso un programa?"""
        return self._auto is not None

    def aplicar_programas(self, orden: list[str], ventanas: dict[str, str]) -> bool:
        """Recalcula qué perfil pone cada programa abierto. ``orden``: los abiertos, el último que se abrió al final;
        ``ventanas``: programa -> dispositivo del monitor donde está su ventana. Devuelve ``True`` si algo cambió.

        - Alcance «perfil activo»: cambia el perfil activo (como ``set_automatico``).
        - Alcance «ventana»: solo el monitor donde está su ventana. «monitor:<clave>»: siempre ese monitor.
        Sobre un mismo monitor manda el último que se abrió. Nada de esto se guarda.
        """
        por_dispositivo = {getattr(m, "dispositivo", None): m for m in self.monitores}
        por_clave = {m.clave: m for m in self.monitores}
        sobre: dict[str, tuple[str, str]] = {}
        global_nombre, global_exe = None, None
        for exe in orden:
            a = next((a for a in self.programas if a.exe == exe), None)
            if a is None or not self._existe(a.perfil):
                continue
            nombre = self._perfil(a.perfil).nombre
            if a.alcance == ALCANCE_VENTANA:
                m = por_dispositivo.get(ventanas.get(exe))
                if m is not None:
                    sobre[m.clave] = (exe, nombre)
            elif (clave := clave_de_alcance(a.alcance)) is not None:
                if clave in por_clave:
                    sobre[clave] = (exe, nombre)
            else:
                global_nombre, global_exe = nombre, exe
        if self.editando is not None:  # editando: el cambio automático espera a que se termine (se recalcula en el siguiente aviso)
            cambia_global = (global_nombre is None) != (self._auto is None) or (
                global_nombre is not None and self._auto is not None and _clave(self._auto.aplicado) != _clave(global_nombre))
            if sobre != self._sobre or cambia_global:
                self.aviso_aplazado = True
            return False
        self.aviso_aplazado = False
        antes = (dict(self._sobre), self.activo)
        self._sobre = sobre
        self.set_automatico(global_nombre)
        self.programa_global = global_exe if self._auto is not None else None
        return (self._sobre, self.activo) != antes

    def descripcion_programas(self) -> str:
        """«juego.exe → «Oscuro» en el monitor 2 · otro.exe → «Código»» (vacío si ningún programa manda)."""
        donde = {m.clave: (self.nombre_visible(m.clave) if self.tiene_nombre_propio(m.clave) else f"el monitor {self.numero_visible(m.clave)}") for m in self.monitores}
        partes = [f"{exe} → «{perfil}» en {donde[k]}" for k, (exe, perfil) in self._sobre.items() if k in donde]
        if self.programa_global:
            partes.append(f"{self.programa_global} → «{self.activo}»")
        return " · ".join(partes)

    def set_automatico(self, nombre: str | None) -> bool:
        """Un programa asociado se abrió (``nombre``) o ya no queda ninguno (``None``).

        El perfil automático no se guarda como el activo del usuario. Si el usuario cambia de perfil a mano
        mientras el programa está abierto, su elección se respeta al cerrarlo. Devuelve ``True`` si cambió el activo.
        """
        if nombre is None:
            if self._auto is None:
                return False
            auto, self._auto = self._auto, None
            if _clave(self.activo) != _clave(auto.aplicado):  # lo cambió a mano: se queda como está
                return False
            antes = auto.antes if self._existe(auto.antes) else NORMAL
            cambio = _clave(self.activo) != _clave(antes)
            self.activo = self._perfil(antes).nombre
            return cambio
        if not self._existe(nombre):
            return False
        destino = self._perfil(nombre).nombre
        if self._auto is None:
            self._auto = _Automatico(antes=self.activo, aplicado=destino)
        else:
            if _clave(self.activo) != _clave(self._auto.aplicado):  # cambió a mano durante el programa anterior
                self._auto.antes = self.activo
            self._auto.aplicado = destino
        cambio = _clave(self.activo) != _clave(destino)
        self.activo = destino
        return cambio

    # -- editar -----------------------------------------------------------------------------------
    def valor(self, parametro: str) -> float:
        """Valor que muestra el deslizador: el del canal visible si no están vinculados."""
        p = self.perfil_editado()
        if parametro == "temperatura":
            return p.ajuste.temperatura
        c = getattr(p.ajuste, "r" if p.vinculado else self.canal)
        return getattr(c, parametro)

    def valores(self) -> dict[str, float]:
        return {n: self.valor(n) for n in escala.PARAMETROS}

    @staticmethod
    def _con_valor(p: Perfil, parametro: str, valor: float, canal: str) -> Perfil:
        a = p.ajuste
        if parametro == "temperatura":
            return p.con_ajuste(replace(a, temperatura=valor))
        letras = ("r", "g", "b") if p.vinculado else (canal,)
        cambios = {l: replace(getattr(a, l), **{parametro: valor}) for l in letras}
        return p.con_ajuste(replace(a, **cambios))

    @staticmethod
    def _motivo(p: Perfil) -> str | None:
        """``None`` si el perfil se podría aplicar; si no, el motivo en español."""
        try:
            color.construir_rampa_segura(p.ajuste)
        except ErrorColor as e:
            return str(e)
        return None

    def mover(self, parametro: str, valor: float, ahora: float = 0.0) -> ResultadoMover:
        """Pone ``parametro`` a ``valor`` en el perfil editado, con tope si la rampa no sería válida."""
        par = escala.PARAMETROS[parametro]
        valor = escala.limitar(parametro, valor)
        base = self.perfil_editado()
        creado = None
        if base.es_normal:  # Normal no se edita: se trabaja sobre un «Perfil N» nuevo
            creado = self._nombre_libre()
            antes = Perfil(creado, Ajuste())
            base, actual = Perfil(creado, Ajuste()), par.neutro
        else:
            antes, actual = base, self.valor(parametro)
        canal = self.canal
        candidato = self._con_valor(base, parametro, valor, canal)
        motivo = self._motivo(candidato)
        if motivo is not None:  # tope: último valor válido entre el actual y el pedido
            bueno, malo = actual, valor
            for _ in range(BISECCIONES):
                medio = (bueno + malo) / 2.0
                if self._motivo(self._con_valor(base, parametro, medio, canal)) is None:
                    bueno = medio
                else:
                    malo = medio
            valor = escala.redondear(parametro, bueno)
            if self._motivo(self._con_valor(base, parametro, valor, canal)) is not None:
                valor = actual  # el redondeo cayó al otro lado del límite
        else:
            valor = escala.redondear(parametro, valor)
        candidato = self._con_valor(base, parametro, valor, canal)
        if creado is not None:
            if valor == escala.redondear(parametro, par.neutro):
                return ResultadoMover(valor, motivo)  # no cambió nada: no se crea el perfil
            self._nuevos.append(_clave(creado))
            self._reasignar_editado(creado)
        self._poner(candidato.nombre, candidato)
        self._vigilar_fuerte(candidato, antes, ahora)
        return ResultadoMover(valor, motivo, creado)

    def _vigilar_fuerte(self, nuevo: Perfil, antes: Perfil, ahora: float) -> None:
        k = _clave(nuevo.nombre)
        if color.desviacion(color.construir_rampa(nuevo.ajuste)) > UMBRAL_FUERTE:
            if self.pendiente is None or self.pendiente.clave != k:
                self.pendiente = _Pendiente(k, antes, ahora + SEGUNDOS_CONFIRMACION)
            else:
                self.pendiente.limite = ahora + SEGUNDOS_CONFIRMACION
        elif self.pendiente is not None and self.pendiente.clave == k:
            self.pendiente = None

    def mantener(self) -> None:
        """Confirma el ajuste fuerte: ya no se deshace solo."""
        self.pendiente = None

    def segundos_restantes(self, ahora: float) -> float | None:
        return None if self.pendiente is None else max(0.0, self.pendiente.limite - ahora)

    def vencer(self, ahora: float) -> bool:
        """Deshace el ajuste fuerte si pasaron los 10 s sin confirmar. ``True`` si cambió algo."""
        if self.pendiente is None or ahora < self.pendiente.limite:
            return False
        p = self.pendiente
        self.pendiente = None
        self._poner(p.antes.nombre, p.antes)
        self.aviso = "Se deshizo el ajuste fuerte porque no se confirmó."
        return True

    def poner_canal(self, letra: str) -> None:
        if letra in ("r", "g", "b"):
            self.canal = letra

    def canales_distintos(self) -> bool:
        a = self.perfil_editado().ajuste
        return not (a.r == a.g == a.b)

    def vincular(self, si: bool) -> bool:
        """Vincula o desvincula R, G y B. Al vincular se usan los valores del canal visible."""
        p = self.perfil_editado()
        if p.es_normal or p.vinculado == si:
            return False
        a = p.ajuste
        if si:
            c = getattr(a, self.canal)
            a = replace(a, r=c, g=c, b=c)
        nuevo = p.con_ajuste(a, vinculado=si)
        self._poner(nuevo.nombre, nuevo)
        return True

    def restablecer(self, ahora: float = 0.0) -> bool:
        """Pone el perfil editado en neutro (sin guardar). Se puede deshacer durante 10 s."""
        p = self.perfil_editado()
        if p.es_normal:
            return False
        self._deshacer = (_clave(p.nombre), p, ahora + SEGUNDOS_CONFIRMACION)
        self._poner(p.nombre, Perfil(p.nombre, Ajuste(), vinculado=True))
        if self.pendiente is not None and self.pendiente.clave == _clave(p.nombre):
            self.pendiente = None
        return True

    def puede_deshacer(self, ahora: float) -> bool:
        return self._deshacer is not None and ahora < self._deshacer[2]

    def deshacer(self, ahora: float) -> bool:
        if not self.puede_deshacer(ahora):
            self._deshacer = None
            return False
        _, perfil, _ = self._deshacer
        self._deshacer = None
        self._poner(perfil.nombre, perfil)
        return True

    # -- guardar, renombrar, borrar ---------------------------------------------------------------
    def guardar(self) -> str:
        """Guarda el perfil editado (en memoria de ``conf``; la app escribe el archivo)."""
        p = self.perfil_editado()
        if p.es_normal:
            raise ErrorPerfil(f"«{NORMAL}» es fijo y no se puede guardar.")
        k = _clave(p.nombre)
        self.conf.guardar(p)
        self._trabajo.pop(k, None)
        if k in self._nuevos:
            self._nuevos.remove(k)
        if self.pendiente is not None and self.pendiente.clave == k:
            self.pendiente = None
        self._editando = None  # guardado: la zona de edición vuelve a quedar en gris
        return p.nombre

    def guardar_todos(self) -> list[str]:
        """Guarda todos los perfiles con cambios (al salir con la opción «Guardar»)."""
        nombres = []
        for k, perfil in list(self._trabajo.items()):
            self.conf.guardar(perfil)
            nombres.append(perfil.nombre)
            self._trabajo.pop(k, None)
            if k in self._nuevos:
                self._nuevos.remove(k)
        self.pendiente = None
        return nombres

    def guardar_como(self, nombre: str) -> str:
        """Crea otro perfil con lo que se ve y devuelve el original a lo guardado."""
        limpio = self._validar_nombre(nombre)
        original = self.perfil_editado()
        era_fijo = self.asignacion(self._monitor(self.mirado).clave) is not None
        copia = Perfil(limpio, original.ajuste, original.vinculado)
        self.conf.guardar(copia)
        k = _clave(original.nombre)
        if not original.es_normal:
            self._trabajo.pop(k, None)  # el original vuelve a lo guardado
            if k in self._nuevos:  # y si solo existía sin guardar, desaparece
                self._nuevos.remove(k)
                self._sustituir_referencias(original.nombre, None)
        if self.pendiente is not None and self.pendiente.clave == k:
            self.pendiente = None
        self._reasignar_editado(limpio, era_fijo)
        return limpio

    def renombrar(self, nuevo: str) -> str:
        p = self.perfil_editado()
        if p.es_normal:
            raise ErrorPerfil(f"«{NORMAL}» es fijo y no se puede renombrar.")
        limpio = self._validar_nombre(nuevo, excepto=p.nombre)
        vieja, nueva = _clave(p.nombre), _clave(limpio)
        if vieja in self._nuevos:
            self._nuevos[self._nuevos.index(vieja)] = nueva
        else:
            self.conf.renombrar(p.nombre, limpio)
        trabajo = self._trabajo.pop(vieja, None)
        if trabajo is not None or vieja in self._nuevos or nueva in self._nuevos:
            self._trabajo[nueva] = replace(trabajo or p, nombre=limpio)
        if self.pendiente is not None and self.pendiente.clave == vieja:
            self.pendiente = replace(self.pendiente, clave=nueva)
        if self._editando == vieja:
            self._editando = nueva  # renombrar no saca de la edición
        self._sustituir_referencias(p.nombre, limpio)
        return limpio

    def borrar(self) -> str:
        """Borra el perfil editado. Los monitores fijos a él siguen al activo; si era el activo, pasa a Normal."""
        p = self.perfil_editado()
        if p.es_normal:
            raise ErrorPerfil(f"«{NORMAL}» es fijo y no se puede borrar.")
        k = _clave(p.nombre)
        if k in self._nuevos:
            self._nuevos.remove(k)
        else:
            self.conf.borrar(p.nombre)
        self._trabajo.pop(k, None)
        if self.pendiente is not None and self.pendiente.clave == k:
            self.pendiente = None
        self._sustituir_referencias(p.nombre, None)
        return p.nombre

    def descartar(self) -> None:
        """Descarta los cambios sin guardar del perfil editado (si era nuevo, desaparece)."""
        p = self.perfil_editado()
        k = _clave(p.nombre)
        self._trabajo.pop(k, None)
        if k in self._nuevos:
            self._nuevos.remove(k)
            self._sustituir_referencias(p.nombre, None)
        if self.pendiente is not None and self.pendiente.clave == k:
            self.pendiente = None
        self._editando = None

    def descartar_todo(self) -> None:
        self._trabajo.clear()
        for k in self._nuevos:
            self._sustituir_referencias(k, None)
        self._nuevos.clear()
        self.pendiente = None
        self._editando = None

    # -- A/B, activo y salida ----------------------------------------------------------------------
    def alternar_ab(self) -> bool:
        self.ab = not self.ab
        return self.ab

    def poner_activo(self, si: bool) -> None:
        self.activo_on = si
        if not si:
            self.ab = False

    def rampas(self) -> dict[int, Rampa | None]:
        """Rampa de cada monitor, o ``None`` para devolverle la original (Normal, A/B o desactivado)."""
        salida: dict[int, Rampa | None] = {}
        for m in self.monitores:
            if not self.activo_on or self.ab:
                salida[m.numero] = None
                continue
            p = self.perfil_de_monitor(m.numero)
            if p.es_normal:
                salida[m.numero] = None
                continue
            try:
                salida[m.numero] = color.construir_rampa_segura(p.ajuste)
            except ErrorColor as e:  # no debería pasar: se valida al editar y al leer del disco
                salida[m.numero] = None
                self.aviso = f"«{p.nombre}» no se puede aplicar: {e}"
        return salida

    def _atajos_guardables(self, guardado) -> Atajos:
        """Los atajos tal cual, salvo los de perfiles que aún no están guardados."""
        copia = self.atajos.copia()
        copia.perfiles = {n: c for n, c in copia.perfiles.items() if guardado(n)}
        return copia

    def conf_persistible(self) -> Configuracion:
        """Lo que se escribe en el archivo: perfiles guardados, activo y monitores fijos.

        Lo que apunte a un perfil sin guardar se escribe como Normal / «sigue al activo».
        """
        guardado = lambda n: n is not None and self.conf.existe(n)  # noqa: E731
        self._numerar_visibles()
        activo = self.activo
        if self._auto is not None and _clave(activo) == _clave(self._auto.aplicado):
            activo = self._auto.antes  # el perfil que puso un programa no es el del usuario: no se guarda
        return Configuracion(
            perfiles=list(self.conf.perfiles),
            perfil_activo=activo if guardado(activo) else NORMAL,
            monitores={k: (v if guardado(v) else None) for k, v in self._fijos.items()},
            programas=[a for a in self.programas if guardado(a.perfil)],
            atajos=self._atajos_guardables(guardado),
            actualizaciones_al_abrir=self.actualizaciones_al_abrir,
            apagado_multiple=self.apagado_multiple,
            tamano_interfaz=self.tamano_interfaz,
            monitores_visibles={k: dict(v) for k, v in self._visibles.items()},
        )
