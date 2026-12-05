# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas del marcador de sesión (etapa 1, idea 2). Solo sistema de archivos temporal: no tocan la pantalla."""

import json

from vislumbra import color
from vislumbra.sesionviva import Anotacion, SesionViva, huella

NEUTRA = color.rampa_identidad()
R1 = color.construir_rampa_segura(color.Ajuste.uniforme(0.0, 0.0, 1.5))
R2 = color.construir_rampa_segura(color.Ajuste.uniforme(0.0, 0.0, 2.0))


def test_sin_archivo_no_hay_nada_que_leer(tmp_path):
    v = SesionViva(tmp_path / "sesion.json")
    assert not v.existe() and v.leer() == {}


def test_registrar_y_leer_de_ida_y_vuelta(tmp_path):
    v = SesionViva(tmp_path / "sesion.json")
    v.registrar({"monitor-1": R1, "monitor-2": R2}, {"monitor-2": R1})
    leido = SesionViva(tmp_path / "sesion.json").leer()  # otra instancia: lo que ve la app al abrir
    assert leido == {huella("monitor-1"): Anotacion(R1, None), huella("monitor-2"): Anotacion(R2, R1)}


def test_no_guarda_las_claves_de_los_monitores(tmp_path):
    v = SesionViva(tmp_path / "sesion.json")
    v.registrar({r"MONITOR\ABC1234\{4d36e96e}\0004": R1})
    assert "ABC1234" not in v.ruta.read_text(encoding="utf-8")


def test_sin_rampas_aplicadas_o_solo_neutras_se_borra_el_marcador(tmp_path):
    v = SesionViva(tmp_path / "sesion.json")
    v.registrar({"a": R1})
    assert v.existe()
    v.registrar({"a": NEUTRA})
    assert not v.existe()
    v.registrar({"a": R1})
    v.registrar({})
    assert not v.existe()


def test_no_reescribe_si_no_cambio_nada(tmp_path):
    v = SesionViva(tmp_path / "sesion.json")
    v.registrar({"a": R1})
    antes = v.ruta.stat().st_mtime_ns
    v.registrar({"a": R1})
    assert v.ruta.stat().st_mtime_ns == antes
    v.ruta.unlink()
    v.registrar({"a": R1})  # si alguien borró el archivo, se vuelve a crear
    assert v.existe()


def test_no_deja_temporales(tmp_path):
    v = SesionViva(tmp_path / "sesion.json")
    v.registrar({"a": R1})
    assert [p.name for p in tmp_path.iterdir()] == ["sesion.json"]


def test_un_archivo_ilegible_o_con_rampas_invalidas_se_ignora(tmp_path):
    ruta = tmp_path / "sesion.json"
    for texto in ["no es json", "[]", "{}", '{"version": 9, "monitores": {}}', '{"version": 1, "monitores": []}',
                  json.dumps({"version": 1, "monitores": {"x": {"aplicada": [1, 2, 3], "original": None}}}),
                  json.dumps({"version": 1, "monitores": {"x": {"aplicada": [70000] * 768, "original": None}}}),
                  json.dumps({"version": 1, "monitores": {"x": {"aplicada": R1, "original": "mala"}}}),
                  json.dumps({"version": 1, "monitores": {"x": 5}})]:
        ruta.write_text(texto, encoding="utf-8")
        assert SesionViva(ruta).leer() == {}


def test_una_entrada_mala_no_invalida_las_buenas(tmp_path):
    ruta = tmp_path / "sesion.json"
    ruta.write_text(json.dumps({"version": 1, "monitores": {"x": {"aplicada": [1]}, "y": {"aplicada": R1, "original": None}}}), encoding="utf-8")
    assert list(SesionViva(ruta).leer()) == ["y"]


def test_borrar_sin_archivo_no_falla(tmp_path):
    SesionViva(tmp_path / "sesion.json").borrar()
