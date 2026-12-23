# SPDX-License-Identifier: GPL-3.0-or-later
"""Perfiles, perfil activo y asignación por monitor, con guardado atómico en ``%APPDATA%``.

No toca la pantalla. Solo el sistema de archivos, y únicamente en la ruta que se le da
(por defecto ``%APPDATA%\\Vislumbra\\config.json``; las pruebas usan una carpeta temporal).

Reglas:
- «Normal» es fijo: no se guarda, no se edita y no se borra. Un monitor en Normal no se
  toca (se le devuelve su rampa original).
- Cada monitor «sigue al perfil activo» o tiene un perfil fijo. La clave del monitor
  contiene datos del equipo y solo vive en este archivo, fuera del repositorio.
- Nunca se aplica un ajuste leído del disco sin validarlo.
"""

from __future__ import annotations

import copy
import json
import math
import os
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import color, respaldo
from .atajos import Atajos
from .color import Ajuste, AjusteCanal
from .programas import ALCANCE_ACTIVO, Asociacion, ErrorPrograma, normalizar_alcance, normalizar_exe

NORMAL = "Normal"
VERSION = 1
ASIGNACION_ACTIVO = "activo"
ASIGNACION_FIJO = "fijo"
NOMBRE_MAX = 40
NOMBRE_ARCHIVO = "config.json"
SIGUIENTE = "siguiente"  # palabra reservada de ``--perfil siguiente``


class ErrorPerfil(ValueError):
    """Error de perfiles o de configuración; el mensaje va en español."""


class PerfilNoEncontrado(ErrorPerfil):
    pass


class ErrorVersionNueva(ErrorPerfil):
    """El archivo lo escribió una versión de Vislumbra más nueva que esta: no está dañado y no hay que tocarlo."""

    def __init__(self, version: int):
        super().__init__(f"el archivo es de una versión de configuración más nueva ({version}).")
        self.version = version


# ``MIGRACIONES[n]`` convierte el contenido de la versión ``n`` en el de la ``n + 1``. Hoy no hay ninguna: los campos añadidos
# desde la 1.0 son opcionales y no obligaron a subir ``VERSION``. Si algún día un cambio no es compatible, se sube ``VERSION`` y se
# añade aquí la función, con un archivo de ejemplo de la versión anterior en ``tests/datos/``.
MIGRACIONES: dict[int, Callable[[dict], dict]] = {}


def migrar(datos: dict) -> dict:
    """Lleva el contenido de un archivo antiguo a la versión actual (sin tocar el original). Lanza ``ErrorPerfil`` si la versión
    no se reconoce, ``ErrorVersionNueva`` si es de una versión futura."""
    version = datos.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ErrorPerfil(f"versión de configuración no reconocida ({version!r}).")
    if version > VERSION:
        raise ErrorVersionNueva(version)
    if version < 1:
        raise ErrorPerfil(f"versión de configuración no reconocida ({version!r}).")
    datos = copy.deepcopy(datos)
    while version < VERSION:
        paso = MIGRACIONES.get(version)
        if paso is None:
            raise ErrorPerfil(f"no se sabe leer la versión {version} de la configuración.")
        try:
            datos = paso(datos)
        except Exception as e:  # noqa: BLE001 - una migración rota no debe impedir el arranque: el archivo se aparta como dañado
            raise ErrorPerfil(f"falló la migración desde la versión {version} ({e!r}).") from None
        version += 1
        datos["version"] = version
    return datos


@dataclass(frozen=True)
class Perfil:
    nombre: str
    ajuste: Ajuste = field(default_factory=Ajuste)
    vinculado: bool = True  # R, G y B se mueven a la vez

    @property
    def es_normal(self) -> bool:
        return _clave(self.nombre) == _clave(NORMAL)

    def con_ajuste(self, ajuste: Ajuste, vinculado: bool | None = None) -> "Perfil":
        return replace(self, ajuste=ajuste, vinculado=self.vinculado if vinculado is None else vinculado)


PERFIL_NORMAL = Perfil(NORMAL)


MAX_BYTES = 1_000_000  # un config.json real ocupa unos pocos KB
INTENTOS_LECTURA, PAUSA_LECTURA = 3, 0.1


def _clave(nombre: str) -> str:
    return nombre.strip().casefold()


# --- Archivo ----------------------------------------------------------------------------------
def carpeta_config() -> Path:
    """``%APPDATA%\\Vislumbra`` (no se crea hasta que se guarda algo)."""
    base = os.environ.get("APPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Vislumbra"


def ruta_config() -> Path:
    return carpeta_config() / NOMBRE_ARCHIVO


def _perfil_a_json(p: Perfil) -> dict:
    def canal(c: AjusteCanal) -> dict:
        return {"brillo": c.brillo, "contraste": c.contraste, "gamma": c.gamma}

    a = p.ajuste
    return {
        "nombre": p.nombre,
        "vinculado": p.vinculado,
        "canales": {"r": canal(a.r), "g": canal(a.g), "b": canal(a.b)},
        "temperatura": a.temperatura,
    }


def _numero(valor, que: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ErrorPerfil(f"{que} no es un número válido.")
    return float(valor)


def _perfil_de_json(d) -> Perfil:
    if not isinstance(d, dict):
        raise ErrorPerfil("un perfil no tiene el formato esperado.")
    nombre = d.get("nombre")
    if not isinstance(nombre, str):
        raise ErrorPerfil("un perfil no tiene nombre.")
    vinculado = d.get("vinculado", True)
    if not isinstance(vinculado, bool):
        raise ErrorPerfil(f"«{nombre}»: «vinculado» debe ser verdadero o falso.")
    canales = d.get("canales")
    if not isinstance(canales, dict):
        raise ErrorPerfil(f"«{nombre}»: faltan los canales.")
    leidos = {}
    for letra in "rgb":
        c = canales.get(letra)
        if not isinstance(c, dict):
            raise ErrorPerfil(f"«{nombre}»: falta el canal {letra.upper()}.")
        leidos[letra] = AjusteCanal(
            _numero(c.get("brillo", 0.0), f"«{nombre}»: el brillo"),
            _numero(c.get("contraste", 0.0), f"«{nombre}»: el contraste"),
            _numero(c.get("gamma", 1.0), f"«{nombre}»: la gamma"),
        )
    if vinculado:  # un archivo editado a mano no puede dejar canales distintos en un perfil vinculado
        leidos["g"] = leidos["b"] = leidos["r"]
    temperatura = _numero(d.get("temperatura", color.TEMPERATURA_NEUTRA), f"«{nombre}»: la temperatura")
    return Perfil(nombre, Ajuste(leidos["r"], leidos["g"], leidos["b"], temperatura), vinculado)

MAX_NOMBRE_MONITOR = 24  # caracteres del nombre que el usuario pone a un monitor
TAMANO_MIN, TAMANO_MAX = 70, 300  # % que multiplica la escala de Windows (100 = tal como la da Windows); el panel lo limita además a la pantalla
TAMANOS_PREDEFINIDOS = (70, 85, 100, 125, 150, 200)  # los de la lista de Ajustes (arrastrando la esquina vale cualquiera del rango)


@dataclass
class Configuracion:
    """Perfiles del usuario (sin Normal), perfil activo, asignación por monitor y programas asociados."""

    perfiles: list[Perfil] = field(default_factory=list)
    perfil_activo: str = NORMAL
    monitores: dict[str, str | None] = field(default_factory=dict)  # clave -> None (activo) o nombre fijo
    programas: list[Asociacion] = field(default_factory=list)  # programa (.exe) -> perfil que se activa solo
    atajos: Atajos = field(default_factory=Atajos.por_defecto)  # atajos de teclado globales
    actualizaciones_al_abrir: bool = False  # casilla de Ajustes: buscar versión nueva al abrir la app (desmarcada por defecto)
    apagado_multiple: bool = False  # casilla de Ajustes → Avanzado: activa el atajo de apagar las demás pantallas (desmarcada por defecto)
    tamano_interfaz: int = 100  # Ajustes → General: % que multiplica la escala de Windows (entre ``TAMANO_MIN`` y ``TAMANO_MAX``)
    monitores_visibles: dict[str, dict] = field(default_factory=dict)  # clave -> {"numero": n, "nombre": ""}: cómo se llama cada monitor y su lugar
    avisos_lectura: list[str] = field(default_factory=list, repr=False, compare=False)  # lo que se descartó al leer
    no_guardar: bool = field(default=False, repr=False, compare=False)  # el archivo no se pudo leer: no hay que sobrescribirlo

    # -- consulta
    def todos(self) -> list[Perfil]:
        return [PERFIL_NORMAL, *self.perfiles]

    def nombres(self) -> list[str]:
        return [p.nombre for p in self.todos()]

    def obtener(self, nombre: str) -> Perfil:
        for p in self.todos():
            if _clave(p.nombre) == _clave(nombre):
                return p
        raise PerfilNoEncontrado(f"el perfil «{nombre}» no existe.")

    def existe(self, nombre: str) -> bool:
        return any(_clave(p.nombre) == _clave(nombre) for p in self.todos())

    def activo(self) -> Perfil:
        return self.obtener(self.perfil_activo)

    def asignacion(self, clave: str) -> str | None:
        """``None`` si el monitor sigue al perfil activo; si no, el nombre de su perfil fijo."""
        fijo = self.monitores.get(clave)
        return fijo if fijo is not None and self.existe(fijo) else None

    def perfil_de_monitor(self, clave: str) -> Perfil:
        fijo = self.asignacion(clave)
        return self.obtener(fijo) if fijo is not None else self.activo()

    def nombre_libre(self) -> str:
        n = 1
        while self.existe(f"Perfil {n}"):
            n += 1
        return f"Perfil {n}"

    def validar_nombre(self, nombre: str, excepto: str | None = None) -> str:
        """Devuelve el nombre limpio o lanza ``ErrorPerfil``."""
        limpio = nombre.strip()
        if not limpio:
            raise ErrorPerfil("el nombre del perfil no puede estar vacío.")
        if len(limpio) > NOMBRE_MAX:
            raise ErrorPerfil(f"el nombre del perfil no puede pasar de {NOMBRE_MAX} caracteres.")
        if any(ord(c) < 32 for c in limpio):
            raise ErrorPerfil("el nombre del perfil no puede llevar caracteres de control.")
        if _clave(limpio) == _clave(NORMAL):
            raise ErrorPerfil(f"«{NORMAL}» es el perfil neutro y no se puede usar ese nombre.")
        if _clave(limpio) == SIGUIENTE:
            raise ErrorPerfil(f"«{limpio}» es una palabra reservada de la orden --perfil.")
        if self.existe(limpio) and (excepto is None or _clave(limpio) != _clave(excepto)):
            raise ErrorPerfil(f"ya existe un perfil llamado «{limpio}».")
        return limpio

    # -- cambios
    def guardar(self, perfil: Perfil) -> Perfil:
        """Crea el perfil o reemplaza el que tiene ese nombre. Normal no se puede guardar."""
        if perfil.es_normal:
            raise ErrorPerfil(f"«{NORMAL}» es fijo y no se puede modificar.")
        existente = next((i for i, p in enumerate(self.perfiles) if _clave(p.nombre) == _clave(perfil.nombre)), None)
        nombre = self.validar_nombre(perfil.nombre, excepto=perfil.nombre if existente is not None else None)
        color.construir_rampa_segura(perfil.ajuste)  # nunca se guarda un ajuste que no se podría aplicar
        nuevo = replace(perfil, nombre=nombre)
        if existente is None:
            self.perfiles.append(nuevo)
        else:
            self.perfiles[existente] = nuevo
        return nuevo

    def renombrar(self, viejo: str, nuevo: str) -> str:
        actual = self.obtener(viejo)
        if actual.es_normal:
            raise ErrorPerfil(f"«{NORMAL}» es fijo y no se puede renombrar.")
        limpio = self.validar_nombre(nuevo, excepto=actual.nombre)
        self.perfiles = [replace(p, nombre=limpio) if p is actual else p for p in self.perfiles]
        if _clave(self.perfil_activo) == _clave(actual.nombre):
            self.perfil_activo = limpio
        self.monitores = {
            k: (limpio if v is not None and _clave(v) == _clave(actual.nombre) else v)
            for k, v in self.monitores.items()
        }
        self.programas = [
            replace(a, perfil=limpio) if _clave(a.perfil) == _clave(actual.nombre) else a for a in self.programas
        ]
        self.atajos.renombrar_perfil(actual.nombre, limpio)
        return limpio

    def borrar(self, nombre: str) -> None:
        """Los monitores fijos a ese perfil pasan a seguir al activo; si era el activo, pasa a Normal."""
        actual = self.obtener(nombre)
        if actual.es_normal:
            raise ErrorPerfil(f"«{NORMAL}» es fijo y no se puede borrar.")
        self.perfiles = [p for p in self.perfiles if p is not actual]
        if _clave(self.perfil_activo) == _clave(actual.nombre):
            self.perfil_activo = NORMAL
        self.monitores = {
            k: (None if v is not None and _clave(v) == _clave(actual.nombre) else v)
            for k, v in self.monitores.items()
        }
        self.programas = [a for a in self.programas if _clave(a.perfil) != _clave(actual.nombre)]
        self.atajos.quitar_perfil(actual.nombre)

    def activar(self, nombre: str) -> Perfil:
        perfil = self.obtener(nombre)
        self.perfil_activo = perfil.nombre
        return perfil

    def siguiente(self) -> Perfil:
        """Activa el perfil que sigue al activo (da la vuelta al llegar al final)."""
        nombres = self.nombres()
        i = next((i for i, n in enumerate(nombres) if _clave(n) == _clave(self.perfil_activo)), -1)
        return self.activar(nombres[(i + 1) % len(nombres)])

    def asociar(self, exe: str, perfil: str, alcance: str = ALCANCE_ACTIVO) -> Asociacion:
        """Asocia un programa a un perfil (reemplaza la asociación anterior de ese programa)."""
        try:
            e = normalizar_exe(exe)
        except ErrorPrograma as err:
            raise ErrorPerfil(str(err)) from None
        nueva = Asociacion(e, self.obtener(perfil).nombre, normalizar_alcance(alcance))
        self.programas = [a for a in self.programas if a.exe != e] + [nueva]
        return nueva

    def desasociar(self, exe: str) -> None:
        try:
            e = normalizar_exe(exe)
        except ErrorPrograma as err:
            raise ErrorPerfil(str(err)) from None
        self.programas = [a for a in self.programas if a.exe != e]

    def asignar(self, clave: str, perfil_fijo: str | None) -> None:
        """``None``: el monitor sigue al perfil activo; si no, queda fijo a ese perfil."""
        if perfil_fijo is None:
            self.monitores[clave] = None
        else:
            self.monitores[clave] = self.obtener(perfil_fijo).nombre

    # -- JSON
    def a_json(self) -> dict:
        return {
            "version": VERSION,
            "perfiles": [_perfil_a_json(p) for p in self.perfiles],
            "perfil_activo": self.perfil_activo,
            "programas": [{"exe": a.exe, "perfil": a.perfil, "alcance": a.alcance} for a in self.programas],
            "atajos": self.atajos.a_json(),
            "ajustes": {
                "actualizaciones_al_abrir": self.actualizaciones_al_abrir, "apagado_multiple": self.apagado_multiple,
                "tamano_interfaz": self.tamano_interfaz,
            },
            "monitores": {
                k: ({"asignacion": ASIGNACION_ACTIVO} if v is None
                    else {"asignacion": ASIGNACION_FIJO, "perfil": v})
                for k, v in self.monitores.items()
            },
            "monitores_visibles": {k: {"numero": v["numero"], "nombre": v["nombre"]} for k, v in self.monitores_visibles.items()},
        }

    @classmethod
    def de_json(cls, datos) -> "Configuracion":
        """Valida todo el contenido; lanza ``ErrorPerfil`` si algo no es válido o no es seguro."""
        if not isinstance(datos, dict):
            raise ErrorPerfil("el archivo no tiene el formato esperado.")
        datos = migrar(datos)  # versión desconocida o futura: error; antigua: se lleva a la actual
        conf = cls()
        lista = datos.get("perfiles", [])
        if not isinstance(lista, list):
            raise ErrorPerfil("la lista de perfiles no tiene el formato esperado.")
        for d in lista:
            perfil = _perfil_de_json(d)
            if conf.existe(perfil.nombre):
                raise ErrorPerfil(f"el perfil «{perfil.nombre}» está repetido.")
            conf.guardar(perfil)  # valida nombre, rangos y que la rampa sea aplicable
        activo = datos.get("perfil_activo", NORMAL)
        conf.perfil_activo = conf.obtener(activo).nombre if isinstance(activo, str) and conf.existe(activo) else NORMAL
        monitores = datos.get("monitores", {})
        if not isinstance(monitores, dict):
            raise ErrorPerfil("la asignación de monitores no tiene el formato esperado.")
        for clave, d in monitores.items():
            if not isinstance(d, dict):
                raise ErrorPerfil("la asignación de un monitor no tiene el formato esperado.")
            fijo = d.get("perfil") if d.get("asignacion") == ASIGNACION_FIJO else None
            # Un perfil fijo que ya no existe se trata como «sigue al activo».
            conf.monitores[str(clave)] = conf.obtener(fijo).nombre if isinstance(fijo, str) and conf.existe(fijo) else None
        lista_programas = datos.get("programas", [])
        if not isinstance(lista_programas, list):
            raise ErrorPerfil("la lista de programas no tiene el formato esperado.")
        for d in lista_programas:
            if not isinstance(d, dict) or not isinstance(d.get("exe"), str) or not isinstance(d.get("perfil"), str):
                raise ErrorPerfil("la asociación de un programa no tiene el formato esperado.")
            try:
                exe = normalizar_exe(d["exe"])
            except ErrorPrograma as err:
                raise ErrorPerfil(str(err)) from None
            # Un perfil que ya no existe o un programa repetido se ignoran (no hacen dañado el archivo).
            if conf.existe(d["perfil"]) and not any(a.exe == exe for a in conf.programas):
                conf.programas.append(Asociacion(exe, conf.obtener(d["perfil"]).nombre, normalizar_alcance(d.get("alcance"))))
        conf.atajos, conf.avisos_lectura = Atajos.de_json(datos.get("atajos"), perfiles=conf.nombres())
        visibles = datos.get("monitores_visibles", {})  # opcional: lo ilegible se ignora con un aviso
        if isinstance(visibles, dict):
            for clave, v in visibles.items():
                numero = v.get("numero") if isinstance(v, dict) else None
                nombre = v.get("nombre", "") if isinstance(v, dict) else None
                if isinstance(clave, str) and isinstance(numero, int) and not isinstance(numero, bool) and 1 <= numero <= 99 and isinstance(nombre, str):
                    conf.monitores_visibles[clave] = {"numero": numero, "nombre": nombre.strip()[:MAX_NOMBRE_MONITOR]}
                else:
                    conf.avisos_lectura.append("El nombre o el lugar de un monitor del archivo de configuración no es válido: se ignora.")
        else:
            conf.avisos_lectura.append("Los nombres de monitores del archivo de configuración no tenían el formato esperado.")
        if "ajustes" in datos:  # opcional (sigue siendo la versión 1): lo ilegible se ignora con un aviso
            ajustes = datos["ajustes"]
            valor = ajustes.get("actualizaciones_al_abrir", False) if isinstance(ajustes, dict) else None
            multiple = ajustes.get("apagado_multiple", False) if isinstance(ajustes, dict) else None
            if isinstance(valor, bool) and isinstance(multiple, bool):
                conf.actualizaciones_al_abrir, conf.apagado_multiple = valor, multiple
            else:
                conf.avisos_lectura.append("«ajustes» del archivo de configuración no es válido: se usan los valores por defecto.")
            if isinstance(ajustes, dict) and "tamano_interfaz" in ajustes:  # opcional: un archivo antiguo no lo trae
                tamano = ajustes["tamano_interfaz"]
                if isinstance(tamano, int) and not isinstance(tamano, bool) and TAMANO_MIN <= tamano <= TAMANO_MAX:
                    conf.tamano_interfaz = tamano
                else:
                    conf.avisos_lectura.append("El tamaño de la interfaz del archivo de configuración no es válido: se usa el de Windows (100 %).")
        return conf


def guardar_en(conf: Configuracion, ruta: Path | None = None) -> Path:
    """Escribe la configuración de forma atómica: a un temporal y después ``os.replace``."""
    ruta = Path(ruta) if ruta is not None else ruta_config()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    respaldo.copiar_antes_de_guardar(ruta)  # nunca falla: una copia que no se pueda hacer no impide guardar
    texto = json.dumps(conf.a_json(), ensure_ascii=False, indent=2)
    fd, temporal = tempfile.mkstemp(prefix=ruta.name + ".", suffix=".tmp", dir=ruta.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, ruta)
    except BaseException:
        try:
            os.unlink(temporal)
        except OSError:
            pass
        raise
    return ruta


def _apartar(ruta: Path, etiqueta: str = "dañado") -> Path:
    base = ruta.with_name(f"{ruta.stem}.{etiqueta}-{time.strftime('%Y%m%d-%H%M%S')}{ruta.suffix}")
    destino, n = base, 1
    while destino.exists():
        n += 1
        destino = base.with_name(f"{base.stem}-{n}{base.suffix}")
    os.replace(ruta, destino)
    return destino


def _leer_texto(ruta: Path) -> str:
    """El contenido del archivo, admitiendo BOM. Lanza ``OSError`` si no se puede leer y ``ValueError`` si no vale."""
    with ruta.open("rb") as f:
        datos = f.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise ErrorPerfil("el archivo es demasiado grande.")
    return datos.decode("utf-8-sig")


def _interpretar(texto: str) -> Configuracion:
    try:
        return Configuracion.de_json(json.loads(texto))
    except (RecursionError, OverflowError) as e:  # anidamiento o números desmesurados
        raise ErrorPerfil("tiene un contenido que no se puede interpretar.") from e


def _recuperar_de_copias(ruta: Path) -> tuple[Configuracion, str] | None:
    """La copia válida más reciente de ``ruta``: ``(configuración, nombre de la copia)``, o ``None`` si ninguna sirve."""
    for copia in respaldo.listar(ruta):
        try:
            conf = _interpretar(_leer_texto(copia))
        except (ValueError, OSError, color.ErrorColor):
            continue
        return conf, copia.name
    return None


def cargar(ruta: Path | None = None) -> tuple[Configuracion, list[str]]:
    """Lee la configuración. Devuelve ``(configuración, avisos)``.

    Si no existe, arranca con Normal sin avisos. Si está dañada o tiene valores no
    válidos o peligrosos, se aparta como ``config.dañado-<fecha>.json`` y se recupera la
    copia válida más reciente de la carpeta ``copias``; si no hay ninguna, se arranca con
    Normal. En ambos casos se avisa. Nunca lanza por un archivo malo.

    Que no se pueda **leer** (un antivirus o un sincronizador lo tienen abierto) no es que esté dañado: se reintenta y, si sigue
    igual, no se toca y la configuración devuelta lleva ``no_guardar``.
    """
    ruta = Path(ruta) if ruta is not None else ruta_config()
    if not ruta.exists():
        return Configuracion(), []
    for intento in range(INTENTOS_LECTURA):
        if intento:
            time.sleep(PAUSA_LECTURA)
        try:
            conf = _interpretar(_leer_texto(ruta))
            return conf, list(conf.avisos_lectura)
        except OSError as e:
            fallo = e
            continue
        except (ValueError, color.ErrorColor) as e:
            fallo = e
            break
    if isinstance(fallo, OSError):
        recuperada = _recuperar_de_copias(ruta)
        conf, nombre = recuperada if recuperada is not None else (Configuracion(), None)
        conf.no_guardar = True
        con_que = f"la copia «{nombre}»" if nombre else f"«{NORMAL}»"
        return conf, [f"No se pudo leer la configuración ({fallo.strerror or 'error de lectura'}). Se arranca con {con_que} y en esta sesión no se guardará nada."]
    try:
        raise fallo
    except ErrorVersionNueva as e:  # no está dañado: lo escribió una Vislumbra más nueva; se aparta intacto para no perderlo
        try:
            destino = _apartar(ruta, f"versión-{e.version}")
            donde = f"Se guardó como «{destino.name}»."
        except OSError:
            donde = "No se pudo apartar el archivo."
        return Configuracion(), [
            f"La configuración es de una versión de Vislumbra más nueva (formato {e.version}). Se arranca con «{NORMAL}». {donde} "
            "Actualiza Vislumbra para volver a usarla."
        ]
    except (ValueError, color.ErrorColor) as e:  # JSON roto, formato, rangos o rampa peligrosa
        motivo = str(e)
    try:
        destino = _apartar(ruta)
        donde = f"Se guardó una copia como «{destino.name}»."
        apartado = True
    except OSError:
        donde = "No se pudo apartar el archivo dañado; en esta sesión no se guardará nada."
        apartado = False
    recuperada = _recuperar_de_copias(ruta)
    if recuperada is None:
        conf = Configuracion(no_guardar=not apartado)
        return conf, [f"La configuración no era válida ({motivo}). Se arranca con «{NORMAL}». {donde}"]
    conf, nombre = recuperada
    conf.no_guardar = not apartado
    if apartado:
        try:
            guardar_en(conf, ruta)  # deja de nuevo un config.json válido (y no pierde la copia: la de ``copias`` sigue ahí)
        except OSError:
            pass
    return conf, [f"La configuración no era válida ({motivo}). Se recuperó la copia «{nombre}». {donde}", *conf.avisos_lectura]
