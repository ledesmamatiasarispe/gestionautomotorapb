"""API y archivos de la pantalla. Rutas delgadas: leen el pedido, llaman a servicios y devuelven el resultado.

Los cuerpos llegan como dict y se pasan crudos a servicios: es ahí donde se valida, así un "7,5" o una
fecha mal escrita termina en un mensaje claro (400) y no en un error interno.
Lista completa de rutas, con su body y su respuesta, en docs/api.txt.

PERMISOS (decidido en el núcleo del backend, 2026-11-04): ver y consultar, cualquier usuario logueado (Usuario);
cargar, editar, dar de baja/reactivar, vender, fotos, pagos, renovar y anular, también cualquier usuario logueado.
Solo administrador (Admin): ELIMINAR cualquier cosa, manejar las COMPAÑÍAS (alta, edición, baja), reactivar una
póliza anulada y borrar el último pago (las dos para corregir errores), y los usuarios.
Alertas, cronograma y documentación (alta, edición, renovación, baja): cualquier usuario. Solo administrador: las
OPCIONES (verlas y cambiarlas), el catálogo de TIPOS de documentación, el mail (prueba, envíos, vista previa, estado)
y eliminar un documento.
"""
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import (actualizador, adjuntos, alertas, auth, clientes, companias, correo, cronograma, documentacion, flotas,
               importar_version, opciones, polizas, servicios as sv, usuarios, vehiculos)
from .db import inicializar
from .version import NOMBRE, VERSION

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def _inicio(_app):
    inicializar()
    actualizador.buscar_en_segundo_plano()
    correo.iniciar_programador()   # AUTO_MAIL=0 lo deja apagado
    yield
    correo.detener_programador()


app = FastAPI(title=NOMBRE, lifespan=_inicio)
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

Usuario = Depends(auth.usuario_actual)
Admin = Depends(auth.solo_admin)


@app.exception_handler(sv.ErrorDeNegocio)
async def _error_negocio(_req: Request, e: sv.ErrorDeNegocio):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(sv.NoEncontrado)
async def _no_encontrado(_req: Request, e: sv.NoEncontrado):
    return JSONResponse({"detail": str(e)}, status_code=404)


_SIN_CACHE = {"Cache-Control": "no-cache"}


@app.middleware("http")
async def _revalidar_pantalla(req: Request, siguiente):
    """Sin esto el navegador (sobre todo el del celular) se queda días con un app.js viejo después de actualizar:
    no-cache lo obliga a preguntar cada vez, y si no cambió el servidor contesta 304 sin mandarlo de nuevo."""
    r = await siguiente(req)
    if req.url.path.startswith("/static/"):
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/", include_in_schema=False)
def pantalla():
    """index.html con ?v=<fecha del archivo> en cada .js/.css: un cambio de la pantalla es una dirección nueva y el
    navegador no puede usar la copia vieja aunque la tenga guardada."""
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'(src|href)="/static/([^"?]+\.(?:js|css))"',
                  lambda m: f'{m[1]}="/static/{m[2]}?v={int((FRONTEND / m[2]).stat().st_mtime)}"', html)
    return HTMLResponse(html, headers=_SIN_CACHE)


# ── sesión ──
@app.post("/api/auth/login")
def login(body: dict = Body(...)):
    try:
        legajo = int(str(body.get("legajo", "")).strip())
    except ValueError:
        raise sv.ErrorDeNegocio("El legajo es un número.")
    return auth.login(legajo, str(body.get("password", "")))


Sesion = Depends(auth.sesion)


@app.post("/api/auth/logout")
def logout(u: dict = Sesion):
    auth.logout(u["token"])
    return {"ok": True}


@app.get("/api/auth/yo")
def yo(u: dict = Sesion):
    return {**{k: u[k] for k in ("legajo", "nombre", "es_admin", "debe_cambiar")},
            "version": VERSION, "novedades_vistas": usuarios.novedades_vistas(u["legajo"])}


@app.post("/api/novedades/vistas")
def marcar_novedades_vistas(u: dict = Sesion):
    """La guía de novedades se muestra UNA vez por usuario después de actualizar (en cualquier PC o celular)."""
    usuarios.marcar_novedades_vistas(u["legajo"], VERSION)
    return {"ok": True}


@app.post("/api/auth/password")
def cambiar_mi_password(body: dict = Body(...), u: dict = Sesion):
    usuarios.cambiar_password(u, actual=body.get("actual"), nueva=body.get("nueva"))
    return {"ok": True}


# ── versión y actualizaciones ──
@app.get("/api/version")
def version():
    """Sin sesión: la pantalla la consulta mientras la app se reinicia después de actualizar."""
    return {"version": VERSION}


@app.get("/api/actualizacion")
def estado_actualizacion(u: dict = Usuario):
    return actualizador.estado(es_admin=bool(u["es_admin"]))


@app.post("/api/actualizacion/buscar")
def buscar_actualizacion(u: dict = Admin):
    actualizador.buscar(forzar=True)
    return actualizador.estado(es_admin=True)


@app.post("/api/actualizacion/posponer")
def posponer_actualizacion(u: dict = Admin):
    return {"pospuesta_hasta": actualizador.posponer()}


@app.post("/api/actualizacion/instalar")
def instalar_actualizacion(u: dict = Admin):
    return actualizador.instalar()


# ── usuarios (solo administradores) ──
@app.get("/api/usuarios")
def listar_usuarios(u: dict = Admin):
    return usuarios.listar()


@app.post("/api/usuarios")
def crear_usuario(body: dict = Body(...), u: dict = Admin):
    return usuarios.crear(u, **{k: body.get(k) for k in ("legajo", "nombre", "password", "es_admin")})


@app.put("/api/usuarios/{legajo}")
def actualizar_usuario(legajo: int, body: dict = Body(...), u: dict = Admin):
    return usuarios.actualizar(u, legajo, nombre=body.get("nombre"), es_admin=bool(body.get("es_admin")))


@app.post("/api/usuarios/{legajo}/baja")
def baja_usuario(legajo: int, u: dict = Admin):
    return usuarios.cambiar_alta(u, legajo, activo=False)


@app.post("/api/usuarios/{legajo}/alta")
def alta_usuario(legajo: int, u: dict = Admin):
    return usuarios.cambiar_alta(u, legajo, activo=True)


@app.post("/api/usuarios/{legajo}/password")
def restablecer_password(legajo: int, body: dict = Body(...), u: dict = Admin):
    return usuarios.restablecer_password(u, legajo, password=body.get("password"))


# ── dominio ──
def _campos(body: dict, campos) -> dict:
    """Los campos conocidos del body, crudos (los valida el servicio). Los que no vienen llegan como None."""
    return {k: body.get(k) for k in campos}


def _archivo(a: dict) -> FileResponse:
    """Con sesión (header Bearer): la pantalla lo pide con fetch y lo muestra como blob, también las <img>."""
    return FileResponse(a["ruta"], media_type=a["tipo"], filename=a["nombre"],
                        content_disposition_type="inline" if a["es_imagen"] or a["tipo"] == "application/pdf" else "attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"})


@app.get("/api/historial/{entidad}/{entidad_id}")
def ver_historial(entidad: str, entidad_id: int, u: dict = Usuario):
    return sv.historial(entidad, entidad_id)


# ── compañías (ver: cualquiera; manejar: administrador) ──
@app.get("/api/companias")
def listar_companias(incluir_baja: bool = False, u: dict = Usuario):
    return companias.listar(incluir_baja)


@app.get("/api/companias/{compania_id}")
def ficha_compania(compania_id: int, u: dict = Usuario):
    return companias.ficha(compania_id)


@app.post("/api/companias")
def crear_compania(body: dict = Body(...), u: dict = Admin):
    return companias.crear(u, **_campos(body, companias.CAMPOS))


@app.put("/api/companias/{compania_id}")
def actualizar_compania(compania_id: int, body: dict = Body(...), u: dict = Admin):
    return companias.actualizar(u, compania_id, **_campos(body, companias.CAMPOS))


@app.post("/api/companias/{compania_id}/baja")
def baja_compania(compania_id: int, u: dict = Admin):
    return companias.cambiar_alta(u, compania_id, activa=False)


@app.post("/api/companias/{compania_id}/alta")
def alta_compania(compania_id: int, u: dict = Admin):
    return companias.cambiar_alta(u, compania_id, activa=True)


@app.delete("/api/companias/{compania_id}")
def eliminar_compania(compania_id: int, u: dict = Admin):
    companias.eliminar(u, compania_id)
    return {"ok": True}


# ── clientes ──
@app.get("/api/clientes")
def listar_clientes(q: str = "", incluir_baja: bool = False, u: dict = Usuario):
    return clientes.listar(q=q, incluir_baja=incluir_baja)


@app.get("/api/clientes/{cliente_id}")
def ficha_cliente(cliente_id: int, u: dict = Usuario):
    return clientes.ficha(cliente_id)


@app.post("/api/clientes")
def crear_cliente(body: dict = Body(...), u: dict = Usuario):
    return clientes.crear(u, **_campos(body, clientes.CAMPOS))


@app.put("/api/clientes/{cliente_id}")
def actualizar_cliente(cliente_id: int, body: dict = Body(...), u: dict = Usuario):
    return clientes.actualizar(u, cliente_id, **_campos(body, clientes.CAMPOS))


@app.post("/api/clientes/{cliente_id}/baja")
def baja_cliente(cliente_id: int, u: dict = Usuario):
    return clientes.cambiar_alta(u, cliente_id, activo=False)


@app.post("/api/clientes/{cliente_id}/alta")
def alta_cliente(cliente_id: int, u: dict = Usuario):
    return clientes.cambiar_alta(u, cliente_id, activo=True)


@app.delete("/api/clientes/{cliente_id}")
def eliminar_cliente(cliente_id: int, u: dict = Admin):
    clientes.eliminar(u, cliente_id)
    return {"ok": True}


# ── vehículos ──
_ALTA_VEHICULO = vehiculos.CAMPOS + ("cliente_id", "desde", "flota_id")


@app.get("/api/vehiculos")
def listar_vehiculos(q: str = "", incluir_baja: bool = False, sin_seguro: bool = False, cliente_id: int | None = None,
                     u: dict = Usuario):
    return vehiculos.listar(q=q, incluir_baja=incluir_baja, sin_seguro=sin_seguro, cliente_id=cliente_id)


@app.get("/api/vehiculos/{vehiculo_id}")
def ficha_vehiculo(vehiculo_id: int, u: dict = Usuario):
    return vehiculos.ficha(vehiculo_id)


@app.post("/api/vehiculos")
def crear_vehiculo(body: dict = Body(...), u: dict = Usuario):
    return vehiculos.crear(u, **_campos(body, _ALTA_VEHICULO))


@app.put("/api/vehiculos/{vehiculo_id}")
def actualizar_vehiculo(vehiculo_id: int, body: dict = Body(...), u: dict = Usuario):
    return vehiculos.actualizar(u, vehiculo_id, **_campos(body, vehiculos.CAMPOS))


@app.post("/api/vehiculos/{vehiculo_id}/baja")
def baja_vehiculo(vehiculo_id: int, u: dict = Usuario):
    return vehiculos.cambiar_alta(u, vehiculo_id, activo=False)


@app.post("/api/vehiculos/{vehiculo_id}/alta")
def alta_vehiculo(vehiculo_id: int, u: dict = Usuario):
    return vehiculos.cambiar_alta(u, vehiculo_id, activo=True)


@app.delete("/api/vehiculos/{vehiculo_id}")
def eliminar_vehiculo(vehiculo_id: int, u: dict = Admin):
    vehiculos.eliminar(u, vehiculo_id)
    return {"ok": True}


@app.post("/api/vehiculos/{vehiculo_id}/venta")
def vender_vehiculo(vehiculo_id: int, body: dict = Body(...), u: dict = Usuario):
    return vehiculos.vender(u, vehiculo_id, **_campos(body, ("cliente_id", "fecha")))


@app.post("/api/vehiculos/{vehiculo_id}/fotos")
async def subir_foto(vehiculo_id: int, archivo: UploadFile = File(...), posicion: str = Form(""),
                     descripcion: str = Form(""), u: dict = Usuario):
    datos = await archivo.read(adjuntos.MAX_ARCHIVO + 1)   # uno de más alcanza para saber que se pasó
    return vehiculos.subir_foto(u, vehiculo_id, posicion=posicion, nombre=archivo.filename, datos=datos,
                                descripcion=descripcion)


@app.get("/api/fotos/{foto_id}")
def ver_foto(foto_id: int, u: dict = Usuario):
    return _archivo(vehiculos.archivo_foto(foto_id))


@app.post("/api/fotos/{foto_id}/baja")
def baja_foto(foto_id: int, u: dict = Usuario):
    return vehiculos.baja_foto(u, foto_id)


# ── flotas ──
@app.get("/api/flotas")
def listar_flotas(cliente_id: int | None = None, incluir_baja: bool = False, u: dict = Usuario):
    return flotas.listar(cliente_id=cliente_id, incluir_baja=incluir_baja)


@app.get("/api/flotas/{flota_id}")
def ficha_flota(flota_id: int, u: dict = Usuario):
    return flotas.ficha(flota_id)


@app.post("/api/flotas")
def crear_flota(body: dict = Body(...), u: dict = Usuario):
    return flotas.crear(u, **_campos(body, ("nombre", "cliente_id", "notas")))


@app.put("/api/flotas/{flota_id}")
def actualizar_flota(flota_id: int, body: dict = Body(...), u: dict = Usuario):
    return flotas.actualizar(u, flota_id, **_campos(body, ("nombre", "notas")))


@app.post("/api/flotas/{flota_id}/baja")
def baja_flota(flota_id: int, u: dict = Usuario):
    return flotas.cambiar_alta(u, flota_id, activa=False)


@app.post("/api/flotas/{flota_id}/alta")
def alta_flota(flota_id: int, u: dict = Usuario):
    return flotas.cambiar_alta(u, flota_id, activa=True)


@app.delete("/api/flotas/{flota_id}")
def eliminar_flota(flota_id: int, u: dict = Admin):
    flotas.eliminar(u, flota_id)
    return {"ok": True}


@app.post("/api/flotas/{flota_id}/vehiculos")
def vincular_a_flota(flota_id: int, body: dict = Body(...), u: dict = Usuario):
    return flotas.agregar_vehiculo(u, flota_id, **_campos(body, ("vehiculo_id", "desde", "cobertura")))


@app.post("/api/flotas/{flota_id}/vehiculos/nuevo")
def alta_vehiculo_en_flota(flota_id: int, body: dict = Body(...), u: dict = Usuario):
    """El alta de vehiculos.crear con la flota: devuelve la ficha del vehículo nuevo."""
    return vehiculos.crear(u, **{**_campos(body, vehiculos.CAMPOS + ("desde", "cobertura")), "flota_id": flota_id})


@app.put("/api/flotas/{flota_id}/vehiculos/{vehiculo_id}/cobertura")
def cobertura_en_flota(flota_id: int, vehiculo_id: int, body: dict = Body(...), u: dict = Usuario):
    return flotas.cambiar_cobertura(u, flota_id, vehiculo_id, cobertura=body.get("cobertura"))


@app.post("/api/flotas/{flota_id}/vehiculos/{vehiculo_id}/quitar")
def quitar_de_flota(flota_id: int, vehiculo_id: int, body: dict = Body(default={}), u: dict = Usuario):
    return flotas.quitar_vehiculo(u, flota_id, vehiculo_id, fecha=body.get("fecha"))


# ── pólizas ──
@app.get("/api/polizas")
def listar_polizas(q: str = "", estado: str = "", compania_id: int | None = None, cliente_id: int | None = None,
                   incluir_anuladas: bool = False, u: dict = Usuario):
    return polizas.listar(q=q, estado=estado, compania_id=compania_id, cliente_id=cliente_id,
                          incluir_anuladas=incluir_anuladas)


@app.get("/api/polizas/{poliza_id}")
def ficha_poliza(poliza_id: int, u: dict = Usuario):
    return polizas.ficha(poliza_id)


@app.post("/api/polizas")
def crear_poliza(body: dict = Body(...), u: dict = Usuario):
    return polizas.crear(u, **_campos(body, polizas.CAMPOS))


@app.put("/api/polizas/{poliza_id}")
def actualizar_poliza(poliza_id: int, body: dict = Body(...), u: dict = Usuario):
    return polizas.actualizar(u, poliza_id, **_campos(body, polizas.CAMPOS))


@app.post("/api/polizas/{poliza_id}/renovar")
def renovar_poliza(poliza_id: int, body: dict = Body(default={}), u: dict = Usuario):
    return polizas.renovar(u, poliza_id, **_campos(body, polizas.CAMPOS))


@app.post("/api/polizas/{poliza_id}/avisar-cuotas")
def avisar_cuotas_poliza(poliza_id: int, body: dict = Body(...), u: dict = Usuario):
    return polizas.avisar_cuotas(u, poliza_id, activo=body.get("activo"), modo=body.get("modo"))


@app.post("/api/polizas/{poliza_id}/anular")
def anular_poliza(poliza_id: int, body: dict = Body(...), u: dict = Usuario):
    return polizas.anular(u, poliza_id, motivo=body.get("motivo"))


@app.post("/api/polizas/{poliza_id}/desanular")
def desanular_poliza(poliza_id: int, u: dict = Admin):
    return polizas.desanular(u, poliza_id)


@app.delete("/api/polizas/{poliza_id}")
def eliminar_poliza(poliza_id: int, u: dict = Admin):
    polizas.eliminar(u, poliza_id)
    return {"ok": True}


@app.post("/api/polizas/{poliza_id}/asegurados")
def agregar_asegurado(poliza_id: int, body: dict = Body(...), u: dict = Usuario):
    return polizas.agregar_asegurado(u, poliza_id, **_campos(body, ("cliente_id", "nombre", "documento")))


@app.delete("/api/polizas/{poliza_id}/asegurados/{asegurado_id}")
def quitar_asegurado(poliza_id: int, asegurado_id: int, u: dict = Usuario):
    return polizas.quitar_asegurado(u, poliza_id, asegurado_id)


@app.post("/api/polizas/{poliza_id}/pagos")
def pagar_cuota(poliza_id: int, body: dict = Body(...), u: dict = Usuario):
    return polizas.registrar_pago(u, poliza_id, **_campos(body, ("fecha_pago", "nuevo_vencimiento", "notas")))


@app.delete("/api/polizas/{poliza_id}/pagos/ultimo")
def borrar_ultimo_pago(poliza_id: int, u: dict = Admin):
    return polizas.eliminar_ultimo_pago(u, poliza_id)


@app.post("/api/polizas/{poliza_id}/adjunto")
async def subir_adjunto_poliza(poliza_id: int, archivo: UploadFile = File(...), u: dict = Usuario):
    datos = await archivo.read(adjuntos.MAX_ARCHIVO + 1)
    return polizas.subir_adjunto(u, poliza_id, nombre=archivo.filename, datos=datos)


@app.get("/api/poliza-adjuntos/{adjunto_id}")
def ver_adjunto_poliza(adjunto_id: int, u: dict = Usuario):
    return _archivo(polizas.archivo_adjunto(adjunto_id))


@app.post("/api/poliza-adjuntos/{adjunto_id}/baja")
def baja_adjunto_poliza(adjunto_id: int, u: dict = Usuario):
    return polizas.baja_adjunto(u, adjunto_id)


# ── documentación: tipos (catálogo, administrador) y documentos ──
@app.get("/api/documento-tipos")
def listar_documento_tipos(incluir_baja: bool = False, u: dict = Usuario):
    return documentacion.listar_tipos(incluir_baja)


@app.post("/api/documento-tipos")
def crear_documento_tipo(body: dict = Body(...), u: dict = Admin):
    return documentacion.crear_tipo(u, **_campos(body, ("nombre", "aplica_a")))


@app.put("/api/documento-tipos/{tipo_id}")
def actualizar_documento_tipo(tipo_id: int, body: dict = Body(...), u: dict = Admin):
    return documentacion.actualizar_tipo(u, tipo_id, **_campos(body, ("nombre", "aplica_a")))


@app.post("/api/documento-tipos/{tipo_id}/baja")
def baja_documento_tipo(tipo_id: int, u: dict = Admin):
    return documentacion.cambiar_alta_tipo(u, tipo_id, activo=False)


@app.post("/api/documento-tipos/{tipo_id}/alta")
def alta_documento_tipo(tipo_id: int, u: dict = Admin):
    return documentacion.cambiar_alta_tipo(u, tipo_id, activo=True)


@app.delete("/api/documento-tipos/{tipo_id}")
def eliminar_documento_tipo(tipo_id: int, u: dict = Admin):
    documentacion.eliminar_tipo(u, tipo_id)
    return {"ok": True}


@app.get("/api/documentos")
def listar_documentos(vehiculo_id: int | None = None, cliente_id: int | None = None, tipo_id: int | None = None,
                      estado: str = "", incluir_baja: bool = False, incluir_renovados: bool = False, u: dict = Usuario):
    return documentacion.listar(vehiculo_id=vehiculo_id, cliente_id=cliente_id, tipo_id=tipo_id, estado=estado,
                                incluir_baja=incluir_baja, incluir_renovados=incluir_renovados)


@app.get("/api/documentos/{documento_id}")
def ficha_documento(documento_id: int, u: dict = Usuario):
    return documentacion.ficha(documento_id)


@app.post("/api/documentos")
def crear_documento(body: dict = Body(...), u: dict = Usuario):
    return documentacion.crear(u, **_campos(body, documentacion.CAMPOS))


@app.put("/api/documentos/{documento_id}")
def actualizar_documento(documento_id: int, body: dict = Body(...), u: dict = Usuario):
    return documentacion.actualizar(u, documento_id, **_campos(body, documentacion.CAMPOS_EDICION))


@app.post("/api/documentos/{documento_id}/renovar")
def renovar_documento(documento_id: int, body: dict = Body(...), u: dict = Usuario):
    return documentacion.renovar(u, documento_id, **_campos(body, documentacion.CAMPOS_RENOVACION))


@app.post("/api/documentos/{documento_id}/foto")
async def subir_foto_documento(documento_id: int, archivo: UploadFile = File(...), u: dict = Usuario):
    datos = await archivo.read(adjuntos.MAX_ARCHIVO + 1)
    return documentacion.subir_foto(u, documento_id, nombre=archivo.filename, datos=datos)


@app.get("/api/documento-fotos/{foto_id}")
def ver_foto_documento(foto_id: int, u: dict = Usuario):
    return _archivo(documentacion.archivo_foto(foto_id))


@app.post("/api/documento-fotos/{foto_id}/baja")
def baja_foto_documento(foto_id: int, u: dict = Usuario):
    return documentacion.baja_foto(u, foto_id)


@app.post("/api/documentos/{documento_id}/baja")
def baja_documento(documento_id: int, u: dict = Usuario):
    return documentacion.cambiar_alta(u, documento_id, activo=False)


@app.post("/api/documentos/{documento_id}/alta")
def alta_documento(documento_id: int, u: dict = Usuario):
    return documentacion.cambiar_alta(u, documento_id, activo=True)


@app.delete("/api/documentos/{documento_id}")
def eliminar_documento(documento_id: int, u: dict = Admin):
    documentacion.eliminar(u, documento_id)
    return {"ok": True}


# ── alertas y cronograma ──
@app.get("/api/alertas")
def ver_alertas(tipo: str = "", nivel: str = "", u: dict = Usuario):
    return alertas.listar(tipo=tipo, nivel=nivel)


@app.get("/api/cronograma")
def ver_cronograma(anio: str = "", mes: str = "", u: dict = Usuario):
    return cronograma.eventos(anio=anio, mes=mes)


# ── opciones y mail (administrador) ──
@app.get("/api/opciones")
def ver_opciones(u: dict = Admin):
    return opciones.leer()


@app.patch("/api/opciones")
def guardar_opciones(body: dict = Body(...), u: dict = Admin):
    """Solo cambia las claves que vienen en el body."""
    return opciones.guardar(u, **{k: body[k] for k in opciones.CLAVES if k in body})


@app.post("/api/importar-version/revisar")
def revisar_importacion(body: dict = Body(...), u: dict = Admin):
    return importar_version.revisar(body.get("ruta"))


@app.post("/api/importar-version")
def importar_otra_version(body: dict = Body(...), u: dict = Admin):
    return importar_version.aplicar(u, body.get("ruta"))


@app.post("/api/mail/prueba")
def mandar_mail_prueba(body: dict = Body(default={}), u: dict = Admin):
    return correo.mandar_prueba(u, mail=body.get("mail"))


@app.get("/api/mail/envios")
def ver_envios(limite: int = 50, u: dict = Admin):
    return correo.envios(limite)


@app.get("/api/mail/vista-previa")
def ver_vista_previa(u: dict = Admin):
    return correo.vista_previa()


@app.get("/api/mail/estado")
def ver_estado_mail(u: dict = Admin):
    return correo.estado()
