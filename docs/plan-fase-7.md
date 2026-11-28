# Plan de la fase 7 · Ajustes y actualizaciones (versión 1.1.5)

Estado: **aprobado por el autor (D1, D2 y D3 con la opción recomendada) e implementado en la 1.1.5**; pendiente de que el autor lo pruebe y de publicarlo. Es la primera vez que la app accede a la red, y la regla del proyecto exigía OK explícito antes (CLAUDE.md, «Reglas propias»).

## 1. Alcance de la 1.1.5
Pedido del autor: botón de **Ajustes** (engranaje) y, dentro, **priorizar la comprobación de actualizaciones**. El menú «General» y el resto («y todo eso») queda para la versión siguiente.

**Entra:**
1. Botón de engranaje (solo icono, mismo diseño que el resto) abajo a la derecha del panel, en el hueco que deja la curva. Abre la ventana **Ajustes**.
2. Sección **Actualizaciones** (la prioritaria):
   - botón **«Buscar actualizaciones»**;
   - si hay versión nueva, el botón pasa a **«Descargar la versión X»** y abre la página de la release en el navegador;
   - casilla **«Buscar al abrir la app»**, **desmarcada por defecto**;
   - debajo, un texto con las **novedades de cada versión** (las notas de las releases);
   - mensajes claros: «Estás al día (1.1.5)», «Hay una versión nueva: 1.2.0», «No se pudo comprobar (sin conexión o GitHub no responde)».
3. Sección **Atajos**: entrada que abre el diálogo «Atajos…» de hoy. El botón «Atajos…» sale del panel (queda en el menú de la bandeja, como decidió el autor).
4. Entrada **«Ajustes…»** en el menú de la bandeja y aviso de la bandeja cuando la comprobación automática encuentra una versión nueva.

**No entra (versión siguiente):** sección General (Iniciar con Windows, aviso de atajos…), icono en la barra de tareas, desconectar pantallas, descargar o instalar solo (firma e integridad: fuera de alcance), ampliar el rango de la rampa.

## 2. Acceso a la red (lo que se pide aprobar)
- **A dónde:** solo `https://api.github.com/repos/dedalexcr7/vislumbra/releases?per_page=10` (una petición da la versión, el enlace y las notas). Nada más.
- **Qué se envía:** una petición `GET` HTTPS con `User-Agent: Vislumbra` y `Accept: application/vnd.github+json`. **Sin versión, sin identificador, sin configuración, sin cookies ni claves.** GitHub, como cualquier servidor, ve la dirección IP.
- **Cuándo:** solo al pulsar «Buscar actualizaciones», o, si el autor marca la casilla, una vez al abrir la app (a los ~15 s, en un hilo aparte). Nunca periódicamente ni en segundo plano más veces.
- **Garantías:** biblioteca estándar (`urllib`, sin dependencias nuevas), verificación de certificados por defecto, tiempo máximo 8 s, respuesta limitada a 512 KB, rechazo de redirecciones a otro dominio, y **el fallo es silencioso en el arranque** (no bloquea ni molesta; solo informa si se pidió a mano).
- **Qué hace con la respuesta:** compara la versión de la etiqueta (`v1.2.0` → 1.2.0) con la instalada; ignora borradores y *pre-releases*; muestra las notas como texto plano. **Solo abre** la página de la release (la dirección se comprueba que empiece por `https://github.com/dedalexcr7/vislumbra/` antes de abrirla). No descarga ni ejecuta nada.
- **Límite de GitHub:** 60 consultas por hora y por IP sin credenciales; si se supera, se dice «prueba más tarde».
- **Riesgo sin verificar:** un `.exe` sin firmar que abre conexiones puede subir la sospecha de algunos antivirus. No se ha medido.
- **Privacidad:** no se guarda ninguna dirección, hora de comprobación ni resultado en disco. Lo único persistente es la casilla.

## 3. Diseño
Boceto de la ventana (mismo estilo oscuro y redondeado que «Atajos…»):

```
┌ Ajustes ────────────────────────────────┐
│ Actualizaciones                          │
│  Versión instalada: 1.1.5                │
│  [ Buscar actualizaciones ]              │
│  ☐ Buscar al abrir la app                │
│  ● Hay una versión nueva: 1.2.0          │
│  [ Descargar la versión 1.2.0 ]          │
│  Novedades                               │
│  ┌──────────────────────────────────┐    │
│  │ 1.2.0 · 2026-12-01 …             │    │
│  │ 1.1.0 · 2026-11-28 …             │    │
│  └──────────────────────────────────┘    │
│ Atajos                                   │
│  [ Atajos de teclado… ]                  │
└──────────────────────────────────────────┘
```
- El engranaje se **dibuja** con el lienzo (no con el carácter ⚙): Tk tarda ~76 ms la primera vez que pinta un símbolo que no está en la fuente (medido con ✕), y eso se vería como un tirón (lección de I-13).
- Las comprobaciones se hacen en un hilo; el resultado vuelve al hilo principal por la cola de la app, como los avisos del aplicador. El diálogo muestra «Buscando…» y no se congela.

## 4. Archivos
| Archivo | Cambio |
|---|---|
| `vislumbra/actualizaciones.py` (nuevo) | lógica pura (versiones, notas, URL segura) y la petición HTTPS con un `abrir` inyectable |
| `vislumbra/estado.py`, `vislumbra/perfiles.py` | campo opcional `ajustes` en `config.json` (`actualizaciones_al_abrir`); **sigue en versión 1** y tolera su ausencia, como `atajos` |
| `vislumbra/dialogos.py` | `DialogoAjustes` |
| `vislumbra/panel.py` | engranaje abajo a la derecha; se quita «Atajos…» del panel |
| `vislumbra/tray.py`, `vislumbra/app.py` | entrada «Ajustes…», hilo de comprobación, comprobación al abrir (si está marcada), aviso de versión nueva |
| `tests/…`, `README.md`, `PLAN.md`, `REGISTRO.md`, `vislumbra/__init__.py` | pruebas, documentación y versión 1.1.5 |

## 5. Commits propuestos (en español, sin firmas)
1. `actualizaciones`: lógica pura y petición, con pruebas y sin red real.
2. `perfiles` y `estado`: la casilla en `config.json`.
3. `dialogos`: `DialogoAjustes`.
4. `panel`: engranaje y salida del botón «Atajos…».
5. `app` y `tray`: hilo, comprobación al abrir, aviso y entrada de menú.
6. Documentación y versión 1.1.5.

## 6. Pruebas
- **Por ejecución, sin red:** comparación de versiones (`1.10.0` > `1.9.0`, etiquetas raras, borradores y *pre-releases*), notas a texto plano, URL segura (rechaza otros dominios y esquemas), límites de tamaño y tiempo, errores (sin conexión, 403, JSON roto), la casilla se guarda y se recarga, el diálogo con una comprobación falsa (nueva, al día, error), la app encola y muestra el aviso, el panel sin «Atajos…» y con engranaje, y la ventana **no cambia de ancho** (lección de I-13).
- **Con red real (lo hago yo, una vez):** la petición a GitHub devuelve las releases 1.1.0 y 1.0.0; simulando que la versión instalada es la 1.0.0, avisa de la 1.1.0.
- **Lo mira el autor:** el aspecto del engranaje y de la ventana, que el botón abra la página, y cómo va con y sin internet.

## 7. Riesgos y cómo se deshace
- Riesgo principal: la red. Está acotada arriba y todo es opcional; sin la casilla no hay ninguna conexión salvo que se pulse el botón.
- Se deshace revirtiendo los commits (son independientes); la casilla de `config.json` se ignora si falta o si una versión anterior la lee.
- No toca el registro, los drivers ni la pantalla.

## 8. Decisiones del autor
- **D1. Red:** ¿se aprueba el acceso descrito en §2? (recomendada: sí.)
- **D2. Alcance:** ¿solo Actualizaciones y Atajos en esta versión, dejando General para la siguiente? (recomendada: sí.)
- **D3. «Buscar al abrir la app»:** desmarcada por defecto. (recomendada.)
