"""Pólizas: alta, edición, renovación encadenada, anulación, pagos de cuota y la póliza original adjunta.

COBERTURA. Una póliza cubre un vehículo (vehiculo_id), una flota (flota_id) o ninguno de los dos: la PERSONAL del
cliente (vida, hogar, accidentes personales...), donde lo asegurado lo dice la cobertura. Nunca vehículo y flota juntos
(CHECK en la base). Un BIEN del cliente es una personal con `bien` dicho y sus datos obligatorios (BIENES): un
celular (marca y modelo), un hogar o un consorcio (domicilio).
La regla de superposición es de vehículos: un cliente puede tener varias personales y varios bienes a la vez.
Una personal (sin bien) lleva además la lista de PERSONAS que asegura (poliza_asegurados): otros clientes del
sistema o terceros, y el mismo cliente solo si también está cubierto. En una personal cliente_id es el TITULAR (quien
la contrata), no necesariamente un asegurado. Renovarla copia la lista.
Un vehículo está cubierto por una póliza de flota mientras pertenece a esa flota: el intervalo efectivo es la
vigencia de la póliza recortada a la permanencia en la flota (flota_vehiculos.desde/hasta). _coberturas() arma esa
lista para todos los vehículos o para uno, y de ahí salen las tres cosas que preguntan las demás pantallas:
  - la REGLA: un vehículo no queda cubierto por dos pólizas no anuladas que se superpongan, ni directa ni vía flota.
    Se valida al cargar, editar, renovar y reactivar una póliza, y al sumar un vehículo a una flota asegurada
    (flotas.py y vehiculos.py llaman a exigir_puede_entrar_a_flota).
  - "asegurado por" (cobertura_vigente): la compañía de la póliza que lo cubre HOY, directa o de su flota.
  - "sin seguro vigente": los vehículos que no tienen ninguna.
Las vigencias son intervalos semiabiertos [desde, hasta): la renovación empieza el día en que termina la anterior y
no choca. El mismo criterio define "vigente": desde <= hoy < hasta.

ESTADO (deducido, nunca guardado): anulada > renovada (tiene una renovación no anulada) > vencida (hoy >= hasta) >
a_iniciar (hoy < desde) > por_vencer (faltan <= N días, N = los días antes en que aparece la alerta de vigencia,
opciones.ritmo, 15 por defecto) > vigente.

CUOTAS (usuario, 2026-12-10). La refacturación es cada cuántos meses se vuelve a facturar; cantidad_cuotas es en
cuántas cuotas se paga CADA refacturación (trimestral en 3 = una por mes; en 1 = una cada 3 meses). plan_cuotas(p):
cuotas parejas (período / cantidad meses), repetidas período tras período desde la cuota 1 hasta el fin de vigencia;
total_cuotas = las de toda la vigencia. Una combinación que no encaja (cantidad que no divide al período, o "ninguna")
sigue el criterio VIEJO: cantidad_cuotas es el total y se separan por la refacturación (así lo cargaba el Excel).
Las cuotas no se generan por adelantado: el vencimiento de la cuota 1 es primer_vencimiento y cada pago registra el
próximo (nunca se edita en el lugar). Al pagar la última no queda vencimiento de cuota.
"""
import calendar
import re
from datetime import date

from . import adjuntos, opciones
from .db import transaccion
from .servicios import (ErrorDeNegocio, NoEncontrado, _actualizar, _borrar, _documento, _exigir_activo, _fecha,
                        _fila, _historial, _hoy, _id, _insertar, _numero, _opcion, _registrar, _texto)

FRECUENCIAS = {"ninguna": 0, "mensual": 1, "bimestral": 2, "trimestral": 3, "cuatrimestral": 4, "semestral": 6,
               "anual": 12}
ESTADOS = ("vigente", "por_vencer", "a_iniciar", "vencida", "renovada", "anulada")
CAMPOS = ("compania_id", "numero", "cliente_id", "vehiculo_id", "flota_id", "cobertura", "zona_riesgo",
          "vigencia_desde", "vigencia_hasta", "medio_pago", "cantidad_cuotas", "frecuencia_refacturacion",
          "primer_vencimiento", "notas", "bien", "marca", "modelo", "domicilio")
# bien -> (nombre, sus datos obligatorios); los datos de los otros bienes se guardan vacíos
BIENES = {"celular": ("celular", ("marca", "modelo")), "hogar": ("hogar", ("domicilio",)),
          "consorcio": ("consorcio", ("domicilio",))}
_CON_ARTICULO = {"marca": "la marca", "modelo": "el modelo", "domicilio": "el domicilio"}
_DATOS_BIEN = tuple(_CON_ARTICULO)
MAX_CUOTAS = 120
_FIN = "9999-12-31"               # "sin fecha de salida" de la flota


def normalizar_numero(valor) -> str:
    """El número de póliza solo con dígitos y sin ceros a la izquierda: '12,345,678' y 12345678 son la misma."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    digitos = re.sub(r"\D", "", str(valor if valor is not None else "")).lstrip("0")
    if not digitos:
        raise ErrorDeNegocio("Falta el número de póliza (tiene que tener al menos un dígito distinto de cero).")
    return digitos


def _dmy(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and iso != _FIN else "sin fecha"


def _sumar_meses(iso: str, meses: int) -> str:
    d = date.fromisoformat(iso)
    m = d.month - 1 + meses
    anio, mes = d.year + m // 12, m % 12 + 1
    return date(anio, mes, min(d.day, calendar.monthrange(anio, mes)[1])).isoformat()


def tipo(p: dict) -> str:
    """vehiculo, flota, un bien (celular, hogar, consorcio) o personal: qué cubre una póliza (una fila de polizas)."""
    return "vehiculo" if p["vehiculo_id"] else "flota" if p["flota_id"] else p.get("bien") or "personal"


def que_cubre(p: dict) -> str:
    """Lo que cubre, en una frase corta para alertas, cronograma y mail (p: una póliza de _listar)."""
    if p["vehiculo_id"]:
        return p["dominio"]
    if p["flota_id"]:
        return f"flota '{p['flota']}'"
    if p.get("bien") in BIENES:
        nombre, datos = BIENES[p["bien"]]
        return " ".join([nombre, *(p[k] for k in datos)]).strip()
    return f"personal: {p['cobertura']}" if p["cobertura"] else "personal"


def _dias_por_vencer(c) -> int:
    """Los días antes en que aparece la alerta de vigencia (opciones.ritmo: aviso_vigencia, 15 por defecto): el mismo
    número define el estado "por_vencer" y la alerta."""
    return opciones.ritmo(opciones._leer(c), "vigencia")[0]


# ── coberturas y superposición ──────────────────────────────────────────────

_SQL_COBERTURAS = f"""
SELECT p.id AS poliza_id, p.numero, p.compania_id, co.nombre AS compania, p.vehiculo_id AS vehiculo_id, v.dominio,
       NULL AS flota_id, NULL AS flota, p.vigencia_desde AS desde, p.vigencia_hasta AS hasta, p.cobertura AS cobertura
  FROM polizas p JOIN companias co ON co.id = p.compania_id JOIN vehiculos v ON v.id = p.vehiculo_id
 WHERE p.anulada = 0 AND (:v IS NULL OR p.vehiculo_id = :v) AND p.id IS NOT :x
UNION ALL
SELECT p.id, p.numero, p.compania_id, co.nombre, fv.vehiculo_id, v.dominio, f.id, f.nombre,
       max(p.vigencia_desde, fv.desde), min(p.vigencia_hasta, coalesce(fv.hasta, '{_FIN}')),
       coalesce(nullif(fv.cobertura, ''), p.cobertura)   -- la propia del vehículo en la flota manda
  FROM flota_vehiculos fv JOIN polizas p ON p.flota_id = fv.flota_id JOIN companias co ON co.id = p.compania_id
  JOIN vehiculos v ON v.id = fv.vehiculo_id JOIN flotas f ON f.id = fv.flota_id
 WHERE p.anulada = 0 AND (:v IS NULL OR fv.vehiculo_id = :v) AND p.id IS NOT :x
"""


def _coberturas(c, *, vehiculo_id: int | None = None, excepto: int | None = None, fecha: str | None = None) -> list[dict]:
    """Intervalos en que cada vehículo estuvo/está/estará cubierto, por póliza no anulada (directa o vía flota).
    Con `fecha`, solo los que la cubren (desde <= fecha < hasta). `excepto` deja afuera esa póliza."""
    filas = [dict(r) for r in c.execute(_SQL_COBERTURAS, {"v": vehiculo_id, "x": excepto})]
    filas = [f for f in filas if f["desde"] < f["hasta"] and (fecha is None or f["desde"] <= fecha < f["hasta"])]
    return sorted(filas, key=lambda f: (f["desde"], f["poliza_id"]), reverse=True)


def _mensaje_choque(cob: dict) -> str:
    via = f" (vía la flota '{cob['flota']}')" if cob["flota"] else ""
    return (f"El vehículo {cob['dominio']} ya está cubierto del {_dmy(cob['desde'])} al {_dmy(cob['hasta'])} por la "
            f"póliza {cob['numero']} de {cob['compania']}{via}: un vehículo se asegura con una sola póliza a la vez.")


def _exigir_vehiculo_libre(c, vehiculo_id: int, desde: str, hasta: str, excepto: int | None = None) -> None:
    for cob in _coberturas(c, vehiculo_id=vehiculo_id, excepto=excepto):
        if cob["desde"] < hasta and desde < cob["hasta"]:
            raise ErrorDeNegocio(_mensaje_choque(cob))


def _exigir_flota_libre(c, flota_id: int, desde: str, hasta: str, excepto: int | None = None) -> None:
    otra = c.execute("SELECT p.numero, co.nombre AS compania, p.vigencia_desde, p.vigencia_hasta FROM polizas p "
                     "JOIN companias co ON co.id = p.compania_id WHERE p.flota_id=? AND p.anulada=0 AND p.id IS NOT ? "
                     "AND p.vigencia_desde < ? AND ? < p.vigencia_hasta", (flota_id, excepto, hasta, desde)).fetchone()
    if otra:
        raise ErrorDeNegocio(f"La flota ya está cubierta del {_dmy(otra['vigencia_desde'])} al {_dmy(otra['vigencia_hasta'])} "
                             f"por la póliza {otra['numero']} de {otra['compania']}.")
    for fv in c.execute("SELECT vehiculo_id, desde, hasta FROM flota_vehiculos WHERE flota_id=?", (flota_id,)).fetchall():
        a, b = max(desde, fv["desde"]), min(hasta, fv["hasta"] or _FIN)
        if a < b:
            _exigir_vehiculo_libre(c, fv["vehiculo_id"], a, b, excepto)


def exigir_puede_entrar_a_flota(c, vehiculo_id: int, flota_id: int, desde: str) -> None:
    """Sumar un vehículo a una flota asegurada desde `desde` no lo puede dejar cubierto dos veces."""
    for p in c.execute("SELECT vigencia_desde, vigencia_hasta FROM polizas WHERE flota_id=? AND anulada=0 "
                       "AND vigencia_hasta > ?", (flota_id, desde)).fetchall():
        _exigir_vehiculo_libre(c, vehiculo_id, max(desde, p["vigencia_desde"]), p["vigencia_hasta"])


def cobertura_vigente(c, vehiculo_id: int) -> dict | None:
    """"Asegurado por": la póliza que cubre hoy al vehículo (directa o de su flota) y su adjunto activo."""
    vig = _coberturas(c, vehiculo_id=vehiculo_id, fecha=_hoy())
    if not vig:
        return None
    return {**vig[0], "adjunto": _adjunto_activo(c, vig[0]["poliza_id"])}


def asegurado_por(cob: dict | None) -> dict | None:
    """Lo que muestran las pantallas como "asegurado por" a partir de una cobertura (None = sin seguro vigente)."""
    if not cob:
        return None
    return {k: cob[k] for k in ("compania_id", "compania", "poliza_id", "numero", "flota_id", "flota", "desde", "hasta",
                                "cobertura")}


def coberturas_vigentes(c) -> dict[int, dict]:
    """vehiculo_id -> cobertura de hoy, para los listados (una consulta para todos)."""
    return {cob["vehiculo_id"]: cob for cob in reversed(_coberturas(c, fecha=_hoy()))}


# ── lectura ─────────────────────────────────────────────────────────────────

_SQL = """
SELECT p.*, co.nombre AS compania, cl.apellido_nombre AS cliente, v.dominio, f.nombre AS flota,
       (SELECT r.id FROM polizas r WHERE r.renueva_a_id = p.id AND r.anulada = 0) AS renovada_por_id,
       (SELECT count(*) FROM poliza_pagos pp WHERE pp.poliza_id = p.id) AS cuotas_pagadas,
       (SELECT pp.nuevo_vencimiento FROM poliza_pagos pp WHERE pp.poliza_id = p.id
         ORDER BY pp.numero_cuota DESC LIMIT 1) AS ultimo_vencimiento
  FROM polizas p JOIN companias co ON co.id = p.compania_id JOIN clientes cl ON cl.id = p.cliente_id
  LEFT JOIN vehiculos v ON v.id = p.vehiculo_id LEFT JOIN flotas f ON f.id = p.flota_id
"""


def _estado(p: dict, hoy: str, dias: int) -> str:
    if p["anulada"]:
        return "anulada"
    if p["renovada_por_id"]:
        return "renovada"
    if hoy >= p["vigencia_hasta"]:
        return "vencida"
    if hoy < p["vigencia_desde"]:
        return "a_iniciar"
    if (date.fromisoformat(p["vigencia_hasta"]) - date.fromisoformat(hoy)).days <= dias:
        return "por_vencer"
    return "vigente"


def _completar(r, hoy: str, dias: int) -> dict:
    p = dict(r)
    p["estado"] = _estado(p, hoy, dias)
    p["tipo"] = tipo(p)
    p["dias_para_vencer"] = (date.fromisoformat(p["vigencia_hasta"]) - date.fromisoformat(hoy)).days
    p["refacturaciones"] = fechas_refacturacion(p)
    p["proxima_refacturacion"] = next((f for f in p["refacturaciones"] if f >= hoy), None)
    plan = plan_cuotas(p)
    p["total_cuotas"], p["espaciado_cuotas"], p["cuotas_por_periodo"] = plan["total"], plan["espaciado"], plan["por_periodo"]
    total, pagadas = p["total_cuotas"], p["cuotas_pagadas"]
    if p["anulada"] or pagadas >= total:
        p["proxima_cuota"], p["vencimiento_cuota"] = None, None
        p["cuota_texto"] = "" if p["anulada"] else f"{total} de {total} pagas"
    else:
        p["proxima_cuota"] = pagadas + 1
        p["vencimiento_cuota"] = p["ultimo_vencimiento"] if pagadas else p["primer_vencimiento"]
        p["cuota_texto"] = texto_cuota(p, pagadas + 1)
    return p


def plan_cuotas(p: dict) -> dict:
    """{espaciado (meses entre cuotas o None), total (cuotas de toda la vigencia), por_periodo (None = criterio viejo)}.
    Ver CUOTAS arriba."""
    meses, n = FRECUENCIAS[p["frecuencia_refacturacion"]], p["cantidad_cuotas"]
    if meses >= 1 and n <= meses and meses % n == 0:
        espaciado, total = meses // n, n
        if p["primer_vencimiento"]:
            total = 0
            while total < 1000 and _sumar_meses(p["primer_vencimiento"], total * espaciado) < p["vigencia_hasta"]:
                total += 1
        return {"espaciado": espaciado, "total": max(total, 1), "por_periodo": n}
    return {"espaciado": meses or None, "total": n, "por_periodo": None}


def texto_cuota(p: dict, numero: int) -> str:
    """"cuota 2 de 3 (período 1 de 4)": la cuota dentro de su refacturación; con el criterio viejo, "cuota 2 de 6"."""
    n = p["cuotas_por_periodo"]
    if not n:
        return f"cuota {numero} de {p['total_cuotas']}"
    periodos = -(-p["total_cuotas"] // n)
    return f"cuota {(numero - 1) % n + 1} de {n}" + (f" (período {(numero - 1) // n + 1} de {periodos})" if periodos > 1 else "")


def _listar(c, where: str = "1=1", params: tuple = ()) -> list[dict]:
    hoy, dias = _hoy(), _dias_por_vencer(c)
    return [_completar(r, hoy, dias)
            for r in c.execute(_SQL + f" WHERE {where} ORDER BY p.vigencia_hasta DESC, p.id DESC", params)]


def _poliza(c, poliza_id: int) -> dict:
    filas = _listar(c, "p.id = ?", (poliza_id,))
    if not filas:
        raise NoEncontrado("No existe esa póliza.")
    return filas[0]


def listar(*, q: str = "", estado: str = "", compania_id: int | None = None, cliente_id: int | None = None,
           incluir_anuladas: bool = False) -> list[dict]:
    where, params = ["1=1"], []
    if q:
        where.append("(p.numero LIKE ? OR REPLACE(v.dominio, '-', '') LIKE REPLACE(?, '-', '') OR cl.apellido_nombre LIKE ? OR f.nombre LIKE ? "
                     "OR p.cobertura LIKE ? OR p.marca LIKE ? OR p.modelo LIKE ? OR p.domicilio LIKE ?)")
        params += [f"%{q.strip()}%"] * 8
    if compania_id:
        where.append("p.compania_id = ?")
        params.append(compania_id)
    if cliente_id:
        where.append("p.cliente_id = ?")
        params.append(cliente_id)
    if estado:
        _opcion(estado, list(ESTADOS), "el estado")
    with transaccion() as c:
        filas = _listar(c, " AND ".join(where), tuple(params))
    if estado:
        return [p for p in filas if p["estado"] == estado]
    return [p for p in filas if incluir_anuladas or not p["anulada"]]


def _cadena(c, poliza_id: int) -> list[dict]:
    """La póliza con sus anteriores y sus renovaciones (no anuladas), de la más vieja a la más nueva."""
    hoy, dias = _hoy(), _dias_por_vencer(c)
    atras, actual = [], c.execute(_SQL + " WHERE p.id=?", (poliza_id,)).fetchone()
    while actual["renueva_a_id"]:
        actual = c.execute(_SQL + " WHERE p.id=?", (actual["renueva_a_id"],)).fetchone()
        atras.append(actual)
    adelante, actual = [], c.execute(_SQL + " WHERE p.id=?", (poliza_id,)).fetchone()
    while actual["renovada_por_id"]:
        actual = c.execute(_SQL + " WHERE p.id=?", (actual["renovada_por_id"],)).fetchone()
        adelante.append(actual)
    filas = list(reversed(atras)) + [c.execute(_SQL + " WHERE p.id=?", (poliza_id,)).fetchone()] + adelante
    return [{k: p[k] for k in ("id", "numero", "compania", "vigencia_desde", "vigencia_hasta", "estado")}
            for p in (_completar(r, hoy, dias) for r in filas)]


def ficha(poliza_id: int) -> dict:
    with transaccion() as c:
        p = _poliza(c, poliza_id)
        cubiertos = [{k: cob[k] for k in ("vehiculo_id", "dominio", "desde", "hasta", "cobertura")}
                     for cob in _coberturas(c) if cob["poliza_id"] == poliza_id]
        return {**p,
                "proximo_vencimiento_sugerido": proximo_vencimiento_sugerido(p),
                "vehiculos_cubiertos": sorted(cubiertos, key=lambda x: x["dominio"]),
                "cadena": _cadena(c, poliza_id),
                "pagos": [dict(r) for r in c.execute("SELECT * FROM poliza_pagos WHERE poliza_id=? ORDER BY numero_cuota",
                                                     (poliza_id,))],
                "adjunto": _adjunto_activo(c, poliza_id),
                "asegurados": _asegurados(c, poliza_id),
                "adjuntos_anteriores": adjuntos.anteriores(c, **_ADJ, dueno_id=poliza_id),
                "historial": _historial(c, "poliza", poliza_id)}


# ── alta, edición, renovación, anulación ────────────────────────────────────

def _cambia(actual: dict | None, campo: str, valor) -> bool:
    return actual is None or actual[campo] != valor


def _validar(c, datos: dict, actual: dict | None = None) -> dict:
    """Valida y arma la fila. Lo dado de baja (compañía, cliente, vehículo, flota) no se elige, salvo que la póliza
    ya lo tuviera (editarla no obliga a reactivarlo)."""
    compania_id = _id(datos.get("compania_id"), "la compañía")
    co = _fila(c, "SELECT * FROM companias WHERE id=?", (compania_id,), "esa compañía")
    if _cambia(actual, "compania_id", compania_id):
        _exigir_activo(co, f"La compañía {co['nombre']}", "activa")
    numero = normalizar_numero(datos.get("numero"))
    if c.execute("SELECT 1 FROM polizas WHERE compania_id=? AND numero=? AND id IS NOT ?",
                 (compania_id, numero, actual and actual["id"])).fetchone():
        raise ErrorDeNegocio(f"Ya existe la póliza {numero} de {co['nombre']}.")

    vehiculo_id = _id(datos.get("vehiculo_id"), "el vehículo", obligatorio=False)
    flota_id = _id(datos.get("flota_id"), "la flota", obligatorio=False)
    if vehiculo_id and flota_id:
        raise ErrorDeNegocio("La póliza cubre un vehículo o una flota, no los dos (sin ninguno es una póliza personal).")
    bien = str(datos.get("bien") or "").strip().lower()
    if bien:
        _opcion(bien, list(BIENES), "el bien que cubre")
    del_bien = {k: _texto(datos.get(k), "", False) for k in _DATOS_BIEN}
    pide = BIENES[bien][1] if bien else ()
    if bien and (vehiculo_id or flota_id):
        raise ErrorDeNegocio(f"La póliza de un {bien} no cubre además un vehículo ni una flota.")
    faltan = [k for k in pide if not del_bien[k]]
    if faltan:
        raise ErrorDeNegocio(f"Falta {' y '.join(_CON_ARTICULO[k] for k in faltan)} del {bien}.")
    del_bien = {k: v if k in pide else "" for k, v in del_bien.items()}   # solo los datos de ESE bien
    cliente_id = _id(datos.get("cliente_id"), "el asegurado", obligatorio=False)
    if vehiculo_id:
        v = _fila(c, "SELECT * FROM vehiculos WHERE id=?", (vehiculo_id,), "ese vehículo")
        if _cambia(actual, "vehiculo_id", vehiculo_id):
            _exigir_activo(v, f"El vehículo {v['dominio']}")
        if cliente_id is None:   # el asegurado, si no se dice otro, es el dueño actual
            t = c.execute("SELECT cliente_id FROM vehiculo_titulares WHERE vehiculo_id=? AND hasta IS NULL",
                          (vehiculo_id,)).fetchone()
            cliente_id = t["cliente_id"] if t else None
    elif flota_id:
        f = _fila(c, "SELECT * FROM flotas WHERE id=?", (flota_id,), "esa flota")
        if _cambia(actual, "flota_id", flota_id):
            _exigir_activo(f, f"La flota '{f['nombre']}'", "activa")
        if cliente_id not in (None, f["cliente_id"]):
            raise ErrorDeNegocio("La póliza de una flota es del cliente dueño de la flota.")
        cliente_id = f["cliente_id"]
    if cliente_id is None:   # personal: no hay dueño de quien deducirlo
        raise ErrorDeNegocio("Falta el asegurado." if vehiculo_id or flota_id
                             else f"Falta el titular: una póliza {'de ' + bien if bien else 'personal'} es de un cliente.")
    cl = _fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente")
    if _cambia(actual, "cliente_id", cliente_id):
        _exigir_activo(cl, f"El cliente {cl['apellido_nombre']}")

    desde = _fecha(datos.get("vigencia_desde"), "la vigencia desde")
    hasta = _fecha(datos.get("vigencia_hasta"), "la vigencia hasta")
    if hasta <= desde:
        raise ErrorDeNegocio("La vigencia hasta tiene que ser posterior a la vigencia desde.")
    cuotas = _numero(datos.get("cantidad_cuotas"), "la cantidad de cuotas", entero=True, minimo=1, maximo=MAX_CUOTAS) or 1
    frecuencia = _opcion(str(datos.get("frecuencia_refacturacion") or "ninguna").strip().lower(), list(FRECUENCIAS),
                         "la frecuencia de refacturación")
    return {"compania_id": compania_id, "numero": numero, "cliente_id": cliente_id, "vehiculo_id": vehiculo_id,
            "flota_id": flota_id, "cobertura": _texto(datos.get("cobertura"), "", False),
            "zona_riesgo": _texto(datos.get("zona_riesgo"), "", False), "vigencia_desde": desde, "vigencia_hasta": hasta,
            "medio_pago": _texto(datos.get("medio_pago"), "", False), "cantidad_cuotas": cuotas,
            "frecuencia_refacturacion": frecuencia,
            "primer_vencimiento": _fecha(datos.get("primer_vencimiento"), "el vencimiento de la primera cuota", False),
            "notas": _texto(datos.get("notas"), "", False), "bien": bien, **del_bien}


def _exigir_sin_superposicion(c, d: dict, excepto: int | None = None) -> None:
    if d["vehiculo_id"]:
        _exigir_vehiculo_libre(c, d["vehiculo_id"], d["vigencia_desde"], d["vigencia_hasta"], excepto)
    elif d["flota_id"]:
        _exigir_flota_libre(c, d["flota_id"], d["vigencia_desde"], d["vigencia_hasta"], excepto)


def crear(usuario: dict, **datos) -> dict:
    with transaccion() as c:
        d = _validar(c, datos)
        _exigir_sin_superposicion(c, d)
        return _poliza(c, _insertar(c, usuario, "polizas", d, "poliza"))


def _editable(c, poliza_id: int) -> dict:
    p = dict(_fila(c, "SELECT * FROM polizas WHERE id=?", (poliza_id,), "esa póliza"))
    if p["anulada"]:
        raise ErrorDeNegocio(f"La póliza {p['numero']} está anulada: no se modifica.")
    return p


def actualizar(usuario: dict, poliza_id: int, **datos) -> dict:
    with transaccion() as c:
        actual = _editable(c, poliza_id)
        if actual["vehiculo_id"] and datos.get("cliente_id") in (None, ""):
            # sin decir otro, el asegurado sigue siendo el que era (no el dueño de hoy, si el vehículo se vendió)
            datos = {**datos, "cliente_id": actual["cliente_id"]}
        d = _validar(c, datos, actual)
        pagadas = c.execute("SELECT count(*) FROM poliza_pagos WHERE poliza_id=?", (poliza_id,)).fetchone()[0]
        if plan_cuotas(d)["total"] < pagadas:
            raise ErrorDeNegocio(f"Ya se pagaron {pagadas} cuotas: el plan no puede quedar con menos.")
        _exigir_sin_superposicion(c, d, excepto=poliza_id)
        _actualizar(c, usuario, "polizas", poliza_id, d, "poliza")
        return _poliza(c, poliza_id)


def _duracion_igual(desde_ant: str, hasta_ant: str, desde: str) -> str:
    """El hasta de la renovación con el mismo plazo: en meses si la anterior iba de un día N a otro día N, si no en días."""
    a, b = date.fromisoformat(desde_ant), date.fromisoformat(hasta_ant)
    if a.day == b.day:
        return _sumar_meses(desde, (b.year - a.year) * 12 + b.month - a.month)
    return date.fromordinal(date.fromisoformat(desde).toordinal() + (b - a).days).isoformat()


def renovar(usuario: dict, poliza_id: int, **datos) -> dict:
    """Póliza NUEVA (número nuevo) encadenada a la anterior, que no se toca. Cubre lo mismo (vehículo, flota, bien o personal);
    por defecto empieza cuando termina la anterior, dura lo mismo y repite compañía, cobertura, zona, medio de pago,
    cuotas y frecuencia. El asegurado por defecto es el dueño actual (si se vendió, la renueva el nuevo)."""
    with transaccion() as c:
        ant = _editable(c, poliza_id)
        nueva = c.execute("SELECT numero FROM polizas WHERE renueva_a_id=? AND anulada=0", (poliza_id,)).fetchone()
        if nueva:
            raise ErrorDeNegocio(f"La póliza {ant['numero']} ya fue renovada por la {nueva['numero']}.")
        base = {k: ant[k] for k in CAMPOS if k not in ("numero", "primer_vencimiento", "notas")}
        base["vigencia_desde"] = ant["vigencia_hasta"]
        if ant["vehiculo_id"]:
            base["cliente_id"] = None
        base.update({k: v for k, v in datos.items() if k in CAMPOS and v not in (None, "")})
        base["vehiculo_id"], base["flota_id"], base["bien"] = ant["vehiculo_id"], ant["flota_id"], ant["bien"]
        if not datos.get("vigencia_hasta"):
            base["vigencia_hasta"] = _duracion_igual(ant["vigencia_desde"], ant["vigencia_hasta"],
                                                     _fecha(base["vigencia_desde"], "la vigencia desde"))
        d = _validar(c, base)
        _exigir_sin_superposicion(c, d)
        nuevo = _insertar(c, usuario, "polizas", {**d, "renueva_a_id": poliza_id, "avisar_cuotas": ant["avisar_cuotas"],
                                                  "modo_aviso_cuotas": ant["modo_aviso_cuotas"]}, "poliza")
        for a in c.execute("SELECT cliente_id, nombre, documento FROM poliza_asegurados WHERE poliza_id=? ORDER BY id",
                           (poliza_id,)).fetchall():   # la renovación asegura a las mismas personas
            _insertar(c, usuario, "poliza_asegurados", {**dict(a), "poliza_id": nuevo}, "poliza", "asegurado_alta", nuevo)
        _registrar(c, usuario, "poliza", poliza_id, "renovada", None, {"renovada_por_id": nuevo, "numero": d["numero"]})
        return _poliza(c, nuevo)


MODOS_AVISO_CUOTAS = {"todas": "todas las cuotas", "ultima": "solo la última cuota"}


def avisa_cada_cuota(p: dict) -> bool:
    """Modo "todas" (el de siempre): cada cuota avisa y se sigue con los pagos cargados."""
    return bool(p["avisar_cuotas"]) and p["modo_aviso_cuotas"] != "ultima"


def avisa_refacturacion(p: dict) -> bool:
    """Modo "ultima" (en pantalla, "solo la refacturación"): SOLO UN AVISO, sin cargar pagos, cada vez que hay que
    refacturar (fechas_refacturacion)."""
    return bool(p["avisar_cuotas"]) and p["modo_aviso_cuotas"] == "ultima"


def fechas_refacturacion(p: dict) -> list[str]:
    """Cuándo hay que refacturar (pasarle al cliente la cuponera del período siguiente), sin mirar pagos ni cantidad de
    cuotas (usuario, 2026-12-10): la refacturación es cada cuántos meses se vuelve a facturar. El aviso cae en el ÚLTIMO
    MES de cada período contado desde la cuota 1 (o desde el inicio de vigencia si no está): trimestral con cuota 1 el
    01/12/26 -> 01/02/27, 01/05/27, 01/08/27… Solo los períodos que siguen dentro de la vigencia (si el siguiente
    empezaría al terminar la póliza, toca renovar y eso lo avisa la vigencia). Mensual es automática y "ninguna" no
    refactura: sin avisos."""
    meses = FRECUENCIAS[p["frecuencia_refacturacion"]]
    if meses < 2:
        return []
    inicio = p["primer_vencimiento"] or p["vigencia_desde"]
    fechas = []
    for k in range(240):
        if _sumar_meses(inicio, (k + 1) * meses) >= p["vigencia_hasta"]:
            break
        fechas.append(_sumar_meses(inicio, k * meses + meses - 1))
    return fechas


def avisar_cuotas(usuario: dict, poliza_id: int, *, activo=None, modo=None) -> dict:
    """La campanita de la tarjeta Cuotas: prende o apaga los avisos de vencimiento de cuota de ESTA póliza (alertas,
    mail y cronograma; opciones.py) y elige el modo: todas las cuotas o solo la última. Lo que no viene no se toca.
    La renovación hereda las dos cosas."""
    if activo is None and modo is None:
        raise ErrorDeNegocio("Falta qué cambiar: prender/apagar los avisos de cuota o el modo.")
    if activo is not None and activo not in (True, False):
        raise ErrorDeNegocio("Los avisos de cuota se prenden (true) o se apagan (false).")
    if modo is not None:
        _opcion(modo, list(MODOS_AVISO_CUOTAS), "el modo de aviso de cuotas")
    with transaccion() as c:
        _editable(c, poliza_id)
        if activo is not None:
            _actualizar(c, usuario, "polizas", poliza_id, {"avisar_cuotas": int(activo)}, "poliza",
                        "avisos_cuotas_on" if activo else "avisos_cuotas_off")
        if modo is not None:
            _actualizar(c, usuario, "polizas", poliza_id, {"modo_aviso_cuotas": modo}, "poliza", "avisos_cuotas_modo")
        return _poliza(c, poliza_id)


def anular(usuario: dict, poliza_id: int, *, motivo) -> dict:
    """Anulada deja de cubrir y no se modifica más; queda registrada (no se borra)."""
    motivo = _texto(motivo, "el motivo de la anulación")
    with transaccion() as c:
        _editable(c, poliza_id)
        _actualizar(c, usuario, "polizas", poliza_id, {"anulada": 1, "motivo_anulacion": motivo}, "poliza", "anulacion")
        return _poliza(c, poliza_id)


def desanular(usuario: dict, poliza_id: int) -> dict:
    """Para una anulada por error (administrador): vuelve a cubrir, si no choca con lo que se cargó mientras tanto."""
    with transaccion() as c:
        p = dict(_fila(c, "SELECT * FROM polizas WHERE id=?", (poliza_id,), "esa póliza"))
        if not p["anulada"]:
            raise ErrorDeNegocio(f"La póliza {p['numero']} no está anulada.")
        if p["renueva_a_id"]:
            otra = c.execute("SELECT numero FROM polizas WHERE renueva_a_id=? AND anulada=0 AND id<>?",
                             (p["renueva_a_id"], poliza_id)).fetchone()
            if otra:
                raise ErrorDeNegocio(f"La póliza que renovaba ya fue renovada por la {otra['numero']}.")
        _exigir_sin_superposicion(c, p, excepto=poliza_id)
        _actualizar(c, usuario, "polizas", poliza_id, {"anulada": 0, "motivo_anulacion": ""}, "poliza", "reactivacion")
        return _poliza(c, poliza_id)


def eliminar(usuario: dict, poliza_id: int) -> None:
    """Solo una cargada por error: sin pagos y sin renovaciones (si no, se anula). Sus adjuntos se borran con ella."""
    with transaccion() as c:
        p = _fila(c, "SELECT * FROM polizas WHERE id=?", (poliza_id,), "esa póliza")
        if c.execute("SELECT 1 FROM poliza_pagos WHERE poliza_id=?", (poliza_id,)).fetchone():
            raise ErrorDeNegocio(f"La póliza {p['numero']} tiene pagos registrados: no se elimina, se anula.")
        if c.execute("SELECT 1 FROM polizas WHERE renueva_a_id=?", (poliza_id,)).fetchone():
            raise ErrorDeNegocio(f"La póliza {p['numero']} tiene una renovación: no se elimina, se anula.")
        archivos = [r["archivo"] for r in c.execute("SELECT archivo FROM poliza_adjuntos WHERE poliza_id=?", (poliza_id,))]
        for a in c.execute("SELECT id FROM poliza_adjuntos WHERE poliza_id=?", (poliza_id,)).fetchall():
            _borrar(c, usuario, "poliza_adjuntos", a["id"], "poliza", "adjunto_eliminado", poliza_id)
        for a in c.execute("SELECT id FROM poliza_asegurados WHERE poliza_id=?", (poliza_id,)).fetchall():
            _borrar(c, usuario, "poliza_asegurados", a["id"], "poliza", "asegurado_baja", poliza_id)
        _borrar(c, usuario, "polizas", poliza_id, "poliza")
    adjuntos.borrar(f"polizas/{poliza_id}", archivos)   # después del commit: si la base falló, los archivos siguen


# ── personas aseguradas (solo en una personal) ──────────────────────────────

def _asegurados(c, poliza_id: int) -> list[dict]:
    """La lista, en el orden en que se cargó. Un cliente del sistema muestra los datos de su ficha (al día)."""
    return [dict(r) for r in c.execute(
        "SELECT a.id, a.cliente_id, coalesce(cl.apellido_nombre, a.nombre) AS nombre, "
        "coalesce(cl.documento, a.documento) AS documento, a.creado_por, a.creado_en "
        "FROM poliza_asegurados a LEFT JOIN clientes cl ON cl.id = a.cliente_id WHERE a.poliza_id=? ORDER BY a.id",
        (poliza_id,))]


def agregar_asegurado(usuario: dict, poliza_id: int, *, cliente_id=None, nombre=None, documento=None) -> list[dict]:
    """Un cliente del sistema (cliente_id) o un tercero (nombre, DNI opcional). Un tercero con el DNI de un cliente
    ya cargado se guarda como ese cliente: la misma persona no queda dos veces con datos distintos."""
    cliente_id = _id(cliente_id, "la persona", obligatorio=False)
    with transaccion() as c:
        p = _editable(c, poliza_id)
        if tipo(p) != "personal":
            raise ErrorDeNegocio("Solo una póliza personal lleva la lista de personas aseguradas.")
        if cliente_id is None:
            documento = _documento(documento, "el documento", largos=(7, 8))
            if documento:
                ya = c.execute("SELECT id FROM clientes WHERE documento=?", (documento,)).fetchone()
                cliente_id = ya["id"] if ya else None
        if cliente_id is not None:
            cl = _fila(c, "SELECT * FROM clientes WHERE id=?", (cliente_id,), "ese cliente")
            fila, quien = {"cliente_id": cliente_id}, cl["apellido_nombre"]
            repetida = c.execute("SELECT 1 FROM poliza_asegurados WHERE poliza_id=? AND cliente_id=?",
                                 (poliza_id, cliente_id)).fetchone()
        else:
            fila = {"nombre": _texto(nombre, "el nombre de la persona"), "documento": documento}
            quien = fila["nombre"]
            repetida = documento and c.execute("SELECT 1 FROM poliza_asegurados WHERE poliza_id=? AND documento=?",
                                               (poliza_id, documento)).fetchone()
        if repetida:
            raise ErrorDeNegocio(f"{quien} ya está en la lista de personas aseguradas.")
        _insertar(c, usuario, "poliza_asegurados", {**fila, "poliza_id": poliza_id}, "poliza", "asegurado_alta", poliza_id)
        return _asegurados(c, poliza_id)


def quitar_asegurado(usuario: dict, poliza_id: int, asegurado_id: int) -> list[dict]:
    """La saca de la lista; el historial de la póliza guarda quién era y quién la quitó."""
    with transaccion() as c:
        _editable(c, poliza_id)
        _fila(c, "SELECT id FROM poliza_asegurados WHERE id=? AND poliza_id=?", (asegurado_id, poliza_id),
              "esa persona en la póliza")
        _borrar(c, usuario, "poliza_asegurados", asegurado_id, "poliza", "asegurado_baja", poliza_id)
        return _asegurados(c, poliza_id)


# ── pagos de cuota ──────────────────────────────────────────────────────────

def proximo_vencimiento_sugerido(p: dict) -> str | None:
    """Lo que registrar_pago pone como vencimiento de la cuota siguiente si el pago no lo dice: el vencimiento que se
    paga + la frecuencia de refacturación. None si no hay cuota por pagar, si la que se paga es la última (no queda
    vencimiento), si no hay frecuencia o si la cuota que se paga no tiene vencimiento cargado. `p` es una póliza
    completada (_completar). La ficha lo muestra antes de pagar; es el MISMO cálculo, no una copia."""
    if p["proxima_cuota"] is None or p["proxima_cuota"] >= p["total_cuotas"]:
        return None
    meses = p["espaciado_cuotas"]   # período / cuotas por período (o, con el criterio viejo, la refacturación)
    if not meses or not p["vencimiento_cuota"]:
        return None
    if p["cuotas_por_periodo"] and p["primer_vencimiento"]:   # del calendario (no encadenado: un 31 no se corre a 28)
        return _sumar_meses(p["primer_vencimiento"], meses * p["proxima_cuota"])
    return _sumar_meses(p["vencimiento_cuota"], meses)


def registrar_pago(usuario: dict, poliza_id: int, *, fecha_pago, nuevo_vencimiento=None, notas="") -> dict:
    """Se carga desde la alerta: el pago de la próxima cuota y el vencimiento de la siguiente. Si no se dice el
    nuevo vencimiento y la póliza tiene frecuencia de refacturación, se calcula sumándola al vencimiento pagado.
    En la última cuota no hay nuevo vencimiento (si viene, se ignora)."""
    fecha_pago = _fecha(fecha_pago, "la fecha de pago")
    nuevo_vencimiento = _fecha(nuevo_vencimiento, "el nuevo vencimiento", obligatorio=False)
    with transaccion() as c:
        p = _poliza(c, poliza_id)
        if p["anulada"]:
            raise ErrorDeNegocio(f"La póliza {p['numero']} está anulada: no se le registran pagos.")
        if p["proxima_cuota"] is None:
            raise ErrorDeNegocio(f"Ya están pagas las {p['total_cuotas']} cuotas de la póliza {p['numero']}.")
        vencido = p["vencimiento_cuota"]
        if p["proxima_cuota"] == p["total_cuotas"]:
            nuevo_vencimiento = None
        else:
            if nuevo_vencimiento is None:
                nuevo_vencimiento = proximo_vencimiento_sugerido(p)
            if nuevo_vencimiento is None:
                raise ErrorDeNegocio(f"Falta el vencimiento de la cuota {p['proxima_cuota'] + 1}.")
            if vencido and nuevo_vencimiento <= vencido:
                raise ErrorDeNegocio(f"El nuevo vencimiento tiene que ser posterior al de la cuota que se paga ({_dmy(vencido)}).")
        pago = {"poliza_id": poliza_id, "numero_cuota": p["proxima_cuota"], "fecha_pago": fecha_pago,
                "vencimiento_pagado": vencido, "nuevo_vencimiento": nuevo_vencimiento,
                "notas": _texto(notas, "", False)}
        _insertar(c, usuario, "poliza_pagos", pago, "poliza", "pago", poliza_id)
        return _poliza(c, poliza_id)


def eliminar_ultimo_pago(usuario: dict, poliza_id: int) -> dict:
    """Para un pago cargado por error (administrador): solo el último, y queda en el historial."""
    with transaccion() as c:
        _editable(c, poliza_id)
        ultimo = c.execute("SELECT id FROM poliza_pagos WHERE poliza_id=? ORDER BY numero_cuota DESC LIMIT 1",
                           (poliza_id,)).fetchone()
        if not ultimo:
            raise ErrorDeNegocio("La póliza no tiene pagos registrados.")
        _borrar(c, usuario, "poliza_pagos", ultimo["id"], "poliza", "pago_eliminado", poliza_id)
        return _poliza(c, poliza_id)


# ── póliza original adjunta (JPG, PNG o PDF) ────────────────────────────────

_ADJ = {"tabla": "poliza_adjuntos", "columna": "poliza_id"}


def _adjunto_activo(c, poliza_id: int) -> dict | None:
    return adjuntos.activo(c, **_ADJ, dueno_id=poliza_id)


def subir_adjunto(usuario: dict, poliza_id: int, *, nombre, datos: bytes) -> dict:
    """Uno activo por póliza: el anterior queda archivado (activo = 0), no se borra."""
    return adjuntos.subir_unico(usuario, **_ADJ, dueno_id=poliza_id, entidad="poliza", accion="adjunto",
                                sub=f"polizas/{poliza_id}", nombre=nombre, datos=datos,
                                permitidos=adjuntos.IMAGENES_Y_PDF, exigir=lambda c: _editable(c, poliza_id))


def baja_adjunto(usuario: dict, adjunto_id: int) -> dict:
    return adjuntos.dar_de_baja(usuario, **_ADJ, adjunto_id=adjunto_id, entidad="poliza", accion="adjunto_baja",
                                que="ese adjunto")


def archivo_adjunto(adjunto_id: int) -> dict:
    return adjuntos.para_bajar(**_ADJ, carpeta_base="polizas", adjunto_id=adjunto_id, que="ese adjunto")
