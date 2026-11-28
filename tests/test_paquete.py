# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.paquete`` y de los datos del archivo en ``actualizaciones``. **Ninguna toca la red**: la
descarga se sustituye por una respuesta falsa y los zip se construyen en memoria dentro de ``tmp_path``."""

import hashlib
import io
import urllib.error
import zipfile
from pathlib import Path

import pytest

from vislumbra import actualizaciones as ac
from vislumbra import paquete as pq


# --- ayudantes ---------------------------------------------------------------------------------------------------------
def zip_bytes(archivos: dict[str, bytes], extra=None) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in archivos.items():
            z.writestr(nombre, datos)
        if extra:
            extra(z)
    return b.getvalue()


ALEATORIO = __import__("random").Random(1).randbytes(60_000)  # no se comprime: el zip pesa lo mismo y hay varios trozos
BUENO = {
    "Vislumbra/Vislumbra.exe": b"MZ" + b"\x00" * 100,
    "Vislumbra/vislumbra-cli.exe": b"MZ" + b"\x00" * 100,
    "Vislumbra/Actualizador.exe": b"MZ" + b"\x00" * 100,
    "Vislumbra/_internal/base.bin": b"datos",
    "Vislumbra/_internal/sub/otro.bin": b"mas datos",
    "Vislumbra/LEEME.txt": b"hola",
}


def guarda(tmp_path, datos: bytes, nombre="v.zip") -> Path:
    ruta = tmp_path / nombre
    ruta.write_bytes(datos)
    return ruta


# --- verificar_zip ------------------------------------------------------------------------------------------------------
def test_un_zip_correcto_se_acepta(tmp_path):
    pq.verificar_zip(guarda(tmp_path, zip_bytes(BUENO)))


@pytest.mark.parametrize("nombre_malo", [
    "../fuera.txt", "Vislumbra/../../fuera.txt", "/absoluta.txt", "C:/Windows/x.dll", "C:\\Windows\\x.dll",
    "otra-carpeta/x.bin", "Vislumbra/a/../../b.bin", "//servidor/recurso/x", "Vislumbra/con:colon.bin", "Vislumbra/nul\x00.bin",
])
def test_un_zip_con_rutas_peligrosas_se_rechaza(tmp_path, nombre_malo):
    datos = zip_bytes({**BUENO, nombre_malo: b"x"})
    with pytest.raises(pq.ErrorPaquete):
        pq.verificar_zip(guarda(tmp_path, datos))


def test_un_zip_sin_los_ejecutables_o_sin_internal_se_rechaza(tmp_path):
    for quitar in ("Vislumbra/Vislumbra.exe", "Vislumbra/vislumbra-cli.exe", "Vislumbra/Actualizador.exe"):
        malo = {k: v for k, v in BUENO.items() if k != quitar}
        with pytest.raises(pq.ErrorPaquete, match="falta"):
            pq.verificar_zip(guarda(tmp_path, zip_bytes(malo)))
    sin_internal = {k: v for k, v in BUENO.items() if "_internal" not in k}
    with pytest.raises(pq.ErrorPaquete, match="falta"):
        pq.verificar_zip(guarda(tmp_path, zip_bytes(sin_internal)))


def test_un_ejecutable_que_no_es_un_ejecutable_se_rechaza(tmp_path):
    malo = {**BUENO, "Vislumbra/Vislumbra.exe": b"#!/bin/sh\necho hola"}
    with pytest.raises(pq.ErrorPaquete, match="ejecutable"):
        pq.verificar_zip(guarda(tmp_path, zip_bytes(malo)))


def test_un_enlace_simbolico_se_rechaza(tmp_path):
    def enlace(z):
        info = zipfile.ZipInfo("Vislumbra/_internal/enlace")
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        z.writestr(info, "../../secreto")

    with pytest.raises(pq.ErrorPaquete, match="enlace"):
        pq.verificar_zip(guarda(tmp_path, zip_bytes(BUENO, enlace)))


def test_un_zip_cifrado_se_rechaza(tmp_path):
    datos = bytearray(zip_bytes(BUENO))
    # marca el bit de cifrado (bit 0 de los «general purpose flags») en la cabecera local y en la del directorio central
    for firma, desplazamiento in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = 0
        while (i := datos.find(firma, i)) >= 0:
            datos[i + desplazamiento] |= 1
            i += 4
    with pytest.raises(pq.ErrorPaquete):
        pq.verificar_zip(guarda(tmp_path, bytes(datos)))


def test_un_zip_demasiado_grande_descomprimido_se_rechaza(tmp_path, monkeypatch):
    monkeypatch.setattr(pq, "DESCOMPRIMIDO_MAX", 50)
    with pytest.raises(pq.ErrorPaquete, match="tamaño"):
        pq.verificar_zip(guarda(tmp_path, zip_bytes(BUENO)))


def test_nombres_repetidos_o_que_solo_cambian_en_mayusculas_se_rechazan(tmp_path):
    def repetido(z):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            z.writestr("Vislumbra/LEEME.TXT", "otro")

    with pytest.raises(pq.ErrorPaquete, match="repetido"):
        pq.verificar_zip(guarda(tmp_path, zip_bytes(BUENO, repetido)))


@pytest.mark.parametrize("contenido", [b"no es un zip", b"", b"PK\x03\x04" + b"\x00" * 10])
def test_algo_que_no_es_un_zip_se_rechaza(tmp_path, contenido):
    with pytest.raises(pq.ErrorPaquete):
        pq.verificar_zip(guarda(tmp_path, contenido))


def test_un_zip_con_un_archivo_corrupto_se_rechaza(tmp_path):
    datos = bytearray(zip_bytes({**BUENO, "Vislumbra/_internal/grande.bin": bytes(range(256)) * 400}))
    i = datos.find(b"Vislumbra/_internal/grande.bin") + 200
    datos[i] ^= 0xFF  # un byte cambiado dentro de los datos: el CRC no coincide
    with pytest.raises(pq.ErrorPaquete):
        pq.verificar_zip(guarda(tmp_path, bytes(datos)))


# --- extraer ---------------------------------------------------------------------------------------------------------------
def test_extraer_deja_la_carpeta_con_todo_y_no_escribe_fuera(tmp_path):
    ruta = guarda(tmp_path, zip_bytes(BUENO))
    destino = tmp_path / "salida"
    carpeta = pq.extraer(ruta, destino)
    assert carpeta == destino / "Vislumbra"
    assert (carpeta / "Vislumbra.exe").read_bytes().startswith(b"MZ")
    assert (carpeta / "_internal" / "sub" / "otro.bin").read_bytes() == b"mas datos"
    assert sorted(p.name for p in destino.iterdir()) == ["Vislumbra"]  # nada fuera de la carpeta esperada


def test_extraer_vuelve_a_comprobar_y_no_extrae_un_zip_malo(tmp_path):
    ruta = guarda(tmp_path, zip_bytes({**BUENO, "../fuera.txt": b"x"}))
    destino = tmp_path / "salida"
    with pytest.raises(pq.ErrorPaquete):
        pq.extraer(ruta, destino)
    assert not (tmp_path / "fuera.txt").exists() and not destino.exists()


def test_extraer_sobre_una_carpeta_con_restos_los_limpia_antes(tmp_path):
    destino = tmp_path / "salida"
    (destino / "Vislumbra").mkdir(parents=True)
    (destino / "Vislumbra" / "resto-viejo.txt").write_text("viejo")
    carpeta = pq.extraer(guarda(tmp_path, zip_bytes(BUENO)), destino)
    assert not (carpeta / "resto-viejo.txt").exists() and (carpeta / "LEEME.txt").exists()


# --- descargar ----------------------------------------------------------------------------------------------------------------
class Respuesta:
    def __init__(self, datos: bytes, longitud=True, trozo=7000):
        self._datos, self._pos, self._trozo = datos, 0, trozo
        self.headers = {"Content-Length": str(len(datos))} if longitud else {}

    def read(self, n=-1):
        n = self._trozo if n < 0 else min(n, self._trozo)
        trozo = self._datos[self._pos:self._pos + n]
        self._pos += len(trozo)
        return trozo

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def paquete_de(datos: bytes, nombre="Vislumbra-1.2.0-windows-x64.zip", sha=None, tam=None):
    return ac.Paquete(
        nombre, f"{ac.PREFIJO_PAGINA}releases/download/v1.2.0/{nombre}", len(datos) if tam is None else tam,
        sha or hashlib.sha256(datos).hexdigest(),
    )


def abrir_con(datos, **kw):
    pedidas = []

    def abrir(url, tiempo=pq.TIEMPO_INACTIVIDAD):
        pedidas.append(url)
        return Respuesta(datos, **kw)

    abrir.pedidas = pedidas
    return abrir


def test_descargar_guarda_verifica_y_da_progreso(tmp_path):
    datos = zip_bytes(BUENO)
    p, avances = paquete_de(datos), []
    ruta = pq.descargar(p, tmp_path / "d", lambda hecho, total: avances.append((hecho, total)), lambda: False, abrir_con(datos))
    assert ruta.read_bytes() == datos and ruta.name == p.nombre
    assert avances[-1] == (len(datos), len(datos)) and all(a[0] <= a[1] for a in avances) and avances == sorted(avances)
    assert [f.name for f in (tmp_path / "d").iterdir()] == [p.nombre]  # sin el archivo «.parte»


def test_descargar_pide_solo_la_url_del_paquete(tmp_path):
    datos = zip_bytes(BUENO)
    abrir = abrir_con(datos)
    p = paquete_de(datos)
    pq.descargar(p, tmp_path / "d", None, lambda: False, abrir)
    assert abrir.pedidas == [p.url]


def test_si_la_huella_no_coincide_se_borra_lo_descargado_y_se_avisa(tmp_path):
    datos = zip_bytes(BUENO)
    with pytest.raises(pq.ErrorPaquete, match="huella"):
        pq.descargar(paquete_de(datos, sha="0" * 64), tmp_path / "d", None, lambda: False, abrir_con(datos))
    assert list((tmp_path / "d").iterdir()) == []


def test_si_el_tamano_no_coincide_se_rechaza(tmp_path):
    datos = zip_bytes(BUENO)
    with pytest.raises(pq.ErrorPaquete, match="tamaño"):
        pq.descargar(paquete_de(datos, tam=len(datos) + 5), tmp_path / "d", None, lambda: False, abrir_con(datos))
    assert list((tmp_path / "d").iterdir()) == []


def test_un_servidor_que_manda_mas_de_lo_anunciado_se_corta(tmp_path):
    datos = zip_bytes(BUENO)
    with pytest.raises(pq.ErrorPaquete, match="tamaño"):
        pq.descargar(paquete_de(datos, tam=len(datos) - 10), tmp_path / "d", None, lambda: False, abrir_con(datos, longitud=False))
    assert list((tmp_path / "d").iterdir()) == []


def test_un_paquete_mas_grande_que_el_limite_ni_se_pide(tmp_path):
    datos = zip_bytes(BUENO)
    abrir = abrir_con(datos)
    with pytest.raises(pq.ErrorPaquete, match="demasiado grande"):
        pq.descargar(paquete_de(datos, tam=pq.DESCARGA_MAX + 1), tmp_path / "d", None, lambda: False, abrir)
    assert abrir.pedidas == []


def test_cancelar_corta_la_descarga_y_no_deja_restos(tmp_path):
    datos = zip_bytes({**BUENO, "Vislumbra/_internal/grande.bin": ALEATORIO})
    llamadas = []

    def cancelado():
        llamadas.append(1)
        return len(llamadas) > 2

    with pytest.raises(pq.Cancelado):
        pq.descargar(paquete_de(datos), tmp_path / "d", None, cancelado, abrir_con(datos, trozo=2000))
    assert list((tmp_path / "d").iterdir()) == []


@pytest.mark.parametrize("fallo", [urllib.error.URLError("sin red"), TimeoutError("tiempo"), OSError("disco")])
def test_los_fallos_de_red_se_dicen_con_claridad_y_no_dejan_restos(tmp_path, fallo):
    def abrir(url, tiempo=pq.TIEMPO_INACTIVIDAD):
        raise fallo

    with pytest.raises(pq.ErrorPaquete, match="No se pudo descargar"):
        pq.descargar(paquete_de(b"x"), tmp_path / "d", None, lambda: False, abrir)
    assert not (tmp_path / "d").exists() or list((tmp_path / "d").iterdir()) == []


def test_un_corte_a_mitad_de_la_descarga_se_dice_y_se_limpia(tmp_path):
    datos = zip_bytes({**BUENO, "Vislumbra/_internal/grande.bin": ALEATORIO})

    class Cortada(Respuesta):
        def read(self, n=-1):
            if self._pos > 3000:
                raise ConnectionResetError("cortado")
            return super().read(n)

    with pytest.raises(pq.ErrorPaquete, match="No se pudo descargar"):
        pq.descargar(paquete_de(datos), tmp_path / "d", None, lambda: False, lambda url, tiempo=1: Cortada(datos, trozo=1000))
    assert list((tmp_path / "d").iterdir()) == []


# --- redirecciones de la descarga ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("url, permitida", [
    ("https://release-assets.githubusercontent.com/github-production-release-asset/1/abc?sp=r", True),
    ("https://objects.githubusercontent.com/github-production-release-asset-2e65be/1/abc", True),
    ("https://github.com/dedalexcr7/vislumbra/releases/download/v1.2.0/x.zip", True),
    ("http://release-assets.githubusercontent.com/x", False),
    ("https://malo.example/x.zip", False),
    ("https://release-assets.githubusercontent.com.malo.example/x", False),
    ("https://githubusercontent.com.malo.example/x", False),
    ("https://usuario@release-assets.githubusercontent.com/x", False),
    ("file:///C:/x.zip", False), ("ftp://github.com/x", False),
])
def test_solo_se_siguen_redirecciones_a_los_sitios_de_github(url, permitida):
    manejador = pq._SoloGithub()
    if permitida:
        # llega a la lógica normal de urllib (que necesita una petición real): basta con que no la rechace por anfitrión
        assert pq.anfitrion_permitido(url) is True
    else:
        assert pq.anfitrion_permitido(url) is False
        with pytest.raises(urllib.error.URLError):
            manejador.redirect_request(None, None, 302, "x", {}, url)


# --- datos del archivo en la respuesta de GitHub ------------------------------------------------------------------------------
def release(version="1.2.0", autor="dedalexcr7", subido_por="dedalexcr7", digest=None, tam=21_000_000, nombre=None, cuerpo="Notas", tag=None, **extra):
    nombre = nombre or f"Vislumbra-{version}-windows-x64.zip"
    return {
        "tag_name": tag or f"v{version}", "published_at": "2026-12-01T10:00:00Z", "body": cuerpo, "draft": False, "prerelease": False,
        "html_url": f"https://github.com/dedalexcr7/vislumbra/releases/tag/v{version}", "author": {"login": autor},
        "assets": [{"name": nombre, "size": tam, "state": "uploaded", "uploader": {"login": subido_por},
                    "digest": digest if digest is not None else "sha256:" + "ab" * 32}],
        **extra,
    }


def test_una_release_buena_da_un_paquete_completo():
    r = ac.interpretar([release()], "1.1.6")
    assert r.estado == ac.NUEVA and r.motivo_sin_paquete == ""
    p = r.paquete
    assert p.nombre == "Vislumbra-1.2.0-windows-x64.zip" and p.tamano == 21_000_000 and p.sha256 == "ab" * 32
    assert p.url == "https://github.com/dedalexcr7/vislumbra/releases/download/v1.2.0/Vislumbra-1.2.0-windows-x64.zip"


def test_al_dia_no_lleva_paquete():
    r = ac.interpretar([release("1.1.6")], "1.1.6")
    assert r.estado == ac.AL_DIA and r.paquete is None


@pytest.mark.parametrize("cambio, motivo", [
    ({"autor": "otro"}, "propietario"),
    ({"subido_por": "otro"}, "propietario"),
    ({"digest": "md5:abc"}, "huella"),
    ({"digest": "sha256:xyz"}, "huella"),
    ({"digest": "sha256:" + "AB" * 32}, "huella"),
    ({"tam": 0}, "tamaño"),
    ({"tam": 10 ** 9}, "tamaño"),
    ({"nombre": "otro-nombre.zip"}, "archivo esperado"),
    ({"tag": "1.2.0"}, "etiqueta"),
])
def test_cualquier_dato_raro_deja_la_actualizacion_sin_paquete_pero_avisa_de_la_version(cambio, motivo):
    r = ac.interpretar([release(**cambio)], "1.1.6")
    assert r.estado == ac.NUEVA and r.ultima == "1.2.0" and r.paquete is None
    assert motivo in r.motivo_sin_paquete


def test_las_notas_con_otra_huella_invalidan_el_paquete():
    mal = release(cuerpo="**SHA-256:** `" + "cd" * 32 + "`")
    r = ac.interpretar([mal], "1.1.6")
    assert r.paquete is None and "notas" in r.motivo_sin_paquete
    bien = release(cuerpo="**SHA-256:** `" + "ab" * 32 + "`")
    assert ac.interpretar([bien], "1.1.6").paquete is not None
    sin = release(cuerpo="sin huella")
    assert ac.interpretar([sin], "1.1.6").paquete is not None


def test_dos_archivos_con_el_mismo_nombre_o_ninguno_no_dan_paquete():
    r1 = release()
    r1["assets"] = r1["assets"] * 2
    assert ac.interpretar([r1], "1.1.6").paquete is None
    r2 = release()
    r2["assets"] = []
    assert ac.interpretar([r2], "1.1.6").paquete is None
