"""Opciones globales: valores por defecto, ritmo de las alertas (aparece N / urgente M, M <= N), validación en el
servidor, solo administrador, contraseña SMTP CIFRADA que nunca sale por la API, historial, migración de la config
vieja (avisos_vigencia y contraseña en texto plano) y que polizas.py use el mismo ritmo."""
import json

import pytest

from app import db, opciones, secretos
from app.servicios import ErrorDeNegocio
from tests.ayudas import cliente, dias, error, ok, poliza, usuario_comun, vehiculo
from tests.test_api import api  # noqa: F401


def test_valores_por_defecto(api):
    op = ok(api.get("/api/opciones"))
    assert (op["aviso_vigencia"], op["urgente_vigencia"]) == (15, 3)
    assert (op["aviso_cuota"], op["urgente_cuota"]) == (7, 3)
    assert (op["aviso_documentacion"], op["urgente_documentacion"]) == (30, 3)
    assert "avisos_vigencia" not in op
    assert (op["resumen_dia"], op["resumen_hora"]) == ("lunes", "08:00")
    assert op["mail_destinatarios"] == [] and op["smtp_password_cargada"] is False and op["mail_configurado"] is False
    assert "smtp_password" not in op and op["smtp_password_error"] == ""


def test_solo_administrador(api):
    h = usuario_comun(api)
    assert api.get("/api/opciones", headers=h).status_code == 403
    assert api.patch("/api/opciones", json={"aviso_cuota": 5}, headers=h).status_code == 403
    assert ok(api.get("/api/opciones"))["aviso_cuota"] == 7


def test_ritmo_enteros_y_urgente_no_mayor_que_aviso(api):
    for clave in ("aviso_vigencia", "aviso_cuota", "aviso_documentacion"):
        for malo in ("0", "-3", "abc", "1.5", "400", "", None):
            assert error(api.patch("/api/opciones", json={clave: malo}))
    for clave in ("urgente_vigencia", "urgente_cuota", "urgente_documentacion"):
        for malo in ("-1", "x", "2.5", "400", "", None):
            assert error(api.patch("/api/opciones", json={clave: malo}))
    op = ok(api.patch("/api/opciones", json={"aviso_vigencia": "20", "urgente_vigencia": "5", "urgente_cuota": 0}))
    assert (op["aviso_vigencia"], op["urgente_vigencia"], op["urgente_cuota"]) == (20, 5, 0)   # 0 = solo el último día
    # M <= N, también contra el valor guardado del otro número del par
    assert "no puede ser mayor" in error(api.patch("/api/opciones", json={"urgente_vigencia": 21}))
    assert "no puede ser mayor" in error(api.patch("/api/opciones", json={"aviso_vigencia": 4}))
    assert "documentación" in error(api.patch("/api/opciones", json={"aviso_documentacion": 2}))   # urgente 3
    assert ok(api.patch("/api/opciones", json={"aviso_vigencia": 5, "urgente_vigencia": 5}))["aviso_vigencia"] == 5
    # si una falla no se guarda ninguna
    assert error(api.patch("/api/opciones", json={"aviso_cuota": 3, "aviso_documentacion": 0}))
    op = ok(api.get("/api/opciones"))
    assert (op["aviso_cuota"], op["aviso_documentacion"], op["aviso_vigencia"], op["urgente_vigencia"]) == (7, 30, 5, 5)


def test_destinatarios_validos_y_sin_repetir(api):
    assert "no es una dirección" in error(api.patch("/api/opciones", json={"mail_destinatarios": ["sin-arroba"]}))
    assert "repetido" in error(api.patch("/api/opciones", json={"mail_destinatarios": ["a@ejemplo.com", "A@Ejemplo.com"]}))
    op = ok(api.patch("/api/opciones", json={"mail_destinatarios": ["Productor@Ejemplo.com", "otra@ejemplo.com"]}))
    assert op["mail_destinatarios"] == ["productor@ejemplo.com", "otra@ejemplo.com"]
    assert ok(api.patch("/api/opciones", json={"mail_destinatarios": []}))["mail_destinatarios"] == []


def config_cruda(clave):
    with db.transaccion() as c:
        r = c.execute("SELECT valor FROM config WHERE clave=?", (clave,)).fetchone()
    return json.loads(r["valor"]) if r else None


def test_smtp_y_la_contrasenia_nunca_vuelve(api):
    op = ok(api.patch("/api/opciones", json={"smtp_servidor": "smtp.ejemplo.com", "smtp_puerto": "465",
                                             "smtp_usuario": "cuenta@ejemplo.com", "smtp_password": "secreto-123",
                                             "smtp_remitente": "avisos@ejemplo.com", "smtp_seguridad": "SSL",
                                             "mail_destinatarios": ["productor@ejemplo.com"]}))
    assert op["smtp_password_cargada"] and op["mail_configurado"] and op["smtp_seguridad"] == "ssl" and op["smtp_puerto"] == 465
    for r in (api.get("/api/opciones"), api.get("/api/historial/opciones/1")):
        assert "secreto-123" not in r.text
    # vacía = deja la que estaba; borrar la saca
    assert ok(api.patch("/api/opciones", json={"smtp_password": "", "smtp_servidor": "smtp2.ejemplo.com"}))["smtp_password_cargada"]
    assert not ok(api.patch("/api/opciones", json={"smtp_password_borrar": True}))["smtp_password_cargada"]
    assert config_cruda("smtp_password") == ""
    for clave, malo in (("smtp_puerto", "0"), ("smtp_puerto", "70000"), ("smtp_seguridad", "starttls2"),
                        ("smtp_remitente", "no-es-mail")):
        assert error(api.patch("/api/opciones", json={clave: malo}))


def test_contrasenia_cifrada_con_la_clave_aparte(api):
    ok(api.patch("/api/opciones", json={"smtp_password": "secreto-123"}))
    guardada = config_cruda("smtp_password")
    assert guardada.startswith("fernet:") and "secreto-123" not in guardada
    # en el archivo de la base no aparece en ningún lado; la clave está en otro archivo, al lado
    assert b"secreto-123" not in db.DB_PATH.read_bytes()
    assert secretos.ruta_clave().parent == db.DB_PATH.parent and secretos.ruta_clave().is_file()
    with db.transaccion() as c:
        assert opciones.password_smtp(opciones._leer(c)) == "secreto-123"
    # la misma contraseña otra vez no es un cambio (no deja historial)
    antes = len(ok(api.get("/api/historial/opciones/1")))
    ok(api.patch("/api/opciones", json={"smtp_password": "secreto-123"}))
    assert len(ok(api.get("/api/historial/opciones/1"))) == antes


def test_sin_la_clave_avisa_que_hay_que_volver_a_cargarla(api):
    """Copiar solo el .db (o perder data/clave_secretos.key): nunca un 500, el aviso claro y se arregla cargándola."""
    ok(api.patch("/api/opciones", json={"smtp_password": "secreto-123"}))
    secretos.ruta_clave().unlink()
    op = ok(api.get("/api/opciones"))
    assert op["smtp_password_cargada"] and "Volvé a cargar la contraseña del mail" in op["smtp_password_error"]
    with db.transaccion() as c:
        guardadas = opciones._leer(c)
    with pytest.raises(ErrorDeNegocio, match="Volvé a cargar"):
        opciones.password_smtp(guardadas)
    # una clave distinta (otra instalación) tampoco descifra
    secretos.ruta_clave().write_bytes(secretos.Fernet.generate_key())
    assert "Volvé a cargar" in ok(api.get("/api/opciones"))["smtp_password_error"]
    # una clave dañada: igual, sin 500; al cargar la contraseña de nuevo se reemplaza y queda legible
    secretos.ruta_clave().write_bytes(b"esto no es una clave")
    assert "Volvé a cargar" in ok(api.get("/api/opciones"))["smtp_password_error"]
    op = ok(api.patch("/api/opciones", json={"smtp_password": "nueva-456"}))
    assert op["smtp_password_error"] == ""
    with db.transaccion() as c:
        assert opciones.password_smtp(opciones._leer(c)) == "nueva-456"


def test_dia_y_hora_del_resumen(api):
    assert ok(api.patch("/api/opciones", json={"resumen_dia": "Miércoles", "resumen_hora": "8"}))["resumen_hora"] == "08:00"
    assert ok(api.get("/api/opciones"))["resumen_dia"] == "miercoles"
    assert ok(api.patch("/api/opciones", json={"resumen_hora": "17.30"}))["resumen_hora"] == "17:30"
    for clave, malo in (("resumen_dia", "feriado"), ("resumen_hora", "25:00"), ("resumen_hora", "8:75"), ("resumen_hora", "")):
        assert error(api.patch("/api/opciones", json={clave: malo}))


def test_historial_de_opciones(api):
    ok(api.patch("/api/opciones", json={"aviso_cuota": 9, "smtp_password": "otra-clave"}))
    ok(api.patch("/api/opciones", json={"aviso_cuota": 9}))   # no cambió nada: no deja renglón
    h = ok(api.get("/api/historial/opciones/1"))
    assert len(h) == 1 and h[0]["antes"] == {"aviso_cuota": 7, "smtp_password": "(vacía)"}
    assert h[0]["despues"] == {"aviso_cuota": 9, "smtp_password": "(cargada)"} and h[0]["usuario"] == "Administrador"


def escribir_config(**claves):
    with db.transaccion() as c:
        for k, v in claves.items():
            c.execute("INSERT INTO config (clave, valor) VALUES (?, ?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                      (k, json.dumps(v)))


def test_migracion_de_la_config_vieja(api):
    """Una base de la versión anterior: lista avisos_vigencia y contraseña en texto plano. Al arrancar pasan a
    aviso_vigencia = el mayor y a cifrada, una sola vez (correr inicializar de nuevo no cambia nada)."""
    escribir_config(avisos_vigencia=[45, 20, 7], smtp_password="vieja-en-claro")
    db.inicializar()
    op = ok(api.get("/api/opciones"))
    assert (op["aviso_vigencia"], op["urgente_vigencia"]) == (45, 3) and op["smtp_password_error"] == ""
    assert config_cruda("avisos_vigencia") is None
    assert config_cruda("smtp_password").startswith("fernet:") and b"vieja-en-claro" not in db.DB_PATH.read_bytes()
    with db.transaccion() as c:
        assert opciones.password_smtp(opciones._leer(c)) == "vieja-en-claro"
    h = ok(api.get("/api/historial/opciones/1"))
    assert [(x["accion"], x["usuario"]) for x in h] == [("migracion", "Sistema")] * 2
    assert "vieja-en-claro" not in json.dumps(h)
    db.inicializar()
    assert len(ok(api.get("/api/historial/opciones/1"))) == 2   # idempotente
    # si aviso_vigencia ya estaba guardado manda ese; un N chico baja el urgente para que siga valiendo M <= N
    escribir_config(avisos_vigencia=[60])
    db.inicializar()
    assert ok(api.get("/api/opciones"))["aviso_vigencia"] == 45 and config_cruda("avisos_vigencia") is None
    with db.transaccion() as c:
        c.execute("DELETE FROM config WHERE clave IN ('aviso_vigencia', 'urgente_vigencia')")
    escribir_config(avisos_vigencia=[2])
    db.inicializar()
    op = ok(api.get("/api/opciones"))
    assert (op["aviso_vigencia"], op["urgente_vigencia"]) == (2, 2)
    # una lista ilegible se descarta y quedan los de fábrica
    with db.transaccion() as c:
        c.execute("DELETE FROM config WHERE clave IN ('aviso_vigencia', 'urgente_vigencia')")
    escribir_config(avisos_vigencia="basura")
    db.inicializar()
    op = ok(api.get("/api/opciones"))
    assert (op["aviso_vigencia"], op["urgente_vigencia"]) == (15, 3) and config_cruda("avisos_vigencia") is None


def test_por_vencer_de_polizas_usa_el_mismo_ritmo(api):
    cl = cliente(api)
    v = vehiculo(api, "AAA123", cl["id"])
    p = ok(poliza(api, "1", desde=dias(-100), hasta=dias(16), vehiculo_id=v["id"]))
    assert p["estado"] == "vigente"   # 16 > 15 (aparece, de fábrica)
    assert ok(api.patch("/api/opciones", json={"aviso_vigencia": 16}))
    assert ok(api.get(f"/api/polizas/{p['id']}"))["estado"] == "por_vencer"


def test_migracion_de_avisar_cuotas_global_a_cada_poliza(api):
    """Hasta la 0.1.4 avisar_cuotas era UNA opción para todas. Prendida: al arrancar se prende la campanita de cada
    póliza no anulada y la clave vieja se borra (una sola vez). Apagada: solo se borra la clave."""
    from tests.ayudas import cliente, poliza
    cl = cliente(api)
    p1 = ok(poliza(api, "1", cliente_id=cl["id"]))
    p2 = ok(poliza(api, "2", cliente_id=cl["id"]))
    ok(api.post(f"/api/polizas/{p2['id']}/anular", json={"motivo": "prueba"}))
    escribir_config(avisar_cuotas=True)
    db.inicializar()
    assert config_cruda("avisar_cuotas") is None
    assert ok(api.get(f"/api/polizas/{p1['id']}"))["avisar_cuotas"] == 1
    assert ok(api.get(f"/api/polizas/{p2['id']}"))["avisar_cuotas"] == 0
    assert [x["accion"] for x in ok(api.get("/api/historial/opciones/1"))] == ["migracion"]
    ok(api.post(f"/api/polizas/{p1['id']}/avisar-cuotas", json={"activo": False}))
    escribir_config(avisar_cuotas=False)
    db.inicializar()
    assert config_cruda("avisar_cuotas") is None and ok(api.get(f"/api/polizas/{p1['id']}"))["avisar_cuotas"] == 0
