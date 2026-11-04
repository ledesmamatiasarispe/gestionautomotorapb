"""Vencimientos de documentación: VTV, licencia de conducir, oblea GNC, cédula verde/azul... (catálogo editable).

DE QUIÉN ES: cada documento es de un vehículo O de un cliente (CHECK en la base). El tipo dice a quién puede
pertenecer (aplica_a): la VTV y la oblea son del vehículo (lo siguen aunque cambie de dueño), la licencia es de la
persona; 'ambos' para lo que el productor quiera cargar de cualquiera de los dos.

RENOVAR = RENGLÓN NUEVO encadenado al anterior (renueva_a_id), como las pólizas: el anterior no se toca y queda como
historial. El documento ACTUAL de un tipo y un dueño es el activo que nadie renovó, y hay uno solo: cargar otro igual
pide renovar el que está. Las alertas y el cronograma miran solo los actuales.

VENCIMIENTO = último día válido: el documento vence (estado "vencido") al día siguiente. Distinto de la vigencia de
una póliza, que es semiabierta [desde, hasta).

NÚMERO (n.º de oblea, de licencia, de certificado de VTV...): OBLIGATORIO al cargar, corregir y renovar (decisión
del usuario, 2026-11-04). Los documentos cargados antes de que existiera el campo quedan con '' y se aceptan así
(siguen avisando): el número se les exige recién cuando alguien los corrige o los renueva.

FOTO (opcional): JPG/PNG/PDF con firma validada, mismo mecanismo que la póliza original (adjuntos.subir_unico): una
activa por documento; subir otra archiva la anterior; quitarla la archiva sin reemplazo. Es la foto de ESE documento:
al renovar, la renovación empieza sin foto (es otro papel) y la anterior queda con el documento viejo.

Dar de baja (activo = 0) lo saca de las alertas y de los listados; eliminar solo lo cargado por error (sin renovación).
Los tipos son configuración: los maneja un administrador.
"""
from datetime import date

from .db import transaccion
from .servicios import (ErrorDeNegocio, NoEncontrado, _actualizar, _borrar, _exigir_activo, _fecha, _fila, _historial,
                        _hoy, _id, _insertar, _opcion, _registrar, _texto)
from . import adjuntos, opciones

APLICA_A = ("vehiculo", "cliente", "ambos")
ESTADOS = ("vigente", "por_vencer", "vencido", "renovado", "baja")
CAMPOS = ("tipo_id", "vehiculo_id", "cliente_id", "numero", "vencimiento", "notas")
CAMPOS_EDICION = ("tipo_id", "numero", "vencimiento", "notas")
CAMPOS_RENOVACION = ("numero", "vencimiento", "notas")
_FOTO = {"tabla": "documento_fotos", "columna": "documento_id"}


# ── tipos (catálogo) ────────────────────────────────────────────────────────

def _tipo(c, tipo_id: int) -> dict:
    return dict(_fila(c, "SELECT * FROM documento_tipos WHERE id=?", (tipo_id,), "ese tipo de documentación"))


def _datos_tipo(c, nombre, aplica_a, excepto: int | None = None) -> dict:
    d = {"nombre": _texto(nombre, "el nombre del tipo de documentación"),
         "aplica_a": _opcion(str(aplica_a or "vehiculo").strip().lower(), list(APLICA_A), "a quién se aplica")}
    if c.execute("SELECT 1 FROM documento_tipos WHERE nombre=? AND id IS NOT ?", (d["nombre"], excepto)).fetchone():
        raise ErrorDeNegocio(f"Ya existe el tipo de documentación '{d['nombre']}'.")
    return d


def listar_tipos(incluir_baja: bool = False) -> list[dict]:
    with transaccion() as c:
        return [dict(r) for r in c.execute(
            "SELECT t.*, (SELECT count(*) FROM documentos d WHERE d.tipo_id = t.id) AS documentos FROM documento_tipos t "
            + ("" if incluir_baja else "WHERE t.activo = 1 ") + "ORDER BY t.activo DESC, t.nombre")]


def crear_tipo(usuario: dict, *, nombre, aplica_a=None) -> dict:
    with transaccion() as c:
        return _tipo(c, _insertar(c, usuario, "documento_tipos", _datos_tipo(c, nombre, aplica_a), "documento_tipo"))


def actualizar_tipo(usuario: dict, tipo_id: int, *, nombre, aplica_a=None) -> dict:
    """Cambiar a quién se aplica no puede dejar documentos ya cargados con un dueño que el tipo no admite."""
    with transaccion() as c:
        _tipo(c, tipo_id)
        d = _datos_tipo(c, nombre, aplica_a, tipo_id)
        if d["aplica_a"] != "ambos":
            otro = "cliente_id" if d["aplica_a"] == "vehiculo" else "vehiculo_id"
            if c.execute(f"SELECT 1 FROM documentos WHERE tipo_id=? AND {otro} IS NOT NULL", (tipo_id,)).fetchone():
                raise ErrorDeNegocio(f"Hay documentos de '{d['nombre']}' cargados a un "
                                     f"{'cliente' if otro == 'cliente_id' else 'vehículo'}: no puede ser solo de "
                                     f"{'vehículos' if d['aplica_a'] == 'vehiculo' else 'clientes'}.")
        _actualizar(c, usuario, "documento_tipos", tipo_id, d, "documento_tipo")
        return _tipo(c, tipo_id)


def cambiar_alta_tipo(usuario: dict, tipo_id: int, *, activo: bool) -> dict:
    """De baja no se elige para documentos nuevos; los que ya hay siguen igual (y siguen avisando)."""
    with transaccion() as c:
        _tipo(c, tipo_id)
        _actualizar(c, usuario, "documento_tipos", tipo_id, {"activo": int(activo)}, "documento_tipo",
                    "reactivacion" if activo else "baja")
        return _tipo(c, tipo_id)


def eliminar_tipo(usuario: dict, tipo_id: int) -> None:
    with transaccion() as c:
        t = _tipo(c, tipo_id)
        if c.execute("SELECT 1 FROM documentos WHERE tipo_id=?", (tipo_id,)).fetchone():
            raise ErrorDeNegocio(f"Hay documentos de '{t['nombre']}': el tipo no se elimina, se da de baja.")
        _borrar(c, usuario, "documento_tipos", tipo_id, "documento_tipo")


# ── documentos ──────────────────────────────────────────────────────────────

_SQL = """
SELECT d.*, t.nombre AS tipo, v.dominio, cl.apellido_nombre AS cliente,
       (SELECT r.id FROM documentos r WHERE r.renueva_a_id = d.id) AS renovado_por_id
  FROM documentos d JOIN documento_tipos t ON t.id = d.tipo_id
  LEFT JOIN vehiculos v ON v.id = d.vehiculo_id LEFT JOIN clientes cl ON cl.id = d.cliente_id
"""


def estado(d: dict, hoy: str, aviso: int) -> str:
    """baja > renovado > vencido (hoy > vencimiento) > por_vencer (faltan <= aviso días: los días antes en que aparece
    la alerta de documentación, opciones.ritmo) > vigente."""
    if not d["activo"]:
        return "baja"
    if d["renovado_por_id"]:
        return "renovado"
    dias = (date.fromisoformat(d["vencimiento"]) - date.fromisoformat(hoy)).days
    return "vencido" if dias < 0 else "por_vencer" if dias <= aviso else "vigente"


def _listar(c, where: str = "1=1", params: tuple = (), hoy: str | None = None) -> list[dict]:
    hoy = hoy or _hoy()
    aviso = opciones.ritmo(opciones._leer(c), "documentacion")[0]
    filas = []
    for r in c.execute(_SQL + f" WHERE {where} ORDER BY d.vencimiento, d.id", params):
        d = dict(r)
        d["titular"] = d["dominio"] if d["vehiculo_id"] else d["cliente"]
        d["estado"] = estado(d, hoy, aviso)
        d["dias_para_vencer"] = (date.fromisoformat(d["vencimiento"]) - date.fromisoformat(hoy)).days
        d["foto"] = None
        filas.append(d)
    if filas:   # la foto activa de cada uno, en una sola consulta
        por_id = {d["id"]: d for d in filas}
        for f in c.execute(f"SELECT {adjuntos.columnas('documento_id')} FROM documento_fotos WHERE activo = 1 AND "
                           f"documento_id IN ({','.join('?' * len(por_id))}) ORDER BY id", tuple(por_id)):
            por_id[f["documento_id"]]["foto"] = dict(f)
    return filas


def _documento(c, documento_id: int) -> dict:
    filas = _listar(c, "d.id = ?", (documento_id,))
    if not filas:
        raise NoEncontrado("No existe ese documento.")
    return filas[0]


def actuales(c, *, vehiculo_id: int | None = None, cliente_id: int | None = None) -> list[dict]:
    """Los documentos actuales (activos y sin renovar) de un vehículo o de un cliente, para su ficha."""
    campo, valor = ("d.vehiculo_id", vehiculo_id) if vehiculo_id else ("d.cliente_id", cliente_id)
    return _listar(c, f"{campo} = ? AND d.activo = 1 AND NOT EXISTS (SELECT 1 FROM documentos r WHERE r.renueva_a_id = d.id)",
                   (valor,))


def listar(*, vehiculo_id=None, cliente_id=None, tipo_id=None, estado: str = "", incluir_baja: bool = False,
           incluir_renovados: bool = False) -> list[dict]:
    if estado:
        _opcion(estado, list(ESTADOS), "el estado")
    where, params = ["1=1"], []
    for campo, valor in (("d.vehiculo_id", vehiculo_id), ("d.cliente_id", cliente_id), ("d.tipo_id", tipo_id)):
        if valor:
            where.append(f"{campo} = ?")
            params.append(valor)
    with transaccion() as c:
        filas = _listar(c, " AND ".join(where), tuple(params))
    if estado:
        return [d for d in filas if d["estado"] == estado]
    return [d for d in filas if (incluir_baja or d["activo"]) and (incluir_renovados or not d["renovado_por_id"])]


def _cadena(c, documento_id: int) -> list[dict]:
    """El documento con sus anteriores y sus renovaciones, del más viejo al más nuevo."""
    ids, actual = [], documento_id
    while actual:   # hacia atrás
        ids.insert(0, actual)
        actual = c.execute("SELECT renueva_a_id FROM documentos WHERE id=?", (actual,)).fetchone()["renueva_a_id"]
    actual = c.execute("SELECT id FROM documentos WHERE renueva_a_id=?", (documento_id,)).fetchone()
    while actual:   # hacia adelante
        ids.append(actual["id"])
        actual = c.execute("SELECT id FROM documentos WHERE renueva_a_id=?", (actual["id"],)).fetchone()
    por_id = {d["id"]: d for d in _listar(c, f"d.id IN ({','.join('?' * len(ids))})", tuple(ids))}
    return [{k: por_id[i][k] for k in ("id", "tipo", "numero", "vencimiento", "estado", "notas", "creado_por",
                                       "creado_en")}
            for i in ids]


def ficha(documento_id: int) -> dict:
    with transaccion() as c:
        return {**_documento(c, documento_id), "cadena": _cadena(c, documento_id),
                "fotos_anteriores": adjuntos.anteriores(c, **_FOTO, dueno_id=documento_id),
                "historial": _historial(c, "documento", documento_id)}


def _numero_doc(valor) -> str:
    return _texto(valor, "el número del documento (n.º de oblea, de licencia, de certificado...)")


def _exigir_unico_actual(c, tipo_id: int, vehiculo_id, cliente_id, excepto: int | None = None) -> None:
    otro = c.execute(_SQL + " WHERE d.tipo_id=? AND d.vehiculo_id IS ? AND d.cliente_id IS ? AND d.activo=1 AND d.id IS NOT ? "
                     "AND NOT EXISTS (SELECT 1 FROM documentos r WHERE r.renueva_a_id = d.id)",
                     (tipo_id, vehiculo_id, cliente_id, excepto)).fetchone()
    if otro:
        raise ErrorDeNegocio(f"{otro['dominio'] or otro['cliente']} ya tiene {otro['tipo']} con vencimiento "
                             f"{otro['vencimiento']}: para cargar la nueva, renovar esa.")


def _validar_tipo(c, tipo_id, vehiculo_id, cliente_id, actual: dict | None = None) -> dict:
    t = _tipo(c, _id(tipo_id, "el tipo de documentación"))
    if actual is None or actual["tipo_id"] != t["id"]:
        _exigir_activo(t, f"El tipo de documentación '{t['nombre']}'")
    if t["aplica_a"] == "vehiculo" and not vehiculo_id:
        raise ErrorDeNegocio(f"{t['nombre']} es documentación del vehículo: elegir un vehículo.")
    if t["aplica_a"] == "cliente" and not cliente_id:
        raise ErrorDeNegocio(f"{t['nombre']} es documentación de la persona: elegir un cliente.")
    return t


def crear(usuario: dict, *, tipo_id=None, vehiculo_id=None, cliente_id=None, numero=None, vencimiento=None,
          notas="") -> dict:
    vehiculo_id = _id(vehiculo_id, "el vehículo", obligatorio=False)
    cliente_id = _id(cliente_id, "el cliente", obligatorio=False)
    if (vehiculo_id is None) == (cliente_id is None):
        raise ErrorDeNegocio("La documentación es de un vehículo o de un cliente: elegir uno de los dos.")
    numero = _numero_doc(numero)
    vencimiento = _fecha(vencimiento, "la fecha de vencimiento")
    with transaccion() as c:
        t = _validar_tipo(c, tipo_id, vehiculo_id, cliente_id)
        if vehiculo_id:
            v = _fila(c, "SELECT * FROM vehiculos WHERE id=?", (vehiculo_id,), "ese vehículo")
            _exigir_activo(v, f"El vehículo {v['dominio']}")
        else:
            cl = _fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente")
            _exigir_activo(cl, f"El cliente {cl['apellido_nombre']}")
        _exigir_unico_actual(c, t["id"], vehiculo_id, cliente_id)
        nuevo = _insertar(c, usuario, "documentos", {"tipo_id": t["id"], "vehiculo_id": vehiculo_id, "cliente_id": cliente_id,
                                                     "numero": numero, "vencimiento": vencimiento,
                                                     "notas": _texto(notas, "", False)}, "documento")
        return _documento(c, nuevo)


def actualizar(usuario: dict, documento_id: int, *, tipo_id=None, numero=None, vencimiento=None, notas="",
               **_ignorar) -> dict:
    """Corrige lo cargado (tipo, número, vencimiento, notas). El dueño no se cambia: es otro documento.
    El número se exige también al corregir uno viejo que no lo tenía."""
    numero = _numero_doc(numero)
    vencimiento = _fecha(vencimiento, "la fecha de vencimiento")
    with transaccion() as c:
        actual = dict(_fila(c, "SELECT * FROM documentos WHERE id=?", (documento_id,), "ese documento"))
        t = _validar_tipo(c, tipo_id, actual["vehiculo_id"], actual["cliente_id"], actual)
        if t["id"] != actual["tipo_id"] and actual["activo"]:
            _exigir_unico_actual(c, t["id"], actual["vehiculo_id"], actual["cliente_id"], documento_id)
        _actualizar(c, usuario, "documentos", documento_id,
                    {"tipo_id": t["id"], "numero": numero, "vencimiento": vencimiento, "notas": _texto(notas, "", False)},
                    "documento")
        return _documento(c, documento_id)


def renovar(usuario: dict, documento_id: int, *, numero=None, vencimiento=None, notas="") -> dict:
    """Documento NUEVO encadenado, del mismo tipo y dueño, con su número y un vencimiento posterior al del anterior.
    Empieza sin foto (la del anterior queda con el anterior)."""
    numero = _numero_doc(numero)
    vencimiento = _fecha(vencimiento, "la fecha de vencimiento nueva")
    with transaccion() as c:
        ant = _documento(c, documento_id)
        if not ant["activo"]:
            raise ErrorDeNegocio(f"{ant['tipo']} de {ant['titular']} está de baja: para renovarla, primero reactivarla.")
        if ant["renovado_por_id"]:
            raise ErrorDeNegocio(f"{ant['tipo']} de {ant['titular']} ya fue renovada.")
        if vencimiento <= ant["vencimiento"]:
            raise ErrorDeNegocio(f"El vencimiento nuevo tiene que ser posterior al anterior ({ant['vencimiento']}).")
        nuevo = _insertar(c, usuario, "documentos", {"tipo_id": ant["tipo_id"], "vehiculo_id": ant["vehiculo_id"],
                                                     "cliente_id": ant["cliente_id"], "numero": numero,
                                                     "vencimiento": vencimiento,
                                                     "notas": _texto(notas, "", False), "renueva_a_id": documento_id},
                          "documento")
        _registrar(c, usuario, "documento", documento_id, "renovado", None, {"renovado_por_id": nuevo,
                                                                              "vencimiento": vencimiento})
        return _documento(c, nuevo)


def cambiar_alta(usuario: dict, documento_id: int, *, activo: bool) -> dict:
    """Baja: deja de avisar (por ejemplo, el vehículo ya no usa GNC). Reactivar revalida que sea el único actual."""
    with transaccion() as c:
        d = _documento(c, documento_id)
        if activo and not d["activo"] and not d["renovado_por_id"]:
            _exigir_unico_actual(c, d["tipo_id"], d["vehiculo_id"], d["cliente_id"], documento_id)
        _actualizar(c, usuario, "documentos", documento_id, {"activo": int(activo)}, "documento",
                    "reactivacion" if activo else "baja")
        return _documento(c, documento_id)


def eliminar(usuario: dict, documento_id: int) -> None:
    """Solo uno cargado por error y sin renovación (si no, se da de baja). Si era la renovación de otro, ese otro
    vuelve a ser el actual. Sus fotos se borran con él (renglón con historial "foto_eliminada" y archivo)."""
    with transaccion() as c:
        d = _documento(c, documento_id)
        if d["renovado_por_id"]:
            raise ErrorDeNegocio(f"{d['tipo']} de {d['titular']} tiene una renovación: no se elimina, se da de baja.")
        fotos = c.execute("SELECT id, archivo FROM documento_fotos WHERE documento_id=?", (documento_id,)).fetchall()
        for f in fotos:
            _borrar(c, usuario, "documento_fotos", f["id"], "documento", "foto_eliminada", documento_id)
        _borrar(c, usuario, "documentos", documento_id, "documento")
    adjuntos.borrar(f"documentos/{documento_id}", [f["archivo"] for f in fotos])   # después del commit


# ── foto del documento (opcional) ───────────────────────────────────────────

def _exigir_foto_editable(c, documento_id: int) -> None:
    d = _documento(c, documento_id)
    if not d["activo"]:
        raise ErrorDeNegocio(f"{d['tipo']} de {d['titular']} está de baja: para cambiarle la foto, primero reactivarla.")


def subir_foto(usuario: dict, documento_id: int, *, nombre, datos: bytes) -> dict:
    """JPG/PNG/PDF. Una activa por documento: la anterior queda archivada (activo = 0), no se borra."""
    return adjuntos.subir_unico(usuario, **_FOTO, dueno_id=documento_id, entidad="documento", accion="foto",
                                sub=f"documentos/{documento_id}", nombre=nombre, datos=datos,
                                permitidos=adjuntos.IMAGENES_Y_PDF, exigir=lambda c: _exigir_foto_editable(c, documento_id))


def baja_foto(usuario: dict, foto_id: int) -> dict:
    """Quitar la foto: queda archivada (se ve en fotos_anteriores de la ficha) y el documento queda sin foto."""
    return adjuntos.dar_de_baja(usuario, **_FOTO, adjunto_id=foto_id, entidad="documento", accion="foto_baja",
                                que="esa foto de documento")


def archivo_foto(foto_id: int) -> dict:
    return adjuntos.para_bajar(**_FOTO, carpeta_base="documentos", adjunto_id=foto_id, que="esa foto de documento")
