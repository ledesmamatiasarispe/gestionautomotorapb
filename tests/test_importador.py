"""Importador del Excel (herramientas/importar_excel.py) con un .xlsx SINTÉTICO armado acá: nombres y dominios
inventados, nunca los del Excel real. Mismo formato que el original (docs/consigna.txt punto 2): hoja LA SEGUNDA con
el encabezado en la fila 1 ("DOMINIIO ", "A�O", MARCA Y MODELO juntas, PLAN DE PAGOS) y hoja ATM con la fila 1 vacía
y el encabezado en la 2 (REFACTURACION, FECHA REFACTURACION)."""
import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")

from app import clientes, db, flotas, polizas, servicios as sv, vehiculos  # noqa: E402

_spec = importlib.util.spec_from_file_location("importar_excel", Path(__file__).parent.parent / "herramientas" / "importar_excel.py")
imp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(imp)

HOY = "2026-11-04"
F = datetime   # las fechas llegan de openpyxl como datetime

SEGUNDA = [
    ["ASEGURADO", "POLIZA", "DOMINIIO ", "MARCA Y MODELO", "TIPO", "A�O", "USO ", "ZONA RIESGO", "COBERTURA",
     "VIGENCIA DESDE", "VIGENCIA HASTA", "MEDIO DE PAGO ", "PLAN DE PAGOS ", "MAIL"],
    # 2: póliza con comas, a mitad de plan (3 cuotas en 3 meses: mensual deducida)
    ["PEREZ FICTICIO JUAN", "11,222,333", "aaa-111", "MARCAX MODELO Z 150", "AUTOMOTOR", 2020, "PARTICULAR",
     "ZONA UNO", "TERCEROS", F(2026, 9, 21), F(2026, 12, 21), "CUPONERA", "3 CUOTAS", "Juan@Ejemplo.com"],
    # 3: flota
    ["EMPRESA FICTICIA SA", 44555666, "FLOTA", None, "AUTOMOTOR", None, "COMERCIAL", "ZONA DOS", None,
     F(2026, 10, 7), F(2027, 1, 7), "CBU", "3 CUOTAS", None],
    # 4: dominio inválido
    ["MAL DOMINIO FICTICIO", 5550001, "XX", "MARCAX", "AUTOMOTOR", 2010, "PARTICULAR", "ZONA UNO", "RC",
     F(2026, 9, 1), F(2026, 12, 1), "CBU", "3 CUOTAS", None],
    [None] * 14,   # renglón vacío: se saltea
    # 6: el mismo cliente escrito distinto (acentos, coma, minúsculas), otro vehículo; empieza en el futuro
    ["Pérez Ficticio,  Juan", 77788899, "BB 222 CC", "MARCAY", "AUTOMOTOR", 2021, "PARTICULAR", "ZONA UNO", "RC",
     F(2026, 11, 20), F(2027, 2, 20), "CUPONERA", "3 CUOTAS", None],
]
ATM = [
    [None] * 14,
    ["ASEGURADO", "POLIZA", "DOMINIO", "MARCA", "MODELO", "TIPO", "AÑO", "USO", "ZONA DE RIESGO", "VIGENCIA DESDE",
     "VIGENCIA HASTA", "FECHA REFACTURACION", "REFACTURACION", "MEDIO DE PAGO"],
    # 3: mensual sin fecha de refacturación: anclada en la vigencia desde
    ["GOMEZ FICTICIA ANA", 1234567, "A123BCD", "MARCAZ", "MOD 1 ", "MOTOCICLETA", 2023, "PARTICULAR",
     "LOCALIDAD 1234", F(2026, 4, 29), F(2027, 4, 29), None, "MENSUAL", "TARJETA DE CREDITO VISA"],
    # 4: trimestral con fecha de refacturación (el próximo vencimiento conocido)
    ["SOSA FICTICIO LUIS", 7654321, "216ABC", "MARCAW", "MOD 2", "MOTOCICLETA", 2006, "PARTICULAR",
     "LOCALIDAD 1234", F(2026, 6, 5), F(2027, 6, 5), F(2026, 11, 5), "TRIMESTRAL", "CUPONERA"],
    # 5: fecha que no es fecha
    ["FECHA MAL FICTICIA", 999, "CCC333", "M", "N", "AUTOMOTOR", 2000, "PARTICULAR", "L", "no es fecha",
     F(2027, 1, 1), None, "MENSUAL", "CUPONERA"],
    # 6: refacturación desconocida: entra sin pagos y queda para revisar
    ["RARA FICTICIA EVA", 3330001, "DDD444", "M", "N", "AUTOMOTOR", 2000, "PARTICULAR", "L", F(2026, 1, 10),
     F(2027, 1, 10), None, "QUINCENAL", "CUPONERA"],
]


@pytest.fixture()
def excel(tmp_path):
    libro = openpyxl.Workbook()
    libro.active.title = "LA SEGUNDA"
    for fila in SEGUNDA:
        libro.active.append(fila)
    hoja = libro.create_sheet("ATM")
    for fila in ATM:
        hoja.append(fila)
    ruta = tmp_path / "cartera_ficticia.xlsx"
    libro.save(ruta)
    return ruta


@pytest.fixture()
def en_base(monkeypatch):
    """Para mirar una base con los servicios después de importar."""
    def usar(base):
        monkeypatch.setattr(db, "DB_PATH", Path(base))
    return usar


def _por_fila(rep):
    return {(f["hoja"], f["fila"]): f for f in rep["filas"]}


def test_lee_las_dos_hojas_con_encabezados_en_filas_distintas(excel):
    hojas = {h["hoja"]: h for h in imp.leer_hojas(excel)}
    assert [f["fila"] for f in hojas["LA SEGUNDA"]["filas"]] == [2, 3, 4, 6]       # el renglón vacío no cuenta
    assert [f["fila"] for f in hojas["ATM"]["filas"]] == [3, 4, 5, 6]
    seg = hojas["LA SEGUNDA"]["filas"][0]["datos"]
    assert (seg["dominio"], seg["anio"], seg["uso"], seg["plan"]) == ("aaa-111", 2020, "PARTICULAR", "3 CUOTAS")
    assert hojas["ATM"]["filas"][0]["datos"]["zona"] == "LOCALIDAD 1234"


def test_simulacion_no_escribe_nada(excel, tmp_path, en_base):
    nueva = tmp_path / "no_existe.db"
    rep = imp.importar(excel, nueva, hoy=HOY)
    assert not nueva.exists()                                   # ni siquiera crea la base
    assert sum(f["estado"] == "importada" for f in rep["filas"]) == 6
    # sobre una base existente: no cambia nada ni deja copia de respaldo
    base = tmp_path / "existente.db"
    en_base(base)
    db.inicializar()
    antes = base.read_bytes()
    imp.importar(excel, base, hoy=HOY)
    assert base.read_bytes() == antes
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".db") == ["existente.db"]
    assert clientes.listar(incluir_baja=True) == []


def test_aplicar_importa_con_las_reglas_de_la_app(excel, tmp_path, en_base):
    base = tmp_path / "base.db"
    rep = imp.importar(excel, base, aplicar=True, hoy=HOY)
    filas = _por_fila(rep)
    assert {k: f["estado"] for k, f in filas.items()} == {
        ("LA SEGUNDA", 2): "importada", ("LA SEGUNDA", 3): "importada", ("LA SEGUNDA", 4): "rechazada",
        ("LA SEGUNDA", 6): "importada", ("ATM", 3): "importada", ("ATM", 4): "importada", ("ATM", 5): "rechazada",
        ("ATM", 6): "importada"}
    # rechazadas con el mensaje de la regla de la app
    assert "'XX' no es un dominio válido" in filas[("LA SEGUNDA", 4)]["motivo"]
    assert "no es una fecha" in filas[("ATM", 5)]["motivo"]
    en_base(base)
    # el mismo cliente escrito de dos formas es uno solo; el mail, validado y en minúsculas
    nombres = sorted(c["apellido_nombre"] for c in clientes.listar(incluir_baja=True))
    assert nombres == ["EMPRESA FICTICIA SA", "GOMEZ FICTICIA ANA", "PEREZ FICTICIO JUAN", "RARA FICTICIA EVA",
                       "SOSA FICTICIO LUIS"]
    perez = next(c for c in clientes.listar() if c["apellido_nombre"] == "PEREZ FICTICIO JUAN")
    assert perez["mail"] == "juan@ejemplo.com" and perez["vehiculos"] == 2
    # vehículos: dominio normalizado, marca = primera palabra de MARCA Y MODELO
    v = next(v for v in vehiculos.listar() if v["dominio"] == "AAA111")
    assert (v["marca"], v["modelo"], v["tipo"], v["anio"], v["uso"]) == ("MARCAX", "MODELO Z 150", "AUTOMOTOR", 2020,
                                                                         "PARTICULAR")
    assert next(v for v in vehiculos.listar() if v["dominio"] == "A123BCD")["modelo"] == "MOD 1"
    # pólizas: número normalizado, compañía según la hoja
    pols = {p["numero"]: p for p in polizas.listar(incluir_anuladas=True)}
    assert sorted(pols) == ["11222333", "1234567", "3330001", "44555666", "7654321", "77788899"]
    assert pols["11222333"]["compania"] == "La Segunda" and pols["1234567"]["compania"] == "ATM"
    assert (pols["11222333"]["cobertura"], pols["11222333"]["zona_riesgo"], pols["11222333"]["medio_pago"]) == \
        ("TERCEROS", "ZONA UNO", "CUPONERA")
    # FLOTA: una flota del cliente sin vehículos, y la póliza la cubre
    fl = flotas.ficha(pols["44555666"]["flota_id"])
    assert fl["cliente"] == "EMPRESA FICTICIA SA" and fl["vehiculos"] == [] and pols["44555666"]["vehiculo_id"] is None
    # la auditoría y el historial dicen que fue la importación
    assert pols["11222333"]["creado_por"] == "Importación"
    assert sv.historial("poliza", pols["11222333"]["id"])[0]["usuario"] == "Importación"


def test_cuotas_a_mitad_de_plan(excel, tmp_path, en_base, monkeypatch):
    base = tmp_path / "base.db"
    imp.importar(excel, base, aplicar=True, hoy=HOY)
    en_base(base)
    monkeypatch.setattr(polizas, "_hoy", lambda: HOY)   # el estado ("a_iniciar") se mira el mismo día de la importación
    pols = {p["numero"]: p for p in polizas.listar(incluir_anuladas=True)}
    # La Segunda, 3 cuotas mensuales desde el 21/09: pagas la de septiembre y octubre, queda la de noviembre
    p = polizas.ficha(pols["11222333"]["id"])
    assert (p["frecuencia_refacturacion"], p["cantidad_cuotas"], p["cuota_texto"], p["vencimiento_cuota"]) == \
        ("mensual", 3, "cuota 3 de 3", "2026-11-21")
    assert [(x["numero_cuota"], x["fecha_pago"], x["vencimiento_pagado"], x["nuevo_vencimiento"]) for x in p["pagos"]] == [
        (1, "2026-09-21", "2026-09-21", "2026-10-21"), (2, "2026-10-21", "2026-10-21", "2026-11-21")]
    assert all("importación" in x["notas"] and x["creado_por"] == "Importación" for x in p["pagos"])
    # empieza en el futuro: sin pagos, la cuota 1 vence el día de inicio
    p = pols["77788899"]
    assert (p["cuota_texto"], p["vencimiento_cuota"], p["estado"]) == ("cuota 1 de 3", "2026-11-20", "a_iniciar")
    # ATM mensual sin fecha de refacturación: 12 cuotas desde el 29/04, pagas hasta la de octubre
    p = pols["1234567"]
    assert (p["cantidad_cuotas"], p["cuotas_pagadas"], p["vencimiento_cuota"]) == (12, 7, "2026-11-29")
    # ATM trimestral con FECHA REFACTURACION 05/11: anclada ahí, paga la de agosto, la próxima es esa fecha
    p = polizas.ficha(pols["7654321"]["id"])
    assert (p["cantidad_cuotas"], p["cuotas_pagadas"], p["vencimiento_cuota"]) == (4, 1, "2026-11-05")
    assert p["pagos"][0]["vencimiento_pagado"] == "2026-08-05"
    # refacturación desconocida: sin pagos ni vencimientos, y anotada para revisar (en el reporte y en la póliza)
    p = pols["3330001"]
    assert (p["cuotas_pagadas"], p["vencimiento_cuota"], p["frecuencia_refacturacion"]) == (0, None, "ninguna")
    assert "Revisar las cuotas" in p["notas"] and "QUINCENAL" in p["notas"]


def test_es_idempotente(excel, tmp_path, en_base):
    base = tmp_path / "base.db"
    imp.importar(excel, base, aplicar=True, hoy=HOY)
    en_base(base)
    contar = lambda: (len(clientes.listar(incluir_baja=True)), len(vehiculos.listar(incluir_baja=True)),   # noqa: E731
                      len(flotas.listar(incluir_baja=True)), len(polizas.listar(incluir_anuladas=True)),
                      sum(p["cuotas_pagadas"] for p in polizas.listar(incluir_anuladas=True)))
    antes = contar()
    rep = imp.importar(excel, base, aplicar=True, hoy=HOY)
    assert contar() == antes
    assert {f["estado"] for f in rep["filas"]} == {"existente", "rechazada"}
    assert rep["respaldo"] and Path(rep["respaldo"]).exists()       # con --aplicar sobre una base existente, copia antes
    # la simulación sobre la base ya importada también dice que no haría nada nuevo
    assert {f["estado"] for f in imp.importar(excel, base, hoy=HOY)["filas"]} == {"existente", "rechazada"}


def test_una_fila_que_falla_no_deja_nada_a_medias(excel, tmp_path, en_base):
    """El dominio ya es de otro cliente: la fila se rechaza entera (ni el cliente nuevo queda)."""
    base = tmp_path / "base.db"
    en_base(base)
    db.inicializar()
    u = {"legajo": 1, "nombre": "Administrador"}
    otro = clientes.crear(u, apellido_nombre="Dueño Previo Ficticio")
    vehiculos.crear(u, cliente_id=otro["id"], dominio="AAA111", categoria="M1")
    rep = imp.importar(excel, base, aplicar=True, hoy=HOY)
    fila = _por_fila(rep)[("LA SEGUNDA", 2)]
    assert fila["estado"] == "rechazada" and "ya está cargado como de Dueño Previo Ficticio" in fila["motivo"]
    # la fila 6 es del mismo asegurado y entró: el cliente existe, pero solo con su vehículo de la fila 6
    perez = next(c for c in clientes.listar() if c["apellido_nombre"].startswith("P"))
    assert perez["apellido_nombre"] == "Pérez Ficticio, Juan" and perez["vehiculos"] == 1
    assert "11222333" not in [p["numero"] for p in polizas.listar(incluir_anuladas=True)]


def test_reporte_y_codigo_de_salida(excel, tmp_path, capsys):
    assert imp.main([str(excel), "--db", str(tmp_path / "b.db")]) == 1      # hay rechazadas
    salida = capsys.readouterr().out
    assert "SIMULACIÓN" in salida and "SE CREARÍA" in salida and "RECHAZADAS" in salida and "REVISAR" in salida
    assert "QUINCENAL" in salida and "flota nueva sin vehículos" in salida
    assert not (tmp_path / "b.db").exists()
    assert imp.main([str(tmp_path / "no_hay.xlsx"), "--db", str(tmp_path / "b.db")]) == 2


def test_hoja_sin_compania_o_sin_encabezado(tmp_path):
    libro = openpyxl.Workbook()
    libro.active.title = "OTRA COMPANIA"
    libro.active.append(SEGUNDA[0])
    libro.active.append(SEGUNDA[1])
    libro.create_sheet("NOTAS").append(["algo", "que no es la planilla"])
    ruta = tmp_path / "x.xlsx"
    libro.save(ruta)
    rep = imp.importar(ruta, tmp_path / "b.db", hoy=HOY)
    errores = {h["hoja"]: h["error"] for h in rep["hojas"]}
    assert "no hay una compañía llamada 'OTRA COMPANIA'" in errores["OTRA COMPANIA"]
    assert "encabezado" in errores["NOTAS"] and rep["filas"] == []


@pytest.mark.parametrize("args,esperado", [
    # (desde, hasta, plan, refacturación, fecha refacturación) -> (cuotas, frecuencia, primer venc., pagadas, próximo)
    (("2026-09-21", "2026-12-21", "3 CUOTAS", None, None), (3, "mensual", "2026-09-21", 2, "2026-11-21")),
    (("2026-11-04", "2027-11-04", None, "MENSUAL", None), (12, "mensual", "2026-11-04", 0, "2026-11-04")),  # vence hoy: impaga
    (("2026-07-27", "2026-11-27", None, "CUATRIMESTRAL", None), (1, "cuatrimestral", "2026-07-27", 1, None)),
    (("2026-01-31", "2027-01-31", None, "Trimestral", "2026-10-31"), (4, "trimestral", "2026-01-31", 3, "2026-10-31")),
    (("2026-01-01", "2026-12-01", "1 cuota", None, None), (1, "ninguna", "2026-01-01", 1, None)),
])
def test_planificar_cuotas(args, esperado):
    desde, hasta, plan, refact, fecha = args
    r = imp.planificar_cuotas(desde, hasta, HOY, plan=plan, refacturacion=refact, fecha_refacturacion=fecha)
    assert (r["cantidad_cuotas"], r["frecuencia"], r["primer_vencimiento"], len(r["pagos"]), r["proximo"]) == esperado


@pytest.mark.parametrize("args,motivo", [
    (("2026-01-10", "2027-01-10", "5 CUOTAS", None, None), "no se divide"),
    (("2026-01-10", "2027-01-10", "3 CUOTAS", "MENSUAL", None), "da 12"),
    (("2026-01-10", "2027-01-10", None, "MENSUAL", "2027-03-01"), "fuera de la vigencia"),
    (("2026-01-10", "2027-01-10", "tres", None, None), "no se entiende"),
    (("2026-01-10", "2027-01-10", None, None, None), "sin plan de pagos"),
])
def test_planificar_cuotas_lo_que_no_se_deduce_queda_para_revisar(args, motivo):
    desde, hasta, plan, refact, fecha = args
    r = imp.planificar_cuotas(desde, hasta, HOY, plan=plan, refacturacion=refact, fecha_refacturacion=fecha)
    assert r["pagos"] == [] and r["primer_vencimiento"] is None and motivo in " ".join(r["revisar"])


def test_fecha_de_refacturacion_vencida_registra_lo_anterior_y_avisa():
    r = imp.planificar_cuotas("2026-01-10", "2027-01-10", HOY, refacturacion="MENSUAL", fecha_refacturacion="2026-09-10")
    assert (len(r["pagos"]), r["proximo"]) == (8, "2026-09-10") and "ya pasó" in r["revisar"][0]
