"""Documentación con vencimiento: catálogo de tipos (semilla, solo administrador), de quién es (vehículo o cliente),
uno actual por tipo y dueño, renovar = renglón nuevo encadenado, baja, eliminar y su historial."""
from app import adjuntos, db
from tests.ayudas import EXE, JPG, PDF, PNG, cliente, dias, error, ok, usuario_comun, vehiculo
from tests.test_api import api  # noqa: F401


def tipo(api, nombre) -> int:
    return next(t["id"] for t in ok(api.get("/api/documento-tipos?incluir_baja=true")) if t["nombre"] == nombre)


def doc(api, **datos):
    """Alta con un número inventado si el test no pone otro (el número es obligatorio)."""
    return api.post("/api/documentos", json={"numero": "N-0001", **datos})


def test_semilla_de_tipos(api):
    tipos = {t["nombre"]: t["aplica_a"] for t in ok(api.get("/api/documento-tipos"))}
    assert tipos == {"VTV": "vehiculo", "Licencia de conducir": "cliente", "Oblea GNC": "vehiculo",
                     "Cédula verde": "vehiculo", "Cédula azul": "vehiculo"}


def test_de_quien_es(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    vtv, lic = tipo(api, "VTV"), tipo(api, "Licencia de conducir")
    assert "vehículo o de un cliente" in error(doc(api, tipo_id=vtv, vencimiento=dias(10)))
    assert "vehículo o de un cliente" in error(doc(api, tipo_id=vtv, vehiculo_id=v["id"], cliente_id=cl["id"], vencimiento=dias(10)))
    assert "del vehículo" in error(doc(api, tipo_id=vtv, cliente_id=cl["id"], vencimiento=dias(10)))
    assert "de la persona" in error(doc(api, tipo_id=lic, vehiculo_id=v["id"], vencimiento=dias(10)))
    assert "no es una fecha" in error(doc(api, tipo_id=vtv, vehiculo_id=v["id"], vencimiento="31/12/2026"))
    assert "Falta la fecha" in error(doc(api, tipo_id=vtv, vehiculo_id=v["id"]))
    d = ok(doc(api, tipo_id=vtv, vehiculo_id=v["id"], vencimiento=dias(100), notas="planta inventada"))
    assert (d["tipo"], d["titular"], d["estado"], d["dias_para_vencer"]) == ("VTV", "AAA123", "vigente", 100)
    l = ok(doc(api, tipo_id=lic, cliente_id=cl["id"], vencimiento=dias(20)))
    assert (l["titular"], l["estado"]) == (cl["apellido_nombre"], "por_vencer")   # 20 <= 30 (aviso por defecto)
    # las fichas muestran la documentación actual
    assert [x["id"] for x in ok(api.get(f"/api/vehiculos/{v['id']}"))["documentos"]] == [d["id"]]
    assert [x["id"] for x in ok(api.get(f"/api/clientes/{cl['id']}"))["documentos"]] == [l["id"]]
    # un vehículo dado de baja no recibe documentación nueva
    otro = vehiculo(api, "BBB222", cl["id"])
    ok(api.post(f"/api/vehiculos/{otro['id']}/baja"))
    assert "de baja" in error(doc(api, tipo_id=vtv, vehiculo_id=otro["id"], vencimiento=dias(5)))


def test_estados_por_fecha(api):
    cl = cliente(api)
    lic = tipo(api, "Licencia de conducir")
    hoy = ok(doc(api, tipo_id=lic, cliente_id=cl["id"], vencimiento=dias(0)))
    assert hoy["estado"] == "por_vencer"   # el día del vencimiento todavía vale
    otro = cliente(api, "Pérez Ficticio, Luis")
    assert ok(doc(api, tipo_id=lic, cliente_id=otro["id"], vencimiento=dias(-1)))["estado"] == "vencido"


def test_uno_actual_y_renovar(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    vtv = tipo(api, "VTV")
    viejo = ok(doc(api, tipo_id=vtv, vehiculo_id=v["id"], vencimiento=dias(5)))
    assert "renovar" in error(doc(api, tipo_id=vtv, vehiculo_id=v["id"], vencimiento=dias(400)))
    assert "posterior" in error(api.post(f"/api/documentos/{viejo['id']}/renovar", json={"numero": "R-1", "vencimiento": dias(5)}))
    nuevo = ok(api.post(f"/api/documentos/{viejo['id']}/renovar", json={"numero": "R-1", "vencimiento": dias(370), "notas": "otra planta"}))
    assert (nuevo["renueva_a_id"], nuevo["estado"], nuevo["vehiculo_id"]) == (viejo["id"], "vigente", v["id"])
    assert ok(api.get(f"/api/documentos/{viejo['id']}"))["estado"] == "renovado"
    assert "ya fue renovada" in error(api.post(f"/api/documentos/{viejo['id']}/renovar", json={"numero": "R-1", "vencimiento": dias(800)}))
    f = ok(api.get(f"/api/documentos/{nuevo['id']}"))
    assert [x["id"] for x in f["cadena"]] == [viejo["id"], nuevo["id"]]
    assert [x["id"] for x in ok(api.get(f"/api/documentos?vehiculo_id={v['id']}"))] == [nuevo["id"]]
    assert len(ok(api.get(f"/api/documentos?vehiculo_id={v['id']}&incluir_renovados=true"))) == 2
    assert [h["accion"] for h in ok(api.get(f"/api/historial/documento/{viejo['id']}"))] == ["renovado", "alta"]
    # el anterior se puede corregir pero el dueño no cambia
    ok(api.put(f"/api/documentos/{viejo['id']}", json={"tipo_id": vtv, "numero": "N-0001", "vencimiento": dias(6), "notas": "corregida"}))
    h = ok(api.get(f"/api/historial/documento/{viejo['id']}"))[0]
    assert h["accion"] == "edicion" and h["antes"] == {"vencimiento": dias(5), "notas": ""}


def test_baja_reactivar_y_eliminar(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    gnc = tipo(api, "Oblea GNC")
    a = ok(doc(api, tipo_id=gnc, vehiculo_id=v["id"], vencimiento=dias(10)))
    assert ok(api.post(f"/api/documentos/{a['id']}/baja"))["estado"] == "baja"
    assert ok(api.get(f"/api/documentos?vehiculo_id={v['id']}")) == []
    assert "de baja" in error(api.post(f"/api/documentos/{a['id']}/renovar", json={"numero": "R-1", "vencimiento": dias(400)}))
    b = ok(doc(api, tipo_id=gnc, vehiculo_id=v["id"], vencimiento=dias(300)))   # con el otro de baja, se puede
    assert "renovar" in error(api.post(f"/api/documentos/{a['id']}/alta"))      # reactivarlo dejaría dos actuales
    # eliminar: solo administrador, y no si tiene renovación
    h = usuario_comun(api)
    assert api.delete(f"/api/documentos/{b['id']}", headers=h).status_code == 403
    r = ok(api.post(f"/api/documentos/{b['id']}/renovar", json={"numero": "R-1", "vencimiento": dias(700)}))
    assert "renovación" in error(api.delete(f"/api/documentos/{b['id']}"))
    ok(api.delete(f"/api/documentos/{r['id']}"))   # era una renovación: el anterior vuelve a ser el actual
    assert ok(api.get(f"/api/documentos/{b['id']}"))["estado"] == "vigente"
    assert [x["accion"] for x in ok(api.get(f"/api/historial/documento/{r['id']}"))] == ["eliminacion", "alta"]
    # el vehículo con documentación no se elimina
    assert "documentación" in error(api.delete(f"/api/vehiculos/{v['id']}"))
    otro = cliente(api, "Pérez Ficticio, Luis")
    ok(doc(api, tipo_id=tipo(api, "Licencia de conducir"), cliente_id=otro["id"], vencimiento=dias(10)))
    assert "documentación" in error(api.delete(f"/api/clientes/{otro['id']}"))


def test_catalogo_de_tipos_solo_administrador(api):
    h = usuario_comun(api)
    assert api.post("/api/documento-tipos", json={"nombre": "Seguro de carga"}, headers=h).status_code == 403
    assert error(api.post("/api/documento-tipos", json={"nombre": "vtv"})).startswith("Ya existe")
    assert "elegir una de" in error(api.post("/api/documento-tipos", json={"nombre": "Otro", "aplica_a": "flota"}))
    t = ok(api.post("/api/documento-tipos", json={"nombre": "Habilitación municipal", "aplica_a": "ambos"}))
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    ok(doc(api, tipo_id=t["id"], cliente_id=cl["id"], vencimiento=dias(50)))
    ok(doc(api, tipo_id=t["id"], vehiculo_id=v["id"], vencimiento=dias(50)))
    assert "no puede ser solo" in error(api.put(f"/api/documento-tipos/{t['id']}", json={"nombre": t["nombre"],
                                                                                         "aplica_a": "vehiculo"}))
    assert "se da de baja" in error(api.delete(f"/api/documento-tipos/{t['id']}"))
    ok(api.post(f"/api/documento-tipos/{t['id']}/baja"))
    assert t["id"] not in [x["id"] for x in ok(api.get("/api/documento-tipos"))]
    otro = cliente(api, "Pérez Ficticio, Luis")
    assert "de baja" in error(doc(api, tipo_id=t["id"], cliente_id=otro["id"], vencimiento=dias(5)))
    libre = ok(api.post("/api/documento-tipos", json={"nombre": "Para borrar"}))
    ok(api.delete(f"/api/documento-tipos/{libre['id']}"))
    assert [x["accion"] for x in ok(api.get(f"/api/historial/documento_tipo/{t['id']}"))] == ["baja", "alta"]


def test_numero_obligatorio_en_alta_correccion_y_renovacion(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    vtv = tipo(api, "VTV")
    for vacio in ("", "   ", None):
        assert "Falta el número del documento" in error(doc(api, tipo_id=vtv, vehiculo_id=v["id"], numero=vacio,
                                                            vencimiento=dias(10)))
    d = ok(doc(api, tipo_id=vtv, vehiculo_id=v["id"], numero="  CERT-123 ", vencimiento=dias(10)))
    assert d["numero"] == "CERT-123"
    assert "Falta el número" in error(api.put(f"/api/documentos/{d['id']}", json={"tipo_id": vtv, "vencimiento": dias(11)}))
    assert ok(api.put(f"/api/documentos/{d['id']}", json={"tipo_id": vtv, "numero": "CERT-124",
                                                          "vencimiento": dias(11)}))["numero"] == "CERT-124"
    assert "Falta el número" in error(api.post(f"/api/documentos/{d['id']}/renovar", json={"vencimiento": dias(400)}))
    r = ok(api.post(f"/api/documentos/{d['id']}/renovar", json={"numero": "CERT-200", "vencimiento": dias(400)}))
    assert r["numero"] == "CERT-200"
    assert [x["numero"] for x in ok(api.get(f"/api/documentos/{r['id']}"))["cadena"]] == ["CERT-124", "CERT-200"]


def test_documento_viejo_sin_numero_sigue_valiendo(api):
    """Los cargados antes de que existiera el campo quedan con '' (columna agregada con _agregar_columnas): se listan
    y avisan igual; el número se les pide recién al corregirlos o renovarlos."""
    cl = cliente(api)
    lic = tipo(api, "Licencia de conducir")
    d = ok(doc(api, tipo_id=lic, cliente_id=cl["id"], vencimiento=dias(5)))
    with db.transaccion() as c:
        c.execute("UPDATE documentos SET numero='' WHERE id=?", (d["id"],))
    assert ok(api.get(f"/api/documentos/{d['id']}"))["numero"] == ""
    assert [a["documento_id"] for a in ok(api.get("/api/alertas?tipo=documentacion"))] == [d["id"]]
    assert "Falta el número" in error(api.post(f"/api/documentos/{d['id']}/renovar", json={"vencimiento": dias(400)}))


def test_base_vieja_sin_la_columna_numero(tmp_path, monkeypatch):
    """Una base de antes del campo: inicializar agrega la columna (los documentos viejos quedan con ''), y correrlo
    de nuevo no falla."""
    import sqlite3
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "vieja.db")
    viejo = sqlite3.connect(db.DB_PATH)
    viejo.executescript("""
        CREATE TABLE documento_tipos (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL COLLATE NOCASE UNIQUE,
            aplica_a TEXT NOT NULL DEFAULT 'vehiculo', activo INTEGER NOT NULL DEFAULT 1, creado_por TEXT, creado_en TEXT,
            modificado_por TEXT, modificado_en TEXT);
        CREATE TABLE documentos (id INTEGER PRIMARY KEY, tipo_id INTEGER NOT NULL, vehiculo_id INTEGER, cliente_id INTEGER,
            vencimiento TEXT NOT NULL, notas TEXT NOT NULL DEFAULT '', renueva_a_id INTEGER, activo INTEGER NOT NULL DEFAULT 1,
            creado_por TEXT, creado_en TEXT, modificado_por TEXT, modificado_en TEXT);
        INSERT INTO documento_tipos (id, nombre) VALUES (1, 'VTV');
        INSERT INTO documentos (tipo_id, vehiculo_id, vencimiento) VALUES (1, 7, '2030-01-01');
    """)
    viejo.close()
    db.inicializar()
    db.inicializar()
    with db.transaccion() as c:
        assert [r["numero"] for r in c.execute("SELECT numero FROM documentos")] == [""]


def test_foto_del_documento(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    d = ok(doc(api, tipo_id=tipo(api, "Oblea GNC"), vehiculo_id=v["id"], vencimiento=dias(100)))
    assert d["foto"] is None
    url = f"/api/documentos/{d['id']}/foto"
    assert "no es un .jpg válido" in error(api.post(url, files={"archivo": ("oblea.jpg", EXE, "image/jpeg")}))
    assert "no admitido" in error(api.post(url, files={"archivo": ("oblea.gif", JPG, "image/gif")}))
    assert error(api.post("/api/documentos/999/foto", files={"archivo": ("o.jpg", JPG, "image/jpeg")}), 404)
    f1 = ok(api.post(url, files={"archivo": ("oblea.jpg", JPG, "image/jpeg")}))
    assert (f1["documento_id"], f1["tipo"], f1["es_imagen"], f1["activo"]) == (d["id"], "image/jpeg", 1, 1)
    assert "archivo" not in f1   # el nombre en disco no sale
    f2 = ok(api.post(url, files={"archivo": ("oblea.pdf", PDF, "application/pdf")}))
    ficha = ok(api.get(f"/api/documentos/{d['id']}"))
    assert ficha["foto"]["id"] == f2["id"] and [x["id"] for x in ficha["fotos_anteriores"]] == [f1["id"]]
    assert ok(api.get(f"/api/documentos?vehiculo_id={v['id']}"))[0]["foto"]["id"] == f2["id"]
    assert ok(api.get(f"/api/vehiculos/{v['id']}"))["documentos"][0]["foto"]["id"] == f2["id"]
    r = api.get(f"/api/documento-fotos/{f2['id']}")
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert api.get(f"/api/documento-fotos/{f1['id']}").content == JPG   # la archivada se sigue pudiendo ver
    # quitar: queda archivada y el documento queda sin foto
    assert ok(api.post(f"/api/documento-fotos/{f2['id']}/baja"))["activo"] == 0
    ficha = ok(api.get(f"/api/documentos/{d['id']}"))
    assert ficha["foto"] is None and {x["id"] for x in ficha["fotos_anteriores"]} == {f1["id"], f2["id"]}
    assert [h["accion"] for h in ficha["historial"]][:3] == ["foto_baja", "foto", "foto"]
    # la renovación empieza sin foto; uno de baja no recibe foto
    r = ok(api.post(f"/api/documentos/{d['id']}/renovar", json={"numero": "OB-2", "vencimiento": dias(500)}))
    assert r["foto"] is None
    ok(api.post(f"/api/documentos/{r['id']}/baja"))
    assert "de baja" in error(api.post(f"/api/documentos/{r['id']}/foto", files={"archivo": ("o.png", PNG, "image/png")}))
    assert api.post(f"/api/documentos/{d['id']}/foto", files={"archivo": ("o.png", PNG, "image/png")}).status_code == 200
    assert error(api.get("/api/documento-fotos/999"), 404)


def test_eliminar_documento_borra_sus_fotos(api):
    cl = cliente(api)
    d = ok(doc(api, tipo_id=tipo(api, "Licencia de conducir"), cliente_id=cl["id"], vencimiento=dias(100)))
    f = ok(api.post(f"/api/documentos/{d['id']}/foto", files={"archivo": ("lic.png", PNG, "image/png")}))
    carpeta = adjuntos.carpeta(f"documentos/{d['id']}")
    assert len(list(carpeta.iterdir())) == 1
    ok(api.delete(f"/api/documentos/{d['id']}"))
    assert list(carpeta.iterdir()) == [] and error(api.get(f"/api/documento-fotos/{f['id']}"), 404)
    assert [h["accion"] for h in ok(api.get(f"/api/historial/documento/{d['id']}"))] == \
        ["eliminacion", "foto_eliminada", "foto", "alta"]


def test_foto_de_documento_cualquier_usuario(api):
    h = usuario_comun(api)
    cl = cliente(api)
    d = ok(doc(api, tipo_id=tipo(api, "Licencia de conducir"), cliente_id=cl["id"], vencimiento=dias(100)))
    f = ok(api.post(f"/api/documentos/{d['id']}/foto", files={"archivo": ("lic.jpg", JPG, "image/jpeg")}, headers=h))
    assert f["creado_por"] == "Usuario 50"
    assert api.get(f"/api/documento-fotos/{f['id']}", headers=h).status_code == 200
    assert ok(api.post(f"/api/documento-fotos/{f['id']}/baja", headers=h))["activo"] == 0
    assert api.post(f"/api/documentos/{d['id']}/foto", files={"archivo": ("l.jpg", JPG, "image/jpeg")},
                    headers={"Authorization": ""}).status_code == 401
