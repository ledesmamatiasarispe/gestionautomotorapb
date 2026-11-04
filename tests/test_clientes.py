"""Clientes y compañías: validaciones, baja/reactivación, eliminar solo sin nada vinculado, permisos."""
from app import db
from tests.ayudas import cliente, compania, error, ok, poliza, usuario_comun, vehiculo
from tests.test_api import api  # noqa: F401


def test_alta_de_cliente_con_validaciones(api):
    assert "apellido y nombre" in error(api.post("/api/clientes", json={"apellido_nombre": "  "}))
    assert "no es válido" in error(api.post("/api/clientes", json={"apellido_nombre": "X", "documento": "12.34"}))
    assert "no es una dirección" in error(api.post("/api/clientes", json={"apellido_nombre": "X", "mail": "sin-arroba"}))
    cl = cliente(api, "Ruiz Inventada, Marta", documento="20-12345678-9", mail="Marta@Ejemplo.com ")
    assert cl["documento"] == "20123456789" and cl["mail"] == "marta@ejemplo.com" and cl["activo"] == 1
    assert cliente(api, "Otro Ficticio", documento="12.345.678")["documento"] == "12345678"
    assert "ya es de Ruiz Inventada" in error(api.post("/api/clientes", json={"apellido_nombre": "Y", "documento": "20123456789"}))
    # varios sin documento no chocan
    cliente(api, "Sin Doc Uno")
    cliente(api, "Sin Doc Dos")


def test_busqueda_por_dominio_de_sus_vehiculos_actuales(api):
    ana = cliente(api, "Ana Ficticia")
    beto = cliente(api, "Beto Ficticio")
    v = vehiculo(api, "ABC123", ana["id"])
    vehiculo(api, "AB123CD", beto["id"])
    nombres = lambda q: [x["apellido_nombre"] for x in ok(api.get("/api/clientes", params={"q": q}))]
    assert nombres("abc-123") == ["Ana Ficticia"]          # limpiado como lo guarda el alta
    assert nombres("ABC 1") == ["Ana Ficticia"]            # un pedazo también
    assert nombres("ab.123") == ["Beto Ficticio"]
    assert nombres("-") == []                              # lo que queda vacío al limpiar no trae a todos
    # vendido: el dominio ya es del comprador, no del vendedor
    ok(api.post(f"/api/vehiculos/{v['id']}/venta", json={"cliente_id": beto["id"]}))
    assert nombres("ABC123") == ["Beto Ficticio"]


def test_baja_reactivacion_y_busqueda(api):
    cl = cliente(api, "Bajado Ficticio")
    ok(api.post(f"/api/clientes/{cl['id']}/baja"))
    assert cl["id"] not in [x["id"] for x in ok(api.get("/api/clientes"))]
    assert cl["id"] in [x["id"] for x in ok(api.get("/api/clientes?incluir_baja=true"))]
    # dado de baja no se elige como dueño de un vehículo nuevo
    assert "está de baja" in error(api.post("/api/vehiculos", json={"dominio": "AAA123", "cliente_id": cl["id"]}))
    ok(api.post(f"/api/clientes/{cl['id']}/alta"))
    assert [x["apellido_nombre"] for x in ok(api.get("/api/clientes?q=bajado"))] == ["Bajado Ficticio"]
    acciones = [h["accion"] for h in ok(api.get(f"/api/historial/cliente/{cl['id']}"))]
    assert acciones == ["reactivacion", "baja", "alta"]


def test_eliminar_cliente_solo_admin_y_sin_nada_vinculado(api):
    h = usuario_comun(api)
    suelto, con_auto = cliente(api, "Suelto Ficticio"), cliente(api, "Con Auto Ficticio")
    vehiculo(api, "AB123CD", con_auto["id"])
    assert api.delete(f"/api/clientes/{suelto['id']}", headers=h).status_code == 403
    assert "no se elimina, se da de baja" in error(api.delete(f"/api/clientes/{con_auto['id']}"))
    ok(api.delete(f"/api/clientes/{suelto['id']}"))
    assert error(api.get(f"/api/clientes/{suelto['id']}"), 404)
    # el rastro de lo eliminado queda
    assert [x["accion"] for x in ok(api.get(f"/api/historial/cliente/{suelto['id']}"))] == ["eliminacion", "alta"]


def test_ficha_del_cliente(api):
    cl = cliente(api, "Ficha Ficticia")
    v = vehiculo(api, "123ABC", cl["id"])
    ok(poliza(api, "500", desde="2026-01-01", hasta="2099-01-01", vehiculo_id=v["id"]))
    f = ok(api.get(f"/api/clientes/{cl['id']}"))
    assert [x["dominio"] for x in f["vehiculos"]] == ["123ABC"]
    assert f["vehiculos"][0]["asegurado_por"]["compania"] == "La Segunda"
    assert [p["numero"] for p in f["polizas"]] == ["500"]


# ── compañías ──

def test_companias_semilla_y_solo_admin(api):
    nombres = [c["nombre"] for c in ok(api.get("/api/companias"))]
    assert nombres == ["ATM", "La Segunda"]
    h = usuario_comun(api)
    assert api.get("/api/companias", headers=h).status_code == 200
    assert api.post("/api/companias", json={"nombre": "Nueva"}, headers=h).status_code == 403
    nueva = ok(api.post("/api/companias", json={"nombre": "Aseguradora Inventada", "cuit": "30-11111111-1",
                                                "mail": "info@inventada.com"}))
    assert nueva["cuit"] == "30111111111"
    assert "Ya existe" in error(api.post("/api/companias", json={"nombre": "la segunda"}))
    assert "no es válido" in error(api.post("/api/companias", json={"nombre": "Z", "cuit": "123"}))
    assert api.post(f"/api/companias/{nueva['id']}/baja", headers=h).status_code == 403
    ok(api.post(f"/api/companias/{nueva['id']}/baja"))
    assert "Aseguradora Inventada" not in [c["nombre"] for c in ok(api.get("/api/companias"))]


def test_compania_con_polizas_no_se_elimina_y_dada_de_baja_no_se_elige(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    seg = compania(api)
    ok(poliza(api, "1", vehiculo_id=v["id"]))
    assert "tiene pólizas" in error(api.delete(f"/api/companias/{seg}"))
    ok(api.post(f"/api/companias/{seg}/baja"))
    assert "está de baja" in error(poliza(api, "2", desde="2027-01-01", hasta="2028-01-01", vehiculo_id=v["id"]))
    atm = compania(api, "ATM")
    ok(api.delete(f"/api/companias/{atm}"))
    db.inicializar()                                   # la semilla se carga una sola vez: lo eliminado no vuelve
    assert "ATM" not in [c["nombre"] for c in ok(api.get("/api/companias?incluir_baja=true"))]
    ficha = ok(api.get(f"/api/companias/{seg}"))
    assert [p["numero"] for p in ficha["polizas"]] == ["1"]
