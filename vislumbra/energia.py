# SPDX-License-Identifier: GPL-3.0-or-later
"""Avisos de Windows sobre suspensión, sesión y cambios de pantalla (incidencia I-14).

Una ventana oculta, en un hilo propio, recibe los mensajes que Windows reparte a las ventanas de
primer nivel y los traduce a nombres sencillos que se pasan a ``al_evento(nombre)``, siempre desde
el hilo de esta ventana (quien escucha debe limitarse a encolar):

- ``suspender`` · ``reanudar``: el equipo pasa a suspensión o vuelve de ella (tapa del portátil incluida).
- ``sesion_bloqueada`` · ``sesion_desbloqueada``: Win+L y volver a entrar.
- ``pantallas``: cambió la resolución, la disposición o los monitores conectados.

Solo escucha: no toca la pantalla, el registro ni los controladores. Si algo falla al crearla, la app
sigue funcionando sin estos avisos.
"""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

WM_QUIT = 0x0012
WM_DISPLAYCHANGE = 0x007E
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1

PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
WTS_SESSION_LOCK = 0x0007
WTS_SESSION_UNLOCK = 0x0008

SUSPENDER, REANUDAR = "suspender", "reanudar"
SESION_BLOQUEADA, SESION_DESBLOQUEADA = "sesion_bloqueada", "sesion_desbloqueada"
PANTALLAS = "pantallas"
EVENTOS = (SUSPENDER, REANUDAR, SESION_BLOQUEADA, SESION_DESBLOQUEADA, PANTALLAS)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE), ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE), ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
    ]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD), ("pt", wintypes.POINT),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.DefWindowProcW.restype = LRESULT
_user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
_user32.RegisterClassW.restype = wintypes.ATOM
_user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
_user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
]
_user32.CreateWindowExW.restype = wintypes.HWND
_user32.DestroyWindow.argtypes = [wintypes.HWND]
_user32.GetMessageW.argtypes = [ctypes.POINTER(_MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
_user32.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
_user32.DispatchMessageW.restype = LRESULT
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def nombre_del_mensaje(mensaje: int, wparam: int) -> str | None:
    """Traduce un mensaje de Windows a uno de ``EVENTOS`` (o ``None`` si no interesa). Función pura."""
    if mensaje == WM_POWERBROADCAST:
        if wparam == PBT_APMSUSPEND:
            return SUSPENDER
        if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            return REANUDAR
    elif mensaje == WM_WTSSESSION_CHANGE:
        if wparam == WTS_SESSION_LOCK:
            return SESION_BLOQUEADA
        if wparam == WTS_SESSION_UNLOCK:
            return SESION_DESBLOQUEADA
    elif mensaje == WM_DISPLAYCHANGE:
        return PANTALLAS
    return None


class VigilanteEnergia:
    """Ventana oculta que avisa de suspensión, sesión y pantallas. ``iniciar()`` devuelve ``False`` si no pudo crearse."""

    def __init__(self, al_evento: Callable[[str], None]):
        self._al_evento = al_evento
        self._hilo: threading.Thread | None = None
        self._listo = threading.Event()
        self._tid = 0
        self.hwnd = 0
        self._error = ""
        self.registro = {"suspension": False, "sesion": False}  # qué avisos opcionales aceptó Windows
        self._proc = WNDPROC(self._procesar)  # se guarda: si Python lo recoge, Windows llamaría a memoria liberada

    @property
    def vivo(self) -> bool:
        return self._hilo is not None and self._hilo.is_alive() and bool(self.hwnd)

    @property
    def error(self) -> str:
        return self._error

    def iniciar(self, espera: float = 3.0) -> bool:
        if self._hilo is not None:
            return self.vivo
        self._hilo = threading.Thread(target=self._bucle, name="vislumbra-energia", daemon=True)
        self._hilo.start()
        return self._listo.wait(espera) and bool(self.hwnd)

    def parar(self, espera: float = 2.0) -> None:
        if self._hilo is None:
            return
        if self._tid:
            _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        if self._hilo is not threading.current_thread():
            self._hilo.join(espera)
        self._hilo = None

    def _procesar(self, hwnd, mensaje, wparam, lparam) -> int:
        nombre = nombre_del_mensaje(int(mensaje), int(wparam))
        if nombre is not None:
            try:
                self._al_evento(nombre)
            except Exception:  # noqa: BLE001 - un fallo de quien escucha no debe romper el bucle de Windows
                pass
        if mensaje == WM_POWERBROADCAST:
            return 1  # TRUE: se acepta el aviso
        return _user32.DefWindowProcW(hwnd, mensaje, wparam, lparam)

    def _bucle(self) -> None:
        self._tid = int(_kernel32.GetCurrentThreadId())
        instancia = _kernel32.GetModuleHandleW(None)
        clase = f"VislumbraEnergia{self._tid}"
        registrada = False
        hwnd = None
        registrado_sesion = False
        aviso_energia = None
        try:
            wc = _WNDCLASSW()
            wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._proc, instancia, clase
            if not _user32.RegisterClassW(ctypes.byref(wc)):
                raise OSError(f"RegisterClassW falló ({ctypes.get_last_error()})")
            registrada = True
            hwnd = _user32.CreateWindowExW(0, clase, "Vislumbra (energía)", 0, 0, 0, 0, 0, None, None, instancia, None)
            if not hwnd:
                raise OSError(f"CreateWindowExW falló ({ctypes.get_last_error()})")
            try:  # avisos de bloqueo y desbloqueo; si no se puede, se sigue sin ellos
                wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
                wts.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
                registrado_sesion = bool(wts.WTSRegisterSessionNotification(hwnd, 0))  # NOTIFY_FOR_THIS_SESSION
            except OSError:
                pass
            try:  # garantiza los avisos de suspender y reanudar aunque el equipo use suspensión moderna (Windows 8 o posterior)
                _user32.RegisterSuspendResumeNotification.argtypes = [wintypes.HANDLE, wintypes.DWORD]
                _user32.RegisterSuspendResumeNotification.restype = wintypes.HANDLE
                aviso_energia = _user32.RegisterSuspendResumeNotification(hwnd, 0)  # DEVICE_NOTIFY_WINDOW_HANDLE
            except (OSError, AttributeError):
                aviso_energia = None
            self.registro = {"suspension": bool(aviso_energia), "sesion": registrado_sesion}
            self.hwnd = int(hwnd)
            self._listo.set()
            msg = _MSG()
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        except OSError as e:
            self._error = str(e)
        finally:
            self.hwnd = 0
            self._listo.set()
            if hwnd:
                if aviso_energia:
                    try:
                        _user32.UnregisterSuspendResumeNotification(wintypes.HANDLE(aviso_energia))
                    except (OSError, AttributeError):
                        pass
                if registrado_sesion:
                    try:
                        ctypes.WinDLL("wtsapi32").WTSUnRegisterSessionNotification(hwnd)
                    except OSError:
                        pass
                _user32.DestroyWindow(hwnd)
            if registrada:
                _user32.UnregisterClassW(clase, instancia)

    def enviar_de_prueba(self, mensaje: int, wparam: int = 0) -> bool:
        """Solo para pruebas: entrega un mensaje a la ventana como si lo mandara Windows."""
        return bool(self.hwnd) and bool(_user32.PostMessageW(self.hwnd, mensaje, wparam, 0))
