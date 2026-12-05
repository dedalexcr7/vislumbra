# Plan de `vislumbra`

## Objetivo
Una app **gratuita** de Windows 11 sencilla para ajustar la imagen de la pantalla (brillo, contraste, gamma y color), pensada para ver mejor las zonas oscuras en juegos u otros usos. Reproduce lo que hace la pestaña de color de RivaTuner v2.24c, pero con una interfaz rápida y un control mucho más preciso.

**No está atada a ningún juego ni usuario concreto:** cada persona crea sus propios perfiles. La app solo trae un estado neutro («Normal»); los ajustes del autor son solo referencia para probar.

## Decisiones tomadas
| Tema | Decisión |
|---|---|
| Parámetros | Brillo, contraste, gamma (global y por canal R/G/B) y temperatura de color |
| Tecnología | Python 3.10 (ya instalado), entorno virtual dentro del proyecto |
| Uso | Icono en la bandeja + panel emergente + perfiles + atajos globales |
| Interfaz | Panel oscuro, compacto, sliders grandes con valor numérico editable |
| Nombre | **Vislumbra** (paquete y carpeta: `vislumbra`) |
| Licencia | Gratuita, bajo **GPL v3** (decidido por el autor para que las versiones derivadas sigan abiertas). El archivo `LICENSE` se añade en la fase 0 |
| Caso de prueba del autor | Tarkov, siempre en modo sin bordes (la rampa gamma funciona bien así) |
| Método | GDI gamma ramp, el mismo que usa RivaTuner (su ventana lo indica: «Control via: GDI gamma ramp») |
| Perfiles | Los crea el usuario; la app solo incluye «Normal» (neutro). Ver sección «Perfiles» |
| Precisión | Requisito clave: control fino y **modo preciso**. Ver sección «Control fino» |
| Enfoque de riesgo | Empezar con lo sencillo y seguro; lo avanzado solo si hace falta y con OK |
| Repositorio | GitHub, **público** (decisión del autor; releases con actualización automática). `main` protegida: pull request con 1 aprobación |
| Registro | `REGISTRO.md`, una entrada por sesión |

Aclaración sobre anticheat: el cambio de gamma es del sistema, no se inyecta en el juego. Se cree que Tarkov usa BattlEye, pero no está verificado; la decisión de usarla es del usuario.

## Referencia: la ventana de RivaTuner v2.24c («Low-level color adjustment»)
Datos leídos de capturas del vídeo de referencia:
- Tres sliders: **Brillo** (−125 a 125), **Contraste** (−82 a 82) y **Gamma** (0,5 a 6,0).
- Selector de canales («All channels» o canal individual) y modo «classic B/C/G».
- Gráfico de la curva resultante, en vivo.
- Esquemas de color con nombre (guardar, borrar, elegir), botón «Defaults» y opción de aplicar al arrancar Windows.

### Perfiles
- Un perfil es simplemente **una configuración guardada por el usuario** (nombre + valores de brillo, contraste, gamma, canales y temperatura). Cada usuario crea los suyos, para el juego o uso que quiera.
- **No se incluyen perfiles de juegos** ni del autor. Solo existe «Normal» (neutro: brillo 0, contraste 0, gamma 1,0), que sirve de reinicio y no se puede borrar.
- Crear, renombrar, duplicar y borrar perfiles; cada uno puede tener un atajo de teclado opcional (y, en la fase 4, un proceso asociado).
- **Valores de referencia del autor, solo para pruebas** (leídos de las capturas de RivaTuner; no se distribuyen como perfiles): brillo 0 / contraste 5 / gamma 1,7 («oscuro») y brillo 0 / contraste 5 / gamma 2,5 («muy oscuro»).

### Calibración de la escala
Los rangos de RivaTuner (brillo −125 a 125, contraste −82 a 82, gamma 0,5 a 6,0) se usan como punto de partida, pero su fórmula exacta no se conoce y el autor ya no lo tiene instalado, así que **no hay comparación lado a lado**. Se calibra probando: en la sesión de test, el usuario mueve los valores de referencia y se decide a ojo cuánto cambia cada paso, ajustando la conversión interna hasta que se sienta razonable.

### Control fino (requisito clave)
Problema de la herramienta original: la escala es demasiado sensible; pasar de contraste 5 a 7 ya cambia mucho y el slider obliga a mover el ratón casi nada. La app nueva debe permitir ajustar con precisión:
- **Respuesta no lineal del slider:** más resolución cerca del valor neutro y de los valores habituales.
- **Mantener Shift mientras se arrastra:** el movimiento se reduce unas 10 veces (modo fino).
- **Rueda del ratón y flechas del teclado:** un paso pequeño fijo (gamma 0,01; contraste y brillo 0,1).
- **Campo numérico editable** junto a cada slider y botones − / + .
- **Zoom de rango (opcional):** una ventana de ±10 % alrededor del valor actual.
- **Modo preciso (interruptor, pensado para perfeccionistas):** los sliders pasan a tener un rango reducido alrededor del valor actual y pasos de 0,01 (o equivalente), con el campo numérico siempre visible. Se activa y desactiva desde el panel y con un atajo. Mientras no esté activo, la app usa el modo normal.
- Aplicación **en vivo** (sin botón «Apply») y sin congelar la interfaz: la rampa se aplica en un hilo aparte con debounce, y se reaplica sola si el juego o el sistema la reinician. El vídeo muestra que la app antigua «se queda pegada» entre cambios; la causa no está verificada, pero este diseño la evita.

### Competencia existente (no verificada a fondo)
La búsqueda web muestra herramientas parecidas: **GammaBoost+** (Steam, para Windows, con sliders de precisión de gamma, brillo y contraste; según el autor es de pago), **Gammy / DynaGammy** y otras. Vislumbra se diferencia por ser **gratuita** y por su control fino. Conviene mirar esas herramientas como referencia de interfaz y de problemas conocidos antes de la fase 2.

## Cómo funciona (diseño técnico)
- **Gamma, contraste y temperatura:** rampa de gamma de Windows (`SetDeviceGammaRamp` / `GetDeviceGammaRamp` de `gdi32`, vía `ctypes`), con un contexto de dispositivo por monitor (`EnumDisplayDevices` + `CreateDCW`).
- **Cálculo por canal** (valores de entrada normalizados `v = i/255`):
  1. gamma: `v = v ** (1 / gamma)`
  2. contraste: `v = (v - 0.5) * contraste + 0.5`
  3. brillo: `v = v + brillo`
  4. temperatura: multiplicar cada canal por el factor RGB del Kelvin elegido (6500 K = neutro)
  5. limitar a [0, 1] y escalar a 16 bits
- **Brillo por hardware** (opcional, fase aparte): `screen_brightness_control` (WMI en portátiles, DDC/CI en monitores externos). Es independiente del brillo por software de la rampa.
- **Atajos globales:** `RegisterHotKey` de Windows en un hilo propio (`ctypes`), **sin la librería `keyboard`**, que usa un gancho global que ve todas las teclas (ver `docs/plan-fase-3.md`). **Bandeja:** `pystray`. **Panel:** `tkinter` (sin dependencias pesadas).
- **Persistencia:** `%APPDATA%\Vislumbra\config.json` (perfiles, perfil activo y asignación por monitor; nunca dentro del repositorio).
- **Seguridad:** guardar la rampa original al arrancar y restaurarla al salir (`atexit`); opción «Restablecer» en la bandeja; atajo de emergencia (propuesta: `Ctrl+Alt+0`); rangos limitados; confirmación con reversión automática a los 10 s para valores extremos; reaplicar la rampa cada pocos segundos por si un juego la reinicia.

## Estructura de archivos prevista
```
vislumbra/
├─ CLAUDE.md          instrucciones de sesión
├─ PLAN.md            este documento
├─ REGISTRO.md        registro de trabajo
├─ README.md          (fase 0) descripción pública, sin datos personales
├─ requirements.txt
├─ .gitignore         .venv/, __pycache__/, config local
├─ vislumbra/
│  ├─ __main__.py     arranque y --reset
│  ├─ display.py      E/S con Windows: monitores, leer/aplicar/restaurar la rampa, sesión
│  ├─ color.py        funciones puras: cálculo de canales, Kelvin → RGB, validación de la rampa
│  ├─ escala.py       (fase 2) posición del deslizador ↔ valor, pasos y formato
│  ├─ perfiles.py     (fase 2) perfiles, perfil activo y asignación por monitor en JSON
│  ├─ estado.py       (fase 2) modelo del panel, sin Tk
│  ├─ aplicador.py    (fase 2) hilo que aplica y vigila la rampa
│  ├─ sistema.py      (fase 2) instancia única, eventos con nombre y DPI
│  ├─ panel.py        (fase 2) panel emergente
│  ├─ tray.py         (fase 2) icono de bandeja
│  ├─ app.py          (fase 2) arranque y cierre de la app
│  ├─ atajos.py       (fase 3) combinaciones de teclas, validación y valores por defecto (lógica pura)
│  ├─ teclado.py      (fase 3) atajos globales con RegisterHotKey en su propio hilo
│  ├─ bitacora.py     (fase 6) registro de errores en %APPDATA% cuando no hay consola
│  ├─ energia.py      (I-14) ventana oculta que avisa de suspender, reanudar, bloqueo de sesión y cambios de pantalla
│  ├─ actualizaciones.py (fase 7) comprobar versiones nuevas en las releases de GitHub (única conexión de la app)
│  ├─ paquete.py      (fase 8) descargar, verificar (SHA-256, zip seguro) y descomprimir la versión nueva
│  ├─ actualizador.py (fase 8) el ayudante que reemplaza los archivos (se empaqueta como Actualizador.exe)
│  ├─ instalacion.py  (fase 8) dónde está instalada la app y si puede actualizarse sola ahí
│  └─ watcher.py      perfil automático por proceso (fase 4)
├─ assets/            (fase 2) logo e iconos
├─ herramientas/      (fase 2) generar_iconos.py; (fase 6) lanzador.py, vislumbra.spec, compilar.py, probar_exe.py
└─ tests/             pytest sobre las funciones puras y lectura/escritura de rampa
```

## Fases
Cada fase termina con una entrada en `REGISTRO.md` y, si procede, un commit.

- **Fase 0 – Preparación:** entorno virtual, `requirements.txt`, `.gitignore`, `git init`, repositorio **privado** en GitHub (con OK del usuario antes del primer `push`), `README.md` básico.
- **Fase 1 – Núcleo:** `color.py` y `display.py`: aplicar, leer y restaurar la rampa, con una orden de terminal para probarla (`python -m vislumbra --gamma 1.4`, `--reset`). Sin interfaz todavía.
- **Fase 2 – Panel, bandeja y perfiles** (**implementada**, pendiente de test; plan: `docs/plan-fase-2.md`):
  - Panel con sliders por canal y opción «vincular canales»: brillo, contraste, gamma y temperatura. Incluye control fino y modo preciso, gráfico de la curva, restablecer y A/B.
  - Perfiles creados por el usuario: crear, guardar, guardar como, renombrar y borrar. Solo «Normal» viene incluido.
  - **Cada monitor sigue al perfil activo o tiene un perfil fijo**; por ejemplo, un monitor de código con su propio ajuste que no cambia al cambiar el perfil activo.
  - Cambio de perfil desde el panel, desde la bandeja y con `--perfil`.
  - Vigilancia que vuelve a aplicar la rampa si algo la reinicia, e instancia única.
- **Fase 3 – Atajos globales y menú para personalizarlos** (**implementada**, pendiente de probar pulsando y en un juego; plan: `docs/plan-fase-3.md`):
  - Acciones: siguiente y anterior perfil, uno por perfil (también «Normal»), A/B, activo, mostrar u ocultar el panel, modo preciso y **emergencia** (suelta la pantalla sin pasar por la interfaz).
  - Menú «Atajos…» para grabar, cambiar y quitar combinaciones, con detección de conflictos con otras aplicaciones y aviso de AltGr, y aviso opcional al usar un atajo (ninguno, sonido o notificación).
  - Se quita la dependencia `keyboard`.
  - **Aparcado para después:** duplicar, reordenar, importar y exportar perfiles y atajos; ajuste rápido de gamma o brillo con atajos.
- **Fase 4 – Perfil por juego** (**implementada**, pendiente de probar en un juego; ver `REGISTRO.md`): el usuario asocia a un perfil el `.exe` de cualquier juego o programa; la app lo detecta, aplica el perfil y restaura al cerrarlo.
- **Fase 5 – Avanzado (solo si la 1–3 se quedan cortas):** ampliar el rango de la rampa con la clave de registro `GdiICMGammaRange`, o usar la API del driver (NVAPI / AMD ADL). **Requiere preguntar y tener un plan de reversión antes de tocar nada.**
- **Fase 6 – Empaquetado** (**implementada**, pendiente de test con la app compilada abierta; plan: `docs/plan-fase-6.md`; detalle en `REGISTRO.md`):
  - PyInstaller en carpeta (`onedir`) repartida en `.zip`, con **dos ejecutables**: `Vislumbra.exe` (sin consola) y `vislumbra-cli.exe` (con consola, para `--list`, `--reset`, `--perfil`).
  - Arreglo de `stdout`/`stderr` nulos sin consola (hoy `--help`, `--version` y los errores de uso fallan) y registro de errores en `%APPDATA%\Vislumbra\vislumbra.log`.
  - Script de compilación y prueba de humo en `herramientas/`; `pyinstaller` solo en `requirements-build.txt`.
  - «Iniciar con Windows» ya apunta al `.exe` (casilla opcional, sin registro); se prueba con el `.exe` real. Firma, instalador y release quedan fuera.

- **Fase 7 – Ajustes y actualizaciones, versión 1.1.5** (**implementada y publicada en la 1.1.5**, pendiente de que el autor la pruebe a fondo; plan: `docs/plan-fase-7.md`): engranaje en el panel y ventana de Ajustes con **Actualizaciones** (buscar, descargar, novedades y casilla «Buscar al abrir la app», desmarcada por defecto) y **Atajos** (el botón sale del panel). Primer acceso a la red de la app, aprobado por el autor y acotado a las releases de GitHub. **Queda para la siguiente versión:** la sección «General» de Ajustes (Iniciar con Windows y demás), el icono en la barra de tareas y desconectar pantallas.

- **Fase 8 – Actualización automática** (**implementada y publicada en la 1.2.0**; plan aprobado: `docs/plan-fase-8.md`): «Actualizar ahora» descarga la versión nueva (solo de las releases del repositorio, con comprobación del SHA-256 de GitHub, del propietario, de la versión y del zip), cierra la app y un ayudante (`Actualizador.exe`, tercer ejecutable) reemplaza los archivos con copia de seguridad y vuelta atrás si la nueva no arranca, conservando `%APPDATA%\Vislumbra`. También: punto de aviso en el engranaje y entrada en la bandeja cuando hay versión nueva, y aviso «se actualizó de X a Y» al arrancar. **Pendiente:** probarla de punta a punta (hacen falta dos releases: la 1.2.0, que se instala a mano, y una posterior).

- **Fase 10 – Interfaz, edición opcional, escalado, temas y GitHub** (plan aprobado: `docs/plan-fase-10.md`; medidas en `docs/medidas-interfaz.md`; la fase 9, apagar y encender pantallas, está en `docs/plan-fase-9.md`):
  - Etapas: línea base y maqueta del tema; pulido visual (casilla, curva, pestaña) con Pillow y caché; icono único; tamaño de la interfaz; **edición opcional** («Normal» nunca se edita; «Nuevo perfil» y «Editar»; el perfil activo arranca en «Normal» más los monitores fijos); temas (el actual idéntico y «Atardecer» beta); GitHub profesional.
  - **Reglas:** sin tocar la lógica de pantalla; cada etapa se mide antes y después; nada de trabajo con el panel oculto ni de efectos que pesen; **ninguna consulta de fondo a más de 1,5 s**; la optimización de consumo (3,5 % de un núcleo en reposo, medido) se aplaza al final; el repositorio es público, así que nada de datos personales en lo que se suba.
  - **Aparcado:** rehacer la interfaz con otra tecnología (solo un prototipo comparativo opcional, con criterio de paso de rendimiento).
  - **Avance (29-nov, sesión de creación):** hechas la etapa 0 (herramienta de medida), la 1 (pulido visual), la 2 (icono único), la 3 (tamaño de la interfaz, con límite de pantalla y esquina agarrable) y la 4 (edición opcional y arranque en «Normal»), **sin publicar y a falta de que el autor las mire**. Siguen la 5 (temas; necesita la imagen de referencia de la paleta), la 7 (GitHub) y, al final, la 0b (optimización). Detalle en `REGISTRO.md`.

- **Fase 11 – Mejoras por etapas, versiones 1.5.0 a 2.0.0** (plan **aprobado por el autor el 2026-12-04**: `docs/plan-etapas-ideas.md`; las 82 ideas y su esfuerzo y riesgo, en `docs/ideas-mejoras.md`):
  - Etapa 0 (puerta previa): el autor prueba la 1.4.0 publicada. Después, seis bloques: **1.5.0** (etapas 1 a 5: datos y arranque seguros, terminal y diagnóstico, GitHub y CI, atajos y ayuda, Ajustes y mantenimiento), **1.6.0** (6 a 8: tamaño y posición del panel, botón único contextual, gestión de perfiles), **1.7.0** (9 y 10: patrón de oscuros y primer arranque, automatismos), **1.8.0** (11 y 12: edición avanzada y avisos), **1.9.0** (13 a 15: temas, pulido final y consumo, README) y **2.0.0** (16 y 17: inglés y distribución).
  - **Reglas:** una etapa por sesión de creación y luego una de test; las pesadas (botón único, asistentes, temas, inglés) van solas, y el botón único con plan propio y OK; rama por etapa; cada versión se publica solo tras el test del autor; las ideas con ⚠ piden OK una por una. La etapa 4 de la fase 10 (petición B) pasa a ser la etapa 7 de esta fase, y las etapas 5, 7 y 0b de la fase 10 pasan a las etapas 13, 15 y 14.
  - **Fuera del calendario («laboratorio»):** editor de curva (41), brillo por hardware (45, 46), saturación (47) y daltonismo (48); riesgo alto, solo con prototipo y OK.
  - **Supuestos al aprobar** (el autor no respondió a estas dos preguntas; se anotan por defecto y puede cambiarlos): la idea 16 (escala entre monitores) queda al final de la etapa 6 y se aparca si la 18 no sale limpia; la CI (idea 7) va dentro de la etapa 3, no antes.
  - **Avance (2026-12-05, sesión de creación):** etapa 0 dada por buena por el autor (la 1.4.0 le funciona). **Etapa 1 hecha en la rama `etapa-1-datos-seguros`, sin fusionar ni publicar y a falta de test**: copias de `config.json` y recuperación (`vislumbra/respaldo.py`), migraciones de versión de la configuración, marcador de sesión viva (`vislumbra/sesionviva.py`), «Partir de la rampa neutra» en el menú de la bandeja y comprobación de la instalación (`instalacion.faltantes`). Detalle y lista de comprobación en `REGISTRO.md`.
  - **Siguiente:** test de la etapa 1 por el autor y, después, la etapa 2 (terminal, diagnóstico y soporte).

## Ideas (sin planificar)
Propuestas del autor, aún sin diseño ni fase. Las decisiones ya tomadas por él figuran como tales. Antes de implementarlas se planifican (`docs/plan-fase-N.md`) y se pide OK.

- **Icono en la barra de tareas mientras el panel está desplegado** (**hecho y publicado en la 1.2.2**; decidido por el autor; además el panel ya no es «siempre encima»):
  - Con el panel abierto, la app aparece como una aplicación más en la barra de tareas, con botón de minimizar.
  - **Minimizar** deja la app en la barra de tareas (no la manda a la bandeja).
  - **Cerrar el panel** la manda a los iconos ocultos de la bandeja, y el icono de la barra de tareas desaparece.
  - **Arranque con Windows:** sigue oculto, solo en la bandeja; el icono de la barra de tareas aparece únicamente cuando se abre el panel.
- **Ajustes** (**hecho en la 1.1.5 y reorganizado por secciones con una barra lateral en la 1.1.6**: General con «Programas…» y «Atajos de teclado…», Actualizaciones y Avanzado (vacía, para opciones extra); falta mover a General «Iniciar con Windows» y las demás opciones generales; decidido por el autor): un menú o ventana aparte, abierto con un **botón de engranaje** (solo icono, mismo estilo de diseño que el resto) abajo a la derecha del panel, en el hueco vacío de esa esquina, para ahorrar espacio en el panel principal. Con tres secciones:
  1. **General:** de momento solo «Iniciar con Windows» (hoy solo está en el menú de la bandeja).
  2. **Atajos:** lo que hoy hace el botón «Atajos…» del panel (que se retira del panel; el acceso desde la bandeja se mantiene).
  3. **Actualizaciones:**
     - botón para **comprobar si hay una versión nueva**;
     - **casilla** para comprobar automáticamente cada vez que se abre la app (propuesta: desmarcada por defecto);
     - debajo, un texto con las **novedades de cada versión**.
  - A decidir: qué otras entradas se quedan también en el menú de la bandeja; dónde van otras opciones generales (p. ej. el aviso al usar un atajo).
- **Detalles de la comprobación de actualizaciones** (a decidir antes de implementarla):
  - Fuente: las *releases* de GitHub. El repositorio es **público desde la 1.0.0**, así que se pueden leer sin credenciales y las notas de cada versión salen de ahí.
  - Es la primera vez que la app accedería a la red: debe poder hacerse sin enviar datos personales ni identificadores, y requiere OK explícito (regla de seguridad del proyecto). Sin red, el fallo debe ser silencioso y no bloquear el arranque.
  - Solo avisa y abre la página de descarga; descargar e instalar solos queda fuera (firma, integridad).

- **Desconectar y volver a conectar pantallas** (**casillas implementadas, sin probar en pantalla real; plan en `docs/plan-fase-9.md`**; idea del autor; replica «Desconectar esta pantalla» de Configuración de Windows › Sistema › Pantalla): control por monitor desde Vislumbra, sin pasar por Configuración. Es la opción «B» de la valoración de factibilidad (cambia la configuración de pantallas del sistema, sin drivers ni registro). A decidir y comprobar antes de implementarla:
  - **API:** a investigar cuál usa Windows por debajo (`SetDisplayConfig` o `ChangeDisplaySettingsEx`) y probarlo sin riesgo; no está verificado.
  - **Seguridad (regla del proyecto: «cambios del sistema, preguntar»):** nunca permitir desconectar la última pantalla activa; guardar la disposición anterior (posición y modo de cada monitor) para poder restaurarla; confirmación con cuenta atrás que revierta sola si el usuario no la acepta; vía de recuperación aunque la app falle (atajo de emergencia y `--reset`/orden de CLI que reconecten todo).
  - **Interacción con la app:** un monitor desconectado desaparece de la lista; los perfiles fijos por monitor, la vigilancia de la rampa y los programas por monitor deben tolerarlo y recuperarlo al reconectar. Se solapa con la incidencia I-14 (cambios de pantalla); conviene resolverla antes.
  - **Interfaz (decidida por el autor):** una **casilla dentro de cada pestaña de monitor** del panel (los recuadros «Monitor N» que ya existen), **en el lado derecho del recuadro**, con el mismo estilo de diseño que el resto de controles (el texto del monitor sigue a la izquierda), marcada si el monitor está activo; desmarcarla lo desconecta y marcarla lo reconecta. Es la forma sencilla de controlar cómo se ve cada pantalla y si se usa, sin salir del panel.
    - Pulsar la casilla solo la cambia; pulsar el resto del recuadro sigue eligiendo el monitor que se edita (hoy todo el recuadro es un solo clic).
    - Si queda **un solo monitor activo**, su casilla se **oscurece y no se puede desmarcar** (nunca se queda el equipo sin pantalla).
    - Con **un solo monitor conectado**, ni las pestañas ni las casillas aparecen (como hoy las pestañas).
    - Un monitor desconectado debe **seguir apareciendo** como pestaña (atenuada, sin deslizadores) para poder volver a marcarlo; hoy la lista se construye con los monitores activos y habrá que mantener también los desconectados.
  - **Motivo (multiuso de pantallas):** decidir qué monitores se usan en cada momento junto a su perfil; por ejemplo, dejar solo el del juego encendido y volver a sumar el resto al terminar, sin salir del panel.
  - **Al cerrar la app (decidido por el autor):** todo vuelve a la normalidad, es decir, se reconectan las pantallas y se restaura la disposición guardada. Que Windows reagrupe las ventanas al desconectar y reconectar no es un problema (ya lo hace él). Si la app muere sin poder restaurar, siguen valiendo el atajo de emergencia y la orden de CLI.
  - **Descartado por el autor:** el atajo de apagar la señal de todas las pantallas (opción «A»); no gusta cómo funciona.
  - **Para la sesión de test (solo anotado, sin probar):** qué hace Windows al desconectar el monitor principal (qué monitor pasa a serlo y si las demás pantallas quedan como estaban); la app no debe encender ni apagar nada por su cuenta, solo lo marcado en las casillas.

- **Saturación como complemento opcional, «Vislumbra Color»** (idea del autor; nombre provisional, escrito «Vsilumbra color» en el encargo y corregido aquí): la saturación se hace aparte, como una extensión que se instala de forma opcional, y no dentro de la app principal. **Hay que analizar cómo funcionaría en formato de complemento** (plugin) antes de decidir nada. Puntos de partida:
  - **El motivo técnico ya está estudiado** en `docs/ideas-captura-saturacion-y-confianza.md` §2: con la rampa de gamma no se puede saturar; hacen falta una matriz de color (`MagSetFullscreenColorEffect`, que cubre todo el escritorio y no distingue monitores) o las funciones de cada fabricante (NVAPI, ADL; es la fase 5, con OK y plan de reversión). Eso es lo que justifica separarlo: lo que arrastra más riesgo y más dependencias queda fuera del núcleo sencillo.
  - **Formas posibles (hipótesis, sin evaluar):** (a) un paquete Python que la app detecta y carga; (b) un programa aparte, instalable por separado, que se acopla a Vislumbra (o funciona solo) y se comunica con él. El `.exe` se compila con PyInstaller, y cargar código Python externo en una app empaquetada no es trivial; la opción (b) podría ser más realista.
  - **A analizar:** cómo se descubre y se carga o se acopla; qué datos comparten (perfiles, monitores, la casilla de monitor activo); si la saturación se guarda dentro de los perfiles o en los suyos; qué pasa con la app principal si el complemento falla o falta; cómo conviven la matriz de color y la rampa de gamma (sin verificar que se compongan); y las pruebas pendientes de captura (si OBS lo ve) del documento citado.
  - **Reglas del proyecto:** un complemento ejecuta código que no es del núcleo, así que hay que decidir cómo se instala y se confía en él (cada dependencia, GPL v3 compatible); y lo de NVAPI/ADL sigue requiriendo preguntar antes. La instalación sería opcional y no puede hacer que Vislumbra deje de funcionar sin él.
  - **Sin fase ni decisión:** solo idea. Se analiza el formato antes de planificarla.

## Riesgos conocidos
- Windows ignora rampas muy alejadas de la lineal; el efecto puede ser más suave que en RivaTuner antiguo. Esto se mide en la primera sesión de test antes de pasar a la fase 5.
- Algunos monitores externos no aceptan DDC/CI; el brillo por hardware puede no funcionar.
- Los atajos con `RegisterHotKey` pueden no saltar con una ventana ejecutada como administrador, o con un juego en pantalla completa exclusiva (sin verificar; se prueba en el test de la fase 3). Una combinación solo la puede tener una aplicación.
- Si la app muere sin restaurar, la rampa queda aplicada hasta reiniciar o ejecutar `--reset`.

## Revisión del repositorio público
El repositorio **ya es público** (decisión del autor). Esta lista sigue pendiente: lo que no se haya hecho es deuda, no un requisito previo.
- Buscar rutas personales, correos, nombres y claves en todo el historial, no solo en los archivos actuales.
- Licencia GPL v3 elegida: comprobar que todas las dependencias (`pystray`, `Pillow`, `screen_brightness_control` si llega a usarse, etc.; `keyboard` ya se quitó; `pyinstaller` solo compila: GPLv2+ con excepción del cargador, comprobado el 2026-11-27) son compatibles con GPL v3 y dejar constancia de ello.
- Decidir con el autor qué nombre va en el aviso de copyright («Copyright 2026 …»): nombre real o solo el usuario de GitHub.
- Revisar que el README no afirme nada sin verificar (compatibilidad con anticheats, por ejemplo).
- Confirmar la autoría y la licencia del logo (ver «Logo» en «Pendiente de decidir»).

## Nombre
**Vislumbra** (confirmado por el autor; de «vislumbrar»: ver algo con poca claridad). Paquete y carpeta: `vislumbra`.
Comprobado el 2026-11-26: la búsqueda web no encuentra ninguna app, programa o juego con ese nombre; 0 repositorios en GitHub con ese nombre en el título; el nombre de usuario/organización `vislumbra` en GitHub está libre; libre en PyPI.
**No comprobado:** marcas registradas, Microsoft Store, Steam y nombres parecidos en otros idiomas. Existe un repositorio con el nombre cercano «Vislumbre» (otra palabra, sin relación con pantallas), y por eso se eligió la forma «Vislumbra».
Descartados: «Nictalope» (válido, pero no elegido), «Candil» (187 repos) y «Tenebra» (197 repos).

## Pendiente de decidir
- Nombre para el aviso de copyright del `LICENSE` (ver arriba).
- **Logo:** el usuario aportó un icono hecho con ChatGPT (PNG 1254×1254, en la raíz, sin versionar). En la fase 2 se guarda en `assets/` y los iconos de la bandeja (solo el glifo, transparente) se generan por script. **Pendiente antes de hacer público el repositorio:** revisar los términos vigentes de OpenAI sobre la propiedad de lo generado y anotarlo en el README.
- Visibilidad del repositorio: **público** (decidido por el autor; confirmado con `gh repo view` el 2026-11-30).
- ~~Cuenta de GitHub~~ → resuelto: `github.com/dedalexcr7` (verificada, existe). Repositorio previsto: `dedalexcr7/vislumbra`, libre el 2026-11-26. Se crea **privado**, con OK del usuario antes del primer `push`.
