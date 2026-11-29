# Vislumbra

App **gratuita** y sencilla para Windows que ajusta la imagen de la pantalla: brillo, contraste, gamma (global y por canal R/G/B) y temperatura de color, desde un icono en la bandeja del sistema. Pensada para ver mejor las zonas oscuras en juegos y otros usos.

> **Versión 1.3.0.** Hecha y probada por una sola persona, en un solo equipo (Windows 11, 3 monitores). Funciona ahí, pero **no se ha probado en otros equipos, con otras tarjetas gráficas ni con juegos en pantalla completa exclusiva**. Si algo falla, abre una incidencia. Consulta `PLAN.md` para el diseño y `REGISTRO.md` para lo que está verificado y lo que no.

## Descargar (Windows 10 u 11, 64 bits)
1. En la página de [**Releases**](https://github.com/dedalexcr7/vislumbra/releases/latest) baja `Vislumbra-1.3.0-windows-x64.zip`.
2. **Extrae la carpeta entera** (clic derecho → «Extraer todo») en un sitio fijo, por ejemplo `Documentos\Vislumbra`, y abre `Vislumbra.exe`. No necesita instalación ni permisos de administrador. No lo ejecutes desde dentro del `.zip`.
3. Aparece el icono en la bandeja (junto al reloj; puede estar en la flecha `^`) y el panel.

**Windows puede avisar** («Windows protegió su PC»): el programa no está firmado, porque la firma de código es de pago. Para abrirlo: **Más información → Ejecutar de todas formas**. Si quieres comprobar que el archivo es el original, compara su huella SHA-256 con la de las notas de la release (`Get-FileHash .\Vislumbra-1.3.0-windows-x64.zip` en PowerShell). El código completo está en este repositorio y puedes compilarlo tú (ver más abajo).

**Si la pantalla se queda mal:** pulsa **Ctrl+Alt+0** (emergencia), o desde una terminal en la carpeta ejecuta `vislumbra-cli.exe --reset`. Cerrar la app con «Salir» también la restaura.

## Qué pretende ofrecer
- Control fino de los valores (modo preciso, rueda del ratón, campo numérico).
- Perfiles creados por cada usuario y atajos de teclado globales.
- Restauración de la pantalla original al salir y un atajo de emergencia.

## La app (panel y bandeja)
Requiere Windows y Python 3.10 o superior. Desde la carpeta del proyecto, con el entorno virtual activo (`pip install -r requirements.txt`):

```
python -m vislumbra          # abre la app: icono en la bandeja y panel
```

- **Panel:** brillo, contraste, gamma y temperatura, con canales R, G y B vinculados o separados. Cada deslizador admite arrastrar (con **Mayús**, 10 veces más lento), rueda del ratón y flechas, doble clic para volver al neutro y escribir el número (coma o punto). El **modo preciso** hace que el deslizador cubra solo una ventana pequeña alrededor del valor.
- **Perfiles:** «Normal» viene incluido y no se modifica. Al mover un deslizador con Normal, se crea «Perfil N» (sin guardar). Puedes guardar, guardar como, renombrar y borrar. Se guardan en `%APPDATA%\Vislumbra\config.json`, fuera del repositorio.
- **Monitores:** cada monitor **sigue al perfil activo** o tiene un **perfil fijo** (por ejemplo, uno de código con menos brillo que no cambia al cambiar de perfil).
- **A/B** muestra la pantalla normal un momento (también con la barra espaciadora); **Restablecer** pone el perfil en neutro durante 10 s con «Deshacer»; **Activo** la apaga del todo.
- **Seguridad:** el control se detiene en el último valor que Windows y el validador aceptan, un ajuste fuerte (más del 40 % de desviación) se deshace solo a los 10 s si no pulsas «Mantener», y al salir se restaura la pantalla original. Si algo cambia la rampa (un juego), la app la vuelve a aplicar; si es un conflicto continuo, avisa y deja de insistir.
- **Perfil automático por programa:** «Programas…» en **Ajustes → General** (en las versiones hasta la 1.1.5, también un botón del panel) o en el menú de la bandeja. Asocias un programa (por el nombre de su `.exe`, por ejemplo `juego.exe`, elegido entre los abiertos o escrito) a un perfil. Mientras el programa está abierto se activa ese perfil; al cerrarlo vuelve el que tenías. El perfil que pone un programa **no se guarda como tu perfil activo** (si el PC se apaga en mitad del juego, al volver tendrás el tuyo), y si cambias de perfil a mano durante el juego, se respeta tu cambio. Cada programa tiene un **alcance**: **el monitor donde esté** su ventana (los demás monitores no cambian, ni el perfil activo; sirve para tener todos los monitores con perfil fijo y que solo cambie el del juego, y el perfil sigue a la ventana si la arrastras a otro monitor; minimizar o hacer alt-tab no lo quita), **un monitor concreto** (siempre ese) o **el perfil activo** (cambia el perfil activo global). Al elegir un programa de la lista puedes cambiarle el perfil, el alcance e incluso el nombre con «Guardar cambios», sin borrarlo. Lo que ponen los programas nunca se guarda: al cerrarlos, cada monitor vuelve a su perfil fijo. Sobre un mismo monitor manda el último programa que se abrió. Solo se guarda el nombre del `.exe`, nunca la ruta, y se detecta leyendo la lista de procesos (como el Administrador de tareas), sin tocar el juego. Un programa ejecutado como administrador también se ve.
- **Ajustes y actualizaciones (desde la versión 1.1.5; por secciones desde la 1.1.6):** el **engranaje** abajo a la derecha del panel (o «Ajustes…» en la bandeja) abre la ventana de Ajustes. Se organiza por secciones con una **barra lateral**: **General** (con «Programas…» y «Atajos de teclado…»), **Actualizaciones** y **Avanzado** (por ahora vacía; ahí irán opciones extra). En Actualizaciones: **Buscar actualizaciones**, la casilla **«Buscar al abrir la app»** (desmarcada por defecto), las **novedades** de cada versión y, si hay una versión nueva, **«Actualizar ahora»** (ver más abajo; en las versiones hasta la 1.1.6 el botón solo abría la página de la release). Cuando hay una versión nueva se ve un **punto naranja en el engranaje** y una entrada «Hay una versión nueva…» arriba del menú de la bandeja. **Es lo único que usa internet** (ver «Cómo funciona»).
- **Actualización automática (desde la versión 1.2.0):** «Actualizar ahora» **descarga la versión nueva, la comprueba, cierra la app, reemplaza sus archivos en la misma carpeta y la vuelve a abrir**. Tus perfiles, atajos y ajustes están en `%APPDATA%\Vislumbra` (fuera de la carpeta de la app) y **no se tocan**; los archivos que hayas dejado en la carpeta de la app tampoco se borran. Antes de reemplazar se hace una **copia de seguridad** (`Vislumbra.anterior`); si la versión nueva no arranca, se **restaura la anterior** sola. Solo funciona con el `.exe`, si la carpeta permite escribir (no, por ejemplo, en «Archivos de programa») y hay espacio; si no, se explica y queda el enlace a la página de la release. La 1.2.0 es la primera con esta función, así que hay que instalarla a mano; la actualización automática empieza a partir de la siguiente.
- **Atajos de teclado globales:** funcionan con la app en la bandeja, con el panel oculto y con otra ventana delante. Por defecto: **Ctrl+Alt+P** siguiente perfil, **Ctrl+Alt+Mayús+P** perfil anterior, **Ctrl+Alt+B** comparar (A/B), **Ctrl+Alt+V** activo sí o no, **Ctrl+Alt+Mayús+V** mostrar u ocultar el panel y **Ctrl+Alt+0** **emergencia** (suelta la pantalla al instante, sin pasar por la interfaz, y deja la app desactivada). El engranaje de **Ajustes** del panel → «Atajos de teclado…» (o la entrada «Atajos…» de la bandeja) permite grabar otra combinación, quitarla, asignar un atajo a cada perfil (también a «Normal») y elegir el aviso al usarlos (ninguno, sonido o notificación). Avisa si otra aplicación ya tiene la combinación y si, con Ctrl+Alt, esa tecla escribe un carácter con AltGr (en el teclado de pruebas, solo la Q escribe «@»). Se usa `RegisterHotKey` de Windows: la app solo recibe las combinaciones registradas y **no ve el resto de teclas**; no pide permisos de administrador. Sin verificar: con un juego en primer plano o con una ventana ejecutada como administrador.
- **Iniciar con Windows (opcional, desactivado por defecto):** casilla en el menú de la bandeja. Crea un acceso directo `Vislumbra.lnk` en tu carpeta Inicio (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`), sin tocar el registro, y al iniciar sesión abre solo el icono (`--oculto`). Al desmarcarla se borra. Desde Python lanza `pythonw.exe -m vislumbra` del entorno virtual, así que **no muevas la carpeta del proyecto**; desde `Vislumbra.exe` apunta al propio `.exe` (**no muevas su carpeta**). En ambos casos la app avisa si el acceso apunta a algo que ya no existe.
- **Suspensión, sesión y pantallas:** al volver de suspender (también con la tapa de un portátil), desbloquear la sesión o cambiar las pantallas, la app espera un par de segundos, comprueba que todo siga vivo (aplicador, atajos, lista de monitores) y, si Windows aún no tiene las pantallas listas, **lo reintenta sola** cada pocos segundos. Cada aviso y cada comprobación quedan anotados con la hora (en `%APPDATA%\Vislumbra\vislumbra.log` con el `.exe`, o en la terminal con Python). Comprobado con simulaciones y con la app real recibiendo los avisos a mano; **sin comprobar con una suspensión real**.
- **Apagar y encender pantallas (desde la versión 1.3.0):** cada pestaña de monitor del panel lleva una **casilla abajo a la derecha**. Desmarcarla apaga esa pantalla al instante (como «Desconectar esta pantalla» de Configuración de Windows, sin ir a Configuración) y marcarla la enciende. La **última pantalla activa no se puede apagar**. Si apagas la principal, pasa a serlo **la de menor número** de las que quedan. Una pantalla apagada sigue como pestaña atenuada, y sus perfiles fijos se conservan. **Nada se guarda en Windows** (no usa el registro ni los drivers): al cerrar la app, al abrirla de nuevo, con la emergencia (**Ctrl+Alt+0**) y con `vislumbra-cli.exe --reset` se vuelven a encender las que Vislumbra apagó, y reiniciar el equipo lo devuelve todo. Al apagar o encender, Windows recoloca las ventanas, igual que con su propia función.
- **Atajo de apagado múltiple (opcional, desactivado por defecto):** en **Ajustes → Avanzado**, la casilla «Activar atajo de apagado múltiple». Al activarla aparece en «Atajos de teclado…» (por defecto **Ctrl+Alt+Mayús+A**). Al pulsarlo, tras una **cuenta atrás de 5 s** que se cancela volviendo a pulsarlo, se apagan **todas las pantallas menos la principal**; si ya están apagadas, lo mismo las enciende al instante.
- **Menú Inicio (desde la versión 1.3.0):** en **Ajustes → General**, la casilla «Mostrar Vislumbra en el menú Inicio» crea un acceso directo `Vislumbra.lnk` en tu carpeta de programas del menú Inicio (sin registro; se puede borrar a mano), para abrirla con la tecla Windows. Windows no deja fijarla sola al panel de Inicio: clic derecho en su entrada → «Anclar a Inicio».
- **Sin parpadeos al restaurar (1.3.0):** el panel reaparece ya pintado también al restaurarlo desde minimizado.
- **Como una aplicación más (desde la versión 1.2.2):** mientras el panel está abierto tiene su **botón en la barra de tareas** (y sale con Alt+Tab, con el icono de Vislumbra). La cabecera lleva **minimizar** (se queda en la barra de tareas; un clic en su botón la restaura) y la **✕**, que lo manda a la bandeja y quita el botón de la barra de tareas. **Ya no es «siempre encima»:** si usas otra aplicación, el panel pasa a segundo plano como cualquier ventana. Se trae al frente al pulsar el icono de la bandeja o el atajo; si ya se ve entero, ese mismo clic lo oculta, y si está tapado por otra ventana o minimizado, lo trae delante en vez de ocultarlo. Al iniciar con Windows sigue arrancando solo en la bandeja, sin botón en la barra.
- **Bandeja:** clic izquierdo muestra u oculta el panel. El menú permite activar o desactivar, cambiar de perfil, comparar y salir (restaura la pantalla).
- **Desde otra terminal:** `python -m vislumbra --perfil NOMBRE` (o `--perfil siguiente`) cambia el perfil activo de la app abierta; `python -m vislumbra --reset` la desactiva y devuelve la pantalla a la normal (es la salida de emergencia, junto con «Activo» y «Salir»). Con la app abierta, los ajustes sueltos (`--gamma`, etc.) se rechazan.

## Uso de la orden de terminal
Sin la app abierta, también se puede aplicar un ajuste desde la terminal:

```
python -m vislumbra --list                          # monitores activos
python -m vislumbra --simulate --gamma 1.4          # calcula la rampa, sin tocar la pantalla
python -m vislumbra --gamma 1.4                     # aplica; Ctrl+C restaura
python -m vislumbra --gamma 1.2 --duration 5        # aplica 5 segundos y restaura solo
python -m vislumbra --gamma 1.7 --contrast 5 --monitor todos
python -m vislumbra --channel r --gamma 1.5         # solo el canal rojo
python -m vislumbra --temp 4000                     # temperatura de color en kelvin
python -m vislumbra --perfil NOMBRE                 # aplica un perfil guardado (sin la app abierta)
python -m vislumbra --reset                         # rampa neutra en todos los monitores
```

Los decimales admiten punto o coma. Por defecto actúa sobre el monitor principal (`--monitor principal|todos|N`).
Mientras la orden está en marcha, la rampa se mantiene; al cerrarla (Ctrl+C, cerrar la ventana) se restaura la original. Con `--persist` se queda aplicada: úsalo solo si sabes deshacerlo con `--reset`.
Con `--persist` la rampa sigue aplicada cuando el proceso ya ha terminado. Comprobado (un solo equipo): tras 1 minuto y tras bloquear y desbloquear la sesión (Win+L). **Sin comprobar:** suspensión, avisos de control de cuentas (UAC), cambios de resolución y reinicio. Se deshace siempre con `--reset`. Si el proceso se mata a la fuerza (sin `--persist`), la rampa también se queda aplicada hasta `--reset`.

**Si algo sale mal:** abre otra terminal y ejecuta `python -m vislumbra --reset`. Si no puedes, reiniciar Windows también devuelve la pantalla a la normal (sin verificar).
Los rangos se calibraron en un solo equipo y pueden ajustarse. La orden rechaza ajustes que dejarían la pantalla casi ilegible, y Windows rechaza los que se desvían demasiado de la rampa neutra (por ejemplo, temperaturas por debajo de unos 3300 K).

## El `.exe` (empaquetado)
Se compila con PyInstaller; lo compilado (`dist\`, `build\`) nunca se sube al repositorio; se reparte como `.zip` en las [Releases](https://github.com/dedalexcr7/vislumbra/releases).

```
pip install -r requirements-build.txt
python herramientas/compilar.py             # crea dist\Vislumbra\
python herramientas/probar_exe.py           # prueba de humo: no toca la pantalla ni tu %APPDATA%
```

- **Dos ejecutables** en la misma carpeta, con el mismo código y las mismas opciones: `Vislumbra.exe` (sin ventana de terminal: doble clic o «Iniciar con Windows») y `vislumbra-cli.exe` (con terminal: `--list`, `--reset`, `--perfil`, `--help`...). Si la pantalla se queda mal, `vislumbra-cli.exe --reset` es la salida de emergencia, junto con **Ctrl+Alt+0**.
- **Mantén juntos el `.exe` y la carpeta `_internal`**: `Vislumbra.exe` no funciona sin ella. Para repartirlo, comprime la carpeta entera en un `.zip`.
- **Sin terminal no hay dónde escribir los errores:** lo que saldría por pantalla (un error interno, o `--version` o `--help` lanzados desde `Vislumbra.exe`) se guarda en `%APPDATA%\Vislumbra\vislumbra.log`, que se crea solo si hay algo que escribir y se recorta al pasar de 256 KB. **Puede contener rutas de tu equipo** (por ejemplo, en un error): revísalo antes de compartirlo. No se envía a ningún sitio.
- **Sin firmar:** Windows (SmartScreen, Smart App Control) o un antivirus pueden avisar al abrir un `.exe` sin firma y sin reputación, sobre todo si se descarga de Internet. **No está verificado** más allá de un análisis local de Windows Defender sobre una compilación de prueba. Smart App Control, si está activo, puede bloquearlo sin opción de «Ejecutar de todas formas».
- El `.exe` de la 1.3.0 se compiló con **Python 3.12**.

## Cómo funciona
**Red:** la app **no se conecta a internet** salvo que pulses «Buscar actualizaciones» o marques «Buscar al abrir la app». Entonces hace una sola petición HTTPS a `api.github.com/repos/dedalexcr7/vislumbra/releases` (la lista pública de versiones), con el agente «Vislumbra», **sin enviar versión, identificadores ni configuración**; GitHub ve tu dirección IP, como en cualquier descarga. Solo compara versiones. **Solo si pulsas «Actualizar ahora»** (y confirmas) descarga **un único archivo**, `Vislumbra-X.Y.Z-windows-x64.zip`, de `github.com/dedalexcr7/vislumbra/releases/download/…` (GitHub lo sirve desde `release-assets.githubusercontent.com`; no se sigue ninguna otra redirección). **Antes de instalar nada comprueba**: que la release y el archivo los publicó el propietario del repositorio, que es una versión **mayor** que la instalada, que el tamaño es el anunciado, que el **SHA-256** del archivo coincide con el que calcula GitHub, y que el zip es seguro (sin rutas fuera de su carpeta, sin enlaces ni cifrado y con los tres `.exe`); si algo falla, no se toca nada. **Riesgo que no desaparece:** el programa no está firmado, así que la confianza recae en **HTTPS y en la cuenta de GitHub del autor**: quien controlara esa cuenta podría publicar una versión que las apps instaladas aceptarían. El código está en `vislumbra/actualizaciones.py`, `vislumbra/paquete.py` y `vislumbra/actualizador.py`.

Usa la rampa de gamma de Windows (GDI), sin tocar el registro ni los drivers. La configuración de cada usuario se guarda en `%APPDATA%\Vislumbra`, fuera del repositorio. El archivo guarda, para recordar qué perfil lleva cada monitor, el identificador de Windows de cada monitor (incluye un código del modelo); no se envía a ningún sitio.

## Logo
El logo (`assets/logo.png`) se generó con ChatGPT, e incluye la credencial de contenido (C2PA) que incrusta el generador. Los iconos de la bandeja salen de él con `herramientas/generar_iconos.py`. Según los términos de uso de OpenAI (consultados el 2026-11-27), quien genera la imagen es su titular y OpenAI le cede los derechos que pudiera tener; no es asesoramiento legal, y es posible que una imagen generada por IA no tenga protección de copyright. El autor la publica con el resto del proyecto bajo la GPL v3 en la medida en que pueda.

## Licencia
[GNU GPL v3](LICENSE). Dependencias: `pystray` (LGPLv3) y `Pillow` (MIT-CMU), compatibles con GPL v3. Solo para desarrollo: `pytest` (MIT). Solo para compilar el `.exe`: `pyinstaller` (GPLv2 o posterior con una excepción que permite distribuir los programas con su cargador incrustado; compatible con GPL v3; `requirements-build.txt`). Los atajos usan `ctypes` y la API de Windows, sin librerías de teclado.
