# Plan por etapas de las 82 ideas (propuesta del 2026-12-04)

**Estado: aprobado por el autor el 2026-12-04** y anotado como fase 11 en `PLAN.md`. Ordena `docs/ideas-mejoras.md` en etapas según riesgo y peso. Las cifras de esfuerzo y riesgo son las de esa lista; no se han reverificado contra el código. Supuestos por defecto (sin respuesta del autor): la idea 16 queda al final de la etapa 6 y la CI (idea 7) va dentro de la etapa 3.

## Criterios de agrupación
1. **Lo que protege datos y pantalla va primero** (copias de la configuración, sesión que murió, rampa ajena): reduce el daño de cualquier error posterior.
2. **Una etapa = una sesión de creación** (regla del proyecto) y después una de test. Las ideas **L** o de riesgo **M/A** van **solas**; las **S/XS de riesgo B** se juntan por archivo tocado.
3. **Lo que cambia el modelo del panel va antes que lo que cuelga de él.** El botón único (19) fija qué botones existen; duplicar, renombrar o reordenar perfiles (25, 26, 35…) se hacen después para no rehacerlos.
4. **Lo que toca textos o aspecto de todo el panel va al final** (temas, teclado, inglés), cuando la interfaz ya no cambia; si no, se rehace.
5. **Lo que necesita OK (⚠)** no entra en una etapa sin pedirlo antes, idea por idea.
6. **Lo de riesgo alto (A)** no entra en el calendario: queda en «Laboratorio», solo con prototipo fuera del repositorio y OK.

## Reglas de todas las etapas
- Rama por etapa; `main` solo se toca con OK del autor. `pytest -q` en verde antes de cerrar y antes de publicar.
- Commits pequeños, en español, sin firmas de IA.
- **Cada versión se publica solo tras la sesión de test del autor** (lo que se ve en pantalla lo juzga él).
- Cada etapa deja en `REGISTRO.md` qué se hizo, qué falta y la lista de comprobación visual.
- Nada de registro de Windows, drivers ni red nueva sin OK. Dependencia nueva: licencia compatible con GPL v3 comprobada antes.
- **Cómo se deshace:** cada etapa es una rama; si algo falla, no se fusiona o se hace `git revert` de sus commits. Las versiones publicadas se pueden retirar y la actualización automática solo ofrece la última.

## Etapa 0 · Puerta previa: probar la 1.4.0 publicada
Sin código. El autor prueba «Actualizar ahora» desde la 1.3.0, la edición opcional y el tamaño de la interfaz (lista en `REGISTRO.md`, entrada del 2026-12-01). **Corregir fallos ahí es lo más barato y evita construir sobre algo roto.**

## Bloque 1 · Versión 1.5.0 (seguridad invisible y comodidad; casi todo riesgo B)

### Etapa 1 · Datos y arranque seguros (peso M) — ideas 3, 4, 2, 1, 15
| # | Idea |
|---|---|
| 3 | Copias de `config.json` (últimas 5) y recuperación automática |
| 4 | Número de versión de la configuración y migraciones, con pruebas de archivos antiguos |
| 2 | Detectar una sesión que murió sin restaurar y restaurar al abrir |
| 1 | Aviso si un monitor trae una rampa no neutra ajena a Vislumbra |
| 15 | Comprobar que la instalación está completa (`_internal`) |

Por qué juntas: todas tocan el arranque y la persistencia, y **la 4 prepara la 27 (importar/exportar)**. Orden interno: 3 → 4 → 2 → 1 → 15. Riesgo: tocan el arranque, así que se prueba abriendo y cerrando con pantallas reales y matando el proceso a propósito (con `--reset` a mano).

### Etapa 2 · Terminal, diagnóstico y soporte (peso S+S) — ideas 5, 6, 14, 57, 58
`--diagnostico` (sin identificadores), botón «Copiar informe» en Ajustes, mejor aviso cuando otra app pelea por la rampa, `--estado` en JSON y `--lista-perfiles`, y la guía para Stream Deck y AutoHotkey en el README. Casi todo vive en `__main__.py` y un diálogo; no toca la lógica de pantalla.

### Etapa 3 · Proyecto y calidad en GitHub (no toca la app) — ideas 71, 72, 81, 7; opcionales 8, 10, 9, 13, 11
- **3a (S, ⚠ 7):** plantillas de incidencias y pull request, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md` y **GitHub Actions con `pytest` en Windows** (7, necesita OK del autor; sin claves).
- **3b (opcional, en paralelo, ⚠ dependencias de desarrollo):** Ruff (8), Hypothesis para `color.py` (10), mypy gradual (9), prueba de humo que abra el panel del `.exe` (13) y prueba de actualización de punta a punta con dos versiones falsas (11). Ninguna se empaqueta en el `.exe`; las dependencias son solo de desarrollo y hay que comprobar su licencia.
- Se puede hacer cuando se quiera y no bloquea nada; el colaborador podría llevarla por pull request.

### Etapa 4 · Atajos y ayuda (peso S) — ideas 39, 55, 29, 61, 64
Atajos de ajuste rápido (gamma ±0,05, brillo ±1), interruptor «Pausar automatismos», elegir qué perfiles entran en el ciclo «siguiente», chuleta de atajos y pistas emergentes en todos los controles. Tocan `atajos.py`, `teclado.py`, `app.py` y diálogos. **Riesgo a vigilar:** los atajos de ajuste rápido repiten con la tecla pulsada, así que deben respetar los rangos de seguridad y no saturar el aplicador (debounce).

### Etapa 5 · Ajustes y mantenimiento (peso S) — ideas 21, 22, 74, 69, 49
«Iniciar con Windows» y otras opciones a Ajustes → General, elegir el monitor principal al apagar el principal, «Quitar Vislumbra de este equipo» (con confirmación), novedades tras actualizar y **límites de seguridad configurables** (49, riesgo M: es lo único de la etapa que puede dejar la pantalla ilegible; va al final, en Avanzado, con confirmación y reversión automática, y no puede superar un tope absoluto fijo).

**→ Publicar 1.5.0** (tras el test del autor).

## Bloque 2 · Versión 1.6.0 (el panel y los perfiles)

### Etapa 6 · Panel: tamaño y posición (peso M) — ideas 67, 18; después 16
- **67** (S): el panel nunca se abre fuera de pantalla si se quitó un monitor.
- **18** (M, riesgo M): agrandar desde cualquier esquina (petición A del autor).
- **16** (M-L, riesgo M, **al final y solo si 18 sale limpia**): escala correcta al mover el panel entre monitores con distinta escala; si resulta más difícil de lo previsto, se aparca.

Misma zona de código (posición y tamaño de la ventana), por eso juntas. Necesita al autor mirando con varios monitores.

### Etapa 7 · Botón único contextual (peso L, **sola, con plan propio y OK**) — idea 19
Petición B: un botón que haga Guardar, Guardar como, Renombrar, Borrar o Descartar según el estado. Cambia el modelo del panel y toca 3 o más archivos (`estado.py`, `panel.py`, pruebas): **plan detallado aparte** (qué muestra el botón en cada estado y qué pasa con los botones actuales) antes de escribir código. Debe ir antes de la etapa 8.

### Etapa 8 · Gestión de perfiles (peso M en total, tres sesiones cortas) — ideas 25, 35, 34, 28, 26, 36 · 27 · 31, 33, 59
- **8a (S, riesgo B):** duplicar (25), renombrar con doble clic (35), copiar ajustes entre canales (34), nota por perfil (28), reordenar (26) y buscador (36).
- **8b (M):** exportar e importar perfiles en JSON (27). Valida y recorta valores al importar (un archivo ajeno no puede saltarse los rangos de seguridad) y usa las migraciones de la etapa 1.
- **8c (S-M):** A/B entre dos perfiles cualesquiera (31), color o inicial por perfil (33) e icono de la bandeja que muestra el perfil activo (59).

**→ Publicar 1.6.0.**

## Bloque 3 · Versión 1.7.0 (ver mejor y automatizar)

### Etapa 9 · Zonas oscuras y primer arranque — ideas 37; después 65, 38
- **9a (M, B):** patrón de prueba integrado, de 0 a 30 (37). Ventana propia, sin tocar la lógica.
- **9b (L, riesgo M, sola):** asistente de primer arranque (65) y asistente «ver en lo oscuro» (38), que usan el patrón y el flujo de crear perfil de las etapas 7 y 8.

### Etapa 10 · Automatismos (peso M cada una, riesgo B a M)
- **10a (B):** perfil según la hora (53) y según batería o corriente (54). Comparten un «reloj» de reglas que respeta el interruptor de la etapa 4.
- **10b (M, sola):** pantalla completa sin asociar `.exe` (51), reglas por título de ventana (52) y prioridad visible cuando dos programas chocan (56). Tocan `procesos.py` y `programas.py`; **la consulta de fondo nunca a más de 1,5 s** (regla de la fase 10) y se mide el consumo antes y después.

**→ Publicar 1.7.0.**

## Bloque 4 · Versión 1.8.0 (edición avanzada y avisos)

### Etapa 11 · Edición avanzada (riesgo M, de a una) — ideas 30, 32, 40, 42, 43
Deshacer y rehacer (30), perfil temporal (32), transición suave desactivable (40), punto negro y punto blanco (42) y temperatura según la hora (43, que reutiliza el reloj de la 10a y la transición de la 40). Orden: 30 → 32 → 40 → 43 → 42. Las que cambian el cálculo (42) llevan pruebas de `color.py` primero y mantienen los rangos limitados.

### Etapa 12 · Avisos de compatibilidad (⚠ y riesgo M) — ideas 44, 50, 60
Aviso de HDR (44, lectura del estado de pantalla, **sin escribir nada**; ⚠ OK), aviso de pantalla completa exclusiva (50) y aviso breve en pantalla al cambiar de perfil (60). **La 60 puede dar problemas con anticheats:** ventana aparte, desactivada por defecto y a probar con el juego del autor antes de activarla.

**→ Publicar 1.8.0.**

## Bloque 5 · Versión 1.9.0 (aspecto y acabado; solo cuando la interfaz ya no cambia)

### Etapa 13 · Temas (peso L, sola) — ideas 20, 70
Tema actual intacto y «Atardecer» (beta) y después el modo claro. **Falta la imagen de referencia de la paleta**, que debe aportar el autor. Solo la paleta; sin nombres ni dibujos de terceros.

### Etapa 14 · Pulido final (peso M c/u) — ideas 66, 62, 63, 23, 17
Navegación completa por teclado (66), submenú por monitor en la bandeja (62), mini panel (63), y al final la **optimización de consumo** (23, etapa 0b de la fase 10) con la medida automática de la 17 como preparación. Esta última va la última porque cualquier cambio de interfaz posterior alteraría la medida.

### Etapa 15 · README y capturas (peso M) — ideas 24, 82
README con capturas, preguntas frecuentes y versión en inglés. Las capturas y el vídeo corto los hace el autor con la interfaz definitiva.

**→ Publicar 1.9.0.**

## Bloque 6 · Versión 2.0.0

### Etapa 16 · La app en inglés (peso L, sola) — idea 68
Toca todos los textos, por eso va después de que nada más cambie. Extraer los textos, traducir y probar los dos idiomas. Cada texto nuevo de etapas anteriores ya debería nacer en un único sitio para abaratar esta etapa.

### Etapa 17 · Distribución (⚠, una por una, con OK) — ideas 12, 73, 75, 79, 77, 78, 76, 80
Por orden de menor a mayor riesgo: Defender (79), CI que compile el zip (12), winget (75), página web (80), canal beta (76), zip más pequeño (78), instalador con desinstalador (73, **escribe en el registro; OK explícito**) y firma de código (77, requisitos sin verificar). Ninguna es necesaria para que la app esté completa; se hacen según interés del autor.

## Laboratorio: no entran en el calendario
**Riesgo alto, nunca en el núcleo sin OK y prototipo fuera del repositorio:** editor de curva por puntos (41), brillo por hardware DDC/CI (45) y WMI (46), saturación «Vislumbra Color» (47) y escala de grises y daltonismo (48; misma técnica que la 47). Cada una exige su propio plan y OK. La 45, la 46, la 47 y la 48 chocan con la regla «primero lo sencillo» y con la fase 5 del plan.

## Resumen
| Bloque | Etapas | Versión | Riesgo | Pesadas (solas) |
|---|---|---|---|---|
| 0 | Test 1.4.0 | — | — | — |
| 1 | 1 a 5 | 1.5.0 | bajo | ninguna |
| 2 | 6 a 8 | 1.6.0 | medio | 7 (botón único) |
| 3 | 9 y 10 | 1.7.0 | medio | 9b, 10b |
| 4 | 11 y 12 | 1.8.0 | medio | las ideas 40 y 60 |
| 5 | 13 a 15 | 1.9.0 | medio | 13 (temas) |
| 6 | 16 y 17 | 2.0.0 | medio y alto | 16 (inglés) |

Cobertura: las 82 ideas están asignadas (77 a etapas y 5 al laboratorio); ninguna se descarta salvo lo ya descartado en `ideas-mejoras.md`.
