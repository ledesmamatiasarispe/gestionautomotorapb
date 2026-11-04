"""Archivos subidos (fotos de vehículos, la póliza original, la foto del documento): validación y dónde se guardan.

Mismo mecanismo que UltraMantenimiento: data/adjuntos/<carpeta>/ con nombre aleatorio (el nombre original solo se
muestra, nunca se usa como ruta), y se valida la FIRMA del contenido, no solo la extensión, para que un ejecutable
renombrado a .jpg no entre. Los casos de uso escriben el archivo antes del INSERT y lo borran si la transacción
falla; los que se eliminan, se borran después del commit.
Abajo, el caso "un archivo activo por dueño" (subir archiva el anterior) que comparten la póliza y el documento:
subir_unico / dar_de_baja / para_bajar abren su propia transacción; activo / anteriores leen dentro de la del que llama.
"""
import re
import secrets
from pathlib import Path

from . import db
from .servicios import ErrorDeNegocio, NoEncontrado, _actualizar, _fila, _insertar

MAX_ARCHIVO = 20 * 1024 * 1024
# extensión -> (MIME, es imagen, cómo empieza el archivo)
_TIPOS = {
    "jpg": ("image/jpeg", True, b"\xff\xd8\xff"),
    "jpeg": ("image/jpeg", True, b"\xff\xd8\xff"),
    "png": ("image/png", True, b"\x89PNG\r\n\x1a\n"),
    "pdf": ("application/pdf", False, b"%PDF-"),
}
IMAGENES = ("jpg", "jpeg", "png")
IMAGENES_Y_PDF = IMAGENES + ("pdf",)


def _nombre_para_mostrar(nombre) -> str:
    """Solo el nombre (sin carpetas), sin caracteres de control. Nunca se usa como ruta."""
    base = re.split(r"[\\/]", str(nombre or ""))[-1]
    base = "".join(ch for ch in base if ch.isprintable()).strip().strip(".")
    return base[:150] or "archivo"


def validar(nombre, datos: bytes, permitidos: tuple[str, ...]) -> dict:
    """Controla extensión, tamaño y firma. Devuelve nombre, ext, tipo (MIME), es_imagen y tamanio."""
    nombre = _nombre_para_mostrar(nombre)
    ext = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    if ext not in permitidos:
        raise ErrorDeNegocio(f"Tipo de archivo no admitido. Se aceptan: {', '.join(permitidos)}.")
    if not datos:
        raise ErrorDeNegocio("El archivo está vacío.")
    if len(datos) > MAX_ARCHIVO:
        raise ErrorDeNegocio(f"El archivo supera el máximo de {MAX_ARCHIVO // (1024 * 1024)} MB.")
    mime, es_imagen, firma = _TIPOS[ext]
    if not datos.startswith(firma):
        raise ErrorDeNegocio(f"El archivo no es un .{ext} válido (su contenido no coincide con la extensión).")
    return {"nombre": nombre, "ext": "jpg" if ext == "jpeg" else ext, "tipo": mime, "es_imagen": es_imagen,
            "tamanio": len(datos)}


def carpeta(sub: str) -> Path:
    """sub lo arma el código ("vehiculos/12"); igual se limita a letras, números y barras."""
    return db.DB_PATH.parent / "adjuntos" / re.sub(r"[^A-Za-z0-9/]", "", sub)


def guardar(sub: str, ext: str, datos: bytes) -> str:
    """Escribe el archivo con un nombre aleatorio y devuelve ese nombre."""
    destino = carpeta(sub)
    destino.mkdir(parents=True, exist_ok=True)
    archivo = f"{secrets.token_hex(16)}.{ext}"
    (destino / archivo).write_bytes(datos)
    return archivo


def borrar(sub: str, archivos) -> None:
    for a in archivos:
        (carpeta(sub) / a).unlink(missing_ok=True)


def ruta(sub: str, archivo: str) -> Path:
    r = carpeta(sub) / archivo
    if not r.is_file():
        raise NoEncontrado("El archivo no está en la carpeta de adjuntos.")
    return r


# ── "un archivo activo por dueño" (póliza original, foto del documento) ─────
# Tablas con la misma forma (poliza_adjuntos, documento_fotos): <columna del dueño>, archivo, nombre, tipo, tamanio,
# es_imagen, activo. Subir otro ARCHIVA el anterior (activo = 0), no lo borra; dar de baja lo saca sin reemplazo.
# `tabla`, `columna` y `entidad` los pone el código, nunca el usuario. Lo usan polizas.py y documentacion.py.

def columnas(columna: str) -> str:
    """Lo que se devuelve de cada archivo (nunca el nombre aleatorio en disco)."""
    return f"id, {columna}, nombre, tipo, tamanio, es_imagen, activo, creado_por, creado_en"


def activo(c, tabla: str, columna: str, dueno_id: int) -> dict | None:
    a = c.execute(f"SELECT {columnas(columna)} FROM {tabla} WHERE {columna}=? AND activo=1 ORDER BY id DESC LIMIT 1",
                  (dueno_id,)).fetchone()
    return dict(a) if a else None


def anteriores(c, tabla: str, columna: str, dueno_id: int) -> list[dict]:
    return [dict(r) for r in c.execute(f"SELECT {columnas(columna)} FROM {tabla} WHERE {columna}=? AND activo=0 "
                                       "ORDER BY id DESC", (dueno_id,))]


def subir_unico(usuario: dict, *, tabla: str, columna: str, dueno_id: int, entidad: str, accion: str, sub: str,
                nombre, datos: bytes, permitidos: tuple[str, ...], exigir) -> dict:
    """Valida el archivo, y en UNA transacción: exigir(c) (el dueño se puede modificar), archiva el activo e inserta
    el nuevo con su renglón de historial (entidad, dueno_id, accion). El archivo se escribe antes del INSERT y se
    borra si la transacción falla."""
    info = validar(nombre, datos, permitidos)
    archivo = None
    try:
        with db.transaccion() as c:
            exigir(c)
            for viejo in c.execute(f"SELECT id FROM {tabla} WHERE {columna}=? AND activo=1", (dueno_id,)).fetchall():
                _actualizar(c, usuario, tabla, viejo["id"], {"activo": 0}, None)
            archivo = guardar(sub, info["ext"], datos)
            fila = {columna: dueno_id, "archivo": archivo, "nombre": info["nombre"], "tipo": info["tipo"],
                    "tamanio": info["tamanio"], "es_imagen": int(info["es_imagen"])}
            nuevo = _insertar(c, usuario, tabla, fila, entidad, accion, dueno_id)
            return dict(c.execute(f"SELECT {columnas(columna)} FROM {tabla} WHERE id=?", (nuevo,)).fetchone())
    except BaseException:
        if archivo:
            borrar(sub, [archivo])
        raise


def dar_de_baja(usuario: dict, *, tabla: str, columna: str, adjunto_id: int, entidad: str, accion: str, que: str) -> dict:
    """El archivo queda guardado (archivado), solo deja de ser el activo."""
    with db.transaccion() as c:
        a = _fila(c, f"SELECT * FROM {tabla} WHERE id=?", (adjunto_id,), que)
        _actualizar(c, usuario, tabla, adjunto_id, {"activo": 0}, entidad, accion, a[columna])
        return dict(c.execute(f"SELECT {columnas(columna)} FROM {tabla} WHERE id=?", (adjunto_id,)).fetchone())


def para_bajar(*, tabla: str, columna: str, carpeta_base: str, adjunto_id: int, que: str) -> dict:
    """{ruta, nombre, tipo, es_imagen} para main._archivo. carpeta_base: "polizas", "documentos"."""
    with db.transaccion() as c:
        a = _fila(c, f"SELECT * FROM {tabla} WHERE id=?", (adjunto_id,), que)
    return {"ruta": ruta(f"{carpeta_base}/{a[columna]}", a["archivo"]), "nombre": a["nombre"], "tipo": a["tipo"],
            "es_imagen": bool(a["es_imagen"])}
