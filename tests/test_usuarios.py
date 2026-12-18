"""Usuarios: alta, roles, baja, contraseñas, y que nunca quede el sistema sin administrador."""
from tests.test_api import api, error  # noqa: F401  (fixture con el admin ya logueado)


def entrar(api, legajo, password):
    r = api.post("/api/auth/login", json={"legajo": legajo, "password": password}, headers={"Authorization": ""})
    return r


def como(api, token):
    return {"Authorization": f"Bearer {token}"}


def test_alta_con_contrasena_provisoria(api):
    assert "6 caracteres" in error(api.post("/api/usuarios", json={"legajo": 20, "nombre": "Juan", "password": "123"}))
    assert "legajo" in error(api.post("/api/usuarios", json={"legajo": "abc", "nombre": "Juan", "password": "123456"}))
    assert "Falta el nombre" in error(api.post("/api/usuarios", json={"legajo": 20, "nombre": " ", "password": "123456"}))
    u = api.post("/api/usuarios", json={"legajo": 20, "nombre": "Juan", "password": "123456"}).json()
    assert (u["es_admin"], u["debe_cambiar"]) == (0, 1)
    assert "Ya existe" in error(api.post("/api/usuarios", json={"legajo": 20, "nombre": "Otro", "password": "123456"}))
    tok = entrar(api, 20, "123456").json()["token"]
    # con la provisoria solo puede ver quién es y cambiarla
    assert api.get("/api/auth/yo", headers=como(api, tok)).json()["debe_cambiar"] is True
    assert api.get("/api/actualizacion", headers=como(api, tok)).status_code == 403
    assert "actual no es correcta" in error(api.post("/api/auth/password", json={"actual": "mal", "nueva": "propia1"}, headers=como(api, tok)))
    assert "distinta" in error(api.post("/api/auth/password", json={"actual": "123456", "nueva": "123456"}, headers=como(api, tok)))
    assert api.post("/api/auth/password", json={"actual": "123456", "nueva": "propia1"}, headers=como(api, tok)).status_code == 200
    assert api.get("/api/actualizacion", headers=como(api, tok)).status_code == 200
    # un usuario común usa la app pero no maneja usuarios
    assert api.get("/api/usuarios", headers=como(api, tok)).status_code == 403
    assert api.post("/api/usuarios", json={"legajo": 99, "nombre": "X", "password": "123456"}, headers=como(api, tok)).status_code == 403


def test_baja_cierra_la_sesion_y_reactivar_la_devuelve(api):
    api.post("/api/usuarios", json={"legajo": 21, "nombre": "Ana", "password": "123456"})
    tok = entrar(api, 21, "123456").json()["token"]
    api.post("/api/usuarios/21/baja")
    assert api.get("/api/auth/yo", headers=como(api, tok)).status_code == 401
    assert entrar(api, 21, "123456").status_code == 401
    api.post("/api/usuarios/21/alta")
    assert entrar(api, 21, "123456").status_code == 200


def test_siempre_queda_un_administrador(api):
    assert "a vos mismo" in error(api.post("/api/usuarios/1/baja"))
    assert "único administrador" in error(api.put("/api/usuarios/1", json={"nombre": "Administrador", "es_admin": False}))
    # con un segundo administrador, el primero sí puede dejar de serlo
    api.post("/api/usuarios", json={"legajo": 30, "nombre": "Jefa", "password": "123456", "es_admin": True})
    assert api.put("/api/usuarios/1", json={"nombre": "Administrador", "es_admin": False}).json()["es_admin"] == 0
    # y el cambio de rol vale al instante: ya no puede manejar usuarios
    assert api.get("/api/usuarios").status_code == 403


def test_restablecer_contrasena(api):
    api.post("/api/usuarios", json={"legajo": 22, "nombre": "Luis", "password": "123456"})
    tok = entrar(api, 22, "123456").json()["token"]
    assert "Cambiar contraseña" in error(api.post("/api/usuarios/1/password", json={"password": "nueva123"}))
    assert api.post("/api/usuarios/22/password", json={"password": "olvido1"}).json()["debe_cambiar"] == 1
    assert api.get("/api/auth/yo", headers=como(api, tok)).status_code == 401   # sesión vieja cerrada
    assert entrar(api, 22, "123456").status_code == 401
    assert entrar(api, 22, "olvido1").json()["usuario"]["debe_cambiar"] is True


def test_usuario_inexistente(api):
    assert "No existe" in error(api.post("/api/usuarios/777/baja"), 404)
    assert "No existe" in error(api.put("/api/usuarios/777", json={"nombre": "X", "es_admin": False}), 404)


def test_cambiar_la_propia_contrasena_cierra_las_otras_sesiones(api):
    otra = entrar(api, 1, "clave-admin").json()["token"]
    assert api.post("/api/auth/password", json={"actual": "clave-admin", "nueva": "clave-nueva"}).status_code == 200
    assert api.get("/api/auth/yo").status_code == 200                           # la actual sigue
    assert api.get("/api/auth/yo", headers=como(api, otra)).status_code == 401   # la otra se cerró


def test_novedades_se_marcan_una_vez_por_usuario(api):
    from app.version import VERSION
    yo = api.get("/api/auth/yo").json()
    assert yo["version"] == VERSION and yo["novedades_vistas"] == ""
    assert api.post("/api/novedades/vistas").status_code == 200
    assert api.get("/api/auth/yo").json()["novedades_vistas"] == VERSION
