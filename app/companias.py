"""Compañías aseguradoras: entidad propia, ilimitadas (La Segunda y ATM son solo la semilla de db.py).

Manejarlas es de administrador (lo controla la ruta con auth.solo_admin); verlas, de cualquiera.
Dar de baja la saca de la lista para pólizas nuevas; sus pólizas siguen como estaban.
Eliminar solo una cargada por error, sin pólizas.
"""
from . import polizas
from .db import transaccion
from .servicios import (ErrorDeNegocio, _actualizar, _borrar, _documento, _fila, _historial, _hoy, _insertar, _mail,
                        _texto)

CAMPOS = ("nombre", "cuit", "codigo_productor", "telefono_siniestros", "mail", "telefono", "web", "notas")


def _datos(c, datos: dict, excepto: int | None = None) -> dict:
    d = {k: _texto(datos.get(k), k, obligatorio=False) for k in CAMPOS}
    d["nombre"] = _texto(datos.get("nombre"), "el nombre de la compañía")
    d["cuit"] = _documento(datos.get("cuit"), "el CUIT", largos=(11,))
    d["mail"] = _mail(datos.get("mail"))
    if c.execute("SELECT 1 FROM companias WHERE nombre=? AND id IS NOT ?", (d["nombre"], excepto)).fetchone():
        raise ErrorDeNegocio(f"Ya existe la compañía '{d['nombre']}'.")
    return d


def _compania(c, compania_id: int) -> dict:
    return dict(_fila(c, "SELECT * FROM companias WHERE id=?", (compania_id,), "esa compañía"))


def listar(incluir_baja: bool = False) -> list[dict]:
    with transaccion() as c:
        return [dict(r) for r in c.execute(
            "SELECT co.*, (SELECT count(*) FROM polizas p WHERE p.compania_id = co.id) AS polizas FROM companias co "
            + ("" if incluir_baja else "WHERE co.activa=1 ") + "ORDER BY co.activa DESC, co.nombre")]


def crear(usuario: dict, **datos) -> dict:
    with transaccion() as c:
        nuevo = _insertar(c, usuario, "companias", _datos(c, datos), "compania")
        return _compania(c, nuevo)


def actualizar(usuario: dict, compania_id: int, **datos) -> dict:
    with transaccion() as c:
        _compania(c, compania_id)
        _actualizar(c, usuario, "companias", compania_id, _datos(c, datos, compania_id), "compania")
        return _compania(c, compania_id)


def cambiar_alta(usuario: dict, compania_id: int, *, activa: bool) -> dict:
    with transaccion() as c:
        _compania(c, compania_id)
        _actualizar(c, usuario, "companias", compania_id, {"activa": int(activa)}, "compania",
                    "reactivacion" if activa else "baja")
        return _compania(c, compania_id)


def eliminar(usuario: dict, compania_id: int) -> None:
    with transaccion() as c:
        co = _compania(c, compania_id)
        if c.execute("SELECT 1 FROM polizas WHERE compania_id=?", (compania_id,)).fetchone():
            raise ErrorDeNegocio(f"'{co['nombre']}' tiene pólizas: no se elimina, se da de baja.")
        _borrar(c, usuario, "companias", compania_id, "compania")


def ficha(compania_id: int) -> dict:
    """La compañía, sus pólizas y los dominios que asegura hoy (directo o vía flota)."""
    with transaccion() as c:
        co = _compania(c, compania_id)
        hoy = _hoy()
        asegurados = [cob for cob in polizas._coberturas(c, fecha=hoy) if cob["compania_id"] == compania_id]
        return {**co,
                "polizas": polizas._listar(c, "p.compania_id = ?", (compania_id,)),
                "dominios_asegurados": sorted(({"vehiculo_id": a["vehiculo_id"], "dominio": a["dominio"],
                                                "poliza_id": a["poliza_id"], "numero": a["numero"],
                                                "flota": a["flota"], "hasta": a["hasta"]} for a in asegurados),
                                              key=lambda a: a["dominio"]),
                "historial": _historial(c, "compania", compania_id)}
