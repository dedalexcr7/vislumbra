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
