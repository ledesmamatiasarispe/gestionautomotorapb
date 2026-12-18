"""Datos inventados y atajos para los tests del dominio (nunca datos reales del Excel)."""
from datetime import date, timedelta

from tests.test_api import error  # noqa: F401  (se reexporta para los tests)

JPG = b"\xff\xd8\xff\xe0" + b"\x00JFIF" + b"x" * 200
PNG = b"\x89PNG\r\n\x1a\n" + b"y" * 200
PDF = b"%PDF-1.4\n" + b"z" * 200
EXE = b"MZ\x90\x00" + b"w" * 200


def dias(n: int) -> str:
    """La fecha de hoy corrida n días, en ISO."""
    return (date.today() + timedelta(days=n)).isoformat()


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def compania(api, nombre="La Segunda") -> int:
    return next(c["id"] for c in ok(api.get("/api/companias?incluir_baja=true")) if c["nombre"] == nombre)


def cliente(api, nombre="Gómez Ficticio, Ana", **datos) -> dict:
    return ok(api.post("/api/clientes", json={"apellido_nombre": nombre, **datos}))


def vehiculo(api, dominio, cliente_id, **datos) -> dict:
    return ok(api.post("/api/vehiculos", json={"dominio": dominio, "cliente_id": cliente_id, "marca": "Marca X",
                                               "modelo": "Modelo Y", "tipo": "AUTOMOTOR", "categoria": "M1", "anio": 2015, "uso": "PARTICULAR",
                                               **datos}))


def flota(api, cliente_id, nombre="Reparto") -> dict:
    return ok(api.post("/api/flotas", json={"nombre": nombre, "cliente_id": cliente_id}))


def poliza(api, numero, desde="2026-01-01", hasta="2027-01-01", compania_id=None, **datos):
    """Devuelve la respuesta (para poder mirar los errores)."""
    return api.post("/api/polizas", json={"compania_id": compania_id or compania(api), "numero": numero,
                                          "vigencia_desde": desde, "vigencia_hasta": hasta, **datos})


def usuario_comun(api, legajo=50) -> dict:
    """Un usuario no administrador ya logueado y con su contraseña propia: devuelve los headers."""
    ok(api.post("/api/usuarios", json={"legajo": legajo, "nombre": f"Usuario {legajo}", "password": "provisoria"}))
    tok = api.post("/api/auth/login", json={"legajo": legajo, "password": "provisoria"},
                   headers={"Authorization": ""}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    ok(api.post("/api/auth/password", json={"actual": "provisoria", "nueva": "propia123"}, headers=h))
    return h
