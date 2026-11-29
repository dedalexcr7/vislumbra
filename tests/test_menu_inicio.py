# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.menu_inicio``. Siempre en una carpeta temporal: nunca tocan el menú Inicio real."""

import sys
from pathlib import Path

from vislumbra import arranque, menu_inicio


def test_la_carpeta_por_defecto_es_la_de_programas_del_menu_inicio(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    c = menu_inicio.carpeta_programas()
    assert c == tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    assert menu_inicio.ruta_acceso() == c / "Vislumbra.lnk"
    assert c != arranque.carpeta_inicio() and not c.exists()  # no es la carpeta de arranque y consultar no crea nada


def test_sin_acceso_directo_no_esta_activado_y_borrar_no_falla(tmp_path):
    assert menu_inicio.esta_activado(tmp_path) is False
    menu_inicio.desactivar(tmp_path)


def test_activar_crea_el_acceso_con_destino_e_icono_y_desactivar_lo_borra(tmp_path):
    carpeta = tmp_path / "Programs"  # no existe: se crea
    ruta = menu_inicio.activar(carpeta, (sys.executable, "-m vislumbra", str(tmp_path), f"{menu_inicio.ICONO},0"))
    assert ruta == carpeta / "Vislumbra.lnk" and menu_inicio.esta_activado(carpeta)
    programa, argumentos, trabajo = arranque.leer_destino(carpeta)  # lee un .lnk cualquiera de esa carpeta
    assert Path(programa) == Path(sys.executable) and argumentos == "-m vislumbra" and Path(trabajo) == tmp_path
    menu_inicio.desactivar(carpeta)
    assert not menu_inicio.esta_activado(carpeta) and list(carpeta.iterdir()) == []


def test_el_destino_por_defecto_abre_el_panel_sin_oculto_y_con_el_icono_de_la_app(monkeypatch):
    programa, argumentos, trabajo, icono = menu_inicio.destino_por_defecto()
    assert "--oculto" not in argumentos  # a diferencia de «Iniciar con Windows», aquí se abre el panel
    assert Path(programa).exists() and Path(trabajo).is_dir() and icono.endswith(",0")
    assert menu_inicio.ICONO.is_file()


def test_empaquetada_el_destino_es_el_propio_exe_con_su_icono(monkeypatch, tmp_path):
    exe = tmp_path / "Vislumbra" / "Vislumbra.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert menu_inicio.destino_por_defecto() == (str(exe), "", str(exe.parent), f"{exe},0")
