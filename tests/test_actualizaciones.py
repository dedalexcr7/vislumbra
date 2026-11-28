# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.actualizaciones``. **Ninguna toca la red**: la petición se sustituye por una función falsa."""

import json
import urllib.error

import pytest

from vislumbra import actualizaciones as ac


def release(tag, fecha="2026-11-28T18:08:55Z", cuerpo="Notas", borrador=False, pre=False, url=None):
    return {
        "tag_name": tag, "published_at": fecha, "body": cuerpo, "draft": borrador, "prerelease": pre,
        "html_url": url or f"https://github.com/dedalexcr7/vislumbra/releases/tag/{tag}",
    }


def respuesta(*releases):
    return lambda url: json.dumps(list(releases)).encode("utf-8")


# --- versiones ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("texto, esperado", [
    ("v1.1.0", (1, 1, 0)), ("1.10.0", (1, 10, 0)), ("V2", (2,)), ("1.2", (1, 2)), (" v1.0.0 ", (1, 0, 0)),
    ("1.2-beta", None), ("nightly", None), ("", None), ("v", None), ("1..2", None), (None, None), (12, None),
])
def test_version_a_tupla(texto, esperado):
    assert ac.version_a_tupla(texto) == esperado


@pytest.mark.parametrize("candidata, instalada, nueva", [
    ("1.1.5", "1.1.0", True), ("1.10.0", "1.9.0", True), ("2.0.0", "1.99.99", True),
    ("1.1.0", "1.1.0", False), ("1.0.9", "1.1.0", False), ("1.1", "1.1.0", False), ("1.1.0.0", "1.1", False),
    ("1.1.1", "1.1", True), ("nightly", "1.1.0", False), ("1.2.0", "dev", False),
])
def test_es_mas_nueva(candidata, instalada, nueva):
    assert ac.es_mas_nueva(candidata, instalada) is nueva


# --- direcciones --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("url, segura", [
    ("https://github.com/dedalexcr7/vislumbra/releases/tag/v1.1.0", True),
    ("https://github.com/dedalexcr7/vislumbra/", True),
    ("http://github.com/dedalexcr7/vislumbra/releases", False),
    ("https://github.com/otro/vislumbra/releases", False),
    ("https://github.com.malo.example/dedalexcr7/vislumbra/", False),
    ("https://github.com/dedalexcr7/vislumbra/../../otro", False),
    ("https://usuario@github.com/dedalexcr7/vislumbra/", False),
    ("file:///C:/Windows/System32/calc.exe", False),
    ("javascript:alert(1)", False), ("", False), (None, False), (5, False),
])
def test_url_segura(url, segura):
    assert ac.url_segura(url) is segura


def test_abrir_pagina_solo_abre_el_repositorio():
    abiertas = []
    assert ac.abrir_pagina("https://github.com/dedalexcr7/vislumbra/releases", abiertas.append)
    assert not ac.abrir_pagina("https://example.com/", abiertas.append)
    assert not ac.abrir_pagina("file:///C:/x.exe", abiertas.append)
    assert abiertas == ["https://github.com/dedalexcr7/vislumbra/releases"]


def test_abrir_pagina_tolera_que_no_haya_navegador():
    def falla(url):
        raise OSError("sin navegador")

    assert ac.abrir_pagina("https://github.com/dedalexcr7/vislumbra/releases", falla) is False


# --- notas ----------------------------------------------------------------------------------------------------
def test_notas_a_texto_quita_el_markdown_visible():
    md = "## Novedades\r\n- **Panel** más fluido (`I-13`).\r\n* Un [enlace](https://x.example) y *énfasis*.\r\n\r\n\r\n\r\nFin"
    assert ac.notas_a_texto(md) == "Novedades\n• Panel más fluido (I-13).\n• Un enlace y énfasis.\n\nFin"


def test_notas_a_texto_recorta_y_tolera_basura():
    largo = ac.notas_a_texto("a" * 10_000)
    assert len(largo) == ac.NOTAS_MAX and largo.endswith("…")
    assert ac.notas_a_texto(None) == "" and ac.notas_a_texto(3) == ""


# --- interpretar -------------------------------------------------------------------------------------------------
def test_hay_version_nueva():
    r = ac.interpretar([release("v1.1.0"), release("v1.2.0", cuerpo="## Nuevo\n- **Ajustes**"), release("v1.0.0")], "1.1.0")
    assert r.estado == ac.NUEVA and r.ultima == "1.2.0" and r.instalada == "1.1.0"
    assert r.url.endswith("/v1.2.0")
    assert [n.version for n in r.novedades] == ["1.2.0", "1.1.0", "1.0.0"]  # ordenadas, aunque lleguen desordenadas
    assert r.novedades[0].fecha == "2026-11-28" and r.novedades[0].notas == "Nuevo\n• Ajustes"


def test_al_dia_y_mas_nueva_que_la_publicada():
    assert ac.interpretar([release("v1.1.0")], "1.1.0").estado == ac.AL_DIA
    assert ac.interpretar([release("v1.1.0")], "1.2.0").estado == ac.AL_DIA  # una compilación propia más nueva


def test_se_ignoran_borradores_prereleases_y_etiquetas_raras():
    r = ac.interpretar([release("v9.9.9", borrador=True), release("v8.0.0", pre=True), release("nightly"), release("v1.1.0")], "1.0.0")
    assert r.ultima == "1.1.0" and len(r.novedades) == 1


def test_una_direccion_ajena_en_la_respuesta_se_sustituye_por_la_de_las_releases():
    r = ac.interpretar([release("v1.2.0", url="https://malo.example/descarga.exe")], "1.1.0")
    assert r.url == ac.PAGINA_RELEASES and ac.url_segura(r.url)


@pytest.mark.parametrize("datos", [{}, "texto", None, 5, [], [1, "a", None], [release("nightly")], [release("v1.0.0", borrador=True)]])
def test_respuestas_inservibles_dan_un_error_claro(datos):
    with pytest.raises(ac.ErrorActualizacion):
        ac.interpretar(datos, "1.1.0")


# --- comprobar (con la petición falsa) ----------------------------------------------------------------------------
def test_comprobar_pide_solo_la_url_de_las_releases():
    pedidas = []

    def abrir(url):
        pedidas.append(url)
        return json.dumps([release("v1.2.0")]).encode("utf-8")

    r = ac.comprobar("1.1.0", abrir)
    assert pedidas == [ac.URL_RELEASES] and r.estado == ac.NUEVA


def test_comprobar_con_json_roto_o_no_utf8():
    for crudo in (b"{no es json", b"\xff\xfe\x00", b""):
        with pytest.raises(ac.ErrorActualizacion, match="no es válida"):
            ac.comprobar("1.1.0", lambda url, crudo=crudo: crudo)


def test_comprobar_propaga_el_error_de_la_red():
    def sin_red(url):
        raise ac.ErrorActualizacion("No se pudo conectar con GitHub (¿sin conexión?).")

    with pytest.raises(ac.ErrorActualizacion, match="sin conexión"):
        ac.comprobar("1.1.0", sin_red)


# --- abrir_https: sin red real, se simula el opener ----------------------------------------------------------------
class Respuesta:
    def __init__(self, datos):
        self.datos = datos

    def read(self, n=-1):
        return self.datos if n < 0 else self.datos[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class OpenerFalso:
    def __init__(self, resultado):
        self.resultado, self.peticiones, self.tiempos = resultado, [], []

    def open(self, peticion, timeout=None):
        self.peticiones.append(peticion)
        self.tiempos.append(timeout)
        if isinstance(self.resultado, BaseException):
            raise self.resultado
        return Respuesta(self.resultado)


@pytest.fixture
def opener(monkeypatch):
    def poner(resultado):
        falso = OpenerFalso(resultado)
        monkeypatch.setattr(ac.urllib.request, "build_opener", lambda *a, **k: falso)
        return falso

    return poner


def test_abrir_https_envia_solo_el_agente_y_el_formato(opener):
    falso = opener(b"[]")
    assert ac.abrir_https(ac.URL_RELEASES) == b"[]"
    p = falso.peticiones[0]
    assert p.full_url == ac.URL_RELEASES and p.get_method() == "GET" and p.data is None
    cabeceras = {k.lower(): v for k, v in p.header_items()}
    assert cabeceras == {"user-agent": "Vislumbra", "accept": "application/vnd.github+json"}
    assert falso.tiempos == [ac.TIEMPO_MAX]


@pytest.mark.parametrize("url", [
    "http://api.github.com/repos/x", "https://example.com/", "https://api.github.com.malo.example/x", "file:///C:/x", "ftp://api.github.com/",
])
def test_abrir_https_rechaza_direcciones_ajenas_sin_conectar(opener, url):
    falso = opener(b"[]")
    with pytest.raises(ac.ErrorActualizacion, match="no permitida"):
        ac.abrir_https(url)
    assert falso.peticiones == []


def http_error(codigo):
    return urllib.error.HTTPError(ac.URL_RELEASES, codigo, "x", {}, None)


@pytest.mark.parametrize("fallo, texto", [
    (http_error(403), "limita"), (http_error(429), "limita"), (http_error(500), "error [(]500[)]"),
    (urllib.error.URLError("sin dns"), "No se pudo conectar"), (TimeoutError("tiempo"), "No se pudo conectar"), (OSError("x"), "No se pudo conectar"),
])
def test_abrir_https_traduce_los_errores_a_mensajes_claros(opener, fallo, texto):
    opener(fallo)
    with pytest.raises(ac.ErrorActualizacion, match=texto):
        ac.abrir_https(ac.URL_RELEASES)


def test_abrir_https_rechaza_respuestas_enormes(opener):
    opener(b"x" * (ac.BYTES_MAX + 1))
    with pytest.raises(ac.ErrorActualizacion, match="demasiado grande"):
        ac.abrir_https(ac.URL_RELEASES)
    opener(b"x" * ac.BYTES_MAX)
    assert len(ac.abrir_https(ac.URL_RELEASES)) == ac.BYTES_MAX


def test_la_redireccion_a_otro_sitio_se_rechaza():
    manejador = ac._SoloMismoAnfitrion()
    with pytest.raises(urllib.error.URLError):
        manejador.redirect_request(None, None, 302, "x", {}, "https://malo.example/x")
    with pytest.raises(urllib.error.URLError):
        manejador.redirect_request(None, None, 302, "x", {}, "http://api.github.com/x")
