# SPDX-License-Identifier: GPL-3.0-or-later
"""Comprobar si hay una versión nueva en las *releases* de GitHub (fase 7; plan en ``docs/plan-fase-7.md``).

Es el **único** acceso a la red de la app, y solo ocurre cuando el usuario pulsa «Buscar actualizaciones» o,
si marcó la casilla, una vez al abrir. Lo que se envía es una petición ``GET`` HTTPS a la API pública de
GitHub con ``User-Agent: Vislumbra``: **sin versión, sin identificadores, sin configuración ni cookies**.
GitHub ve la dirección IP, como en cualquier descarga.

La respuesta solo se compara y se muestra: no se descarga ni se ejecuta nada. Lo único que se abre es la
página de la release, y solo si su dirección empieza por ``PREFIJO_PAGINA``.
"""

from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

URL_RELEASES = "https://api.github.com/repos/dedalexcr7/vislumbra/releases?per_page=10"
ANFITRION_API = "api.github.com"
PREFIJO_PAGINA = "https://github.com/dedalexcr7/vislumbra/"
PAGINA_RELEASES = PREFIJO_PAGINA + "releases"
USER_AGENT = "Vislumbra"
TIEMPO_MAX = 8.0  # segundos
BYTES_MAX = 512 * 1024
NOTAS_MAX = 4000  # caracteres por versión

AL_DIA, NUEVA = "al_dia", "nueva"


class ErrorActualizacion(Exception):
    """No se pudo comprobar; el mensaje va en español y se puede mostrar tal cual."""


@dataclass(frozen=True)
class Novedad:
    version: str  # «1.1.0»
    fecha: str  # «2026-11-28» (vacía si no se conoce)
    notas: str  # texto plano
    url: str


@dataclass(frozen=True)
class Resultado:
    estado: str  # AL_DIA o NUEVA
    instalada: str
    ultima: str
    url: str  # página de la última versión (siempre dentro de ``PREFIJO_PAGINA``)
    novedades: tuple[Novedad, ...]  # de la más nueva a la más antigua


# --- Lógica pura ---------------------------------------------------------------------------------------
def version_a_tupla(texto: object) -> tuple[int, ...] | None:
    """``"v1.10.0"`` → ``(1, 10, 0)``. ``None`` si no es una versión numérica (``"nightly"``, ``"1.2-beta"``…)."""
    if not isinstance(texto, str):
        return None
    m = re.fullmatch(r"[vV]?(\d+(?:\.\d+){0,3})", texto.strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def _normalizar(v: tuple[int, ...]) -> tuple[int, ...]:
    while len(v) > 1 and v[-1] == 0:
        v = v[:-1]
    return v


def es_mas_nueva(candidata: str, instalada: str) -> bool:
    c, i = version_a_tupla(candidata), version_a_tupla(instalada)
    if c is None or i is None:
        return False
    return _normalizar(c) > _normalizar(i)


def url_segura(url: object) -> bool:
    """Solo se abren páginas del propio repositorio, por HTTPS."""
    if not isinstance(url, str) or not url.startswith(PREFIJO_PAGINA):
        return False
    p = urlparse(url)
    return p.scheme == "https" and p.hostname == "github.com" and not p.username and ".." not in p.path


def notas_a_texto(markdown: object) -> str:
    """Quita lo más visible del Markdown de las notas (títulos, negritas, código, enlaces) y las recorta."""
    if not isinstance(markdown, str):
        return ""
    lineas = []
    for linea in markdown.replace("\r\n", "\n").split("\n"):
        linea = re.sub(r"^\s{0,3}#{1,6}\s*", "", linea)
        linea = re.sub(r"^(\s*)[-*]\s+", r"\1• ", linea)
        linea = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", linea)
        linea = re.sub(r"(\*\*|__)(.+?)\1", r"\2", linea)
        linea = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", linea)
        linea = linea.replace("`", "")
        lineas.append(linea.rstrip())
    texto = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()
    return texto if len(texto) <= NOTAS_MAX else texto[: NOTAS_MAX - 1].rstrip() + "…"


def interpretar(datos: object, instalada: str) -> Resultado:
    """Convierte la respuesta de GitHub (lista de releases) en un ``Resultado``. Lanza ``ErrorActualizacion``."""
    if not isinstance(datos, list):
        raise ErrorActualizacion("La respuesta de GitHub no tiene el formato esperado.")
    validas = []
    for r in datos:
        if not isinstance(r, dict) or r.get("draft") or r.get("prerelease"):
            continue
        t = version_a_tupla(r.get("tag_name"))
        if t is None:
            continue
        url = r.get("html_url")
        fecha = str(r.get("published_at") or "")[:10]
        validas.append((_normalizar(t), Novedad(
            ".".join(map(str, t)), fecha, notas_a_texto(r.get("body")), url if url_segura(url) else PAGINA_RELEASES,
        )))
    if not validas:
        raise ErrorActualizacion("GitHub no devolvió ninguna versión publicada.")
    validas.sort(key=lambda par: par[0], reverse=True)
    novedades = tuple(n for _, n in validas)
    ultima = novedades[0]
    nueva = es_mas_nueva(ultima.version, instalada)
    return Resultado(NUEVA if nueva else AL_DIA, instalada, ultima.version, ultima.url, novedades)


# --- Red ---------------------------------------------------------------------------------------------------
class _SoloMismoAnfitrion(urllib.request.HTTPRedirectHandler):
    """Rechaza una redirección que salga de la API de GitHub o deje HTTPS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlparse(newurl)
        if p.scheme != "https" or p.hostname != ANFITRION_API:
            raise urllib.error.URLError("redirección a otro sitio rechazada")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def abrir_https(url: str, tiempo: float = TIEMPO_MAX, limite: int = BYTES_MAX) -> bytes:
    """``GET`` a la API de GitHub. Lanza ``ErrorActualizacion`` con un mensaje claro si algo falla."""
    p = urlparse(url)
    if p.scheme != "https" or p.hostname != ANFITRION_API:
        raise ErrorActualizacion("Dirección no permitida.")
    peticion = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()), _SoloMismoAnfitrion(),
    )
    try:
        with opener.open(peticion, timeout=tiempo) as r:
            datos = r.read(limite + 1)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ErrorActualizacion("GitHub limita las consultas desde tu conexión. Prueba de nuevo más tarde.") from e
        raise ErrorActualizacion(f"GitHub respondió con un error ({e.code}).") from e
    except (urllib.error.URLError, OSError, ValueError) as e:  # sin conexión, tiempo agotado, certificado, etc.
        raise ErrorActualizacion("No se pudo conectar con GitHub (¿sin conexión?).") from e
    if len(datos) > limite:
        raise ErrorActualizacion("La respuesta de GitHub es demasiado grande.")
    return datos


def comprobar(instalada: str, abrir: Callable[[str], bytes] = abrir_https) -> Resultado:
    """Pregunta a GitHub y compara. Siempre vuelve con un ``Resultado`` o lanza ``ErrorActualizacion``."""
    crudo = abrir(URL_RELEASES)
    try:
        datos = json.loads(crudo.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ErrorActualizacion("La respuesta de GitHub no es válida.") from e
    return interpretar(datos, instalada)


def abrir_pagina(url: str, abrir: Callable[[str], object] = webbrowser.open) -> bool:
    """Abre la página de una release en el navegador. ``False`` (y no abre nada) si no es del repositorio."""
    if not url_segura(url):
        return False
    try:
        abrir(url)
    except Exception:  # noqa: BLE001 - sin navegador no pasa nada grave
        return False
    return True
