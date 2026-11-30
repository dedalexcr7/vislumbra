# SPDX-License-Identifier: GPL-3.0-or-later
"""Mide el consumo de un proceso en marcha (CPU, memoria, hilos, handles y antigüedad).

Solo lectura: no toca la gamma, ni el registro, ni el proceso medido. Sirve para comparar
versiones de Vislumbra con la misma vara (regla 2 de ``docs/plan-fase-10.md``).

Uso:
    python herramientas/medir_consumo.py [--nombre Vislumbra.exe | --pid N]
                                         [--segundos 30] [--por-hilo] [--md]

La CPU sale como «% de un núcleo» y, entre paréntesis, como «% del equipo». Windows no da
nombres de hilo: el reparto por hilo identifica cada uno por su hora de creación, y qué hilo
es cuál es una hipótesis.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass, field

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
THREAD_QUERY_LIMITED_INFORMATION = 0x0800
TH32CS_SNAPPROCESS = 0x2
TH32CS_SNAPTHREAD = 0x4
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_psapi = ctypes.WinDLL("psapi", use_last_error=True)


class _FILETIME(ctypes.Structure):
    _fields_ = [("bajo", wintypes.DWORD), ("alto", wintypes.DWORD)]

    def valor(self) -> int:
        """Intervalos de 100 ns."""
        return (self.alto << 32) | self.bajo


class _MEMORIA(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


class _PROCESO(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _HILO(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.OpenThread.restype = wintypes.HANDLE
_k32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESO)]
_k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESO)]
_k32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(_HILO)]
_k32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(_HILO)]
_k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(_FILETIME)] * 4
_k32.GetThreadTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(_FILETIME)] * 4
_k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.GetSystemTimeAsFileTime.argtypes = [ctypes.POINTER(_FILETIME)]
_psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MEMORIA), wintypes.DWORD]


@dataclass(frozen=True)
class Muestra:
    """Lectura puntual de un proceso."""

    instante: float  # time.monotonic()
    cpu_100ns: int  # CPU de usuario + núcleo acumulada por el proceso
    memoria_trabajo: int
    memoria_privada: int
    handles: int
    hilos: dict[int, tuple[int, int]] = field(default_factory=dict)  # id -> (creación, CPU 100 ns)


@dataclass(frozen=True)
class Informe:
    pid: int
    segundos: float
    nucleos: int
    cpu_nucleo_pct: float  # % de un núcleo durante la medida
    memoria_trabajo_mb: float
    memoria_privada_mb: float
    hilos: int
    handles: int
    antiguedad_s: float
    cpu_por_hilo: list[tuple[int, float]] = field(default_factory=list)  # (creación, % de un núcleo)

    @property
    def cpu_equipo_pct(self) -> float:
        return self.cpu_nucleo_pct / self.nucleos if self.nucleos else 0.0


def _hallar(nombre: str) -> list[int]:
    """PID de los procesos con ese nombre de archivo (sin distinguir mayúsculas)."""
    instantanea = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if instantanea in (None, INVALID_HANDLE_VALUE):
        return []
    pids: list[int] = []
    try:
        entrada = _PROCESO()
        entrada.dwSize = ctypes.sizeof(_PROCESO)
        ok = _k32.Process32FirstW(instantanea, ctypes.byref(entrada))
        while ok:
            if entrada.szExeFile.lower() == nombre.lower():
                pids.append(int(entrada.th32ProcessID))
            ok = _k32.Process32NextW(instantanea, ctypes.byref(entrada))
    finally:
        _k32.CloseHandle(instantanea)
    return pids


def _ids_de_hilos(pid: int) -> list[int]:
    instantanea = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if instantanea in (None, INVALID_HANDLE_VALUE):
        return []
    ids: list[int] = []
    try:
        entrada = _HILO()
        entrada.dwSize = ctypes.sizeof(_HILO)
        ok = _k32.Thread32First(instantanea, ctypes.byref(entrada))
        while ok:
            if entrada.th32OwnerProcessID == pid:
                ids.append(int(entrada.th32ThreadID))
            ok = _k32.Thread32Next(instantanea, ctypes.byref(entrada))
    finally:
        _k32.CloseHandle(instantanea)
    return ids


def _tiempos(manejador, funcion) -> tuple[int, int] | None:
    """(creación, CPU) en intervalos de 100 ns; None si falla."""
    creacion, salida, nucleo, usuario = (_FILETIME() for _ in range(4))
    if not funcion(manejador, *(ctypes.byref(t) for t in (creacion, salida, nucleo, usuario))):
        return None
    return creacion.valor(), nucleo.valor() + usuario.valor()


def muestrear(pid: int) -> Muestra | None:
    """Lee el proceso; None si ya no existe o no se puede abrir (por permisos)."""
    manejador = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not manejador:
        return None
    try:
        tiempos = _tiempos(manejador, _k32.GetProcessTimes)
        memoria = _MEMORIA()
        memoria.cb = ctypes.sizeof(_MEMORIA)
        if tiempos is None or not _psapi.GetProcessMemoryInfo(manejador, ctypes.byref(memoria), memoria.cb):
            return None
        cuenta = wintypes.DWORD(0)
        _k32.GetProcessHandleCount(manejador, ctypes.byref(cuenta))
    finally:
        _k32.CloseHandle(manejador)
    hilos: dict[int, tuple[int, int]] = {}
    for tid in _ids_de_hilos(pid):
        h = _k32.OpenThread(THREAD_QUERY_LIMITED_INFORMATION, False, tid)
        if not h:
            continue
        try:
            t = _tiempos(h, _k32.GetThreadTimes)
        finally:
            _k32.CloseHandle(h)
        if t is not None:
            hilos[tid] = t
    return Muestra(
        instante=time.monotonic(),
        cpu_100ns=tiempos[1],
        memoria_trabajo=int(memoria.WorkingSetSize),
        memoria_privada=int(memoria.PrivateUsage),
        handles=int(cuenta.value),
        hilos=hilos,
    )


def antiguedad_s(pid: int) -> float:
    """Segundos desde que se creó el proceso (0 si no se puede leer)."""
    manejador = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not manejador:
        return 0.0
    try:
        tiempos = _tiempos(manejador, _k32.GetProcessTimes)
    finally:
        _k32.CloseHandle(manejador)
    if tiempos is None:
        return 0.0
    ahora = _FILETIME()
    _k32.GetSystemTimeAsFileTime(ctypes.byref(ahora))
    return max(0.0, (ahora.valor() - tiempos[0]) / 1e7)


def informe(pid: int, antes: Muestra, despues: Muestra) -> Informe:
    """Resume dos muestras (CPU como % de un núcleo entre ambas)."""
    segundos = max(despues.instante - antes.instante, 1e-9)
    cpu = (despues.cpu_100ns - antes.cpu_100ns) / 1e7 / segundos * 100.0
    por_hilo = []
    for tid, (creacion, cpu_despues) in despues.hilos.items():
        cpu_antes = antes.hilos.get(tid, (creacion, cpu_despues))[1]
        por_hilo.append((creacion, (cpu_despues - cpu_antes) / 1e7 / segundos * 100.0))
    por_hilo.sort(key=lambda par: par[1], reverse=True)
    return Informe(
        pid=pid,
        segundos=segundos,
        nucleos=os.cpu_count() or 1,
        cpu_nucleo_pct=cpu,
        memoria_trabajo_mb=despues.memoria_trabajo / 2**20,
        memoria_privada_mb=despues.memoria_privada / 2**20,
        hilos=len(despues.hilos) or len(_ids_de_hilos(pid)),
        handles=despues.handles,
        antiguedad_s=antiguedad_s(pid),
        cpu_por_hilo=por_hilo,
    )


def medir(pid: int, segundos: float, por_hilo: bool = False) -> Informe | None:
    antes = muestrear(pid)
    if antes is None:
        return None
    time.sleep(segundos)
    despues = muestrear(pid)
    if despues is None:
        return None
    resultado = informe(pid, antes, despues)
    if not por_hilo:
        resultado = Informe(**{**resultado.__dict__, "cpu_por_hilo": []})
    return resultado


def _coma(valor: float, decimales: int = 1) -> str:
    return f"{valor:.{decimales}f}".replace(".", ",")


def formatear(r: Informe, markdown: bool = False) -> str:
    cpu = f"{_coma(r.cpu_nucleo_pct, 2)} % de un núcleo ({_coma(r.cpu_equipo_pct, 2)} % del equipo, {r.nucleos} núcleos)"
    filas = [
        ("Medida", f"{_coma(r.segundos, 0)} s"),
        ("CPU", cpu),
        ("Memoria de trabajo", f"{_coma(r.memoria_trabajo_mb)} MB"),
        ("Memoria privada", f"{_coma(r.memoria_privada_mb)} MB"),
        ("Hilos", str(r.hilos)),
        ("Handles", str(r.handles)),
        ("Antigüedad del proceso", f"{_coma(r.antiguedad_s / 60)} min"),
    ]
    if markdown:
        salida = ["| Magnitud | Valor |", "|---|---|"] + [f"| {a} | {b} |" for a, b in filas]
    else:
        salida = [f"{a:<24}{b}" for a, b in filas]
    if r.cpu_por_hilo:
        salida.append("")
        salida.append("Reparto por hilo (se identifica por su orden de creación; sin nombres):")
        for i, (_, pct) in enumerate(r.cpu_por_hilo[:6], 1):
            salida.append(f"  hilo {i}: {_coma(pct, 2)} % de un núcleo")
    return "\n".join(salida)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = ap.add_mutually_exclusive_group()
    grupo.add_argument("--nombre", default="Vislumbra.exe", help="nombre del proceso (por defecto Vislumbra.exe)")
    grupo.add_argument("--pid", type=int, help="PID concreto")
    ap.add_argument("--segundos", type=float, default=30.0)
    ap.add_argument("--por-hilo", action="store_true")
    ap.add_argument("--md", action="store_true", help="tabla en Markdown")
    args = ap.parse_args(argv)

    if args.pid:
        pids = [args.pid]
    else:
        pids = _hallar(args.nombre)
        if not pids:
            print(f"No hay ningún proceso «{args.nombre}» en marcha.", file=sys.stderr)
            return 1
        if len(pids) > 1:
            print(f"Varios procesos «{args.nombre}»: {pids}. Mido el primero; usa --pid para elegir.", file=sys.stderr)
    resultado = medir(pids[0], args.segundos, por_hilo=args.por_hilo)
    if resultado is None:
        print(f"No se pudo leer el proceso {pids[0]} (¿ya terminó o faltan permisos?).", file=sys.stderr)
        return 1
    print(formatear(resultado, markdown=args.md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
