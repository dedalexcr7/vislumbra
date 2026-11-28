# SPDX-License-Identifier: GPL-3.0-or-later
"""¿Dónde está instalada la app y puede actualizarse sola ahí? (fase 8; ``docs/plan-fase-8.md``)

Solo se actualiza sola la versión ``.exe`` (la carpeta del ejecutable, con ``Actualizador.exe`` al lado), si esa carpeta y su
carpeta madre permiten escribir (el ayudante hace la copia de seguridad junto a ella) y hay espacio en el disco. Nunca se
intenta elevar permisos: si no se puede, se explica y queda el enlace a la página de la release.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

NOMBRE_AYUDANTE = "Actualizador.exe"


def escribible(carpeta: Path) -> bool:
    """¿Se puede crear un archivo en ``carpeta``? Se comprueba de verdad (y se borra enseguida)."""
    try:
        with tempfile.TemporaryFile(dir=carpeta):
            return True
    except OSError:
        return False


def _existente(ruta: Path) -> Path:
    """La carpeta más cercana hacia arriba que existe (para medir el espacio de un disco aunque la carpeta aún no se haya creado)."""
    ruta = Path(ruta)
    while not ruta.exists() and ruta != ruta.parent:
        ruta = ruta.parent
    return ruta


def tamano(carpeta: Path) -> int:
    return sum(p.stat().st_size for p in Path(carpeta).rglob("*") if p.is_file())


@dataclass(frozen=True)
class Instalacion:
    carpeta: Path | None  # carpeta donde está el .exe; ``None`` si no se ejecuta desde un .exe
    exe: str = "Vislumbra.exe"
    temporal: Path = field(default_factory=lambda: Path(tempfile.gettempdir()) / "Vislumbra-actualizacion")

    @property
    def ayudante(self) -> Path | None:
        return None if self.carpeta is None else self.carpeta / NOMBRE_AYUDANTE

    def motivo_no_disponible(self) -> str | None:
        """Por qué no se puede actualizar sola aquí (en español, para mostrarlo), o ``None`` si se puede."""
        if self.carpeta is None:
            return "solo funciona con la versión .exe (no al ejecutarla con Python)"
        if not self.ayudante.is_file():
            return f"falta {NOMBRE_AYUDANTE} en la carpeta de la app"
        if not escribible(self.carpeta):
            return "la carpeta de la app no permite escribir (por ejemplo, «Archivos de programa»)"
        if not escribible(self.carpeta.parent):
            return "no se puede crear una copia de seguridad junto a la carpeta de la app"
        necesario = 3 * tamano(self.carpeta)  # copia de seguridad + versión nueva descomprimida + el zip, con holgura
        for sitio in (self.carpeta, _existente(self.temporal)):
            try:
                if shutil.disk_usage(sitio).free < necesario:
                    return "no hay espacio libre suficiente en el disco"
            except OSError:
                return "no se pudo comprobar el espacio libre en el disco"
        return None


def detectar() -> Instalacion:
    """La instalación en la que se está ejecutando (``carpeta=None`` si no es el ``.exe`` de PyInstaller)."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        return Instalacion(exe.parent, exe.name)
    return Instalacion(None)
