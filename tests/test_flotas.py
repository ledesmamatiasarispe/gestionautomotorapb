"""Flotas: de un solo cliente, un vehículo en una sola flota a la vez, alta desde la flota y vínculo de existentes."""
from tests.ayudas import cliente, dias, error, flota, ok, poliza, usuario_comun, vehiculo
from tests.test_api import api  # noqa: F401


def test_alta_de_flota_y_nombre_unico_por_cliente(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    f = flota(api, ana["id"], "Reparto")
    assert f["cliente"] == "Ana Ficticia"
    assert "ya tiene una flota" in error(api.post("/api/flotas", json={"nombre": "reparto", "cliente_id": ana["id"]}))
    flota(api, beto["id"], "Reparto")                              # otro cliente sí puede
    assert "Falta el cliente" in error(api.post("/api/flotas", json={"nombre": "X"}))
    assert [x["nombre"] for x in ok(api.get(f"/api/flotas?cliente_id={ana['id']}"))] == ["Reparto"]


def test_solo_entran_vehiculos_del_duenio_de_la_flota(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    f = flota(api, ana["id"])
    de_beto = vehiculo(api, "BBB222", beto["id"])
    assert "no es de Ana Ficticia" in error(api.post(f"/api/flotas/{f['id']}/vehiculos", json={"vehiculo_id": de_beto["id"]}))
    de_ana = vehiculo(api, "AAA111", ana["id"], desde="2026-02-01")
    assert "no puede entrar a la flota antes" in error(api.post(f"/api/flotas/{f['id']}/vehiculos",
                                                                json={"vehiculo_id": de_ana["id"], "desde": "2026-01-01"}))
    ficha = ok(api.post(f"/api/flotas/{f['id']}/vehiculos", json={"vehiculo_id": de_ana["id"], "desde": "2026-02-01"}))
    assert [(v["dominio"], v["pertenece"]) for v in ficha["vehiculos"]] == [("AAA111", True)]
    # alta desde la flota con otro dueño: no
    assert "tiene que ser suyo" in error(api.post("/api/vehiculos", json={"dominio": "CCC333", "cliente_id": beto["id"],
                                                                          "flota_id": f["id"]}))


def test_un_vehiculo_en_una_sola_flota_a_la_vez(api):
    ana = cliente(api, "Ana Ficticia")
    f1, f2 = flota(api, ana["id"], "Uno"), flota(api, ana["id"], "Dos")
    v = vehiculo(api, "AAA111", ana["id"], desde="2026-01-01")
    ok(api.post(f"/api/flotas/{f1['id']}/vehiculos", json={"vehiculo_id": v["id"], "desde": "2026-01-01"}))
    assert "ya está en la flota 'Uno'" in error(api.post(f"/api/flotas/{f2['id']}/vehiculos", json={"vehiculo_id": v["id"]}))
    ok(api.post(f"/api/flotas/{f1['id']}/vehiculos/{v['id']}/quitar", json={"fecha": "2026-03-01"}))
    assert "no puede entrar antes" in error(api.post(f"/api/flotas/{f2['id']}/vehiculos",
                                                     json={"vehiculo_id": v["id"], "desde": "2026-02-01"}))
    ok(api.post(f"/api/flotas/{f2['id']}/vehiculos", json={"vehiculo_id": v["id"], "desde": "2026-03-01"}))
    f = ok(api.get(f"/api/vehiculos/{v['id']}"))
    assert f["flota"] == "Dos" and [(x["flota"], x["hasta"]) for x in f["flotas"]] == [("Dos", None), ("Uno", "2026-03-01")]
    assert "no está en la flota" in error(api.post(f"/api/flotas/{f1['id']}/vehiculos/{v['id']}/quitar"))
    uno = ok(api.get(f"/api/flotas/{f1['id']}"))
    assert [x["pertenece"] for x in uno["vehiculos"]] == [False]


def test_baja_y_eliminar_flota(api):
    ana = cliente(api, "Ana Ficticia")
    vacia, usada = flota(api, ana["id"], "Vacía"), flota(api, ana["id"], "Usada")
    ok(api.post(f"/api/flotas/{usada['id']}/vehiculos/nuevo", json={"categoria": "N1", "dominio": "AAA111"}))
    h = usuario_comun(api)
    assert api.delete(f"/api/flotas/{vacia['id']}", headers=h).status_code == 403
    assert "tuvo vehículos" in error(api.delete(f"/api/flotas/{usada['id']}"))
    ok(api.delete(f"/api/flotas/{vacia['id']}"))
    ok(api.post(f"/api/flotas/{usada['id']}/baja", headers=h))
    assert ok(api.get("/api/flotas")) == []
    otro = vehiculo(api, "BBB222", ana["id"])
    assert "está de baja" in error(api.post(f"/api/flotas/{usada['id']}/vehiculos", json={"vehiculo_id": otro["id"]}))
    e = ok(api.put(f"/api/flotas/{usada['id']}", json={"nombre": "Renombrada", "notas": "x"}, headers=h))
    assert e["nombre"] == "Renombrada"


def test_cobertura_propia_de_cada_vehiculo_en_la_flota(api):
    """Cada vehículo de la flota puede tener su cobertura (riesgo total, terceros…); vacía = la de la póliza de la flota.
    Se ve en la ficha de la flota, en "asegurado por" del vehículo y en los vehículos cubiertos de la póliza."""
    cl = cliente(api)
    fl = flota(api, cl["id"])
    a = ok(api.post(f"/api/flotas/{fl['id']}/vehiculos/nuevo", json={"categoria": "N1", "dominio": "AAA111", "cobertura": "RIESGO TOTAL"}))
    b = ok(api.post(f"/api/flotas/{fl['id']}/vehiculos/nuevo", json={"categoria": "N1", "dominio": "BBB222"}))
    p = ok(poliza(api, "1", desde=dias(-10), hasta=dias(300), flota_id=fl["id"], cobertura="TERCEROS COMPLETO"))
    f = ok(api.get(f"/api/flotas/{fl['id']}"))
    assert {v["dominio"]: v["cobertura"] for v in f["vehiculos"]} == {"AAA111": "RIESGO TOTAL", "BBB222": ""}
    assert f["asegurada_por"]["cobertura"] == "TERCEROS COMPLETO"
    assert ok(api.get(f"/api/vehiculos/{a['id']}"))["asegurado_por"]["cobertura"] == "RIESGO TOTAL"
    assert ok(api.get(f"/api/vehiculos/{b['id']}"))["asegurado_por"]["cobertura"] == "TERCEROS COMPLETO"
    ok(api.put(f"/api/flotas/{fl['id']}/vehiculos/{b['id']}/cobertura", json={"cobertura": "Todo riesgo con franquicia"}))
    cubiertos = {v["dominio"]: v["cobertura"] for v in ok(api.get(f"/api/polizas/{p['id']}"))["vehiculos_cubiertos"]}
    assert cubiertos == {"AAA111": "RIESGO TOTAL", "BBB222": "Todo riesgo con franquicia"}
    assert ok(api.get(f"/api/flotas/{fl['id']}"))["historial"][0]["accion"] == "cobertura_vehiculo"
    # vaciarla vuelve a la de la póliza; un vehículo que no está en la flota no se toca
    ok(api.put(f"/api/flotas/{fl['id']}/vehiculos/{a['id']}/cobertura", json={"cobertura": ""}))
    assert ok(api.get(f"/api/vehiculos/{a['id']}"))["asegurado_por"]["cobertura"] == "TERCEROS COMPLETO"
    otro = vehiculo(api, "CCC333", cl["id"])
    assert "no está en la flota" in error(api.put(f"/api/flotas/{fl['id']}/vehiculos/{otro['id']}/cobertura", json={"cobertura": "X"}))
    # vincular uno existente con su cobertura
    ok(api.post(f"/api/flotas/{fl['id']}/vehiculos", json={"vehiculo_id": otro["id"], "cobertura": "TERCEROS"}))
    assert ok(api.get(f"/api/vehiculos/{otro['id']}"))["asegurado_por"]["cobertura"] == "TERCEROS"
