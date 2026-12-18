"""Vehículos ("dominios"): alta, edición, venta (cambio de titular), fotos y la ficha con su "asegurado por".

DOMINIO único y normalizado (mayúsculas, sin espacios, guiones ni puntos), en uno de los formatos argentinos:
AAA123 (auto viejo), AA123BB (auto Mercosur), 123ABC (moto vieja), A123BCD (moto Mercosur). "FLOTA" no es un
dominio: las flotas son entidad aparte (flotas.py).

TITULARES con historial (vehiculo_titulares desde/hasta): el dueño actual es el renglón abierto. Vender cierra ese
renglón y abre el del comprador en una sola transacción, y saca el vehículo de su flota (la flota es del vendedor).

FOTOS (del vehículo, lo siguen aunque cambie de dueño): 4 posiciones fijas con una vigente cada una; subir otra
archiva la anterior y se conservan hasta 5 archivadas por posición: al archivar la sexta se elimina la más vieja,
renglón y archivo, en la misma transacción (excepción a "nunca se borra" que decidió el usuario). Las extras no
tienen límite y se dan de baja (activa = 0), no se borran.
"""
import re

from . import adjuntos, documentacion, flotas, polizas
from .db import transaccion
from .servicios import (ErrorDeNegocio, NoEncontrado, _actualizar, _borrar, _exigir_activo, _fecha, _fila,
                        _historial, _hoy, _id, _insertar, _numero, _opcion, _registrar, _texto)

_FORMATOS = {
    "auto (AAA123)": re.compile(r"[A-Z]{3}\d{3}"),
    "auto Mercosur (AA123BB)": re.compile(r"[A-Z]{2}\d{3}[A-Z]{2}"),
    "moto (123ABC)": re.compile(r"\d{3}[A-Z]{3}"),
    "moto Mercosur (A123BCD)": re.compile(r"[A-Z]\d{3}[A-Z]{3}"),
}
POSICIONES_FIJAS = ("frente", "lateral_izq", "lateral_der", "trasera")
POSICIONES = POSICIONES_FIJAS + ("extra",)
MAX_ARCHIVADAS = 5
CAMPOS = ("dominio", "marca", "modelo", "tipo", "categoria", "anio", "uso", "notas", "vinculado_a")
PREFIJO_REMOLQUE = "101-"   # remolque sin dominio propio: el dominio del que lo lleva con 101- adelante (y (1), (2)...)

# CATEGORÍA según la Ley de Tránsito 24.449 (decreto 779/95, art. 28): L motos, M pasajeros, N carga, O remolques.
# La G de todoterreno se agrega al final (M1G, N1G...) y solo vale para M y N. '' = sin cargar (vehículos viejos).
CATEGORIAS = {
    "L1": "Ciclomotor de 2 ruedas (hasta 50 cm³ y 50 km/h)",
    "L2": "Ciclomotor de 3 ruedas (hasta 50 cm³ y 50 km/h)",
    "L3": "Motocicleta (2 ruedas, más de 50 cm³ o 50 km/h)",
    "L4": "Motocicleta con sidecar",
    "L5": "Triciclo motorizado",
    "M1": "Pasajeros, hasta 8 asientos más el conductor (auto)",
    "M2": "Pasajeros, más de 8 asientos, hasta 5 t",
    "M3": "Pasajeros, más de 8 asientos, más de 5 t",
    "N1": "Carga, hasta 3,5 t",
    "N2": "Carga, más de 3,5 t hasta 12 t",
    "N3": "Carga, más de 12 t",
    "O1": "Remolque o acoplado, hasta 0,75 t",
    "O2": "Remolque o acoplado, más de 0,75 t hasta 3,5 t",
    "O3": "Remolque o acoplado, más de 3,5 t hasta 10 t",
    "O4": "Remolque o acoplado, más de 10 t",
}


def normalizar_categoria(categoria, todoterreno=False) -> str:
    """'N1' + todoterreno -> 'N1G'. También acepta la categoría ya con la G ('N1G'). Vacía = sin categoría."""
    cat = str(categoria or "").strip().upper()
    if cat.endswith("G") and len(cat) == 3:
        cat, todoterreno = cat[:2], True
    if not cat:
        if todoterreno:
            raise ErrorDeNegocio("Para marcarlo todoterreno primero elegí la categoría.")
        return ""
    if cat not in CATEGORIAS:
        raise ErrorDeNegocio(f"Categoría: elegir una de {', '.join(CATEGORIAS)}.")
    if todoterreno in (True, 1, "1", "true", "on", "si", "sí"):
        if cat[0] not in "MN":
            raise ErrorDeNegocio("Solo los vehículos de categoría M o N pueden ser todoterreno (G).")
        return cat + "G"
    return cat


def es_remolque(categoria: str) -> bool:
    return str(categoria or "").startswith("O")


def limpiar_dominio(valor) -> str:
    """La parte de normalizar_dominio que no valida: mayúsculas, sin espacios, guiones ni puntos. La usan las
    búsquedas (un pedazo de dominio, "abc-1", tiene que encontrar ABC123 igual que el alta lo guardó)."""
    return re.sub(r"[\s\-.]", "", str(valor or "")).upper()


def normalizar_dominio(valor) -> str:
    d = limpiar_dominio(valor)
    if not d:
        raise ErrorDeNegocio("Falta el dominio.")
    if not any(f.fullmatch(d) for f in _FORMATOS.values()):
        raise ErrorDeNegocio(f"'{d}' no es un dominio válido. Formatos: {', '.join(_FORMATOS)}.")
    return d


def _datos(c, datos: dict, excepto: int | None = None, exigir_categoria: bool = True) -> dict:
    """exigir_categoria: la pantalla siempre la pide (reemplaza al "tipo" de texto libre, que queda solo como dato
    viejo); el importador del Excel no la conoce y la deja vacía para completarla después."""
    d = {k: _texto(datos.get(k), k, obligatorio=False) for k in ("marca", "modelo", "tipo", "uso", "notas")}
    d["categoria"] = normalizar_categoria(datos.get("categoria"), datos.get("todoterreno"))
    if exigir_categoria and not d["categoria"]:
        raise ErrorDeNegocio("Falta la categoría del vehículo (Ley de Tránsito: L, M, N u O).")
    d["vinculado_a"] = _id(datos.get("vinculado_a"), "el vehículo que lo lleva", obligatorio=False)
    if d["vinculado_a"]:
        d["dominio"] = _dominio_remolque(c, d["vinculado_a"], d["categoria"], excepto)
    else:
        d["dominio"] = normalizar_dominio(datos.get("dominio"))
    d["anio"] = _numero(datos.get("anio"), "el año", entero=True, minimo=1900, maximo=2100)
    otro = c.execute("SELECT id FROM vehiculos WHERE dominio=? AND id IS NOT ?", (d["dominio"], excepto)).fetchone()
    if otro:
        raise ErrorDeNegocio(f"Ya existe el vehículo {d['dominio']}.")
    return d


def _dominio_remolque(c, tractor_id: int, categoria: str, excepto: int | None) -> str:
    """REMOLQUE SIN DOMINIO PROPIO (pedido del usuario): queda vinculado al vehículo que lo lleva y su dominio es el
    de ese vehículo con 101- adelante, SIEMPRE 101 (usuario). Si lleva varios, se distinguen con un número atrás: el
    primero 101-AB123CD, el segundo 101-AB123CD (1), el tercero 101-AB123CD (2)... (el número libre más bajo; uno que
    ya estaba vinculado a ese mismo vehículo conserva el suyo). Se guarda así, con el guion, para que se
    vea igual en todos lados; las búsquedas comparan sin guiones. Solo un remolque (categoría O) se vincula, y no a
    otro remolque."""
    if not es_remolque(categoria):
        raise ErrorDeNegocio("Solo un remolque (categoría O) puede ir vinculado a otro vehículo.")
    if tractor_id == excepto:
        raise ErrorDeNegocio("Un remolque no se puede vincular a sí mismo.")
    t = _vehiculo(c, tractor_id)
    if es_remolque(t["categoria"]) or t["vinculado_a"]:
        raise ErrorDeNegocio(f"{t['dominio']} es un remolque: elegí el vehículo que lo lleva.")
    _exigir_activo(t, f"El vehículo {t['dominio']}")
    usados = {}
    for r in c.execute("SELECT id, dominio FROM vehiculos WHERE vinculado_a=?", (tractor_id,)):
        usados[_numero_remolque(r["dominio"])] = r["id"]
    for n, rid in usados.items():
        if rid == excepto:
            return _dominio_con_numero(t["dominio"], n)
    n = 0
    while n in usados:
        n += 1
    return _dominio_con_numero(t["dominio"], n)


def _dominio_con_numero(dominio_tractor: str, n: int) -> str:
    """(AB123CD, 0) -> '101-AB123CD'; (AB123CD, 1) -> '101-AB123CD (1)'."""
    return PREFIJO_REMOLQUE + dominio_tractor + (f" ({n})" if n else "")


def _numero_remolque(dominio: str) -> int:
    """'101-AB123CD' -> 0; '101-AB123CD (2)' -> 2."""
    m = re.search(r"\((\d+)\)$", dominio)
    return int(m[1]) if m else 0


def _vehiculo(c, vehiculo_id: int) -> dict:
    return dict(_fila(c, "SELECT * FROM vehiculos WHERE id=?", (vehiculo_id,), "ese vehículo"))


def _cliente_activo(c, cliente_id: int) -> dict:
    cl = _fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente")
    _exigir_activo(cl, f"El cliente {cl['apellido_nombre']}")
    return dict(cl)


_SQL = """
SELECT v.*, t.cliente_id, cl.apellido_nombre AS cliente, t.desde AS titular_desde, f.id AS flota_id, f.nombre AS flota
  FROM vehiculos v
  LEFT JOIN vehiculo_titulares t ON t.vehiculo_id = v.id AND t.hasta IS NULL
  LEFT JOIN clientes cl ON cl.id = t.cliente_id
  LEFT JOIN flota_vehiculos fv ON fv.vehiculo_id = v.id AND fv.hasta IS NULL
  LEFT JOIN flotas f ON f.id = fv.flota_id
"""


def _listar(c, where: str, params: tuple) -> list[dict]:
    vigentes = polizas.coberturas_vigentes(c)
    filas = []
    for r in c.execute(_SQL + f" WHERE {where} ORDER BY v.activo DESC, v.dominio", params):
        cob = vigentes.get(r["id"])
        filas.append({**dict(r), "asegurado_por": polizas.asegurado_por(cob), "sin_seguro_vigente": cob is None})
    return filas


def listar(*, q: str = "", incluir_baja: bool = False, sin_seguro: bool = False, cliente_id: int | None = None) -> list[dict]:
    """sin_seguro=True: solo los activos que hoy no tiene ninguna póliza (ni directa ni de su flota)."""
    where, params = ["1=1"], []
    if not incluir_baja:
        where.append("v.activo = 1")
    if cliente_id:
        where.append("t.cliente_id = ?")
        params.append(cliente_id)
    if q and q.strip():
        where.append("(REPLACE(v.dominio, '-', '') LIKE ? OR v.marca LIKE ? OR v.modelo LIKE ? OR cl.apellido_nombre LIKE ?)")
        params += [f"%{limpiar_dominio(q)}%"] + [f"%{q.strip()}%"] * 3
    with transaccion() as c:
        filas = _listar(c, " AND ".join(where), tuple(params))
    return [v for v in filas if v["sin_seguro_vigente"] and v["activo"]] if sin_seguro else filas


def crear(usuario: dict, *, cliente_id=None, desde=None, flota_id=None, cobertura="", exigir_categoria=True, **datos) -> dict:
    """Alta con su titular inicial (desde = hoy si no se dice). Con flota_id es el alta DESDE LA FLOTA: el titular es
    el cliente de la flota y el vehículo entra a ella en la misma transacción."""
    desde = _fecha(desde, "la fecha desde la que es el dueño", obligatorio=False) or _hoy()
    flota_id = _id(flota_id, "la flota", obligatorio=False)
    cliente_id = _id(cliente_id, "el dueño", obligatorio=False)
    with transaccion() as c:
        flota = flotas._flota(c, flota_id) if flota_id else None
        if flota:
            if cliente_id not in (None, flota["cliente_id"]):
                raise ErrorDeNegocio(f"La flota '{flota['nombre']}' es de {flota['cliente']}: el vehículo tiene que ser suyo.")
            cliente_id = flota["cliente_id"]
        if cliente_id is None:
            raise ErrorDeNegocio("Falta el dueño.")
        _cliente_activo(c, cliente_id)
        nuevo = _insertar(c, usuario, "vehiculos", _datos(c, datos, exigir_categoria=exigir_categoria), "vehiculo")
        _insertar(c, usuario, "vehiculo_titulares", {"vehiculo_id": nuevo, "cliente_id": cliente_id, "desde": desde},
                  "vehiculo", "titular", nuevo)
        if flota:
            flotas._entrar_a_flota(c, usuario, flota, nuevo, desde, cobertura)
        return _ficha(c, nuevo)


def actualizar(usuario: dict, vehiculo_id: int, **datos) -> dict:
    """Corrige los datos (también el dominio, si se cargó mal). El dueño cambia con vender()."""
    with transaccion() as c:
        _vehiculo(c, vehiculo_id)
        d = _datos(c, datos, vehiculo_id)
        remolques = c.execute("SELECT id, dominio FROM vehiculos WHERE vinculado_a=?", (vehiculo_id,)).fetchall()
        if remolques and es_remolque(d["categoria"]):
            raise ErrorDeNegocio(f"Lleva {len(remolques)} remolque(s) vinculado(s) ({', '.join(r['dominio'] for r in remolques)}): "
                                 "no puede pasar a ser un remolque.")
        _actualizar(c, usuario, "vehiculos", vehiculo_id, d, "vehiculo")
        for r in remolques:   # el 101- (y su número) sigue al dominio del vehículo que lo lleva si se corrige
            nuevo = _dominio_con_numero(d["dominio"], _numero_remolque(r["dominio"]))
            if r["dominio"] != nuevo:
                _actualizar(c, usuario, "vehiculos", r["id"], {"dominio": nuevo}, "vehiculo")
        return _ficha(c, vehiculo_id)


def cambiar_alta(usuario: dict, vehiculo_id: int, *, activo: bool) -> dict:
    """Dar de baja solo lo saca de los listados (y de "sin seguro vigente"); conserva todo su historial."""
    with transaccion() as c:
        _vehiculo(c, vehiculo_id)
        _actualizar(c, usuario, "vehiculos", vehiculo_id, {"activo": int(activo)}, "vehiculo",
                    "reactivacion" if activo else "baja")
        return _ficha(c, vehiculo_id)


def eliminar(usuario: dict, vehiculo_id: int) -> None:
    """Solo uno cargado por error: sin pólizas, flotas, fotos, documentación ni ventas."""
    with transaccion() as c:
        v = _vehiculo(c, vehiculo_id)
        usos = [que for que, sql in (
            ("pólizas", "SELECT 1 FROM polizas WHERE vehiculo_id=?"),
            ("flotas", "SELECT 1 FROM flota_vehiculos WHERE vehiculo_id=?"),
            ("fotos", "SELECT 1 FROM vehiculo_fotos WHERE vehiculo_id=?"),
            ("documentación", "SELECT 1 FROM documentos WHERE vehiculo_id=?"),
            ("cambios de dueño", "SELECT 1 FROM vehiculo_titulares WHERE vehiculo_id=? AND hasta IS NOT NULL"),
            ("remolques vinculados", "SELECT 1 FROM vehiculos WHERE vinculado_a=?"))
            if c.execute(sql, (vehiculo_id,)).fetchone()]
        if usos:
            raise ErrorDeNegocio(f"{v['dominio']} tiene {', '.join(usos)}: no se elimina, se da de baja.")
        for t in c.execute("SELECT id FROM vehiculo_titulares WHERE vehiculo_id=?", (vehiculo_id,)).fetchall():
            _borrar(c, usuario, "vehiculo_titulares", t["id"], None)
        _borrar(c, usuario, "vehiculos", vehiculo_id, "vehiculo")


def vender(usuario: dict, vehiculo_id: int, *, cliente_id, fecha=None) -> dict:
    """Cambio de titular: cierra el renglón del dueño actual y abre el del comprador desde `fecha` (hoy si no se dice),
    y lo saca de su flota, todo en una transacción. Las pólizas viejas siguen siendo del vendedor."""
    cliente_id = _id(cliente_id, "el nuevo dueño")
    fecha = _fecha(fecha, "la fecha de la venta", obligatorio=False) or _hoy()
    with transaccion() as c:
        v = _vehiculo(c, vehiculo_id)
        t = c.execute("SELECT t.*, cl.apellido_nombre AS cliente FROM vehiculo_titulares t JOIN clientes cl "
                      "ON cl.id = t.cliente_id WHERE t.vehiculo_id=? AND t.hasta IS NULL", (vehiculo_id,)).fetchone()
        if t and t["cliente_id"] == cliente_id:
            raise ErrorDeNegocio(f"{v['dominio']} ya es de {t['cliente']}.")
        if t and fecha < t["desde"]:
            raise ErrorDeNegocio(f"{v['dominio']} es de {t['cliente']} desde el {polizas._dmy(t['desde'])}: "
                                 "la venta no puede ser anterior.")
        comprador = _cliente_activo(c, cliente_id)
        if t:
            _actualizar(c, usuario, "vehiculo_titulares", t["id"], {"hasta": fecha}, None)
        _insertar(c, usuario, "vehiculo_titulares", {"vehiculo_id": vehiculo_id, "cliente_id": cliente_id, "desde": fecha}, None)
        flota = flotas._sacar_de_flota(c, usuario, vehiculo_id, fecha)
        antes = {"cliente_id": t["cliente_id"], "cliente": t["cliente"]} if t else None
        despues = {"cliente_id": cliente_id, "cliente": comprador["apellido_nombre"], "fecha": fecha,
                   "salio_de_flota": flota["nombre"] if flota else None}
        _registrar(c, usuario, "vehiculo", vehiculo_id, "venta", antes, despues)
        if t:
            _registrar(c, usuario, "cliente", t["cliente_id"], "vehiculo_vendido", None, {"vehiculo_id": vehiculo_id,
                       "dominio": v["dominio"], "a": comprador["apellido_nombre"], "fecha": fecha})
        _registrar(c, usuario, "cliente", cliente_id, "vehiculo_comprado", None, {"vehiculo_id": vehiculo_id,
                   "dominio": v["dominio"], "de": t["cliente"] if t else None, "fecha": fecha})
        return _ficha(c, vehiculo_id)


# ── fotos ───────────────────────────────────────────────────────────────────

_COLS_FOTO = "id, vehiculo_id, posicion, nombre, tipo, tamanio, descripcion, activa, creado_por, creado_en"


def _foto(c, foto_id: int) -> dict:
    return dict(_fila(c, f"SELECT {_COLS_FOTO}, archivo FROM vehiculo_fotos WHERE id=?", (foto_id,), "esa foto"))


def subir_foto(usuario: dict, vehiculo_id: int, *, posicion, nombre, datos: bytes, descripcion="") -> dict:
    posicion = _opcion(str(posicion or "").strip().lower(), list(POSICIONES), "la posición de la foto")
    info = adjuntos.validar(nombre, datos, adjuntos.IMAGENES)
    sub = f"vehiculos/{vehiculo_id}"
    archivo, sobrantes = None, []
    try:
        with transaccion() as c:
            v = _vehiculo(c, vehiculo_id)
            _exigir_activo(v, f"El vehículo {v['dominio']}")
            if posicion != "extra":
                for vieja in c.execute("SELECT id FROM vehiculo_fotos WHERE vehiculo_id=? AND posicion=? AND activa=1",
                                       (vehiculo_id, posicion)).fetchall():
                    _actualizar(c, usuario, "vehiculo_fotos", vieja["id"], {"activa": 0}, None)
            archivo = adjuntos.guardar(sub, info["ext"], datos)
            nuevo = _insertar(c, usuario, "vehiculo_fotos",
                              {"vehiculo_id": vehiculo_id, "posicion": posicion, "archivo": archivo, "nombre": info["nombre"],
                               "tipo": info["tipo"], "tamanio": info["tamanio"],
                               "descripcion": _texto(descripcion, "", False)[:300]},
                              "vehiculo", "foto", vehiculo_id)
            if posicion != "extra":
                archivadas = c.execute("SELECT id, archivo FROM vehiculo_fotos WHERE vehiculo_id=? AND posicion=? "
                                       "AND activa=0 ORDER BY id DESC", (vehiculo_id, posicion)).fetchall()
                for sobra in archivadas[MAX_ARCHIVADAS:]:
                    _borrar(c, usuario, "vehiculo_fotos", sobra["id"], "vehiculo", "foto_eliminada", vehiculo_id)
                    sobrantes.append(sobra["archivo"])
            foto = _foto(c, nuevo)
    except BaseException:
        if archivo:
            adjuntos.borrar(sub, [archivo])
        raise
    adjuntos.borrar(sub, sobrantes)   # después del commit: si la base falló, los archivos siguen
    del foto["archivo"]
    return foto


def baja_foto(usuario: dict, foto_id: int) -> dict:
    """Solo las extras: las de posición fija no se dan de baja, se reemplazan (y la anterior queda archivada)."""
    with transaccion() as c:
        f = _foto(c, foto_id)
        if f["posicion"] != "extra":
            raise ErrorDeNegocio("Las fotos de posición fija no se dan de baja: se reemplazan subiendo otra.")
        if not f["activa"]:
            raise ErrorDeNegocio("Esa foto ya está dada de baja.")
        _actualizar(c, usuario, "vehiculo_fotos", foto_id, {"activa": 0}, "vehiculo", "foto_baja", f["vehiculo_id"])
        f = _foto(c, foto_id)
    del f["archivo"]
    return f


def archivo_foto(foto_id: int) -> dict:
    with transaccion() as c:
        f = _foto(c, foto_id)
    return {"ruta": adjuntos.ruta(f"vehiculos/{f['vehiculo_id']}", f["archivo"]), "nombre": f["nombre"],
            "tipo": f["tipo"], "es_imagen": True}


# ── ficha ───────────────────────────────────────────────────────────────────

def _ficha(c, vehiculo_id: int) -> dict:
    v = _listar(c, "v.id = ?", (vehiculo_id,))
    if not v:
        raise NoEncontrado("No existe ese vehículo.")
    v = v[0]
    vigente = polizas.cobertura_vigente(c, vehiculo_id)
    seguro = polizas._coberturas(c, vehiculo_id=vehiculo_id)
    ids = sorted({cob["poliza_id"] for cob in seguro})
    pols = polizas._listar(c, f"p.vehiculo_id = ? OR p.id IN ({','.join('?' * len(ids))})" if ids else "p.vehiculo_id = ?",
                           (vehiculo_id, *ids))
    fotos = [dict(r) for r in c.execute(f"SELECT {_COLS_FOTO} FROM vehiculo_fotos WHERE vehiculo_id=? ORDER BY id DESC",
                                        (vehiculo_id,))]
    return {**v,
            "vinculado": dict(r) if (r := c.execute(
                "SELECT v.id, v.dominio, v.marca, v.modelo FROM vehiculos v WHERE v.id=?", (v["vinculado_a"],)).fetchone()) else None,
            "remolques": [dict(r) for r in c.execute(
                "SELECT id, dominio, marca, modelo, categoria, activo FROM vehiculos WHERE vinculado_a=? ORDER BY dominio",
                (vehiculo_id,))],
            "titulares": [dict(r) for r in c.execute(
                "SELECT t.id, t.cliente_id, cl.apellido_nombre AS cliente, t.desde, t.hasta FROM vehiculo_titulares t "
                "JOIN clientes cl ON cl.id = t.cliente_id WHERE t.vehiculo_id=? ORDER BY t.desde DESC, t.id DESC", (vehiculo_id,))],
            "flotas": [dict(r) for r in c.execute(
                "SELECT fv.flota_id, f.nombre AS flota, fv.desde, fv.hasta FROM flota_vehiculos fv JOIN flotas f "
                "ON f.id = fv.flota_id WHERE fv.vehiculo_id=? ORDER BY fv.desde DESC, fv.id DESC", (vehiculo_id,))],
            "poliza_vigente_adjunto": vigente["adjunto"] if vigente else None,
            "historial_seguro": [polizas.asegurado_por(cob) for cob in seguro],
            "polizas": pols,
            "fotos_vigentes": {p: next((f for f in fotos if f["posicion"] == p and f["activa"]), None) for p in POSICIONES_FIJAS},
            "fotos_extra": [f for f in fotos if f["posicion"] == "extra" and f["activa"]],
            "fotos_ocultas": [f for f in fotos if not f["activa"]],
            "documentos": documentacion.actuales(c, vehiculo_id=vehiculo_id),
            "historial": _historial(c, "vehiculo", vehiculo_id)}


def ficha(vehiculo_id: int) -> dict:
    with transaccion() as c:
        return _ficha(c, vehiculo_id)
