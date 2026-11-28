# Plan de la fase 8 · Actualización automática (descargar y reemplazar)

Estado: **aprobado por el autor (D1 sí; D2 solo por clic; D3 hash de GitHub + comprobaciones; D4 versión 1.2.0) e implementado, sin publicar.** Pedido del autor: que «Descargar» deje de mandar a la página y que la app **descargue la versión nueva y reemplace sus propios archivos, conservando lo que se creó o cambió** (perfiles, ajustes, atajos, programas).

Esto **amplía lo aprobado en la fase 7** (allí «descargar e instalar solos» quedó fuera por firma e integridad) y hace que la app **ejecute código descargado**. La regla del proyecto exige OK explícito antes de tocar el sistema; este plan dice qué se pide aprobar y qué riesgo **no** desaparece.

## 0. Antes: por qué «no avisó nada» (hallazgo de hoy)
El registro del autor (`vislumbra.log`) muestra que la app **sí buscó y sí encontró** la 1.1.6 al abrir («Versión nueva disponible: 1.1.6»), y la casilla estaba guardada. Lo que falla es que el aviso es **fácil de no ver**: una notificación de Windows (que puede estar silenciada y no se ha comprobado que salga en este equipo) y una línea de 30 s en el borde inferior del panel. Se corrige en el primer commit (§5) con indicadores que no dependen de Windows: **punto de aviso en el engranaje**, **entrada «Hay una versión nueva: X» arriba del menú de la bandeja**, texto emergente de la bandeja, y un mensaje breve «Estás al día (X)» cuando no hay nada nuevo, para que se vea que la búsqueda ocurrió.

## 1. Flujo para el usuario
1. La app encuentra una versión nueva (al pulsar «Buscar actualizaciones» o al abrir, si la casilla está marcada) y lo muestra con los indicadores de §0.
2. En Ajustes → Actualizaciones el botón pasa a **«Actualizar ahora»** (la página de la release queda como enlace secundario «Ver novedades en GitHub»).
3. Confirmación: «Se descargará la versión X (~22 MB), se cerrará Vislumbra y se reemplazarán sus archivos en *carpeta*. Tus perfiles y ajustes se conservan. ¿Continuar?»
4. **Descarga** con barra de progreso y botón Cancelar → **verificación** (§3) → «Lista para instalar. Vislumbra se cerrará (la pantalla vuelve a la normal) y se abrirá de nuevo ya actualizada».
5. Se cierra la app, el **ayudante** reemplaza los archivos y la vuelve a abrir. Si la nueva no arranca, el ayudante **restaura la anterior** y lo anota en el registro.

## 2. Qué se conserva y qué se reemplaza
- **Se conserva, sin tocar:** `%APPDATA%\Vislumbra\` (`config.json` con perfiles, ajustes, atajos, programas y monitores; `vislumbra.log`). Está fuera de la carpeta de la app, así que ni el reemplazo ni el retroceso lo alcanzan.
- **Se reemplaza:** solo los archivos que trae el `.zip` dentro de la carpeta donde está el `.exe` (`Vislumbra.exe`, `vislumbra-cli.exe`, `_internal\`, `LEEME.txt`, `LICENSE.txt`). **No se borra nada que no venga en el zip** (por si el usuario dejó algo ahí).
- **Copia de seguridad:** antes de reemplazar, la carpeta actual se copia a `<carpeta>.anterior`; se borra cuando la versión nueva ha arrancado bien (10 s viva). Si algo falla, se restaura desde ahí.
- **«Iniciar con Windows»** sigue funcionando: el `.exe` queda en la misma ruta.
- El orden de versiones es estricto: **solo se acepta una versión mayor** que la instalada (no hay bajadas de versión).

## 3. Seguridad (lo que se pide aprobar)
**Red ampliada** (además de lo de la fase 7): descargar **un solo archivo**, `Vislumbra-X.Y.Z-windows-x64.zip`, de `https://github.com/dedalexcr7/vislumbra/releases/download/vX.Y.Z/…`; GitHub redirige a `release-assets.githubusercontent.com`, y **solo esa redirección** se permite. HTTPS con certificados verificados, máximo 80 MB, sin datos del usuario.

**Comprobaciones antes de reemplazar nada** (si una falla, no se toca nada y se dice por qué):
1. La release es del propietario (`author` y `uploader` = `dedalexcr7`), no es borrador ni *pre-release*, y su versión es mayor que la instalada.
2. El nombre del archivo es exactamente el esperado.
3. El **SHA-256 del zip descargado** coincide con el `digest` que la API de GitHub da para ese archivo (lo calcula GitHub al subirlo, independiente de las notas) y, si las notas llevan «SHA-256: …», también con ese.
4. El zip es seguro: solo rutas relativas dentro de `Vislumbra/` (sin `..`, sin rutas absolutas ni unidades: *zip slip*), tamaño descomprimido acotado, sin enlaces, y contiene `Vislumbra.exe`, `vislumbra-cli.exe` y `_internal/`.
5. La carpeta de instalación es escribible y hay espacio libre suficiente.

**Nada de lo descargado se ejecuta hasta el reinicio**, y el ayudante que hace el reemplazo es el de la versión **ya instalada**, no el descargado.

**El riesgo que no desaparece (decisión D3):** sin firma de código, la confianza recae en **TLS + la cuenta de GitHub del autor**. Si alguien tomara esa cuenta, podría publicar una versión maliciosa que las apps instaladas aceptarían. Mitigaciones: el autor activa verificación en dos pasos en GitHub (recomendado en cualquier caso); la actualización es **por clic**, no silenciosa, salvo que el autor elija lo contrario (D2); cada paso queda en el registro. Opcional y más fuerte: **firmar cada release con una clave propia (Ed25519) cuya clave pública va incrustada en la app**, de modo que tomar la cuenta de GitHub no baste. Cuesta una clave privada que el autor debe guardar fuera de línea, un paso más al publicar y verificar firmas en la app.

## 4. Mecanismo del reemplazo
Un **ejecutable ayudante** pequeño (`Actualizador.exe`, de un solo archivo, código propio en `herramientas/actualizador.py`, incluido en el zip). La app lo **copia a `%TEMP%`** y lo lanza desde allí (no desde la carpeta que va a reemplazar) con: pid de la app, carpeta de instalación, carpeta con la versión nueva ya descomprimida y verificada, y los argumentos con los que relanzar. El ayudante:
1. espera a que la app termine (máx. 30 s; si no, aborta sin tocar nada);
2. copia la carpeta actual a `<carpeta>.anterior`;
3. copia encima los archivos nuevos (reintentando unos segundos si algún archivo sigue bloqueado);
4. lanza `Vislumbra.exe` y comprueba que sigue vivo a los 10 s;
5. si todo va bien, borra `<carpeta>.anterior` y la carpeta temporal; si algo falla, **restaura desde `<carpeta>.anterior`**, relanza la versión anterior y deja constancia en el registro.

Alternativas descartadas: un script de PowerShell o `.cmd` (un `.exe` sin firmar que escribe y lanza scripts es justo lo que más alarma a los antivirus), renombrar la carpeta entera (falla si el Explorador la tiene abierta) y renombrar archivo a archivo (frágil con ~1000 archivos).

**Restricciones:** solo funciona con el `.exe` (no con `python -m vislumbra`); si la carpeta no es escribible (p. ej. *Archivos de programa*), no se intenta elevar permisos: se explica y se ofrece abrir la página de la release como hasta ahora.

## 5. Commits propuestos (en español, sin firmas)
1. **Indicadores del aviso** (§0): punto en el engranaje, entrada y texto de la bandeja, «Estás al día» breve. *(Se puede hacer ya, sin esperar al resto.)*
2. `actualizaciones`: datos de la release (`digest`, autor, nombre), descarga con progreso y cancelación, verificaciones y descompresión segura, todo con pruebas y **sin red real**.
3. `actualizador`: el ayudante (copia de seguridad, reemplazo, comprobación de arranque, restauración), con pruebas en carpetas temporales, incluido el caso de una versión nueva que no arranca.
4. Empaquetado: tercer ejecutable en `vislumbra.spec`, `compilar.py` y `probar_exe.py`.
5. Interfaz: botón «Actualizar ahora», confirmación, progreso y errores en Ajustes.
6. `app`: orquestación (descargar, verificar, cerrar ordenado, lanzar el ayudante) y, si se aprueba D2, la opción automática.
7. Documentación y versión.

## 6. Pruebas
- **Por ejecución, sin red:** descarga con servidor falso (cortes, redirecciones fuera de lista, tamaño excesivo, cancelación), hash que no coincide, zip con `..`, con rutas absolutas, vacío o sin el `.exe`, versión igual o menor, release de otro autor; ayudante sobre carpetas temporales (reemplazo correcto, archivos ajenos intactos, **`config.json` intacto**, archivo bloqueado, restauración cuando la nueva no arranca, la app no termina a tiempo).
- **Extremo a extremo local:** instalar una copia de la última versión en una carpeta con espacios y tildes, construir un zip «más nuevo», servirlo desde un servidor local de la prueba y comprobar el ciclo completo, también con un zip «roto» para ver la restauración.
- **Con la red real:** la primera versión que lleve el ayudante (p. ej. 1.2.0) **no puede actualizar a las anteriores solas** (no lo tienen), así que se instala a mano; **hace falta una segunda release (1.2.1) para ver la actualización real de punta a punta**. Esa prueba la hace el autor mirando.
- **Sin verificar de antemano:** cómo reaccionan Windows Defender, SmartScreen y otros antivirus a un `.exe` sin firmar que se reemplaza a sí mismo y se relanza (puede dar avisos o falsos positivos); el comportamiento con el Explorador o un antivirus bloqueando archivos; Windows 10.

## 7. Archivos
`vislumbra/actualizaciones.py`, `herramientas/actualizador.py` (nuevo), `herramientas/vislumbra.spec`, `herramientas/compilar.py`, `herramientas/probar_exe.py`, `vislumbra/dialogos.py`, `vislumbra/app.py`, `vislumbra/panel.py`, `vislumbra/widgets.py`, `vislumbra/tray.py`, (si D2 lo requiere) `vislumbra/perfiles.py` y `vislumbra/estado.py`, pruebas, `README.md`, `PLAN.md`, `REGISTRO.md`, `vislumbra/__init__.py`.

## 8. Riesgos y cómo se deshace
- Si la actualización falla, el ayudante restaura la versión anterior; si hasta eso falla, queda `<carpeta>.anterior` y el último zip bueno de GitHub, y el usuario siempre puede **extraer a mano una release** (sus datos están en `%APPDATA%`).
- Desactivar la función: se revierten los commits (independientes); sin la función la app vuelve a abrir la página de la release.
- No toca el registro de Windows ni los controladores.

## 9. Decisiones del autor
- **D1. Aprobación:** ¿se aprueba que la app descargue y reemplace sus archivos como se describe en §1–§4? (recomendada: sí.)
- **D2. Modo:** ¿solo por clic en «Actualizar ahora» (recomendada), o además una casilla «Instalar automáticamente al abrir», desmarcada por defecto?
- **D3. Integridad:** ¿hash de GitHub + comprobaciones de §3 (recomendada para empezar), o además **firma Ed25519** con clave propia?
- **D4. Versión:** ¿1.2.0? (recomendada: es una función nueva grande.)
