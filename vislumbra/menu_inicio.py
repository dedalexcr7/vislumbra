# SPDX-License-Identifier: GPL-3.0-or-later
"""Acceso directo en el menú Inicio: para abrir Vislumbra con la tecla Windows (escribiendo su nombre).

No toca el registro de Windows ni ningún ajuste del sistema: solo crea o borra ``Vislumbra.lnk`` en
``%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs``. Se puede ver y borrar a mano. Windows no permite que un programa se
**fije** solo al panel de Inicio: desde esta carpeta el usuario lo hace con «Anclar a Inicio» (clic derecho). El acceso
directo contiene rutas del equipo y vive fuera del repositorio.

Todas las funciones aceptan la carpeta como parámetro: las pruebas usan una temporal y nunca la real.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .arranque import ErrorArranque, _powershell

NOMBRE_ACCESO = "Vislumbra.lnk"
ICONO = Path(__file__).resolve().parents[1] / "assets" / "vislumbra.ico"

# Los valores van por variables de entorno, no dentro del texto del script: evita problemas de comillas.
_CREAR = (
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:VIS_LNK); "
    "$s.TargetPath = $env:VIS_EXE; $s.Arguments = $env:VIS_ARGS; $s.WorkingDirectory = $env:VIS_DIR; "
    "$s.IconLocation = $env:VIS_ICON; $s.Description = 'Vislumbra: corrección de color de pantalla'; $s.Save()"
)


def carpeta_programas() -> Path:
    base = os.environ.get("APPDATA")
    raiz = Path(base) if base else Path.home() / "AppData" / "Roaming"
    return raiz / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def ruta_acceso(carpeta: Path | None = None) -> Path:
    return (Path(carpeta) if carpeta is not None else carpeta_programas()) / NOMBRE_ACCESO


def esta_activado(carpeta: Path | None = None) -> bool:
    return ruta_acceso(carpeta).is_file()


def destino_por_defecto() -> tuple[str, str, str, str]:
    """(programa, argumentos, carpeta de trabajo, icono) con los que se abre esta misma instalación, **con el panel visible**.

    Empaquetada como ``.exe``: el propio ejecutable (lleva el icono dentro). Desde Python: ``pythonw.exe`` del mismo entorno
    (sin consola) con ``-m vislumbra``. Si Vislumbra ya está abierta, abrirla otra vez solo trae su panel al frente.
    """
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        return str(exe), "", str(exe.parent), f"{exe},0"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    programa = pythonw if pythonw.exists() else Path(sys.executable)
    proyecto = Path(__file__).resolve().parents[1]
    return str(programa), "-m vislumbra", str(proyecto), f"{ICONO},0"


def activar(carpeta: Path | None = None, destino: tuple[str, str, str, str] | None = None) -> Path:
    """Crea el acceso directo (la carpeta se crea si no existe) y devuelve su ruta."""
    acceso = ruta_acceso(carpeta)
    programa, argumentos, trabajo, icono = destino or destino_por_defecto()
    try:
        acceso.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ErrorArranque(f"no se pudo crear la carpeta del menú Inicio: {e}") from e
    _powershell(_CREAR, VIS_LNK=str(acceso), VIS_EXE=programa, VIS_ARGS=argumentos, VIS_DIR=trabajo, VIS_ICON=icono)
    if not acceso.is_file():
        raise ErrorArranque("el acceso directo no se creó.")
    return acceso


def desactivar(carpeta: Path | None = None) -> None:
    """Borra el acceso directo. Si no existe, no hace nada."""
    try:
        ruta_acceso(carpeta).unlink(missing_ok=True)
    except OSError as e:
        raise ErrorArranque(f"no se pudo borrar el acceso directo: {e}") from e
