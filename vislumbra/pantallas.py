# SPDX-License-Identifier: GPL-3.0-or-later
"""Apagar y volver a encender pantallas (fase 9), como «Desconectar esta pantalla» de Configuración de Windows.

Usa ``SetDisplayConfig`` (``user32``) **sin** la bandera de guardar: no toca el registro ni los drivers, y si algo saliera
mal, reiniciar el equipo devuelve la disposición guardada por Windows. Lo único que Vislumbra escribe es
``pantallas.json`` en ``%APPDATA%\\Vislumbra``, con la disposición original y lo que ella apagó, para poder reconectarlo
todo aunque la app muera (al abrirla, con ``--reset`` o con la emergencia).

Reglas de seguridad: **nunca se apaga la última pantalla activa**; antes de cambiar nada se pide a Windows que **valide**
la disposición; si falla al reconectar con la disposición guardada se cae a «extender» (como Win+P).

La lógica (``Pantallas``) no sabe de Windows: habla con una ``api`` que las pruebas sustituyen por una falsa.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
from ctypes import wintypes as W
from dataclasses import dataclass
from pathlib import Path

NOMBRE_ARCHIVO = "pantallas.json"
VERSION_ARCHIVO = 1


class ErrorPantallas(Exception):
    """No se pudo consultar o cambiar la disposición de pantallas; el mensaje va en español."""


@dataclass(frozen=True)
class Pantalla:
    """Una pantalla activa en la disposición de Windows."""

    id: str  # identifica el destino (puerto) dentro de este arranque: «adaptador.adaptador.destino»
    gdi: str  # nombre GDI de la fuente, p. ej. r"\\.\DISPLAY6": el que usa ``display.Monitor.dispositivo``
    nombre: str
    x: int
    y: int
    ancho: int
    alto: int

    @property
    def principal(self) -> bool:
        return (self.x, self.y) == (0, 0)


@dataclass(frozen=True)
class Disposicion:
    """Lo que Windows tiene activo: las pantallas y, aparte, los datos crudos que hacen falta para volver a aplicarlo."""

    pantallas: tuple[Pantalla, ...]
    datos: tuple[tuple[bytes, ...], tuple[bytes, ...]] = ((), ())  # (rutas, modos) tal como los devuelve Windows


@dataclass(frozen=True)
class Apagada:
    clave: str  # clave del monitor en Vislumbra (``display.Monitor.clave``)
    id: str  # su destino en la disposición original
    nombre: str


def numero_gdi(gdi: str) -> int:
    """El número de ``\\\\.\\DISPLAY6`` (6). Lo que no tenga número va al final."""
    m = re.search(r"(\d+)$", gdi)
    return int(m.group(1)) if m else 10**6


def elegir_principal(pantallas) -> "Pantalla":
    """Si se apaga la principal, pasa a serlo **la de menor número** de las que quedan (como hace Windows al desconectarla),
    no la más cercana en el escritorio."""
    return min(pantallas, key=lambda p: numero_gdi(p.gdi))


# --- Windows (ctypes) -------------------------------------------------------------------------------------------------
class _LUID(ctypes.Structure):
    _fields_ = [("lo", W.DWORD), ("hi", W.LONG)]


class _Racional(ctypes.Structure):
    _fields_ = [("n", W.UINT), ("d", W.UINT)]


class _Fuente(ctypes.Structure):
    _fields_ = [("adaptador", _LUID), ("id", W.UINT), ("modo", W.UINT), ("banderas", W.UINT)]


class _Destino(ctypes.Structure):
    _fields_ = [
        ("adaptador", _LUID), ("id", W.UINT), ("modo", W.UINT), ("tecnologia", W.UINT), ("rotacion", W.UINT), ("escala", W.UINT),
        ("frecuencia", _Racional), ("orden", W.UINT), ("disponible", W.BOOL), ("banderas", W.UINT),
    ]


class _Ruta(ctypes.Structure):
    _fields_ = [("fuente", _Fuente), ("destino", _Destino), ("banderas", W.UINT)]


class _Modo(ctypes.Structure):
    _fields_ = [("tipo", W.UINT), ("id", W.UINT), ("adaptador", _LUID), ("datos", ctypes.c_ubyte * 48)]


class _Cabecera(ctypes.Structure):
    _fields_ = [("tipo", W.UINT), ("tam", W.UINT), ("adaptador", _LUID), ("id", W.UINT)]


class _NombreFuente(ctypes.Structure):
    _fields_ = [("cab", _Cabecera), ("gdi", W.WCHAR * 32)]


class _NombreDestino(ctypes.Structure):
    _fields_ = [
        ("cab", _Cabecera), ("banderas", W.UINT), ("tecnologia", W.UINT), ("fabricante", W.WORD), ("producto", W.WORD),
        ("conector", W.UINT), ("nombre", W.WCHAR * 64), ("ruta", W.WCHAR * 128),
    ]


_SOLO_ACTIVAS = 0x2  # QDC_ONLY_ACTIVE_PATHS
_VALIDAR, _APLICAR = 0x40, 0x80  # SDC_VALIDATE, SDC_APPLY
_CONFIG_DADA, _PERMITIR_CAMBIOS = 0x20, 0x400  # SDC_USE_SUPPLIED_DISPLAY_CONFIG, SDC_ALLOW_CHANGES
_EXTENDER = 0x4  # SDC_TOPOLOGY_EXTEND
_NO_VALIDO = 87  # ERROR_INVALID_PARAMETER


def _id_destino(r: _Ruta) -> str:
    return f"{r.destino.adaptador.lo}.{r.destino.adaptador.hi}.{r.destino.id}"


def _posicion(m: _Modo) -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) de un modo de fuente: ancho, alto, formato y posición (x, y) como enteros de 32 bits."""
    d = bytes(m.datos)
    ancho, alto, _formato, x, y = (int.from_bytes(d[i:i + 4], "little", signed=i >= 12) for i in range(0, 20, 4))
    return x, y, ancho, alto


def _desplazar(m: _Modo, dx: int, dy: int) -> None:
    d = bytearray(bytes(m.datos))
    x = int.from_bytes(d[12:16], "little", signed=True) - dx
    y = int.from_bytes(d[16:20], "little", signed=True) - dy
    d[12:16], d[16:20] = x.to_bytes(4, "little", signed=True), y.to_bytes(4, "little", signed=True)
    m.datos[:] = list(d[:48])


def _error_windows(codigo: int, que: str) -> ErrorPantallas:
    if codigo == _NO_VALIDO:
        return ErrorPantallas(f"Windows no acepta esa disposición de pantallas ({que}).")
    return ErrorPantallas(f"Windows no pudo {que} (código {codigo}).")


class ApiWindows:
    """Lo único que habla con ``SetDisplayConfig`` y ``QueryDisplayConfig``."""

    def __init__(self):
        self._u = ctypes.WinDLL("user32")

    def consultar(self) -> Disposicion:
        u = self._u
        n_rutas, n_modos = W.UINT(), W.UINT()
        if u.GetDisplayConfigBufferSizes(_SOLO_ACTIVAS, ctypes.byref(n_rutas), ctypes.byref(n_modos)) != 0:
            raise ErrorPantallas("Windows no pudo decir qué pantallas hay activas.")
        rutas, modos = (_Ruta * n_rutas.value)(), (_Modo * n_modos.value)()
        r = u.QueryDisplayConfig(_SOLO_ACTIVAS, ctypes.byref(n_rutas), rutas, ctypes.byref(n_modos), modos, None)
        if r != 0:
            raise _error_windows(r, "consultar las pantallas")
        rutas, modos = list(rutas)[: n_rutas.value], list(modos)[: n_modos.value]
        pantallas = []
        for ruta in rutas:
            x, y, ancho, alto = _posicion(modos[ruta.fuente.modo])
            pantallas.append(Pantalla(_id_destino(ruta), self._gdi(ruta), self._nombre(ruta), x, y, ancho, alto))
        return Disposicion(tuple(pantallas), (tuple(bytes(r) for r in rutas), tuple(bytes(m) for m in modos)))

    def _gdi(self, ruta: _Ruta) -> str:
        n = _NombreFuente()
        n.cab.tipo, n.cab.tam, n.cab.adaptador, n.cab.id = 1, ctypes.sizeof(n), ruta.fuente.adaptador, ruta.fuente.id
        return n.gdi if self._u.DisplayConfigGetDeviceInfo(ctypes.byref(n)) == 0 else ""

    def _nombre(self, ruta: _Ruta) -> str:
        n = _NombreDestino()
        n.cab.tipo, n.cab.tam, n.cab.adaptador, n.cab.id = 2, ctypes.sizeof(n), ruta.destino.adaptador, ruta.destino.id
        if self._u.DisplayConfigGetDeviceInfo(ctypes.byref(n)) != 0:
            return ""
        return n.nombre

    def aplicar(self, original: Disposicion, mantener: list[str], solo_validar: bool = False) -> None:
        """Deja activas **solo** las pantallas de ``mantener``, con la posición que tenían en ``original``. Si ninguna queda
        en (0, 0), la primera pasa a ser la principal y las demás se desplazan con ella (Windows exige una principal)."""
        rutas = [_Ruta.from_buffer_copy(b) for b in original.datos[0]]
        modos = [_Modo.from_buffer_copy(b) for b in original.datos[1]]
        elegidas = [r for r in rutas if _id_destino(r) in mantener]
        if not elegidas:
            raise ErrorPantallas("No quedaría ninguna pantalla activa.")
        posiciones = {r.fuente.modo: _posicion(modos[r.fuente.modo])[:2] for r in elegidas}
        if (0, 0) not in posiciones.values():
            conocidas = {p.id: p for p in original.pantallas}
            candidatas = [conocidas[_id_destino(r)] for r in elegidas if _id_destino(r) in conocidas]
            nueva = elegir_principal(candidatas) if candidatas else None
            ruta_nueva = next((r for r in elegidas if nueva is not None and _id_destino(r) == nueva.id), elegidas[0])
            dx, dy = posiciones[ruta_nueva.fuente.modo]
            for i in posiciones:
                _desplazar(modos[i], dx, dy)
        cr, cm = (_Ruta * len(elegidas))(*elegidas), (_Modo * len(modos))(*modos)
        banderas = _CONFIG_DADA | _PERMITIR_CAMBIOS  # nunca SDC_SAVE_TO_DATABASE: no se guarda como configuración de Windows
        r = self._u.SetDisplayConfig(len(elegidas), cr, len(modos), cm, banderas | _VALIDAR)
        if r != 0:
            raise _error_windows(r, "validar el cambio de pantallas")
        if solo_validar:
            return
        r = self._u.SetDisplayConfig(len(elegidas), cr, len(modos), cm, banderas | _APLICAR)
        if r != 0:
            raise _error_windows(r, "cambiar las pantallas")

    def extender(self) -> None:
        r = self._u.SetDisplayConfig(0, None, 0, None, _APLICAR | _EXTENDER)
        if r != 0:
            raise _error_windows(r, "extender las pantallas")

    @staticmethod
    def a_json(d: Disposicion) -> dict:
        return {
            "pantallas": [vars(p) for p in d.pantallas],
            "rutas": [b.hex() for b in d.datos[0]], "modos": [b.hex() for b in d.datos[1]],
        }

    @staticmethod
    def de_json(o: dict) -> Disposicion:
        pantallas = tuple(Pantalla(**p) for p in o["pantallas"])
        return Disposicion(pantallas, (tuple(bytes.fromhex(h) for h in o["rutas"]), tuple(bytes.fromhex(h) for h in o["modos"])))


# --- Lógica (sin Windows) ---------------------------------------------------------------------------------------------
def ruta_estado() -> Path:
    base = os.environ.get("APPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Vislumbra" / NOMBRE_ARCHIVO


class Pantallas:
    """Qué pantallas ha apagado Vislumbra y cómo volver a encenderlas. El archivo de estado existe **solo mientras haya algo
    apagado**: si queda uno de una ejecución que murió, ``encender_todo`` lo deshace."""

    def __init__(self, ruta: Path | None = None, api=None):
        self.ruta = Path(ruta) if ruta is not None else ruta_estado()
        self.api = api if api is not None else ApiWindows()
        self._original: Disposicion | None = None
        self._apagadas: dict[str, Apagada] = {}
        self._cargar()

    # -- consulta -----------------------------------------------------------------------------------------------------
    def activas(self) -> list[Pantalla]:
        return list(self.api.consultar().pantallas)

    def apagadas(self) -> list[Apagada]:
        return list(self._apagadas.values())

    def hay_pendientes(self) -> bool:
        return bool(self._apagadas) or self._original is not None

    def puede_apagar(self) -> bool:
        """Falso si solo queda una pantalla activa (esa nunca se apaga)."""
        try:
            return len(self.activas()) > 1
        except ErrorPantallas:
            return False

    # -- cambios ------------------------------------------------------------------------------------------------------
    def apagar(self, gdi: str, clave: str, nombre: str) -> None:
        actual = self.api.consultar()
        if len(actual.pantallas) <= 1:
            raise ErrorPantallas("No se puede apagar la última pantalla activa.")
        destino = next((p for p in actual.pantallas if p.gdi == gdi), None)
        if destino is None:
            raise ErrorPantallas("Esa pantalla ya no está activa.")
        primera = self._original is None
        original = actual if primera else self._original
        mantener = [p.id for p in actual.pantallas if p.id != destino.id]
        self.api.aplicar(original, mantener, solo_validar=True)  # si Windows lo rechaza, no se ha tocado nada
        self._original = original
        self._apagadas[clave] = Apagada(clave, destino.id, nombre or destino.nombre or "Pantalla")
        self._guardar()  # antes de aplicar: si la app muriera a mitad, queda constancia de qué reconectar
        try:
            self.api.aplicar(original, mantener)
        except ErrorPantallas:
            del self._apagadas[clave]
            if not self._apagadas:
                self._original = None
            self._guardar()
            raise

    def encender(self, clave: str) -> None:
        apagada = self._apagadas.get(clave)
        if apagada is None:
            return
        if self._original is None:
            self._reconectar_sin_disposicion()
            return
        mantener = [p.id for p in self.api.consultar().pantallas] + [apagada.id]
        self.api.aplicar(self._original, mantener)
        del self._apagadas[clave]
        if not self._apagadas:
            self._original = None
        self._guardar()

    def encender_todo(self) -> bool:
        """Vuelve a la disposición original. ``True`` si había algo que reconectar."""
        if not self.hay_pendientes():
            return False
        if self._original is None:
            self._reconectar_sin_disposicion()
            return True
        try:
            self.api.aplicar(self._original, [p.id for p in self._original.pantallas])
        except ErrorPantallas:
            self.api.extender()  # plan B: activar todo lo conectado, como Win+P «Extender»
        self._apagadas.clear()
        self._original = None
        self._guardar()
        return True

    def _reconectar_sin_disposicion(self) -> None:
        self.api.extender()
        self._apagadas.clear()
        self._original = None
        self._guardar()

    # -- archivo ------------------------------------------------------------------------------------------------------
    def _guardar(self) -> None:
        if not self._apagadas and self._original is None:
            try:
                self.ruta.unlink(missing_ok=True)
            except OSError:
                pass
            return
        datos = {
            "version": VERSION_ARCHIVO,
            "original": None if self._original is None else self.api.a_json(self._original),
            "apagadas": [vars(a) for a in self._apagadas.values()],
        }
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            temporal = self.ruta.with_suffix(".tmp")
            temporal.write_text(json.dumps(datos), encoding="utf-8")
            os.replace(temporal, self.ruta)
        except OSError as e:
            raise ErrorPantallas(f"No se pudo guardar el estado de las pantallas apagadas: {e}") from e

    def _cargar(self) -> None:
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
            self._original = None if datos.get("original") is None else self.api.de_json(datos["original"])
            self._apagadas = {a["clave"]: Apagada(**a) for a in datos.get("apagadas", [])}
        except (OSError, ValueError, KeyError, TypeError):
            self._original, self._apagadas = None, {}  # ilegible: se ignora (reiniciar devuelve todo igualmente)
