# SPDX-License-Identifier: GPL-3.0-or-later
"""El ayudante que reemplaza los archivos de la app por los de la versión nueva (fase 8; ``docs/plan-fase-8.md``).

Se ejecuta como ``Actualizador.exe`` (copiado a ``%TEMP%`` por la app, para no estar dentro de la carpeta que va a
reemplazar) **después de que la app se cierre**. Solo usa la biblioteca estándar. Pasos:

1. Espera a que la app termine (si no termina, **no toca nada**).
2. Copia la carpeta actual a ``<carpeta>.anterior`` (copia de seguridad).
3. Copia encima los archivos de la versión nueva, reintentando si alguno está bloqueado un momento. **No borra** nada que
   no venga en el paquete. La configuración del usuario (``%APPDATA%\\Vislumbra``) está fuera de la carpeta y no se toca.
4. Lanza la app nueva y comprueba que sigue viva unos segundos.
5. Si todo fue bien borra la copia de seguridad y la carpeta de la versión nueva; si algo falla, **restaura** la
   anterior (lo cambiado vuelve y lo añadido se quita), la relanza y deja constancia.

Cada paso queda anotado en el registro (``vislumbra.log``). Códigos de salida: ``CORRECTO``, ``RESTAURADO`` (falló y se
volvió a la versión anterior), ``SIN_CAMBIOS`` (no se llegó a tocar nada) y ``ERROR_GRAVE`` (no se pudo ni restaurar; la
copia de seguridad queda en ``<carpeta>.anterior``).
"""

from __future__ import annotations

import argparse
import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from ctypes import wintypes
from pathlib import Path

CORRECTO, RESTAURADO, SIN_CAMBIOS, ERROR_GRAVE = 0, 1, 2, 3
ESPERA_FIN = 30.0  # segundos que se espera a que la app termine
SEGUNDOS_VIVO = 10.0  # la versión nueva debe seguir viva este tiempo
REINTENTOS = 20  # intentos por archivo si está bloqueado (con 0,5 s entre ellos)
SYNCHRONIZE = 0x00100000
ERROR_PARAMETRO_INVALIDO = 87  # OpenProcess: el proceso ya no existe


def nombre_exe_valido(nombre: object) -> bool:
    """Solo un nombre de archivo ``.exe`` sencillo: nada de rutas, unidades ni ``..``."""
    return isinstance(nombre, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*\.exe", nombre, re.IGNORECASE) is not None


class _Registro:
    def __init__(self, ruta: Path | None):
        self._ruta = Path(ruta) if ruta else None

    def __call__(self, texto: str) -> None:
        if self._ruta is None:
            return
        try:
            with open(self._ruta, "a", encoding="utf-8", errors="replace") as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {texto}\n")
        except OSError:
            pass  # no poder anotar no debe impedir actualizar


# --- Procesos ------------------------------------------------------------------------------------------------------
def esperar_fin(pid: int, segundos: float) -> bool:
    """``True`` si el proceso ``pid`` ha terminado (o ya no existe) antes de ``segundos``."""
    if not pid:
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(SYNCHRONIZE, False, pid)
    if not h:
        return ctypes.get_last_error() == ERROR_PARAMETRO_INVALIDO
    try:
        return k32.WaitForSingleObject(h, int(segundos * 1000)) == 0  # WAIT_OBJECT_0
    finally:
        k32.CloseHandle(h)


def lanzar_proceso(instalacion: Path, exe: str, argumentos: Sequence[str]):
    """Abre la app sin ligarla a este proceso (que terminará enseguida)."""
    return subprocess.Popen(
        [str(Path(instalacion) / exe), *argumentos], cwd=str(instalacion), close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


# --- Copias --------------------------------------------------------------------------------------------------------
def _copiar_archivo(origen: Path, destino: Path, **kw) -> None:
    shutil.copy2(origen, destino)


def _bloqueado(e: OSError) -> bool:
    return isinstance(e, PermissionError) or getattr(e, "winerror", None) in (32, 33)  # en uso por otro programa


def _copiar_con_reintentos(origen: Path, destino: Path, reintentos: int, pausa: Callable[[float], None]) -> None:
    for intento in range(1, max(1, reintentos) + 1):
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            _copiar_archivo(origen, destino)
            return
        except OSError as e:
            if not _bloqueado(e) or intento >= max(1, reintentos):
                raise
            pausa(0.5)


def _archivos(base: Path) -> list[Path]:
    return sorted(p for p in base.rglob("*") if p.is_file() and not p.is_symlink())


def _copiar_arbol(origen: Path, destino: Path, reintentos: int, pausa: Callable[[float], None]) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for archivo in _archivos(origen):
        _copiar_con_reintentos(archivo, destino / archivo.relative_to(origen), reintentos, pausa)


def _quitar_vacias(carpetas: Sequence[Path]) -> None:
    for c in sorted(carpetas, key=lambda p: len(p.parts), reverse=True):
        try:
            c.rmdir()
        except OSError:
            pass


def _restaurar(respaldo: Path, instalacion: Path, agregados: Sequence[Path], carpetas_nuevas: Sequence[Path],
               reintentos: int, pausa: Callable[[float], None]) -> None:
    """Deja la instalación como estaba: vuelve lo copiado desde la copia de seguridad y se quita lo que se añadió."""
    for archivo in _archivos(respaldo):
        _copiar_con_reintentos(archivo, instalacion / archivo.relative_to(respaldo), reintentos, pausa)
    for rel in agregados:
        try:
            (instalacion / rel).unlink()
        except OSError:
            pass
    _quitar_vacias(list(carpetas_nuevas))


def _sigue_viva(proceso, segundos: float, pausa: Callable[[float], None]) -> bool:
    inicio = time.monotonic()
    while time.monotonic() - inicio < segundos:
        if proceso.poll() is not None:
            return False
        pausa(0.1)
    return proceso.poll() is None


def _mismo_o_anidado(a: Path, b: Path) -> bool:
    a, b = a.resolve(), b.resolve()
    return a == b or a in b.parents or b in a.parents


# --- Lo principal ----------------------------------------------------------------------------------------------------
def actualizar(
    *, pid: int, instalacion: Path, nueva: Path, exe: str, argumentos: Sequence[str] = (), registro: Path | None = None,
    lanzar: Callable = lanzar_proceso, esperar_fin: Callable[[int, float], bool] = esperar_fin,
    segundos_vivo: float = SEGUNDOS_VIVO, pausa: Callable[[float], None] = time.sleep, reintentos: int = REINTENTOS,
    espera_fin: float = ESPERA_FIN,
) -> int:
    log = _Registro(registro)
    instalacion, nueva = Path(instalacion), Path(nueva)
    log(f"Actualizador: instalación en «{instalacion}», versión nueva en «{nueva}».")
    if not nombre_exe_valido(exe) or not (instalacion / exe).is_file():
        log("Actualizador: la instalación no tiene el ejecutable esperado; no se hace nada.")
        return SIN_CAMBIOS
    if not nueva.is_dir() or not (nueva / exe).is_file() or _mismo_o_anidado(instalacion, nueva):
        log("Actualizador: la carpeta de la versión nueva no es válida; no se hace nada.")
        return SIN_CAMBIOS
    if not esperar_fin(pid, espera_fin):
        log("Actualizador: la app no terminó a tiempo; no se toca nada.")
        return SIN_CAMBIOS

    respaldo = instalacion.parent / (instalacion.name + ".anterior")
    shutil.rmtree(respaldo, ignore_errors=True)
    try:
        _copiar_arbol(instalacion, respaldo, reintentos, pausa)
    except OSError as e:
        log(f"Actualizador: no se pudo hacer la copia de seguridad ({e}); no se cambia nada.")
        shutil.rmtree(respaldo, ignore_errors=True)
        _relanzar(lanzar, instalacion, exe, argumentos, log)
        return SIN_CAMBIOS
    log(f"Actualizador: copia de seguridad en «{respaldo}».")

    agregados: list[Path] = []
    carpetas_nuevas: list[Path] = []
    try:
        for archivo in _archivos(nueva):
            rel = archivo.relative_to(nueva)
            destino = instalacion / rel
            if not destino.exists():
                agregados.append(rel)
            for padre in reversed(rel.parents):
                if padre != Path(".") and not (instalacion / padre).exists() and (instalacion / padre) not in carpetas_nuevas:
                    carpetas_nuevas.append(instalacion / padre)
            _copiar_con_reintentos(archivo, destino, reintentos, pausa)
        log(f"Actualizador: Archivos reemplazados o añadidos: {len(_archivos(nueva))}.")
    except OSError as e:
        log(f"Actualizador: falló al copiar la versión nueva ({e}); se restaura la anterior.")
        return _volver(respaldo, instalacion, agregados, carpetas_nuevas, exe, argumentos, lanzar, reintentos, pausa, log)

    try:
        proceso = lanzar(instalacion, exe, argumentos)
    except OSError as e:
        log(f"Actualizador: no se pudo abrir la versión nueva ({e}); se restaura la anterior.")
        return _volver(respaldo, instalacion, agregados, carpetas_nuevas, exe, argumentos, lanzar, reintentos, pausa, log)
    if not _sigue_viva(proceso, segundos_vivo, pausa):
        log("Actualizador: la versión nueva se cerró nada más abrirse; se restaura la anterior.")
        return _volver(respaldo, instalacion, agregados, carpetas_nuevas, exe, argumentos, lanzar, reintentos, pausa, log)

    shutil.rmtree(respaldo, ignore_errors=True)
    shutil.rmtree(nueva, ignore_errors=True)
    try:
        nueva.parent.rmdir()  # la carpeta temporal de la descarga, si ya está vacía
    except OSError:
        pass
    log("Actualizador: actualización terminada; la versión nueva está en marcha.")
    return CORRECTO


def _relanzar(lanzar, instalacion: Path, exe: str, argumentos: Sequence[str], log) -> None:
    try:
        lanzar(instalacion, exe, argumentos)
    except OSError as e:
        log(f"Actualizador: no se pudo abrir la app ({e}).")


def _volver(respaldo, instalacion, agregados, carpetas_nuevas, exe, argumentos, lanzar, reintentos, pausa, log) -> int:
    try:
        _restaurar(respaldo, instalacion, agregados, carpetas_nuevas, reintentos, pausa)
    except OSError as e:
        log(f"Actualizador: NO se pudo restaurar ({e}). La copia de seguridad sigue en «{respaldo}».")
        return ERROR_GRAVE
    log("Actualizador: se restaura la versión anterior y se vuelve a abrir.")
    shutil.rmtree(respaldo, ignore_errors=True)
    _relanzar(lanzar, instalacion, exe, argumentos, log)
    return RESTAURADO


# --- Línea de órdenes ----------------------------------------------------------------------------------------------------
def leer_argumentos(argv: Sequence[str]) -> argparse.Namespace:
    """``--pid N --instalacion C --nueva C --exe NOMBRE.exe [--registro R] [-- argumentos de la app]``."""
    argv = list(argv)
    resto: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, resto = argv[:i], argv[i + 1:]

    def exe(valor: str) -> str:
        if not nombre_exe_valido(valor):
            raise argparse.ArgumentTypeError("debe ser un nombre de archivo .exe sin rutas")
        return valor

    p = argparse.ArgumentParser(prog="Actualizador", add_help=False)
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--instalacion", type=Path, required=True)
    p.add_argument("--nueva", type=Path, required=True)
    p.add_argument("--exe", type=exe, required=True)
    p.add_argument("--registro", type=Path, default=None)
    a = p.parse_args(argv)
    a.argumentos = resto
    return a


def main(argv: Sequence[str] | None = None) -> int:
    if sys.stderr is None:  # sin consola (el .exe de Windows sin ventana): argparse escribe sus errores ahí
        sys.stderr = open(os.devnull, "w")
    a = leer_argumentos(sys.argv[1:] if argv is None else argv)
    return actualizar(pid=a.pid, instalacion=a.instalacion, nueva=a.nueva, exe=a.exe, argumentos=a.argumentos, registro=a.registro)


if __name__ == "__main__":
    raise SystemExit(main())
