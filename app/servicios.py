"""Lo común a todos los casos de uso: errores, validadores de campo y la escritura auditada.

Los casos de uso viven por área, cada uno en su módulo (clientes.py, companias.py, vehiculos.py, flotas.py,
polizas.py, usuarios.py); cada función pública es una transacción completa. Las rutas de main.py solo parsean y
llaman a esos módulos; ninguna valida ni escribe SQL por su cuenta.

ESCRITURA AUDITADA: toda alta/edición/eliminación de una tabla de negocio pasa por _insertar, _actualizar o _borrar.
Esos tres llenan creado_por/creado_en/modificado_por/modificado_en y dejan el renglón del historial (append-only)
en la MISMA transacción: si el cambio se deshace, su rastro también. Ningún caso de uso toca esas columnas a mano.
"""
import json
import math
import re
import sqlite3
from datetime import date, datetime

from .db import transaccion


# Quién figura en el historial y en los envíos cuando el cambio lo hace la app sola (programador del mail, migraciones).
SISTEMA = {"legajo": None, "nombre": "Sistema"}


class ErrorDeNegocio(Exception):
    """Lo que el usuario cargó no se puede aceptar; el mensaje se le muestra tal cual."""


class NoEncontrado(Exception):
    pass


# ── validaciones de campo ───────────────────────────────────────────────────

def _texto(valor, campo: str, obligatorio: bool = True) -> str:
    t = str(valor or "").strip()
    if obligatorio and not t:
        raise ErrorDeNegocio(f"Falta {campo}.")
    return t


def _fecha(valor, campo: str, obligatorio: bool = True) -> str | None:
    if valor in (None, ""):
        if obligatorio:
            raise ErrorDeNegocio(f"Falta {campo}.")
        return None
    try:
        return date.fromisoformat(str(valor)[:10]).isoformat()
    except ValueError:
        raise ErrorDeNegocio(f"{campo.capitalize()}: '{valor}' no es una fecha.")


def _numero(valor, campo: str, entero: bool = False, minimo: float = 0, maximo: float = 1e9):
    if valor in (None, ""):
        return None
    try:
        n = float(str(valor).replace(",", "."))
    except ValueError:
        n = None
    if n is None or not math.isfinite(n):   # float() acepta "nan" e "inf": tampoco son números cargables
        raise ErrorDeNegocio(f"{campo.capitalize()}: '{valor}' no es un número.")
    if not minimo <= n <= maximo:
        raise ErrorDeNegocio(f"{campo.capitalize()} tiene que estar entre {minimo:g} y {maximo:g}.")
    if entero:
        if n != int(n):
            raise ErrorDeNegocio(f"{campo.capitalize()} tiene que ser un número entero.")
        return int(n)
    return round(n, 2)


def _id(valor, campo: str, obligatorio: bool = True) -> int | None:
    """Un id que llega del formulario (texto o número): entero positivo."""
    n = _numero(valor, campo, entero=True, minimo=1, maximo=2**62)
    if n is None and obligatorio:
        raise ErrorDeNegocio(f"Falta {campo}.")
    return n


def _opcion(valor, opciones: list[str], campo: str) -> str:
    if valor not in opciones:
        raise ErrorDeNegocio(f"{campo.capitalize()}: elegir una de {', '.join(opciones)}.")
    return valor


_MAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _mail(valor, campo: str = "el mail", obligatorio: bool = False) -> str:
    m = _texto(valor, campo, obligatorio).lower()
    if m and not _MAIL.match(m):
        raise ErrorDeNegocio(f"{campo.capitalize()}: '{m}' no es una dirección de mail válida.")
    return m


def _documento(valor, campo: str = "el DNI/CUIT", largos: tuple[int, ...] = (7, 8, 11)) -> str:
    """DNI (7 u 8 dígitos) o CUIT (11), opcional. Se guarda solo con dígitos: '20-12345678-3' -> '20123456783'."""
    t = _texto(valor, campo, obligatorio=False)
    d = re.sub(r"[\s.\-/]", "", t)
    if d and (not d.isdigit() or len(d) not in largos):
        raise ErrorDeNegocio(f"{campo.capitalize()}: '{t}' no es válido (tiene que tener "
                             f"{' u '.join(str(n) for n in largos)} dígitos).")
    return d


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hoy() -> str:
    return date.today().isoformat()


def _fila(c: sqlite3.Connection, sql: str, params: tuple, que: str) -> sqlite3.Row:
    r = c.execute(sql, params).fetchone()
    if not r:
        raise NoEncontrado(f"No existe {que}.")
    return r


def _exigir_activo(fila, que: str, campo: str = "activo") -> None:
    """Lo dado de baja no se elige para algo nuevo (como los obsoletos de UltraMantenimiento)."""
    if not fila[campo]:
        raise ErrorDeNegocio(f"{que} está de baja: para usarlo en algo nuevo, primero hay que reactivarlo.")


# ── historial y escritura auditada ──────────────────────────────────────────

_AUDITORIA = ("creado_por", "creado_en", "modificado_por", "modificado_en")


def _json(d) -> str | None:
    return None if d is None else json.dumps(d, ensure_ascii=False, default=str)


def _sin_auditoria(fila) -> dict:
    return {k: fila[k] for k in fila.keys() if k not in _AUDITORIA}


def _registrar(c, usuario: dict, entidad: str, entidad_id: int, accion: str, antes=None, despues=None) -> None:
    """Un renglón del historial. Usarlo directo solo para eventos que no son una fila (una venta, un pago...);
    para altas/ediciones/eliminaciones ya lo hacen _insertar/_actualizar/_borrar."""
    c.execute("INSERT INTO historial (cuando, legajo, usuario, entidad, entidad_id, accion, antes, despues) "
              "VALUES (?,?,?,?,?,?,?,?)",
              (_ahora(), usuario.get("legajo"), usuario["nombre"], entidad, entidad_id, accion, _json(antes), _json(despues)))


def _insertar(c, usuario: dict, tabla: str, datos: dict, entidad: str | None, accion: str = "alta",
              entidad_id: int | None = None) -> int:
    """INSERT con auditoría. Si hay `entidad`, deja en el historial (entidad, entidad_id o el id nuevo, accion)
    con los datos cargados. `tabla` y las claves de `datos` las escribe el código, nunca el usuario."""
    ahora = _ahora()
    fila = {**datos, "creado_por": usuario["nombre"], "creado_en": ahora,
            "modificado_por": usuario["nombre"], "modificado_en": ahora}
    nuevo = c.execute(f"INSERT INTO {tabla} ({', '.join(fila)}) VALUES ({', '.join('?' * len(fila))})",
                      tuple(fila.values())).lastrowid
    if entidad:
        _registrar(c, usuario, entidad, entidad_id or nuevo, accion, None, {"id": nuevo, **datos})
    return nuevo


def _actualizar(c, usuario: dict, tabla: str, fila_id: int, cambios: dict, entidad: str | None,
                accion: str = "edicion", entidad_id: int | None = None) -> dict:
    """UPDATE con auditoría, solo de lo que de verdad cambió. Devuelve {campo: (antes, después)};
    vacío si no cambió nada (y entonces no escribe ni deja historial)."""
    actual = c.execute(f"SELECT * FROM {tabla} WHERE id=?", (fila_id,)).fetchone()
    if not actual:
        raise NoEncontrado(f"No existe ese registro ({tabla} {fila_id}).")
    distintos = {k: (actual[k], v) for k, v in cambios.items() if actual[k] != v}
    if not distintos:
        return {}
    sets = {**{k: v for k, (_, v) in distintos.items()}, "modificado_por": usuario["nombre"], "modificado_en": _ahora()}
    c.execute(f"UPDATE {tabla} SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?", (*sets.values(), fila_id))
    if entidad:
        _registrar(c, usuario, entidad, entidad_id or fila_id, accion,
                   {k: a for k, (a, _) in distintos.items()}, {k: d for k, (_, d) in distintos.items()})
    return distintos


def _borrar(c, usuario: dict, tabla: str, fila_id: int, entidad: str | None, accion: str = "eliminacion",
            entidad_id: int | None = None) -> None:
    """DELETE que deja en el historial la fila entera tal como era."""
    actual = c.execute(f"SELECT * FROM {tabla} WHERE id=?", (fila_id,)).fetchone()
    if not actual:
        return
    c.execute(f"DELETE FROM {tabla} WHERE id=?", (fila_id,))
    if entidad:
        _registrar(c, usuario, entidad, entidad_id or fila_id, accion, _sin_auditoria(actual), None)


def _historial(c, entidad: str, entidad_id: int) -> list[dict]:
    filas = c.execute("SELECT * FROM historial WHERE entidad=? AND entidad_id=? ORDER BY id DESC", (entidad, entidad_id))
    return [{**dict(r), "antes": json.loads(r["antes"]) if r["antes"] else None,
             "despues": json.loads(r["despues"]) if r["despues"] else None} for r in filas]


ENTIDADES = ("cliente", "vehiculo", "flota", "poliza", "compania", "documento", "documento_tipo", "opciones")


def historial(entidad: str, entidad_id: int) -> list[dict]:
    _opcion(entidad, list(ENTIDADES), "la entidad")
    with transaccion() as c:
        return _historial(c, entidad, entidad_id)
