"""Pólizas: número normalizado, superposición (directa y vía flota), renovación encadenada, estado, cuotas,
"asegurado por", "sin seguro vigente" y la póliza original adjunta."""
import sqlite3
from datetime import date

import pytest

from app import polizas, servicios as sv
from tests.ayudas import EXE, JPG, PDF, cliente, compania, dias, error, flota, ok, poliza, usuario_comun, vehiculo
from tests.test_api import api  # noqa: F401


@pytest.mark.parametrize("entrada,esperado", [("12,345,678", "12345678"), (12345678, "12345678"),
                                              (12345678.0, "12345678"), (" 00-123.456 ", "123456")])
def test_numero_de_poliza_normalizado(entrada, esperado):
    assert polizas.normalizar_numero(entrada) == esperado


def test_numero_vacio():
    for malo in ("", None, "abc", "000"):
        with pytest.raises(sv.ErrorDeNegocio, match="número de póliza"):
            polizas.normalizar_numero(malo)


def test_alta_y_validaciones(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    fl = flota(api, cl["id"])
    assert "personal es de un cliente" in error(poliza(api, "1"))   # sin vehículo ni flota: personal, pide el asegurado
    assert "un vehículo o una flota" in error(poliza(api, "1", vehiculo_id=v["id"], flota_id=fl["id"]))
    assert "posterior" in error(poliza(api, "1", desde="2026-05-01", hasta="2026-05-01", vehiculo_id=v["id"]))
    assert "cuotas" in error(poliza(api, "1", vehiculo_id=v["id"], cantidad_cuotas=0))
    assert "frecuencia" in error(poliza(api, "1", vehiculo_id=v["id"], frecuencia_refacturacion="quincenal"))
    p = ok(poliza(api, "12,345,678", vehiculo_id=v["id"], cantidad_cuotas="3", frecuencia_refacturacion="Mensual",
                  cobertura="TERCEROS", zona_riesgo="ZONA INVENTADA 1234", medio_pago="CUPONERA"))
    assert (p["numero"], p["cliente_id"], p["cantidad_cuotas"], p["frecuencia_refacturacion"]) == ("12345678", cl["id"], 3, "mensual")
    assert p["compania"] == "La Segunda" and p["dominio"] == "AAA123"
    # mismo número en la misma compañía: no; en otra compañía, sí
    assert "Ya existe la póliza 12345678" in error(poliza(api, "12345678", desde="2030-01-01", hasta="2031-01-01",
                                                          vehiculo_id=v["id"]))
    otro = vehiculo(api, "BBB222", cl["id"])
    ok(poliza(api, "12345678", compania_id=compania(api, "ATM"), vehiculo_id=otro["id"]))
    # la póliza de flota es del dueño de la flota
    beto = cliente(api, "Beto Ficticio")
    assert "dueño de la flota" in error(poliza(api, "9", flota_id=fl["id"], cliente_id=beto["id"]))
    assert ok(poliza(api, "9", flota_id=fl["id"]))["cliente_id"] == cl["id"]


def test_superposicion_directa(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    ok(poliza(api, "100", desde="2026-01-01", hasta="2026-07-01", vehiculo_id=v["id"]))
    msg = error(poliza(api, "200", desde="2026-06-30", hasta="2026-12-01", compania_id=compania(api, "ATM"), vehiculo_id=v["id"]))
    assert "ya está cubierto del 01/01/2026 al 01/07/2026 por la póliza 100 de La Segunda" in msg
    assert "ya está cubierto" in error(poliza(api, "200", desde="2025-01-01", hasta="2027-01-01", vehiculo_id=v["id"]))
    # empieza justo cuando termina la otra: no choca
    ok(poliza(api, "200", desde="2026-07-01", hasta="2027-01-01", vehiculo_id=v["id"]))
    # editar una para que se superponga con la otra, tampoco
    p100 = next(p for p in ok(api.get("/api/polizas")) if p["numero"] == "100")
    datos = {k: p100[k] for k in polizas.CAMPOS}
    assert "ya está cubierto" in error(api.put(f"/api/polizas/{p100['id']}", json={**datos, "vigencia_hasta": "2026-08-01"}))
    ok(api.put(f"/api/polizas/{p100['id']}", json={**datos, "cobertura": "RC"}))   # editarse a sí misma no choca


def test_superposicion_via_flota(api):
    ana = cliente(api, "Ana Ficticia")
    fl = flota(api, ana["id"])
    asegurado = vehiculo(api, "AAA111", ana["id"], desde="2025-01-01")
    ok(poliza(api, "1", desde="2026-01-01", hasta="2027-01-01", vehiculo_id=asegurado["id"]))
    # 1) una póliza de flota no puede cubrir a un miembro que ya tiene póliza propia en esas fechas
    ok(api.post(f"/api/flotas/{fl['id']}/vehiculos", json={"vehiculo_id": asegurado["id"], "desde": "2025-06-01"}))
    msg = error(poliza(api, "2", desde="2026-06-01", hasta="2027-06-01", flota_id=fl["id"]))
    assert "AAA111 ya está cubierto" in msg and "póliza 1" in msg
    # 2) ni dos pólizas para la misma flota
    ok(api.post(f"/api/flotas/{fl['id']}/vehiculos/{asegurado['id']}/quitar", json={"fecha": "2025-12-01"}))
    ok(poliza(api, "2", desde="2026-06-01", hasta="2027-06-01", flota_id=fl["id"]))
    assert "La flota ya está cubierta" in error(poliza(api, "3", desde="2027-01-01", hasta="2028-01-01", flota_id=fl["id"]))
    # 3) un vehículo con póliza propia no entra a una flota asegurada si las fechas se pisan
    assert "AAA111 ya está cubierto" in error(api.post(f"/api/flotas/{fl['id']}/vehiculos",
                                                       json={"vehiculo_id": asegurado["id"], "desde": "2026-08-01"}))
    # ...pero sí cuando su póliza propia ya terminó
    ok(api.post(f"/api/flotas/{fl['id']}/vehiculos", json={"vehiculo_id": asegurado["id"], "desde": "2027-01-01"}))
    # 4) un miembro de la flota asegurada no puede sacar póliza propia que se pise
    assert "vía la flota 'Reparto'" in error(poliza(api, "4", desde="2027-03-01", hasta="2028-03-01",
                                                    vehiculo_id=asegurado["id"]))
    # 5) alta desde la flota: el vehículo nuevo entra cubierto, sin choque
    nuevo = ok(api.post(f"/api/flotas/{fl['id']}/vehiculos/nuevo", json={"categoria": "N1", "dominio": "AA222BB", "desde": "2026-06-01"}))
    cubiertos = ok(api.get(f"/api/polizas/{nuevo['polizas'][0]['id']}"))["vehiculos_cubiertos"]
    assert [(x["dominio"], x["desde"], x["hasta"]) for x in cubiertos] == [
        ("AA222BB", "2026-06-01", "2027-06-01"), ("AAA111", "2027-01-01", "2027-06-01")]


def test_renovacion_encadenada(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    ok(api.patch("/api/opciones", json={"aviso_vigencia": 30}))   # por_vencer con 20 días (15 de fábrica)
    ant = ok(poliza(api, "100", desde=dias(-300), hasta=dias(20), vehiculo_id=v["id"], cobertura="TERCEROS",
                    cantidad_cuotas=3, frecuencia_refacturacion="trimestral"))
    assert ant["estado"] == "por_vencer"
    assert "número de póliza" in error(api.post(f"/api/polizas/{ant['id']}/renovar", json={}))
    nueva = ok(api.post(f"/api/polizas/{ant['id']}/renovar", json={"numero": "101"}))
    assert (nueva["vigencia_desde"], nueva["renueva_a_id"], nueva["cobertura"], nueva["cantidad_cuotas"]) == (
        dias(20), ant["id"], "TERCEROS", 3)
    assert nueva["vigencia_hasta"] == dias(340) and nueva["estado"] == "a_iniciar"
    vieja = ok(api.get(f"/api/polizas/{ant['id']}"))
    assert vieja["estado"] == "renovada" and vieja["renovada_por_id"] == nueva["id"] and vieja["numero"] == "100"
    assert [p["numero"] for p in ok(api.get(f"/api/polizas/{nueva['id']}"))["cadena"]] == ["100", "101"]
    assert "ya fue renovada por la 101" in error(api.post(f"/api/polizas/{ant['id']}/renovar", json={"numero": "102"}))
    # hoy sigue asegurado por la vieja (la nueva arranca cuando termina)
    assert ok(api.get(f"/api/vehiculos/{v['id']}"))["asegurado_por"]["numero"] == "100"
    assert [h["accion"] for h in vieja["historial"]][0] == "renovada"


def test_renovar_despues_de_una_venta_la_toma_el_nuevo_duenio(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    v = vehiculo(api, "AAA123", ana["id"], desde="2025-01-01")
    ant = ok(poliza(api, "100", desde="2025-01-01", hasta="2026-01-01", vehiculo_id=v["id"]))
    ok(api.post(f"/api/vehiculos/{v['id']}/venta", json={"cliente_id": beto["id"], "fecha": "2025-12-01"}))
    nueva = ok(api.post(f"/api/polizas/{ant['id']}/renovar", json={"numero": "200", "compania_id": compania(api, "ATM")}))
    assert (nueva["cliente_id"], nueva["compania"], nueva["vigencia_hasta"]) == (beto["id"], "ATM", "2027-01-01")
    vieja = ok(api.get(f"/api/polizas/{ant['id']}"))
    assert vieja["cliente_id"] == ana["id"]   # la vieja sigue siendo de Ana
    # editarla sin decir el asegurado no se lo pasa al dueño nuevo
    datos = {k: vieja[k] for k in polizas.CAMPOS if k != "cliente_id"}
    assert ok(api.put(f"/api/polizas/{ant['id']}", json={**datos, "cobertura": "RC"}))["cliente_id"] == ana["id"]


def test_estados(api):
    cl = cliente(api)
    e = {}
    for i, (desde, hasta) in enumerate([(-10, 300), (-300, 10), (-400, -1), (5, 400)]):
        v = vehiculo(api, f"AAA10{i}", cl["id"])
        e[i] = ok(poliza(api, str(10 + i), desde=dias(desde), hasta=dias(hasta), vehiculo_id=v["id"]))["estado"]
    assert e == {0: "vigente", 1: "por_vencer", 2: "vencida", 3: "a_iniciar"}
    v = vehiculo(api, "AAA200", cl["id"])
    p = ok(poliza(api, "50", desde=dias(-10), hasta=dias(300), vehiculo_id=v["id"]))
    assert "motivo" in error(api.post(f"/api/polizas/{p['id']}/anular", json={}))
    an = ok(api.post(f"/api/polizas/{p['id']}/anular", json={"motivo": "cargada dos veces"}))
    assert an["estado"] == "anulada" and an["motivo_anulacion"] == "cargada dos veces"
    assert "anulada: no se modifica" in error(api.put(f"/api/polizas/{p['id']}", json={}))
    assert [x["numero"] for x in ok(api.get("/api/polizas?estado=por_vencer"))] == ["11"]
    assert "50" not in [x["numero"] for x in ok(api.get("/api/polizas"))]
    assert "50" in [x["numero"] for x in ok(api.get("/api/polizas?incluir_anuladas=true"))]
    assert "elegir una de" in error(api.get("/api/polizas?estado=rara"))


def test_anulada_libera_la_cobertura_y_reactivarla_revalida(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    p1 = ok(poliza(api, "1", vehiculo_id=v["id"]))
    h = usuario_comun(api)
    ok(api.post(f"/api/polizas/{p1['id']}/anular", json={"motivo": "error"}, headers=h))
    ok(poliza(api, "2", vehiculo_id=v["id"]))
    assert api.post(f"/api/polizas/{p1['id']}/desanular", headers=h).status_code == 403
    assert "ya está cubierto" in error(api.post(f"/api/polizas/{p1['id']}/desanular"))


def test_asegurado_por_y_sin_seguro(api):
    ana = cliente(api, "Ana Ficticia")
    directo = vehiculo(api, "AAA111", ana["id"])
    en_flota = vehiculo(api, "AAA222", ana["id"], desde=dias(-100))
    vehiculo(api, "AAA333", ana["id"])
    fl = flota(api, ana["id"])
    ok(api.post(f"/api/flotas/{fl['id']}/vehiculos", json={"vehiculo_id": en_flota["id"], "desde": dias(-50)}))
    ok(poliza(api, "1", desde=dias(-10), hasta=dias(300), vehiculo_id=directo["id"]))
    pf = ok(poliza(api, "2", desde=dias(-10), hasta=dias(300), flota_id=fl["id"], compania_id=compania(api, "ATM")))
    ok(api.post(f"/api/polizas/{pf['id']}/adjunto", files={"archivo": ("poliza.pdf", PDF, "application/pdf")}))
    f = ok(api.get(f"/api/vehiculos/{en_flota['id']}"))
    assert (f["asegurado_por"]["compania"], f["asegurado_por"]["flota"]) == ("ATM", "Reparto")
    assert f["poliza_vigente_adjunto"]["tipo"] == "application/pdf" and f["sin_seguro_vigente"] is False
    assert ok(api.get(f"/api/vehiculos/{directo['id']}"))["asegurado_por"]["compania"] == "La Segunda"
    assert [x["dominio"] for x in ok(api.get("/api/vehiculos?sin_seguro=true"))] == ["AAA333"]
    assert ok(api.get(f"/api/flotas/{fl['id']}"))["asegurada_por"]["compania"] == "ATM"
    atm = ok(api.get(f"/api/companias/{compania(api, 'ATM')}"))
    assert [d["dominio"] for d in atm["dominios_asegurados"]] == ["AAA222"]
    # sale de la flota: queda sin seguro desde ese día
    ok(api.post(f"/api/flotas/{fl['id']}/vehiculos/{en_flota['id']}/quitar", json={"fecha": dias(0)}))
    assert sorted(x["dominio"] for x in ok(api.get("/api/vehiculos?sin_seguro=true"))) == ["AAA222", "AAA333"]


def test_pagos_de_cuota(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    p = ok(poliza(api, "1", vehiculo_id=v["id"], cantidad_cuotas=3, frecuencia_refacturacion="mensual",
                  primer_vencimiento="2026-01-10"))
    assert (p["cuota_texto"], p["vencimiento_cuota"]) == ("cuota 1 de 3", "2026-01-10")
    p = ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-01-08"}))   # sugiere +1 mes
    assert (p["cuota_texto"], p["vencimiento_cuota"]) == ("cuota 2 de 3", "2026-02-10")
    assert "posterior" in error(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-02-01",
                                                                                 "nuevo_vencimiento": "2026-02-10"}))
    p = ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-02-09", "nuevo_vencimiento": "2026-03-15"}))
    assert p["vencimiento_cuota"] == "2026-03-15"
    p = ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-03-14", "nuevo_vencimiento": "2026-04-15"}))
    assert (p["proxima_cuota"], p["vencimiento_cuota"], p["cuota_texto"]) == (None, None, "3 de 3 pagas")
    assert "Ya están pagas las 3 cuotas" in error(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-04-01"}))
    ficha = ok(api.get(f"/api/polizas/{p['id']}"))
    assert [(x["numero_cuota"], x["vencimiento_pagado"], x["nuevo_vencimiento"]) for x in ficha["pagos"]] == [
        (1, "2026-01-10", "2026-02-10"), (2, "2026-02-10", "2026-03-15"), (3, "2026-03-15", None)]
    assert [h["accion"] for h in ficha["historial"]].count("pago") == 3
    datos = {k: ficha[k] for k in polizas.CAMPOS}
    assert "no puede quedar con menos" in error(api.put(f"/api/polizas/{p['id']}", json={**datos, "cantidad_cuotas": 2}))
    h = usuario_comun(api)
    assert api.delete(f"/api/polizas/{p['id']}/pagos/ultimo", headers=h).status_code == 403
    assert ok(api.delete(f"/api/polizas/{p['id']}/pagos/ultimo"))["cuota_texto"] == "cuota 3 de 3"
    assert "tiene pagos" in error(api.delete(f"/api/polizas/{p['id']}"))


def test_proximo_vencimiento_sugerido_es_el_que_pone_el_pago(api):
    """Cuotas por refacturación (usuario): trimestral en 3 cuotas = una por mes, repetidas cada trimestre durante toda
    la vigencia; en 1 cuota = una cada 3 meses. La sugerencia sale del calendario desde la cuota 1 (no encadenada)."""
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    p = ok(poliza(api, "1", vehiculo_id=v["id"], cantidad_cuotas=3, frecuencia_refacturacion="trimestral",
                  primer_vencimiento="2026-01-31"))   # vigencia 2026-01-01 a 2027-01-01
    ficha = ok(api.get(f"/api/polizas/{p['id']}"))
    assert (ficha["total_cuotas"], ficha["espaciado_cuotas"], ficha["cuota_texto"]) == (12, 1, "cuota 1 de 3 (período 1 de 4)")
    assert ficha["proximo_vencimiento_sugerido"] == "2026-02-28"   # fin de mes recortado, como el pago
    p = ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-01-30"}))
    assert p["vencimiento_cuota"] == ficha["proximo_vencimiento_sugerido"]
    assert ok(api.get(f"/api/polizas/{p['id']}"))["proximo_vencimiento_sugerido"] == "2026-03-31"   # no se corre a 28
    ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-02-27"}))
    p = ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-03-30"}))
    assert (p["cuota_texto"], p["vencimiento_cuota"]) == ("cuota 1 de 3 (período 2 de 4)", "2026-04-30")
    # trimestral en 1 sola cuota: una cada 3 meses
    uno = ok(poliza(api, "4", desde="2034-01-01", hasta="2035-01-01", vehiculo_id=v["id"], cantidad_cuotas=1,
                    frecuencia_refacturacion="trimestral", primer_vencimiento="2034-01-10"))
    uno = ok(api.get(f"/api/polizas/{uno['id']}"))
    assert (uno["total_cuotas"], uno["cuota_texto"], uno["proximo_vencimiento_sugerido"]) == (4, "cuota 1 de 1 (período 1 de 4)", "2034-04-10")
    # criterio viejo (lo que no encaja, como el Excel: mensual en 3 cuotas): 3 en total, una por mes; la última sin próxima
    viejo = ok(poliza(api, "5", desde="2036-01-01", hasta="2037-01-01", vehiculo_id=v["id"], cantidad_cuotas=3,
                      frecuencia_refacturacion="mensual", primer_vencimiento="2036-01-10"))
    viejo = ok(api.get(f"/api/polizas/{viejo['id']}"))
    assert (viejo["total_cuotas"], viejo["cuotas_por_periodo"], viejo["cuota_texto"], viejo["proximo_vencimiento_sugerido"]) == \
        (3, None, "cuota 1 de 3", "2036-02-10")
    ok(api.post(f"/api/polizas/{viejo['id']}/pagos", json={"fecha_pago": "2036-01-10"}))
    ok(api.post(f"/api/polizas/{viejo['id']}/pagos", json={"fecha_pago": "2036-02-10"}))
    assert ok(api.get(f"/api/polizas/{viejo['id']}"))["proximo_vencimiento_sugerido"] is None   # la próxima es la última
    # sin frecuencia, o sin vencimiento cargado de la cuota que se paga: null
    sin_frec = ok(poliza(api, "2", desde="2030-01-01", hasta="2031-01-01", vehiculo_id=v["id"], cantidad_cuotas=2,
                         primer_vencimiento="2030-01-10"))
    assert ok(api.get(f"/api/polizas/{sin_frec['id']}"))["proximo_vencimiento_sugerido"] is None
    sin_venc = ok(poliza(api, "3", desde="2032-01-01", hasta="2033-01-01", vehiculo_id=v["id"], cantidad_cuotas=2,
                         frecuencia_refacturacion="mensual"))
    assert ok(api.get(f"/api/polizas/{sin_venc['id']}"))["proximo_vencimiento_sugerido"] is None


def test_pago_sin_frecuencia_pide_el_vencimiento(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    p = ok(poliza(api, "1", vehiculo_id=v["id"], cantidad_cuotas=2))
    assert "Falta el vencimiento de la cuota 2" in error(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-01-05"}))
    assert "fecha de pago" in error(api.post(f"/api/polizas/{p['id']}/pagos", json={}))


def test_adjunto_de_la_poliza(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    p = ok(poliza(api, "1", desde=dias(-5), hasta=dias(200), vehiculo_id=v["id"]))
    url = f"/api/polizas/{p['id']}/adjunto"
    assert "no es un .pdf válido" in error(api.post(url, files={"archivo": ("p.pdf", EXE, "application/pdf")}))
    assert "no admitido" in error(api.post(url, files={"archivo": ("p.docx", PDF, "application/pdf")}))
    a1 = ok(api.post(url, files={"archivo": ("poliza.jpg", JPG, "image/jpeg")}))
    a2 = ok(api.post(url, files={"archivo": ("poliza.pdf", PDF, "application/pdf")}))
    f = ok(api.get(f"/api/polizas/{p['id']}"))
    assert f["adjunto"]["id"] == a2["id"] and [x["id"] for x in f["adjuntos_anteriores"]] == [a1["id"]]
    r = api.get(f"/api/poliza-adjuntos/{a2['id']}")
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert ok(api.get(f"/api/vehiculos/{v['id']}"))["poliza_vigente_adjunto"]["id"] == a2["id"]
    ok(api.post(f"/api/poliza-adjuntos/{a2['id']}/baja"))
    assert ok(api.get(f"/api/polizas/{p['id']}"))["adjunto"] is None


def test_eliminar_poliza_solo_admin(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    p = ok(poliza(api, "1", vehiculo_id=v["id"]))
    ok(api.post(f"/api/polizas/{p['id']}/adjunto", files={"archivo": ("poliza.pdf", PDF, "application/pdf")}))
    ok(api.post(f"/api/polizas/{p['id']}/renovar", json={"numero": "2"}))
    h = usuario_comun(api)
    assert api.delete(f"/api/polizas/{p['id']}", headers=h).status_code == 403
    assert "tiene una renovación" in error(api.delete(f"/api/polizas/{p['id']}"))
    otra = ok(poliza(api, "3", desde="2030-01-01", hasta="2031-01-01", vehiculo_id=v["id"]))
    ok(api.delete(f"/api/polizas/{otra['id']}"))
    assert error(api.get(f"/api/polizas/{otra['id']}"), 404)
    assert ok(api.get(f"/api/historial/poliza/{otra['id']}"))[0]["accion"] == "eliminacion"
    # el usuario común carga, edita, renueva y paga
    p4 = ok(api.post("/api/polizas", json={"compania_id": compania(api), "numero": "4", "vigencia_desde": "2040-01-01",
                                           "vigencia_hasta": "2041-01-01", "vehiculo_id": v["id"]}, headers=h))
    assert p4["creado_por"] == "Usuario 50"
    p4 = ok(api.post(f"/api/polizas/{p4['id']}/pagos", json={"fecha_pago": "2040-01-02"}, headers=h))
    assert p4["cuota_texto"] == "1 de 1 pagas"


def test_poliza_personal(api):
    """Sin vehículo ni flota: la póliza es del cliente (vida, hogar...). Puede tener varias a la vez y no lo cuentan
    como seguro de ningún vehículo."""
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    vida = ok(poliza(api, "500", cliente_id=cl["id"], cobertura="VIDA", cantidad_cuotas=12, frecuencia_refacturacion="mensual"))
    assert (vida["tipo"], vida["cliente_id"], vida["vehiculo_id"], vida["flota_id"]) == ("personal", cl["id"], None, None)
    ok(poliza(api, "501", cliente_id=cl["id"], cobertura="HOGAR"))   # mismas fechas: no choca con la otra personal
    ok(poliza(api, "502", vehiculo_id=v["id"]))                      # ni con la del vehículo
    assert ok(api.get(f"/api/vehiculos/{v['id']}"))["asegurado_por"]["numero"] == "502"
    ficha = ok(api.get(f"/api/polizas/{vida['id']}"))
    assert ficha["vehiculos_cubiertos"] == []
    assert {p["numero"] for p in ok(api.get(f"/api/clientes/{cl['id']}"))["polizas"]} == {"500", "501", "502"}
    assert [p["numero"] for p in ok(api.get("/api/polizas?q=hogar"))] == ["501"]
    # renovar: sigue siendo personal y del mismo cliente
    nueva = ok(api.post(f"/api/polizas/{vida['id']}/renovar", json={"numero": "600"}))
    assert (nueva["tipo"], nueva["cliente_id"], nueva["cobertura"], nueva["vigencia_desde"]) == ("personal", cl["id"], "VIDA", "2027-01-01")
    # editar sin vehículo ni flota la deja personal; el asegurado sigue siendo obligatorio
    datos = {k: ficha[k] for k in polizas.CAMPOS}
    assert ok(api.put(f"/api/polizas/{vida['id']}", json={**datos, "notas": "x"}))["tipo"] == "personal"
    assert "personal es de un cliente" in error(api.put(f"/api/polizas/{vida['id']}", json={**datos, "cliente_id": None}))


def test_poliza_personal_en_alertas_y_cronograma(api):
    cl = cliente(api, "Gómez Ficticio, Ana")
    p = ok(poliza(api, "700", desde=dias(-360), hasta=dias(5), cliente_id=cl["id"], cobertura="VIDA"))
    alerta = next(a for a in ok(api.get("/api/alertas")) if a["poliza_id"] == p["id"])
    assert "(personal: VIDA, Gómez Ficticio, Ana)" in alerta["texto"]
    assert not [a for a in ok(api.get("/api/alertas")) if a["tipo"] == "sin_seguro"]   # no es de ningún vehículo
    vencida = ok(poliza(api, "701", desde=dias(-360), hasta=dias(-3), cliente_id=cl["id"], cobertura="HOGAR"))
    alerta = next(a for a in ok(api.get("/api/alertas")) if a["poliza_id"] == vencida["id"])
    assert "el cliente quedó sin esa cobertura" in alerta["texto"]
    d = date.fromisoformat(dias(5))
    eventos = ok(api.get(f"/api/cronograma?anio={d.year}&mes={d.month}"))
    assert any(e["poliza_id"] == p["id"] and "personal: VIDA" in e["texto"] for e in eventos["eventos"])


def test_migracion_de_una_base_vieja_permite_personales(tmp_path, monkeypatch):
    """Una base de la 0.1.x (CHECK vehículo O flota) se reconstruye al arrancar sin perder pólizas, pagos ni ids."""
    from app import db
    ruta = tmp_path / "vieja.db"
    monkeypatch.setattr(db, "DB_PATH", ruta)
    viejo = "CHECK ((vehiculo_id IS NULL) <> (flota_id IS NULL))"
    conn = sqlite3.connect(ruta)
    conn.executescript(db.ESQUEMA.replace("CHECK (vehiculo_id IS NULL OR flota_id IS NULL)", viejo))
    conn.executescript("""
        INSERT INTO companias (id, nombre) VALUES (1, 'Compañía Ficticia');
        INSERT INTO clientes (id, apellido_nombre) VALUES (7, 'Ficticio, Ana');
        INSERT INTO vehiculos (id, dominio) VALUES (3, 'AAA123');
        INSERT INTO polizas (id, compania_id, numero, cliente_id, vehiculo_id, vigencia_desde, vigencia_hasta)
             VALUES (42, 1, '1', 7, 3, '2026-01-01', '2027-01-01');
        INSERT INTO polizas (id, compania_id, numero, cliente_id, vehiculo_id, vigencia_desde, vigencia_hasta, renueva_a_id)
             VALUES (43, 1, '2', 7, 3, '2027-01-01', '2028-01-01', 42);
        INSERT INTO poliza_pagos (poliza_id, numero_cuota, fecha_pago) VALUES (42, 1, '2026-01-01');""")
    with pytest.raises(sqlite3.IntegrityError):   # así estaba: sin vehículo ni flota no entraba
        conn.execute("INSERT INTO polizas (compania_id, numero, cliente_id, vigencia_desde, vigencia_hasta) "
                     "VALUES (1, '3', 7, '2026-01-01', '2027-01-01')")
    conn.close()
    db.inicializar()
    db.inicializar()   # idempotente
    conn = sqlite3.connect(ruta)
    assert viejo not in conn.execute("SELECT sql FROM sqlite_master WHERE name='polizas'").fetchone()[0]
    assert conn.execute("SELECT id, vehiculo_id, renueva_a_id FROM polizas ORDER BY id").fetchall() == [(42, 3, None), (43, 3, 42)]
    assert conn.execute("SELECT poliza_id FROM poliza_pagos").fetchall() == [(42,)]
    indices = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='polizas'")}
    assert {"ix_polizas_vehiculo", "ix_polizas_flota", "ix_polizas_renueva"} <= indices
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.execute("INSERT INTO polizas (compania_id, numero, cliente_id, vigencia_desde, vigencia_hasta) "
                 "VALUES (1, '3', 7, '2026-01-01', '2027-01-01')")   # la personal ahora sí entra
    with pytest.raises(sqlite3.IntegrityError):   # vehículo y flota juntos sigue sin entrar
        conn.execute("INSERT INTO polizas (compania_id, numero, cliente_id, vehiculo_id, flota_id, vigencia_desde, "
                     "vigencia_hasta) VALUES (1, '4', 7, 3, 1, '2026-01-01', '2027-01-01')")
    conn.close()


def test_polizas_de_celular_hogar_y_consorcio(api):
    cl = cliente(api, "Gómez Ficticio, Ana")
    assert "Falta la marca y el modelo del celular" in error(poliza(api, "1", cliente_id=cl["id"], bien="celular"))
    assert "Falta el domicilio del hogar" in error(poliza(api, "1", cliente_id=cl["id"], bien="hogar"))
    assert "El bien que cubre: elegir una de celular, hogar, consorcio" in error(poliza(api, "1", cliente_id=cl["id"], bien="bicicleta"))
    assert "de celular es de un cliente" in error(poliza(api, "1", bien="celular", marca="M", modelo="X"))
    v = vehiculo(api, "AAA123", cl["id"])
    assert "no cubre además un vehículo" in error(poliza(api, "1", vehiculo_id=v["id"], bien="hogar", domicilio="Calle 1"))
    cel = ok(poliza(api, "10", cliente_id=cl["id"], bien="celular", marca="MarcaCel", modelo="Modelo 9",
                    domicilio="no va"))
    assert (cel["tipo"], cel["marca"], cel["modelo"], cel["domicilio"]) == ("celular", "MarcaCel", "Modelo 9", "")
    hogar = ok(poliza(api, "11", cliente_id=cl["id"], bien="hogar", domicilio="Calle Inventada 123", marca="no va"))
    assert (hogar["tipo"], hogar["domicilio"], hogar["marca"]) == ("hogar", "Calle Inventada 123", "")
    cons = ok(poliza(api, "12", cliente_id=cl["id"], bien="consorcio", domicilio="Av. Ficticia 456"))
    assert cons["tipo"] == "consorcio"
    assert ok(api.get(f"/api/polizas/{cons['id']}"))["vehiculos_cubiertos"] == []
    assert [p["numero"] for p in ok(api.get("/api/polizas?q=Inventada"))] == ["11"]
    assert [p["numero"] for p in ok(api.get("/api/polizas?q=marcacel"))] == ["10"]
    # renovar repite el bien y sus datos
    nueva = ok(api.post(f"/api/polizas/{hogar['id']}/renovar", json={"numero": "21"}))
    assert (nueva["tipo"], nueva["domicilio"], nueva["cliente_id"]) == ("hogar", "Calle Inventada 123", cl["id"])
    assert polizas.que_cubre(cel) == "celular MarcaCel Modelo 9"
    assert polizas.que_cubre(cons) == "consorcio Av. Ficticia 456"
    vence = ok(poliza(api, "13", desde=dias(-300), hasta=dias(-2), cliente_id=cl["id"], bien="consorcio", domicilio="Otra 1"))
    alerta = next(a for a in ok(api.get("/api/alertas")) if a["poliza_id"] == vence["id"])
    assert "(consorcio Otra 1, Gómez Ficticio, Ana)" in alerta["texto"] and "el consorcio quedó sin seguro" in alerta["texto"]


def test_personas_aseguradas_de_una_personal(api):
    ana = cliente(api, "Gómez Ficticio, Ana", documento="20111222")
    beto = cliente(api, "Beto Ficticio", documento="30444555")
    p = ok(poliza(api, "800", cliente_id=ana["id"], cobertura="VIDA"))
    ruta = f"/api/polizas/{p['id']}/asegurados"
    assert ok(api.get(f"/api/polizas/{p['id']}"))["asegurados"] == []
    lista = ok(api.post(ruta, json={"cliente_id": ana["id"]}))   # el mismo cliente
    lista = ok(api.post(ruta, json={"nombre": "Hija Ficticia", "documento": "45.666.777"}))   # un tercero
    lista = ok(api.post(ruta, json={"nombre": "Escrito Distinto", "documento": "30444555"}))   # DNI de Beto: queda Beto
    assert [(a["nombre"], a["documento"], a["cliente_id"]) for a in lista] == [
        ("Gómez Ficticio, Ana", "20111222", ana["id"]), ("Hija Ficticia", "45666777", None),
        ("Beto Ficticio", "30444555", beto["id"])]
    ok(api.post(ruta, json={"nombre": "Sin Documento"}))
    assert "ya está en la lista" in error(api.post(ruta, json={"cliente_id": ana["id"]}))
    assert "ya está en la lista" in error(api.post(ruta, json={"nombre": "Otra", "documento": "45666777"}))
    assert "nombre de la persona" in error(api.post(ruta, json={"nombre": " "}))
    assert "documento: '12' no es válido (tiene que tener 7 u 8 dígitos)" in error(api.post(ruta, json={"nombre": "X", "documento": "12"}))
    # quitar: sale de la lista y queda en el historial
    hija = lista[1]["id"]
    assert [a["nombre"] for a in ok(api.delete(f"{ruta}/{hija}"))] == ["Gómez Ficticio, Ana", "Beto Ficticio", "Sin Documento"]
    assert error(api.delete(f"{ruta}/{hija}"), 404)
    acciones = [h["accion"] for h in ok(api.get(f"/api/polizas/{p['id']}"))["historial"]]
    assert acciones.count("asegurado_alta") == 4 and acciones.count("asegurado_baja") == 1
    # Beto no se elimina mientras lo asegure una póliza
    assert "pólizas que lo aseguran" in error(api.delete(f"/api/clientes/{beto['id']}"))
    # renovar copia la lista
    nueva = ok(api.post(f"/api/polizas/{p['id']}/renovar", json={"numero": "801"}))
    assert [a["nombre"] for a in ok(api.get(f"/api/polizas/{nueva['id']}"))["asegurados"]] == [
        "Gómez Ficticio, Ana", "Beto Ficticio", "Sin Documento"]
    # solo en las personales, y no en una anulada
    v = vehiculo(api, "AAA123", ana["id"])
    pv = ok(poliza(api, "802", vehiculo_id=v["id"]))
    assert "Solo una póliza personal" in error(api.post(f"/api/polizas/{pv['id']}/asegurados", json={"nombre": "X"}))
    ok(api.post(f"/api/polizas/{nueva['id']}/anular", json={"motivo": "prueba"}))
    assert "anulada" in error(api.post(f"/api/polizas/{nueva['id']}/asegurados", json={"nombre": "X"}))
    # eliminar una póliza cargada por error se lleva su lista
    otra = ok(poliza(api, "803", cliente_id=ana["id"]))
    ok(api.post(f"/api/polizas/{otra['id']}/asegurados", json={"nombre": "X"}))
    assert api.delete(f"/api/polizas/{otra['id']}").status_code == 200
