"""Base SQLite: esquema, conexión y datos iniciales.

Mismo criterio que UltraMantenimiento (sqlite3 directo, una conexión por caso de uso), con claves foráneas activadas
(PRAGMA foreign_keys) y todo el esquema en un solo lugar. Las bases existentes no se recrean: las columnas que se
sumen después van también en _agregar_columnas.

CONCURRENCIA: varios usuarios escriben a la vez contra el mismo archivo. Cada transacción arranca con BEGIN IMMEDIATE,
que toma el permiso de escritura AL EMPEZAR: dos casos de uso que escriben quedan en fila (el segundo espera hasta
busy_timeout), y lo que uno valida leyendo (por ejemplo, que dos pólizas no se superpongan) no lo puede invalidar
otro entre la lectura y la escritura. Con el modo por defecto de sqlite3 (BEGIN diferido) los dos leían, y el
segundo en escribir recibía "database is locked" en vez del mensaje de la regla.
"""
import itertools
import os
import re
import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# Compilada, el código va en _internal/ y cada actualización lo reemplaza entero: los datos tienen que quedar al lado
# del .exe, fuera de lo que se reemplaza. En desarrollo, en la raíz del proyecto.
ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("AUTO_DB", ROOT / "data" / "automotor.db"))

ESPERA_MS = 30_000   # cuánto espera una escritura a que termine la de otro usuario antes de dar error

# Columnas de auditoría de toda tabla de negocio: las llena servicios._insertar/_actualizar, nunca cada caso de uso.
_AUD = "creado_por TEXT, creado_en TEXT, modificado_por TEXT, modificado_en TEXT"

ESQUEMA = f"""
CREATE TABLE IF NOT EXISTS usuarios (
    legajo        INTEGER PRIMARY KEY,
    nombre        TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    salt          TEXT    NOT NULL,
    es_admin      INTEGER NOT NULL DEFAULT 0,
    activo        INTEGER NOT NULL DEFAULT 1,
    debe_cambiar  INTEGER NOT NULL DEFAULT 0     -- contraseña provisoria (la puso un administrador): cambiarla al entrar
);
CREATE TABLE IF NOT EXISTS sesiones (
    token     TEXT PRIMARY KEY,
    legajo    INTEGER NOT NULL REFERENCES usuarios(legajo),
    vence_en  TEXT    NOT NULL,
    activa    INTEGER NOT NULL DEFAULT 1
);
-- Ajustes de la instalación (clave -> valor): por ejemplo, hasta cuándo se pospuso una actualización
CREATE TABLE IF NOT EXISTS config (
    clave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
);

-- Auditoría general, APPEND-ONLY (los triggers impiden modificar o borrar). La escriben los servicios en la misma
-- transacción del cambio. entidad_id no es clave foránea a propósito: el rastro queda aunque se elimine la fila.
CREATE TABLE IF NOT EXISTS historial (
    id          INTEGER PRIMARY KEY,
    cuando      TEXT    NOT NULL,
    legajo      INTEGER,
    usuario     TEXT    NOT NULL,
    entidad     TEXT    NOT NULL,          -- cliente, vehiculo, flota, poliza, compania
    entidad_id  INTEGER NOT NULL,
    accion      TEXT    NOT NULL,          -- alta, edicion, baja, reactivacion, eliminacion, venta, foto, pago...
    antes       TEXT,                      -- JSON: solo los campos que cambiaron (o la fila entera al eliminar)
    despues     TEXT                       -- JSON
);
CREATE INDEX IF NOT EXISTS ix_historial_entidad ON historial(entidad, entidad_id);
CREATE TRIGGER IF NOT EXISTS historial_sin_modificar BEFORE UPDATE ON historial
BEGIN SELECT RAISE(ABORT, 'El historial no se modifica'); END;
CREATE TRIGGER IF NOT EXISTS historial_sin_borrar BEFORE DELETE ON historial
BEGIN SELECT RAISE(ABORT, 'El historial no se borra'); END;

CREATE TABLE IF NOT EXISTS companias (
    id                  INTEGER PRIMARY KEY,
    nombre              TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    cuit                TEXT    NOT NULL DEFAULT '',
    codigo_productor    TEXT    NOT NULL DEFAULT '',
    telefono_siniestros TEXT    NOT NULL DEFAULT '',
    mail                TEXT    NOT NULL DEFAULT '',
    telefono            TEXT    NOT NULL DEFAULT '',
    web                 TEXT    NOT NULL DEFAULT '',
    notas               TEXT    NOT NULL DEFAULT '',
    activa              INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);

CREATE TABLE IF NOT EXISTS clientes (
    id               INTEGER PRIMARY KEY,
    apellido_nombre  TEXT    NOT NULL,
    documento        TEXT    NOT NULL DEFAULT '',   -- DNI (7-8 dígitos) o CUIT (11), solo dígitos; '' = sin cargar
    mail             TEXT    NOT NULL DEFAULT '',
    telefono         TEXT    NOT NULL DEFAULT '',
    domicilio        TEXT    NOT NULL DEFAULT '',
    notas            TEXT    NOT NULL DEFAULT '',
    activo           INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_clientes_documento ON clientes(documento) WHERE documento <> '';

CREATE TABLE IF NOT EXISTS vehiculos (
    id      INTEGER PRIMARY KEY,
    dominio TEXT    NOT NULL UNIQUE,      -- normalizado: mayúsculas, sin espacios ni guiones
    marca   TEXT    NOT NULL DEFAULT '',
    modelo  TEXT    NOT NULL DEFAULT '',
    tipo    TEXT    NOT NULL DEFAULT '',
    categoria TEXT  NOT NULL DEFAULT '',  -- Ley 24.449: L1..L5, M1..M3, N1..N3, O1..O4; +G todoterreno (M y N)
    vinculado_a INTEGER REFERENCES vehiculos(id),   -- remolque sin dominio propio: el vehículo que lo lleva (dominio 101-...)
    anio    INTEGER,
    uso     TEXT    NOT NULL DEFAULT '',
    notas   TEXT    NOT NULL DEFAULT '',
    activo  INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);
-- Dueños: el actual es el renglón con hasta NULL (uno solo por vehículo). Una venta cierra uno y abre otro.
CREATE TABLE IF NOT EXISTS vehiculo_titulares (
    id          INTEGER PRIMARY KEY,
    vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
    cliente_id  INTEGER NOT NULL REFERENCES clientes(id),
    desde       TEXT    NOT NULL,
    hasta       TEXT,
    {_AUD},
    CHECK (hasta IS NULL OR hasta >= desde)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_titular_actual ON vehiculo_titulares(vehiculo_id) WHERE hasta IS NULL;
CREATE INDEX IF NOT EXISTS ix_titulares_cliente ON vehiculo_titulares(cliente_id);

-- Fotos del vehículo: una activa por posición fija (las anteriores archivadas, hasta 5) y extras sin límite.
CREATE TABLE IF NOT EXISTS vehiculo_fotos (
    id          INTEGER PRIMARY KEY,
    vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
    posicion    TEXT    NOT NULL CHECK (posicion IN ('frente', 'lateral_izq', 'lateral_der', 'trasera', 'extra')),
    archivo     TEXT    NOT NULL,          -- nombre aleatorio en data/adjuntos/vehiculos/<id>/
    nombre      TEXT    NOT NULL,          -- el nombre con que se subió (solo para mostrar)
    tipo        TEXT    NOT NULL,
    tamanio     INTEGER NOT NULL,
    descripcion TEXT    NOT NULL DEFAULT '',
    activa      INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);
CREATE INDEX IF NOT EXISTS ix_fotos_vehiculo ON vehiculo_fotos(vehiculo_id, posicion);

CREATE TABLE IF NOT EXISTS flotas (
    id         INTEGER PRIMARY KEY,
    nombre     TEXT    NOT NULL COLLATE NOCASE,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    notas      TEXT    NOT NULL DEFAULT '',
    activa     INTEGER NOT NULL DEFAULT 1,
    {_AUD},
    UNIQUE (cliente_id, nombre)
);
-- Quién estuvo en la flota y cuándo; un vehículo en una sola flota a la vez (renglón con hasta NULL).
CREATE TABLE IF NOT EXISTS flota_vehiculos (
    id          INTEGER PRIMARY KEY,
    flota_id    INTEGER NOT NULL REFERENCES flotas(id),
    vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
    desde       TEXT    NOT NULL,
    hasta       TEXT,
    cobertura   TEXT    NOT NULL DEFAULT '',   -- la de ESTE vehículo en la flota ('' = la de la póliza de la flota)
    {_AUD},
    CHECK (hasta IS NULL OR hasta >= desde)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_flota_actual ON flota_vehiculos(vehiculo_id) WHERE hasta IS NULL;
CREATE INDEX IF NOT EXISTS ix_flota_vehiculos_flota ON flota_vehiculos(flota_id);

-- La póliza cubre un vehículo, una flota, un BIEN del cliente (bien = celular con marca y modelo; hogar o consorcio
-- con domicilio) o nada de eso (personal del cliente: vida, AP...), nunca vehículo y flota juntos (CHECK). Vigencia semiabierta [desde, hasta): la renovación empieza el día
-- en que termina la anterior y no se superponen. Estado (vigente/por vencer/...) se deduce, no se guarda.
CREATE TABLE IF NOT EXISTS polizas (
    id                       INTEGER PRIMARY KEY,
    compania_id              INTEGER NOT NULL REFERENCES companias(id),
    numero                   TEXT    NOT NULL,     -- solo dígitos, sin ceros a la izquierda
    cliente_id               INTEGER NOT NULL REFERENCES clientes(id),
    vehiculo_id              INTEGER REFERENCES vehiculos(id),
    flota_id                 INTEGER REFERENCES flotas(id),
    cobertura                TEXT    NOT NULL DEFAULT '',
    zona_riesgo              TEXT    NOT NULL DEFAULT '',
    vigencia_desde           TEXT    NOT NULL,
    vigencia_hasta           TEXT    NOT NULL,
    medio_pago               TEXT    NOT NULL DEFAULT '',
    cantidad_cuotas          INTEGER NOT NULL DEFAULT 1 CHECK (cantidad_cuotas >= 1),
    frecuencia_refacturacion TEXT    NOT NULL DEFAULT 'ninguna' CHECK (frecuencia_refacturacion IN
                             ('ninguna', 'mensual', 'bimestral', 'trimestral', 'cuatrimestral', 'semestral', 'anual')),
    primer_vencimiento       TEXT,                 -- vencimiento de la cuota 1 (los siguientes los define cada pago)
    renueva_a_id             INTEGER REFERENCES polizas(id),
    anulada                  INTEGER NOT NULL DEFAULT 0,
    motivo_anulacion         TEXT    NOT NULL DEFAULT '',
    notas                    TEXT    NOT NULL DEFAULT '',
    bien                     TEXT    NOT NULL DEFAULT '' CHECK (bien IN ('', 'celular', 'hogar', 'consorcio')),   -- '' = lo dicen vehiculo/flota, o personal
    marca                    TEXT    NOT NULL DEFAULT '',   -- del celular
    modelo                   TEXT    NOT NULL DEFAULT '',
    domicilio                TEXT    NOT NULL DEFAULT '',   -- del hogar o del consorcio
    avisar_cuotas            INTEGER NOT NULL DEFAULT 0 CHECK (avisar_cuotas IN (0, 1)),   -- campanita de la ficha
    modo_aviso_cuotas        TEXT    NOT NULL DEFAULT 'todas' CHECK (modo_aviso_cuotas IN ('todas', 'ultima')),
    {_AUD},
    UNIQUE (compania_id, numero),
    CHECK (vehiculo_id IS NULL OR flota_id IS NULL),
    CHECK (vigencia_hasta > vigencia_desde)
);
CREATE INDEX IF NOT EXISTS ix_polizas_vehiculo ON polizas(vehiculo_id);
CREATE INDEX IF NOT EXISTS ix_polizas_flota ON polizas(flota_id);
CREATE INDEX IF NOT EXISTS ix_polizas_renueva ON polizas(renueva_a_id);

-- Pagos de cuota: historial, nunca se edita. Cada pago dice qué vencimiento saldó y cuál es el próximo
-- (NULL en la última cuota: no hay más vencimiento de cuota).
CREATE TABLE IF NOT EXISTS poliza_pagos (
    id                  INTEGER PRIMARY KEY,
    poliza_id           INTEGER NOT NULL REFERENCES polizas(id),
    numero_cuota        INTEGER NOT NULL,
    fecha_pago          TEXT    NOT NULL,
    vencimiento_pagado  TEXT,
    nuevo_vencimiento   TEXT,
    notas               TEXT    NOT NULL DEFAULT '',
    {_AUD},
    UNIQUE (poliza_id, numero_cuota)
);

-- Foto o PDF de la póliza original. Una activa; subir otra archiva la anterior (activo = 0), no la borra.
CREATE TABLE IF NOT EXISTS poliza_adjuntos (
    id         INTEGER PRIMARY KEY,
    poliza_id  INTEGER NOT NULL REFERENCES polizas(id),
    archivo    TEXT    NOT NULL,           -- nombre aleatorio en data/adjuntos/polizas/<id>/
    nombre     TEXT    NOT NULL,
    tipo       TEXT    NOT NULL,
    tamanio    INTEGER NOT NULL,
    es_imagen  INTEGER NOT NULL,
    activo     INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);
CREATE INDEX IF NOT EXISTS ix_poliza_adjuntos ON poliza_adjuntos(poliza_id);

-- Personas que asegura una póliza PERSONAL (vida, AP...): un cliente del sistema (cliente_id; sus datos salen de la
-- ficha del cliente) o un tercero (nombre y DNI opcional), nunca los dos (CHECK). Agregar y quitar queda en el
-- historial de la póliza.
CREATE TABLE IF NOT EXISTS poliza_asegurados (
    id         INTEGER PRIMARY KEY,
    poliza_id  INTEGER NOT NULL REFERENCES polizas(id),
    cliente_id INTEGER REFERENCES clientes(id),
    nombre     TEXT    NOT NULL DEFAULT '',
    documento  TEXT    NOT NULL DEFAULT '',   -- del tercero, solo dígitos; '' = sin cargar
    {_AUD},
    CHECK ((cliente_id IS NULL) <> (nombre = ''))
);
CREATE INDEX IF NOT EXISTS ix_poliza_asegurados ON poliza_asegurados(poliza_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_poliza_asegurado_cliente ON poliza_asegurados(poliza_id, cliente_id)
    WHERE cliente_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_poliza_asegurado_documento ON poliza_asegurados(poliza_id, documento)
    WHERE documento <> '';

-- Documentación con vencimiento (VTV, licencia, oblea GNC...). Catálogo editable de tipos; aplica_a dice de quién
-- puede ser (la VTV es del vehículo, la licencia de la persona).
CREATE TABLE IF NOT EXISTS documento_tipos (
    id       INTEGER PRIMARY KEY,
    nombre   TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    aplica_a TEXT    NOT NULL DEFAULT 'vehiculo' CHECK (aplica_a IN ('vehiculo', 'cliente', 'ambos')),
    activo   INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);
-- Cada documento es de un vehículo O de un cliente (CHECK). Renovar = renglón nuevo encadenado (renueva_a_id); el
-- anterior queda como historial. El "actual" de un tipo y dueño es el activo que nadie renovó (uno solo).
CREATE TABLE IF NOT EXISTS documentos (
    id           INTEGER PRIMARY KEY,
    tipo_id      INTEGER NOT NULL REFERENCES documento_tipos(id),
    vehiculo_id  INTEGER REFERENCES vehiculos(id),
    cliente_id   INTEGER REFERENCES clientes(id),
    numero       TEXT    NOT NULL DEFAULT '',   -- n.º de oblea, de licencia, de certificado... (obligatorio al cargar;
                                                --  '' solo en los cargados antes de que existiera el campo)
    vencimiento  TEXT    NOT NULL,          -- último día válido
    notas        TEXT    NOT NULL DEFAULT '',
    renueva_a_id INTEGER REFERENCES documentos(id),
    activo       INTEGER NOT NULL DEFAULT 1,
    {_AUD},
    CHECK ((vehiculo_id IS NULL) <> (cliente_id IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_documentos_vehiculo ON documentos(vehiculo_id);
CREATE INDEX IF NOT EXISTS ix_documentos_cliente ON documentos(cliente_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_documentos_renueva ON documentos(renueva_a_id) WHERE renueva_a_id IS NOT NULL;
-- Foto o PDF del documento (opcional). Mismo mecanismo que poliza_adjuntos: una activa; subir otra archiva la anterior.
CREATE TABLE IF NOT EXISTS documento_fotos (
    id           INTEGER PRIMARY KEY,
    documento_id INTEGER NOT NULL REFERENCES documentos(id),
    archivo      TEXT    NOT NULL,          -- nombre aleatorio en data/adjuntos/documentos/<id>/
    nombre       TEXT    NOT NULL,
    tipo         TEXT    NOT NULL,
    tamanio      INTEGER NOT NULL,
    es_imagen    INTEGER NOT NULL,
    activo       INTEGER NOT NULL DEFAULT 1,
    {_AUD}
);
CREATE INDEX IF NOT EXISTS ix_documento_fotos ON documento_fotos(documento_id);

-- Registro de los mails de resumen, APPEND-ONLY como el historial. El índice único impide registrar dos envíos
-- semanales exitosos del mismo período (el programador además lo chequea antes de mandar).
CREATE TABLE IF NOT EXISTS envios_mail (
    id               INTEGER PRIMARY KEY,
    cuando           TEXT    NOT NULL,
    tipo             TEXT    NOT NULL CHECK (tipo IN ('semanal', 'prueba')),
    periodo          TEXT,                  -- semanal: el día y hora programados que cubre (AAAA-MM-DDTHH:MM)
    legajo           INTEGER,
    usuario          TEXT    NOT NULL,      -- 'Sistema' en los automáticos
    destinatarios    TEXT    NOT NULL,      -- JSON
    asunto           TEXT    NOT NULL,
    resultado        TEXT    NOT NULL CHECK (resultado IN ('ok', 'error')),
    error            TEXT    NOT NULL DEFAULT '',
    cantidad_alertas INTEGER NOT NULL,
    resumen          TEXT    NOT NULL       -- el texto del mail tal como salió
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_envio_semanal ON envios_mail(periodo) WHERE tipo = 'semanal' AND resultado = 'ok';
CREATE TRIGGER IF NOT EXISTS envios_sin_modificar BEFORE UPDATE ON envios_mail
BEGIN SELECT RAISE(ABORT, 'El registro de envíos no se modifica'); END;
CREATE TRIGGER IF NOT EXISTS envios_sin_borrar BEFORE DELETE ON envios_mail
BEGIN SELECT RAISE(ABORT, 'El registro de envíos no se borra'); END;
"""

# Compañías con las que trabaja el productor al instalar: se cargan UNA vez (si después se eliminan, no vuelven).
COMPANIAS_SEMILLA = ("La Segunda", "ATM")
# Tipos de documentación por defecto (nombre, de quién es). Mismo criterio: se cargan una sola vez.
DOCUMENTO_TIPOS_SEMILLA = (("VTV", "vehiculo"), ("Licencia de conducir", "cliente"), ("Oblea GNC", "vehiculo"),
                           ("Cédula verde", "vehiculo"), ("Cédula azul", "vehiculo"))


def conectar() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: las transacciones las abre transaccion() a mano (BEGIN IMMEDIATE), no sqlite3 por su cuenta
    conn = sqlite3.connect(DB_PATH, timeout=ESPERA_MS / 1000, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {ESPERA_MS}")
    return conn


_en_curso = threading.local()   # la conexión de la transacción abierta en este hilo (si hay)
_savepoints = itertools.count(1)


@contextmanager
def transaccion():
    """Una transacción por caso de uso: commit si termina bien, rollback si algo lanza.
    BEGIN IMMEDIATE serializa las escrituras (ver el docstring del módulo).

    REENTRANTE: si este hilo ya tiene una abierta, el bloque de adentro usa la MISMA conexión dentro de un SAVEPOINT
    (si falla deshace solo lo suyo y relanza; si termina bien no confirma nada: confirma el bloque de afuera). Así
    varios casos de uso públicos se componen en una sola transacción (el importador del Excel: cliente + vehículo +
    póliza + pagos de una fila juntos o nada). Ojo: lo que un caso de uso hace "después del commit" (borrar
    archivos de adjuntos) anidado corre antes de que confirme el de afuera; no anidar esos."""
    externa = getattr(_en_curso, "conn", None)
    if externa is not None:
        nombre = f"sp{next(_savepoints)}"
        externa.execute(f"SAVEPOINT {nombre}")
        try:
            yield externa
        except BaseException:
            externa.execute(f"ROLLBACK TO {nombre}")
            externa.execute(f"RELEASE {nombre}")
            raise
        externa.execute(f"RELEASE {nombre}")
        return
    conn = conectar()
    _en_curso.conn = conn
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        _en_curso.conn = None
        conn.close()


def inicializar() -> None:
    # executescript confirma por su cuenta: va fuera de transaccion() (son todos CREATE ... IF NOT EXISTS)
    conn = conectar()
    try:
        _permitir_polizas_personales(conn)   # antes del ESQUEMA: este recrea los índices de la tabla reconstruida
        conn.executescript(ESQUEMA)
    finally:
        conn.close()
    from . import opciones  # evita import circular (opciones usa transaccion de acá)
    with transaccion() as c:
        _agregar_columnas(c)
        opciones.migrar(c)   # config vieja (avisos_vigencia, contraseña SMTP en texto plano); idempotente
        if not c.execute("SELECT 1 FROM usuarios").fetchone():
            _crear_admin_inicial(c)
        if not c.execute("SELECT 1 FROM config WHERE clave='semilla_companias'").fetchone():
            ahora = datetime.now().isoformat(timespec="seconds")
            for nombre in COMPANIAS_SEMILLA:
                c.execute("INSERT OR IGNORE INTO companias (nombre, creado_por, creado_en, modificado_por, modificado_en) "
                          "VALUES (?, 'Sistema', ?, 'Sistema', ?)", (nombre, ahora, ahora))
            c.execute("INSERT INTO config VALUES ('semilla_companias', '1')")
        if not c.execute("SELECT 1 FROM config WHERE clave='semilla_documento_tipos'").fetchone():
            ahora = datetime.now().isoformat(timespec="seconds")
            for nombre, aplica_a in DOCUMENTO_TIPOS_SEMILLA:
                c.execute("INSERT OR IGNORE INTO documento_tipos (nombre, aplica_a, creado_por, creado_en, modificado_por, "
                          "modificado_en) VALUES (?, ?, 'Sistema', ?, 'Sistema', ?)", (nombre, aplica_a, ahora, ahora))
            c.execute("INSERT INTO config VALUES ('semilla_documento_tipos', '1')")


def _agregar_columnas(c: sqlite3.Connection) -> None:
    """Columnas que se sumaron después de crear la base: CREATE TABLE IF NOT EXISTS no las agrega solo.
    Cada columna nueva va en ESQUEMA y acá, como (tabla, columna, tipo)."""
    for tabla, columna, tipo in (("documentos", "numero", "TEXT NOT NULL DEFAULT ''"),
                                 ("polizas", "bien", "TEXT NOT NULL DEFAULT '' CHECK (bien IN ('', 'celular', 'hogar', 'consorcio'))"),
                                 ("polizas", "marca", "TEXT NOT NULL DEFAULT ''"),
                                 ("polizas", "modelo", "TEXT NOT NULL DEFAULT ''"),
                                 ("polizas", "domicilio", "TEXT NOT NULL DEFAULT ''"),
                                 ("vehiculos", "notas", "TEXT NOT NULL DEFAULT ''"),
                                 ("vehiculos", "categoria", "TEXT NOT NULL DEFAULT ''"),
                                 ("vehiculos", "vinculado_a", "INTEGER REFERENCES vehiculos(id)"),
                                 ("polizas", "avisar_cuotas", "INTEGER NOT NULL DEFAULT 0 CHECK (avisar_cuotas IN (0, 1))"),
                                 ("flota_vehiculos", "cobertura", "TEXT NOT NULL DEFAULT ''"),
                                 ("polizas", "modo_aviso_cuotas", "TEXT NOT NULL DEFAULT 'todas' CHECK (modo_aviso_cuotas IN ('todas', 'ultima'))")):
        if columna not in {r[1] for r in c.execute(f"PRAGMA table_info({tabla})")}:
            c.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")


def _permitir_polizas_personales(conn: sqlite3.Connection) -> None:
    """Bases de la 0.1.x: la tabla polizas exigía vehículo O flota (CHECK), y SQLite no cambia un CHECK en el lugar.
    Se reconstruye con el procedimiento que documenta SQLite (tabla nueva, copiar, borrar, renombrar) conservando los
    ids, así los pagos, adjuntos, renovaciones e historial siguen apuntando a lo mismo. Idempotente."""
    fila = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='polizas'").fetchone()
    viejo = "CHECK ((vehiculo_id IS NULL) <> (flota_id IS NULL))"
    if not fila or viejo not in fila["sql"]:
        return
    nuevo = re.sub(r"^CREATE TABLE\s+(IF NOT EXISTS\s+)?\"?polizas\"?", "CREATE TABLE polizas_nueva",
                   fila["sql"].replace(viejo, "CHECK (vehiculo_id IS NULL OR flota_id IS NULL)"))
    conn.execute("PRAGMA foreign_keys = OFF")   # fuera de toda transacción: adentro de una SQLite lo ignora
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(nuevo)
        conn.execute("INSERT INTO polizas_nueva SELECT * FROM polizas")
        conn.execute("DROP TABLE polizas")
        conn.execute("ALTER TABLE polizas_nueva RENAME TO polizas")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("La migración de pólizas dejó referencias rotas: no se aplicó.")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _crear_admin_inicial(c: sqlite3.Connection) -> None:
    """Base nueva: un administrador (legajo 1, contraseña "admin") que la tiene que cambiar al entrar."""
    from .auth import hash_password  # evita import circular al cargar el módulo
    salt, h = hash_password("admin")
    c.execute("INSERT INTO usuarios (legajo, nombre, password_hash, salt, es_admin, debe_cambiar) "
              "VALUES (1, 'Administrador', ?, ?, 1, 1)", (h, salt))
