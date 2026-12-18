CLAUDEREADME — memoria del proyecto para agentes de IA
=====================================================

Leé esto antes de tocar nada. Si cambiás algo de lo que dice acá, actualizalo en el mismo cambio.
Estado (v0.1.9: categoría Ley 24.449, remolques 101-, guía de novedades): NÚCLEO DEL BACKEND ARMADO (punto 7): historial/auditoría, compañías, clientes, vehículos (titulares, venta,
fotos), flotas y pólizas (superposición, renovación, estado, cuotas, adjunto), con su API (docs/api.txt) y tests.
Punto 8: documentación con vencimiento, opciones globales, alertas, cronograma y mail semanal (backend completo).
Frontend del dominio completo (puntos 8 FRONTEND y 8.F: todas las pantallas, alertas, cronograma, documentación y
opciones de mail). Punto 9: importador del Excel (herramientas/importar_excel.py), probado contra el Excel real sobre
una base temporal: las 9 filas entran (ver 9.4). FALTA: importar a la base real de la instalación (data/automotor.db)
cuando el usuario lo decida, y lo de "Decisiones pendientes" (punto 5). 138 tests, todos pasan.
DISEÑO CERRADO con el usuario (2026-11-04): la consigna, el análisis del Excel, las decisiones confirmadas y el modelo
están en docs/consigna.txt: LEERLO antes de codificar. Lo que el punto 7 decidió por su cuenta está en 7.5.


1. QUÉ ES
---------
gestionautomotorapb: programa "al estilo de UltraMantenimiento" (C:\Users\LABOR01\Desktop\UltraMantenimiento).
Reemplaza el Excel "LA SEGUNDA ATM" (C:\Users\LABOR01\Downloads\LA SEGUNDA ATM.xlsx, DATOS REALES: nunca al repo) de
un productor de seguros: clientes (asegurados) dueños de varios vehículos ("dominios"), pólizas de compañías
aseguradoras (La Segunda, ATM, como entidad propia; "asegurado por" se deduce de la póliza vigente), con cronograma
y alertas de vencimiento de vigencia, refacturación, cuotas y documentación (en la app + mail al productor).
Varios usuarios en red local. Detalle completo en docs/consigna.txt.

- Carpeta local: C:\Users\LABOR01\Desktop\gestionautomotorapb
- Repositorio: github.com/ledesmamatiasarispe/gestionautomotorapb (rama main; al clonar solo tenía LICENSE).
- El push se hace por HTTPS (origin = https://github.com/...): la clave SSH de esta PC NO está registrada en GitHub,
  aunque el usuario haya pasado la dirección git@github.com:... .


2. MODELO A SEGUIR: CÓMO ESTÁ ARMADO ULTRAMANTENIMIENTO
-------------------------------------------------------
Leer también su C:\Users\LABOR01\Desktop\UltraMantenimiento\CLAUDEREADME.txt (es la fuente; esto es el resumen).
Es una app de mantenimiento preventivo/correctivo de planta (Fundición Romero), que reemplazó una planilla Excel.
Cadena: Equipo -> Instructivo (Secciones A, B, C…) -> Plan (sección + equipo + frecuencia) -> Cronograma/Horómetros
-> Registros -> cumplimiento.

Stack (simple a propósito):
- Python 3.11 + FastAPI + sqlite3 directo (SIN ORM), PRAGMA foreign_keys ON. Entorno .venv en la raíz.
- Frontend: SPA en JavaScript puro, sin build ni frameworks: frontend/index.html + app.js + styles.css
  (+ ayuda.js/ayuda.css: botón "Ayuda" por pantalla y "Tour completo").
- Escucha en 0.0.0.0:8095 (tablets en la red local). Variables MANT_PUERTO, MANT_DB, MANT_NAVEGADOR=0, MANT_REPO.
- requirements.txt: fastapi, uvicorn[standard], python-multipart. requirements-dev.txt: pytest, httpx, pyinstaller.

Estructura y responsabilidades:
  app/__main__.py     uvicorn.run(app, host="0.0.0.0", port=PUERTO) con el OBJETO app (compilada no importa por
                      nombre "app.main:app"); compilada abre el navegador con threading.Timer(2, webbrowser.open).
  app/main.py         rutas DELGADAS: reciben body dict crudo y lo pasan al servicio. exception_handlers:
                      ErrorDeNegocio -> 400, NoEncontrado -> 404, como {"detail": mensaje}. Sirve frontend en /static
                      y index.html en "/". lifespan: inicializar() de la base + migraciones idempotentes + actualizador.
  app/servicios.py    ÚNICA puerta a datos y reglas. Cada caso de uso = una transacción (`with transaccion() as c`).
                      Validadores compartidos: _texto(valor, campo, obligatorio), _fecha(...) ISO,
                      _numero(valor, campo, entero, minimo, maximo) (acepta coma decimal, rechaza nan/inf).
  app/db.py           ESQUEMA en un solo string (CREATE TABLE IF NOT EXISTS), _agregar_columnas (PRAGMA table_info)
                      para bases existentes, migraciones de datos idempotentes al arrancar, datos de ejemplo.
                      ROOT = carpeta del .exe si está compilada (sys.frozen), si no la raíz del proyecto;
                      DB_PATH = MANT_DB o ROOT/data/mantenimiento.db.
  app/auth.py         login por LEGAJO + contraseña, token Bearer (secrets.token_hex(32)) en tabla sesiones
                      (vence a las 12 h), hash PBKDF2-SHA256 200k iteraciones con salt. Dependencias:
                      auth.sesion (aunque tenga contraseña provisoria), auth.usuario_actual (bloquea debe_cambiar=1),
                      auth.solo_admin. Autorización binaria: es_admin sí/no.
  app/usuarios.py     alta/baja; siempre queda un admin activo; nadie se da de baja a sí mismo.
  app/calendario.py   lógica pura (sin base): frecuencias, estado de cada mes.
  app/actualizador.py auto-actualización desde GitHub Releases (ver abajo).
  app/version.py      VERSION, REPO (MANT_REPO lo reemplaza; vacío lo desactiva), COMPILADA.
  frontend/app.js     VISTAS.<nombre> = async () => {...}; navegación irA('vista/param') con history.replaceState.
                      Helpers: api(ruta,{metodo,datos}) (pone Bearer, 401 -> salir), $(), esc(), abrirModal(),
                      leerForm(), enviar(form, fn) (muestra el error del servidor en el form), avisar(texto, mal).
                      Token en localStorage 'mant_token' con try/catch. Sin lógica de negocio: valida el servidor.
  herramientas/       compilar.py (PyInstaller --onedir --console, --add-data frontend, --collect-submodules
                      uvicorn/app, exige tag == "v"+VERSION, arma dist/<Nombre>-v<VERSION>-win64.zip + .sha256),
                      icono.py (genera el .ico sin librerías de imágenes).
  tests/              pytest + TestClient, base nueva por test (fixture `api` con admin logueado);
                      conftest.py pone MANT_REPO="" para no salir a internet.
  .github/workflows/release.yml   tag v* -> windows-latest, py 3.11, tests, compilar, softprops/action-gh-release@v2.
  iniciar.bat         abre el navegador y corre .venv\Scripts\python.exe -m app.
  .gitignore          data/, build/, dist/, .venv/, __pycache__/, *.pyc, .pytest_cache/

Versión compilada y actualizaciones:
- Datos en <carpeta del exe>/data, NUNCA en _internal (cada actualización reemplaza el código).
- Publicar: subir VERSION, commit, tag "v"+VERSION, push del tag -> Actions publica el release.
- Actualizador: consulta releases/latest de REPO (sin token -> el repo tiene que ser PÚBLICO), le pregunta a un ADMIN
  en la compilada; "Ahora no" pospone 7 días. Baja el .zip, exige y verifica el .sha256, descomprime en
  data/actualizacion/, un .bat en %TEMP% espera que termine el proceso, robocopy /E (sin /MIR, excluye data/),
  relanza el exe. Caché de la consulta: 6 h si salió bien, 10 min si falló; un 404 (repo sin releases) no es error.
- Límite de GitHub: 60 consultas/hora POR IP sin usuario, y toda la planta sale por la misma IP. No consultar la API en
  bucle desde un agente. GitHub a veces da 500/502 en push/release: reintentar (verificar con git ls-remote).

Reglas de negocio de UltraMantenimiento que conviene repetir en espíritu:
- DAR DE BAJA ≠ ELIMINAR: baja oculta y conserva historial (checkbox "Ver ocultos", filas tr.baja); eliminar solo lo
  cargado por error y sin nada vinculado.
- Documentos versionados: todo cambio = revisión nueva con motivo obligatorio, la anterior se archiva.
- Adjuntos en data/adjuntos/<código>/ con nombre aleatorio; se valida la firma del archivo, no solo la extensión.
- Cumplimiento solo sobre períodos cerrados.


3. CÓMO TRABAJAR (convenciones heredadas)
-----------------------------------------
- Todo en español rioplatense: textos, código, nombres.
- Antes de escribir una función nueva, buscar si ya existe algo parecido y reusarlo.
- Validar en servicios, nunca solo en el frontend.
- Columnas nuevas: en ESQUEMA y en _agregar_columnas. Antes de migrar una base real, copiarla
  (data/<base>_antes_de_<cambio>.db).
- Nunca probar contra la base real; para pruebas visuales, otro servidor con la variable de base apuntando a un archivo
  temporal y otro puerto.
- Tests: `.venv\Scripts\python.exe -m pytest -q`; todo cambio de reglas lleva su test.
- Revisión visual: Edge headless (msedge.exe --headless=new --screenshot=… --window-size=…); página temporal en
  frontend/_t.html que setea el token en localStorage. BORRARLA al terminar.


4. ERRORES QUE YA PASARON EN ULTRAMANTENIMIENTO (no repetir)
-----------------------------------------------------------
- NUNCA editar fuentes con Get-Content/Set-Content de PowerShell 5.1 (rompe acentos, agrega BOM). Tampoco heredocs de
  bash con acentos para scripts Python: usar la herramienta de edición o un .py escrito con Write.
- En app.js no asignar `VISTAS.x = …` antes de `const VISTAS = {}` (zona muerta temporal: pantalla en blanco).
  Declarar `async function vistaX()` y registrarla después.
- uvicorn compilado: pasar el objeto app, no el string.
- Ayuda guiada: cada paso busca su elemento por texto de botón/clase; si cambia un texto, revisar ayuda.js.
- Headless: requestAnimationFrame casi no corre; llamar a ubicar() enseguida además del rAF.


5. DECISIONES PENDIENTES (resolver con la consigna)
---------------------------------------------------
- (RESUELTO: alcance y entidades en docs/consigna.txt; núcleo implementado en el punto 7.)
- ¿Repo público? Necesario si se copia el actualizador tal cual. Si es público: nunca subir datos, base, patentes
  ni nombres de personas.
- (RESUELTO en el punto 7: se quedó el binario es_admin; el criterio está en 7.3.)
- Nombre visible DEFINITIVO, logo e ícono (hoy: "Gestión Automotor APB" provisorio y un volante esquemático neutro).
- ¿Personal / personas? UltraMantenimiento ata cada usuario a una ficha en `personas` (Mantenimiento interno). Acá NO se
  copió (era del dominio de mantenimiento): si hacen falta choferes o personal, se diseña con la consigna.


6. ESQUELETO BASE (copiado de UltraMantenimiento, ya funcionando)
-----------------------------------------------------------------
(Foto del esqueleto tal como quedó. Lo que cambió después en main.py, db.py, servicios.py y tests/ está en el punto 7.)
Resuelto: se COPIÓ la base de UltraMantenimiento (no se extrajo una común). Puerto 8097. Prefijo de variables AUTO_.
Nombre visible provisorio "Gestión Automotor APB" (app/version.py NOMBRE), ejecutable "GestionAutomotorAPB"
(app/version.py EXE_NOMBRE: lo usan compilar.py y el actualizador). VERSION en app/version.py, REPO =
"ledesmamatiasarispe/gestionautomotorapb". Token de la pantalla en localStorage 'auto_token'.

Releases: v0.1.0 se etiquetó pero NO generó release: el workflow y el tag subieron en el mismo primer push y GitHub
no disparó Actions. No se borró el tag (borrar tags remotos es destructivo): se publicó v0.1.1 en un push posterior.
Para publicar: subir VERSION, commit, tag "v"+VERSION y UN solo push (git push origin main vX.Y.Z). NO consultar la
API de GitHub en bucle para vigilar el release: la IP de la planta es compartida (60 consultas/hora, la agotan
también los actualizadores); mirarlo en el navegador.

Variables de entorno: AUTO_PUERTO (8097), AUTO_DB (por defecto ROOT/data/automotor.db), AUTO_NAVEGADOR=0 (compilada,
no abre el navegador), AUTO_REPO (vacío = no busca actualizaciones), AUTO_API_ACTUALIZACION (probar el actualizador
contra un servidor local), AUTO_MAIL=0 (no arranca el programador del resumen semanal; conftest.py lo pone).

  app/
    __main__.py     uvicorn con el OBJETO app en 0.0.0.0:AUTO_PUERTO; compilada abre el navegador.
    main.py         solo: /api/auth/{login,logout,yo,password}, /api/version (sin sesión), /api/actualizacion[/buscar,
                    /posponer,/instalar], /api/usuarios[...], "/" (index.html) y /static. Handlers ErrorDeNegocio -> 400,
                    NoEncontrado -> 404. lifespan: inicializar() + actualizador.buscar_en_segundo_plano().
    db.py           ESQUEMA: usuarios, sesiones, config (nada más). _agregar_columnas vacía (mecanismo listo).
                    Base nueva: crea el admin legajo 1 / contraseña "admin" con debe_cambiar=1. Sin datos de ejemplo.
    auth.py         igual que UltraMantenimiento (PBKDF2 200k, token Bearer, sesiones de 12 h, sesion/usuario_actual/solo_admin).
    usuarios.py     igual que UltraMantenimiento SIN sincronizar_persona (no hay tabla personas).
    servicios.py    solo ErrorDeNegocio, NoEncontrado y validadores _texto, _fecha, _numero, _opcion, _ahora, _fila.
                    Los casos de uso del dominio van acá.
    actualizador.py igual; EXE = EXE_NOMBRE + ".exe", .bat en %TEMP% "actualizar_automotor_<pid>.bat".
    version.py      VERSION, REPO, NOMBRE, EXE_NOMBRE, COMPILADA.
  frontend/
    index.html      login + barra (Inicio, Usuarios solo admin, Ayuda, Tour completo, Cambiar contraseña, Opciones, Salir).
    app.js          utilidades (api, $, esc, avisar, abrirModal, leerForm, enviar, opcionesSelect, casillaOcultos/
                    tablaOcultos, soloAdmin), login, contraseña provisoria obligatoria, aviso de actualización al admin,
                    VISTAS: inicio (vacía, con un mensaje), usuarios, opciones.
    ayuda.js/.css   el mismo motor; PASOS solo de inicio, usuarios, opciones, f-usuario, f-password; TOUR corto.
    styles.css      la de UltraMantenimiento sin lo de cronograma/instructivos/editor. Mismo azul #17324d.
    icono.svg, logo.svg   volante esquemático blanco (aro r 17-23, maza r 7, rayo horizontal y rayo hacia abajo).
  herramientas/     compilar.py (dist/GestionAutomotorAPB/ + GestionAutomotorAPB-v<VERSION>-win64.zip + .sha256),
                    icono.py -> gestionautomotor.ico (misma geometría que icono.svg; ya generado).
  tests/            conftest.py (AUTO_REPO=""), test_api.py (fixture `api` + error(), sesión, pantalla, validadores),
                    test_usuarios.py, test_actualizador.py. 20 tests, todos pasan.
  .github/workflows/release.yml, .gitignore, iniciar.bat (abre :8097 y corre .venv\Scripts\python.exe -m app),
  iniciar.sh (lo mismo en Linux; la primera vez crea el .venv),
  requirements.txt / requirements-dev.txt (los mismos). .venv con Python 3.11.5 (el mismo de UltraMantenimiento).

Para sumar una pantalla: casos de uso en el módulo de su área (app/<area>.py, ver 7.1), rutas delgadas en main.py,
tabla en ESQUEMA (+ _agregar_columnas si la base ya existe), `VISTAS.<nombre>` en app.js DESPUÉS de
`const VISTAS = {}`, la pestaña en index.html, sus PASOS en ayuda.js, sus tests y su entrada en docs/api.txt.


7. NÚCLEO DEL BACKEND (2026-11-04)
----------------------------------
(Foto del punto 7: sin frontend, alertas, mail ni importador; eso vino después, puntos 8 y 9.) La API completa (método, body, respuesta) está en docs/api.txt: es la
referencia para hacer las pantallas.

7.1 Estructura
  app/servicios.py  LO COMÚN: ErrorDeNegocio, NoEncontrado; validadores _texto, _fecha, _numero, _id (id entero > 0),
                    _opcion, _mail, _documento (DNI 7-8 / CUIT 11, solo dígitos), _ahora, _hoy, _fila, _exigir_activo;
                    ESCRITURA AUDITADA _insertar / _actualizar / _borrar (llenan creado_por/creado_en/modificado_por/
                    modificado_en y dejan el renglón del historial en la misma transacción), _registrar (eventos que
                    no son una fila: venta, pago...), _historial(c, entidad, id) y historial() público.
                    REGLA: ningún caso de uso escribe en una tabla de negocio sin pasar por esos helpers.
  app/adjuntos.py   validar(nombre, datos, permitidos) (extensión + FIRMA + tamaño 20 MB), guardar/borrar/ruta en
                    data/adjuntos/<vehiculos|polizas|documentos>/<id>/ con nombre aleatorio. El archivo se escribe
                    antes del INSERT (y se borra si la transacción falla); lo eliminado se borra después del commit.
                    "Un archivo activo por dueño" (póliza, documento): subir_unico/dar_de_baja/para_bajar (punto 10).
  app/secretos.py   cifrado reversible (Fernet) de la contraseña SMTP; clave en data/clave_secretos.key (punto 10).
  app/companias.py  CRUD + ficha (pólizas y dominios asegurados hoy).
  app/clientes.py   CRUD + ficha (vehículos actuales con "asegurado por", anteriores, flotas, pólizas).
  app/polizas.py    EL CORAZÓN: _coberturas() (intervalos de cobertura por vehículo, directa o vía flota recortada a la
                    permanencia), superposición, cobertura_vigente/coberturas_vigentes/asegurado_por (los usan
                    vehículos, clientes, flotas y compañías), estado deducido, renovación, anulación, pagos y adjunto.
  app/flotas.py     CRUD + pertenencia: _entrar_a_flota y _sacar_de_flota (los reusa vehiculos.py) + ficha.
  app/vehiculos.py  limpiar_dominio (sin validar: búsquedas de vehículos y de clientes por dominio) y
                    normalizar_dominio (limpia + valida formato: alta/edición), CRUD (crear con flota_id = alta desde la flota), vender, fotos, ficha.
  Dependencias (sin ciclos): servicios <- adjuntos <- polizas <- flotas <- vehiculos; clientes y companias usan polizas.
  app/main.py       rutas delgadas: _campos(body, CAMPOS) pasa el body crudo; _archivo() entrega fotos/adjuntos inline.
  app/db.py         ESQUEMA completo (abajo), transaccion() con BEGIN IMMEDIATE, semilla de compañías.
                    transaccion() es REENTRANTE (punto 9): anidada en el mismo hilo reusa la conexión con un SAVEPOINT
                    (si falla deshace solo lo suyo; el commit lo hace la de afuera). Hoy solo la usa el importador.

7.2 Tablas (todas las de negocio con creado_por/creado_en/modificado_por/modificado_en; ver ESQUEMA en db.py)
  historial          append-only (triggers que impiden UPDATE/DELETE): cuando, legajo, usuario, entidad, entidad_id,
                     accion, antes/despues (JSON, solo lo que cambió). entidad_id sin FK: el rastro sobrevive al borrado.
                     Los eventos de tablas hijas se registran contra su raíz (una venta o una foto en "vehiculo", un pago
                     o un adjunto en "poliza", la entrada/salida de flota en "flota" Y en "vehiculo").
  companias          nombre único NOCASE, cuit, codigo_productor, telefono_siniestros, mail, telefono, web, notas, activa.
                     Semilla La Segunda y ATM UNA sola vez (config 'semilla_companias'): si se eliminan, no vuelven.
  clientes           apellido_nombre, documento (único si no está vacío), mail, telefono, domicilio, notas, activo.
  vehiculos          dominio único normalizado, marca, modelo, tipo, anio, uso, activo. SIN cliente_id: el dueño sale de
  vehiculo_titulares (vehiculo_id, cliente_id, desde, hasta): índice único del renglón abierto (hasta NULL).
  vehiculo_fotos     posicion CHECK (frente/lateral_izq/lateral_der/trasera/extra), archivo, nombre, tipo, tamanio,
                     descripcion, activa.
  flotas             nombre (único por cliente, NOCASE), cliente_id, notas, activa.
  flota_vehiculos    (flota_id, vehiculo_id, desde, hasta): índice único del renglón abierto por vehículo.
  polizas            compania_id + numero UNIQUE, cliente_id, vehiculo_id y flota_id nunca los dos (CHECK; ninguno =
                     PERSONAL del cliente: vida, hogar, AP), cobertura, zona_riesgo,
                     vigencia_desde/hasta (CHECK hasta > desde), medio_pago, cantidad_cuotas (CHECK >= 1),
                     frecuencia_refacturacion (CHECK de la lista), primer_vencimiento, renueva_a_id, anulada,
                     motivo_anulacion, notas.
  poliza_pagos       poliza_id, numero_cuota (UNIQUE por póliza), fecha_pago, vencimiento_pagado, nuevo_vencimiento.
  poliza_adjuntos    poliza_id, archivo, nombre, tipo, tamanio, es_imagen, activo.

7.3 Permisos (criterio, binario es_admin)
  Cualquier usuario logueado: ver todo; cargar/editar/dar de baja/reactivar clientes, vehículos y flotas; vender;
  vincular/quitar de flota; fotos; pólizas (alta, edición, renovar, anular), pagos y adjuntos.
  Solo administrador: ELIMINAR (clientes, vehículos, flotas, pólizas, compañías), manejar COMPAÑÍAS (alta, edición,
  baja/reactivación), reactivar una póliza anulada y borrar el último pago (correcciones), usuarios.
  Se controla en main.py con Usuario/Admin (como UltraMantenimiento).

7.4 Reglas implementadas (cada una con su test en tests/)
  - Auditoría: columnas + historial en la misma transacción; si el caso de uso falla no queda ni el cambio ni el rastro.
  - Dar de baja ≠ eliminar. Eliminar solo sin nada vinculado (si no: "no se elimina, se da de baja / se anula").
    Lo dado de baja no se ELIGE para algo nuevo (dueño, comprador, compañía/vehículo/flota de una póliza nueva,
    flota destino), salvo que la fila ya lo tuviera.
  - Dominio: mayúsculas, sin espacios/guiones/puntos; AAA123, AA123BB, 123ABC, A123BCD; único. "FLOTA" no pasa.
  - Venta: cierra titular, abre el del comprador y saca de la flota, en una transacción; fecha >= desde del titular
    y >= desde en la flota. Historial en el vehículo y en los dos clientes.
  - Fotos: 4 fijas + extras; reemplazar archiva; más de 5 archivadas por posición -> se elimina la más vieja (renglón y
    archivo, con su renglón de historial "foto_eliminada"); extras se dan de baja; fijas no se dan de baja.
  - Firma de archivos: JPG FFD8FF, PNG 89504E47..., PDF "%PDF-". Vehículo: JPG/PNG. Póliza: JPG/PNG/PDF.
  - Flotas: un cliente; solo vehículos cuyo dueño actual es ese cliente (y desde >= desde del titular); una sola
    flota a la vez; reingreso no antes de la última salida.
  - Pólizas: número a dígitos sin ceros adelante; único por compañía. Superposición (semiabierta) directa, vía flota,
    entre pólizas de la misma flota y al sumar un vehículo a una flota asegurada. Renovar = nueva encadenada
    (renueva_a_id), una sola renovación no anulada por póliza. Anular libera la cobertura; desanular revalida.
  - Estado: anulada > renovada > vencida > a_iniciar > por_vencer > vigente (ver 7.5).
  - Cuotas: "cuota n de N"; cada pago registra el vencimiento que salda y el próximo; la última no tiene próximo.
  - Concurrencia: tests/test_concurrencia.py (dos hilos cargando pólizas superpuestas: una entra, la otra recibe el
    mensaje de la regla). Con el BEGIN diferido de antes ese test falla con "database is locked".

7.5 Decisiones tomadas en el punto 7 (no estaban definidas; revisar con el usuario si algo no cierra)
  - CONCURRENCIA: conectar() usa isolation_level=None + busy_timeout 30 s y transaccion() abre BEGIN IMMEDIATE (también
    las lecturas: es simple y con pocos usuarios no se nota). NO se activó WAL, para que copiar el .db siga siendo una
    copia completa. inicializar() corre el executescript fuera de transaccion() (executescript confirma solo).
  - VIGENCIA SEMIABIERTA [desde, hasta): el día "hasta" la póliza ya no cuenta como vigente (cuenta la renovación).
  - ESTADO "a_iniciar": no estaba en la lista (vigente/por vencer/vencida/renovada/anulada) pero una renovación cargada
    antes de tiempo no es ninguna de esas. "renovada" gana sobre vigente/vencida: la vieja que sigue corriendo con su
    renovación ya cargada no pide atención. "por_vencer" = faltan <= N días, N = aviso_vigencia de Opciones (los días
    antes en que aparece la alerta de vigencia, 15 por defecto; punto 10).
  - Número de póliza: además de sacar lo que no es dígito, se sacan los CEROS A LA IZQUIERDA (si no, "0123" y "123"
    serían dos pólizas). Un float entero (12345678.0, como lo lee openpyxl) se toma como entero.
  - Asegurado (cliente_id) de la póliza: por defecto el dueño actual del vehículo; se permite otro (tomador distinto del
    titular). En flota es siempre el dueño de la flota. Editar sin mandar cliente_id conserva el que tenía. Renovar
    toma el dueño actual (si se vendió, renueva el comprador; la vieja sigue siendo del vendedor).
  - Venta: la póliza DIRECTA del vendedor sigue cubriendo el vehículo hasta su vencimiento ("asegurado por" la sigue
    mostrando). No se anula sola: lo decide el productor.
  - Renovación: copia compañía, cobertura, zona, medio de pago, cuotas y frecuencia; NO copia número, notas ni
    primer_vencimiento. Plazo por defecto: el mismo en meses si la anterior iba de día N a día N, si no en días.
    La compañía se puede cambiar al renovar.
  - Cuotas: primer_vencimiento en la póliza (vencimiento de la cuota 1); el resto sale de los pagos. Si el pago no trae
    nuevo vencimiento y hay frecuencia, se calcula sumándola al vencimiento pagado; sin frecuencia es obligatorio.
    Debe ser posterior al vencimiento pagado. El importe NO se guarda (consigna: por ahora solo fecha).
    Para importar pólizas a mitad de plan, el importador carga los pagos ya hechos (punto 9.3).
    proximo_vencimiento_sugerido (ficha de la póliza) = polizas.proximo_vencimiento_sugerido(p): la MISMA función que
    usa registrar_pago cuando el pago no trae nuevo_vencimiento.
  - Corregir errores: desanular póliza y borrar el ÚLTIMO pago (solo admin, con historial). Los pagos no se editan.
  - Adjunto de póliza: uno activo; subir otro archiva el anterior (sin límite); también se puede dar de baja.
  - Fotos: las de posición fija no se dan de baja (se reemplazan); se exige vehículo activo para subir.
  - tipo y uso del vehículo: texto libre (el frontend puede ofrecer los valores del Excel como sugerencia). El formato
    del dominio NO se cruza con el tipo (una moto con formato de auto pasa): cualquiera de los 4 formatos vale.
    Patentes anteriores a 1995 (provinciales) y diplomáticas no se aceptan.
  - Ficha de la flota trae todos los que estuvieron con pertenece=true/false; ocultar es cosa de la pantalla.
  - Ficha del vehículo trae fotos_ocultas siempre (archivadas + extras de baja); ocultar es cosa de la pantalla.
  - Usuarios y sesiones no van al historial (no son tablas de negocio).
  - El nombre del usuario se guarda en creado_por/modificado_por (texto, como UltraMantenimiento); el historial guarda
    además el legajo.

7.6 Tests
  tests/ayudas.py (datos inventados: dominios AAA123..., clientes "Ficticio"; archivos con firma JPG/PNG/PDF/EXE),
  test_historial.py, test_clientes.py (+ compañías), test_vehiculos.py, test_flotas.py, test_polizas.py,
  test_concurrencia.py, además de los del esqueleto.


8. DOCUMENTACIÓN, OPCIONES, ALERTAS, CRONOGRAMA Y MAIL SEMANAL (2026-11-04, backend; sin frontend)
---------------------------------------------------------------------------------------------------
API completa en docs/api.txt (secciones Documentación, Alertas, Cronograma, Opciones, Mail semanal).

8.1 Módulos nuevos (dependencias sin ciclos: servicios <- opciones <- polizas/documentacion <- alertas, cronograma
    <- correo; vehiculos.py y clientes.py usan documentacion para sus fichas)
  app/opciones.py       config clave -> valor JSON. _leer(c) completa con DEFECTOS (la usan todos los que avisan);
                        leer() sin la contraseña; guardar(usuario, **solo lo que cambia) valida TODO antes de escribir y
                        deja historial (entidad "opciones", id 1, contraseña enmascarada). ritmo(op, tipo) = el ÚNICO
                        lugar que lee "aparece N / urgente M" (punto 10): alertas, polizas._dias_por_vencer y el
                        por_vencer de documentacion.
  app/documentacion.py  tipos (catálogo) + documentos: crear, actualizar, renovar, baja/alta, eliminar, ficha con cadena;
                        actuales(c, vehiculo_id|cliente_id) para las fichas.
  app/alertas.py        funciones PURAS alerta_vigencia/alerta_cuota/alerta_documento/alerta_sin_seguro + ordenar();
                        _calcular(c, hoy) junta los datos; listar(tipo, nivel, hoy).
  app/cronograma.py     proyectar_cuotas() PURA; eventos(anio, mes).
  app/correo.py         periodo() y armar() PURAS; enviar() (smtplib: ssl -> SMTP_SSL, tls -> STARTTLS, ninguna);
                        revisar(ahora) = una vuelta del programador; mandar_prueba; envios/estado/vista_previa;
                        iniciar_programador()/detener_programador() desde el lifespan de main.py.
  Tablas: documento_tipos (nombre único NOCASE, aplica_a vehiculo|cliente|ambos, activo; semilla una vez con config
  'semilla_documento_tipos'), documentos (tipo_id, vehiculo_id XOR cliente_id por CHECK, vencimiento, notas,
  renueva_a_id con índice único, activo), envios_mail (APPEND-ONLY con triggers; índice único del período semanal ok).
  servicios.ENTIDADES suma documento, documento_tipo y opciones. Eliminar vehículo/cliente: 400 si tiene documentación.

8.2 Reglas (cada una con su test: test_opciones, test_documentacion, test_alertas, test_cronograma, test_correo)
  - Opciones: escribir y LEER solo admin. Ritmo: aviso_* enteros 1-365, urgente_* 0-365, urgente <= aviso (punto 10);
    mails validados con _mail y sin repetir (400); contraseña cifrada, nunca sale por la API ni en el historial.
  - Documentación: dueño = vehículo O cliente según aplica_a del tipo; un solo actual por tipo y dueño; renovar =
    renglón nuevo con vencimiento posterior, el anterior queda "renovado"; baja deja de avisar.
  - Alertas: ver el docstring de alertas.py (niveles, escalones, "sucedida", flota no cuenta como sin seguro).
  - Cronograma: estimadas desde el vencimiento real + frecuencia*i (no encadenadas), < vigencia_hasta y <= cuotas.
  - Mail: un envío semanal exitoso por período; catch-up al arrancar; reintento a la hora; registro de todo.

8.3 Decisiones tomadas en el punto 8 (no estaban definidas; revisar con el usuario si algo no cierra)
  - VENCIMIENTO de documentos y cuotas = último día válido (vencida desde el día siguiente). La vigencia de la póliza
    sigue semiabierta (vencida el mismo día "hasta").
  - NIVEL urgente: faltan <= urgente_<tipo> de Opciones (REEMPLAZADO en el punto 10: antes era el menor de los avisos
    escalonados de vigencia y min(7, aviso) para cuota y documentación).
  - Póliza vencida sin renovar: la alerta de vigencia se ve 30 días más (alertas.VENCIDAS_VISIBLES); después queda el
    "sin seguro" del vehículo (si está activo). Mientras se ve la de vigencia, el vehículo NO tiene además la de "sin
    seguro" (punto 10: una sola alerta por vehículo).
  - "Sucedida": si otra póliza (cargada como nueva, no como renovación, p. ej. cambio de compañía) ya cubre el vehículo
    o la flota desde el día en que esta termina, no hay alerta de vigencia.
  - Cuota impaga vencida: avisa sin límite de tiempo hasta cargar el pago (aunque la póliza haya vencido/renovado).
    OJO importador: pólizas a mitad de plan tienen que traer los pagos hechos, o van a aparecer cuotas vencidas
    (resuelto en el punto 9.3).
  - Cronograma incluye las cuotas YA PAGADAS (pagada=true) y el fin de vigencia de pólizas renovadas (con estado), y
    documentos renovados; no incluye inicio de vigencia.
  - GET /api/opciones es solo admin (trae usuario SMTP y destinatarios); los demás no la necesitan: las alertas ya
    vienen calculadas. PATCH (parcial) en vez de PUT completo, para poder guardar una sección por vez.
  - Tipos de documentación: los maneja el administrador (son configuración). Documentos: cualquier usuario; eliminar
    uno, solo admin. aplica_a 'ambos' agregado para tipos que el productor quiera cargar a cualquiera.
  - Mail: sale aunque no haya alertas, para que se note que funciona (punto 10: antes mira una semana más; si sigue
    vacío, "sin vencimientos próximos"). Sin cuenta SMTP o
    sin destinatarios el programador no intenta ni registra nada. "Ya salió" = hay un envío semanal ok hecho después
    del momento programado (así cambiar día/hora no repite). Si la app estuvo apagada varias semanas, sale UN solo
    resumen. Falla -> registro con error y reintento a los 60 min. El mail se manda fuera de la transacción (no frena
    a los usuarios); un threading.Lock evita dos revisiones a la vez. La prueba no cuenta como envío semanal.
  - smtp_puerto por defecto 587 (no cambia solo al elegir ssl: el admin pone 465). Remitente vacío -> se usa el usuario.
  - La contraseña SMTP se guarda CIFRADA (punto 10; la versión anterior la guardaba en texto plano y se migra sola).
  - Documentos: número obligatorio y foto opcional desde el punto 10; el cronograma/alertas no distinguen tipos.


8. FRONTEND DEL DOMINIO (2026-11-04)
------------------------------------
Pantallas en frontend/app.js (bloque "PANTALLAS DEL DOMINIO", después de `const VISTAS = {}`), pestañas en index.html,
estilos al final de styles.css, pasos en ayuda.js. Alertas, cronograma, documentación y opciones de mail: ver 8.F.
  Navegación: cada pestaña es lista sin parámetro y ficha con el id: irA('clientes') / irA('clientes/7'). La ficha
    cargada queda en S.actual (los botones la pasan a los modales: modalCliente(S.actual)). Filtros de los listados en
    S.filtros (se recuerdan mientras se navega; Inicio los usa con irPolizas(estado) e irSinSeguro()).
  Inicio: arriba las alertas vencidas/urgentes (las primeras 8, con "Ver todas"), después contadores (clientes,
    vehículos, pólizas vigentes, por vencer, sin seguro) + tablas de por vencer y sin seguro.
  Clientes: búsqueda por la API (nombre/documento/mail y dominio de sus vehículos actuales; el parche que consultaba
    /api/vehiculos aparte se quitó al llegar eso a la API). Ficha: datos, vehículos (vendidos ocultos), flotas, pólizas,
    documentación, historial.
  Vehículos: búsqueda + "Solo sin seguro vigente". Ficha: datos, seguro (+ adjunto de la póliza vigente, directa o de la
    flota), titulares, flota, pólizas, documentación, 4 fotos fijas (Reemplazar, "Ver anteriores" en <details>), extras (baja, ocultas
    con "Ver ocultos"), historial. Venta en modal.
  Flotas: lista y ficha (vehículos que ya no pertenecen = tr.baja ocultos; Cargar nuevo / Vincular existente / Sacar).
  Pólizas: búsqueda, compañía, chips de estado, "Incluir anuladas". Un solo modal modalPoliza() para alta, edición y
    renovación (en renovación precarga todo, desde = hasta anterior y "hasta" vacío = mismo plazo, lo calcula el servidor).
    Ficha: datos, cuotas (Registrar pago), cadena de renovaciones, vehículos cubiertos, adjunto, historial.
  Compañías: lista y ficha; alta/edición/baja/eliminar solo con soloAdmin().
  Helpers comunes: formModal(id, título, campos, alGuardar) (usa enviar()), hacer(ruta, {metodo, pregunta, listo, ir})
    para botones de acción (sin `ir` redibuja con refrescar(): sin "Cargando…" y sin perder el scroll), aqui(), cInput/cSelect/cArea, datos() (pares título/valor YA escapados), tablaPolizas(),
    tablaVehiculos(), tarjetaHistorial(), chipEstado(), textoAsegurado(); archivos con fetch+Bearer -> blob
    (urlArchivo, cargarImagenes para <img data-archivo>, abrirArchivo, subirArchivo con FormData).
  "Ver ocultos" ahora oculta cualquier `.baja` dentro de [data-ocultos-tabla] (filas y fichas de fotos).
  Los ids de los bloques (#ficha-cliente, #ve-fotos, #po-cuotas…) los usa ayuda.js: si se renombran, revisarlo y correr
    el chequeo de pasos huérfanos (8.H).
  Revisión visual: _t.html con el token + `?js=` para abrir modales/enviar formularios desde Edge headless; el headless
    no baja de ~500 px de ancho (una captura de 390 px sale recortada sin que la página esté mal).
  (Resueltos en la API: búsqueda de clientes por dominio y proximo_vencimiento_sugerido en la ficha de la póliza.)

8.F Alertas, cronograma, documentación y opciones de mail (frontend, 2026-11-04; bloque al final de app.js)
  Pestañas nuevas: Alertas (con badge #menu-alertas = vencidas + urgentes, lo refresca actualizarContadorAlertas() en cada
    irA/refrescar), Cronograma y Documentación. El clic del menú usa closest('[data-vista]') por el <span> del badge.
  Alertas: GET /api/alertas sin filtro y chips por tipo filtrados en pantalla (así cada chip muestra su cantidad);
    agrupadas por nivel (#al-vencida/#al-urgente/#al-proxima). Cada una enlaza a destino(x) (póliza; documento o sin
    seguro -> ficha del vehículo o del cliente). Acciones que REUSAN los modales de las fichas con { volver: aqui() }:
    cuota -> pagarDesdeAlerta() -> modalPago(ficha, {volver}); vigencia -> renovarDesdeAlerta() -> modalPoliza(p,
    {renovar, volver}); documentación -> renovarDocumento(id); sin seguro -> modalPoliza(null, {vehiculo_id, volver}).
  modalPago precarga nuevo_vencimiento con proximo_vencimiento_sugerido de la ficha (editable); sin él, el texto de antes.
  Documentación: DECISIÓN: el listado general es una pestaña propia "Documentación" (filtro por tipo + chips de estado
    contra GET /api/documentos), no una sección de Alertas: Alertas solo muestra lo que vence dentro del aviso. Alta solo
    desde la ficha del dueño (tarjetaDocumentos #ve-docs / #cl-docs, que pide documentosDe() con incluir_baja e
    incluir_renovados: renovados y de baja = .baja tras "Ver ocultos"). Modales f-documento (alta/corrección),
    f-doc-renovar y el detalle f-doc-foto (número y foto: 10.6). Los tipos que se ofrecen: activos y con aplica_a del
    dueño o "ambos" (tiposPara).
  Cronograma: S.crono {anio, mes, vista 'mes'|'anio'}; mes = grilla lunes-domingo (en <640 px pasa a lista de los días con
    eventos), color por tipo (.ev-vigencia/.ev-cuota/.ev-documentacion), estimadas punteadas, hechas (pagada o estado
    renovada/renovado) tachadas con ✓; año = 12 tarjetas con cantidades por tipo, clic -> ese mes.
  Opciones (admin): SECCIONES_OPCIONES {html(conf), armar(d) -> body del PATCH, listo}; cada sección guarda sola y se
    redibuja con lo que devolvió el servidor (redibujarSeccion), sin pisar lo que se edita en otra. Avisos: los pares
    aparece/rojo de RITMOS (10.6; ya no la lista escalonada). listaEditable(clave,
    valores, {placeholder, encabezado, extra}) + leerListaEditable (una columna, sin arrastrar; cuenta también lo escrito
    sin "Agregar"). Contraseña SMTP: chip cargada/sin cargar, campo vacío = conservar, borrarPasswordSmtp() manda
    smtp_password_borrar. Prueba: el error queda en el formulario y la tabla de envíos se redibuja igual. Vista previa en
    <iframe sandbox=""> con srcdoc. Tipos de documentación en #op-doc-tipos (f-doc-tipo).
  Ayuda: PASOS de alertas, cronograma, documentacion, opciones (secciones nuevas), f-documento, f-doc-renovar,
    f-doc-tipo; el TOUR suma Documentación, Alertas, Cronograma y "Avisos y mail" (solo admin). (Rehecho en 8.H.)
  Faltantes de la API: ninguno. (Resuelto en 8.H: la barra se partía en dos renglones a 1366 px.)

8.H Menú agrupado, ayuda por pantalla, tour y chequeo de pasos huérfanos (frontend, 2026-11-04)
  MENÚ (index.html + menuMas/marcarMenu en app.js + styles.css): fila principal Inicio, Alertas (badge #menu-alertas),
    Cronograma, Clientes, Vehículos, Pólizas; desplegable "Más" (#menu-mas-boton + #menu-mas-lista) con Flotas, Compañías,
    Documentación y Usuarios (.solo-admin). Patrón "disclosure": botón con aria-expanded/aria-controls y una lista de
    enlaces. Los enlaces tienen href="#vista" (Tab los alcanza, botón del medio abre otra pestaña) y el clic normal hace
    preventDefault + irA. Teclado: Enter/Espacio/↓ abre (↑ abre en el último), ↑ ↓ recorren, Esc cierra y vuelve al botón;
    elegir, clic afuera o sacar el foco con Tab la cierran. marcarMenu(vista) (lo llama irA) marca .activo + aria-current
    en la pestaña y también .activo en "Más" si la vista está adentro. Si la lista no entra a la derecha se abre hacia la
    izquierda (.hacia-izquierda). Anchos: > 1300 px todo en un renglón; <= 1300 px arriba marca, Ayuda, Tour y sesión, y el
    menú en su propio renglón; <= 900 px se oculta el texto de la marca (.marca-texto); <= 640 px el menú puede ir en dos
    renglones (sin scroll horizontal: el overflow cortaría la lista de "Más"). Una pantalla nueva que se use poco va en "Más".
  AYUDA (ayuda.js): claves de PASOS = pantalla ('clientes' listado, 'clientes-ficha' ficha con id, igual vehiculos/flotas/
    polizas/companias; 'cronograma' y 'cronograma-anio' según S.crono.vista) o id del <form> del modal. claveActual() decide.
    Cada paso { el, titulo, texto, si }: `si` dice cuándo corresponde según el ESTADO (esAdmin, S.actual.anulada,
    data-modo del formulario), nunca según si el elemento está. Los formularios multiuso llevan data-modo puesto por app.js:
    f-poliza alta|editar|renovar, f-vehiculo alta|flota|editar, f-flota y f-usuario alta|editar, f-documento alta|editar.
    Helpers: cabecera(t) = botón de la cabecera de la ficha con texto EXACTO (no confunde "Editar" con el de una tabla);
    botonExacto(t, raiz) ("Renovar" ≠ "Renovar documento"); intro() = el párrafo entre el título y los campos del modal.
  TOUR: sigue el flujo real navegando (Compañía -> Cliente -> Vehículo/Flota y fotos -> Póliza: vigencia, cuotas, adjunto
    -> Alertas y Cronograma -> pago desde la alerta -> Renovar -> Documentación -> Opciones (admin) -> Ayuda). `ir` puede
    ser asíncrono: ejemplo(tipo) busca una ficha con datos por la API (BUSCAR) y, si no hay, cae en el listado; el tour no
    saltea pasos sin elemento (los muestra centrados), así que con la base vacía se explica igual: los textos están
    escritos para leerse sin el resaltado. El motor reintenta ~1 s antes de dar un elemento por ausente (los listados
    pintan la tabla en un segundo tiempo).
  CHEQUEO DE PASOS HUÉRFANOS (obligatorio al tocar textos de botones, ids o ayuda.js): frontend/chequeo_ayuda.js (index.html
    NO lo carga) recorre ~50 escenarios (cada pantalla y ficha, póliza anulada/renovada, vehículo de baja, y cada formulario
    en cada modo, abiertos con las mismas funciones de app.js) y el tour completo, y deja el JSON en
    <pre id="chequeo-resultado">. Cómo correrlo:
      1. Servidor de prueba: AUTO_PUERTO=8098, AUTO_DB=<archivo temporal fuera del repo>, AUTO_REPO="", AUTO_MAIL=0,
         AUTO_NAVEGADOR=0, `.venv\Scripts\python.exe -m app`. Cargar datos INVENTADOS por la API (clientes "Ficticio",
         dominios AAA123…; con una póliza con pagos, una anulada, una renovada, una flota con un vehículo que salió, un
         vehículo de baja, documentos renovados y de baja, y un segundo usuario) o dejar la base vacía.
      2. frontend/_t.html = copia de index.html con, antes de app.js,
         <script>localStorage.setItem('auto_token', new URLSearchParams(location.search).get('token'));</script>
         y después de ayuda.js <script src="/static/chequeo_ayuda.js"></script>.
      3. msedge.exe --headless=new --disable-gpu --window-size=1366,900 --virtual-time-budget=240000 --dump-dom
         "http://127.0.0.1:8098/static/_t.html?token=<token>" y leer el JSON del <pre> (resumen.huerfanos, y por escenario
         clave / aplican / total / huerfanos; "sinCubrir" = claves de PASOS que ningún escenario abrió).
      4. BORRAR frontend/_t.html y apagar el servidor.
    Los datos de prueba tienen que incluir una póliza PERSONAL (con personas aseguradas) y una de un BIEN (celular), que
    abren 4 escenarios propios, y alguna póliza con la campanita de avisos de cuota PRENDIDA (viene apagada y sin ella no hay alertas de cuota).
    "Ver anteriores" (ficha del vehículo) solo aparece si hay fotos reemplazadas.
    Con datos: 0 huérfanos. Con la base vacía solo quedan los que dependen de datos (tablas vacías, botones de filas,
    alertas, fichas que no se pueden abrir); en el tour, los pasos de ficha se muestran centrados.


9. IMPORTADOR DEL EXCEL (2026-11-04)
------------------------------------
herramientas/importar_excel.py (corre desde el entorno de desarrollo: openpyxl está en requirements-dev.txt, la app no
lo necesita). Tests: tests/test_importador.py, con un .xlsx SINTÉTICO armado en el test (nunca datos reales).
*.xlsx/*.xls están en .gitignore: el Excel real nunca entra al repo.

9.1 Uso
  .venv\Scripts\python.exe herramientas\importar_excel.py <archivo.xlsx> --db <base.db>             simulación
  .venv\Scripts\python.exe herramientas\importar_excel.py <archivo.xlsx> --db <base.db> --aplicar   escribe
  Para la instalación: --db data\automotor.db (o la de AUTO_DB). Salida 0 = todo entró o ya estaba; 1 = hubo filas o
  hojas rechazadas (ver el reporte); 2 = no existe el archivo.
  Reporte: por hoja (compañía detectada), por fila: SE CREARÍA / NUEVAS (cliente, vehículo o flota, póliza, cuotas
  pagas registradas, próxima cuota y lo que se dedujo), YA EXISTEN, RECHAZADAS (con el mensaje de la regla) y REVISAR.

9.2 Cómo lee el Excel
  Cada hoja = una compañía (nombre de la hoja comparado sin acentos/mayúsculas con las compañías de la base; si no hay,
  la hoja no se importa y se avisa). El encabezado se busca en las primeras 10 filas (la que tiene ASEGURADO y POLIZA:
  LA SEGUNDA en la 1, ATM en la 2); los nombres se comparan sin acentos, espacios ni signos, así "DOMINIIO ", "A�O"
  (acento mal codificado -> "AO") y "AÑO" valen. Renglones vacíos se saltean; el número de fila del reporte es el del Excel.
  Mapeo: ASEGURADO -> cliente.apellido_nombre (tal cual); MAIL -> cliente.mail; DOMINIO -> vehículo (o "FLOTA");
  MARCA Y MODELO -> primera palabra = marca, el resto modelo (ATM trae MARCA y MODELO separadas); TIPO, AÑO, USO;
  POLIZA -> polizas.normalizar_numero; COBERTURA; ZONA RIESGO / ZONA DE RIESGO; VIGENCIA DESDE/HASTA; MEDIO DE PAGO;
  PLAN DE PAGOS "3 CUOTAS" -> cantidad_cuotas; REFACTURACION -> frecuencia; FECHA REFACTURACION -> próximo vencimiento.
  Fechas: datetime de openpyxl, texto ISO o dd/mm/aaaa, o número de serie de Excel.

9.3 Decisiones (tomadas acá; revisar con el usuario si algo no cierra)
  - UNA TRANSACCIÓN POR FILA, no por archivo: la fila (cliente + vehículo/flota + póliza + pagos) entra entera o no
    entra, una fila mala no frena a las otras (se corrige el Excel y se vuelve a correr: es idempotente) y no se retiene
    el permiso de escritura de la base durante todo el archivo mientras otros usuarios trabajan. Para eso
    db.transaccion() se hizo reentrante (SAVEPOINT): la fila abre la transacción y los casos de uso públicos de
    clientes/vehiculos/flotas/polizas que llama corren adentro. NADA de SQL directo: mismas reglas, auditoría e historial.
  - USUARIO "Importación" (legajo vacío): no es una cuenta (no puede entrar a la app); deja claro en creado_por y en el
    historial qué vino del Excel. No se usó el admin para no confundirlo con una carga a mano.
  - SIMULACIÓN = lo mismo que --aplicar sobre una COPIA temporal de la base (API de backup de sqlite), que se borra al
    terminar: el reporte sale de las reglas reales (superposición, dominio, mail...) y la base indicada no se toca (si
    no existe, no se crea). --aplicar copia antes la base al lado: <base>_antes_de_importar_<AAAAMMDD_HHMMSS>.db.
  - IDEMPOTENCIA: cliente por nombre normalizado (sin acentos, signos ni mayúsculas: "Pérez, Juan" = "PEREZ JUAN";
    si hay dos iguales en la base la fila se rechaza), vehículo por dominio, flota por nombre dentro del cliente, póliza
    por compañía + número. Lo que ya existe NO se modifica: una póliza existente se saltea entera (ni sus pagos); si el
    mail del Excel difiere del del cliente, se avisa en REVISAR y no se cambia.
  - Un dominio que ya es de OTRO cliente: la fila se rechaza (puede ser una venta o un error; lo decide el productor).
  - Titular desde = el menor entre la vigencia desde y hoy (el Excel no dice desde cuándo es el dueño).
  - FLOTA: flota nueva del cliente, nombre "Flota póliza <número>", sin vehículos (notas: tipo/uso del Excel y que hay
    que cargarlos); la póliza cubre esa flota.
  - CUOTAS A MITAD DE PLAN (planificar_cuotas): calendario cada `frecuencia` meses dentro de [desde, hasta), calculado
    desde un ancla (ancla ± k meses, no encadenado): la FECHA REFACTURACION si viene (el próximo vencimiento conocido),
    si no la vigencia desde. Cantidad de cuotas = el plan si viene, si no las del calendario. Se registran como pagadas
    (fecha de pago = su vencimiento, nota "Registrada por la importación del Excel...") las anteriores a la FECHA
    REFACTURACION, o sin ella las vencidas antes de hoy (la que vence hoy queda como próxima). Sin REFACTURACION pero con
    plan que divide justo la vigencia (3 cuotas en 3 meses) la frecuencia se DEDUCE (mensual) y se informa.
    No se deduce (queda sin pagos ni primer vencimiento, en REVISAR y en las notas de la póliza): plan y refacturación
    que no coinciden, frecuencia desconocida, plan ilegible, fecha de refacturación fuera de la vigencia, sin plan ni
    refacturación. Fecha de refacturación ya pasada: se registra lo anterior y se avisa (si se pagó, cargar el pago).
  - Filas rechazadas: falta asegurado o vigencia, fecha inválida, dominio inválido, número de póliza vacío, o cualquier
    regla de los servicios (superposición, mail inválido, cliente de baja...): el motivo es el mensaje de la app.

9.4 Corrida contra el Excel real (2026-11-04, base temporal fuera del repo; nunca contra data/)
  9 filas (3 LA SEGUNDA + 6 ATM): las 9 entran, 0 rechazadas, 0 para revisar; la segunda corrida da 9 "ya estaban".
  Supuestos a confirmar con el usuario al importar a la base real: La Segunda "3 CUOTAS" en 3 meses -> mensual con la
  cuota 1 el día de inicio; en ATM con FECHA REFACTURACION (2 filas) el calendario queda anclado en esa fecha, que no
  cae el mismo día que la vigencia desde (la primera cuota no coincide con el inicio); una póliza ATM que empezó ayer
  queda con la cuota 1 registrada como paga. Alertas después de importar: ninguna cuota vencida; 3 cuotas urgentes
  reales, 1 vigencia próxima y 1 "sin seguro" de una póliza que empieza en 2 días (regla existente: "sin seguro" mira hoy).
  (Esa corrida fue con el ritmo viejo 30/15/7: con el del punto 10 los números de "urgente"/"próxima" cambian.)


10. DECISIONES POSTERIORES DEL USUARIO (2026-11-04, backend; consigna punto 6)
------------------------------------------------------------------------------
Contrato exacto en docs/api.txt (Opciones, Alertas, Documentación, Mail semanal). El frontend ya usa este contrato
(adaptado el 2026-11-04: ver 10.6).

10.1 Contraseña SMTP cifrada (app/secretos.py)
  - Fernet (paquete `cryptography`, en requirements.txt): AES + HMAC, reversible (hace falta para el login SMTP).
    Se eligió sobre DPAPI de Windows porque DPAPI ata la clave al USUARIO de Windows: si la app corre como servicio o
    con otra cuenta, o se cambia el usuario, deja de descifrar sin aviso, y no se puede probar igual en los tests ni
    en el workflow. Fernet es multiplataforma y la clave se puede respaldar a propósito.
  - CLAVE en data/clave_secretos.key (al lado de la base, respeta AUTO_DB), NO en la base: copiar o mandar solo el
    .db no expone la contraseña. Se crea sola al primer cifrado (open "xb": dos hilos no se pisan); dañada, se
    reemplaza al cargar una contraseña nueva. Backup completo = el .db + ese archivo.
  - Guardado: "fernet:<token>" en config.smtp_password. opciones.password_smtp(op) la descifra (solo correo.py).
  - Si falta la clave o no es la que cifró: ErrorDeNegocio "...Volvé a cargar la contraseña del mail en Opciones."
    GET /api/opciones lo muestra en smtp_password_error; el envío semanal queda registrado con ese error (y se
    reintenta a la hora); la prueba da 400. Nunca un 500. Cargar la contraseña de nuevo lo arregla.
  - MIGRACIÓN al arrancar (opciones.migrar, desde db.inicializar, idempotente): una contraseña en texto plano de la
    versión anterior se cifra, con PRAGMA secure_delete para que el texto plano no quede en el espacio libre del
    archivo (hay un test que busca la contraseña en los bytes del .db). Historial: acción "migracion", usuario
    Sistema, enmascarado. Guardar la misma contraseña que ya estaba no es un cambio (no deja historial).
  - PyInstaller: el import estático + hook-cryptography de pyinstaller-hooks-contrib lo empaquetan; compilar.py suma
    --hidden-import cryptography.fernet por las dudas. (No se compiló para probarlo.)
  - servicios.SISTEMA = {"legajo": None, "nombre": "Sistema"} (lo usan el programador del mail y las migraciones).

10.2 Ritmo de las alertas (reemplaza la lista escalonada 30/15/7)
  - Cada tipo: aviso_<tipo> = APARECE N días antes y se ve TODOS los días desde ahí; urgente_<tipo> = roja cuando
    faltan M o menos. Defaults: vigencia 15/3 (usuario); cuota 7/3 y documentación 30/3 (DECISIÓN: se mantuvieron sus
    N de antes y M=3 igual que vigencia; el usuario confirmó solo los de vigencia).
  - Validación: N entero 1-365, M entero 0-365 (0 = solo el último día), M <= N contra el valor guardado del otro
    (se puede mandar uno solo). _leer() ignora valores rotos a mano y ritmo() nunca devuelve M > N.
  - UN SOLO LUGAR: opciones.ritmo(op, tipo). Lo usan alertas._calcular (niveles), polizas._dias_por_vencer (estado
    por_vencer de pólizas = N de vigencia; con 15 por defecto, antes 30), documentacion._listar (por_vencer = N de
    documentación) y, vía alertas, el mail. cronograma.py no usa anticipaciones (muestra fechas, no avisos).
  - Alerta: aviso = N y urgente_desde = M con que se calculó (aviso ya no es "el escalón alcanzado").
  - MIGRACIÓN: config avisos_vigencia (lista) -> aviso_vigencia = su máximo, si aviso_vigencia no estaba guardado;
    si ese N queda < urgente_vigencia, el urgente baja a N; la clave vieja se borra; historial "migracion". Lista
    ilegible: se borra y quedan los de fábrica. Una base que nunca guardó la lista toma el 15 nuevo.

10.3 Una sola alerta por vehículo al vencer el seguro
  - DECISIÓN: gana la de VIGENCIA VENCIDA (tiene la acción: renovar) mientras se ve (VENCIDAS_VISIBLES = 30 días) y su
    texto dice que el vehículo (o los de la flota) quedó sin seguro. "Sin seguro" del vehículo se omite si su ÚLTIMA
    cobertura terminó justo con una póliza que tiene esa alerta visible. Queda "sin seguro" si nunca tuvo póliza, si
    la vencida ya pasó los 30 días, o si su cobertura terminó por otra razón (salió de la flota antes del fin).
    Póliza de flota vencida: una alerta (la de la flota), no una por vehículo.

10.4 Mail sin alertas
  - correo.alertas_del_resumen(hoy) decide para el envío semanal, la prueba y la vista previa: alertas normales; si no
    hay ninguna, alertas.listar(extra=7) (7 días más en el "aparece" de cada tipo) con adelanto = True: asunto
    "... sin vencimientos en el período habitual; N en la semana siguiente" + párrafo correo.texto_adelanto(). Si
    sigue vacío, "sin vencimientos próximos" como antes. Vista previa devuelve además "adelanto".

10.5 Documentación: número y foto
  - documentos.numero TEXT NOT NULL DEFAULT '' (ESQUEMA + _agregar_columnas, primera columna agregada así).
    OBLIGATORIO en alta, corrección (PUT) y renovación (el número es del papel nuevo). DECISIÓN: los documentos
    viejos quedan con '' y valen (siguen avisando); se les pide al corregirlos o renovarlos. El texto de la alerta lo
    incluye ("VTV n.º X de AAA123") y la cadena de renovaciones también.
  - Foto OPCIONAL: tabla documento_fotos (misma forma que poliza_adjuntos), JPG/PNG/PDF con firma, una activa,
    subir otra ARCHIVA la anterior, "quitar" = baja (queda archivada). Rutas POST /api/documentos/{id}/foto,
    GET /api/documento-fotos/{id}, POST /api/documento-fotos/{id}/baja. Cualquier usuario (como el adjunto de
    póliza). DECISIONES: la renovación empieza sin foto (la vieja queda con el documento viejo); no se sube foto a un
    documento de baja; sí a uno renovado; eliminar el documento borra sus fotos (historial foto_eliminada + archivo
    después del commit). Cada Documento trae "foto" (la activa) y la ficha "fotos_anteriores".
  - Sin duplicar: el mecanismo "un archivo activo por dueño" pasó a adjuntos.py (subir_unico, dar_de_baja,
    para_bajar, activo, anteriores, columnas); polizas.py (adjunto de póliza) y documentacion.py (foto) lo usan.

10.6 Frontend del punto 10 (2026-11-04)
  - Opciones > Avisos (#op-avisos): RITMOS = un <fieldset class="ritmo" id="op-ritmo-<tipo>"> por tipo con aviso_<tipo>
    ("Aparece N días antes") y urgente_<tipo> ("En rojo cuando faltan M días o menos"); el PATCH manda los seis. La
    lista editable de vigencia se sacó (listaEditable queda solo para los destinatarios). smtp_password_error: recuadro
    #op-smtp-error (avisoPasswordSmtp) con el mensaje tal cual + chip rojo en la contraseña y en "Configuración".
    S.opciones = la última Opciones dibujada (la usa el `si` de ayuda.js). Vista previa con adelanto: recuadro #op-adelanto.
  - Alertas: cada una muestra "aparece N días antes · en rojo desde M" (aviso/urgente_desde); rojo = urgente (chip del
    grupo y borde de .alerta.nivel-urgente en rojo; la vencida, además, con el fondo marcado). Inicio no mostraba escalones.
  - Documentación: campo numero (required) en f-documento (alta y corrección) y f-doc-renovar; columnas Número y Foto
    en tablaDocumentos (fichas de vehículo/cliente y pestaña Documentación); "sin número" (chip ámbar) en los viejos.
    Foto opcional en los tres formularios (campoFotoDoc: input name="archivo"): guardarDocumento() guarda el documento
    y DESPUÉS sube la foto (multipart aparte); si la foto falla, el documento ya quedó y se avisa. Botón "Detalle" ->
    verDocumento(id): modal con datos, foto (form f-doc-foto: subir/reemplazar; "Quitar la foto" -> quitarFotoDocumento,
    que da de baja), anteriores tras "Ver ocultos", cadena de renovaciones con números e historial. S.documento = el
    documento del modal (para la ayuda). Sin foto a un documento de baja (no se muestra el formulario).
  - REUSO con el adjunto de póliza: verAdjunto(a, base, alt), verAdjuntoChico (celda de tabla) y adjuntosAnteriores(clave,
    lista, base), con base ADJ_POLIZA | FOTO_DOC; subirArchivo/urlArchivo/abrirArchivo/cargarImagenes como antes.
  - Ayuda: pasos de numero/archivo en f-documento y f-doc-renovar, PASOS['f-doc-foto'], los pares de Opciones, la
    contraseña ilegible, "Detalle" en Documentación. chequeo_ayuda.js suma dos escenarios del detalle (con y sin foto).
  - Verificado: chequeo 8.H con datos 0 huérfanos (50 escenarios, tour 27 pasos); prueba de punta a punta en Edge
    headless (guardar avisos, M > N rechazado, alta/corrección/renovación con número y foto, quitar y volver a subir,
    archivo inválido). Faltantes de la API: ninguno.

PÓLIZAS PERSONALES (2026-11-04, pedido del usuario: "los clientes también pueden tener pólizas personales")
  - Sin vehiculo_id ni flota_id: la póliza es del cliente (cliente_id obligatorio, no se deduce de un dueño). Lo que
    asegura va en "cobertura" (vida, hogar, AP...). Campo derivado `tipo` = vehiculo | flota | personal (polizas.tipo).
  - No entra en la regla de superposición (es de vehículos): un cliente puede tener varias personales a la vez, y no
    cuentan para "asegurado por" / "sin seguro". Vigencia, cuotas, renovación, alertas y cronograma funcionan igual.
  - "Qué cubre" en una frase tiene UNA sola fuente: polizas.que_cubre(p) (alertas, cronograma y mail la usan).
  - Pantalla: tercera opción "Personal" en el formulario y botón "Nueva póliza personal" en la ficha del cliente.
  - MIGRACIÓN: las bases 0.1.x tenían CHECK ((vehiculo_id IS NULL) <> (flota_id IS NULL)); db._permitir_polizas_personales
    reconstruye la tabla al arrancar (tabla nueva, copiar, borrar, renombrar; mismos ids). La base real ya se migró
    (respaldo: data/automotor_antes_de_polizas_personales_20261104.db).

BIENES DEL CLIENTE (2026-11-04, usuario): pólizas de CELULAR (marca, modelo), HOGAR y CONSORCIO (domicilio), con
número y vigencia como toda póliza. Son personales (sin vehículo ni flota) con polizas.bien = celular|hogar|consorcio
y columnas marca/modelo/domicilio (solo se guardan las del bien elegido). polizas.BIENES (backend) y BIENES (app.js)
dicen qué datos pide cada uno: mantener las dos iguales. tipo = vehiculo|flota|celular|hogar|consorcio|personal.
Columnas nuevas por _agregar_columnas (no hace falta reconstruir la tabla).

AVISOS DE CUOTA POR PÓLIZA (2026-12-10, usuario; reemplaza la opción global avisar_cuotas del 2026-11-04): columna
polizas.avisar_cuotas (0/1, apagada por defecto), la CAMPANITA de la tarjeta Cuotas de la ficha (POST
/api/polizas/{id}/avisar-cuotas {activo}; historial avisos_cuotas_on/off; no en una anulada). Prendida en una póliza:
sus cuotas aparecen en alertas (y su renglón en el mail) y en el cronograma; apagada, en ninguno. La renovación copia
la campanita de la anterior.
  MODO (2026-12-10, usuario): polizas.modo_aviso_cuotas 'todas' (cada cuota, con pagos: el sistema de cuotas de
  siempre) | 'ultima' = en pantalla "solo la refacturación": SOLO UN AVISO, SIN PAGOS.
  REFACTURACIÓN (definición del usuario): cada cuántos meses se vuelve a facturar y se le pasa al cliente la cuponera
  del período siguiente; NO es la separación entre cuotas ni depende de la cantidad de cuotas (un trimestral se puede
  pagar en 1 o en 3 cuotas). Opciones en pantalla: Mensual (automática), Trimestral, Cuatrimestral, Semestral, Anual
  (ninguna y bimestral quedan en la base por compatibilidad y solo se ven si ya estaban). polizas.fechas_refacturacion(p):
  el aviso cae en el ÚLTIMO MES de cada período contado desde la cuota 1 (o el inicio de vigencia): trimestral con cuota
  1 el 01/12/26 -> 01/02/27, 01/05/27, 01/08/27; un período que empezaría al terminar la póliza no se avisa (es
  renovación). Mensual y ninguna: sin avisos. La póliza trae refacturaciones y proxima_refacturacion (>= hoy).
  alertas.alerta_refacturacion: N días antes de la próxima, "Hay que refacturar (trimestral): pasarle la cuponera…",
  solo_aviso=true (sin "Cargar pago"); el cronograma marca cada fecha. polizas.avisa_cada_cuota / avisa_refacturacion
  deciden qué modo corre.
  CUOTAS POR REFACTURACIÓN (usuario, 2026-12-10): cantidad_cuotas = en cuántas cuotas se paga CADA refacturación
  (trimestral en 3 = una por mes; en 1 = todo junto cada 3 meses). polizas.plan_cuotas(p) -> espaciado (período /
  cantidad), total_cuotas (toda la vigencia, desde la cuota 1) y cuotas_por_periodo; texto_cuota: "cuota 2 de 3
  (período 1 de 4)". La sugerencia del próximo vencimiento sale del calendario (cuota 1 + espaciado × n, no
  encadenada). Lo que no encaja (cantidad que no divide al período, "ninguna"; p. ej. el Excel: "mensual en 3 cuotas")
  sigue el criterio viejo: cantidad = total, separadas por la refacturación (cuotas_por_periodo = null). Se elige con el
  selector que aparece junto a la campanita prendida (mismo POST, {modo}; historial avisos_cuotas_modo). La
  renovación copia el modo. Ya no está en Opciones > Avisos (sí sigue el ritmo aviso_cuota/urgente_cuota, que vale
para las pólizas con la campanita prendida). opciones.migrar: una base con la opción global PRENDIDA prende la
campanita de todas las no anuladas; la clave vieja se borra. Los pagos se cargan desde la ficha como siempre.

COBERTURA POR VEHÍCULO EN LA FLOTA (2026-12-10, usuario): cada vehículo de una flota puede tener su propia cobertura
(riesgo total, terceros completo…): columna flota_vehiculos.cobertura (de la pertenencia; '' = la de la póliza de la
flota). Se carga al vincular o dar de alta en la flota, y se cambia con el botón "Cobertura" de cada renglón de la ficha
de la flota (PUT /api/flotas/{id}/vehiculos/{vid}/cobertura; historial de la flota "cobertura_vehiculo"). _SQL_COBERTURAS
trae la cobertura efectiva (la propia o la de la póliza): la muestran "asegurado por" (vehículo y listas) y "Vehículos
cubiertos" de la póliza. Como es de la pertenencia, sigue valiendo al renovar la póliza de la flota.

NOTAS EN CADA FICHA (2026-12-10, usuario): cliente, vehículo, flota, póliza y compañía tienen un recuadro "Notas"
propio (tarjetaNotas en app.js, con botón Editar) debajo de Datos; el documento, un bloque Notas en su detalle. Las
notas respetan los renglones (clase .notas, white-space: pre-line) y las tablas de clientes, vehículos, pólizas y
compañías suman una columna Notas solo si alguno de la lista tiene. Los vehículos tienen notas desde entonces
(columna vehiculos.notas por _agregar_columnas, en el editor del vehículo).

PERSONAS ASEGURADAS (2026-11-04, usuario): una póliza PERSONAL (tipo personal, sin bien) lleva un cuadro con la lista
de personas que asegura y un renglón de carga abajo. Tabla poliza_asegurados: cliente_id (el titular u otro cliente)
XOR nombre (tercero) + documento opcional (7-8 dígitos); únicos por póliza (cliente y DNI). Un tercero con el DNI de un
cliente cargado se guarda como ese cliente. Agregar/quitar: historial de la póliza (asegurado_alta/asegurado_baja).
Renovar copia la lista; eliminar la póliza la borra; un cliente que asegura alguna póliza no se elimina.
  En una personal el cliente de la póliza es el TITULAR (la contrata) y puede NO estar asegurado (usuario): la pantalla
  lo llama "Titular" y solo está cubierto si figura en la lista ("Agregar también al titular" es un atajo opcional).
  Palabra: "titular", no "tomador" (preferencia del usuario).

ACTUALIZADOR Y CERTIFICADOS (2026-11-04): en otra PC "unable to get local issuer certificate" al buscar actualización.
  Causa: Windows no trae todas las raíces instaladas (las baja cuando su navegador las pide) y Python no dispara esa
  descarga; también pasa con antivirus/proxy que inspeccionan HTTPS. Arreglo: actualizador._contexto_ssl() = raíces de
  Windows + certifi (en requirements.txt; PyInstaller lo empaqueta con su hook). Si igual falla, SIN_CERTIFICADO
  explica qué hacer. Una PC con 0.1.3 o anterior NO se puede autoactualizar a este arreglo si tiene el problema:
  abrir https://github.com en Edge en esa PC (Windows baja la raíz) y reintentar, o bajar el .zip a mano.

IMPORTAR DESDE OTRA INSTALACIÓN (v0.1.4, pedido del usuario: "un importador que pueda traer datos desde las versiones
  viejas"): app/importar_version.py + tarjeta "Traer datos de otra instalación" en Opciones (solo admin). REEMPLAZA (no
  fusiona; fusionar quedó sin hacer, discutir antes): valida la otra base (tablas propias + integrity_check, no la misma),
  respalda lo de acá en data/respaldo_antes_de_importar_<fecha_hora>/ (base por backup API, adjuntos, clave), copia la
  otra con la backup API de SQLite (origen abierto mode=ro), reemplaza adjuntos y clave (salvo que el .db elegido esté en
  esta misma carpeta data) y corre db.inicializar() para migrarla. Queda en historial entidad "sistema", accion
  "importacion_version". La ruta es de la PC SERVIDOR. Tests: tests/test_importar_version.py.

CATEGORÍA DEL VEHÍCULO (2026-12-17, usuario; local, sin publicar todavía): vehiculos.categoria según la Ley de Tránsito
  24.449 (decreto 779/95): L1-L5 motos, M1-M3 pasajeros, N1-N3 carga, O1-O4 remolques/acoplados; '' = sin cargar. La G de
  todoterreno va pegada al final (M1G, N1G) y solo vale para M y N: vehiculos.normalizar_categoria(cat, todoterreno)
  valida (acepta 'N1G' ya armado). En pantalla: combobox "Categoría (Ley de Tránsito)" + casilla "Todoterreno" que se
  deshabilita fuera de M/N; el formulario manda la categoría ya armada. La lista CATEGORIAS está en vehiculos.py y en
  app.js (mantenerlas iguales). Columna Categoría en la tabla de vehículos y en la ficha. vehiculos.es_remolque(cat)
  (categoría O) queda lista para el paso siguiente: vincular remolques a un vehículo tractor.
CACHÉ DE LA PANTALLA (2026-12-17): el celular seguía mostrando el app.js viejo después de reiniciar. main.pantalla() sirve
  index.html agregando ?v=<mtime> a cada .js/.css de /static, y un middleware pone Cache-Control: no-cache en "/" y
  /static (revalida con ETag: 304 si no cambió). Test: test_api.test_pantalla_no_queda_vieja_en_el_navegador.
  CATEGORÍA OBLIGATORIA, TIPO ESCONDIDO (2026-12-17, usuario): el "tipo" de texto libre quedó de más. La pantalla ya no
  lo muestra (va como input hidden en el editor para no borrarlo: _campos manda None a lo que no viene) y la categoría
  es obligatoria: vehiculos._datos(exigir_categoria=True) en alta y edición; el importador del Excel pasa
  exigir_categoria=False (no la conoce). Un vehículo viejo sin categoría muestra "Falta" (lista y ficha, con "antes:
  <tipo>") y al editarlo se pide elegirla.
REMOLQUE SIN DOMINIO PROPIO (2026-12-18, usuario; local, sin publicar): en el formulario la categoría va primero y
  después el dominio. Con categoría O aparece la casilla "Dominio propio": marcada, dominio normal; desmarcada (default
  en un alta), el dominio es un combo con los vehículos cargados (activos, no remolques) y al elegir uno se copia SOLO el
  dueño (editable; usuario 2026-12-18: marca, modelo y año del remolque son otros). vehiculos.vinculado_a = ese vehículo y el dominio se guarda "101-<dominio>"
  CON guion (se ve igual en todos lados); las búsquedas de vehículos, clientes y pólizas comparan con
  REPLACE(dominio,'-',''). Reglas (vehiculos._dominio_remolque, test_remolque_sin_dominio_propio...): solo categoría O,
  no a sí mismo ni a otro remolque, vehículo activo; varios por vehículo: siempre 101-, y del segundo en adelante (1), (2)... atrás (usuario 2026-12-18); corregir el
  dominio del que lo lleva corrige el 101- de sus remolques; uno con remolques no pasa a categoría O ni se elimina.
  Ficha: "Va con" en el remolque y "Remolques" en el que lo lleva. DECIDIDO (usuario, 2026-12-18): los remolques CON
  dominio propio NO se vinculan por ahora; y las ventas no se van a manejar en este sistema, así que no se define qué
  pasa con el remolque al vender el vehículo que lo lleva.
GUÍA DE NOVEDADES (v0.1.9, usuario): después de actualizar, cada usuario ve UNA vez un recorrido con lo nuevo. app.js
  NOVEDADES = { '<versión>': () => [pasos de ayuda.js con ir/el/titulo/texto] }; mostrarNovedades() corre al entrar
  (antes de preguntarActualizacion, que ese día no se pregunta) si /api/auth/yo trae novedades_vistas != version, y lo
  marca con POST /api/novedades/vistas (config "novedades_vistas_<legajo>": vale para todas las PCs y el celular).
  Opciones > Versión tiene "Ver las novedades de esta versión". AL PUBLICAR UNA VERSIÓN CON CAMBIOS VISIBLES, agregar
  su entrada en NOVEDADES (sin entrada no se muestra nada).
