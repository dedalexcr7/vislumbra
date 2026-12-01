# Plan de la fase 10: pulido de la interfaz, edición opcional, escalado, temas y GitHub

**Estado: aprobado por el autor (con cambios).** El autor pidió hacerlo todo, aplazar la optimización hasta el final, limitar los intervalos de consulta a 1,5 s y mejorar el GitHub (etapa 7). Las decisiones 9 y 10, nuevas, llevan la opción recomendada salvo que el autor diga otra. Reúne las ideas de `docs/ideas-captura-saturacion-y-confianza.md` (§5 a §9). Las decisiones de §7 llevan una opción recomendada. Lo ejecuta una sesión de creación, **por etapas**, y no se publica nada sin que el autor lo pruebe.

**Objetivo y límite:** una interfaz más cuidada y con tema nuevo **sin romper lo que ya funciona** y **sin que la app cueste FPS en un juego**. No puedo prometer «cero impacto»: lo que sí hace este plan es **medirlo antes y después** de cada etapa y no seguir si empeora.

## 0. Punto de partida (verificado al planificar; no se ha tocado nada)
- **Versión publicada: 1.3.0** (zip de 30 MB con SHA-256 y **actualización automática** desde la 1.2.0). `pytest` 1247 en verde y 6 saltadas **según el registro; no lo he vuelto a ejecutar hoy**.
- **La interfaz está dibujada sobre `tk.Canvas`**, con widgets propios en `widgets.py`: `Boton`, `Casilla`, `Tarjeta`, `CampoRedondo`, `Selector` y otros. La escala sale de Windows al arrancar (`px()`).
- **Trabajo que la app ya hace con el panel oculto** (leído en el código, **sin medir su coste**):

  | Qué | Frecuencia |
  |---|---|
  | Cola de Tk (`INTERVALO_COLA_MS`) | cada 50 ms |
  | Vigilancia de la rampa (`INTERVALO_VIGILANCIA`) | cada 0,25 s (unos 0,7 ms por monitor, medido en la fase 1) |
  | Lista de procesos | cada 1 s |
  | `_tick` del panel | cada 250 ms |

- **Medido en la 1.3.0** (`docs/medidas-interfaz.md`): 49,4 MB de memoria de trabajo, 12 hilos y **3,5 a 4 % de un núcleo** (~0,2 % de la CPU del equipo). **Con el panel oculto el consumo es el mismo**: casi todo es trabajo de fondo, no de dibujo. Cronometrando las llamadas, la vigilancia (listar monitores y leer rampas, 4 veces por segundo) cuesta ~1,75 % y la lista de procesos (1 por segundo) ~1,2 %; coincide con el reparto por hilo, pero es una **hipótesis**, porque Windows no da nombres de hilo. Los límites de §1 se fijan sobre estas cifras.
- **`PLAN.md` y `REGISTRO.md` no se tocan hasta que se apruebe este plan.**

## 1. Reglas de la fase (se aplican a todas las etapas)
1. **No se toca la lógica de pantalla:** `display.py`, `color.py`, `pantallas.py` y `teclado.py` quedan fuera. Es una fase de interfaz y de modelo del panel (`estado.py` solo en la etapa de edición). **Única excepción acordada:** las frecuencias de consulta de `aplicador.py` y `app.py` (etapa 0b), sin cambiar qué se hace. En cada commit se comprueba con `git diff --stat` que no hay más cambios ahí.
2. **Presupuesto de rendimiento medido** con una herramienta nueva de solo lectura (etapa 0): CPU en reposo con el panel oculto y visible, memoria, hilos, tiempo de arranque y tamaño del zip. **Regla provisional:** cada etapa deja esas cifras iguales o mejores que la línea base, con una tolerancia que se fija tras medirla (propuesta: +5 % de CPU y +15 MB de memoria).
3. **Cero trabajo con el panel oculto o minimizado:** ningún redibujado, animación ni temporizador de interfaz.
4. **Sin efectos que pesen:** nada de animaciones continuas, transparencia por píxel ni motores que usen la GPU o lancen procesos extra mientras juegas. Tk dibuja con la CPU, y eso lo hace lo más ligero.
5. **Todo lo dibujado con Pillow se guarda en caché** (por tamaño, estado y color): se dibuja una vez y se reutiliza. La curva solo se vuelve a dibujar cuando cambia el perfil **y** el panel está visible.
6. **Commits pequeños, con las pruebas en verde** (1247 o más) y reversibles con `git revert`. El tema nuevo es **opcional y beta**; el predeterminado sigue siendo el de hoy.
7. **Configuración compatible:** los ajustes nuevos son opcionales con valor por defecto. Un `config.json` antiguo se lee igual, y un tema desconocido cae al predeterminado.
8. **No se cambia el formato del zip ni la actualización automática** (fase 8). Antes de publicar: compilar y pasar `probar_exe.py`.
9. **Prueba de FPS por el autor** (la única forma real): el mismo juego y el mismo lugar, con la app **cerrada**, con la **versión actual en reposo** y con la **versión nueva en reposo**; 3 pasadas de cada una, mirando FPS medio y el 1 % más bajo con tu contador. Una diferencia dentro del ruido entre las pasadas cuenta como aprobada.
10. **Ninguna consulta de fondo a más de 1,5 s** (decisión del autor; 3 s ya se nota). Hoy la vigilancia y el listado de monitores van a 0,25 s y los procesos a 1 s. Cualquier optimización respeta ese tope.

## 2. Etapas (en este orden; cada una se puede parar o revertir sola)
**Etapa 0: línea base y maqueta (sin riesgo).**
- `herramientas/medir_consumo.py` (solo lectura, con `ctypes`: `GetProcessTimes`, `GetProcessMemoryInfo`, hilos y arranque).
- Medir la 1.3.0 con el panel oculto, visible y con un deslizador en movimiento. Resultados en `docs/medidas-interfaz.md`, sin rutas personales.
- Si se mide que la cola de Tk a 50 ms pesa con el panel oculto, valorar subirla; **no se toca sin medir**, porque de ella dependen los avisos de los atajos (la emergencia no pasa por Tk).
- **Maqueta del tema nuevo** (HTML, como la del panel) para que el autor la apruebe **antes** de programar nada. Los colores se sacan de la imagen de referencia; **no se usan** nombres, tipografía ni dibujo de otro juego ni de la artista (solo la paleta).

**Etapa 0b: reducir el trabajo en reposo (aplazada).** Se decide **al final**, tras las etapas 1 a 7 y con las cifras de la etapa 0; solo si hace falta.
- **Tope del autor: ningún intervalo por encima de 1,5 s.** Con él, listar los monitores cada 1 s ahorra ~0,75 % de un núcleo (no ~1 %), y la lista de procesos ya está en 1 s. La ganancia es pequeña.
- **Opciones que sí caben:** listar los monitores al cambiar la pantalla (en vez de sondear), no consultar procesos si no hay programas asociados y la cola de Tk a 100 ms (solo si no empeora los avisos de los atajos; la emergencia no pasa por Tk).
- **Cada cambio se mide** antes y después y lleva su prueba. **Riesgo:** no retrasar la reaplicación al entrar o salir de un juego ni el apagado y encendido de pantallas (fase 9).

**Paleta del tema «Atardecer» (dada por el autor, 29-nov, sacada de una imagen de referencia con 5 colores dominantes):** `#8B136A` (magenta oscuro, 25 %), `#3D0C63` (violeta oscuro, 28 %), `#E92A53` (rojo rosado, 20 %), `#DBB6CF` (rosa claro, 11 %) y `#FD7C2C` (naranja, 16 %). Solo se usan estos valores; nada del nombre, la tipografía ni el dibujo de la imagen.

**Cambio de la etapa 3 (pedido del autor, 29-nov):** el panel **no puede pasar del alto de la pantalla** y el tamaño se cambia **agarrando la esquina inferior derecha** como en cualquier ventana (rango 70 a 300 %, conserva las proporciones). Mientras se arrastra se ve un marco-guía y el panel se reconstruye al soltar (reconstruirlo cuesta ~0,5 s, demasiado para hacerlo en vivo).

**Etapa 1: pulido visual.** Ayudante `dibujo.py` con Pillow (dibujo al cuádruple y reducción a un `PhotoImage`, en caché).
- Casilla perfectamente cuadrada.
- Curva suave y continua, con todos sus puntos.
- Título de la pestaña recortado con «…» para no quedar tapado por la casilla.
- Barra de color inferior de la tarjeta bien medida.
- Comprobación a 100, 125 y 150 %.

**Etapa 2: icono único.** El panel muestra las mismas imágenes que la bandeja y el `.ico` (los `glifo-<N>.png` del logo del autor; el tamaño más cercano a la escala), en lugar de dibujar polígonos.

**Etapa 3: reescalado.** «Tamaño de la interfaz» en Ajustes (100, 125, 150 y 200 %): multiplica el factor de Windows, se guarda y reconstruye el panel (o pide reiniciar). Se revisan las medidas fijas que no pasen por `px()`.

**Etapa 4: edición opcional** (cambia el modelo del panel; la más delicada).
- **«Normal» nunca se edita.** La zona de edición sale en gris hasta pulsar **«Nuevo perfil»** (empieza en valores neutros) o **«Editar»** sobre un perfil propio. Aparecen Guardar y Descartar, y se pregunta si se sale con cambios sin guardar. Desaparece la línea «Editando «X»».
- Cambiar de perfil, A/B, «Activo» y el apagado de pantallas siguen siempre disponibles.
- **Programas asociados mientras se edita:** el cambio automático se **aplaza** hasta salir de la edición, con aviso.
- **Arranque:** el perfil activo empieza en **«Normal»**; los monitores con perfil fijo aplican el suyo. Esto cambia lo decidido en la fase 2.
- **Riesgo:** el registro cuenta un fallo reciente en el que «Normal» copiaba un preset. Se añaden pruebas de que «Normal» queda **siempre neutro** y de que la edición nunca llega a la rampa de un monitor sin pasar por un perfil guardado.

**Etapa 5: temas.**
- Módulo `tema.py` con la paleta como datos; el panel y los widgets leen los colores del tema activo.
- **Tema «Predeterminado» = los valores actuales exactos.** Se prueba con `herramientas/captura_panel.py`: la captura del panel con ese tema tiene que ser idéntica a la de antes de la etapa.
- **Tema «Atardecer (beta)»,** elegible en Ajustes: degradados fijos calculados una vez, la fuente libre (OFL) solo si el tema la usa, sin animaciones y con un cristal «de imitación» a base de tonos, sin transparencia real. Nombre propio, sin marcas.

**Etapa 6 (opcional): prototipo comparativo, fuera del repositorio.** El mismo diálogo en Tk (el actual), en Qt (PySide6) y en una interfaz web, medido con la misma herramienta: memoria, CPU en reposo, procesos extra, peso del zip y arranque. Más tu prueba de FPS en juego.
- **Criterio de paso:** solo se cambia de tecnología si cumple el presupuesto de §1 **y** aporta lo que Tk no da (cristal real).
- **Si no cumple, se queda Tk.** No se rehace nada antes de tener esas cifras.

**Etapa 7: GitHub profesional** (al final, con la interfaz ya definitiva). **El repositorio ya es público** (lo decidió el autor): lo que se suba lo ve cualquiera, así que se revisa antes de cada `push`, y el `push` sigue necesitando tu OK. `main` está protegida (pull request con 1 aprobación).
- **README rehecho:** descripción corta, capturas, qué hace y qué no, características, instalación (el zip y cómo verificar su SHA-256), primeros pasos, perfiles, monitores, programas, atajos (tabla) y ajustes, seguridad y privacidad (qué guarda y dónde, qué restaura al salir, `--reset`), limitaciones conocidas, cómo compilarlo, licencia y dependencias.
- **Preguntas frecuentes,** incluida la más importante: **«¿por qué mi directo o captura no ve el cambio?»**, con la explicación honesta y, según el resultado de las pruebas pendientes, la alternativa (por ejemplo, el filtro de OBS).
- **Capturas:** salen de `herramientas/captura_panel.py` con perfiles de ejemplo, **sin nombres de monitor ni datos personales** (se revisan también los metadatos de las imágenes), en el tema predeterminado y el beta. Las comparaciones de «antes y después» se calculan con la misma fórmula y se rotulan como **simulación**, porque la gamma no aparece en las capturas de pantalla reales. Opcional: un GIF corto.
- **Resto del repositorio:** notas de versión mejores y un `CHANGELOG`, plantillas de incidencias, `SECURITY.md`, un `CONTRIBUTING` breve, descripción y temas del repositorio.
- **Idioma:** español y una versión en inglés (decisión 9).
- **Revisión pendiente del repositorio público** (lista de `PLAN.md`; no se hace aquí): buscar datos personales en todo el historial, términos de OpenAI sobre el logo, nombre del aviso de copyright, que el README no afirme nada sin verificar, hash y VirusTotal, y que el `.exe` no lleve rutas personales.

## 3. Qué no se hace en esta fase
Rehacer el panel en otra tecnología (solo el prototipo de la etapa 6), animaciones, transparencia por píxel, dependencias nuevas de ejecución (Pillow ya existe; la fuente es un archivo), cambios en gamma, monitores, atajos o actualización, la saturación (queda aparte, como «Vislumbra Color»), y cambiar la visibilidad del repositorio o hacer `push` sin tu OK.

## 4. Pruebas
- **Todas las actuales siguen en verde** en cada commit.
- **Nuevas:**
  - `test_dibujo`: la caché reutiliza imágenes; la casilla es cuadrada (ancho = alto); el tamaño sale de la escala.
  - `test_tema`: el predeterminado coincide con los colores actuales; un tema desconocido cae al predeterminado; todos los colores son válidos.
  - `test_estado` y `test_panel`: «Normal» no se edita ni cambia; «Nuevo perfil» y «Editar»; descartar; arranque en «Normal» más fijos; los cambios automáticos se aplazan al editar.
  - Configuración antigua: un archivo sin los ajustes nuevos se lee igual.
- **Regresión visual:** capturas del panel antes y después de cada etapa. Los cambios deben ser **solo** los pretendidos. En la etapa 5 con el tema predeterminado, **ninguno**.
- **Rendimiento:** la herramienta de la etapa 0 antes y después de cada etapa.

## 5. Lo que solo puede juzgar el autor
- Aspecto a 100, 125 y 150 %: casilla cuadrada, curva suave, título sin tapar, barra completa e icono idéntico.
- La edición en gris, «Nuevo perfil» y «Editar», y que las **nuevas reglas de arranque** son las que quieres.
- El tema beta y su fuente.
- **Los FPS en juego** (§1.9).
- Que el **README, las capturas y las explicaciones** son correctos y no enseñan datos personales.
- Que **no se rompió nada de lo anterior**: atajos, apagado de pantallas, perfil por programa y actualización automática.

## 6. Riesgos y reversión
| Riesgo | Mitigación |
|---|---|
| Subir el consumo y perder FPS | Medir antes y después en cada etapa; reglas 2 a 5; si empeora, se revierte esa etapa |
| La edición vuelve a dejar un preset en «Normal» | Pruebas específicas y la etapa 4 en commits separados |
| Cambiar los colores del tema predeterminado sin querer | Captura idéntica obligatoria en la etapa 5 |
| Un fallo llega a quien ya tiene la 1.3.0 | No se publica sin que el autor pruebe el `.exe`; la actualización automática no cambia |
| Pillow más lento a escala alta | Caché y dibujo solo al cambiar; comprobar a 200 % |
| La fuente o la paleta traen problemas de licencia o marca | Solo fuente OFL (comprobar la licencia exacta al añadirla) y solo la paleta |
| Una tecnología nueva engorda el `.exe` | La etapa 6 es opcional y con criterio de paso |

Todo es reversible con `git revert`. **No se toca el registro de Windows, los drivers ni la lógica de pantalla.**

**Sin verificar:** el consumo actual de la app; el coste real de la cola de Tk a 50 ms; que todas las medidas pasen por `px()`; cómo se comportan Qt y la opción web con transparencia en Windows; el efecto en FPS (solo lo mide el autor).

## 7. Decisiones (la recomendada, primero)
1. **Alcance y orden:** las etapas 0 a 5 ahora, con la maqueta aprobada antes del tema; la 6 solo si, tras ver las cifras, hace falta. *Alternativa:* solo las etapas 0 a 3.
2. **Icono:** las imágenes del logo del autor también en el panel. *Alternativa:* regenerar todos los iconos desde los polígonos lisos (más limpio a 16 px, deja de ser el logo).
3. **Edición:** «Nuevo perfil» y «Editar» con la zona en gris, y los cambios automáticos aplazados. *Alternativa:* el candado opcional de los deslizadores.
4. **Arranque:** perfil activo en «Normal» más los monitores fijos. *Alternativa:* recordar el perfil activo (lo actual).
5. **Presupuesto:** +5 % de CPU y +15 MB como máximo, a confirmar tras medir. *Alternativa:* exigir exactamente igual o mejor.
6. **Tema beta:** «Atardecer», sin animaciones ni transparencia real. *Alternativa:* otro nombre.
7. **Versión:** 1.4.0 al publicar las etapas 1 a 5. *Alternativa:* 1.3.x por etapa.
8. **Etapa 0b (menos trabajo en reposo):** **aplazada al final**, con tope de 1,5 s por consulta (decisión del autor). *Alternativa:* no hacerla (~0,2 % de la CPU total).
9. **GitHub:** README en español y en inglés. *Alternativa:* solo español.
10. **Capturas del README:** con perfiles de ejemplo y comparaciones simuladas, sin datos personales. *Alternativa:* solo capturas del panel, sin comparaciones.

## 8. Commits (en español, sin firmas de IA ni `Co-Authored-By`; sin `push` sin OK)
1. `herramientas: medir_consumo, línea base de la 1.3.0 y medidas de la interfaz`
1b. *(aplazado, solo si hace falta)* `aplicador y app: consultar con menos frecuencia, siempre a ≤ 1,5 s (medido antes y después)`
2. `dibujo: ayudante con Pillow (dibujo al cuádruple y caché)`
3. `widgets: casilla cuadrada, curva suave y título de la pestaña sin tapar`
4. `panel: la barra de color de la pestaña rellena su borde`
5. `panel: el mismo icono del logo que la bandeja`
6. `ajustes: tamaño de la interfaz`
7. `estado: Normal no se edita; Nuevo perfil y Editar; arranque en Normal más fijos`
8. `panel: zona de edición en gris y botones Nuevo perfil, Editar, Guardar y Descartar`
9. `app: cambios automáticos por programa aplazados mientras se edita`
10. `tema: paleta como datos y tema Predeterminado idéntico al actual`
11. `tema: Atardecer (beta) elegible en Ajustes`
12. `herramientas: capturas del panel y comparaciones simuladas para el README`
13. `README: rehecho con capturas, explicación del funcionamiento y preguntas frecuentes (español e inglés)`
14. `Repositorio: CHANGELOG, plantillas de incidencias, SECURITY y CONTRIBUTING`
15. `Documentación: PLAN.md y registro de la fase 10`
