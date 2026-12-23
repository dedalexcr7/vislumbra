# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.perfiles``.

Siempre en una carpeta temporal (``tmp_path``): nunca tocan el ``%APPDATA%`` real.
"""

import json
import os

import pytest

from vislumbra import perfiles
from vislumbra.color import Ajuste, AjusteCanal
from vislumbra.perfiles import Configuracion, ErrorPerfil, NORMAL, Perfil, PerfilNoEncontrado


def oscuro():
    return Perfil("Oscuro", Ajuste.uniforme(0.0, 7.5, 1.7), vinculado=True)


def codigo():
    a = Ajuste(AjusteCanal(-20, 5, 1.0), AjusteCanal(-10, 5, 1.1), AjusteCanal(0, 5, 1.2), 6000)
    return Perfil("Código", a, vinculado=False)


@pytest.fixture
def conf():
    c = Configuracion()
    c.guardar(oscuro())
    c.guardar(codigo())
    return c


# --- Modelo -------------------------------------------------------------------------------------
def test_arranca_con_normal_activo_y_nada_mas():
    c = Configuracion()
    assert c.nombres() == [NORMAL] and c.activo().es_normal and c.perfiles == []
    assert c.todos()[0].ajuste == Ajuste()


def test_normal_no_se_guarda_ni_se_renombra_ni_se_borra(conf):
    with pytest.raises(ErrorPerfil, match="fijo"):
        conf.guardar(Perfil("Normal", Ajuste.uniforme(0, 0, 1.2)))
    with pytest.raises(ErrorPerfil, match="fijo"):
        conf.guardar(Perfil("normal", Ajuste()))
    with pytest.raises(ErrorPerfil, match="fijo"):
        conf.renombrar("Normal", "Otro")
    with pytest.raises(ErrorPerfil, match="fijo"):
        conf.borrar("Normal")


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 41, "con\nsalto", "Normal", " NORMAL ", "siguiente", "Siguiente"])
def test_nombres_no_validos(conf, nombre):
    with pytest.raises(ErrorPerfil):
        conf.validar_nombre(nombre)


def test_nombres_validos_y_limpios(conf):
    assert conf.validar_nombre("  Cine  ") == "Cine"
    assert conf.validar_nombre("x" * 40) == "x" * 40


def test_nombres_unicos_sin_distinguir_mayusculas(conf):
    with pytest.raises(ErrorPerfil, match="ya existe"):
        conf.validar_nombre("oscuro")
    assert conf.validar_nombre("OSCURO", excepto="Oscuro") == "OSCURO"  # al renombrar el propio


def test_guardar_reemplaza_el_del_mismo_nombre(conf):
    conf.guardar(Perfil("oscuro", Ajuste.uniforme(0, 0, 2.0)))
    assert len(conf.perfiles) == 2
    assert conf.obtener("Oscuro").ajuste.r.gamma == 2.0


def test_guardar_rechaza_un_ajuste_que_no_se_podria_aplicar(conf):
    with pytest.raises(Exception):
        conf.guardar(Perfil("Roto", Ajuste.uniforme(0, 0, 9.0)))
    with pytest.raises(Exception):
        conf.guardar(Perfil("Ilegible", Ajuste.uniforme(-100, 0, 0.5)))
    assert conf.nombres() == [NORMAL, "Oscuro", "Código"]


def test_obtener_sin_distinguir_mayusculas_y_perfil_inexistente(conf):
    assert conf.obtener("CÓDIGO").nombre == "Código"
    with pytest.raises(PerfilNoEncontrado):
        conf.obtener("No existe")


def test_nombre_libre(conf):
    assert conf.nombre_libre() == "Perfil 1"
    conf.guardar(Perfil("Perfil 1", Ajuste()))
    assert conf.nombre_libre() == "Perfil 2"


def test_renombrar_actualiza_las_asignaciones_y_el_activo(conf):
    conf.activar("Oscuro")
    conf.asignar("mon-A", "Oscuro")
    conf.asignar("mon-B", None)
    assert conf.renombrar("Oscuro", "Noche") == "Noche"
    assert conf.perfil_activo == "Noche"
    assert conf.asignacion("mon-A") == "Noche" and conf.asignacion("mon-B") is None
    assert conf.nombres() == [NORMAL, "Noche", "Código"]
    with pytest.raises(ErrorPerfil, match="ya existe"):
        conf.renombrar("Noche", "código")


def test_borrar_pasa_los_fijos_a_activo_y_el_activo_a_normal(conf):
    conf.activar("Código")
    conf.asignar("mon-A", "Código")
    conf.asignar("mon-B", "Oscuro")
    conf.borrar("Código")
    assert conf.perfil_activo == NORMAL and conf.asignacion("mon-A") is None
    assert conf.asignacion("mon-B") == "Oscuro"
    assert conf.nombres() == [NORMAL, "Oscuro"]


def test_siguiente_da_la_vuelta(conf):
    vistos = [conf.siguiente().nombre for _ in range(4)]
    assert vistos == ["Oscuro", "Código", NORMAL, "Oscuro"]
    assert Configuracion().siguiente().es_normal  # con solo Normal se queda en Normal


def test_perfil_de_monitor_sigue_al_activo_o_es_fijo(conf):
    conf.activar("Oscuro")
    conf.asignar("mon-1", None)
    conf.asignar("mon-3", "Código")
    assert conf.perfil_de_monitor("mon-1").nombre == "Oscuro"
    assert conf.perfil_de_monitor("mon-3").nombre == "Código"
    assert conf.perfil_de_monitor("monitor-nuevo").nombre == "Oscuro"  # sin asignación: sigue al activo
    conf.activar("Normal")
    assert conf.perfil_de_monitor("mon-3").nombre == "Código"  # el fijo no cambia
    assert conf.perfil_de_monitor("mon-1").es_normal


def test_asignar_perfil_inexistente(conf):
    with pytest.raises(PerfilNoEncontrado):
        conf.asignar("mon-1", "Nada")


# --- Archivo -----------------------------------------------------------------------------------------
def test_guardar_y_leer_de_ida_y_vuelta(tmp_path, conf):
    conf.activar("Código")
    conf.asignar("mon-A", None)
    conf.asignar("mon-B", "Oscuro")
    ruta = tmp_path / "carpeta" / "config.json"
    perfiles.guardar_en(conf, ruta)
    leida, avisos = perfiles.cargar(ruta)
    assert avisos == []
    assert leida.perfiles == conf.perfiles
    assert leida.perfil_activo == "Código" and leida.monitores == {"mon-A": None, "mon-B": "Oscuro"}


def test_el_archivo_es_json_legible_con_version_1(tmp_path, conf):
    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert datos["version"] == 1 and [p["nombre"] for p in datos["perfiles"]] == ["Oscuro", "Código"]
    assert "Normal" not in [p["nombre"] for p in datos["perfiles"]]
    assert "Código" in ruta.read_text(encoding="utf-8")  # sin escapes ó


def test_escritura_atomica_no_deja_temporales_ni_pisa_el_archivo_si_falla(tmp_path, conf, monkeypatch):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    antes = ruta.read_bytes()

    def falla(*_):
        raise OSError("disco lleno")

    monkeypatch.setattr(perfiles.os, "replace", falla)
    conf.guardar(Perfil("Nuevo", Ajuste()))
    with pytest.raises(OSError):
        perfiles.guardar_en(conf, ruta)
    assert ruta.read_bytes() == antes
    assert [p.name for p in tmp_path.iterdir() if p.name != "copias"] == ["config.json"]
    assert not list((tmp_path / "copias").glob("*"))  # ni la copia a medias


def test_sin_archivo_arranca_con_normal_sin_avisos(tmp_path):
    c, avisos = perfiles.cargar(tmp_path / "no_existe.json")
    assert c.nombres() == [NORMAL] and avisos == []


def _cargar_texto(tmp_path, texto):
    ruta = tmp_path / "config.json"
    ruta.write_text(texto, encoding="utf-8")
    return ruta, *perfiles.cargar(ruta)


def _perfil_json(**cambios):
    d = {"nombre": "P", "vinculado": True,
         "canales": {c: {"brillo": 0, "contraste": 0, "gamma": 1.2} for c in "rgb"}, "temperatura": 6500}
    d.update(cambios)
    return {"version": 1, "perfiles": [d], "perfil_activo": "P", "monitores": {}}


@pytest.mark.parametrize("texto", [
    "esto no es json",
    "[]",
    '{"version": 0}',
    '{"version": "1"}',
    '{"version": true}',
    '{}',
    json.dumps({"version": 1, "perfiles": "no"}),
    json.dumps(_perfil_json(canales={"r": {}})),
    json.dumps(_perfil_json(nombre=5)),
    json.dumps(_perfil_json(vinculado="sí")),
    json.dumps(_perfil_json(temperatura="caliente")),
    json.dumps(_perfil_json(canales={c: {"gamma": 9.0} for c in "rgb"})),  # fuera de rango
    json.dumps(_perfil_json(temperatura=100000)),
    json.dumps(_perfil_json(canales={c: {"brillo": -100, "gamma": 0.5} for c in "rgb"})),  # ilegible
    json.dumps(_perfil_json(temperatura=3300, canales={c: {"brillo": -45} for c in "rgb"})),  # límite de Windows
    json.dumps(_perfil_json(nombre="Normal")),
    json.dumps({**_perfil_json(), "perfiles": [_perfil_json()["perfiles"][0]] * 2}),  # repetido
    '{"version": 1, "perfiles": [{"nombre": "P", "canales": {"r": {"gamma": NaN}, "g": {}, "b": {}}}]}',
])
def test_archivo_danado_se_aparta_y_se_arranca_con_normal(tmp_path, texto):
    ruta, conf, avisos = _cargar_texto(tmp_path, texto)
    assert conf.nombres() == [NORMAL] and conf.perfil_activo == NORMAL
    assert len(avisos) == 1 and "no era válida" in avisos[0] and "dañado" in avisos[0]
    assert not ruta.exists()
    copias = [p.name for p in tmp_path.iterdir()]
    assert len(copias) == 1 and copias[0].startswith("config.dañado-") and copias[0].endswith(".json")
    assert (tmp_path / copias[0]).read_text(encoding="utf-8") == texto  # el original se conserva


def test_dos_archivos_danados_no_se_pisan(tmp_path):
    for _ in range(2):
        _cargar_texto(tmp_path, "roto")
    assert len(list(tmp_path.glob("config.dañado-*.json"))) == 2


def test_perfil_activo_y_fijo_inexistentes_se_arreglan_sin_danar(tmp_path):
    d = _perfil_json()
    d["perfil_activo"] = "Borrado"
    d["monitores"] = {"m": {"asignacion": "fijo", "perfil": "Borrado"}, "n": {"asignacion": "activo"}}
    _, conf, avisos = _cargar_texto(tmp_path, json.dumps(d))
    assert avisos == [] and conf.perfil_activo == NORMAL
    assert conf.monitores == {"m": None, "n": None}


def test_perfil_vinculado_con_canales_distintos_se_unifica(tmp_path):
    d = _perfil_json()
    d["perfiles"][0]["canales"]["g"]["gamma"] = 2.0
    _, conf, avisos = _cargar_texto(tmp_path, json.dumps(d))
    assert avisos == [] and conf.obtener("P").ajuste.g.gamma == 1.2


def test_la_carpeta_por_defecto_es_appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert perfiles.ruta_config() == tmp_path / "Vislumbra" / "config.json"
    assert not (tmp_path / "Vislumbra").exists()  # no se crea hasta guardar
    monkeypatch.delenv("APPDATA")
    assert perfiles.ruta_config().parts[-2:] == ("Vislumbra", "config.json")


# --- Programas asociados ------------------------------------------------------------------------------------
def test_asociar_normaliza_el_programa_y_reemplaza_el_anterior(conf):
    a = conf.asociar(r"C:\Juegos\Juego.EXE", "oscuro")
    assert a.exe == "juego.exe" and a.perfil == "Oscuro"
    conf.asociar("juego", "Código")
    assert [(x.exe, x.perfil) for x in conf.programas] == [("juego.exe", "Código")]
    with pytest.raises(PerfilNoEncontrado):
        conf.asociar("otro.exe", "Nada")
    with pytest.raises(ErrorPerfil, match=".exe"):
        conf.asociar("juego.bat", "Oscuro")
    conf.desasociar("JUEGO.exe")
    assert conf.programas == []


def test_renombrar_y_borrar_arreglan_los_programas(conf):
    conf.asociar("a.exe", "Oscuro")
    conf.asociar("b.exe", "Código")
    conf.renombrar("Oscuro", "Noche")
    assert {x.exe: x.perfil for x in conf.programas} == {"a.exe": "Noche", "b.exe": "Código"}
    conf.borrar("Código")
    assert {x.exe: x.perfil for x in conf.programas} == {"a.exe": "Noche"}


def test_los_programas_se_guardan_y_leen_de_ida_y_vuelta(tmp_path, conf):
    conf.asociar("juego.exe", "Oscuro")
    conf.asociar("otro.exe", "Normal")
    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    leida, avisos = perfiles.cargar(ruta)
    assert avisos == [] and leida.programas == conf.programas
    assert json.loads(ruta.read_text(encoding="utf-8"))["version"] == 1  # el formato no cambia de versión


def test_un_archivo_sin_programas_se_lee_igual_que_antes(tmp_path, conf):
    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos.pop("programas")
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert avisos == [] and leida.programas == []


def test_programas_con_datos_malos(tmp_path):
    base = _perfil_json()
    for malo in (["no es un dict"], [{"exe": 5, "perfil": "P"}], [{"exe": "x.bat", "perfil": "P"}], "texto"):
        ruta = tmp_path / "c.json"
        ruta.write_text(json.dumps({**base, "programas": malo}), encoding="utf-8")
        conf, avisos = perfiles.cargar(ruta)
        assert len(avisos) == 1 and conf.nombres() == [NORMAL]  # archivo dañado: se aparta
        for f in tmp_path.glob("config.da*"):
            f.unlink()


def test_programas_con_perfil_inexistente_o_repetidos_se_ignoran_sin_danar(tmp_path):
    base = _perfil_json()
    base["programas"] = [
        {"exe": "a.exe", "perfil": "P"}, {"exe": "A.EXE", "perfil": "Normal"},
        {"exe": "b.exe", "perfil": "Borrado"}, {"exe": r"C:\carpeta\c.exe", "perfil": "normal"},
    ]
    ruta = tmp_path / "c.json"
    ruta.write_text(json.dumps(base), encoding="utf-8")
    conf, avisos = perfiles.cargar(ruta)
    assert avisos == [] and [(x.exe, x.perfil) for x in conf.programas] == [("a.exe", "P"), ("c.exe", "Normal")]


def test_el_alcance_se_guarda_y_se_lee_y_lo_desconocido_cae_al_perfil_activo(tmp_path, conf):
    conf.asociar("a.exe", "Oscuro")
    conf.asociar("b.exe", "Código", "ventana")
    conf.asociar("c.exe", "Normal", "monitor:CLAVE-1")
    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    leida, _ = perfiles.cargar(ruta)
    assert [(x.exe, x.alcance) for x in leida.programas] == [("a.exe", "activo"), ("b.exe", "ventana"), ("c.exe", "monitor:CLAVE-1")]
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["programas"][1]["alcance"] = "algo raro"
    del datos["programas"][0]["alcance"]  # un archivo anterior a esta versión
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert avisos == [] and [x.alcance for x in leida.programas] == ["activo", "activo", "monitor:CLAVE-1"]


# --- Atajos de teclado en config.json -----------------------------------------------------------------------------------
def test_los_atajos_se_guardan_y_se_leen_de_ida_y_vuelta(tmp_path, conf):
    from vislumbra.atajos import parsear

    conf.atajos.asignar_accion("preciso", parsear("Ctrl+Alt+M"))
    conf.atajos.asignar_perfil("Oscuro", parsear("Ctrl+Alt+2"))
    conf.atajos.asignar_perfil("Normal", parsear("Ctrl+Alt+1"))
    conf.atajos.aviso = "sonido"
    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    leida, avisos = perfiles.cargar(ruta)
    assert avisos == [] and leida.atajos == conf.atajos
    assert json.loads(ruta.read_text(encoding="utf-8"))["version"] == 1
    assert json.loads(ruta.read_text(encoding="utf-8"))["atajos"]["perfiles"] == {"Oscuro": "Ctrl+Alt+2", "Normal": "Ctrl+Alt+1"}


def test_un_archivo_sin_atajos_usa_los_valores_por_defecto_sin_avisos(tmp_path, conf):
    from vislumbra.atajos import Atajos

    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos.pop("atajos")
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert avisos == [] and leida.atajos == Atajos.por_defecto()


def test_un_atajo_malo_no_estropea_el_archivo_y_se_avisa(tmp_path, conf):
    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["atajos"]["acciones"]["siguiente"] = "Shift+P"
    datos["atajos"]["perfiles"] = {"Oscuro": "Ctrl+Alt+2", "Borrado": "Ctrl+Alt+3"}
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert len(avisos) == 1 and "Mayús sola" in avisos[0]
    assert leida.nombres() == [NORMAL, "Oscuro", "Código"]  # el archivo no se apartó
    assert leida.atajos.acciones["siguiente"] is None and list(leida.atajos.perfiles) == ["Oscuro"]
    assert list(tmp_path.glob("config.da*")) == []


def test_un_campo_atajos_ilegible_vuelve_a_los_valores_por_defecto_con_aviso(tmp_path, conf):
    from vislumbra.atajos import Atajos

    ruta = perfiles.guardar_en(conf, tmp_path / "c.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["atajos"] = "esto no es un diccionario"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert len(avisos) == 1 and leida.atajos == Atajos.por_defecto()


def test_renombrar_mueve_el_atajo_de_perfil_y_borrar_lo_quita(conf):
    from vislumbra.atajos import parsear

    conf.atajos.asignar_perfil("Oscuro", parsear("Ctrl+Alt+2"))
    conf.atajos.asignar_perfil("Código", parsear("Ctrl+Alt+3"))
    conf.renombrar("Oscuro", "Noche")
    assert conf.atajos.perfiles["Noche"].texto() == "Ctrl+Alt+2" and "Oscuro" not in conf.atajos.perfiles
    conf.borrar("Código")
    assert list(conf.atajos.perfiles) == ["Noche"]


# --- Ajustes: comprobar actualizaciones al abrir (fase 7) -------------------------------------------------
def test_la_casilla_de_actualizaciones_va_desmarcada_y_se_guarda_de_ida_y_vuelta(tmp_path, conf):
    assert conf.actualizaciones_al_abrir is False
    ruta = tmp_path / "config.json"
    conf.actualizaciones_al_abrir = True
    perfiles.guardar_en(conf, ruta)
    assert json.loads(ruta.read_text(encoding="utf-8"))["ajustes"] == {"actualizaciones_al_abrir": True, "apagado_multiple": False, "tamano_interfaz": 100}
    leida, avisos = perfiles.cargar(ruta)
    assert leida.actualizaciones_al_abrir is True and avisos == []


def test_un_archivo_sin_ajustes_sigue_en_la_version_1_y_deja_la_casilla_desmarcada(tmp_path, conf):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    del datos["ajustes"]
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert datos["version"] == perfiles.VERSION == 1
    assert leida.actualizaciones_al_abrir is False and avisos == []


@pytest.mark.parametrize("ajustes", ["si", 1, [True], {"actualizaciones_al_abrir": "true"}, {"actualizaciones_al_abrir": 1}])
def test_unos_ajustes_ilegibles_se_ignoran_con_aviso_y_no_dañan_el_archivo(tmp_path, conf, ajustes):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["ajustes"] = ajustes
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert leida.actualizaciones_al_abrir is False and any("ajustes" in a for a in avisos)
    assert leida.nombres() == conf.nombres()


def test_una_version_anterior_de_la_app_ignora_el_campo_nuevo(conf):
    datos = conf.a_json()
    assert "ajustes" in datos
    # una app que no conozca «ajustes» solo lee las claves que sabe: el resto del archivo no cambia
    assert {"version", "perfiles", "perfil_activo", "programas", "atajos", "monitores"} <= set(datos)


def test_el_atajo_de_apagado_multiple_va_desmarcado_y_se_guarda_de_ida_y_vuelta(tmp_path, conf):
    assert conf.apagado_multiple is False
    ruta = tmp_path / "config.json"
    conf.apagado_multiple = True
    perfiles.guardar_en(conf, ruta)
    assert json.loads(ruta.read_text(encoding="utf-8"))["ajustes"]["apagado_multiple"] is True
    leida, avisos = perfiles.cargar(ruta)
    assert leida.apagado_multiple is True and avisos == []


def test_un_archivo_con_ajustes_viejos_deja_el_apagado_multiple_desmarcado(tmp_path, conf):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["ajustes"] = {"actualizaciones_al_abrir": True}  # como lo escribió una versión anterior
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert leida.apagado_multiple is False and leida.actualizaciones_al_abrir is True and avisos == []


def test_los_nombres_y_lugares_de_los_monitores_se_guardan_de_ida_y_vuelta(tmp_path, conf):
    ruta = tmp_path / "config.json"
    conf.monitores_visibles = {"clave-a": {"numero": 2, "nombre": "Principal"}, "clave-b": {"numero": 1, "nombre": ""}}
    perfiles.guardar_en(conf, ruta)
    leida, avisos = perfiles.cargar(ruta)
    assert leida.monitores_visibles == conf.monitores_visibles and avisos == []


def test_un_archivo_sin_nombres_de_monitores_sigue_valiendo_y_lo_ilegible_se_ignora(tmp_path, conf):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    del datos["monitores_visibles"]
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert leida.monitores_visibles == {} and avisos == []
    datos["monitores_visibles"] = {"ok": {"numero": 3, "nombre": "TV"}, "mal": {"numero": "uno"}, "peor": 7, "largo": {"numero": 4, "nombre": "x" * 80}}
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert set(leida.monitores_visibles) == {"ok", "largo"} and len(leida.monitores_visibles["largo"]["nombre"]) == perfiles.MAX_NOMBRE_MONITOR
    assert len(avisos) == 2


# --- Tamaño de la interfaz (fase 10, etapa 3) -----------------------------------------------------------------
def test_el_tamano_de_la_interfaz_va_al_100_y_se_guarda_de_ida_y_vuelta(tmp_path, conf):
    assert conf.tamano_interfaz == 100
    ruta = tmp_path / "config.json"
    conf.tamano_interfaz = 150
    perfiles.guardar_en(conf, ruta)
    leida, avisos = perfiles.cargar(ruta)
    assert leida.tamano_interfaz == 150 and avisos == []


@pytest.mark.parametrize("valor", [70, 93, 300])
def test_cualquier_tamano_del_rango_se_lee(tmp_path, conf, valor):
    ruta = tmp_path / "config.json"
    conf.tamano_interfaz = valor
    perfiles.guardar_en(conf, ruta)
    leida, avisos = perfiles.cargar(ruta)
    assert leida.tamano_interfaz == valor and avisos == []


def test_un_archivo_sin_tamano_de_interfaz_se_lee_igual(tmp_path, conf):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["ajustes"] = {"actualizaciones_al_abrir": True, "apagado_multiple": True}  # como lo escribió la 1.3.0
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert leida.tamano_interfaz == 100 and leida.apagado_multiple is True and leida.actualizaciones_al_abrir is True and avisos == []


@pytest.mark.parametrize("valor", [69, 301, "150", True, None, 125.5])
def test_un_tamano_de_interfaz_no_valido_se_ignora_con_aviso_sin_perder_el_resto(tmp_path, conf, valor):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(conf, ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["ajustes"] = {"actualizaciones_al_abrir": True, "apagado_multiple": True, "tamano_interfaz": valor}
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leida, avisos = perfiles.cargar(ruta)
    assert leida.tamano_interfaz == 100 and leida.apagado_multiple is True and any("tamaño de la interfaz" in a for a in avisos)


# --- Versiones y migraciones (etapa 1, idea 4) ------------------------------------------------------------------
# Los archivos de ``tests/datos`` son «lo que escribía una versión anterior»: se obtuvieron quitando de la salida actual lo que
# esa versión aún no guardaba (atajos, nombres de monitores, tamaño de la interfaz…). Si cambia el formato, se añaden aquí.
DATOS = __import__("pathlib").Path(__file__).parent / "datos"


@pytest.mark.parametrize("nombre", sorted(p.name for p in DATOS.glob("config_v*.json")))
def test_los_archivos_de_versiones_anteriores_se_siguen_leyendo(tmp_path, nombre):
    ruta = tmp_path / "config.json"
    ruta.write_bytes((DATOS / nombre).read_bytes())
    conf, avisos = perfiles.cargar(ruta)
    assert avisos == []
    assert conf.nombres() == [NORMAL, "Oscuro", "Código"] and conf.perfil_activo == "Oscuro"
    assert conf.monitores == {"monitor-uno": None, "monitor-dos": "Código"}
    assert conf.obtener("Código").vinculado is False and conf.obtener("Código").ajuste.temperatura == 6000
    assert ruta.read_bytes() == (DATOS / nombre).read_bytes()  # leer no reescribe


def test_lo_que_no_trae_un_archivo_antiguo_toma_su_valor_por_defecto(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_bytes((DATOS / "config_v1_basica.json").read_bytes())
    conf, _ = perfiles.cargar(ruta)
    assert conf.programas == [] and conf.tamano_interfaz == 100 and conf.actualizaciones_al_abrir is False
    assert conf.monitores_visibles == {}


def test_la_completa_trae_todo(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_bytes((DATOS / "config_v1_completa.json").read_bytes())
    conf, avisos = perfiles.cargar(ruta)
    assert avisos == [] and conf.tamano_interfaz == 125 and conf.actualizaciones_al_abrir and conf.apagado_multiple
    assert [a.exe for a in conf.programas] == ["juego.exe"] and conf.monitores_visibles["monitor-uno"]["numero"] == 1


def test_una_version_futura_no_se_destruye_ni_se_toma_por_dañada(tmp_path):
    texto = json.dumps({"version": 7, "cosa_nueva": {"x": 1}})
    ruta, conf, avisos = _cargar_texto(tmp_path, texto)
    assert conf.nombres() == [NORMAL]
    assert len(avisos) == 1 and "más nueva" in avisos[0] and "formato 7" in avisos[0] and "dañad" not in avisos[0]
    nombres = [p.name for p in tmp_path.iterdir()]
    assert len(nombres) == 1 and nombres[0].startswith("config.versión-7-")
    assert (tmp_path / nombres[0]).read_text(encoding="utf-8") == texto  # intacto, para poder volver a esa versión


def test_una_version_futura_no_se_sustituye_por_una_copia_vieja(tmp_path):
    perfiles.guardar_en(_conf_con("Viejo"), tmp_path / "config.json")
    perfiles.guardar_en(_conf_con("Viejo2"), tmp_path / "config.json")  # deja una copia válida
    (tmp_path / "config.json").write_text(json.dumps({"version": 9}), encoding="utf-8")
    conf, avisos = perfiles.cargar(tmp_path / "config.json")
    assert conf.nombres() == [NORMAL] and "recuper" not in avisos[0]


def _conf_con(nombre):
    c = Configuracion()
    c.guardar(Perfil(nombre, Ajuste.uniforme(0.0, 7.5, 1.7)))
    return c


def test_las_migraciones_se_encadenan_en_orden_sin_tocar_el_original(monkeypatch):
    llamadas = []

    def v1_a_v2(d):
        llamadas.append(1)
        d = dict(d)
        d["perfil_activo"] = d.pop("activo_antiguo")
        return d

    def v2_a_v3(d):
        llamadas.append(2)
        return d

    monkeypatch.setattr(perfiles, "VERSION", 3)
    monkeypatch.setattr(perfiles, "MIGRACIONES", {1: v1_a_v2, 2: v2_a_v3})
    original = {"version": 1, "perfiles": [], "activo_antiguo": "Normal"}
    nuevo = perfiles.migrar(original)
    assert llamadas == [1, 2] and nuevo["version"] == 3 and nuevo["perfil_activo"] == "Normal"
    assert original == {"version": 1, "perfiles": [], "activo_antiguo": "Normal"}  # el original no se modifica
    assert Configuracion.de_json(original).perfil_activo == NORMAL


def test_si_falta_un_paso_de_migracion_el_archivo_se_aparta_como_dañado(tmp_path, monkeypatch):
    monkeypatch.setattr(perfiles, "VERSION", 2)
    monkeypatch.setattr(perfiles, "MIGRACIONES", {})
    ruta, conf, avisos = _cargar_texto(tmp_path, json.dumps({"version": 1, "perfiles": []}))
    assert conf.nombres() == [NORMAL] and "no se sabe leer la versión 1" in avisos[0] and "dañado" in avisos[0]


def test_una_migracion_que_falla_no_rompe_el_arranque(tmp_path, monkeypatch):
    def rota(d):
        raise KeyError("falta algo")

    monkeypatch.setattr(perfiles, "VERSION", 2)
    monkeypatch.setattr(perfiles, "MIGRACIONES", {1: rota})
    ruta, conf, avisos = _cargar_texto(tmp_path, json.dumps({"version": 1, "perfiles": []}))
    assert conf.nombres() == [NORMAL] and "falló la migración" in avisos[0] and "dañado" in avisos[0]


def _bloquear(monkeypatch, nombre):
    from pathlib import Path

    abrir, leer = Path.open, Path.read_text

    def falla(self, real, args, kw):
        if self.name == nombre:
            raise PermissionError("en uso")
        return real(self, *args, **kw)

    monkeypatch.setattr(Path, "open", lambda self, *a, **k: falla(self, abrir, a, k))
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: falla(self, leer, a, k))


def test_un_config_que_no_se_puede_leer_no_se_da_por_danado(tmp_path, monkeypatch):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(perfiles.Configuracion(), ruta)
    antes = ruta.read_bytes()
    _bloquear(monkeypatch, "config.json")
    conf, avisos = perfiles.cargar(ruta)
    monkeypatch.undo()
    assert conf.no_guardar and avisos
    assert str(tmp_path) not in avisos[0]  # el aviso puede acabar en una captura: sin rutas
    assert ruta.read_bytes() == antes and not list(tmp_path.glob("config.dañado*"))


@pytest.mark.parametrize("texto", [
    '{"version": 1, "perfiles": [{"nombre": "X", "canales": {"r": {"brillo": ' + "9" * 400 + ', "contraste": 0, "gamma": 1}}}]}',
    "[" * 200000,
    json.dumps(perfiles.Configuracion().a_json()) + " " * 1_100_000,  # válido pero desmesurado
])
def test_un_contenido_raro_no_impide_abrir(tmp_path, texto):
    ruta = tmp_path / "config.json"
    ruta.write_text(texto, encoding="utf-8")
    conf, avisos = perfiles.cargar(ruta)
    assert conf.perfiles == [] and avisos and list(tmp_path.glob("config.dañado*"))


def test_un_config_con_bom_se_lee(tmp_path):
    ruta = tmp_path / "config.json"
    perfiles.guardar_en(perfiles.Configuracion(), ruta)
    ruta.write_bytes(b"\xef\xbb\xbf" + ruta.read_bytes())
    conf, avisos = perfiles.cargar(ruta)
    assert avisos == [] and ruta.exists() and not list(tmp_path.glob("config.dañado*"))
