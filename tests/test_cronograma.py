"""Cronograma: proyección de cuotas (pura) y GET /api/cronograma por mes y por año."""
from app import cronograma
from tests.ayudas import cliente, error, ok, poliza, vehiculo
from tests.test_api import api  # noqa: F401


def test_proyeccion_sin_correr_el_dia():
    assert cronograma.proyectar_cuotas(2, 4, "2026-01-31", 1, "2026-12-31") == [
        (2, "2026-01-31", False), (3, "2026-02-28", True), (4, "2026-03-31", True)]


def test_proyeccion_no_pasa_de_la_vigencia_ni_de_las_cuotas():
    assert cronograma.proyectar_cuotas(1, 12, "2026-01-15", 3, "2026-07-15") == [
        (1, "2026-01-15", False), (2, "2026-04-15", True)]   # la del 15/07 ya no está en vigencia
    assert cronograma.proyectar_cuotas(3, 3, "2026-01-15", 1, "2027-01-01") == [(3, "2026-01-15", False)]
    assert cronograma.proyectar_cuotas(1, 6, "2026-01-15", 0, "2027-01-01") == [(1, "2026-01-15", False)]   # sin frecuencia
    assert cronograma.proyectar_cuotas(1, 6, "2026-01-15", 1, "2027-01-01", limite="2026-03-01") == [
        (1, "2026-01-15", False), (2, "2026-02-15", True)]


def test_cronograma_por_mes_y_por_anio(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    p = ok(poliza(api, "1", desde="2026-01-10", hasta="2026-04-10", vehiculo_id=v["id"], cantidad_cuotas=3,
                  frecuencia_refacturacion="mensual", primer_vencimiento="2026-01-15"))
    ok(api.post(f"/api/polizas/{p['id']}/avisar-cuotas", json={"activo": True}))   # la campanita, apagada de fábrica
    ok(api.post(f"/api/polizas/{p['id']}/pagos", json={"fecha_pago": "2026-01-14"}))   # cuota 2 vence 15/02
    anulada = ok(poliza(api, "2", desde="2026-05-01", hasta="2026-06-01", vehiculo_id=v["id"]))
    ok(api.post(f"/api/polizas/{anulada['id']}/anular", json={"motivo": "prueba"}))
    vtv = next(t["id"] for t in ok(api.get("/api/documento-tipos")) if t["nombre"] == "VTV")
    ok(api.post("/api/documentos", json={"tipo_id": vtv, "vehiculo_id": v["id"], "numero": "V-1", "vencimiento": "2026-03-20"}))

    def mes(m):
        return [(e["tipo"], e["fecha"], e["numero_cuota"], e["estimada"], e["pagada"])
                for e in ok(api.get(f"/api/cronograma?anio=2026&mes={m}"))["eventos"]]

    assert mes(1) == [("cuota", "2026-01-15", 1, False, True)]
    assert mes(2) == [("cuota", "2026-02-15", 2, False, False)]
    assert mes(3) == [("cuota", "2026-03-15", 3, True, False), ("documentacion", "2026-03-20", None, False, False)]
    assert mes(4) == [("vigencia", "2026-04-10", None, False, False)]
    assert mes(5) == [] and mes(6) == []   # la anulada no aparece
    r = ok(api.get("/api/cronograma?anio=2026&mes=3"))
    assert sorted(r["por_dia"]) == ["2026-03-15", "2026-03-20"] and (r["desde"], r["hasta"]) == ("2026-03-01", "2026-03-31")
    assert "estimada" in r["por_dia"]["2026-03-15"][0]["texto"]
    a = ok(api.get("/api/cronograma?anio=2026"))
    assert sorted(a["por_mes"], key=int) == [str(m) for m in range(1, 13)] and len(a["eventos"]) == 5
    assert [len(a["por_mes"][str(m)]) for m in (1, 2, 3, 4, 5)] == [1, 1, 2, 1, 0]
    assert "mes" in error(api.get("/api/cronograma?anio=2026&mes=13"))
    assert "año" in error(api.get("/api/cronograma?anio=abc"))
    assert ok(api.get("/api/cronograma"))["anio"] >= 2026   # sin año: el actual
