"""python -m app (o GestionAutomotorAPB.exe, la versión compilada)  ->  levanta la app en http://localhost:8097
(y en la red, para las otras PCs y tablets). La versión compilada además abre el navegador al arrancar.
AUTO_PUERTO cambia el puerto y AUTO_NAVEGADOR=0 evita abrir el navegador (para pruebas o un servidor sin pantalla)."""
import os
import sys
import threading
import webbrowser

import uvicorn

from app.main import app
from app.version import COMPILADA, NOMBRE, VERSION

PUERTO = int(os.environ.get("AUTO_PUERTO", "8097"))

if __name__ == "__main__":
    # redirigida a un archivo (logs, accesos directos), la salida usaría la página de códigos de Windows y "Gestión"
    # saldría como "Gesti�n"; en una consola de verdad Python ya escribe Unicode
    if sys.stdout and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(f"{NOMBRE} {VERSION} - http://localhost:{PUERTO}  (cerrar esta ventana apaga la app)")
    if COMPILADA and os.environ.get("AUTO_NAVEGADOR", "1") != "0":
        threading.Timer(2, webbrowser.open, [f"http://localhost:{PUERTO}"]).start()
    # el objeto app directo (no "app.main:app"): compilada, uvicorn no puede importar el módulo por nombre
    uvicorn.run(app, host="0.0.0.0", port=PUERTO)
