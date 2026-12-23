"""Clientes (asegurados): alta, edición, baja/reactivación, eliminación y la ficha con todo lo suyo.

Dar de baja solo lo saca de los listados y de las listas para elegir (dueño de un vehículo nuevo, comprador,
asegurado de una póliza nueva); lo que ya tiene sigue igual. Eliminar solo uno cargado por error, sin nada vinculado
(vehículos, actuales o pasados, flotas o pólizas). El DNI/CUIT es opcional (el Excel no lo trae) pero no se repite.
"""
from . import documentacion, polizas, vehiculos
from .db import transaccion
from .servicios import (ErrorDeNegocio, _actualizar, _borrar, _documento, _fila, _historial, _insertar, _mail, _texto)

CAMPOS = ("apellido_nombre", "documento", "mail", "telefono", "domicilio", "notas")


def _datos(c, datos: dict, excepto: int | None = None) -> dict:
    d = {"apellido_nombre": _texto(datos.get("apellido_nombre"), "el apellido y nombre"),
         "documento": _documento(datos.get("documento")),
         "mail": _mail(datos.get("mail")),
         **{k: _texto(datos.get(k), k, obligatorio=False) for k in ("telefono", "domicilio", "notas")}}
    if d["documento"]:
        otro = c.execute("SELECT apellido_nombre FROM clientes WHERE documento=? AND id IS NOT ?",
                         (d["documento"], excepto)).fetchone()
        if otro:
            raise ErrorDeNegocio(f"El DNI/CUIT {d['documento']} ya es de {otro['apellido_nombre']}.")
    return d


def _cliente(c, cliente_id: int) -> dict:
    return dict(_fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente"))


def listar(*, q: str = "", incluir_baja: bool = False) -> list[dict]:
    where, params = ["1=1"], []
    if not incluir_baja:
        where.append("cl.activo = 1")
    if q and q.strip():
        # también por dominio de sus vehículos ACTUALES (titular abierto), limpiado como lo guarda el alta
        where.append("(cl.apellido_nombre LIKE ? OR cl.documento LIKE ? OR cl.mail LIKE ? OR EXISTS ("
                     "SELECT 1 FROM vehiculo_titulares t JOIN vehiculos v ON v.id = t.vehiculo_id "
                     "WHERE t.cliente_id = cl.id AND t.hasta IS NULL AND REPLACE(v.dominio, '-', '') LIKE ?))")
        limpio = vehiculos.limpiar_dominio(q)   # "-" queda vacío: LIKE NULL no encuentra nada (y no todos)
        params += [f"%{q.strip()}%"] * 3 + [f"%{limpio}%" if limpio else None]
    with transaccion() as c:
        return [dict(r) for r in c.execute(
            "SELECT cl.*, (SELECT count(*) FROM vehiculo_titulares t WHERE t.cliente_id = cl.id AND t.hasta IS NULL) "
            "AS vehiculos FROM clientes cl WHERE " + " AND ".join(where)
            + " ORDER BY cl.activo DESC, cl.apellido_nombre", tuple(params))]


def crear(usuario: dict, **datos) -> dict:
    with transaccion() as c:
        return _cliente(c, _insertar(c, usuario, "clientes", _datos(c, datos), "cliente"))


def actualizar(usuario: dict, cliente_id: int, **datos) -> dict:
    with transaccion() as c:
        _cliente(c, cliente_id)
        _actualizar(c, usuario, "clientes", cliente_id, _datos(c, datos, cliente_id), "cliente")
        return _cliente(c, cliente_id)


def cambiar_alta(usuario: dict, cliente_id: int, *, activo: bool) -> dict:
    with transaccion() as c:
        _cliente(c, cliente_id)
        _actualizar(c, usuario, "clientes", cliente_id, {"activo": int(activo)}, "cliente",
                    "reactivacion" if activo else "baja")
        return _cliente(c, cliente_id)


def eliminar(usuario: dict, cliente_id: int) -> None:
    with transaccion() as c:
        cl = _cliente(c, cliente_id)
        usos = [que for que, sql in (("vehículos", "SELECT 1 FROM vehiculo_titulares WHERE cliente_id=?"),
                                     ("flotas", "SELECT 1 FROM flotas WHERE cliente_id=?"),
                                     ("pólizas", "SELECT 1 FROM polizas WHERE cliente_id=?"),
                                     ("pólizas que lo aseguran", "SELECT 1 FROM poliza_asegurados WHERE cliente_id=?"),
                                     ("documentación", "SELECT 1 FROM documentos WHERE cliente_id=?"))
                if c.execute(sql, (cliente_id,)).fetchone()]
        if usos:
            raise ErrorDeNegocio(f"{cl['apellido_nombre']} tiene {', '.join(usos)}: no se elimina, se da de baja.")
        _borrar(c, usuario, "clientes", cliente_id, "cliente")


def ficha(cliente_id: int) -> dict:
    """El cliente, sus vehículos (actuales con su "asegurado por", y los que tuvo), sus flotas y sus pólizas."""
    with transaccion() as c:
        cl = _cliente(c, cliente_id)
        vigentes = polizas.coberturas_vigentes(c)
        tenencias = [dict(r) for r in c.execute(
            "SELECT t.vehiculo_id, v.dominio, v.marca, v.modelo, v.tipo, v.anio, v.activo, t.desde, t.hasta "
            "FROM vehiculo_titulares t JOIN vehiculos v ON v.id = t.vehiculo_id WHERE t.cliente_id=? "
            "ORDER BY v.dominio, t.desde DESC", (cliente_id,))]
        actuales = []
        for t in (t for t in tenencias if t["hasta"] is None):
            cob = vigentes.get(t["vehiculo_id"])
            actuales.append({**t, "asegurado_por": polizas.asegurado_por(cob), "sin_seguro_vigente": cob is None})
        return {**cl,
                "vehiculos": actuales,
                "vehiculos_anteriores": [t for t in tenencias if t["hasta"] is not None],
                "flotas": [dict(r) for r in c.execute(
                    "SELECT f.*, (SELECT count(*) FROM flota_vehiculos fv WHERE fv.flota_id = f.id AND fv.hasta IS NULL) "
                    "AS vehiculos FROM flotas f WHERE f.cliente_id=? ORDER BY f.activa DESC, f.nombre", (cliente_id,))],
                "polizas": polizas._listar(c, "p.cliente_id = ?", (cliente_id,)),
                "documentos": documentacion.actuales(c, cliente_id=cliente_id),
                "historial": _historial(c, "cliente", cliente_id)}
