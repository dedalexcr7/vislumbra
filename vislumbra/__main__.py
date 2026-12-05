# SPDX-License-Identifier: GPL-3.0-or-later
"""Orden de terminal: ``python -m vislumbra``.

Sin argumentos abre la app (icono en la bandeja y panel). Con argumentos, aplica un ajuste
desde la terminal, cambia de perfil o restablece la pantalla.

Códigos de salida: 0 correcto; 1 valor inválido o rampa ilegible; 2 uso
incorrecto; 3 error de Windows o de monitor; 130 Ctrl+C fuera de la espera.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import time

from . import __version__, bitacora, color, display, pantallas, perfiles, sesionviva

OK, ERROR_VALOR, ERROR_USO, ERROR_PANTALLA = 0, 1, 2, 3
INTERRUMPIDO = 130  # Ctrl+C fuera de la espera
_dormir = time.sleep  # se sustituye en las pruebas

_OPCION_POR_NOMBRE = {
    "brillo": "--brightness",
    "contraste": "--contrast",
    "gamma": "--gamma",
    "temperatura": "--temp",
}
_NUMERO_SUELTO = re.compile(r"^[-−]\d+([.,]\d+)?$")
_TRADUCCIONES = (
    ("expected one argument", "se esperaba un valor"),
    ("unrecognized arguments:", "argumentos no reconocidos:"),
    ("ignored explicit argument", "no admite un valor explícito"),
)


def _fmt(x: float, decimales: int = 2) -> str:
    return f"{x:.{decimales}f}".replace(".", ",")


class _Formato(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, "Uso: " if prefix is None else prefix)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # los textos por defecto de argparse salen en inglés
        for ingles, español in _TRADUCCIONES:
            message = message.replace(ingles, español)
        message = re.sub(r"^argument ", "argumento ", message)
        self.exit(ERROR_USO, f"Error: {message}\nUsa --help para ver las opciones.\n")


def _decimal(texto: str) -> float:
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        raise argparse.ArgumentTypeError(f"«{texto}» no es un número.") from None


def _segundos(texto: str) -> float:
    valor = _decimal(texto)
    if not (valor > 0 and math.isfinite(valor)):
        raise argparse.ArgumentTypeError("la duración debe ser un número finito mayor que 0.")
    return valor


def _canal(texto: str) -> str:
    t = texto.strip().lower()
    if t not in ("all", "r", "g", "b"):
        raise argparse.ArgumentTypeError(f"«{texto}» no es un canal válido (all, r, g o b).")
    return t


def _crear_parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="python -m vislumbra",
        description="Vislumbra: brillo, contraste, gamma y temperatura de color de la pantalla. "
                    "Sin argumentos abre la app.",
        add_help=False,
        allow_abbrev=False,
        formatter_class=_Formato,
    )
    aj = p.add_argument_group("Ajustes (decimales con punto o con coma)")
    aj.add_argument("--gamma", type=_decimal, metavar="G",
                    help=f"gamma, de {_fmt(color.GAMMA_MIN, 1)} a {_fmt(color.GAMMA_MAX, 1)} (1 = neutro)")
    aj.add_argument("--brightness", type=_decimal, metavar="B",
                    help=f"brillo, de {color.BRILLO_MIN:.0f} a {color.BRILLO_MAX:.0f} (0 = neutro)")
    aj.add_argument("--contrast", type=_decimal, metavar="C",
                    help=f"contraste, de {color.CONTRASTE_MIN:.0f} a {color.CONTRASTE_MAX:.0f} (0 = neutro)")
    aj.add_argument("--temp", type=_decimal, metavar="K",
                    help=f"temperatura en kelvin, de {color.TEMPERATURA_MIN:.0f} a "
                         f"{color.TEMPERATURA_MAX:.0f} (6500 = neutro)")
    aj.add_argument("--channel", type=_canal, default=None, metavar="all|r|g|b",
                    help="canal al que se aplican brillo, contraste y gamma (por defecto, all)")
    de = p.add_argument_group("Destino y duración")
    de.add_argument("--monitor", metavar="principal|todos|N", default=None,
                    help="monitor afectado (por defecto, el principal; con --reset, todos)")
    de.add_argument("--duration", type=_segundos, metavar="S",
                    help="aplica, espera S segundos y restaura solo")
    de.add_argument("--persist", action="store_true",
                    help="aplica y termina sin restaurar (usa --reset para deshacerlo)")
    pf = p.add_argument_group("Perfiles")
    pf.add_argument("--perfil", metavar="NOMBRE|siguiente", default=None,
                    help="con la app abierta, cambia el perfil activo; sin ella, aplica ese perfil "
                         "(admite --monitor, --duration y --persist)")
    ac = p.add_argument_group("Otras acciones")
    ac.add_argument("--oculto", action="store_true",
                    help="abre la app solo con el icono en la bandeja, sin el panel (lo usa «Iniciar con Windows»)")
    ac.add_argument("--list", action="store_true", help="muestra los monitores activos")
    ac.add_argument("--simulate", action="store_true",
                    help="calcula y muestra la rampa sin tocar la pantalla")
    ac.add_argument("--reset", action="store_true",
                    help="aplica la rampa neutra (identidad) y termina")
    ac.add_argument("-h", "--help", action="help", help="muestra esta ayuda y sale")
    ac.add_argument("--version", action="version", version=f"Vislumbra {__version__}",
                    help="muestra la versión y sale")
    return p


def _normalizar(argv: list[str]) -> list[str]:
    """Permite «-0,5» y el signo menos tipográfico como números negativos."""
    return [
        a.replace("−", "-").replace(",", ".") if _NUMERO_SUELTO.match(a) else a
        for a in argv
    ]


def _con_opcion(mensaje: str) -> str:
    """Cambia «gamma 7,0 está…» por «--gamma 7,0 está…»."""
    primera, _, resto = mensaje.partition(" ")
    return f"{_OPCION_POR_NOMBRE[primera]} {resto}" if primera in _OPCION_POR_NOMBRE else mensaje


def _error(mensaje: str, codigo: int) -> int:
    print(f"Error: {mensaje}", file=sys.stderr)
    return codigo


def _construir_ajuste(a: argparse.Namespace) -> color.Ajuste:
    brillo, contraste, gamma = a.brightness or 0.0, a.contrast or 0.0, (
        1.0 if a.gamma is None else a.gamma
    )
    if a.channel == "all":
        temp = color.TEMPERATURA_NEUTRA if a.temp is None else a.temp
        return color.Ajuste.uniforme(brillo, contraste, gamma, temp)
    canal = color.AjusteCanal(brillo, contraste, gamma)
    return color.Ajuste(**{a.channel: canal})


def _descripcion(a: argparse.Namespace) -> str:
    partes = []
    if a.gamma is not None:
        partes.append(f"gamma {_fmt(a.gamma)}")
    if a.brightness is not None:
        partes.append(f"brillo {_fmt(a.brightness, 1)}")
    if a.contrast is not None:
        partes.append(f"contraste {_fmt(a.contrast, 1)}")
    if a.temp is not None:
        partes.append(f"temperatura {_fmt(a.temp, 0)} K")
    texto = ", ".join(partes)
    return texto + (f" (solo canal {a.channel.upper()})" if a.channel != "all" else "")


def _destino(monitores: list[display.Monitor]) -> str:
    if len(monitores) == 1:
        m = monitores[0]
        return f"al monitor {m.numero}" + (" (principal)" if m.principal else "")
    return "a los monitores " + ", ".join(str(m.numero) for m in monitores)


def _comprobar_uso(a: argparse.Namespace) -> str | None:
    if a.oculto:
        return "--oculto solo se usa sin más opciones: abre la app con el icono en la bandeja."
    hay_ajuste = any(v is not None for v in (a.gamma, a.brightness, a.contrast, a.temp))
    if a.reset and (hay_ajuste or a.simulate or a.duration or a.persist or a.list or a.perfil is not None):
        return "--reset no se mezcla con ajustes ni con otras acciones."
    if a.list and (hay_ajuste or a.simulate or a.duration or a.persist or a.perfil is not None):
        return "--list no se mezcla con ajustes ni con otras acciones."
    if a.perfil is not None and (hay_ajuste or a.channel is not None):
        return "--perfil no se mezcla con ajustes (--gamma, --brightness, --contrast, --temp) ni con --channel."
    if a.perfil is not None and not a.perfil.strip():
        return "--perfil necesita el nombre de un perfil o «siguiente»."
    if a.duration and a.persist:
        return "--duration y --persist son excluyentes."
    if a.simulate and (a.duration or a.persist):
        return "--simulate no se combina con --duration ni --persist."
    if a.temp is not None and a.channel not in (None, "all"):
        return "--temp no se puede usar con --channel r, g o b."
    if a.simulate and a.monitor is not None:
        return "--simulate no toca ninguna pantalla y no usa --monitor."
    if a.list and (a.monitor is not None or a.channel is not None):
        return "--list no usa --monitor ni --channel."
    if a.reset and a.channel is not None:
        return "--reset no usa --channel."
    if not (hay_ajuste or a.list or a.reset or a.perfil is not None):
        return ("indica al menos un ajuste (--gamma, --brightness, --contrast o --temp), "
                "--perfil, --list o --reset.")
    return None


def _hay_app() -> bool:
    """¿Hay una instancia de la app abierta? (se importa aquí para no cargar Tk en la orden normal)"""
    from .app import hay_app_abierta

    return hay_app_abierta()


def _abrir_app(oculto: bool = False) -> int:
    try:
        from .app import App

        return App(oculto=oculto).ejecutar()
    except display.ErrorPantalla as e:
        return _error(str(e), ERROR_PANTALLA)
    except KeyboardInterrupt:  # la sesión ya restauró la pantalla
        return INTERRUMPIDO


def _listar() -> int:
    monitores = display.listar_monitores()
    if not monitores:
        return _error("no se ha encontrado ningún monitor activo.", ERROR_PANTALLA)
    for m in monitores:
        marca = " (principal)" if m.principal else ""
        print(f"{m.numero}. {m.nombre or m.adaptador}{marca}  [{m.dispositivo}]")
    return OK


def _simular(rampa: color.Rampa) -> int:
    print("Simulación (no se ha tocado la pantalla). Valores de 16 bits:")
    puntos = (0, 64, 128, 192, 255)
    for n, letra in enumerate("RGB"):
        canal = rampa[n * color.PUNTOS:(n + 1) * color.PUNTOS]
        print(f"  {letra}: " + "  ".join(f"[{i}]={canal[i]}" for i in puntos))
    print("El ajuste es válido.")
    return OK


def _reconectar_pantallas() -> None:
    """Si Vislumbra dejó pantallas apagadas (la app murió), las vuelve a encender. No hace nada si no hay."""
    try:
        gestor = pantallas.Pantallas()
        if gestor.hay_pendientes() and gestor.encender_todo():
            print("Las pantallas que Vislumbra tenía apagadas se han vuelto a encender.")
    except pantallas.ErrorPantallas as e:
        print(f"Aviso: no se pudieron volver a encender las pantallas: {e}", file=sys.stderr)


def _reiniciar(a: argparse.Namespace) -> int:
    if _hay_app():  # que suelte la pantalla antes: si no, podría devolver su rampa original después
        from .app import ESPERA_RESET_MS, pedir_desactivar

        if pedir_desactivar():
            _dormir(ESPERA_RESET_MS / 1000)
            print("La app Vislumbra que estaba abierta se ha desactivado (actívala de nuevo con «Activo»).")
    _reconectar_pantallas()  # antes de listar los monitores: así entran también los que estaban apagados
    todos = display.listar_monitores()
    monitores = display.elegir_monitores("todos" if a.monitor is None else a.monitor, todos)
    display.restaurar_identidad(monitores)
    if len(monitores) == len(todos):  # todo quedó neutro: ya no hay una sesión que reparar al abrir la app
        sesionviva.SesionViva(perfiles.carpeta_config() / sesionviva.NOMBRE_ARCHIVO).borrar()
    print(f"Rampa neutra aplicada {_destino(monitores)}.")
    print("Nota: --reset aplica siempre la identidad; no puede conocer una rampa "
          "original distinta (por ejemplo, un perfil de color).")
    return OK


def _perfil(a: argparse.Namespace) -> int:
    """``--perfil``: con la app abierta le pide el cambio; sin ella, aplica el perfil como cualquier ajuste."""
    conf, avisos = perfiles.cargar()
    for aviso in avisos:
        print(f"Aviso: {aviso}", file=sys.stderr)
    nombre = a.perfil.strip()
    siguiente = nombre.casefold() == perfiles.SIGUIENTE
    try:
        elegido = None if siguiente else conf.obtener(nombre)
    except perfiles.PerfilNoEncontrado as e:
        return _error(f"{e} Perfiles disponibles: {', '.join(conf.nombres())}.", ERROR_VALOR)
    if _hay_app():
        if a.monitor is not None or a.duration or a.persist or a.simulate:
            return _error("con Vislumbra abierta, --perfil solo cambia el perfil activo y no admite "
                          "--monitor, --duration, --persist ni --simulate.", ERROR_USO)
        from .app import PETICION_PERFIL, PETICION_SIGUIENTE, pedir_perfil

        if not pedir_perfil(PETICION_SIGUIENTE if siguiente else PETICION_PERFIL + elegido.nombre):
            return _error("no se pudo contactar con la app abierta.", ERROR_PANTALLA)
        print("Petición enviada a Vislumbra: " + ("siguiente perfil." if siguiente else f"perfil «{elegido.nombre}»."))
        return OK
    if siguiente:
        nombres = conf.nombres()
        i = next((k for k, n in enumerate(nombres) if n.casefold() == conf.perfil_activo.casefold()), -1)
        elegido = conf.obtener(nombres[(i + 1) % len(nombres)])
    rampa = color.rampa_identidad() if elegido.es_normal else color.construir_rampa_segura(elegido.ajuste)
    if a.simulate:
        return _simular(rampa)
    return _aplicar(a, rampa, f"perfil «{elegido.nombre}»")


def _esperar(segundos: float | None) -> None:
    """Espera ``segundos`` (o hasta Ctrl+C si es ``None``); en bucle corto para poder interrumpirse."""
    fin = None if segundos is None else time.monotonic() + segundos
    while fin is None or time.monotonic() < fin:
        time.sleep(0.2)


def _aplicar(a: argparse.Namespace, rampa: color.Rampa, descripcion: str | None = None) -> int:
    monitores = display.elegir_monitores("principal" if a.monitor is None else a.monitor, display.listar_monitores())
    descripcion, destino = descripcion or _descripcion(a), _destino(monitores)
    with display.SesionGamma(monitores) as sesion:
        for m in sesion.originales_modificados():
            print(f"Aviso: el monitor {m.numero} ya tenía una rampa modificada (otra herramienta "
                  "o un perfil de color); al salir se restaurará esa.", file=sys.stderr)
        for m in sesion.aplicar(rampa):
            print(f"Aviso: el monitor {m.numero} aceptó la rampa, pero la lectura posterior no "
                  "coincide; el controlador puede estar limitándola.", file=sys.stderr)
        if a.persist:
            sesion.conservar()
            print(f"Aplicado {destino}: {descripcion}.")
            print("Aviso: la rampa se queda aplicada al terminar. Usa --reset para volver a la normal.")
            return OK
        pista = (f"Se restaurará en {f'{a.duration:g}'.replace('.', ',')} s."
                 if a.duration else "Pulsa Ctrl+C para restaurar.")
        print(f"Aplicado {destino}: {descripcion}. {pista}", flush=True)
        try:
            _esperar(a.duration)
        except KeyboardInterrupt:
            pass
    print("Pantalla restaurada.")
    return OK


def main(argv: list[str] | None = None) -> int:
    bitacora.asegurar_salida(__version__)  # sin consola (el .exe sin ventana) no hay stdout ni stderr: argparse fallaría
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(errors="replace")
    argumentos = _normalizar(list(sys.argv[1:] if argv is None else argv))
    if not argumentos:
        return _abrir_app()
    if argumentos == ["--oculto"]:
        return _abrir_app(oculto=True)
    try:
        a = _crear_parser().parse_args(argumentos)
    except SystemExit as salida:  # error de uso, --help o --version
        return salida.code if isinstance(salida.code, int) else OK
    problema = _comprobar_uso(a)
    if problema:
        return _error(problema, ERROR_USO)
    a.channel = a.channel or "all"
    try:
        if a.list:
            return _listar()
        if a.reset:
            return _reiniciar(a)
        if a.perfil is not None:
            return _perfil(a)
        rampa = color.construir_rampa_segura(_construir_ajuste(a))
        if a.simulate:
            return _simular(rampa)
        if _hay_app():
            return _error("Vislumbra está abierta y controla la pantalla. Cámbialo desde su panel, ciérrala "
                          "(Salir, en la bandeja) o desactívala con --reset.", ERROR_PANTALLA)
        return _aplicar(a, rampa)
    except color.RampaIlegible as e:
        return _error(f"{e} No se ha aplicado nada.", ERROR_VALOR)
    except color.ErrorColor as e:
        return _error(_con_opcion(str(e)), ERROR_VALOR)
    except display.ErrorPantalla as e:
        return _error(str(e), ERROR_PANTALLA)
    except KeyboardInterrupt:  # Ctrl+C fuera de la espera; la sesión ya restauró al salir
        print("Interrumpido. Pantalla restaurada.", file=sys.stderr)
        return INTERRUMPIDO


if __name__ == "__main__":
    sys.exit(main())
