# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``vislumbra.instalacion`` (¿puede la app actualizarse sola donde está?). Solo carpetas temporales."""

import sys
from collections import namedtuple
from pathlib import Path

import pytest

from vislumbra import instalacion as ins


@pytest.fixture
def carpeta(tmp_path):
    c = tmp_path / "Descargas ñ" / "Vislumbra"
    (c / "_internal").mkdir(parents=True)
    (c / "Vislumbra.exe").write_bytes(b"MZ" + b"\0" * 1000)
    (c / "Actualizador.exe").write_bytes(b"MZ" + b"\0" * 1000)
    (c / "_internal" / "x.bin").write_bytes(b"\0" * 5000)
    return c


def hecha(carpeta, tmp_path):
    return ins.Instalacion(carpeta, "Vislumbra.exe", tmp_path / "temp")


def test_no_se_detecta_instalacion_si_no_es_el_exe(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    i = ins.detectar()
    assert i.carpeta is None and "versión .exe" in i.motivo_no_disponible()


def test_se_detecta_la_carpeta_del_exe(monkeypatch, tmp_path):
    exe = tmp_path / "App" / "Vislumbra.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    i = ins.detectar()
    assert i.carpeta == exe.parent and i.exe == "Vislumbra.exe" and i.ayudante == exe.parent / "Actualizador.exe"
    assert i.temporal.name == "Vislumbra-actualizacion"


def test_con_todo_en_orden_se_puede_actualizar(carpeta, tmp_path):
    assert hecha(carpeta, tmp_path).motivo_no_disponible() is None


def test_sin_el_ayudante_no_se_puede(carpeta, tmp_path):
    (carpeta / "Actualizador.exe").unlink()
    assert "Actualizador.exe" in hecha(carpeta, tmp_path).motivo_no_disponible()


def test_una_carpeta_que_no_se_puede_escribir_no_vale(carpeta, tmp_path, monkeypatch):
    monkeypatch.setattr(ins, "escribible", lambda c: c != carpeta)
    assert "no permite escribir" in hecha(carpeta, tmp_path).motivo_no_disponible()


def test_si_no_se_puede_hacer_la_copia_de_seguridad_junto_a_la_carpeta_tampoco(carpeta, tmp_path, monkeypatch):
    monkeypatch.setattr(ins, "escribible", lambda c: c != carpeta.parent)
    assert "copia de seguridad" in hecha(carpeta, tmp_path).motivo_no_disponible()


def test_sin_espacio_libre_no_se_actualiza(carpeta, tmp_path, monkeypatch):
    Uso = namedtuple("Uso", "total used free")
    monkeypatch.setattr(ins.shutil, "disk_usage", lambda ruta: Uso(10**9, 10**9 - 100, 100))
    assert "espacio" in hecha(carpeta, tmp_path).motivo_no_disponible()


def test_escribible_comprueba_de_verdad_y_no_deja_restos(tmp_path):
    assert ins.escribible(tmp_path) is True
    assert list(tmp_path.iterdir()) == []
    assert ins.escribible(tmp_path / "no-existe") is False


def test_tamano_de_una_carpeta(carpeta):
    assert ins.tamano(carpeta) == 2 + 1000 + 2 + 1000 + 5000


def test_la_carpeta_temporal_aun_sin_crear_no_impide_medir_el_espacio(carpeta, tmp_path):
    i = ins.Instalacion(carpeta, "Vislumbra.exe", tmp_path / "no" / "existe" / "todavia")
    assert i.motivo_no_disponible() is None
    assert ins._existente(tmp_path / "no" / "existe" / "todavia") == tmp_path


# --- Comprobar que la instalación está completa (etapa 1, idea 15) ------------------------------------------------------------
def _completa(carpeta):
    (carpeta / "vislumbra-cli.exe").write_bytes(b"MZ-cli")
    iconos = carpeta / "_internal" / "assets" / "iconos"
    iconos.mkdir(parents=True)
    for n in ins.ICONOS:
        (iconos / n).write_bytes(b"png")
    return carpeta


def test_una_instalacion_completa_no_echa_nada_en_falta(carpeta):
    assert ins.faltantes(_completa(carpeta)) == []


def test_avisa_de_cada_ejecutable_que_falta(carpeta):
    _completa(carpeta)
    (carpeta / "Actualizador.exe").unlink()
    (carpeta / "vislumbra-cli.exe").unlink()
    assert ins.faltantes(carpeta) == ["Actualizador.exe", "vislumbra-cli.exe"]


def test_un_ejecutable_vacio_cuenta_como_ausente(carpeta):
    _completa(carpeta)
    (carpeta / "Actualizador.exe").write_bytes(b"")
    assert ins.faltantes(carpeta) == ["Actualizador.exe"]


def test_sin_internal_lo_dice(carpeta):
    import shutil

    shutil.rmtree(carpeta / "_internal")
    (carpeta / "vislumbra-cli.exe").write_bytes(b"MZ")
    assert ins.faltantes(carpeta) == ["la carpeta _internal"]


def test_avisa_de_los_iconos_que_faltan_resumiendo(carpeta):
    _completa(carpeta)
    iconos = carpeta / "_internal" / "assets" / "iconos"
    for n in ins.ICONOS[:5]:
        (iconos / n).unlink()
    (texto,) = ins.faltantes(carpeta)
    assert texto.startswith("5 icono(s) de _internal\\assets\\iconos (") and ins.ICONOS[0] in texto and texto.endswith("…)")
    assert "\x07" not in texto  # el «\a» sin escapar de una versión anterior del mensaje


def test_la_lista_de_iconos_coincide_con_los_que_trae_el_repositorio():
    from pathlib import Path

    reales = sorted(p.name for p in (Path(__file__).resolve().parents[1] / "assets" / "iconos").glob("*.png"))
    assert sorted(ins.ICONOS) == reales  # si se añade o quita un icono, esta lista (y el spec) deben seguirlo


def test_el_spec_empaqueta_la_carpeta_de_iconos_donde_se_busca():
    from pathlib import Path

    spec = (Path(__file__).resolve().parents[1] / "herramientas" / "vislumbra.spec").read_text(encoding="utf-8")
    assert '"assets/iconos"' in spec and "vislumbra-cli" in spec and "Actualizador" in spec
