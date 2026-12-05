# Ideas de mejora (lista del 2026-12-04)

Lista de 82 ideas surgida en una sesión dedicada solo a ideas. **No es un plan aprobado:** el autor elige cuáles pasan a `PLAN.md`. Antes de escribirla se comprobó en el código que no existían todavía: duplicar perfiles, importar y exportar, aviso de HDR, orden de diagnóstico, CI ni idiomas. Las pistas emergentes y la escritura segura de la configuración ya existen en parte, y se indica donde toca.

**Esfuerzo**, con trabajos ya hechos como referencia:
- **XS:** minutos.
- **S:** alrededor de una hora, un archivo y sus pruebas.
- **M:** como la etapa 3 de la fase 10 (tamaño de la interfaz).
- **L:** como la etapa 4 de la fase 10 (edición opcional) o la fase 9.
- **XL:** varias sesiones o una técnica nueva.

**Riesgo** de introducir errores: B bajo, M medio, A alto. ★ = recomendada para empezar. ⚠ = necesita OK del autor por las reglas del proyecto (red, registro, drivers o dependencia nueva).

## A. Robustez y menos errores
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 1 ★ | Al arrancar, si un monitor trae una rampa no neutra que no puso Vislumbra (lo que pasó con la 1.2.0), avisar y ofrecer partir de la neutra | M | B |
| 2 ★ | Detectar una sesión que murió sin restaurar (cuelgue, corte de luz) y restaurar los monitores al abrir | S | B |
| 3 ★ | Copias de `config.json` (las últimas 5) y recuperación automática si se daña | S | B |
| 4 | Número de versión en la configuración, migraciones y pruebas con archivos de versiones antiguas | M | B |
| 5 ★ | Orden `--diagnostico`: informe sin identificadores (versión, monitores, rampa frente a perfil) | S | B |
| 6 | Botón «Copiar informe para una incidencia» en Ajustes (usa el 5) | S | B |
| 7 ★ | GitHub Actions: `pytest` en Windows en cada `push` y pull request; clave con un colaborador ⚠ | S | B |
| 8 | Lint con Ruff en CI ⚠ dep. MIT | S | B |
| 9 | Comprobación de tipos gradual (mypy o pyright) ⚠ dep. | M | B |
| 10 | Pruebas de propiedades de `color.py` con Hypothesis (MPL 2.0, compatible) ⚠ dep. | S | B |
| 11 | Prueba automática de la actualización de punta a punta con dos versiones falsas en local | M | M |
| 12 | Compilar el zip en CI y adjuntarlo a la release, sin depender del PC del autor ⚠ | M | M |
| 13 | Prueba de humo que abra y cierre el panel real del `.exe` (hoy no lo abre) | M | B |
| 14 | Mejor explicación cuando otra app pelea por la rampa (f.lux, NVIDIA, otra Vislumbra) | S | B |
| 15 | Comprobar al arrancar que la instalación está completa (`_internal`) y dar un mensaje claro si no | S | B |
| 16 | Escala correcta al mover el panel entre monitores con distinta escala | M-L | M |
| 17 | Medir el consumo con umbral automático, como preparación de la etapa 0b | M | B |

## B. Pendientes ya pedidos o planeados
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 18 ★ | Agrandar el panel desde **cualquier** esquina (petición A) | M | M |
| 19 ★ | Botón único contextual de guardado (petición B; plan y OK primero) | L | M |
| 20 | Temas: el actual y «Atardecer» (falta la imagen de referencia) | L | M |
| 21 | Llevar «Iniciar con Windows» y otras opciones a Ajustes → General | S | B |
| 22 | Elegir qué monitor pasa a ser principal al apagar la principal | S | B |
| 23 | Menos consumo en reposo (etapa 0b) | L | M |
| 24 ★ | README con capturas, preguntas frecuentes e inglés (etapa 7) | M | B |

## C. Perfiles
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 25 ★ | Duplicar perfil | S | B |
| 26 | Reordenar perfiles (subir y bajar) | S | B |
| 27 ★ | Exportar e importar uno o todos los perfiles (JSON) para compartirlos | M | B |
| 28 | Nota o descripción por perfil | S | B |
| 29 | Elegir qué perfiles entran en el ciclo del atajo «siguiente» | S | B |
| 30 | Deshacer y rehacer al editar (Ctrl+Z / Ctrl+Y) | M | M |
| 31 | A/B entre dos perfiles cualesquiera, no solo con «Normal» | S-M | B |
| 32 | Perfil temporal: se aplica X minutos y vuelve solo | M | B |
| 33 | Color o inicial por perfil, visible en la lista y en la bandeja | S | B |
| 34 | Copiar los ajustes de un canal a otro (R → G y B) | S | B |
| 35 | Renombrar con doble clic en el nombre | S | B |
| 36 | Buscador en la lista cuando hay muchos perfiles | S | B |

## D. Pantalla y color
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 37 ★ | Patrón de prueba integrado (grises cercanos al negro, de 0 a 30) para ajustar las zonas oscuras | M | B |
| 38 | Asistente «ver en lo oscuro» paso a paso con ese patrón | L | M |
| 39 ★ | Atajos de ajuste rápido (gamma ±0,05, brillo ±1), aparcados desde la fase 3 | S-M | B |
| 40 | Transición suave entre perfiles (fundido corto, desactivable) | M | M |
| 41 | Editor de curva por puntos | L | A |
| 42 | Punto negro y punto blanco como controles explícitos | M | M |
| 43 | Temperatura según la hora (día y noche) | M | M |
| 44 | Avisar si un monitor tiene HDR activo, donde la rampa se comporta distinto ⚠ | M | M |
| 45 | Brillo por hardware DDC/CI en monitores externos ⚠ | L | A |
| 46 | Brillo del portátil por WMI ⚠ | M | M |
| 47 | Saturación con «Vislumbra Color» como complemento ⚠ (ver `ideas-captura-saturacion-y-confianza.md`) | XL | A |
| 48 | Escala de grises y filtros para daltonismo (misma técnica que el 47) | L | A |
| 49 | Límites de seguridad configurables en Avanzado, con confirmación | S | M |
| 50 | Avisar si un juego en pantalla completa exclusiva ignora la rampa | M | M |

## E. Automatización
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 51 | Perfil al poner cualquier ventana a pantalla completa, sin asociar el `.exe` | M | M |
| 52 | Reglas por título de ventana, además del `.exe` | M | M |
| 53 | Perfil según la hora | M | B |
| 54 | Perfil según batería o corriente (portátil) | M | B |
| 55 ★ | Interruptor «Pausar automatismos» | S | B |
| 56 | Prioridad visible y editable cuando dos programas chocan | M | M |
| 57 ★ | `--estado` (JSON) y `--lista-perfiles` en la terminal, para Stream Deck o AutoHotkey | S | B |
| 58 | Guía en el README para integrarla con Stream Deck y AutoHotkey | XS | B |

## F. Interfaz
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 59 ★ | El icono de la bandeja muestra qué perfil está activo (color o letra, también en su pista) | S-M | B |
| 60 | Aviso breve en pantalla al cambiar de perfil por atajo; ventana aparte y desactivable, a probar con anticheat | M | M |
| 61 | Chuleta con todos los atajos | S | B |
| 62 | Submenú por monitor en la bandeja | M | M |
| 63 | Mini panel compacto (solo perfil y gamma) | M | M |
| 64 | Pistas emergentes en **todos** los controles (hoy solo en algunos) | S | B |
| 65 ★ | Asistente de primer arranque: qué es, emergencia Ctrl+Alt+0 y crear un perfil | M | B |
| 66 | Navegación completa por teclado, con foco visible | M | M |
| 67 ★ | Que el panel nunca se abra fuera de pantalla si se quitó un monitor | S | B |
| 68 | La app en inglés | L | M |
| 69 | Mostrar las novedades de la versión nueva al primer arranque tras actualizar | S | B |
| 70 | Modo claro (después de los temas) | M | M |

## G. Distribución y proyecto
| # | Idea | Esf. | Riesgo |
|---|---|---|---|
| 71 ★ | Plantillas de incidencias y de pull request, y `CONTRIBUTING.md` | S | B |
| 72 | `SECURITY.md`: cómo avisar de un fallo de seguridad | XS | B |
| 73 | Instalador con desinstalador (Inno Setup); escribe en el registro ⚠ | M-L | M |
| 74 ★ | «Quitar Vislumbra de este equipo»: borra los accesos de inicio y menú Inicio y `%APPDATA%`, con confirmación | S | B |
| 75 | Publicarla en winget ⚠ | M | B |
| 76 | Canal beta opcional en Ajustes | M | M |
| 77 | Firma de código gratuita para proyectos libres (p. ej. SignPath Foundation; requisitos sin verificar) ⚠ | M + trámites | B |
| 78 | Zip más pequeño quitando módulos que no se usan (sin UPX, que dispara antivirus) | M | M |
| 79 | Enviar el `.exe` a Microsoft para que revise falsos positivos de Defender ⚠ | XS | B |
| 80 | Página web sencilla con GitHub Pages ⚠ | M | B |
| 81 | `CHANGELOG.md` sacado de las notas de cada versión | S | B |
| 82 | Captura o vídeo corto para el README (lo graba el autor) | S | B |

## Descartadas a propósito
Cuentas, telemetría, superposiciones dentro del juego, promesas de «más FPS» y NVAPI sin OK del autor: chocan con las reglas del proyecto o con el riesgo de anticheat.

## Orden sugerido
1. **Primero, una sesión de test de la 1.4.0** publicada (aún nadie la había abierto al escribir esta lista): corregir fallos ahí es lo más barato.
2. **Robustez (riesgo bajo):** 7, 2, 3, 1, 5, 67, 25, 55, 57 y 74.
3. **Lo pendiente y lo que se ve:** 18, 19 (con plan), 39, 59, 37, 65, 24 y 71.
4. Publicar la 1.5.0.
