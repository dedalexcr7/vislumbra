# SPDX-License-Identifier: GPL-3.0-or-later
"""Marcador de «sesión viva» (etapa 1, idea 2; ``docs/plan-etapas-ideas.md``).

Mientras Vislumbra tiene una rampa aplicada deja en ``%APPDATA%\\Vislumbra\\sesion.json`` qué rampa puso en cada monitor y, si el
monitor ya traía una rampa que no era la neutra, cuál era. Al cerrar bien (cuando la pantalla ya está restaurada) lo borra. Si al
abrir existe, la sesión anterior murió sin restaurar (cuelgue, corte de luz, cierre a la fuerza): sin esto, la rampa que quedó
puesta se tomaría como «la original» y se «restauraría» al salir.

Lo que no se pudo resolver al abrir (monitor ausente o apagado, o que no dejó leer o escribir su rampa) queda **pendiente**: se
conserva en el marcador hasta que se le devuelva su rampa o se vea que ya no tiene la que puso Vislumbra.

Como la app solo se abre si consigue la instancia única, un marcador al arrancar nunca es de una app que siga viva.

Privacidad: no guarda identificadores de monitor, solo su huella (SHA-256 recortado). Vive junto a ``config.json``, fuera del
repositorio. No toca la pantalla.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from . import color
from .color import Rampa

NOMBRE_ARCHIVO = "sesion.json"
VERSION = 1


def huella(clave_monitor: str) -> str:
    """Identificador del monitor para el marcador, sin guardar su clave real."""
    return hashlib.sha256(clave_monitor.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Anotacion:
    aplicada: Rampa  # lo último que Vislumbra puso en ese monitor
    original: Rampa | None  # la rampa que traía si no era la neutra; ``None`` si era la neutra


def _rampa_valida(r) -> bool:
    return (
        isinstance(r, list) and len(r) == color.LONGITUD_RAMPA
        and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 65535 for v in r)
    )


class SesionViva:
    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)
        self._ultimo: str | None = None  # lo último escrito, para no reescribir lo mismo en cada vigilancia
        self.pendientes: dict[str, Anotacion] = {}  # huella -> anotación sin resolver: sobrevive a ``registrar`` y al cierre

    # -- lectura -----------------------------------------------------------------------------------------------------------
    def leer(self) -> dict[str, Anotacion]:
        """Lo que dejó una sesión que no cerró bien: ``{huella: Anotacion}``. Vacío si no hay marcador o no se puede leer."""
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
            if datos.get("version") != VERSION or not isinstance(datos.get("monitores"), dict):
                return {}
            resultado = {}
            for h, d in datos["monitores"].items():
                original = d.get("original")
                if _rampa_valida(d.get("aplicada")) and (original is None or _rampa_valida(original)):
                    resultado[str(h)] = Anotacion(list(d["aplicada"]), None if original is None else list(original))
            return resultado
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):
            return {}

    def existe(self) -> bool:
        return self.ruta.exists()

    # -- escritura ---------------------------------------------------------------------------------------------------------
    def registrar(self, aplicadas: dict[str, Rampa], originales: dict[str, Rampa] | None = None) -> None:
        """Anota lo aplicado (``{clave de monitor: rampa}``); la neutra no cuenta. Sin nada aplicado, borra el marcador.

        ``originales``: las rampas no neutras que traían los monitores al abrir la app. Puede lanzar ``OSError``.
        """
        neutra = color.rampa_identidad()
        originales = originales or {}
        monitores = {h: {"aplicada": n.aplicada, "original": n.original} for h, n in self.pendientes.items()}
        monitores.update({  # lo que se aplica ahora manda sobre lo pendiente del mismo monitor
            huella(clave): {"aplicada": list(r), "original": list(originales[clave]) if clave in originales else None}
            for clave, r in aplicadas.items() if r is not None and r != neutra
        })
        if not monitores:
            self.borrar()
            return
        texto = json.dumps({"version": VERSION, "monitores": monitores}, separators=(",", ":"))
        if texto == self._ultimo and self.ruta.exists():
            return
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.ruta.with_suffix(".tmp")
        try:
            temporal.write_text(texto, encoding="utf-8")
            os.replace(temporal, self.ruta)
        except BaseException:
            try:
                temporal.unlink()
            except OSError:
                pass
            raise
        self._ultimo = texto

    def conservar(self, pendientes: dict[str, Anotacion]) -> None:
        """Deja en el marcador solo estas anotaciones (sin ninguna, lo borra). Un fallo de disco no estorba."""
        self.pendientes = dict(pendientes)
        try:
            self.registrar({})
        except OSError:
            pass

    def borrar(self) -> None:
        """Borra el archivo (``pendientes`` no se olvida: para eso está ``conservar``)."""
        self._ultimo = None
        try:
            self.ruta.unlink(missing_ok=True)
        except OSError:
            pass
