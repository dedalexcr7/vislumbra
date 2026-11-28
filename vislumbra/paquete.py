# SPDX-License-Identifier: GPL-3.0-or-later
"""Descargar, comprobar y descomprimir el paquete de una versión nueva (fase 8; plan en ``docs/plan-fase-8.md``).

Nada de lo descargado se ejecuta aquí: este módulo solo deja una carpeta con la versión nueva ya verificada, lista
para que el ayudante la copie encima de la instalación. Si **cualquier** comprobación falla, se lanza
``ErrorPaquete`` con un mensaje en español y no queda nada a medias.

Comprobaciones, por orden:

1. Antes de pedir nada: tamaño anunciado dentro del límite y nombre de archivo sencillo.
2. Descarga: solo HTTPS a los sitios de GitHub (y sus redirecciones, solo a esos sitios); el tamaño recibido debe
   ser exactamente el anunciado y el **SHA-256** debe coincidir con el que GitHub da para el archivo.
3. Zip: rutas solo relativas dentro de ``Vislumbra/`` (sin ``..``, rutas absolutas, unidades, ``\\``, nombres
   reservados de Windows, enlaces ni cifrado), tamaño descomprimido acotado, CRC correcto, sin nombres repetidos y con
   ``Vislumbra.exe``, ``vislumbra-cli.exe``, ``Actualizador.exe`` (que empiecen por «MZ») y ``_internal/``.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import ssl
import urllib.error
import urllib.request
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from .actualizaciones import DESCARGA_MAX, USER_AGENT, Paquete

DESCOMPRIMIDO_MAX = 400 * 1024 * 1024
TIEMPO_INACTIVIDAD = 30.0  # segundos sin recibir nada
TROZO = 64 * 1024
CARPETA_RAIZ = "Vislumbra"
EJECUTABLES = ("Vislumbra.exe", "vislumbra-cli.exe", "Actualizador.exe")  # el ayudante debe viajar siempre: sin él, la siguiente actualización sería a mano
ANFITRIONES = frozenset({"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"})
RESERVADOS = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))})


class ErrorPaquete(Exception):
    """El paquete no es seguro o no se pudo descargar; el mensaje va en español y se puede mostrar tal cual."""


class Cancelado(Exception):
    """El usuario canceló la descarga."""


# --- Red ------------------------------------------------------------------------------------------------------
def anfitrion_permitido(url: object) -> bool:
    if not isinstance(url, str):
        return False
    p = urlparse(url)
    return p.scheme == "https" and p.hostname in ANFITRIONES and not p.username and not p.password


class _SoloGithub(urllib.request.HTTPRedirectHandler):
    """Solo se siguen redirecciones a los sitios de GitHub por HTTPS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not anfitrion_permitido(newurl):
            raise urllib.error.URLError("redirección a otro sitio rechazada")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def abrir_descarga(url: str, tiempo: float = TIEMPO_INACTIVIDAD):
    """Abre la descarga (una respuesta con ``read`` y ``headers``). Lanza ``ErrorPaquete`` si la dirección no es de GitHub."""
    if not anfitrion_permitido(url):
        raise ErrorPaquete("Dirección de descarga no permitida.")
    peticion = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()), _SoloGithub())
    return opener.open(peticion, timeout=tiempo)


def descargar(
    p: Paquete, carpeta: Path, progreso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], bool] = lambda: False, abrir: Callable = abrir_descarga,
) -> Path:
    """Descarga ``p`` a ``carpeta`` y lo verifica (tamaño y SHA-256). Devuelve la ruta del zip.

    Si algo falla o se cancela, no queda ningún archivo (ni el parcial) y se lanza ``ErrorPaquete`` o ``Cancelado``.
    """
    if not 0 < p.tamano <= DESCARGA_MAX:
        raise ErrorPaquete("El archivo de la actualización es demasiado grande.")
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.zip", p.nombre):
        raise ErrorPaquete("El nombre del archivo de la actualización no es válido.")
    carpeta = Path(carpeta)
    final, parte = carpeta / p.nombre, carpeta / (p.nombre + ".parte")
    huella, hecho = hashlib.sha256(), 0
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        try:
            with abrir(p.url) as respuesta:
                longitud = respuesta.headers.get("Content-Length")
                if longitud is not None and longitud.isdigit() and int(longitud) != p.tamano:
                    raise ErrorPaquete("El tamaño del archivo no coincide con el anunciado por GitHub.")
                with open(parte, "wb") as f:
                    while True:
                        if cancelado():
                            raise Cancelado()
                        trozo = respuesta.read(TROZO)
                        if not trozo:
                            break
                        hecho += len(trozo)
                        if hecho > p.tamano:
                            raise ErrorPaquete("El archivo es más grande de lo anunciado: se corta (tamaño excedido).")
                        huella.update(trozo)
                        f.write(trozo)
                        if progreso is not None:
                            progreso(hecho, p.tamano)
        except urllib.error.HTTPError as e:
            raise ErrorPaquete(f"No se pudo descargar la actualización (GitHub respondió con un error {e.code}).") from e
        except (urllib.error.URLError, OSError, ValueError) as e:  # sin conexión, tiempo agotado, corte, disco lleno…
            raise ErrorPaquete("No se pudo descargar la actualización (¿sin conexión o sin espacio en disco?).") from e
        if hecho != p.tamano:
            raise ErrorPaquete("La descarga quedó incompleta (tamaño menor que el anunciado).")
        if huella.hexdigest() != p.sha256:
            raise ErrorPaquete("La huella SHA-256 del archivo no coincide con la que publica GitHub: se descarta.")
        os.replace(parte, final)
        return final
    except BaseException:
        parte.unlink(missing_ok=True)
        raise


# --- Zip --------------------------------------------------------------------------------------------------------
def _ruta_segura(nombre: str) -> PurePosixPath:
    if not nombre or "\x00" in nombre or "\\" in nombre or ":" in nombre or nombre.startswith("/"):
        raise ErrorPaquete(f"El zip contiene una ruta no permitida: {nombre[:60]!r}.")
    ruta = PurePosixPath(nombre)
    if not ruta.parts or ruta.parts[0] != CARPETA_RAIZ or any(p in ("", ".", "..") for p in ruta.parts):
        raise ErrorPaquete(f"El zip contiene una ruta fuera de «{CARPETA_RAIZ}/»: {nombre[:60]!r}.")
    for parte in ruta.parts:
        if parte.endswith((".", " ")) or parte.split(".")[0].lower() in RESERVADOS:
            raise ErrorPaquete(f"El zip contiene un nombre no permitido en Windows: {nombre[:60]!r}.")
    return ruta


def verificar_zip(ruta: Path) -> list[zipfile.ZipInfo]:
    """Comprueba el zip sin extraer nada. Devuelve los archivos (sin carpetas). Lanza ``ErrorPaquete``."""
    try:
        with zipfile.ZipFile(ruta) as z:
            archivos, vistos, total = [], set(), 0
            for info in z.infolist():
                ruta_i = _ruta_segura(info.filename.rstrip("/") if info.is_dir() else info.filename)
                if info.flag_bits & 0x1:
                    raise ErrorPaquete("El zip está cifrado.")
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ErrorPaquete("El zip contiene un enlace simbólico.")
                clave = str(ruta_i).lower()
                if clave in vistos:
                    raise ErrorPaquete(f"El zip tiene un nombre repetido: {info.filename[:60]!r}.")
                vistos.add(clave)
                if info.is_dir():
                    continue
                total += info.file_size
                if total > DESCOMPRIMIDO_MAX:
                    raise ErrorPaquete("El tamaño descomprimido del zip es excesivo.")
                archivos.append(info)
            nombres = {i.filename for i in archivos}
            for exe in EJECUTABLES:
                if f"{CARPETA_RAIZ}/{exe}" not in nombres:
                    raise ErrorPaquete(f"Al zip le falta {exe}.")
            if not any(n.startswith(f"{CARPETA_RAIZ}/_internal/") for n in nombres):
                raise ErrorPaquete("Al zip le falta la carpeta _internal.")
            for exe in EJECUTABLES:
                with z.open(f"{CARPETA_RAIZ}/{exe}") as f:
                    if f.read(2) != b"MZ":
                        raise ErrorPaquete(f"{exe} del zip no es un ejecutable de Windows.")
            malo = z.testzip()  # lee todo y comprueba los CRC
            if malo is not None:
                raise ErrorPaquete(f"El zip está dañado ({malo[:60]}).")
            return archivos
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, NotImplementedError) as e:
        raise ErrorPaquete("El archivo descargado no es un zip válido o está dañado.") from e


def extraer(ruta_zip: Path, destino: Path) -> Path:
    """Verifica y extrae el zip en ``destino/Vislumbra`` (se limpia antes). Devuelve esa carpeta."""
    archivos = verificar_zip(Path(ruta_zip))
    destino = Path(destino)
    raiz = destino / CARPETA_RAIZ
    if raiz.exists():
        shutil.rmtree(raiz)
    base = destino.resolve()
    escrito = 0
    try:
        with zipfile.ZipFile(ruta_zip) as z:
            for info in archivos:
                objetivo = (destino / Path(*PurePosixPath(info.filename).parts)).resolve()
                if base not in objetivo.parents:  # defensa extra: nunca se escribe fuera
                    raise ErrorPaquete("El zip intenta escribir fuera de su carpeta.")
                objetivo.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as origen, open(objetivo, "wb") as salida:
                    while trozo := origen.read(TROZO):
                        escrito += len(trozo)
                        if escrito > DESCOMPRIMIDO_MAX or escrito > info.file_size + DESCOMPRIMIDO_MAX:
                            raise ErrorPaquete("El tamaño descomprimido del zip es excesivo.")
                        salida.write(trozo)
    except BaseException as e:
        shutil.rmtree(raiz, ignore_errors=True)
        if not any(destino.iterdir()) if destino.exists() else False:
            destino.rmdir()
        if isinstance(e, (OSError, zipfile.BadZipFile, zlib.error)):
            raise ErrorPaquete("No se pudo descomprimir la actualización (¿sin espacio en disco?).") from e
        raise
    return raiz
