"""Flujos completos por la API, contra una base nueva (solo el administrador inicial).

La fixture `api` la reusan los demás archivos de tests: un TestClient con el administrador ya logueado y con
su contraseña de fábrica ya cambiada. Los tests del dominio se suman acá o en su propio archivo."""
import pytest
from fastapi.testclient import TestClient

from app import db, servicios as sv
from app.version import VERSION


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "prueba.db")
    from app.main import app
    with TestClient(app) as cliente:
        token = cliente.post("/api/auth/login", json={"legajo": 1, "password": "admin"}).json()["token"]
        cliente.headers["Authorization"] = f"Bearer {token}"
        # la contraseña de fábrica es provisoria: hasta cambiarla no se puede hacer otra cosa
        assert cliente.get("/api/usuarios").status_code == 403
        assert cliente.post("/api/auth/password", json={"actual": "admin", "nueva": "clave-admin"}).status_code == 200
        yield cliente


def error(r, status=400):
    assert r.status_code == status, r.text
    return r.json()["detail"]


def test_sin_sesion_no_se_entra(api):
    assert api.get("/api/usuarios", headers={"Authorization": ""}).status_code == 401
    assert api.get("/api/auth/yo", headers={"Authorization": "Bearer inventado"}).status_code == 401
    assert error(api.post("/api/auth/login", json={"legajo": 1, "password": "mal"}), 401)
    assert "número" in error(api.post("/api/auth/login", json={"legajo": "abc", "password": "x"}))


def test_yo_y_salir(api):
    assert api.get("/api/auth/yo").json() == {"legajo": 1, "nombre": "Administrador", "es_admin": True, "debe_cambiar": False,
                                             "version": VERSION, "novedades_vistas": ""}
    assert api.post("/api/auth/logout").status_code == 200
    assert api.get("/api/auth/yo").status_code == 401   # la sesión cerrada ya no sirve


def test_la_pantalla_se_sirve(api):
    r = api.get("/", headers={"Authorization": ""})
    assert r.status_code == 200 and "<title>Gestión Automotor APB</title>" in r.text
    for archivo in ("app.js", "styles.css", "ayuda.js", "ayuda.css", "icono.svg", "logo.svg"):
        assert api.get("/static/" + archivo, headers={"Authorization": ""}).status_code == 200, archivo


def test_la_base_nueva_tiene_solo_al_administrador(api):
    assert [(u["legajo"], u["es_admin"]) for u in api.get("/api/usuarios").json()] == [(1, 1)]


# ── validadores compartidos (servicios.py): los usan todos los casos de uso ──

def test_numero_acepta_coma_y_rechaza_lo_que_no_es_numero():
    assert sv._numero("7,5", "el valor") == 7.5
    assert sv._numero("", "el valor") is None
    assert sv._numero("12", "el valor", entero=True) == 12
    for malo in ("abc", "nan", "inf", "-inf"):
        with pytest.raises(sv.ErrorDeNegocio, match="no es un número"):
            sv._numero(malo, "el valor")
    with pytest.raises(sv.ErrorDeNegocio, match="entre 0 y 10"):
        sv._numero("11", "el valor", maximo=10)
    with pytest.raises(sv.ErrorDeNegocio, match="entero"):
        sv._numero("1,5", "el valor", entero=True)


def test_texto_y_fecha():
    assert sv._texto("  hola ", "el nombre") == "hola"
    with pytest.raises(sv.ErrorDeNegocio, match="Falta el nombre"):
        sv._texto("   ", "el nombre")
    assert sv._texto(None, "la nota", obligatorio=False) == ""
    assert sv._fecha("2026-03-05T10:00", "la fecha") == "2026-03-05"
    assert sv._fecha("", "la fecha", obligatorio=False) is None
    with pytest.raises(sv.ErrorDeNegocio, match="no es una fecha"):
        sv._fecha("05/03/2026", "la fecha")
    with pytest.raises(sv.ErrorDeNegocio, match="elegir una de"):
        sv._opcion("x", ["a", "b"], "el tipo")


def test_pantalla_no_queda_vieja_en_el_navegador(api):
    """Después de actualizar, el celular no puede seguir usando un app.js guardado: links con ?v= y no-cache."""
    r = api.get("/")
    assert r.headers["cache-control"] == "no-cache" and 'src="/static/app.js?v=' in r.text
    assert api.get("/static/app.js").headers["cache-control"] == "no-cache"
