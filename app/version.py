"""Versión de la app y de dónde se bajan las actualizaciones.

VERSION se sube a mano antes de publicar una versión nueva, y el tag del release de GitHub tiene que ser
"v" + VERSION (herramientas/compilar.py lo controla). REPO es "usuario/repositorio" en GitHub. AUTO_REPO lo
reemplaza (útil para probar con otro repositorio); vacío desactiva la búsqueda de actualizaciones (así corren los tests)."""
import os
import sys

VERSION = "0.1.11"
REPO = os.environ.get("AUTO_REPO", "ledesmamatiasarispe/gestionautomotorapb")

# nombre visible (provisorio) y nombre del ejecutable: los usan la pantalla, el actualizador y compilar.py
NOMBRE = "Gestión Automotor APB"
EXE_NOMBRE = "GestionAutomotorAPB"

# la versión compilada (PyInstaller) es la única que se actualiza sola: en desarrollo se usa git
COMPILADA = bool(getattr(sys, "frozen", False))
