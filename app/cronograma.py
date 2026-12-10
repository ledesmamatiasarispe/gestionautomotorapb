"""Cronograma: qué vence cada día de un mes (o cada mes de un año). Pantalla de calendario, solo lectura.

Eventos:
  vigencia       fin de vigencia (vigencia_hasta) de cada póliza no anulada, renovada o no (estado lo dice).
  cuota          - las ya pagadas, en el vencimiento que saldaron (pagada = true, con su fecha_pago);
                 - la próxima impaga, en su vencimiento real (vencimiento_cuota de la póliza);
                 - las siguientes, PROYECTADAS con la frecuencia de refacturación de la póliza (estimada = true):
                   vencimiento real + frecuencia * i, sin pasar de cantidad_cuotas ni llegar a vigencia_hasta.
                   Sin frecuencia, o sin un vencimiento real del que partir, no se proyecta (no hay de dónde).
                 Las estimadas son solo para planificar: el vencimiento cierto lo define cada pago al cargarse.
  documentacion  vencimiento de cada documento activo (estado dice si ya se renovó).

proyectar_cuotas() es PURA (la prueba tests/test_cronograma.py sin base). eventos() junta los datos.
"""
import calendar
from datetime import date

from . import documentacion, polizas
from .db import transaccion
from .servicios import _hoy, _numero

TIPOS = ("vigencia", "cuota", "documentacion")


def proyectar_cuotas(proxima: int, total: int, vencimiento: str, meses: int, vigencia_hasta: str,
                     limite: str | None = None) -> list[tuple[int, str, bool]]:
    """[(número de cuota, fecha, estimada)] desde la próxima impaga. Cada estimada se calcula desde el vencimiento
    real (no encadenada: un 31 no se va corriendo a 28), hasta la última cuota y antes de vigencia_hasta.
    `limite`: no calcular más allá de esa fecha (el fin del período que se mira)."""
    cuotas = [(proxima, vencimiento, False)]
    if meses:
        for i in range(1, total - proxima + 1):
            fecha = polizas._sumar_meses(vencimiento, meses * i)
            if fecha >= vigencia_hasta or (limite and fecha > limite):
                break
            cuotas.append((proxima + i, fecha, True))
    return cuotas


def _evento(tipo, fecha, texto, entidad, entidad_id, **extra) -> dict:
    base = {"tipo": tipo, "fecha": fecha, "texto": texto, "entidad": entidad, "entidad_id": entidad_id,
            "estimada": False, "pagada": False, "fecha_pago": None, "numero_cuota": None, "estado": None,
            "poliza_id": None, "documento_id": None, "vehiculo_id": None, "flota_id": None, "cliente_id": None,
            "dominio": None, "cliente": None}
    return {**base, **extra}


def _de_poliza(p: dict) -> dict:
    return {"poliza_id": p["id"], "vehiculo_id": p["vehiculo_id"], "flota_id": p["flota_id"], "cliente_id": p["cliente_id"],
            "dominio": p["dominio"], "cliente": p["cliente"], "estado": p["estado"]}


def _quien(p: dict) -> str:
    return f"póliza {p['numero']} de {p['compania']} ({polizas.que_cubre(p)}, {p['cliente']})"


def _eventos(c, desde: str, hasta: str) -> list[dict]:
    """Todos los eventos con fecha en [desde, hasta] (las dos inclusive)."""
    pols = [p for p in polizas._listar(c) if not p["anulada"]]
    ev = []
    for p in pols:
        if desde <= p["vigencia_hasta"] <= hasta:
            ev.append(_evento("vigencia", p["vigencia_hasta"], f"Fin de vigencia: {_quien(p)}", "poliza", p["id"],
                              **_de_poliza(p)))
        ultima = p["vencimiento_ultima_cuota"]
        if polizas.avisa_ultima_cuota(p) and ultima and desde <= ultima <= hasta:   # solo un aviso, sin pagos
            ev.append(_evento("cuota", ultima, f"Última cuota ({p['cantidad_cuotas']} de {p['cantidad_cuotas']}), avisarle al "
                              f"cliente: {_quien(p)}", "poliza", p["id"], numero_cuota=p["cantidad_cuotas"], solo_aviso=True,
                              **_de_poliza(p)))
        if polizas.avisa_cada_cuota(p) and p["proxima_cuota"] and p["vencimiento_cuota"]:   # la campanita (opciones.py)
            for n, fecha, estimada in proyectar_cuotas(p["proxima_cuota"], p["cantidad_cuotas"], p["vencimiento_cuota"],
                                                       polizas.FRECUENCIAS[p["frecuencia_refacturacion"]],
                                                       p["vigencia_hasta"], hasta):
                if desde <= fecha <= hasta:
                    ev.append(_evento("cuota", fecha, f"Cuota {n} de {p['cantidad_cuotas']}{' (estimada)' if estimada else ''}: "
                                      f"{_quien(p)}", "poliza", p["id"], estimada=estimada, numero_cuota=n, **_de_poliza(p)))
    por_id = {p["id"]: p for p in pols}
    pagos = c.execute("SELECT * FROM poliza_pagos WHERE vencimiento_pagado BETWEEN ? AND ?", (desde, hasta)).fetchall()
    for pago in pagos:
        p = por_id.get(pago["poliza_id"])
        if p and polizas.avisa_cada_cuota(p):
            ev.append(_evento("cuota", pago["vencimiento_pagado"], f"Cuota {pago['numero_cuota']} de {p['cantidad_cuotas']} "
                              f"(pagada el {polizas._dmy(pago['fecha_pago'])}): {_quien(p)}", "poliza", p["id"], pagada=True,
                              fecha_pago=pago["fecha_pago"], numero_cuota=pago["numero_cuota"], **_de_poliza(p)))
    for d in documentacion._listar(c, "d.activo = 1 AND d.vencimiento BETWEEN ? AND ?", (desde, hasta)):
        ev.append(_evento("documentacion", d["vencimiento"], f"Vence {d['tipo']} de {d['titular']}", "documento", d["id"],
                          documento_id=d["id"], vehiculo_id=d["vehiculo_id"], cliente_id=d["cliente_id"],
                          dominio=d["dominio"], cliente=d["cliente"], estado=d["estado"]))
    return sorted(ev, key=lambda e: (e["fecha"], TIPOS.index(e["tipo"]), e["texto"]))


def eventos(*, anio=None, mes=None) -> dict:
    """Con mes: los eventos de ese mes agrupados por día (por_dia). Sin mes: los del año agrupados por mes (por_mes,
    claves "1" a "12", todas presentes)."""
    anio = _numero(anio, "el año", entero=True, minimo=2000, maximo=2100) or date.fromisoformat(_hoy()).year
    mes = _numero(mes, "el mes", entero=True, minimo=1, maximo=12)
    if mes:
        desde, hasta = date(anio, mes, 1).isoformat(), date(anio, mes, calendar.monthrange(anio, mes)[1]).isoformat()
    else:
        desde, hasta = f"{anio}-01-01", f"{anio}-12-31"
    with transaccion() as c:
        ev = _eventos(c, desde, hasta)
    r = {"anio": anio, "mes": mes, "desde": desde, "hasta": hasta, "eventos": ev}
    if mes:
        r["por_dia"] = {}
        for e in ev:
            r["por_dia"].setdefault(e["fecha"], []).append(e)
    else:
        r["por_mes"] = {str(m): [e for e in ev if int(e["fecha"][5:7]) == m] for m in range(1, 13)}
    return r
