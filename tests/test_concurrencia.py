"""Varios usuarios a la vez: transaccion() serializa las escrituras (BEGIN IMMEDIATE), así lo que un caso de uso
valida leyendo no lo invalida otro entre la lectura y la escritura."""
import threading
import time

from app import polizas, servicios as sv
from tests.ayudas import cliente, compania, ok, vehiculo
from tests.test_api import api  # noqa: F401


def test_dos_polizas_superpuestas_cargadas_a_la_vez(api, monkeypatch):
    v = vehiculo(api, "AAA123", cliente(api)["id"])
    seg = compania(api)
    original = polizas._exigir_sin_superposicion

    def lento(*a, **k):
        original(*a, **k)
        time.sleep(0.5)   # la ventana entre validar e insertar, donde estaría la carrera

    monkeypatch.setattr(polizas, "_exigir_sin_superposicion", lento)
    resultados = []

    def cargar(numero):
        try:
            polizas.crear({"legajo": 1, "nombre": "Administrador"}, compania_id=seg, numero=numero, vehiculo_id=v["id"],
                          vigencia_desde="2026-01-01", vigencia_hasta="2027-01-01")
            resultados.append("ok")
        except Exception as e:  # noqa: BLE001  (se mira qué error fue)
            resultados.append(e)

    hilos = [threading.Thread(target=cargar, args=(n,)) for n in ("1", "2")]
    hilos[0].start()
    time.sleep(0.1)   # el segundo arranca mientras el primero está entre validar e insertar
    hilos[1].start()
    for h in hilos:
        h.join(20)
    assert resultados.count("ok") == 1, resultados
    perdedor = next(r for r in resultados if r != "ok")
    # el segundo esperó su turno y vio la póliza del primero: el mensaje de la regla, no "database is locked"
    assert isinstance(perdedor, sv.ErrorDeNegocio) and "ya está cubierto" in str(perdedor)
    assert len(ok(api.get("/api/polizas"))) == 1


def test_transaccion_anidada_reusa_la_conexion_y_deshace_solo_lo_suyo(api):
    """Varios casos de uso dentro de un `with transaccion()` van en UNA transacción (lo usa el importador): el de
    adentro que falla deshace solo lo suyo; el de afuera que falla deshace todo, también lo de los de adentro."""
    from app import clientes, db
    u = {"legajo": None, "nombre": "Prueba"}
    with db.transaccion() as c:
        clientes.crear(u, apellido_nombre="Queda Ficticio")
        try:
            with db.transaccion() as c2:
                assert c2 is c
                clientes.crear(u, apellido_nombre="Se Deshace Ficticio")
                clientes.crear(u, apellido_nombre="X", mail="sin-arroba")   # falla: deshace este bloque
        except sv.ErrorDeNegocio:
            pass
    assert [x["apellido_nombre"] for x in clientes.listar()] == ["Queda Ficticio"]
    try:
        with db.transaccion():
            clientes.crear(u, apellido_nombre="Tampoco Ficticio")
            raise RuntimeError("falla el de afuera")
    except RuntimeError:
        pass
    assert [x["apellido_nombre"] for x in clientes.listar()] == ["Queda Ficticio"]
    # el historial sigue la misma suerte que el cambio
    assert [h["accion"] for h in sv.historial("cliente", clientes.listar()[0]["id"])] == ["alta"]
