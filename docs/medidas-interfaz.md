# Medidas de consumo de la interfaz (línea base)

**2026-11-29, versión 1.3.0 (`Vislumbra.exe`) en marcha desde hacía varias horas.** Solo lectura del proceso (PowerShell) y cronometraje de llamadas con el entorno virtual; no se tocó la gamma. Un solo equipo (16 núcleos lógicos), sin rutas ni nombres de monitor. Las cifras de CPU son «% de **un** núcleo»; el total del equipo es ese valor dividido entre 16.

## Proceso
| Estado | Memoria de trabajo | Memoria privada | Hilos | Handles | CPU (% de un núcleo) |
|---|---|---|---|---|---|
| Panel visible | 49,4 MB | 32,9 MB | 12 | 383 | 3,96 % (30 s) y 2,7 % (20 s) |
| **Panel oculto** | 47,9 MB | 33,9 MB | 12 | 383 | **3,54 % (30 s)** |

El Administrador de tareas mostraba 17 MB porque su columna es solo el conjunto de trabajo *privado*.

## Reparto por hilo (panel oculto, 30 s)
| Hilo (creado) | % de un núcleo |
|---|---|
| Creado a las 19:14, no al arrancar | **1,72** |
| Creado al arrancar | 1,09 |
| Principal | 0,52 |
| Creado a las 19:14 | 0,21 |

Windows no da nombres de hilo, así que **qué hilo es cuál es una hipótesis**.

## Coste de las llamadas (medido en este equipo)
| Llamada | Coste | Frecuencia en la app | Aporte estimado |
|---|---|---|---|
| `display.listar_monitores()` | 2,44 ms | cada 0,25 s (en cada vigilancia) | ~1,0 % |
| `display.leer_rampa` × 3 monitores | 1,93 ms por ronda | cada 0,25 s | ~0,8 % |
| `procesos.nombres_en_ejecucion()` | 12,2 ms | cada 1 s | ~1,2 % |

Las dos primeras suman ~4,4 ms × 4 por segundo ≈ **1,75 %** (cuadra con el hilo de 1,72 %), y la lista de procesos ≈ **1,2 %** (cuadra con el de 1,09 %). **Es una coincidencia numérica, no una prueba.**

## Conclusiones (por confirmar)
- **Ocultar el panel no reduce el consumo:** es casi todo trabajo de fondo, no de dibujo. Un rediseño visual no lo empeoraría; **bajarlo es otra tarea**.
- En el total del equipo es ~0,2 % de la CPU. No se puede afirmar que cause pérdida de FPS; lo único que lo dirá es la prueba del autor en un juego.
- **Candidatos a reducir** (sin cambiar lo que hace la app): listar los monitores cada 1 s y no cada 0,25 s (la lectura de la rampa sigue a 4 por segundo; **el autor no admite consultas a más de 1,5 s**); no mirar los procesos si no hay programas asociados (si no, se queda en 1 s); la cola de Tk de 50 ms a 100 ms (el principal, 0,52 %).
- **Sin medir:** el efecto de esos cambios, la actividad durante un juego, el uso de GPU y el tiempo de arranque.

## Herramienta `herramientas/medir_consumo.py` (etapa 0)
Solo lectura, con `ctypes` (`GetProcessTimes`, `GetProcessMemoryInfo`, hilos con `GetThreadTimes`). Uso: `python herramientas/medir_consumo.py --segundos 30 --por-hilo [--md]`.

**Comprobación cruzada (29-nov, `Vislumbra.exe` en marcha, 10 s, estado del panel sin anotar):** 2,94 % de un núcleo (0,18 % del equipo), 48,0 MB de trabajo, 33,9 MB privados, 12 hilos, 385 handles; dos hilos con 1,70 % y 1,24 %. **Coincide con las medidas de PowerShell de arriba**, así que la herramienta sirve de vara. Sigue pendiente medir con el panel visible y con un deslizador en movimiento, y repetirlo en cada etapa.
