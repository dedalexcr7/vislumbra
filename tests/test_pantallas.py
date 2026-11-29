# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.pantallas`` con una API falsa: nunca cambian las pantallas de verdad."""

import json

import pytest

from vislumbra import pantallas
from vislumbra.pantallas import Disposicion, ErrorPantallas, Pantalla, Pantallas

TRES = (
    Pantalla("1.0.256", r"\\.\DISPLAY1", "Interna", 294, -1080, 1920, 1080),
    Pantalla("2.0.4352", r"\\.\DISPLAY6", "Principal", 0, 0, 2560, 1440),
    Pantalla("2.0.4354", r"\\.\DISPLAY7", "Pequeña", -768, 155, 1366, 768),
)


class ApiFalsa:
    def __init__(self):
        self.activas = [p.id for p in TRES]
        self.llamadas = []
        self.rechaza_validar = False
        self.falla_aplicar = False
        self.falla_original = False  # al volver a la disposición original
        self.extendido = 0

    def consultar(self):
        return Disposicion(tuple(p for p in TRES if p.id in self.activas))

    def aplicar(self, original, mantener, solo_validar=False):
        self.llamadas.append((tuple(mantener), solo_validar))
        if solo_validar and self.rechaza_validar:
            raise ErrorPantallas("Windows no acepta esa disposición de pantallas (validar).")
        if not solo_validar:
            if self.falla_aplicar or (self.falla_original and len(mantener) == len(original.pantallas)):
                raise ErrorPantallas("Windows no pudo cambiar las pantallas (código 5).")
            self.activas = [p.id for p in TRES if p.id in mantener]

    def extender(self):
        self.extendido += 1
        self.activas = [p.id for p in TRES]

    @staticmethod
    def a_json(d):
        return {"pantallas": [vars(p) for p in d.pantallas]}

    @staticmethod
    def de_json(o):
        return Disposicion(tuple(Pantalla(**p) for p in o["pantallas"]))


@pytest.fixture
def api():
    return ApiFalsa()


@pytest.fixture
def gestor(tmp_path, api):
    return Pantallas(tmp_path / "pantallas.json", api)


def test_apagar_deja_solo_las_demas_y_lo_recuerda_en_el_archivo(gestor, api, tmp_path):
    gestor.apagar(r"\\.\DISPLAY7", "clave-peq", "Pequeña")
    assert api.activas == ["1.0.256", "2.0.4352"]
    assert [a.clave for a in gestor.apagadas()] == ["clave-peq"] and gestor.hay_pendientes()
    datos = json.loads((tmp_path / "pantallas.json").read_text(encoding="utf-8"))
    assert datos["apagadas"][0]["nombre"] == "Pequeña" and len(datos["original"]["pantallas"]) == 3


def test_antes_de_cambiar_se_valida_y_se_guarda_el_estado(gestor, api):
    gestor.apagar(r"\\.\DISPLAY7", "k", "Pequeña")
    assert [v for _, v in api.llamadas] == [True, False]  # primero validar, luego aplicar


def test_nunca_se_apaga_la_ultima_pantalla(gestor, api):
    api.activas = ["2.0.4352"]
    with pytest.raises(ErrorPantallas, match="última"):
        gestor.apagar(r"\\.\DISPLAY6", "k", "Principal")
    assert api.llamadas == [] and not gestor.hay_pendientes() and not gestor.puede_apagar()


def test_si_windows_rechaza_la_validacion_no_se_toca_nada(gestor, api, tmp_path):
    api.rechaza_validar = True
    with pytest.raises(ErrorPantallas):
        gestor.apagar(r"\\.\DISPLAY7", "k", "Pequeña")
    assert api.activas == [p.id for p in TRES] and not gestor.hay_pendientes() and not (tmp_path / "pantallas.json").exists()


def test_si_falla_al_aplicar_se_deshace_el_registro(gestor, api, tmp_path):
    api.falla_aplicar = True
    with pytest.raises(ErrorPantallas):
        gestor.apagar(r"\\.\DISPLAY7", "k", "Pequeña")
    assert not gestor.hay_pendientes() and not (tmp_path / "pantallas.json").exists()


def test_una_pantalla_que_ya_no_esta_activa_da_error(gestor):
    with pytest.raises(ErrorPantallas, match="ya no está"):
        gestor.apagar(r"\\.\DISPLAY9", "k", "Fantasma")


def test_se_puede_apagar_la_principal(gestor, api):
    gestor.apagar(r"\\.\DISPLAY6", "k", "Principal")
    assert api.activas == ["1.0.256", "2.0.4354"]  # el recolocado de las demás lo hace la API de Windows


def test_encender_vuelve_a_la_disposicion_original_y_borra_el_archivo(gestor, api, tmp_path):
    gestor.apagar(r"\\.\DISPLAY7", "k", "Pequeña")
    gestor.encender("k")
    assert api.activas == [p.id for p in TRES] and not gestor.hay_pendientes() and not (tmp_path / "pantallas.json").exists()


def test_con_dos_apagadas_cada_una_se_enciende_por_separado(gestor, api):
    gestor.apagar(r"\\.\DISPLAY7", "peq", "Pequeña")
    gestor.apagar(r"\\.\DISPLAY1", "int", "Interna")
    assert api.activas == ["2.0.4352"] and not gestor.puede_apagar()
    gestor.encender("peq")
    assert api.activas == ["2.0.4352", "2.0.4354"] and [a.clave for a in gestor.apagadas()] == ["int"]
    gestor.encender("int")
    assert api.activas == [p.id for p in TRES] and not gestor.hay_pendientes()


def test_encender_todo(gestor, api):
    assert gestor.encender_todo() is False  # nada que reconectar
    gestor.apagar(r"\\.\DISPLAY7", "peq", "Pequeña")
    gestor.apagar(r"\\.\DISPLAY1", "int", "Interna")
    assert gestor.encender_todo() is True
    assert api.activas == [p.id for p in TRES] and not gestor.hay_pendientes()


def test_si_la_app_muere_al_abrir_otra_vez_se_puede_reconectar_todo(gestor, api, tmp_path):
    gestor.apagar(r"\\.\DISPLAY7", "peq", "Pequeña")
    nuevo = Pantallas(tmp_path / "pantallas.json", api)  # otra ejecución, mismo archivo
    assert nuevo.hay_pendientes() and [a.clave for a in nuevo.apagadas()] == ["peq"]
    assert nuevo.encender_todo() is True
    assert api.activas == [p.id for p in TRES] and not (tmp_path / "pantallas.json").exists()


def test_si_la_disposicion_guardada_no_sirve_se_cae_a_extender(gestor, api):
    gestor.apagar(r"\\.\DISPLAY7", "peq", "Pequeña")
    api.falla_original = True
    assert gestor.encender_todo() is True
    assert api.extendido == 1 and api.activas == [p.id for p in TRES] and not gestor.hay_pendientes()


def test_un_archivo_ilegible_se_ignora(tmp_path, api):
    (tmp_path / "pantallas.json").write_text("{esto no es json", encoding="utf-8")
    g = Pantallas(tmp_path / "pantallas.json", api)
    assert not g.hay_pendientes() and g.encender_todo() is False


def test_sin_disposicion_guardada_encender_extiende(tmp_path, api):
    (tmp_path / "pantallas.json").write_text(json.dumps({"version": 1, "original": None, "apagadas": [
        {"clave": "k", "id": "2.0.4354", "nombre": "Pequeña"}]}), encoding="utf-8")
    g = Pantallas(tmp_path / "pantallas.json", api)
    api.activas = ["1.0.256", "2.0.4352"]
    g.encender("k")
    assert api.extendido == 1 and not g.hay_pendientes()


def test_la_ruta_por_defecto_vive_en_appdata_fuera_del_repositorio(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert pantallas.ruta_estado() == tmp_path / "Vislumbra" / "pantallas.json"


def test_la_serializacion_real_conserva_los_datos_crudos():
    d = Disposicion(TRES, ((b"\x01\x02", b"\x03"), (b"\x04" * 64,)))
    assert pantallas.ApiWindows.de_json(pantallas.ApiWindows.a_json(d)) == d


def test_si_se_apaga_la_principal_pasa_a_serlo_la_de_menor_numero():
    quedan = [p for p in TRES if p.gdi != r"\\.\DISPLAY6"]  # sin la principal: quedan la 1 (interna) y la 7 (pequeña)
    assert pantallas.elegir_principal(quedan).nombre == "Interna"  # la de menor número, no la más cercana en el escritorio
    assert pantallas.elegir_principal(reversed(quedan)).gdi == r"\\.\DISPLAY1"


def test_el_numero_de_una_pantalla_se_lee_del_final_de_su_nombre():
    assert pantallas.numero_gdi(r"\\.\DISPLAY12") == 12 and pantallas.numero_gdi("sin número") == 10**6
