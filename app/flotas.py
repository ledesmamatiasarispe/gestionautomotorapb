"""Flotas: un grupo de vehículos de UN SOLO cliente, que puede asegurarse con una póliza de flota.

Pertenencia con historial (flota_vehiculos desde/hasta): un vehículo está en una sola flota a la vez (índice único
sobre el renglón abierto). Solo entra un vehículo cuyo dueño actual es el cliente de la flota, y si la flota está
asegurada no puede quedar cubierto dos veces (polizas.exigir_puede_entrar_a_flota). Vender el vehículo lo saca de
la flota en la misma transacción (vehiculos.vender llama a _sacar_de_flota). El alta de un vehículo NUEVO desde la
flota es vehiculos.crear con flota_id: un solo caso de uso de alta.
"""
from . import polizas
from .db import transaccion
from .servicios import (ErrorDeNegocio, _actualizar, _borrar, _exigir_activo, _fecha, _fila, _historial, _hoy, _id,
                        _insertar, _registrar, _texto)


def _flota(c, flota_id: int) -> dict:
    return dict(_fila(c, "SELECT f.*, cl.apellido_nombre AS cliente FROM flotas f JOIN clientes cl ON cl.id = f.cliente_id "
                         "WHERE f.id=?", (flota_id,), "esa flota"))


def _nombre_libre(c, cliente_id: int, nombre: str, excepto: int | None = None) -> None:
    if c.execute("SELECT 1 FROM flotas WHERE cliente_id=? AND nombre=? AND id IS NOT ?", (cliente_id, nombre, excepto)).fetchone():
        raise ErrorDeNegocio(f"El cliente ya tiene una flota llamada '{nombre}'.")


def listar(*, cliente_id: int | None = None, incluir_baja: bool = False) -> list[dict]:
    where = ["1=1"] + ([] if incluir_baja else ["f.activa=1"]) + (["f.cliente_id=?"] if cliente_id else [])
    with transaccion() as c:
        return [dict(r) for r in c.execute(
            "SELECT f.*, cl.apellido_nombre AS cliente, (SELECT count(*) FROM flota_vehiculos fv WHERE fv.flota_id = f.id "
            "AND fv.hasta IS NULL) AS vehiculos FROM flotas f JOIN clientes cl ON cl.id = f.cliente_id WHERE "
            + " AND ".join(where) + " ORDER BY f.activa DESC, cl.apellido_nombre, f.nombre", (cliente_id,) if cliente_id else ())]


def crear(usuario: dict, *, nombre, cliente_id, notas="") -> dict:
    nombre = _texto(nombre, "el nombre de la flota")
    cliente_id = _id(cliente_id, "el cliente")
    with transaccion() as c:
        cl = _fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente")
        _exigir_activo(cl, f"El cliente {cl['apellido_nombre']}")
        _nombre_libre(c, cliente_id, nombre)
        nuevo = _insertar(c, usuario, "flotas", {"nombre": nombre, "cliente_id": cliente_id,
                                                 "notas": _texto(notas, "", False)}, "flota")
        return _flota(c, nuevo)


def actualizar(usuario: dict, flota_id: int, *, nombre, notas="", cliente_id=None) -> dict:
    """Con otro cliente_id la flota cambia de cliente con sus vehículos y pólizas (_cambiar_cliente); vacío = el que tiene."""
    nombre = _texto(nombre, "el nombre de la flota")
    cliente_id = _id(cliente_id, "el cliente", obligatorio=False)
    with transaccion() as c:
        f = _flota(c, flota_id)
        _nombre_libre(c, cliente_id or f["cliente_id"], nombre, flota_id)
        if cliente_id not in (None, f["cliente_id"]):
            _cambiar_cliente(c, usuario, f, cliente_id)
        _actualizar(c, usuario, "flotas", flota_id, {"nombre": nombre, "notas": _texto(notas, "", False)}, "flota")
        return _flota(c, flota_id)


def _cambiar_cliente(c, usuario: dict, flota: dict, cliente_id: int) -> None:
    """Corrige una flota cargada a otro cliente. NO es una venta: el titular actual de cada vehículo que está hoy en la
    flota se corrige en su renglón (misma fecha desde). Pasan también las pólizas de la flota y las directas de esos
    vehículos que estaban a nombre del cliente anterior. Los que ya salieron de la flota no se tocan."""
    cl = _fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente")
    _exigir_activo(cl, f"El cliente {cl['apellido_nombre']}")
    viejo = flota["cliente_id"]
    antes = {"cliente_id": viejo, "cliente": flota["cliente"]}
    despues = {"cliente_id": cliente_id, "cliente": cl["apellido_nombre"]}
    miembros = "SELECT vehiculo_id FROM flota_vehiculos WHERE flota_id=? AND hasta IS NULL"
    titulares = c.execute("SELECT t.id, t.vehiculo_id, v.dominio FROM vehiculo_titulares t JOIN vehiculos v ON v.id = t.vehiculo_id "
                          f"WHERE t.hasta IS NULL AND t.vehiculo_id IN ({miembros}) ORDER BY v.dominio", (flota["id"],)).fetchall()
    pols = c.execute(f"SELECT id FROM polizas WHERE flota_id=? OR (cliente_id=? AND vehiculo_id IN ({miembros}))",
                     (flota["id"], viejo, flota["id"])).fetchall()
    _actualizar(c, usuario, "flotas", flota["id"], {"cliente_id": cliente_id}, None)
    for t in titulares:
        _actualizar(c, usuario, "vehiculo_titulares", t["id"], {"cliente_id": cliente_id}, None)
        _registrar(c, usuario, "vehiculo", t["vehiculo_id"], "cambio_cliente", antes, {**despues, "flota": flota["nombre"]})
    for p in pols:
        _actualizar(c, usuario, "polizas", p["id"], {"cliente_id": cliente_id}, None)
        _registrar(c, usuario, "poliza", p["id"], "cambio_cliente", antes, despues)
    _registrar(c, usuario, "flota", flota["id"], "cambio_cliente", antes, despues)
    movido = {"flota": flota["nombre"], "vehiculos": ", ".join(t["dominio"] for t in titulares), "polizas": len(pols)}
    _registrar(c, usuario, "cliente", viejo, "flota_pasada", None, {**movido, "a": cl["apellido_nombre"]})
    _registrar(c, usuario, "cliente", cliente_id, "flota_recibida", None, {**movido, "de": flota["cliente"]})


def cambiar_alta(usuario: dict, flota_id: int, *, activa: bool) -> dict:
    """Dar de baja solo la saca de las listas: sus vehículos y pólizas siguen como estaban."""
    with transaccion() as c:
        _flota(c, flota_id)
        _actualizar(c, usuario, "flotas", flota_id, {"activa": int(activa)}, "flota", "reactivacion" if activa else "baja")
        return _flota(c, flota_id)


def eliminar(usuario: dict, flota_id: int) -> None:
    with transaccion() as c:
        f = _flota(c, flota_id)
        if c.execute("SELECT 1 FROM flota_vehiculos WHERE flota_id=?", (flota_id,)).fetchone():
            raise ErrorDeNegocio(f"La flota '{f['nombre']}' tuvo vehículos: no se elimina, se da de baja.")
        if c.execute("SELECT 1 FROM polizas WHERE flota_id=?", (flota_id,)).fetchone():
            raise ErrorDeNegocio(f"La flota '{f['nombre']}' tiene pólizas: no se elimina, se da de baja.")
        _borrar(c, usuario, "flotas", flota_id, "flota")


# ── pertenencia ─────────────────────────────────────────────────────────────

def _entrar_a_flota(c, usuario: dict, flota: dict, vehiculo_id: int, desde: str, cobertura: str = "") -> None:
    """Las reglas para sumar un vehículo a una flota, dentro de la transacción de quien llama."""
    _exigir_activo(flota, f"La flota '{flota['nombre']}'", "activa")
    v = _fila(c, "SELECT * FROM vehiculos WHERE id=?", (vehiculo_id,), "ese vehículo")
    _exigir_activo(v, f"El vehículo {v['dominio']}")
    t = c.execute("SELECT * FROM vehiculo_titulares WHERE vehiculo_id=? AND hasta IS NULL", (vehiculo_id,)).fetchone()
    if not t or t["cliente_id"] != flota["cliente_id"]:
        raise ErrorDeNegocio(f"{v['dominio']} no es de {flota['cliente']}: a una flota solo entran vehículos de su dueño.")
    if desde < t["desde"]:
        raise ErrorDeNegocio(f"{v['dominio']} es de {flota['cliente']} desde el {polizas._dmy(t['desde'])}: "
                             "no puede entrar a la flota antes.")
    actual = c.execute("SELECT f.nombre FROM flota_vehiculos fv JOIN flotas f ON f.id = fv.flota_id "
                       "WHERE fv.vehiculo_id=? AND fv.hasta IS NULL", (vehiculo_id,)).fetchone()
    if actual:
        raise ErrorDeNegocio(f"{v['dominio']} ya está en la flota '{actual['nombre']}': un vehículo está en una sola flota a la vez.")
    salida = c.execute("SELECT max(hasta) AS h FROM flota_vehiculos WHERE vehiculo_id=?", (vehiculo_id,)).fetchone()["h"]
    if salida and desde < salida:
        raise ErrorDeNegocio(f"{v['dominio']} estuvo en una flota hasta el {polizas._dmy(salida)}: no puede entrar antes.")
    polizas.exigir_puede_entrar_a_flota(c, vehiculo_id, flota["id"], desde)
    _insertar(c, usuario, "flota_vehiculos", {"flota_id": flota["id"], "vehiculo_id": vehiculo_id, "desde": desde,
                                              "cobertura": _texto(cobertura, "", False)},
              "flota", "vehiculo_agregado", flota["id"])
    _registrar_en_vehiculo(c, usuario, vehiculo_id, "entra_a_flota", flota)


def _registrar_en_vehiculo(c, usuario: dict, vehiculo_id: int, accion: str, flota: dict) -> None:
    _registrar(c, usuario, "vehiculo", vehiculo_id, accion, None, {"flota_id": flota["id"], "flota": flota["nombre"]})


def _sacar_de_flota(c, usuario: dict, vehiculo_id: int, fecha: str) -> dict | None:
    """Cierra la pertenencia abierta del vehículo (si tiene). Devuelve la flota de la que salió."""
    fv = c.execute("SELECT * FROM flota_vehiculos WHERE vehiculo_id=? AND hasta IS NULL", (vehiculo_id,)).fetchone()
    if not fv:
        return None
    if fecha < fv["desde"]:
        raise ErrorDeNegocio(f"El vehículo está en la flota desde el {polizas._dmy(fv['desde'])}: no puede salir antes.")
    flota = _flota(c, fv["flota_id"])
    _actualizar(c, usuario, "flota_vehiculos", fv["id"], {"hasta": fecha}, "flota", "vehiculo_quitado", fv["flota_id"])
    _registrar_en_vehiculo(c, usuario, vehiculo_id, "sale_de_flota", flota)
    return flota


def agregar_vehiculo(usuario: dict, flota_id: int, *, vehiculo_id, desde=None, cobertura="") -> dict:
    """Vincula un vehículo existente cuyo dueño actual es el cliente de la flota."""
    vehiculo_id = _id(vehiculo_id, "el vehículo")
    desde = _fecha(desde, "la fecha", obligatorio=False) or _hoy()
    with transaccion() as c:
        _entrar_a_flota(c, usuario, _flota(c, flota_id), vehiculo_id, desde, cobertura)
        return _ficha(c, flota_id)


def cambiar_cobertura(usuario: dict, flota_id: int, vehiculo_id: int, *, cobertura="") -> dict:
    """La cobertura propia de un vehículo DENTRO de la flota (riesgo total, terceros completo…): cada unidad puede tener
    la suya. Vacía = la de la póliza de la flota. Se guarda en su pertenencia actual y queda en el historial de la flota."""
    cobertura = _texto(cobertura, "", False)
    with transaccion() as c:
        f = _flota(c, flota_id)
        fv = c.execute("SELECT id FROM flota_vehiculos WHERE vehiculo_id=? AND flota_id=? AND hasta IS NULL",
                       (vehiculo_id, flota_id)).fetchone()
        if not fv:
            raise ErrorDeNegocio(f"Ese vehículo no está en la flota '{f['nombre']}'.")
        _actualizar(c, usuario, "flota_vehiculos", fv["id"], {"cobertura": cobertura}, "flota", "cobertura_vehiculo", flota_id)
        return _ficha(c, flota_id)


def quitar_vehiculo(usuario: dict, flota_id: int, vehiculo_id: int, *, fecha=None) -> dict:
    fecha = _fecha(fecha, "la fecha", obligatorio=False) or _hoy()
    with transaccion() as c:
        f = _flota(c, flota_id)
        fv = c.execute("SELECT 1 FROM flota_vehiculos WHERE vehiculo_id=? AND flota_id=? AND hasta IS NULL",
                       (vehiculo_id, flota_id)).fetchone()
        if not fv:
            raise ErrorDeNegocio(f"Ese vehículo no está en la flota '{f['nombre']}'.")
        _sacar_de_flota(c, usuario, vehiculo_id, fecha)
        return _ficha(c, flota_id)


def _ficha(c, flota_id: int) -> dict:
    f = _flota(c, flota_id)
    hoy = _hoy()
    miembros = [dict(r) | {"pertenece": r["hasta"] is None} for r in c.execute(
        "SELECT fv.id, fv.vehiculo_id, v.dominio, v.marca, v.modelo, v.tipo, v.anio, fv.desde, fv.hasta, fv.cobertura "
        "FROM flota_vehiculos fv JOIN vehiculos v ON v.id = fv.vehiculo_id WHERE fv.flota_id=? "
        "ORDER BY (fv.hasta IS NULL) DESC, v.dominio, fv.desde", (flota_id,))]
    pols = polizas._listar(c, "p.flota_id = ?", (flota_id,))
    vigente = next((p for p in pols if not p["anulada"] and p["vigencia_desde"] <= hoy < p["vigencia_hasta"]), None)
    return {**f, "vehiculos": miembros, "polizas": pols,
            "asegurada_por": {"poliza_id": vigente["id"], "numero": vigente["numero"], "compania_id": vigente["compania_id"],
                              "compania": vigente["compania"], "hasta": vigente["vigencia_hasta"],
                              "cobertura": vigente["cobertura"]} if vigente else None,
            "historial": _historial(c, "flota", flota_id)}


def ficha(flota_id: int) -> dict:
    """Todos los vehículos que alguna vez estuvieron; los que ya no pertenecen vienen con pertenece=false
    (la pantalla los oculta por defecto, con "Ver ocultos")."""
    with transaccion() as c:
        return _ficha(c, flota_id)
