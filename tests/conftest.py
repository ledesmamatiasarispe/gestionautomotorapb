"""Los tests nunca salen a internet: sin repositorio, la app no busca actualizaciones en GitHub al arrancar.
Tiene que estar antes de importar app (version.py lee AUTO_REPO al cargarse).
AUTO_MAIL=0: el programador del resumen semanal no arranca (los tests de correo llaman a revisar() a mano, con
smtplib reemplazado)."""
import os

os.environ["AUTO_REPO"] = ""
os.environ["AUTO_MAIL"] = "0"
