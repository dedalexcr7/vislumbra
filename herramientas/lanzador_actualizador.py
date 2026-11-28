# SPDX-License-Identifier: GPL-3.0-or-later
"""Punto de entrada de ``Actualizador.exe`` (lo usa ``vislumbra.spec``): el ayudante que reemplaza los archivos de la
app por los de la versión nueva. Toda la lógica está en ``vislumbra/actualizador.py`` (solo biblioteca estándar)."""

import sys

from vislumbra.actualizador import main

if __name__ == "__main__":
    sys.exit(main())
