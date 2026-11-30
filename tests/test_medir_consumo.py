# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``herramientas/medir_consumo.py``: solo lectura, sobre el propio proceso de la prueba."""

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="usa la API de Windows")

RUTA = Path(__file__).resolve().parents[1] / "herramientas" / "medir_consumo.py"


@pytest.fixture(scope="module")
def mc():
    espec = importlib.util.spec_from_file_location("medir_consumo", RUTA)
    modulo = importlib.util.module_from_spec(espec)
    sys.modules["medir_consumo"] = modulo  # los dataclass lo necesitan
    espec.loader.exec_module(modulo)
    yield modulo
    sys.modules.pop("medir_consumo", None)


def test_muestrea_el_propio_proceso(mc):
    m = mc.muestrear(os.getpid())
    assert m is not None
    assert m.memoria_trabajo > 1_000_000
    assert m.memoria_privada > 0
    assert m.handles > 0
    assert len(m.hilos) >= 1


def test_proceso_inexistente_da_none(mc):
    assert mc.muestrear(0xFFFFFFF0) is None


def test_encuentra_el_proceso_por_nombre(mc):
    nombre = Path(sys.executable).name
    assert os.getpid() in mc._hallar(nombre)
    assert mc._hallar("no-existe-este-proceso.exe") == []


def test_cpu_sube_al_trabajar_y_el_informe_cuadra(mc):
    pid = os.getpid()
    antes = mc.muestrear(pid)
    t = time.monotonic()
    while time.monotonic() - t < 0.4:  # ocupa un núcleo
        sum(range(1000))
    despues = mc.muestrear(pid)
    r = mc.informe(pid, antes, despues)
    assert 30.0 < r.cpu_nucleo_pct <= 130.0
    assert r.cpu_equipo_pct == pytest.approx(r.cpu_nucleo_pct / r.nucleos)
    assert r.cpu_por_hilo and r.cpu_por_hilo[0][1] >= r.cpu_por_hilo[-1][1]
    assert r.antiguedad_s > 0


def test_formato_en_texto_y_markdown_sin_rutas(mc):
    r = mc.medir(os.getpid(), 0.2, por_hilo=True)
    texto = mc.formatear(r)
    assert "CPU" in texto and "hilo 1" in texto and "," in texto
    tabla = mc.formatear(r, markdown=True)
    assert tabla.startswith("| Magnitud | Valor |")
    assert "Users" not in texto + tabla


def test_sin_por_hilo_no_hay_reparto(mc):
    assert mc.medir(os.getpid(), 0.1).cpu_por_hilo == []
