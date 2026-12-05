# SPDX-License-Identifier: GPL-3.0-or-later
"""Copias de ``config.json`` y recuperación (etapa 1, idea 3). Solo sistema de archivos, en carpetas temporales."""

import json
import os

import pytest

from vislumbra import perfiles, respaldo
from vislumbra.color import Ajuste, AjusteCanal
from vislumbra.perfiles import NORMAL, Configuracion, Perfil

T0 = 1_800_000_000.0  # un instante cualquiera; las pruebas mueven «ahora» a mano


def _conf(gamma=1.5) -> Configuracion:
    c = Configuracion()
    c.guardar(Perfil("Oscuro", Ajuste(r=AjusteCanal(gamma=gamma), g=AjusteCanal(gamma=gamma), b=AjusteCanal(gamma=gamma))))
    return c


def _copias(ruta):
    return [p.name for p in respaldo.listar(ruta)]


def test_sin_archivo_previo_no_hay_copia(tmp_path):
    assert respaldo.copiar_antes_de_guardar(tmp_path / "config.json", T0) is None
    assert not (tmp_path / "copias").exists()


def test_la_primera_vez_que_se_sobrescribe_se_copia_el_anterior(tmp_path):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(_conf(1.5), ruta)
    anterior = ruta.read_bytes()
    copia = respaldo.copiar_antes_de_guardar(ruta, T0)
    assert copia is not None and copia.read_bytes() == anterior and copia.parent == tmp_path / "copias"


def test_no_copia_si_el_contenido_no_cambio_ni_si_la_ultima_es_reciente(tmp_path):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(_conf(1.5), ruta)
    assert respaldo.copiar_antes_de_guardar(ruta, T0) is not None
    assert respaldo.copiar_antes_de_guardar(ruta, T0 + respaldo.INTERVALO + 5) is None  # mismo contenido que la última copia
    perfiles.guardar_en(_conf(1.7), ruta)
    assert respaldo.copiar_antes_de_guardar(ruta, T0 + 60) is None  # distinto, pero la última copia es de hace un minuto
    assert respaldo.copiar_antes_de_guardar(ruta, T0 + respaldo.INTERVALO + 5) is not None  # distinto y pasó el intervalo
    assert len(_copias(ruta)) == 2


def test_solo_se_conservan_las_ultimas_cinco(tmp_path):
    ruta = tmp_path / "config.json"
    for i in range(9):
        ruta.write_text(json.dumps({"version": 1, "n": i}), encoding="utf-8")
        respaldo.copiar_antes_de_guardar(ruta, T0 + i * (respaldo.INTERVALO + 10))
    nombres = _copias(ruta)
    assert len(nombres) == respaldo.MAX_COPIAS
    contenidos = [json.loads((tmp_path / "copias" / n).read_text(encoding="utf-8"))["n"] for n in nombres]
    assert contenidos == [8, 7, 6, 5, 4]  # la más reciente primero; las antiguas se borraron


def test_un_archivo_danado_no_se_copia(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text("{ esto no es json", encoding="utf-8")
    assert respaldo.copiar_antes_de_guardar(ruta, T0) is None
    assert not (tmp_path / "copias").exists()


def test_un_fallo_del_disco_no_impide_guardar(tmp_path, monkeypatch):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(_conf(1.5), ruta)
    (tmp_path / "copias").write_text("estorba", encoding="utf-8")  # un archivo donde debería ir la carpeta
    perfiles.guardar_en(_conf(1.7), ruta)  # no lanza
    assert perfiles.cargar(ruta)[0].obtener("Oscuro").ajuste.r.gamma == 1.7


def test_guardar_en_hace_la_copia_del_archivo_anterior(tmp_path):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(_conf(1.5), ruta)
    perfiles.guardar_en(_conf(1.7), ruta)
    copias = respaldo.listar(ruta)
    assert len(copias) == 1
    assert Configuracion.de_json(json.loads(copias[0].read_text(encoding="utf-8"))).obtener("Oscuro").ajuste.r.gamma == 1.5


def test_si_el_archivo_se_daña_se_recupera_la_ultima_copia_valida(tmp_path):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(_conf(1.5), ruta)
    perfiles.guardar_en(_conf(1.7), ruta)  # deja la copia con 1.5
    ruta.write_text("{ roto", encoding="utf-8")
    conf, avisos = perfiles.cargar(ruta)
    assert conf.obtener("Oscuro").ajuste.r.gamma == 1.5
    assert len(avisos) == 1 and "Se recuperó la copia" in avisos[0] and "dañado" in avisos[0]
    assert list(tmp_path.glob("config.dañado-*.json"))  # el roto se conserva aparte
    assert perfiles.cargar(ruta)[1] == []  # config.json vuelve a ser válido: la próxima vez no hay aviso


def test_salta_las_copias_danadas_y_usa_la_siguiente(tmp_path):
    ruta = tmp_path / "config.json"
    carpeta = tmp_path / "copias"
    carpeta.mkdir()
    buena = _conf(1.5).a_json()
    (carpeta / "config-20260101-000000.json").write_text(json.dumps(buena), encoding="utf-8")
    (carpeta / "config-20260102-000000.json").write_text("{ rota", encoding="utf-8")
    (carpeta / "config-20260103-000000.json").write_text(json.dumps({"version": 1, "perfiles": [{"nombre": "x"}]}), encoding="utf-8")
    ruta.write_text("{ roto", encoding="utf-8")
    conf, avisos = perfiles.cargar(ruta)
    assert conf.obtener("Oscuro").ajuste.r.gamma == 1.5 and "config-20260101-000000.json" in avisos[0]


def test_sin_copias_validas_arranca_con_normal(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text("{ roto", encoding="utf-8")
    conf, avisos = perfiles.cargar(ruta)
    assert conf.nombres() == [NORMAL] and len(avisos) == 1 and "Se arranca con «Normal»" in avisos[0]


def test_una_copia_con_valores_peligrosos_no_se_aplica(tmp_path):
    ruta = tmp_path / "config.json"
    carpeta = tmp_path / "copias"
    carpeta.mkdir()
    peligrosa = _conf(1.5).a_json()
    peligrosa["perfiles"][0]["canales"]["r"]["gamma"] = 99
    (carpeta / "config-20260101-000000.json").write_text(json.dumps(peligrosa), encoding="utf-8")
    ruta.write_text("{ roto", encoding="utf-8")
    conf, _ = perfiles.cargar(ruta)
    assert conf.nombres() == [NORMAL]  # las copias pasan por la misma validación que el archivo


def test_sin_archivo_no_se_recupera_de_las_copias(tmp_path):
    carpeta = tmp_path / "copias"
    carpeta.mkdir()
    (carpeta / "config-20260101-000000.json").write_text(json.dumps(_conf().a_json()), encoding="utf-8")
    conf, avisos = perfiles.cargar(tmp_path / "config.json")
    assert conf.nombres() == [NORMAL] and avisos == []  # borrar config.json a propósito no resucita perfiles
