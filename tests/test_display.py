# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de ``display``.

Tres grupos:
- lectura segura de los monitores reales (solo leen; se saltan si no hay monitores);
- sesión de gamma con dobles en memoria (nunca tocan la pantalla);
- escritura real, marcada ``pantalla`` (solo con ``--con-pantalla``).

Regla de seguridad de los dobles: ``SesionGamma`` real registra ``atexit``, señales y
``SetConsoleCtrlHandler``. El fixture ``pantalla_falsa`` neutraliza todo eso y usa
dispositivos inexistentes (``\\\\.\\PRUEBAn``), de modo que, si una prueba falla a medias,
ningún ``atexit`` puede escribir en un monitor real al salir de pytest.
"""

import signal

import pytest

from vislumbra import color, display
from vislumbra.display import (
    ErrorPantalla,
    Monitor,
    MonitorNoEncontrado,
    RampaRechazada,
    SesionGamma,
)


# --- Lectura segura de los monitores reales ----------------------------------------
def test_listar_monitores_devuelve_monitores_coherentes(monitores_reales):
    assert [m.numero for m in monitores_reales] == list(range(1, len(monitores_reales) + 1))
    assert sum(m.principal for m in monitores_reales) == 1
    assert all(m.dispositivo.startswith(r"\\.\DISPLAY") for m in monitores_reales)


def test_leer_rampa_es_valida_y_monotona(monitores_reales):
    for m in monitores_reales:
        r = display.leer_rampa(m)
        assert len(r) == color.LONGITUD_RAMPA
        assert all(isinstance(x, int) and 0 <= x <= color.MAXIMO for x in r)
        for n in range(3):
            canal = r[n * color.PUNTOS:(n + 1) * color.PUNTOS]
            assert all(x <= y for x, y in zip(canal, canal[1:])), f"monitor {m.numero}, canal {n}"


def test_elegir_monitores_con_la_lista_real(monitores_reales):
    assert display.elegir_monitores("principal", monitores_reales) == [
        next(m for m in monitores_reales if m.principal)
    ]
    assert display.elegir_monitores("todos", monitores_reales) == monitores_reales
    for m in monitores_reales:
        assert display.elegir_monitores(str(m.numero), monitores_reales) == [m]
    for malo in ("99", "abc"):
        with pytest.raises(MonitorNoEncontrado):
            display.elegir_monitores(malo, monitores_reales)


@pytest.mark.parametrize("seleccion", ["principal", "todos", "1"])
def test_elegir_monitores_sin_monitores(seleccion):
    with pytest.raises(MonitorNoEncontrado):
        display.elegir_monitores(seleccion, [])


# --- Sesión con dobles ---------------------------------------------------------------------
FALSOS = [Monitor(n, rf"\\.\PRUEBA{n}", "Adaptador de pruebas", None, n == 1) for n in (1, 2, 3)]
AJUSTE_SUAVE = color.construir_rampa(color.Ajuste.uniforme(0.0, 0.0, 1.2, color.TEMPERATURA_NEUTRA))


class PantallaFalsa:
    """Rampas en memoria, una por monitor falso, con fallos programables."""

    def __init__(self, monitores):
        self.rampas = {m.dispositivo: color.rampa_identidad() for m in monitores}
        self.escrituras: list[tuple[int, list[int]]] = []
        self._fallos_escritura: dict[int, list] = {}  # numero -> [excepcion, una_vez]
        self.fallo_lectura: dict[int, BaseException] = {}

    def fallar_escritura(self, numero, excepcion, una_vez=False):
        self._fallos_escritura[numero] = [excepcion, una_vez]

    def escribir(self, m, r):
        fallo = self._fallos_escritura.get(m.numero)
        if fallo:
            if fallo[1]:
                del self._fallos_escritura[m.numero]
            raise fallo[0]
        self.rampas[m.dispositivo] = list(r)
        self.escrituras.append((m.numero, list(r)))

    def leer(self, m):
        if m.numero in self.fallo_lectura:
            raise self.fallo_lectura[m.numero]
        return list(self.rampas[m.dispositivo])

    def rampa(self, numero):
        return self.rampas[FALSOS[numero - 1].dispositivo]

    def escrituras_en(self, numero):
        return [r for n, r in self.escrituras if n == numero]


@pytest.fixture
def pantalla_falsa(monkeypatch):
    pantalla = PantallaFalsa(FALSOS)
    monkeypatch.setattr(display, "_escribir", pantalla.escribir)
    monkeypatch.setattr(display, "leer_rampa", pantalla.leer)
    monkeypatch.setattr(display.atexit, "register", lambda *a, **k: None)
    monkeypatch.setattr(display.atexit, "unregister", lambda *a, **k: None)
    monkeypatch.setattr(SesionGamma, "_instalar_manejadores", lambda self: None)
    monkeypatch.setattr(SesionGamma, "_desinstalar_manejadores", lambda self: None)
    return pantalla


IDENTIDAD = color.rampa_identidad()


def test_reversion_parcial_si_windows_rechaza_a_mitad(pantalla_falsa):
    pantalla_falsa.fallar_escritura(2, RampaRechazada("rechazada"), una_vez=True)
    with SesionGamma(FALSOS) as sesion:
        with pytest.raises(RampaRechazada):
            sesion.aplicar(AJUSTE_SUAVE)
        assert pantalla_falsa.rampa(1) == IDENTIDAD  # el monitor 1 volvió a su original
        assert pantalla_falsa.escrituras_en(3) == []  # el 3 no se tocó
        assert sesion._tocados == set()


def test_fallo_en_la_lectura_posterior_restaura_el_monitor(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        pantalla_falsa.fallo_lectura[1] = ErrorPantalla("lectura imposible")
        with pytest.raises(ErrorPantalla):
            sesion.aplicar(AJUSTE_SUAVE)
    assert pantalla_falsa.rampa(1) == IDENTIDAD


def test_keyboardinterrupt_a_mitad_de_aplicar_restaura_lo_escrito(pantalla_falsa):
    with pytest.raises(KeyboardInterrupt):
        with SesionGamma(FALSOS) as sesion:
            pantalla_falsa.fallo_lectura[2] = KeyboardInterrupt()
            sesion.aplicar(AJUSTE_SUAVE)
    assert all(pantalla_falsa.rampa(n) == IDENTIDAD for n in (1, 2, 3))


def test_excepcion_dentro_del_with_restaura_y_se_propaga(pantalla_falsa):
    with pytest.raises(RuntimeError, match="fallo ajeno"):
        with SesionGamma(FALSOS) as sesion:
            sesion.aplicar(AJUSTE_SUAVE)
            assert pantalla_falsa.rampa(2) == AJUSTE_SUAVE
            raise RuntimeError("fallo ajeno")
    assert all(pantalla_falsa.rampa(n) == IDENTIDAD for n in (1, 2, 3))


def test_restaurar_es_idempotente(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        sesion.aplicar(AJUSTE_SUAVE)
        sesion.restaurar()
        sesion.restaurar()
    for n in (1, 2, 3):
        assert len(pantalla_falsa.escrituras_en(n)) == 2  # aplicar + una sola restauración


def test_conservar_evita_la_restauracion(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        sesion.aplicar(AJUSTE_SUAVE)
        sesion.conservar()
    for n in (1, 2, 3):
        assert len(pantalla_falsa.escrituras_en(n)) == 1
        assert pantalla_falsa.rampa(n) == AJUSTE_SUAVE


def test_originales_modificados_detecta_una_rampa_ajena(pantalla_falsa):
    ajena = color.construir_rampa(color.Ajuste.uniforme(0.0, 0.0, 1.1, color.TEMPERATURA_NEUTRA))
    pantalla_falsa.rampas[FALSOS[1].dispositivo] = ajena
    with SesionGamma(FALSOS) as sesion:
        assert sesion.originales_modificados() == [FALSOS[1]]
        sesion.aplicar(AJUSTE_SUAVE)
    assert pantalla_falsa.rampa(2) == ajena  # al salir vuelve la ajena, no la identidad


def test_restaurar_identidad_intenta_todos_y_resume_los_fallos(pantalla_falsa):
    for n in (1, 3):
        pantalla_falsa.fallar_escritura(n, RampaRechazada(f"no escribe {n}"))
    with pytest.raises(ErrorPantalla) as e:
        display.restaurar_identidad(FALSOS)
    assert "monitor 1" in str(e.value) and "monitor 3" in str(e.value)
    assert "monitor 2" not in str(e.value)
    assert [n for n, _ in pantalla_falsa.escrituras] == [2]  # el 2 sí se intentó y se escribió


def test_cierre_de_consola_restaura_y_deja_seguir(monkeypatch):
    sesion = SesionGamma(FALSOS)
    llamadas = []
    monkeypatch.setattr(sesion, "_restaurar_sin_excepcion", lambda: llamadas.append(1))
    assert sesion._al_evento_consola(display._CTRL_CLOSE_EVENT) is False
    assert llamadas == [1]


def test_ctrl_c_de_consola_no_restaura_desde_el_manejador_de_consola(monkeypatch):
    sesion = SesionGamma(FALSOS)
    llamadas = []
    monkeypatch.setattr(sesion, "_restaurar_sin_excepcion", lambda: llamadas.append(1))
    assert sesion._al_evento_consola(0) is False  # CTRL_C_EVENT: lo gestiona la señal
    assert llamadas == []


def test_senal_sigint_restaura_y_lanza_keyboardinterrupt(monkeypatch):
    sesion = SesionGamma(FALSOS)
    llamadas = []
    monkeypatch.setattr(sesion, "_restaurar_sin_excepcion", lambda: llamadas.append(1))
    with pytest.raises(KeyboardInterrupt):
        sesion._al_recibir_senal(signal.SIGINT, None)
    assert llamadas == [1]


def test_senal_sigbreak_restaura_y_sale_con_codigo_1(monkeypatch):
    sesion = SesionGamma(FALSOS)
    llamadas = []
    monkeypatch.setattr(sesion, "_restaurar_sin_excepcion", lambda: llamadas.append(1))
    with pytest.raises(SystemExit) as e:
        sesion._al_recibir_senal(signal.SIGBREAK, None)
    assert e.value.code == 1 and llamadas == [1]


# --- Escritura real (solo con --con-pantalla) ------------------------------------------
# Ajustes siempre suaves. ``rampas_guardadas`` devuelve las rampas originales al acabar,
# aunque la prueba falle. Con ``-s`` se imprimen las diferencias de lectura medidas.
@pytest.fixture
def sin_ganchos_de_salida(monkeypatch):
    """Aquí se prueba el ``with``, no las señales ni ``atexit``."""
    monkeypatch.setattr(display.atexit, "register", lambda *a, **k: None)
    monkeypatch.setattr(display.atexit, "unregister", lambda *a, **k: None)
    monkeypatch.setattr(SesionGamma, "_instalar_manejadores", lambda self: None)
    monkeypatch.setattr(SesionGamma, "_desinstalar_manejadores", lambda self: None)


def _diferencia_maxima(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


@pytest.mark.pantalla
def test_real_identidad_se_acepta_y_se_lee_exacta(monitores_reales, rampas_guardadas):
    for m in monitores_reales:
        assert display.aplicar_rampa(m, IDENTIDAD) is True
        assert display.leer_rampa(m) == IDENTIDAD


@pytest.mark.pantalla
def test_real_gamma_suave_y_diferencia_de_lectura(monitores_reales, rampas_guardadas):
    for m in monitores_reales:
        coincide = display.aplicar_rampa(m, AJUSTE_SUAVE)
        diferencia = _diferencia_maxima(display.leer_rampa(m), AJUSTE_SUAVE)
        print(f"\nmonitor {m.numero}: gamma 1,2 -> diferencia de lectura máx. {diferencia}")
        assert diferencia <= display.TOLERANCIA_LECTURA and coincide


@pytest.mark.pantalla
def test_real_restaurar_devuelve_el_original(monitores_reales, rampas_guardadas, sin_ganchos_de_salida):
    with SesionGamma(monitores_reales) as sesion:
        sesion.aplicar(AJUSTE_SUAVE)
        sesion.restaurar()
        for m in monitores_reales:
            assert display.leer_rampa(m) == rampas_guardadas[m.numero]


@pytest.mark.pantalla
def test_real_excepcion_dentro_del_with_restaura(monitores_reales, rampas_guardadas, sin_ganchos_de_salida):
    with pytest.raises(RuntimeError):
        with SesionGamma(monitores_reales) as sesion:
            sesion.aplicar(AJUSTE_SUAVE)
            raise RuntimeError("fallo ajeno")
    for m in monitores_reales:
        assert display.leer_rampa(m) == rampas_guardadas[m.numero]


@pytest.mark.pantalla
def test_real_reversion_parcial(monitores_reales, rampas_guardadas, sin_ganchos_de_salida, monkeypatch):
    if len(monitores_reales) < 2:
        pytest.skip("hace falta más de un monitor")
    primero, segundo = monitores_reales[0], monitores_reales[1]
    escribir_real = display._escribir
    pendiente = [True]

    def escribir(m, r):
        if m.numero == segundo.numero and pendiente[0]:
            pendiente[0] = False
            raise RampaRechazada("rechazada a propósito")  # antes de escribir de verdad
        escribir_real(m, r)

    monkeypatch.setattr(display, "_escribir", escribir)
    with SesionGamma([primero, segundo]) as sesion:
        with pytest.raises(RampaRechazada):
            sesion.aplicar(AJUSTE_SUAVE)
        assert display.leer_rampa(primero) == rampas_guardadas[primero.numero]
        assert display.leer_rampa(segundo) == rampas_guardadas[segundo.numero]



# --- Claves de monitor y rampa distinta por monitor (fase 2) -------------------------------------
def test_la_clave_usa_el_id_del_monitor_o_el_dispositivo_de_respaldo():
    con_id = Monitor(1, r"\\.\DISPLAY9", "A", None, True, id_monitor=r"MONITOR\XYZ\0001")
    sin_id = Monitor(2, r"\\.\DISPLAY8", "A", None, False)
    assert con_id.clave == r"MONITOR\XYZ\0001"
    assert sin_id.clave == r"\\.\DISPLAY8"


def test_claves_repetidas_se_distinguen_por_dispositivo():
    a = Monitor(1, r"\\.\DISPLAY1", "A", None, True, id_monitor="MISMO")
    b = Monitor(2, r"\\.\DISPLAY2", "A", None, False, id_monitor="MISMO")
    c = Monitor(3, r"\\.\DISPLAY3", "A", None, False, id_monitor="OTRO")
    claves = [m.clave for m in display._claves_unicas([a, b, c])]
    assert len(set(claves)) == 3 and claves[2] == "OTRO"
    assert claves[0] != claves[1] and "DISPLAY1" in claves[0]


def test_las_claves_reales_son_unicas(monitores_reales):
    assert len({m.clave for m in monitores_reales}) == len(monitores_reales)


def test_aplicar_por_monitor_da_a_cada_uno_su_rampa(pantalla_falsa):
    otra = color.construir_rampa_segura(color.Ajuste.uniforme(0.0, 0.0, 1.5, color.TEMPERATURA_NEUTRA))
    with SesionGamma(FALSOS) as sesion:
        assert sesion.aplicar_por_monitor({1: AJUSTE_SUAVE, 3: otra}) == []
        assert pantalla_falsa.rampa(1) == AJUSTE_SUAVE
        assert pantalla_falsa.rampa(2) == IDENTIDAD and pantalla_falsa.escrituras_en(2) == []
        assert pantalla_falsa.rampa(3) == otra
        assert sesion._tocados == {1, 3}


def test_aplicar_por_monitor_con_none_restaura_el_original_de_ese_monitor(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        sesion.aplicar_por_monitor({1: AJUSTE_SUAVE, 2: AJUSTE_SUAVE})
        sesion.aplicar_por_monitor({1: None})
        assert pantalla_falsa.rampa(1) == IDENTIDAD and pantalla_falsa.rampa(2) == AJUSTE_SUAVE
        assert sesion._tocados == {2}


def test_aplicar_por_monitor_valida_antes_de_tocar_nada(pantalla_falsa):
    ilegible = [0] * 768
    with SesionGamma(FALSOS) as sesion:
        with pytest.raises(color.RampaIlegible):
            sesion.aplicar_por_monitor({1: AJUSTE_SUAVE, 2: ilegible})
        assert pantalla_falsa.escrituras == []


def test_aplicar_por_monitor_con_monitor_desconocido(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        with pytest.raises(MonitorNoEncontrado):
            sesion.aplicar_por_monitor({7: AJUSTE_SUAVE})


def test_aplicar_por_monitor_deshace_los_de_la_llamada_si_uno_falla(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        sesion.aplicar_por_monitor({3: AJUSTE_SUAVE})
        pantalla_falsa.fallar_escritura(2, RampaRechazada("rechazada"), una_vez=True)
        with pytest.raises(RampaRechazada):
            sesion.aplicar_por_monitor({1: AJUSTE_SUAVE, 2: AJUSTE_SUAVE})
        assert pantalla_falsa.rampa(1) == IDENTIDAD  # deshecho
        assert pantalla_falsa.rampa(3) == AJUSTE_SUAVE  # de una llamada anterior: se conserva


def test_restaurar_solo_los_indicados(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        sesion.aplicar(AJUSTE_SUAVE)
        sesion.restaurar(solo=[2])
        assert pantalla_falsa.rampa(2) == IDENTIDAD
        assert pantalla_falsa.rampa(1) == AJUSTE_SUAVE and pantalla_falsa.rampa(3) == AJUSTE_SUAVE
        sesion.restaurar()
        assert all(pantalla_falsa.rampa(n) == IDENTIDAD for n in (1, 2, 3))


# --- Sondeo de límites (informa, nunca falla por los resultados) -------------------------
def _escalera():
    uniforme = color.Ajuste.uniforme
    n = color.TEMPERATURA_NEUTRA
    ajustes = [(f"gamma {g}", uniforme(0, 0, g, n)) for g in (1.5, 2.0, 2.5, 3.0, 3.5, 4.0)]
    ajustes += [(f"brillo {b:+d}", uniforme(b, 0, 1.0, n)) for b in (25, 50, 100, -25, -50, -100)]
    ajustes += [(f"contraste {c:+d}", uniforme(0, c, 1.0, n)) for c in (10, 20, 40, -20, -40)]
    ajustes += [(f"temp {t}", uniforme(0, 0, 1.0, t)) for t in (5000, 4000, 3500, 3000, 2500, 8000, 10000)]
    ajustes += [("0/5/1,7", uniforme(0, 5, 1.7, n)), ("0/5/2,5", uniforme(0, 5, 2.5, n))]
    return ajustes


@pytest.mark.pantalla
def test_sondeo_limites(monitores_reales, rampas_guardadas):
    import time

    filas = []
    for m in monitores_reales:
        original = rampas_guardadas[m.numero]
        for nombre, ajuste in _escalera():
            try:
                rampa = color.construir_rampa_segura(ajuste)
            except color.RampaIlegible as e:
                filas.append((nombre, m.numero, "rechazada por el validador", "—", str(e)[:60]))
                continue
            try:
                display._escribir(m, rampa)
                diferencia = _diferencia_maxima(display.leer_rampa(m), rampa)
                filas.append((nombre, m.numero, "aceptada", diferencia, ""))
            except RampaRechazada:
                filas.append((nombre, m.numero, "rechazada por Windows", "—", ""))
            except ErrorPantalla as e:
                filas.append((nombre, m.numero, "error de pantalla", "—", str(e)[:60]))
            finally:
                try:
                    display._escribir(m, original)
                except ErrorPantalla:
                    pass
                time.sleep(0.3)
    print("\n\nSONDEO DE LÍMITES")
    print(f"{'ajuste':<14}{'monitor':<9}{'Windows / validador':<28}{'dif. lectura máx.':<19}notas")
    for nombre, numero, estado, diferencia, nota in filas:
        print(f"{nombre:<14}{numero:<9}{estado:<28}{str(diferencia):<19}{nota}")


# --- Partir de la rampa neutra (etapa 1, idea 1) ------------------------------------------------------------------------------
AJENA = color.construir_rampa(color.Ajuste.uniforme(0.0, 0.0, 1.3, color.TEMPERATURA_NEUTRA))


def test_partir_de_neutra_pone_la_neutra_y_la_toma_como_original(pantalla_falsa):
    pantalla_falsa.rampas[FALSOS[0].dispositivo] = list(AJENA)  # otra herramienta la dejó puesta
    with SesionGamma(FALSOS) as sesion:
        assert sesion.originales_modificados() == [FALSOS[0]]
        sesion.partir_de_neutra([1])
        assert pantalla_falsa.rampa(1) == IDENTIDAD and sesion.originales_modificados() == []
        sesion.aplicar_por_monitor({1: AJUSTE_SUAVE})
        sesion.restaurar()
        assert pantalla_falsa.rampa(1) == IDENTIDAD  # ya no vuelve a la ajena


def test_partir_de_neutra_con_un_ajuste_puesto_no_lo_quita_pero_restaura_la_neutra(pantalla_falsa):
    pantalla_falsa.rampas[FALSOS[0].dispositivo] = list(AJENA)
    with SesionGamma(FALSOS) as sesion:
        sesion.aplicar_por_monitor({1: AJUSTE_SUAVE})
        sesion.partir_de_neutra([1])
        assert pantalla_falsa.rampa(1) == AJUSTE_SUAVE  # el perfil sigue aplicado
        sesion.restaurar()
        assert pantalla_falsa.rampa(1) == IDENTIDAD


def test_partir_de_neutra_no_toca_los_monitores_no_pedidos(pantalla_falsa):
    pantalla_falsa.rampas[FALSOS[0].dispositivo] = list(AJENA)
    pantalla_falsa.rampas[FALSOS[1].dispositivo] = list(AJENA)
    with SesionGamma(FALSOS) as sesion:
        sesion.partir_de_neutra([1])
        assert pantalla_falsa.rampa(2) == AJENA and sesion.originales_modificados() == [FALSOS[1]]


def test_partir_de_neutra_si_un_monitor_falla_conserva_su_original_y_sigue_con_los_demas(pantalla_falsa):
    for m in FALSOS[:2]:
        pantalla_falsa.rampas[m.dispositivo] = list(AJENA)
    with SesionGamma(FALSOS) as sesion:
        pantalla_falsa.fallar_escritura(1, RampaRechazada("no"))
        with pytest.raises(ErrorPantalla, match="monitor 1"):
            sesion.partir_de_neutra([1, 2])
        assert sesion.originales_modificados() == [FALSOS[0]]  # el 1 sigue con su original; el 2 ya parte de la neutra
        assert pantalla_falsa.rampa(2) == IDENTIDAD


def test_fijar_original_hace_que_al_cerrar_quede_esa(pantalla_falsa):
    with SesionGamma(FALSOS) as sesion:
        ajena = color.construir_rampa_segura(color.Ajuste.uniforme(0.0, 0.0, 1.3))
        sesion.fijar_original(1, ajena)
        assert sesion.original(1) == ajena
    assert pantalla_falsa.rampa(1) == ajena
