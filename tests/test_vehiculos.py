"""Vehículos: dominio normalizado, titulares con historial, venta, fotos (5 anteriores por posición) y firmas."""
import pytest

from app import db, servicios as sv, vehiculos
from tests.ayudas import EXE, JPG, PDF, PNG, cliente, error, flota, ok, usuario_comun, vehiculo
from tests.test_api import api  # noqa: F401


@pytest.mark.parametrize("entrada,esperado", [
    ("aaa-123", "AAA123"), (" ab 123 cd ", "AB123CD"), ("123-abc", "123ABC"), ("a123bcd", "A123BCD"), ("XYZ.789", "XYZ789"),
])
def test_dominio_normalizado(entrada, esperado):
    assert vehiculos.normalizar_dominio(entrada) == esperado


@pytest.mark.parametrize("malo", ["FLOTA", "AB12", "1234ABC", "AAAA123", "AB123C", "ÑAB123"])
def test_dominio_invalido(malo):
    with pytest.raises(sv.ErrorDeNegocio, match="no es un dominio válido"):
        vehiculos.normalizar_dominio(malo)
    with pytest.raises(sv.ErrorDeNegocio, match="Falta el dominio"):
        vehiculos.normalizar_dominio("  ")


def test_alta_edicion_y_dominio_unico(api):
    cl = cliente(api)
    v = vehiculo(api, "ab-123-cd", cl["id"], anio="2019")
    assert (v["dominio"], v["anio"], v["cliente_id"]) == ("AB123CD", 2019, cl["id"])
    assert v["sin_seguro_vigente"] is True and v["asegurado_por"] is None
    assert "Ya existe el vehículo AB123CD" in error(api.post("/api/vehiculos", json={"dominio": "AB 123 CD", "cliente_id": cl["id"], "categoria": "M1"}))
    assert "Falta el dueño" in error(api.post("/api/vehiculos", json={"dominio": "AAA999"}))
    assert "año" in error(api.post("/api/vehiculos", json={"dominio": "AAA999", "cliente_id": cl["id"], "anio": "1800", "categoria": "M1"}))
    e = ok(api.put(f"/api/vehiculos/{v['id']}", json={"categoria": "M1", "dominio": "AB123CE", "marca": "Otra", "anio": 2020}))
    assert e["dominio"] == "AB123CE" and e["historial"][0]["antes"]["dominio"] == "AB123CD"
    assert [x["dominio"] for x in ok(api.get("/api/vehiculos?q=ab-123"))] == ["AB123CE"]



@pytest.mark.parametrize("cat,tt,esperado", [
    ("", False, ""), (None, None, ""), ("m1", False, "M1"), ("N1", True, "N1G"), ("M3", "true", "M3G"),
    ("N2G", False, "N2G"), ("O4", False, "O4"), ("L3", False, "L3"),
])
def test_categoria_ley_24449(cat, tt, esperado):
    assert vehiculos.normalizar_categoria(cat, tt) == esperado


@pytest.mark.parametrize("cat,tt,mensaje", [
    ("X9", False, "Categoría: elegir una de"), ("M4", False, "Categoría: elegir una de"),
    ("O2", True, "Solo los vehículos de categoría M o N"), ("L3G", False, "Solo los vehículos de categoría M o N"),
    ("", True, "primero elegí la categoría"),
])
def test_categoria_invalida(cat, tt, mensaje):
    with pytest.raises(sv.ErrorDeNegocio, match=mensaje):
        vehiculos.normalizar_categoria(cat, tt)


def test_categoria_en_alta_y_edicion(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"], categoria="N1G")
    assert v["categoria"] == "N1G" and not vehiculos.es_remolque(v["categoria"])
    e = ok(api.put(f"/api/vehiculos/{v['id']}", json={"dominio": "AAA123", "categoria": "O2"}))
    assert e["categoria"] == "O2" and vehiculos.es_remolque(e["categoria"])
    assert "M o N" in error(api.put(f"/api/vehiculos/{v['id']}", json={"dominio": "AAA123", "categoria": "O2G"}))
    assert ok(api.get(f"/api/vehiculos?q=AAA123"))[0]["categoria"] == "O2"
    assert "Falta la categoría" in error(api.put(f"/api/vehiculos/{v['id']}", json={"dominio": "AAA123"}))
    assert "Falta la categoría" in error(api.post("/api/vehiculos", json={"dominio": "BBB222", "cliente_id": cl["id"]}))

def test_venta_cierra_un_titular_y_abre_otro(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    v = vehiculo(api, "AAA123", ana["id"], desde="2025-01-01")
    assert "ya es de Ana" in error(api.post(f"/api/vehiculos/{v['id']}/venta", json={"cliente_id": ana["id"]}))
    assert "no puede ser anterior" in error(api.post(f"/api/vehiculos/{v['id']}/venta",
                                                     json={"cliente_id": beto["id"], "fecha": "2024-12-31"}))
    f = ok(api.post(f"/api/vehiculos/{v['id']}/venta", json={"cliente_id": beto["id"], "fecha": "2026-03-10"}))
    assert f["cliente_id"] == beto["id"]
    assert [(t["cliente"], t["desde"], t["hasta"]) for t in f["titulares"]] == [
        ("Beto Ficticio", "2026-03-10", None), ("Ana Ficticia", "2025-01-01", "2026-03-10")]
    assert f["historial"][0]["accion"] == "venta" and f["historial"][0]["antes"]["cliente"] == "Ana Ficticia"
    ana_f = ok(api.get(f"/api/clientes/{ana['id']}"))
    assert ana_f["vehiculos"] == [] and [x["dominio"] for x in ana_f["vehiculos_anteriores"]] == ["AAA123"]
    assert ana_f["historial"][0]["accion"] == "vehiculo_vendido"
    assert [x["dominio"] for x in ok(api.get(f"/api/clientes/{beto['id']}"))["vehiculos"]] == ["AAA123"]


def test_venta_saca_el_vehiculo_de_su_flota(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    fl = flota(api, ana["id"])
    v = ok(api.post(f"/api/flotas/{fl['id']}/vehiculos/nuevo", json={"categoria": "N1", "dominio": "AA111BB", "desde": "2026-01-01"}))
    assert v["flota"] == fl["nombre"]
    ok(api.post(f"/api/vehiculos/{v['id']}/venta", json={"cliente_id": beto["id"], "fecha": "2026-05-01"}))
    f = ok(api.get(f"/api/vehiculos/{v['id']}"))
    assert f["flota_id"] is None and f["flotas"][0]["hasta"] == "2026-05-01"
    fl_f = ok(api.get(f"/api/flotas/{fl['id']}"))
    assert [(x["dominio"], x["pertenece"]) for x in fl_f["vehiculos"]] == [("AA111BB", False)]
    assert fl_f["historial"][0]["accion"] == "vehiculo_quitado"


def test_eliminar_vehiculo_solo_sin_nada_vinculado(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    suelto = vehiculo(api, "AAA111", ana["id"])
    vendido = vehiculo(api, "AAA222", ana["id"], desde="2026-01-01")
    ok(api.post(f"/api/vehiculos/{vendido['id']}/venta", json={"cliente_id": beto["id"], "fecha": "2026-02-01"}))
    h = usuario_comun(api)
    assert api.delete(f"/api/vehiculos/{suelto['id']}", headers=h).status_code == 403
    assert "cambios de dueño" in error(api.delete(f"/api/vehiculos/{vendido['id']}"))
    ok(api.delete(f"/api/vehiculos/{suelto['id']}"))
    assert error(api.get(f"/api/vehiculos/{suelto['id']}"), 404)
    # el usuario común da de baja y reactiva
    ok(api.post(f"/api/vehiculos/{vendido['id']}/baja", headers=h))
    assert vendido["id"] not in [x["id"] for x in ok(api.get("/api/vehiculos"))]
    ok(api.post(f"/api/vehiculos/{vendido['id']}/alta", headers=h))


# ── fotos ──

def _subir(api, vid, posicion, contenido=JPG, nombre="foto.jpg", descripcion=""):
    return api.post(f"/api/vehiculos/{vid}/fotos", files={"archivo": (nombre, contenido, "application/octet-stream")},
                    data={"posicion": posicion, "descripcion": descripcion})


def _archivos(vid):
    carpeta = db.DB_PATH.parent / "adjuntos" / "vehiculos" / str(vid)
    return sorted(p.name for p in carpeta.iterdir()) if carpeta.exists() else []


def test_firma_de_los_archivos(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    assert "no es un .jpg válido" in error(_subir(api, v["id"], "frente", EXE, "virus.jpg"))
    assert "no es un .png válido" in error(_subir(api, v["id"], "frente", JPG, "foto.png"))
    assert "no admitido" in error(_subir(api, v["id"], "frente", PDF, "poliza.pdf"))   # las del vehículo son imágenes
    assert "no admitido" in error(_subir(api, v["id"], "frente", EXE, "programa.exe"))
    assert "vacío" in error(_subir(api, v["id"], "frente", b"", "foto.jpg"))
    assert "posición" in error(_subir(api, v["id"], "techo"))
    assert _archivos(v["id"]) == []
    assert ok(_subir(api, v["id"], "frente", PNG, "frente.PNG"))["tipo"] == "image/png"


def test_cinco_fotos_anteriores_por_posicion(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    ids = [ok(_subir(api, v["id"], "frente", JPG + bytes([i]), f"frente{i}.jpg"))["id"] for i in range(7)]
    ok(_subir(api, v["id"], "trasera"))
    f = ok(api.get(f"/api/vehiculos/{v['id']}"))
    assert f["fotos_vigentes"]["frente"]["id"] == ids[-1] and f["fotos_vigentes"]["lateral_izq"] is None
    archivadas = [x["id"] for x in f["fotos_ocultas"] if x["posicion"] == "frente"]
    assert archivadas == list(reversed(ids[1:6]))           # la más vieja (ids[0]) se eliminó al archivar la sexta
    assert len(_archivos(v["id"])) == 7                      # 6 de frente + 1 trasera: el archivo viejo también se borró
    assert error(api.get(f"/api/fotos/{ids[0]}"), 404)
    r = api.get(f"/api/fotos/{ids[-1]}")
    assert r.status_code == 200 and r.content == JPG + bytes([6]) and r.headers["content-type"] == "image/jpeg"
    assert [h["accion"] for h in f["historial"]].count("foto_eliminada") == 1
    assert "se reemplazan" in error(api.post(f"/api/fotos/{ids[-1]}/baja"))


def test_fotos_extra_sin_limite_y_se_dan_de_baja(api):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    extras = [ok(_subir(api, v["id"], "extra", descripcion=f"daño {i}"))["id"] for i in range(7)]
    ok(api.post(f"/api/fotos/{extras[0]}/baja"))
    f = ok(api.get(f"/api/vehiculos/{v['id']}"))
    assert len(f["fotos_extra"]) == 6 and [x["id"] for x in f["fotos_ocultas"]] == [extras[0]]
    assert f["fotos_extra"][-1]["descripcion"] == "daño 1" and f["fotos_extra"][0]["creado_por"] == "Administrador"
    assert len(_archivos(v["id"])) == 7                      # la dada de baja conserva su archivo
    assert "ya está dada de baja" in error(api.post(f"/api/fotos/{extras[0]}/baja"))


def test_las_fotos_siguen_al_vehiculo_aunque_cambie_de_duenio(api):
    ana, beto = cliente(api, "Ana Ficticia"), cliente(api, "Beto Ficticio")
    v = vehiculo(api, "AAA123", ana["id"], desde="2026-01-01")
    ok(_subir(api, v["id"], "frente"))
    ok(api.post(f"/api/vehiculos/{v['id']}/venta", json={"cliente_id": beto["id"], "fecha": "2026-02-01"}))
    assert ok(api.get(f"/api/vehiculos/{v['id']}"))["fotos_vigentes"]["frente"] is not None


def test_remolque_sin_dominio_propio_queda_vinculado_con_101(api):
    cl = cliente(api)
    camion = vehiculo(api, "AB123CD", cl["id"], categoria="N3")
    r = vehiculo(api, "", cl["id"], categoria="O3", vinculado_a=camion["id"])
    assert r["dominio"] == "101-AB123CD" and r["vinculado"]["dominio"] == "AB123CD"
    assert [x["dominio"] for x in ok(api.get(f"/api/vehiculos/{camion['id']}"))["remolques"]] == ["101-AB123CD"]
    # se busca con o sin guion, también desde clientes
    assert [x["id"] for x in ok(api.get("/api/vehiculos?q=101ab"))] == [r["id"]]
    assert [x["id"] for x in ok(api.get("/api/vehiculos?q=101-AB123"))] == [r["id"]]
    assert ok(api.get("/api/clientes?q=101-ab123cd"))
    # varios remolques en el mismo vehículo: siempre 101-, con (1), (2)... atrás; editar uno conserva su número; se reusa el libre más bajo
    r2 = vehiculo(api, "", cl["id"], categoria="O1", vinculado_a=camion["id"])
    r3 = vehiculo(api, "", cl["id"], categoria="O1", vinculado_a=camion["id"])
    assert (r2["dominio"], r3["dominio"]) == ("101-AB123CD (1)", "101-AB123CD (2)")
    assert ok(api.put(f"/api/vehiculos/{r2['id']}", json={"categoria": "O2", "vinculado_a": camion["id"]}))["dominio"] == "101-AB123CD (1)"
    ok(api.put(f"/api/vehiculos/{r2['id']}", json={"dominio": "AD111AA", "categoria": "O2"}))
    r4 = vehiculo(api, "", cl["id"], categoria="O1", vinculado_a=camion["id"])
    assert r4["dominio"] == "101-AB123CD (1)"
    # solo remolques se vinculan, y no a otro remolque ni a sí mismo
    assert "Solo un remolque" in error(api.post("/api/vehiculos", json={
        "cliente_id": cl["id"], "categoria": "M1", "vinculado_a": camion["id"]}))
    assert "es un remolque" in error(api.post("/api/vehiculos", json={
        "cliente_id": cl["id"], "categoria": "O1", "vinculado_a": r["id"]}))
    assert "a sí mismo" in error(api.put(f"/api/vehiculos/{r['id']}", json={"categoria": "O3", "vinculado_a": r["id"]}))
    # corregir el dominio del camión corrige el del remolque; el camión no puede pasar a remolque
    ok(api.put(f"/api/vehiculos/{camion['id']}", json={"dominio": "AB123CE", "categoria": "N3"}))
    assert ok(api.get(f"/api/vehiculos/{r['id']}"))["dominio"] == "101-AB123CE"
    assert ok(api.get(f"/api/vehiculos/{r3['id']}"))["dominio"] == "101-AB123CE (2)"
    assert "no puede pasar a ser un remolque" in error(api.put(f"/api/vehiculos/{camion['id']}", json={"dominio": "AB123CE", "categoria": "O4"}))
    assert "remolques vinculados" in error(api.delete(f"/api/vehiculos/{camion['id']}"))
    # con dominio propio deja de estar vinculado
    p = ok(api.put(f"/api/vehiculos/{r['id']}", json={"dominio": "AC456DE", "categoria": "O3"}))
    assert p["dominio"] == "AC456DE" and p["vinculado_a"] is None and p["vinculado"] is None
