# SPDX-License-Identifier: GPL-3.0-or-later
"""Copias de seguridad de ``config.json`` (etapa 1, idea 3; ``docs/plan-etapas-ideas.md``).

Antes de sobrescribir la configuración se guarda una copia del archivo anterior en la subcarpeta ``copias`` (junto al archivo).
Se conservan las últimas ``MAX_COPIAS``. Como ``persistir`` se llama a cada cambio, solo se copia si el contenido cambió y si la
última copia tiene más de ``INTERVALO`` segundos: así la primera vez que se guarda en cada sesión hay copia y las cinco no se
gastan en una ráfaga de cambios.

Nada de aquí puede impedir un guardado ni un arranque: todo fallo de disco se ignora. No toca la pantalla.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

CARPETA = "copias"
MAX_COPIAS = 5
INTERVALO = 1800.0  # segundos entre dos copias (media hora)
_PREFIJO = "config-"


def carpeta_copias(ruta: Path) -> Path:
    return Path(ruta).parent / CARPETA


def listar(ruta: Path) -> list[Path]:
    """Las copias existentes, de la más reciente a la más antigua (el nombre lleva la fecha)."""
    try:
        return sorted(
            (p for p in carpeta_copias(ruta).glob(f"{_PREFIJO}*.json") if p.is_file()),
            key=lambda p: p.name,
            reverse=True,
        )
    except OSError:
        return []


def _es_json_de_objeto(datos: bytes) -> bool:
    try:
        return isinstance(json.loads(datos.decode("utf-8")), dict)
    except (ValueError, UnicodeDecodeError):
        return False


def copiar_antes_de_guardar(ruta: Path, ahora: float | None = None) -> Path | None:
    """Copia el ``config.json`` actual si procede. Devuelve la copia creada o ``None`` (nada que copiar o no hacía falta)."""
    ruta = Path(ruta)
    ahora = time.time() if ahora is None else ahora
    try:
        if not ruta.is_file():
            return None
        actual = ruta.read_bytes()
        if not _es_json_de_objeto(actual):  # un archivo ya dañado no debe desplazar las copias buenas
            return None
        previas = listar(ruta)
        if previas:
            ultima = previas[0]
            if ultima.read_bytes() == actual:
                return None
            if ahora - ultima.stat().st_mtime < INTERVALO:
                return None
        carpeta = carpeta_copias(ruta)
        carpeta.mkdir(parents=True, exist_ok=True)
        base = f"{_PREFIJO}{time.strftime('%Y%m%d-%H%M%S', time.localtime(ahora))}"
        destino, n = carpeta / f"{base}.json", 1
        while destino.exists():
            n += 1
            destino = carpeta / f"{base}-{n}.json"
        temporal = destino.with_suffix(".tmp")
        try:
            temporal.write_bytes(actual)
            os.replace(temporal, destino)
        except BaseException:
            try:
                temporal.unlink()
            except OSError:
                pass
            raise
        os.utime(destino, (ahora, ahora))  # la fecha de la copia es la del momento, para medir el intervalo
        _podar(ruta)
        return destino
    except OSError:
        return None


def _podar(ruta: Path) -> None:
    for vieja in listar(ruta)[MAX_COPIAS:]:
        try:
            vieja.unlink()
        except OSError:
            pass
