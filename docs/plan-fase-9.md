# Plan de la fase 9 · Desconectar y volver a conectar pantallas

Estado: **casillas implementadas (29-nov), sin probar en pantalla real; falta el atajo de apagado múltiple (D6).** Pedido del autor: poder «apagar» pantallas desde Vislumbra, por monitor. Parte de las decisiones ya anotadas en `PLAN.md` («Desconectar y volver a conectar pantallas»: casilla en cada pestaña de monitor, al cerrar todo vuelve a la normalidad, descartado el atajo de apagar todas las señales).

Es un **cambio de la configuración de pantallas del sistema**, así que la regla del proyecto exige OK explícito antes de ejecutarlo de verdad. Este plan dice qué se pide aprobar, qué se comprobó ya y qué riesgo no desaparece.

## 1. Lo que ya se comprobó (solo lectura)
Con `QueryDisplayConfig` (consulta, no cambia nada) en el equipo del autor:
- Hay **3 rutas activas** en **2 adaptadores gráficos distintos**: la pantalla interna del portátil en uno y dos externas (DisplayPort y HDMI) en el otro.
- `QDC_ALL_PATHS` devuelve 263 rutas, casi todas inactivas o no disponibles: hay que **filtrar**. Un monitor desconectado desde Windows **sí sigue apareciendo** como ruta inactiva, pero con datos poco fiables; por eso Vislumbra guardará **su propia instantánea** de lo que desconecta (§3).
- **Validación sin aplicar (`SDC_VALIDATE`, 28-nov, prototipo fuera del repositorio):** pedir a Windows que quite la pantalla interna (`NE156FHM`, 1920×1080) o la HDMI (`LG HD`, 1366×768) **es válido**; quitar la **principal** (`VX2728-QHD`, en la posición 0,0) **lo rechaza (error 87)**. Hay que **recolocar** las pantallas que quedan para que una pase a ser la principal en (0,0) antes de aplicar. Entra en el diseño: apagar la principal exige elegir la nueva y desplazar las posiciones.
- **No comprobado:** qué hace Windows al desconectar de verdad (ventanas, cómo queda la nueva principal). Se mide en la sesión de prueba (§6).

## 2. Qué API y por qué
**`SetDisplayConfig`** (la misma capa que usa Configuración de Windows), vía `ctypes`, en `user32`: sin drivers (NVAPI/ADL) y **sin tocar el registro por nuestra cuenta**.

- **Sin la bandera `SDC_SAVE_TO_DATABASE`:** el cambio no se guarda como configuración persistente de Windows. Si todo fallara, **reiniciar el equipo devuelve la disposición guardada**. Esa es la red de seguridad final. *(A verificar en la prueba: que Windows no lo guarde igualmente.)*
- Antes de aplicar se valida con `SDC_VALIDATE`.
- **Descartado:** `ChangeDisplaySettingsEx` con `CDS_UPDATEREGISTRY` (escribe en el registro, no cabe en la regla del proyecto) y apagar la señal con DPMS (opción «A» del autor).

## 3. Seguridad (lo que se pide aprobar)
1. **Nunca la última pantalla activa:** no se deja que la casilla del último monitor se desmarque, y la capa de sistema lo rechaza también (doble barrera).
2. **Instantánea antes de cada cambio:** posición, modo y ruta de cada monitor, en memoria y en `%APPDATA%\Vislumbra\pantallas.json` (solo lo que Vislumbra desconectó). Sirve para reconectar aunque la app muera.
3. **Sin confirmación al usar las casillas** (decidido por el autor: debe ser instantáneo). La red de seguridad es el resto de la lista (la última pantalla no se puede apagar, instantánea, reconexión). **El atajo de apagado múltiple** (§4b) sí lleva cuenta atrás de 5 s.
4. **Reconectar siempre es posible:**
   - al **cerrar la app** (decidido por el autor), con «Salir» o por señal;
   - al **abrir la app**, si queda `pantallas.json` de una ejecución que murió;
   - con la **emergencia** (Ctrl+Alt+0), que además de la gamma reconecta;
   - con `vislumbra-cli.exe --reset`, que también reconecta **solo lo que Vislumbra desconectó**;
   - si nada de eso sirve: reiniciar el equipo (§2).
5. **Sin instantánea válida** al reconectar se usa la topología «extender» de Windows (como Win+P), que reactiva todo lo conectado.
6. No se enciende ni se apaga nada por cuenta propia: **solo lo marcado en las casillas**.

## 4. Interfaz (decidida por el autor)
- Una **casilla en cada recuadro «Monitor N»**, a la derecha, con el estilo del resto; marcada = activo. Pulsar la casilla solo la cambia; pulsar el resto del recuadro sigue eligiendo qué monitor se edita.
- Con un solo monitor activo, su casilla se **oscurece y no se puede desmarcar**. Con un solo monitor conectado no aparecen ni pestañas ni casillas.
- Un monitor desconectado **sigue como pestaña, atenuada y sin deslizadores**, para poder volver a marcarlo.

## 4b. Atajo de apagado múltiple (decidido por el autor, opcional)
- En **Ajustes → Avanzado**, una casilla **«Activar atajo de apagado múltiple»**, **desmarcada por defecto**. Debajo, en gris y en pequeño, una explicación del funcionamiento (qué hace, la cuenta atrás de 5 s y cómo cancelarla o volver).
- Al **activarla**, la acción aparece en **Ajustes → Atajos** para personalizar su combinación (misma validación que los demás atajos); al **desactivarla**, se retira de esa lista y se libera la combinación.
- Al pulsar el atajo: **cuenta atrás de 5 s** visible, cancelable, y luego se apagan las pantallas. Pulsarlo de nuevo reconecta.
- **Punto abierto (§8, D6):** «apagar todas» choca con la barrera de «nunca la última pantalla», y la opción «A» (apagar la señal de todas) quedó descartada por cómo funcionaba. Hay que decidir qué pantalla se queda.

## 5. Encaje en el código
- **Nuevo `vislumbra/pantallas.py`:** lo único que habla con `SetDisplayConfig`/`QueryDisplayConfig`, con una interfaz pequeña (`consultar()`, `desconectar(clave)`, `reconectar(clave)`, `reconectar_todo()`) y una versión falsa para las pruebas. `display.py` no cambia: `listar_monitores()` ya solo ve los activos.
- **`estado.py`:** lista de monitores **conocidos** = activos + los desconectados por Vislumbra (con su nombre y clave recordados). Los perfiles fijos y los programas por monitor **se conservan** mientras está apagado y **vuelven a aplicarse** al reconectar.
- **`app.py`:** orquestación (confirmación, cuenta atrás, reversión, reconexión al salir y al arrancar). Al reconectar o desconectar Windows envía el cambio de pantallas, que la recuperación de I-14 (`energia.py`) ya trata: rehace la sesión de gamma. Se comprobará que no se pisan.
- **`panel.py`/`widgets.py`:** la casilla y la pestaña atenuada. **`__main__.py`:** `--reset` y emergencia.
- Los monitores seguirán numerándose como hoy (solo activos); al desconectar uno, los números pueden cambiar, y el panel usa la clave estable.

## 6. Pruebas
- **Por ejecución, sin tocar pantallas:** lógica con la capa falsa (no desconectar la última, instantánea y reversión, cuenta atrás, reconexión al salir y al arrancar con `pantallas.json` huérfano, estado de pestañas atenuadas, perfiles que sobreviven).
- **Con el autor delante, en sesión de test** (se avisa antes de cada paso y no se sigue sin su OK): (1) leer sin cambiar; (2) desconectar **un** monitor externo con reversión automática a los 15 s, sin aceptar; (3) aceptar y reconectar con la casilla; (4) cerrar la app con uno apagado; (5) matar la app con uno apagado y abrirla; (6) `--reset` y Ctrl+Alt+0; (7) qué monitor pasa a principal si se apaga el principal; (8) la pantalla interna del portátil, que está en otro adaptador. Tras cada prueba se comprueba además que la gamma de las demás sigue bien.
- **No se puede verificar sin el autor:** que cada pantalla se apague y vuelva, y cómo se recolocan las ventanas.

## 7. Commits propuestos (en español, sin firmas)
1. `pantallas`: consulta y cambio con `SetDisplayConfig`, instantánea y capa falsa, con pruebas.
2. `estado`: monitores conocidos y desconectados, y persistencia de `pantallas.json`.
3. Recuperación: reconectar al salir, al arrancar y con `--reset`/emergencia.
4. Interfaz: casilla y pestaña atenuada.
5. `app`: confirmación con cuenta atrás y reversión.
6. Documentación y versión **1.3.0**.

## 8. Decisiones del autor
- **D1 (decidida).** Casillas por monitor, más un **atajo de apagado múltiple opcional** (§4b), activable en Ajustes → Avanzado.
- **D2 (decidida).** Con las casillas, **instantáneo** y sin confirmación; con el atajo, **cuenta atrás de 5 s**, explicada en gris bajo la casilla.
- **D3 (decidida).** Sí se puede apagar la **pantalla interna del portátil** (la integrada; Windows la numera como pantalla 1), con la barrera de «nunca la última».
- **D4 (decidida).** Primero un **prototipo** de solo comprobar, con el autor delante, antes de construir la interfaz.
- **D5 (decidida).** Versión **1.3.0**.
- **D6 (abierta).** Al usar el atajo, ¿qué pasa con la última pantalla? Opciones: (a) apaga todas **menos la principal**, y al pulsar otra vez vuelve todo; (b) apaga **todas** de verdad (se reconectan con el mismo atajo, o al mover el ratón o pulsar una tecla); (c) apaga todas menos la que tenga el puntero. Recomendación: **(a)**, porque nunca deja el equipo a ciegas.
