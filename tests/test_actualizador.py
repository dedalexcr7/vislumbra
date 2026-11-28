# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.actualizador`` (el ayudante que reemplaza los archivos). Todo en carpetas temporales: no tocan la
instalación real, el ``%APPDATA%`` real ni la pantalla. El lanzamiento de la app se sustituye por un doble."""

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from vislumbra import actualizador as ac


# --- ayudantes ---------------------------------------------------------------------------------------------------------------
def escribe(base: Path, archivos: dict[str, bytes]) -> Path:
    for nombre, datos in archivos.items():
        ruta = base / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(datos)
    return base


ANTIGUA = {
    "Vislumbra.exe": b"MZ-viejo", "vislumbra-cli.exe": b"MZ-cli-viejo", "_internal/base.bin": b"base-vieja",
    "_internal/solo-viejo.bin": b"solo-en-la-vieja", "LEEME.txt": b"leeme viejo",
}
NUEVA = {
    "Vislumbra.exe": b"MZ-nuevo", "vislumbra-cli.exe": b"MZ-cli-nuevo", "_internal/base.bin": b"base-nueva",
    "_internal/modulo-nuevo.bin": b"solo-en-la-nueva", "_internal/subcarpeta/mas.bin": b"mas", "LEEME.txt": b"leeme nuevo",
}


class Proceso:
    """Lo que devuelve el lanzamiento (doble de ``subprocess.Popen``)."""

    def __init__(self, vive_hasta=None):
        self.vive_hasta, self.t0 = vive_hasta, time.monotonic()

    def poll(self):
        if self.vive_hasta is None:
            return None
        return 1 if time.monotonic() - self.t0 >= self.vive_hasta else None


class Entorno:
    def __init__(self, tmp_path, nueva_muere=False):
        self.raiz = tmp_path / "Descargas con ñ y espacios"
        self.instalacion = escribe(self.raiz / "Vislumbra", ANTIGUA)
        self.nueva = escribe(tmp_path / "temp" / "Vislumbra", NUEVA)
        self.appdata = escribe(tmp_path / "appdata" / "Vislumbra", {"config.json": b'{"perfiles": ["mios"]}', "vislumbra.log": b"log"})
        self.registro = self.appdata / "vislumbra.log"
        self.lanzados: list[tuple] = []
        self.nueva_muere = nueva_muere

    def lanzar(self, instalacion, exe, argumentos):
        contenido = (Path(instalacion) / exe).read_bytes()
        self.lanzados.append((Path(instalacion), exe, list(argumentos), contenido))
        return Proceso(vive_hasta=0.0 if (self.nueva_muere and contenido == NUEVA["Vislumbra.exe"]) else None)

    def ejecutar(self, **kw):
        opciones = dict(
            pid=0, instalacion=self.instalacion, nueva=self.nueva, exe="Vislumbra.exe", argumentos=["--oculto"], registro=self.registro,
            lanzar=self.lanzar, esperar_fin=lambda pid, s: True, segundos_vivo=0.05, pausa=lambda s: None,
        )
        opciones.update(kw)
        return ac.actualizar(**opciones)

    def contenido(self, base=None):
        base = base or self.instalacion
        return {p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()}


@pytest.fixture
def e(tmp_path):
    return Entorno(tmp_path)


# --- una actualización que sale bien -------------------------------------------------------------------------------------------
def test_una_actualizacion_correcta_reemplaza_lo_viejo_y_anade_lo_nuevo(e):
    assert e.ejecutar() == ac.CORRECTO
    actual = e.contenido()
    assert actual["Vislumbra.exe"] == NUEVA["Vislumbra.exe"] and actual["_internal/base.bin"] == b"base-nueva"
    assert actual["_internal/modulo-nuevo.bin"] == b"solo-en-la-nueva" and actual["_internal/subcarpeta/mas.bin"] == b"mas"
    assert actual["LEEME.txt"] == b"leeme nuevo"


def test_no_se_borra_nada_que_no_venga_en_el_paquete(e):
    escribe(e.instalacion, {"mis-notas.txt": b"del usuario", "_internal/mio.bin": b"mio"})
    e.ejecutar()
    actual = e.contenido()
    assert actual["mis-notas.txt"] == b"del usuario" and actual["_internal/mio.bin"] == b"mio"
    assert actual["_internal/solo-viejo.bin"] == b"solo-en-la-vieja"  # tampoco lo que ya no trae la versión nueva


def test_los_perfiles_y_ajustes_del_usuario_no_se_tocan(e):
    antes = e.contenido(e.appdata)
    e.ejecutar()
    assert e.contenido(e.appdata).keys() == antes.keys() and e.appdata.joinpath("config.json").read_bytes() == b'{"perfiles": ["mios"]}'


def test_se_relanza_la_app_nueva_con_sus_argumentos_y_se_limpia(e):
    assert e.ejecutar() == ac.CORRECTO
    assert len(e.lanzados) == 1
    carpeta, exe, argumentos, contenido = e.lanzados[0]
    assert carpeta == e.instalacion and exe == "Vislumbra.exe" and argumentos == ["--oculto"] and contenido == NUEVA["Vislumbra.exe"]
    assert not (e.raiz / "Vislumbra.anterior").exists()  # la copia de seguridad se borra cuando la nueva arranca bien
    assert not e.nueva.exists()  # y también la carpeta de la versión nueva ya descomprimida


def test_se_anota_cada_paso_en_el_registro(e):
    e.ejecutar()
    texto = e.registro.read_text(encoding="utf-8")
    assert texto.startswith("log")  # se añade al final, no se pisa lo que había
    for frase in ("Actualizador:", "copia de seguridad", "Archivos reemplazados", "actualización terminada"):
        assert frase in texto


# --- cuando la versión nueva no arranca: se vuelve a la anterior ------------------------------------------------------------------
def test_si_la_nueva_no_arranca_se_restaura_la_anterior_tal_cual(tmp_path):
    e = Entorno(tmp_path, nueva_muere=True)
    assert e.ejecutar(segundos_vivo=0.3) == ac.RESTAURADO
    assert e.contenido() == ANTIGUA  # exactamente lo de antes: lo cambiado vuelve y lo añadido se va (también las subcarpetas)
    assert not (e.instalacion / "_internal" / "subcarpeta").exists()
    assert e.lanzados[-1][3] == ANTIGUA["Vislumbra.exe"] and len(e.lanzados) == 2  # se intentó la nueva y se relanzó la vieja
    assert "restaura" in e.registro.read_text(encoding="utf-8").lower()
    assert not (e.raiz / "Vislumbra.anterior").exists()


def test_si_falla_la_copia_de_los_archivos_nuevos_se_restaura_la_anterior(e, monkeypatch):
    original = ac._copiar_archivo
    n = []

    def falla_en_el_ultimo(origen, destino, **kw):
        n.append(1)
        if Path(origen).name == "vislumbra-cli.exe" and Path(origen).parent == e.nueva:  # el último que se copia: ya hay casi todo cambiado
            raise PermissionError("bloqueado por otro programa")
        return original(origen, destino, **kw)

    monkeypatch.setattr(ac, "_copiar_archivo", falla_en_el_ultimo)
    assert e.ejecutar(reintentos=2) == ac.RESTAURADO
    assert e.contenido() == ANTIGUA  # lo ya cambiado vuelve y lo ya añadido se va
    assert e.lanzados[-1][3] == ANTIGUA["Vislumbra.exe"]


def test_un_archivo_bloqueado_un_momento_se_reintenta(e, monkeypatch):
    original = ac._copiar_archivo
    fallos = {"n": 0}

    def bloqueado_dos_veces(origen, destino, **kw):
        if Path(origen).name == "Vislumbra.exe" and Path(origen).parent == e.nueva and fallos["n"] < 2:
            fallos["n"] += 1
            raise PermissionError("el antivirus lo está analizando")
        return original(origen, destino, **kw)

    monkeypatch.setattr(ac, "_copiar_archivo", bloqueado_dos_veces)
    assert e.ejecutar(reintentos=5) == ac.CORRECTO and fallos["n"] == 2
    assert e.contenido()["Vislumbra.exe"] == NUEVA["Vislumbra.exe"]


# --- cuando no se llega ni a tocar nada ---------------------------------------------------------------------------------------------
def test_si_la_app_no_termina_a_tiempo_no_se_toca_nada(e):
    assert e.ejecutar(esperar_fin=lambda pid, s: False) == ac.SIN_CAMBIOS
    assert e.contenido() == ANTIGUA and e.lanzados == [] and e.nueva.exists()
    assert not (e.raiz / "Vislumbra.anterior").exists()


def test_si_no_se_puede_hacer_la_copia_de_seguridad_no_se_toca_nada_y_se_relanza_la_vieja(e, monkeypatch):
    def sin_espacio(origen, destino, **kw):
        raise OSError(28, "No queda espacio en el dispositivo")

    monkeypatch.setattr(ac, "_copiar_archivo", sin_espacio)
    assert e.ejecutar(reintentos=1) == ac.SIN_CAMBIOS
    assert e.contenido() == ANTIGUA
    assert [x[3] for x in e.lanzados] == [ANTIGUA["Vislumbra.exe"]]
    assert not (e.raiz / "Vislumbra.anterior").exists()  # no deja una copia a medias


@pytest.mark.parametrize("estropear", ["sin_instalacion", "instalacion_sin_exe", "sin_nueva", "nueva_sin_exe", "misma_carpeta"])
def test_rutas_que_no_valen_no_hacen_nada(e, estropear):
    kw = {}
    if estropear == "sin_instalacion":
        kw["instalacion"] = e.raiz / "no-existe"
    elif estropear == "instalacion_sin_exe":
        (e.instalacion / "Vislumbra.exe").unlink()
    elif estropear == "sin_nueva":
        kw["nueva"] = e.raiz / "no-existe"
    elif estropear == "nueva_sin_exe":
        (e.nueva / "Vislumbra.exe").unlink()
    elif estropear == "misma_carpeta":
        kw["nueva"] = e.instalacion
    antes = e.contenido()
    assert e.ejecutar(**kw) == ac.SIN_CAMBIOS
    assert e.contenido() == antes and e.lanzados == []


def test_una_copia_de_seguridad_vieja_de_un_intento_anterior_se_sustituye(e):
    escribe(e.raiz / "Vislumbra.anterior", {"resto.txt": b"de otra vez"})
    assert e.ejecutar() == ac.CORRECTO
    assert not (e.raiz / "Vislumbra.anterior").exists()


# --- esperar a que termine la app (con un proceso de verdad) -----------------------------------------------------------------------------
def test_esperar_fin_espera_a_un_proceso_de_verdad():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.0)"])
    try:
        t = time.monotonic()
        assert ac.esperar_fin(p.pid, 10) is True
        assert 0.3 < time.monotonic() - t < 8
    finally:
        p.kill()


def test_esperar_fin_con_un_proceso_que_no_acaba_da_false():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert ac.esperar_fin(p.pid, 0.5) is False
    finally:
        p.kill()
        p.wait()


def test_esperar_fin_con_un_proceso_que_ya_no_existe_da_true():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert ac.esperar_fin(p.pid, 2) is True
    assert ac.esperar_fin(0, 2) is True  # sin pid no hay nada que esperar


# --- línea de órdenes ---------------------------------------------------------------------------------------------------------------------
def test_la_linea_de_ordenes_se_lee_bien(tmp_path):
    a = ac.leer_argumentos([
        "--pid", "123", "--instalacion", str(tmp_path / "a b"), "--nueva", str(tmp_path / "n"), "--exe", "Vislumbra.exe",
        "--registro", str(tmp_path / "l.log"), "--", "--oculto",
    ])
    assert a.pid == 123 and a.instalacion == tmp_path / "a b" and a.nueva == tmp_path / "n" and a.exe == "Vislumbra.exe"
    assert a.argumentos == ["--oculto"] and a.registro == tmp_path / "l.log"
    b = ac.leer_argumentos(["--pid", "1", "--instalacion", "x", "--nueva", "y", "--exe", "Vislumbra.exe"])
    assert b.argumentos == [] and b.registro is None


@pytest.mark.parametrize("malo", [["--pid", "abc", "--instalacion", "x", "--nueva", "y", "--exe", "v.exe"], ["--pid", "1"], [],
                                  ["--pid", "1", "--instalacion", "x", "--nueva", "y", "--exe", "../mal.exe"],
                                  ["--pid", "1", "--instalacion", "x", "--nueva", "y", "--exe", "C:/mal.exe"]])
def test_argumentos_invalidos_dan_error_sin_hacer_nada(malo):
    with pytest.raises(SystemExit):
        ac.leer_argumentos(malo)


def test_el_nombre_del_ejecutable_solo_puede_ser_un_nombre_de_archivo():
    for bueno in ("Vislumbra.exe", "vislumbra-cli.exe"):
        assert ac.nombre_exe_valido(bueno)
    for malo in ("../x.exe", "a/b.exe", "a\\b.exe", "C:x.exe", "", "x.bat", "Vislumbra"):
        assert not ac.nombre_exe_valido(malo)
