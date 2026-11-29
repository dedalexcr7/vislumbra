# SPDX-License-Identifier: GPL-3.0-or-later
# -*- mode: python ; coding: utf-8 -*-
"""Receta de PyInstaller: ``dist\\Vislumbra\\`` con dos ejecutables que comparten ``_internal\\`` y, aparte, el ayudante.

- ``Vislumbra.exe``: sin consola (doble clic, «Iniciar con Windows»).
- ``vislumbra-cli.exe``: con consola (``--list``, ``--reset``, ``--perfil``, ``--help``).
- ``dist\\Actualizador.exe``: el ayudante de las actualizaciones, **de un solo archivo** y sin consola (``compilar.py`` lo
  copia a ``dist\\Vislumbra\\``). La app lo copia a ``%TEMP%`` y lo lanza desde allí al actualizarse.

No se lanza a mano: ``python herramientas/compilar.py``. Las rutas salen de ``SPECPATH``, así que
no hay rutas del equipo en el archivo.
"""

import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

RAIZ = Path(SPECPATH).resolve().parent  # noqa: F821 - SPECPATH lo define PyInstaller
sys.path.insert(0, str(RAIZ))
from vislumbra import __version__  # noqa: E402

ICONO = RAIZ / "assets" / "vislumbra.ico"
DATOS = [(str(RAIZ / "assets" / "iconos"), "assets/iconos")]  # único recurso que lee el programa (iconos de la bandeja)
# Nada de pruebas ni de la librería «keyboard» (la fase 3 la quitó): no deben entrar en el ejecutable.
EXCLUIR = ["pytest", "keyboard", "_pytest"]


def _version_info(descripcion: str = "Vislumbra", interno: str = "Vislumbra") -> VSVersionInfo:
    """Propiedades del archivo en el Explorador. Sin copyright hasta que el autor decida el nombre (plan, D6)."""
    numeros = tuple((int(n) for n in __version__.split(".")[:3])) + (0,) * (4 - len(__version__.split(".")[:3]))
    cadenas = [
        ("FileDescription", descripcion),
        ("FileVersion", __version__),
        ("InternalName", interno),
        ("ProductName", "Vislumbra"),
        ("ProductVersion", __version__),
    ]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numeros, prodvers=numeros),
        kids=[
            StringFileInfo([StringTable("0c0a04b0", [StringStruct(k, v) for k, v in cadenas])]),  # español (c0a), Unicode (04b0)
            VarFileInfo([VarStruct("Translation", [0x0C0A, 1200])]),
        ],
    )


def _analisis():
    return Analysis(  # noqa: F821
        [str(RAIZ / "herramientas" / "lanzador.py")],
        pathex=[str(RAIZ)], datas=DATOS, excludes=EXCLUIR, noarchive=False,
    )


def _exe(analisis, nombre: str, consola: bool):
    return EXE(  # noqa: F821
        PYZ(analisis.pure), analisis.scripts, [], exclude_binaries=True, name=nombre,  # noqa: F821
        console=consola, icon=str(ICONO),
        version=_version_info("Vislumbra (línea de órdenes)" if consola else "Vislumbra", "vislumbra-cli" if consola else "Vislumbra"),
    )


a_app, a_cli = _analisis(), _analisis()
MERGE((a_app, "Vislumbra", "Vislumbra"), (a_cli, "vislumbra-cli", "vislumbra-cli"))  # noqa: F821
exe_app, exe_cli = _exe(a_app, "Vislumbra", False), _exe(a_cli, "vislumbra-cli", True)
COLLECT(  # noqa: F821
    exe_app, a_app.binaries, a_app.datas, exe_cli, a_cli.binaries, a_cli.datas, name="Vislumbra",
)

# El ayudante: un solo archivo, sin consola y sin nada de la interfaz (solo biblioteca estándar).
a_act = Analysis(  # noqa: F821
    [str(RAIZ / "herramientas" / "lanzador_actualizador.py")], pathex=[str(RAIZ)], datas=[], noarchive=False,
    excludes=[*EXCLUIR, "tkinter", "_tkinter", "PIL", "pystray", "unittest", "pydoc", "doctest", "test"],
)
EXE(  # noqa: F821
    PYZ(a_act.pure), a_act.scripts, a_act.binaries, a_act.datas, [], name="Actualizador", console=False, icon=str(ICONO),  # noqa: F821
    version=_version_info("Actualizador de Vislumbra: reemplaza los archivos de la app por los de la versión nueva", "Actualizador"),
)
