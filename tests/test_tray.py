# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.tray``: solo las funciones puras y la construcción (sin mostrar el icono)."""

from dataclasses import replace

import pytest

from vislumbra import tray
from vislumbra.tray import Bandeja, InfoBandeja, ItemMenu

INFO = InfoBandeja(
    activo_on=True, perfil_activo="Oscuro", perfiles=("Normal", "Oscuro", "Código"), ab=False,
    grupos=(("Oscuro", (1, 2)), ("Código", (3,))),
)


def textos(menu):
    return [i.texto for i in menu if not i.separador]


def test_el_menu_tiene_las_entradas_del_plan():
    menu = tray.construir_menu(INFO)
    assert textos(menu) == [
        "Mostrar panel", "Activo", "Perfil activo", "Normal", "Oscuro", "Código", "Siguiente perfil", "Comparar (A/B)", "Programas…", "Atajos…", "Iniciar con Windows", "Ajustes…",
        "Salir (restaura la pantalla)",
    ]
    assert sum(i.separador for i in menu) == 2


def test_el_clic_izquierdo_es_mostrar_u_ocultar_y_solo_hay_un_predeterminado():
    menu = tray.construir_menu(INFO)
    assert [i.accion for i in menu if i.predeterminado] == [tray.MOSTRAR_OCULTAR]


def test_activo_y_ab_reflejan_el_estado():
    por_texto = {i.texto: i for i in tray.construir_menu(INFO)}
    assert por_texto["Activo"].marcado is True and por_texto["Comparar (A/B)"].marcado is False
    apagado = InfoBandeja(activo_on=False, ab=True, perfiles=("Normal",))
    por_texto = {i.texto: i for i in tray.construir_menu(apagado)}
    assert por_texto["Activo"].marcado is False and por_texto["Comparar (A/B)"].marcado is True


def test_la_lista_de_perfiles_es_plana_bajo_una_cabecera_gris():
    menu = tray.construir_menu(INFO)
    i = next(n for n, it in enumerate(menu) if it.texto == "Perfil activo")
    assert menu[i].habilitado is False and menu[i].accion is None and menu[i].hijos is None
    perfiles = menu[i + 1:i + 4]
    assert [h.texto for h in perfiles] == ["Normal", "Oscuro", "Código"]
    assert [h.marcado for h in perfiles] == [False, True, False]
    assert all(h.accion == tray.PERFIL and h.argumento == h.texto for h in perfiles)
    assert all(it.hijos is None for it in menu)  # sin submenús


def test_un_nombre_de_perfil_raro_se_envia_tal_cual():
    info = InfoBandeja(perfiles=("Normal", "Mi «perfil» & más"), perfil_activo="Normal")
    perfil = next(i for i in tray.construir_menu(info) if i.texto == "Mi «perfil» & más")
    assert perfil.argumento == "Mi «perfil» & más"


def test_texto_emergente_como_en_el_plan():
    assert tray.texto_emergente(INFO) == "Vislumbra · activo · Oscuro (1, 2) · Código (3)"
    assert tray.texto_emergente(InfoBandeja(activo_on=False)) == "Vislumbra · desactivado"
    assert tray.texto_emergente(InfoBandeja(ab=True, grupos=(("Normal", (1,)),))) == "Vislumbra · A/B: pantalla original · Normal (1)"


def test_texto_emergente_largo_se_recorta():
    info = InfoBandeja(grupos=tuple((f"Perfil con un nombre bastante largo {n}", (n,)) for n in range(1, 9)))
    texto = tray.texto_emergente(info)
    assert len(texto) <= tray.LIMITE_TEXTO_EMERGENTE and texto.endswith("…")


def test_cargar_icono_activo_e_inactivo():
    a, i = tray.cargar_icono(True), tray.cargar_icono(False)
    assert a.size == i.size == (64, 64) and a.mode == i.mode == "RGBA"
    assert a.tobytes() != i.tobytes()


def test_si_faltan_los_iconos_hay_uno_de_respaldo(monkeypatch, tmp_path):
    monkeypatch.setattr(tray, "ICONOS", tmp_path)
    assert tray.cargar_icono(True).size == (64, 64)


def test_la_bandeja_traduce_el_menu_y_envia_las_acciones():
    recibidas = []
    b = Bandeja(lambda accion, arg: recibidas.append((accion, arg)), lambda: INFO)
    items = [b._convertir(i) for i in tray.construir_menu(INFO)]
    assert len(items) == 15
    por_texto = {getattr(i, "text", None): i for i in items}
    por_texto["Siguiente perfil"](b.icono)  # un MenuItem se invoca con el icono
    por_texto["Activo"](b.icono)
    assert recibidas == [(tray.SIGUIENTE, None), (tray.ALTERNAR_ACTIVO, None)]
    assert por_texto["Perfil activo"].enabled is False  # cabecera de sección, no se puede pulsar
    por_texto["Código"](b.icono)
    assert recibidas[-1] == (tray.PERFIL, "Código")
    assert b.icono.title == "Vislumbra · activo · Oscuro (1, 2) · Código (3)"


def test_detener_y_avisar_sin_haber_iniciado_no_fallan():
    b = Bandeja(lambda *a: None, lambda: INFO)
    b.avisar("Título", "Mensaje")
    b.detener()


def test_iniciar_con_windows_refleja_el_estado_y_envia_su_accion():
    por_texto = {i.texto: i for i in tray.construir_menu(INFO)}
    assert por_texto["Iniciar con Windows"].marcado is False and por_texto["Iniciar con Windows"].accion == tray.ARRANQUE
    activado = InfoBandeja(arranque=True, perfiles=("Normal",))
    assert {i.texto: i for i in tray.construir_menu(activado)}["Iniciar con Windows"].marcado is True


def test_el_menu_muestra_la_combinacion_a_la_derecha_de_cada_accion():
    info = InfoBandeja(
        perfiles=("Normal", "Oscuro"), perfil_activo="Normal",
        atajos={("accion", "siguiente"): "Ctrl+Alt+P", ("accion", "comparar"): "Ctrl+Alt+B", ("accion", "panel"): "Ctrl+Alt+Mayús+V",
                ("accion", "activo"): "Ctrl+Alt+V", ("perfil", "Oscuro"): "Ctrl+Alt+2"},
    )
    por_texto = {i.texto: i for i in tray.construir_menu(info)}
    assert por_texto["Siguiente perfil"].atajo == "Ctrl+Alt+P" and por_texto["Comparar (A/B)"].atajo == "Ctrl+Alt+B"
    assert por_texto["Mostrar panel"].atajo == "Ctrl+Alt+Mayús+V" and por_texto["Activo"].atajo == "Ctrl+Alt+V"
    assert por_texto["Oscuro"].atajo == "Ctrl+Alt+2" and por_texto["Normal"].atajo is None
    assert por_texto["Salir (restaura la pantalla)"].atajo is None and por_texto["Atajos…"].atajo is None


def test_sin_atajos_el_menu_no_muestra_combinaciones(tmp_path):
    assert all(i.atajo is None for i in tray.construir_menu(InfoBandeja()))


def test_la_bandeja_separa_el_texto_y_la_combinacion_con_un_tabulador():
    info = InfoBandeja(atajos={("accion", "siguiente"): "Ctrl+Alt+P"})
    b = Bandeja(lambda *a: None, lambda: info)
    items = {getattr(i, "text", None): i for i in (b._convertir(m) for m in tray.construir_menu(info))}
    assert "Siguiente perfil\tCtrl+Alt+P" in items and "Comparar (A/B)" in items


def test_el_menu_tiene_una_entrada_de_ajustes_antes_de_salir():
    menu = tray.construir_menu(tray.InfoBandeja())
    nombres = [i.texto for i in menu if not i.separador]
    assert nombres[-2:] == ["Ajustes…", "Salir (restaura la pantalla)"]
    por_texto = {i.texto: i for i in menu}
    assert por_texto["Ajustes…"].accion == tray.AJUSTES and por_texto["Ajustes…"].atajo is None


def test_con_version_nueva_el_menu_la_ofrece_arriba_y_el_texto_emergente_la_dice():
    sin = tray.construir_menu(tray.InfoBandeja())
    con = tray.construir_menu(tray.InfoBandeja(actualizacion="1.2.0"))
    assert con[0].texto == "Hay una versión nueva: 1.2.0…" and con[0].accion == tray.ACTUALIZACION
    assert con[1].separador and con[2:] == sin  # lo demás no cambia
    assert "versión nueva 1.2.0" in tray.texto_emergente(tray.InfoBandeja(actualizacion="1.2.0"))
    assert "versión nueva" in tray.texto_emergente(tray.InfoBandeja(actualizacion="1.2.0", activo_on=False))
    assert "versión nueva" not in tray.texto_emergente(tray.InfoBandeja())
    assert len(tray.texto_emergente(tray.InfoBandeja(actualizacion="1.2.0", grupos=(("Perfil con un nombre largo", (1, 2, 3)),) * 4))) <= tray.LIMITE_TEXTO_EMERGENTE


def test_el_menu_ofrece_partir_de_la_neutra_solo_si_hay_rampas_ajenas():
    assert not any(i.accion == tray.PARTIR_NEUTRA for i in tray.construir_menu(INFO))
    uno = next(i for i in tray.construir_menu(replace(INFO, rampas_ajenas=1)) if i.accion == tray.PARTIR_NEUTRA)
    assert "1 monitor con otra rampa" in uno.texto
    dos = next(i for i in tray.construir_menu(replace(INFO, rampas_ajenas=2)) if i.accion == tray.PARTIR_NEUTRA)
    assert "2 monitores con otra rampa" in dos.texto
