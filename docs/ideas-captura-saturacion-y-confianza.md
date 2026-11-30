# Ideas guardadas: captura en directos, saturación, licencia y confianza

**Estado: solo ideas, nada ejecutado ni decidido.** Anotado el 2026-11-27 para retomarlo en otra sesión. Lo que se ve en pantalla se describe tal como lo contó el autor; no se ha reproducido.

## 1. El problema: los cambios no se ven al grabar o transmitir
- **Observado por el autor:** con Vislumbra, ni Discord (compartir pantalla) ni la grabación de la pantalla entera muestran el ajuste.
- **Lo que quiere conseguir:** que un streamer que hoy usa RivaTuner 2.24c (según el autor, sus cambios **sí** se ven al grabar o transmitir) pueda usar Vislumbra y que **los espectadores lo vean**.
- **Hipótesis (sin verificar):** la rampa de gamma se aplica en la salida hacia el monitor, después de la imagen que captura el software. Hay informes en foros de OBS de lo mismo con los ajustes del panel de NVIDIA (incluidos gamma y vibrance), así que **pasar a funciones de driver no garantiza que se vea**.
- **Por qué no cuadra del todo:** RivaTuner usa el mismo método («GDI gamma ramp», según su ventana). Si el streamer sí lo ve, puede ser porque captura con **capturadora o segundo PC** (ahí cualquier gamma se ve, Vislumbra incluida), porque RivaTuner hace algo distinto, o porque los espectadores en realidad no lo ven.

### Pruebas pendientes (de menor a mayor esfuerzo)
1. **Preguntar al streamer:** ¿OBS en modo pantalla, juego o ventana, o capturadora o segundo PC? Que grabe un clip corto activando y desactivando RivaTuner y mire si se nota.
2. **Prueba del autor con OBS** y un perfil muy marcado: captura de pantalla, de juego y de ventana. Discord puede comportarse distinto según el modo.
3. **Medida objetiva (script temporal fuera del repositorio):** pantallazos con varios métodos de captura de Windows, con y sin ajuste, para ver cuáles ven la rampa. Hace un cambio breve de gamma con restauración automática y necesita antes el OK del autor, que debe estar delante.

### Opciones según el resultado
| Resultado | Qué hacer |
|---|---|
| El streamer usa capturadora | Vislumbra ya sirve; solo hay que decírselo |
| Captura por software | **Mostrar los valores equivalentes para el filtro «Corrección de color» de OBS** (funciona con cualquier modo; es una aproximación y hay que calibrarla) |
| Hace falta el efecto en la propia imagen | Prototipo de la API de Magnificación de Windows (ver §2) |
| Dibujar una ventana encima de la pantalla | **Descartado por ahora:** añade retardo, no lo vería quien capture solo el juego y puede dar problemas con anticheats |

## 2. Saturación (aparcada antes por el autor)
- **Con la rampa de gamma no se puede** (solo ajusta cada canal por separado). Hace falta una matriz de color o las funciones del fabricante.
- **Opción barata, a probar con un prototipo fuera del repositorio:** `MagSetFullscreenColorEffect` (API de Magnificación de Windows). No usa drivers ni registro.
  - Microsoft recomienda otras APIs para lo demás.
  - Su ajuste cubre **todo el escritorio**, lo que chocaría con los perfiles por monitor.
  - **No encontré documentado** cómo se porta en pantalla completa exclusiva, por monitor ni ante la captura.
- **Preguntas que debe responder el prototipo, con la pantalla y el juego del autor:**
  1. ¿Se puede aplicar saturación?
  2. ¿Se puede aplicar por monitor?
  3. ¿Funciona con el juego en modo sin bordes?
  4. ¿Lo ve OBS?
- **Opción cara:** funciones de cada fabricante (NVAPI, ADL). El equipo de pruebas mezcla dos GPU, así que serían al menos dos caminos de código. Es la **fase 5** de `PLAN.md`: preguntar antes y con plan de reversión. «A nivel de driver» **no** significa escribir un driver propio (no es viable).
- **Encaje en la app:** `color.py` es lógica pura y `display.py` es lo único que habla con Windows. Una opción nueva iría junto a `display.py` sin rehacer el resto, y la gamma seguiría igual.

## 3. Licencia y confianza (pendiente de confirmar)
- **Hash y análisis:** publicar el **SHA-256** de cada versión (`SHA256SUMS` en la publicación) y el enlace del **análisis de VirusTotal**. **El autor quiere hacerlo.** Antes de subir el `.exe` a VirusTotal, comprobar que no lleva **rutas personales** dentro (se hace público; no se sabe si PyInstaller las incrusta). Entra en la lista de la fase 6.
- **Licencia, recomendación:** **GPLv3** (como está) y, más adelante, Microsoft Store. **No** licencia no comercial.
  - La GPL **no impide que otros vendan**, solo les obliga a publicar el código y mantener GPLv3. Lo que impide vender es solo una licencia no comercial, que no es software libre.
  - Comprobado en el entorno: `pystray` LGPLv3, `Pillow` MIT-CMU, `six` MIT, PyInstaller GPLv2+ con excepción que permite cualquier licencia en lo empaquetado. Todo es compatible con GPLv3. `keyboard` ya no está instalado.
  - **Microsoft Store:** el contrato por defecto de la Store no deja redistribuir, lo que choca con la GPL. Los proyectos lo resuelven con una licencia propia o un permiso expreso de distribución en la Store. Como titular del copyright el autor puede hacerlo; **no es asesoría legal**, y con código de terceros haría falta su permiso.
  - **Sin verificar:** requisitos y costes de la cuenta de la Store, y si evita los avisos de SmartScreen.
- **Sigue pendiente de `PLAN.md`:** el nombre del aviso de copyright y los términos de OpenAI sobre el logo.

## 4. Orden sugerido
1. Sesión de planificación del `.exe` (fase 6), con hash, VirusTotal y comprobación de rutas personales.
2. Las pruebas de §1, en una sesión de test con el autor delante.
3. Según el resultado, la exportación a valores de OBS o el prototipo de §2.

## 5. Ideas de mejora de la interfaz (de un amigo del autor, 2026-11-29)
Evaluadas por lectura del código (`panel.py`, `widgets.py`); nada implementado ni probado.
- **Quitar «Editando «Perfil N»»** de la tarjeta: factible, esfuerzo bajo. Libera la fila de los botones (el código calcula el ancho del nombre para que no choquen). El nombre ya sale en la pestaña de cada monitor; hay que dejar claro qué perfil se edita.
- **Evitar cambios por error:** factible. Los clics peligrosos no son los botones (Borrar ya pide confirmación) sino mover un deslizador o la rueda sin querer. Propuesta: un **candado opcional** que bloquee los deslizadores, mejor que un «modo edición» completo (añade un clic a lo más frecuente).
- **Reescalado elegido por el usuario:** factible, esfuerzo medio. Hoy la escala sale de Windows al arrancar (`widgets.px()`); una opción 100/125/150/200 % multiplicaría ese factor, guardada en la configuración, y reconstruiría el panel o pediría reiniciar. **Sin comprobar** que todo el diseño use `px()`. Redimensionar arrastrando el borde es más difícil (diseño dibujado a medida).
- **Mismo `isotipo.svg` como icono:** **no hace falta aportar nada.** No existe ningún `isotipo.svg` (la idea del amigo lo daba por supuesto; «isotipo» es el símbolo sin texto del logo). Los iconos de la bandeja, la ventana y el `.ico` ya salen del mismo símbolo, aislado del `logo.png` (hecho con ChatGPT) por `herramientas/generar_iconos.py`. Un SVG vectorial solo haría falta para GitHub o una web, y habría que **redibujar** el símbolo (tres formas geométricas), lo que ya no es copia exacta del logo: decisión del autor. Windows no usa SVG para bandeja, `.exe` o ventana. La licencia del logo sigue pendiente.
- **Rehacer el panel con otra tecnología** (Qt con PySide6 LGPLv3, interfaz web empaquetada o C#): posible, esfuerzo muy alto (panel, diálogos y pruebas). La lógica no depende de Tk, pero Qt engorda el `.exe` y complica el empaquetado; C# obligaría a rehacer toda la lógica. **Recomendación:** primero `.exe` y atajos; si luego el acabado no basta, prototipo pequeño en Qt con un solo diálogo para comparar.

## 6. Aclaraciones del autor sobre la interfaz (2026-11-29)
- **Icono idéntico en todas partes.** Causa verificada por lectura: el panel dibuja el logo con `widgets.dibujar_logo` (tres polígonos lisos copiados de la maqueta), mientras que la bandeja, la ventana y el `.ico` salen de tu `logo.png` recortado (`herramientas/generar_iconos.py`, con su textura). Son dos dibujos distintos. **Propuesta (recomendada):** una sola fuente, la del logo del autor: que el panel muestre las mismas imágenes `assets/iconos/glifo-<N>.png` (la del tamaño más cercano a la escala), en lugar de dibujar polígonos. *Alternativa:* regenerar todos los iconos desde los polígonos lisos (más limpio a 16 px, pero deja de ser el logo hecho con ChatGPT). Esfuerzo bajo.
- **Edición opcional (aclarada).** El panel queda limpio y **todo lo de «Editando» sale en gris** hasta que se activa:
  - Con «Normal» seleccionado: la zona de edición, en gris, con un botón **«Nuevo perfil»**; al pulsarlo se crea el perfil y se activa la edición.
  - Con un perfil propio: la zona, en gris, con un botón **«Editar»**; al pulsarlo se activan los deslizadores y aparecen Guardar y Descartar. Al salir con cambios sin guardar, se pregunta.
  - Sustituye a la línea «Editando «X»» y al candado propuesto antes. Cambiar de perfil, A/B y «Activo» siguen siempre disponibles.
  - **Hoy** mover un deslizador con «Normal» crea «Perfil N» solo; eso desaparece, y hay que actualizar sus pruebas (`test_panel`, `test_estado`).
  - **Factible, esfuerzo medio.** Coste: un clic más para ajustar un perfil existente. **Decisiones para la sesión de creación:** ¿se puede ajustar «Normal» en vivo sin crear perfil?; ¿qué pasa si cambian los programas asociados mientras se edita?; el estado al arrancar es «sin editar».

## 7. Decisiones del autor sobre la edición y el arranque (2026-11-29)
- **«Normal» nunca se edita:** es siempre el punto de partida y de restauración. La edición solo se activa con **«Nuevo perfil»** (empieza en valores neutros) o con **«Editar»** sobre un perfil propio. Desaparece el comportamiento actual de crear «Perfil N» al mover un deslizador con Normal.
- **Programas asociados mientras se edita (propuesta recomendada, a confirmar):** el cambio automático se **aplaza** hasta salir de la edición, con aviso en el panel («Se aplicará «B» al terminar de editar»). Si el perfil editado es el que el programa activaría, no hay conflicto. *Alternativas:* cambiar y salir de la edición preguntando por lo no guardado, o cambiar sin salir (confuso).
- **Arranque:** el perfil activo empieza **siempre en «Normal»**; los monitores con **perfil fijo** aplican el suyo. **Cambia** la decisión 3 del plan de la fase 2 (que aplicaba al abrir el perfil activo guardado). **Por confirmar:** si un programa asociado ya está abierto al arrancar, su perfil se aplica igualmente (comportamiento actual de la fase 4).
- **Perfil fijo por monitor:** ya se guarda en `config.json` y se aplica al arrancar (comprobado por lectura, no reiniciando la app). **Sin verificar:** que el identificador del monitor sea estable tras reiniciar o reconectar; si cambia, ese monitor vuelve a «sigue al activo».

## 8. Pulido visual del panel (2026-11-29, a partir de una captura del autor)
Fallos vistos en la pestaña de un monitor y en la curva. Causas halladas **por lectura** (`panel.py`, `widgets.py`); no se reprodujeron ni se arreglaron. La captura no se guarda en el repositorio (muestra el nombre real del monitor).
- **Curva (`GraficoCurva`):** `create_line(..., smooth=True)` sobre una lista de puntos; el lienzo de Tk no suaviza bordes, así que se ven escalones y tramos cortados.
- **Casilla (`widgets.Casilla`):** cuadrado redondeado dibujado a mano (8 puntos por esquina, sin suavizado); con escala de Windows del 125 % se ve irregular y no del todo cuadrado.
- **Título tapado por la casilla en la pestaña del monitor:** el título y la casilla se colocan sin reservar el ancho de la casilla. Recortar el título con `recortar` (puntos suspensivos).
- **Barra de color inferior de la tarjeta de la pestaña que no llega a rellenar el borde:** causa sin localizar; error de medidas.
- **Arreglo propuesto:** un ayudante común que dibuje las piezas curvas con Pillow (ya es dependencia): a 4× de tamaño y reducido, a un `PhotoImage`. Orden: casilla y curva, y después barra y título de la pestaña. Cubre buena parte del acabado profesional que pedía el amigo sin cambiar de tecnología. Esfuerzo medio. Comprobar a 100 %, 125 % y 150 %.

## 9. ¿Rehacer la interfaz con otra tecnología? Temas y un tema «beta» (2026-11-29)
Petición del autor: valorar rehacer el panel con algo más escalable y estético, y añadir un tema de cristal con la paleta de un atardecer tropical (referencia: un póster de paleta de color de un videojuego) como **beta**, dejando el actual como predeterminado. Solo ideas; nada hecho ni probado.
- **Lo que Tk no hace bien:** transparencia por elemento y desenfoque del fondo (cristal real) y bordes suavizados (se arregla con Pillow, como parche). **Sí entra en Tk:** degradados, colores a elegir, tipografía propia (fuente libre OFL, p. ej. Anton o Bebas Neue, cargada con `ctypes`) y transparencia global de la ventana. Un cristal «de imitación» es posible.
- **Opciones para el cristal real:** Qt con PySide6 (LGPLv3, compatible con GPLv3; hojas de estilo para los temas); interfaz web dentro de la app (HTML y CSS, como la maqueta; **sin comprobar** la transparencia en Windows); C# con WPF o WinUI (obligaría a rehacer también la lógica).
- **Freno:** hay que reescribir panel, diálogos y pruebas; el `.exe` pesa más y se complica el empaquetado. La lógica (`estado`, `perfiles`, `aplicador`, `color`, `display`) no depende de Tk, así que cambiar solo la interfaz es posible.
- **Propuesta:** (1) ya, en Tk, reunir los colores en un **tema** intercambiable (el actual de predeterminado, el nuevo como «beta» en Ajustes; sirve con cualquier tecnología); (2) maqueta del tema nuevo y prototipo pequeño de un diálogo en Qt y en la opción web; comparar aspecto, escalado, peso del `.exe` y arranque; (3) decidir con esos datos.
- **Propiedad intelectual:** usar solo la **paleta** (violeta, magenta, naranja, amarillo; extraer los valores exactos de la imagen cuando toque). No usar los nombres «GTA» ni «Vice City», su tipografía ni el dibujo (de otra artista). Nombre propio para el tema, p. ej. «Atardecer» o «Neón».
