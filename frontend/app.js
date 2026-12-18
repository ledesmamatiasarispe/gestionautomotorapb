'use strict';
// Pantalla única: cada vista pide sus datos a la API y se dibuja en #vista. Sin lógica de negocio acá:
// lo que se valida, lo valida el servidor y su mensaje se muestra tal cual.
// Por ahora solo la base (sesión, navegación, usuarios, opciones): las pantallas del dominio se suman como VISTAS.<nombre>.

const MESES_LARGOS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
const S = { token: null, usuario: null };

// ── utilidades ──
const $ = (sel, raiz = document) => raiz.querySelector(sel);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const hoyISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const fecha = iso => iso ? iso.slice(0, 10).split('-').reverse().join('/') : '';
const miles = n => n == null ? '—' : Number(n).toLocaleString('es-AR');
const leerToken = () => { try { return localStorage.getItem('auto_token'); } catch { return null; } };
const guardarToken = t => { try { t ? localStorage.setItem('auto_token', t) : localStorage.removeItem('auto_token'); } catch { /* sin almacenamiento */ } };

/** fetch, pero si el pedido ni siquiera llega al servidor (app cerrada en la PC servidor, red caída, firewall),
 *  el navegador solo dice "Failed to fetch": se cambia por un mensaje que dice qué revisar. */
async function conectar(ruta, opts) {
  try { return await fetch(ruta, opts); }
  catch { throw new Error('No se pudo conectar con el servidor: revisá que la app esté abierta en la PC servidor y que esta PC esté en la red.'); }
}

async function api(ruta, { metodo = 'GET', datos } = {}) {
  const opts = { method: metodo, headers: {} };
  if (S.token) opts.headers.Authorization = 'Bearer ' + S.token;
  if (datos !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(datos); }
  const r = await conectar(ruta, opts);
  if (r.status === 401 && !ruta.endsWith('/login')) { salir(); throw new Error('La sesión venció: iniciar sesión de nuevo.'); }
  const cuerpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof cuerpo.detail === 'string' ? cuerpo.detail : 'No se pudo completar la operación.');
  return cuerpo;
}

let _avisoTimer;
function avisar(texto, mal = false) {
  const a = $('#aviso');
  a.textContent = texto; a.classList.toggle('mal', mal); a.classList.remove('oculto');
  clearTimeout(_avisoTimer); _avisoTimer = setTimeout(() => a.classList.add('oculto'), mal ? 6000 : 3000);
}

function abrirModal(html) { $('#modal-cuerpo').innerHTML = html; $('#modal').showModal(); }
function cerrarModal() { $('#modal').close(); }

/** Lee un formulario a un objeto: los checkbox dan true/false, el resto texto crudo (lo valida el servidor). */
function leerForm(form) {
  const d = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    d[el.name] = el.type === 'checkbox' ? el.checked : el.value;
  }
  return d;
}

/** Envía un formulario: muestra el error del servidor en el propio formulario y no lo cierra. */
async function enviar(form, accion) {
  const err = $('.error', form), boton = $('button[type=submit], button.primario', form);
  if (err) err.textContent = '';
  if (boton) boton.disabled = true;
  try { await accion(leerForm(form)); }
  catch (e) { if (err) err.textContent = e.message; else avisar(e.message, true); }
  finally { if (boton) boton.disabled = false; }
}

/** Las <option> de un <select> a partir de pares [valor, texto]; `vacio` es la primera opción sin valor (null: ninguna). */
const opcionesSelect = (lista, valor, vacio = '') =>
  (vacio !== null ? `<option value="">${esc(vacio)}</option>` : '') +
  lista.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(valor ?? '') ? 'selected' : ''}>${esc(t)}</option>`).join('');

// ── sesión ──
async function entrar() {
  try { S.usuario = await api('/api/auth/yo'); } catch { return mostrarLogin(); }
  $('#login').classList.add('oculto'); $('#app').classList.remove('oculto');
  $('#usuario-nombre').textContent = S.usuario.nombre;
  document.querySelectorAll('.solo-admin').forEach(el => el.classList.toggle('oculto', !S.usuario.es_admin));
  // con una contraseña provisoria no se puede hacer otra cosa hasta cambiarla (el servidor también lo exige)
  if (S.usuario.debe_cambiar) { $('#vista').innerHTML = ''; return modalPassword(true); }
  irA(location.hash.slice(1) || 'inicio');
  if (mostrarNovedades()) return;   // la guía de novedades primero; la pregunta de actualización, la próxima vez
  if (S.usuario.es_admin) preguntarActualizacion();
}

// ── guía de novedades: UNA vez por usuario después de actualizar (el servidor recuerda la última que vio) ──
// Para cada versión con cambios para mostrar, una lista de pasos del recorrido de ayuda.js ({ ir, el, titulo, texto }).
const NOVEDADES = {
  '0.1.9': () => [
    { titulo: 'Novedades de la versión 0.1.9', texto: 'En pocos pasos te mostramos lo que cambió en los <b>vehículos</b>. Lo podés volver a ver cuando quieras desde <b>Opciones</b>.' },
    { ir: 'vehiculos', el: () => [...document.querySelectorAll('#ve-tabla th')].find(t => t.textContent.trim() === 'Categoría'),
      titulo: 'Categoría del vehículo', texto: 'Cada vehículo tiene ahora su categoría de la Ley de Tránsito 24.449: <b>L</b> motos, <b>M</b> pasajeros, <b>N</b> carga y <b>O</b> remolques o acoplados. Los que ya estaban cargados dicen <b>Falta</b>: entrá y tocá Editar para elegirla. El viejo campo «Tipo» ya no se usa.' },
    { ir: 'vehiculos', el: () => [...document.querySelectorAll('#vista .encabezado button')].find(b => b.textContent.includes('Nuevo vehículo')),
      titulo: 'Cargar un vehículo', texto: 'La <b>categoría</b> va primero y es obligatoria. La casilla <b>Todoterreno</b> le agrega la G al final (M1G, N1G…) y solo se puede en M y N.' },
    { titulo: 'Remolques sin patente', texto: 'Con una categoría de remolque (O) aparece <b>Dominio propio</b>. Si el remolque tiene patente, marcala y escribila. Si no, elegí de la lista el vehículo que lo lleva: queda vinculado y su dominio es el de ese vehículo con <b>101-</b> adelante (101-AB123CD). Si lleva más de uno: 101-AB123CD (1), (2)… Se copia el dueño; marca, modelo y año se cargan aparte.' },
    { titulo: 'Remolques en la ficha', texto: 'En la ficha del remolque aparece <b>Va con</b> (el vehículo que lo lleva) y en la del vehículo, <b>Remolques</b>. Si corregís la patente del vehículo, la de sus remolques se corrige sola.' },
  ],
};

/** Abre la guía de la versión instalada si este usuario todavía no la vio (o siempre, con `forzar`). */
function mostrarNovedades(forzar = false) {
  const v = S.usuario?.version, pasos = NOVEDADES[v];
  if (!pasos || !window.Ayuda || (!forzar && S.usuario.novedades_vistas === v)) return false;
  S.usuario.novedades_vistas = v;
  api('/api/novedades/vistas', { metodo: 'POST' }).catch(() => {});   // se marca al abrirla: si se cierra, no vuelve
  setTimeout(() => Ayuda.iniciar(pasos(), { completo: true }), 700);
  return true;
}

/** Al entrar un administrador: si hay una versión nueva (y no se pospuso), se pregunta si se instala. */
async function preguntarActualizacion() {
  let a;
  try { a = await api('/api/actualizacion'); } catch { return; }   // sin respuesta, se pregunta la próxima vez
  if (!a.preguntar) return;
  abrirModal(`<h2>Hay una versión nueva</h2>
    <p>Está disponible la versión <b>${esc(a.nueva)}</b> (la instalada es la ${esc(a.version)}). ¿Querés actualizar ahora?</p>
    ${a.notas ? `<div class="notas-version">${esc(a.notas)}</div>` : ''}
    <p class="sutil">La app se cierra y vuelve a abrir sola en menos de un minuto: avisá a quien la esté usando. Los datos no se tocan.</p>
    <p class="error"></p>
    <div class="botones"><button class="primario" id="act-si" ${a.instalable ? '' : 'disabled'}>Actualizar ahora</button>
      <button id="act-no">Ahora no (preguntar en una semana)</button></div>
    ${a.instalable ? '' : '<p class="sutil">Este release no trae el instalable: hay que actualizar a mano.</p>'}`);
  $('#act-no').addEventListener('click', async () => {
    try { const r = await api('/api/actualizacion/posponer', { metodo: 'POST' }); cerrarModal(); avisar(`No se vuelve a preguntar hasta el ${fecha(r.pospuesta_hasta)}. Se puede actualizar antes desde Opciones.`); }
    catch (e) { $('#modal .error').textContent = e.message; }
  });
  $('#act-si').addEventListener('click', () => instalarActualizacion());
}

/** Instala y espera a que la app vuelva con la versión nueva; entonces recarga la página. */
async function instalarActualizacion() {
  const antes = (await api('/api/version').catch(() => ({}))).version;
  abrirModal(`<h2>Actualizando…</h2><p>Bajando la versión nueva. Después la app se cierra y vuelve a abrir sola: esta página se recarga cuando esté lista.</p>
    <p class="error"></p>`);
  try { await api('/api/actualizacion/instalar', { metodo: 'POST' }); }
  catch (e) { $('#modal .error').textContent = e.message; $('#modal-cuerpo').insertAdjacentHTML('beforeend', '<div class="botones"><button onclick="cerrarModal()">Cerrar</button></div>'); return; }
  const inicio = Date.now();
  const esperar = async () => {
    try {
      const r = await fetch('/api/version');
      if (r.ok && (await r.json()).version !== antes) return location.reload();
    } catch { /* todavía reiniciando */ }
    if (Date.now() - inicio > 5 * 60 * 1000) {
      $('#modal .error').textContent = 'La app tarda en volver. Si no abre, iniciala de nuevo: el detalle queda en data\\actualizacion.log.';
      return;
    }
    setTimeout(esperar, 2000);
  };
  setTimeout(esperar, 3000);
}

// ── OPCIONES ── (se entra desde la barra, al lado de "Cambiar contraseña"; acá se irán sumando más opciones).
// Es una función declarada (se registra en VISTAS más abajo, donde se crea): un "VISTAS.x =" acá cortaría la carga.
async function vistaOpciones() {
  const admin = S.usuario.es_admin;
  // la configuración (avisos, mail, tipos de documentación) solo la lee y la cambia un administrador
  const [a, conf] = await Promise.all([api('/api/actualizacion'), admin ? datosOpciones() : null]);
  let estado;
  if (!a.repo) estado = '<p class="sutil">Todavía no hay un repositorio de actualizaciones configurado.</p>';
  else if (a.error) estado = `<p class="error">${esc(a.error)}</p>`;
  else if (a.disponible) estado = `<p>Hay una versión nueva: <b>${esc(a.nueva)}</b>${a.url_release ? ` · <a href="${esc(a.url_release)}" target="_blank" rel="noopener">ver en GitHub</a>` : ''}</p>
    ${a.notas ? `<div class="notas-version">${esc(a.notas)}</div>` : ''}
    ${a.pospuesta_hasta ? `<p class="sutil">Se pospuso: al entrar no se vuelve a preguntar hasta el ${fecha(a.pospuesta_hasta)}.</p>` : ''}
    ${admin ? (a.compilada ? (a.instalable ? '<button class="primario" onclick="instalarActualizacion()">Actualizar ahora</button>'
      : '<p class="sutil">Este release no trae el instalable (.zip y .sha256): hay que actualizar a mano.</p>')
      : '<p class="sutil">Esta es la versión de desarrollo: se actualiza con git, no desde acá.</p>') : '<p class="sutil">La instala un administrador.</p>'}`;
  else estado = `<p>Estás usando la última versión.</p>`;
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Opciones</h2></div>
    <div class="tarjeta" id="op-version"><h3>Versión y actualizaciones</h3>
      <p>Versión instalada: <b>${esc(a.version)}</b>${a.compilada ? '' : ' <span class="chip">desarrollo</span>'}</p>
      ${estado}
      ${a.repo ? `<p class="sutil">Se busca en GitHub (${esc(a.repo)}) cada vez que arranca la app${a.buscado_en ? ' · última búsqueda: ' + esc(a.buscado_en) : ''}.</p>` : ''}
      ${admin && a.repo ? '<button onclick="buscarActualizacion(this)">Buscar ahora</button>' : ''}
      ${NOVEDADES[a.version] ? '<button onclick="mostrarNovedades(true)">Ver las novedades de esta versión</button>' : ''}</div>
    ${admin ? seccionesOpciones(conf) + tarjetaImportarVersion() : `<div class="tarjeta"><h3>Configuración</h3><p class="sutil">Los avisos de vencimiento, el resumen semanal por mail
      y los tipos de documentación los configura un administrador.</p></div>`}`;
  if (admin) conectarOpciones(conf);
}

/** Traer los datos de otra instalación (una versión vieja en otra carpeta, o la carpeta data de otra PC). Primero
 *  "Revisar" muestra qué se trae y qué hay acá; "Importar" REEMPLAZA lo de acá (antes lo respalda). Solo administrador. */
const tarjetaImportarVersion = () => `<div class="tarjeta" id="op-importar"><h3>Traer datos de otra instalación</h3>
  <p class="sutil">Para pasar a esta versión los datos de una instalación anterior: la carpeta donde estaba la versión vieja,
    o la carpeta <b>data</b> copiada de otra PC. Es una ruta de <b>esta PC servidor</b>, por ejemplo <code>C:\\GestionAutomotorAPB-viejo</code>.</p>
  <form id="f-importar" onsubmit="event.preventDefault(); revisarImportacion()"><div class="campos">
    <label class="ancho">Carpeta de la otra instalación <input name="ruta" required placeholder="C:\\...\\GestionAutomotorAPB" autocomplete="off"></label></div>
    <p class="error"></p><div class="botones"><button type="submit">Revisar</button></div></form>
  <div id="op-importar-resultado"></div></div>`;

async function revisarImportacion() {
  const f = $('#f-importar'), ruta = f.elements.ruta.value, caja = $('#op-importar-resultado');
  $('.error', f).textContent = ''; caja.innerHTML = '';
  try {
    const r = await api('/api/importar-version/revisar', { metodo: 'POST', datos: { ruta } });
    const filas = Object.keys(r.importar).map(k => `<tr><td>${esc(k)}</td><td><b>${miles(r.importar[k])}</b></td><td>${miles(r.actual[k])}</td></tr>`).join('');
    caja.innerHTML = `<p>Base encontrada: <code>${esc(r.ruta_base)}</code></p>
      <div class="tabla-wrap"><table><thead><tr><th></th><th>Se trae</th><th>Hay acá ahora</th></tr></thead><tbody>${filas}
        <tr><td>archivos adjuntos</td><td><b>${miles(r.adjuntos)}</b></td><td></td></tr></tbody></table></div>
      ${r.clave ? '' : '<p class="sutil">No trae la clave de secretos: la contraseña del mail habrá que escribirla de nuevo en Opciones.</p>'}
      <div class="recuadro aviso-rojo"><b>Importar reemplaza todo lo de acá</b> (no lo suma). Lo de acá queda respaldado en la carpeta data.
        Después se entra con los <b>usuarios y contraseñas de la base importada</b>.</div>
      <div class="botones"><button class="primario peligro" onclick="importarVersion(${esc(JSON.stringify(ruta))})">Importar y reemplazar</button></div>`;
  } catch (e) { $('.error', f).textContent = e.message; }
}

async function importarVersion(ruta) {
  if (!confirm('¿Reemplazar todos los datos de acá por los de la otra instalación? Lo de acá queda respaldado.')) return;
  try {
    const r = await api('/api/importar-version', { metodo: 'POST', datos: { ruta } });
    alert(`Datos importados. Lo que había antes quedó respaldado en:\n${r.respaldo}\n\nAhora entrá con un usuario de la base importada.`);
    salir();
  } catch (e) { avisar(e.message, true); }
}

async function buscarActualizacion(boton) {
  boton.disabled = true; boton.textContent = 'Buscando…';
  try { await api('/api/actualizacion/buscar', { metodo: 'POST' }); irA('opciones'); }
  catch (e) { avisar(e.message, true); boton.disabled = false; boton.textContent = 'Buscar ahora'; }
}

/** Cambiar la propia contraseña. obligatorio: la provisoria que puso un administrador, sin opción de cancelar. */
function modalPassword(obligatorio = false) {
  abrirModal(`
    <h2>${obligatorio ? 'Elegí tu contraseña' : 'Cambiar contraseña'}</h2>
    ${obligatorio ? '<p>Estás entrando con una contraseña provisoria. Antes de seguir, elegí una propia.</p>' : ''}
    <form id="f-password"><div class="campos">
      <label class="ancho">Contraseña ${obligatorio ? 'provisoria' : 'actual'} <input type="password" name="actual" autocomplete="current-password" required></label>
      <label>Nueva (mínimo 6) <input type="password" name="nueva" autocomplete="new-password" required></label>
      <label>Repetir la nueva <input type="password" name="repetida" autocomplete="new-password" required></label>
    </div><p class="error"></p>
    <div class="botones"><button class="primario" type="submit">Guardar</button>
      ${obligatorio ? '<button type="button" onclick="cerrarModal(); salir()">Salir</button>' : '<button type="button" onclick="cerrarModal()">Cancelar</button>'}</div></form>`);
  $('#modal').dataset.obligatorio = obligatorio ? '1' : '';
  const f = $('#f-password');
  f.addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(f, async d => {
      if (d.nueva !== d.repetida) throw new Error('Las dos contraseñas nuevas no coinciden.');
      await api('/api/auth/password', { metodo: 'POST', datos: d });
      $('#modal').dataset.obligatorio = ''; cerrarModal(); avisar('Contraseña cambiada.');
      if (obligatorio) entrar();
    });
  });
}
// Esc no cierra el cambio obligatorio
$('#modal').addEventListener('cancel', ev => { if ($('#modal').dataset.obligatorio) ev.preventDefault(); });
$('#mi-password').addEventListener('click', () => modalPassword(false));
$('#mis-opciones').addEventListener('click', () => irA('opciones'));

function mostrarLogin() { $('#app').classList.add('oculto'); $('#login').classList.remove('oculto'); $('input[name=legajo]').focus(); }

function salir() {
  if (S.token) fetch('/api/auth/logout', { method: 'POST', headers: { Authorization: 'Bearer ' + S.token } }).catch(() => {});
  S.token = null; S.usuario = null; guardarToken(null); mostrarLogin();
}

$('#form-login').addEventListener('submit', async ev => {
  ev.preventDefault();
  $('#login-error').textContent = '';
  try {
    const r = await api('/api/auth/login', { metodo: 'POST', datos: leerForm(ev.target) });
    S.token = r.token; guardarToken(r.token); ev.target.reset(); entrar();
  } catch (e) { $('#login-error').textContent = e.message; }
});
$('#salir').addEventListener('click', salir);

// ── navegación ──
const VISTAS = {};
VISTAS.opciones = vistaOpciones;
function irA(nombre) {
  const [vista, param] = nombre.split('/');
  if (!VISTAS[vista]) return irA('inicio');
  if (location.hash.slice(1) !== nombre) history.replaceState(null, '', '#' + nombre);
  marcarMenu(vista);
  $('#vista').innerHTML = '<p class="sutil">Cargando…</p>';
  VISTAS[vista](param).catch(e => { $('#vista').innerHTML = `<p class="error">${esc(e.message)}</p>`; });
  actualizarContadorAlertas();
}
/** La pantalla que se está viendo (con su parámetro), para volver a ella después de un modal. */
const aqui = () => location.hash.slice(1) || 'inicio';
/** Vuelve a dibujar la pantalla actual sin el "Cargando…" y sin perder el scroll (tras guardar un modal o una acción). */
async function refrescar(ruta = aqui()) {
  if (ruta !== aqui()) return irA(ruta);
  const [vista, param] = ruta.split('/'), y = window.scrollY;
  try { await VISTAS[vista](param); window.scrollTo(0, y); } catch (e) { avisar(e.message, true); }
  actualizarContadorAlertas();
}
/** El número rojo de la pestaña Alertas: vencidas + urgentes (lo calcula el servidor; acá solo se cuentan). */
let _contadorTimer;
function actualizarContadorAlertas() {
  clearTimeout(_contadorTimer);
  _contadorTimer = setTimeout(async () => {
    let al;
    try { al = await api('/api/alertas'); } catch { return; }
    const n = al.filter(a => a.nivel !== 'proxima').length, b = $('#menu-alertas');
    if (!b) return;
    b.textContent = n; b.classList.toggle('oculto', !n);
    b.title = `${n} alerta${n === 1 ? '' : 's'} vencida${n === 1 ? '' : 's'} o urgente${n === 1 ? '' : 's'}`;
  }, 300);
}
// Los enlaces tienen href (así se llega con Tab y se abren en otra pestaña con el botón del medio), pero el clic normal
// navega con irA para no pasar dos veces por el hashchange.
$('#menu').addEventListener('click', ev => {
  const a = ev.target.closest('[data-vista]');
  if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button) return;
  ev.preventDefault(); menuMas(false); irA(a.dataset.vista);
});

/** La pestaña activa; si la pantalla está dentro de "Más", se marca también el botón "Más". */
function marcarMenu(vista) {
  document.querySelectorAll('#menu a').forEach(a => {
    const si = a.dataset.vista === vista;
    a.classList.toggle('activo', si);
    if (si) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  $('#menu-mas-boton').classList.toggle('activo', !!$(`#menu-mas-lista [data-vista="${vista}"]`));
}

// ── el desplegable "Más" (Flotas, Compañías, Documentación, Usuarios): botón con aria-expanded y su lista de enlaces.
// Se abre con clic, Enter, Espacio o ↓; ↑ ↓ recorren la lista; Esc la cierra y vuelve al botón; clic afuera o elegir la cierran.
const menuMasLista = () => $('#menu-mas-lista');
const menuMasEnlaces = () => [...menuMasLista().querySelectorAll('a')].filter(a => !a.classList.contains('oculto'));
function menuMas(abrir, enfocar) {
  const lista = menuMasLista(), boton = $('#menu-mas-boton');
  if (abrir === undefined) abrir = lista.hidden;
  lista.hidden = !abrir;
  boton.setAttribute('aria-expanded', String(abrir));
  if (abrir) {   // si el botón quedó contra el borde derecho (pantalla angosta), la lista se abre hacia la izquierda
    lista.classList.remove('hacia-izquierda');
    if (lista.getBoundingClientRect().right > window.innerWidth - 8) lista.classList.add('hacia-izquierda');
  }
  if (abrir && enfocar) (enfocar === 'ultimo' ? menuMasEnlaces().at(-1) : menuMasEnlaces()[0])?.focus();
}
$('#menu-mas-boton').addEventListener('click', () => menuMas());
$('#menu-mas-boton').addEventListener('keydown', ev => {
  if (ev.key === 'ArrowDown') { ev.preventDefault(); menuMas(true, 'primero'); }
  else if (ev.key === 'ArrowUp') { ev.preventDefault(); menuMas(true, 'ultimo'); }
});
$('#menu-mas').addEventListener('keydown', ev => {
  if (menuMasLista().hidden) return;
  if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); menuMas(false); $('#menu-mas-boton').focus(); return; }
  if (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp' || ev.target.id === 'menu-mas-boton') return;
  ev.preventDefault();
  const xs = menuMasEnlaces(), i = xs.indexOf(document.activeElement);
  xs[(i + (ev.key === 'ArrowDown' ? 1 : -1) + xs.length) % xs.length]?.focus();
});
// clic afuera, o el foco que se va con Tab, la cierran
document.addEventListener('click', ev => { if (!ev.target.closest('#menu-mas')) menuMas(false); });
$('#menu-mas').addEventListener('focusout', ev => { if (!$('#menu-mas').contains(ev.relatedTarget) && ev.relatedTarget) menuMas(false); });
window.addEventListener('hashchange', () => S.usuario && irA(location.hash.slice(1)));
const soloAdmin = html => S.usuario?.es_admin ? html : '';

// Lo dado de baja (filas tr.baja) no se muestra salvo que se marque "Ver ocultos" en esa tabla.
// La elección se recuerda por tabla mientras se navega.
S.verOcultos = {};
function casillaOcultos(clave, cantidad) {
  return `<label class="check ver-ocultos"><input type="checkbox" data-ocultos="${clave}" ${S.verOcultos[clave] ? 'checked' : ''}>
    Ver ocultos (${cantidad})</label>`;
}
const tablaOcultos = clave => `data-ocultos-tabla="${clave}" class="${S.verOcultos[clave] ? 'mostrar-ocultos' : ''}"`;
document.addEventListener('change', ev => {
  const clave = ev.target.dataset?.ocultos;
  if (!clave) return;
  S.verOcultos[clave] = ev.target.checked;
  document.querySelectorAll(`[data-ocultos-tabla="${clave}"]`).forEach(t => t.classList.toggle('mostrar-ocultos', ev.target.checked));
});

// ── INICIO ── (las alertas vencidas/urgentes arriba, después los contadores; el detalle está en ALERTAS y CRONOGRAMA)
VISTAS.inicio = async () => {
  const hoy = new Date(hoyISO() + 'T00:00');
  const [clientes, vehiculos, vigentes, porVencer, sinSeguro, alertas] = await Promise.all([
    api('/api/clientes'), api('/api/vehiculos'), api('/api/polizas?estado=vigente'),
    api('/api/polizas?estado=por_vencer'), api('/api/vehiculos?sin_seguro=true'), api('/api/alertas')]);
  const atencion = alertas.filter(a => a.nivel !== 'proxima'), N = 8;
  const contador = (titulo, n, al, clase = '', nota = '') => `<div class="tarjeta contador ${clase}" onclick="${al}" title="Ver el detalle">
    <div class="sutil">${titulo}</div><div class="numero-grande">${miles(n)}</div>${nota ? `<div class="sutil chico">${nota}</div>` : ''}</div>`;
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Hoy, ${hoy.getDate()} de ${MESES_LARGOS[hoy.getMonth()]}</h2></div>
    ${alertas.length ? `<div class="tarjeta" id="inicio-alertas">${titulo(atencion.length ? `Para atender ya: ${atencion.length} alerta${atencion.length === 1 ? '' : 's'} vencida${atencion.length === 1 ? '' : 's'} o urgente${atencion.length === 1 ? '' : 's'}` : 'Sin alertas vencidas ni urgentes',
        `<button class="chico" onclick="irA('alertas')">Ver todas las alertas (${alertas.length})</button>`)}
      ${atencion.length ? listaAlertas(atencion.slice(0, N)) : `<p class="sutil">Hay ${alertas.length} próxima${alertas.length === 1 ? '' : 's'}: se ven en <a onclick="irA('alertas')">Alertas</a>.</p>`}
      ${atencion.length > N ? `<p class="sutil chico">… y ${atencion.length - N} más en <a onclick="irA('alertas')">Alertas</a>.</p>` : ''}</div>` : ''}
    <div class="contadores" id="inicio-contadores">
      ${contador('Clientes', clientes.length, "irA('clientes')")}
      ${contador('Vehículos', vehiculos.length, "irA('vehiculos')")}
      ${contador('Pólizas vigentes', vigentes.length, "irPolizas('vigente')", 'verde', 'sin contar las por vencer')}
      ${contador('Pólizas por vencer', porVencer.length, "irPolizas('por_vencer')", porVencer.length ? 'ambar' : '')}
      ${contador('Vehículos sin seguro vigente', sinSeguro.length, 'irSinSeguro()', sinSeguro.length ? 'rojo' : '')}
    </div>
    ${porVencer.length ? `<div class="tarjeta tabla-wrap" id="inicio-por-vencer"><h3>Pólizas por vencer</h3>${tablaPolizas(porVencer, null)}</div>` : ''}
    ${sinSeguro.length ? `<div class="tarjeta tabla-wrap" id="inicio-sin-seguro"><h3>Vehículos sin seguro vigente</h3>${tablaVehiculos(sinSeguro, null)}</div>` : ''}
    ${!clientes.length ? `<div class="tarjeta" id="inicio-bienvenida"><h3>Bienvenido, ${esc(S.usuario.nombre)}</h3>
      <p class="sutil">Todavía no hay datos cargados. Empezá por <a onclick="irA('clientes')">Clientes</a>: desde la ficha de cada uno se cargan sus vehículos y flotas, y después sus pólizas.</p>
      ${soloAdmin('<p>Como administrador, podés dar de alta a quienes van a usarla desde <a onclick="irA(\'usuarios\')">Usuarios</a>.</p>')}</div>` : ''}`;
};
function irPolizas(estado) { Object.assign(S.filtros.polizas, { estado, q: '', compania_id: '' }); irA('polizas'); }
function irSinSeguro() { Object.assign(S.filtros.vehiculos, { sin_seguro: true, q: '' }); irA('vehiculos'); }

// ── USUARIOS (solo administradores) ──
VISTAS.usuarios = async () => {
  if (!S.usuario.es_admin) return irA('inicio');
  const lista = await api('/api/usuarios');
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Usuarios</h2><div class="botones"><button class="primario" onclick="modalUsuario()">Nuevo usuario</button></div></div>
    <p class="sutil">Quiénes entran al sistema. Un <b>usuario</b> usa la app en el día a día; un <b>administrador</b> además la configura
      y maneja los usuarios. Siempre tiene que quedar al menos un administrador activo.</p>
    <div class="tarjeta tabla-wrap">${casillaOcultos('usuarios', lista.filter(u => !u.activo).length)}<table ${tablaOcultos('usuarios')}><thead><tr><th>Legajo</th><th>Nombre</th><th>Rol</th><th>Estado</th><th></th></tr></thead><tbody>
      ${lista.map(u => `<tr class="${u.activo ? '' : 'baja'}"><td><b>${u.legajo}</b></td><td>${esc(u.nombre)}${u.legajo === S.usuario.legajo ? ' <span class="sutil">(vos)</span>' : ''}</td>
        <td>${u.es_admin ? '<span class="chip azul">Administrador</span>' : '<span class="chip">Usuario</span>'}</td>
        <td>${u.activo ? (u.debe_cambiar ? '<span class="chip ambar">Contraseña provisoria</span>' : '<span class="chip verde">Activo</span>') : '<span class="chip rojo">De baja</span>'}</td>
        <td class="botones"><button class="chico" onclick="modalUsuario(${u.legajo})">Editar</button>
          ${u.legajo !== S.usuario.legajo ? `<button class="chico" onclick="modalRestablecer(${u.legajo})">Restablecer contraseña</button>
          <button class="chico ${u.activo ? 'peligro' : ''}" onclick="altaUsuario(${u.legajo}, ${!u.activo})">${u.activo ? 'Dar de baja' : 'Reactivar'}</button>` : ''}</td></tr>`).join('')}
    </tbody></table></div>`;
  S.usuarios = lista;
};

function modalUsuario(legajo) {
  const u = legajo ? S.usuarios.find(x => x.legajo === legajo) : null;
  abrirModal(`
    <h2>${u ? 'Editar ' + esc(u.nombre) : 'Nuevo usuario'}</h2>
    <form id="f-usuario"><div class="campos">
      <label>Legajo <input name="legajo" type="number" min="1" step="1" value="${u ? u.legajo : ''}" ${u ? 'disabled' : 'required'}></label>
      <label>Nombre <input name="nombre" value="${esc(u?.nombre || '')}" required></label>
      ${u ? '' : '<label class="ancho">Contraseña provisoria (mínimo 6; la cambia al entrar) <input name="password" type="text" autocomplete="off" required></label>'}
      <label class="check ancho"><input type="checkbox" name="es_admin" ${u?.es_admin ? 'checked' : ''}> Administrador (configura el sistema y maneja usuarios)</label>
    </div><p class="error"></p>
    <div class="botones"><button class="primario" type="submit">Guardar</button><button type="button" onclick="cerrarModal()">Cancelar</button></div></form>`);
  const f = $('#f-usuario');
  f.dataset.modo = u ? 'editar' : 'alta';
  f.addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(f, async d => {
      await api(u ? '/api/usuarios/' + legajo : '/api/usuarios', { metodo: u ? 'PUT' : 'POST', datos: d });
      cerrarModal(); avisar(u ? 'Usuario actualizado.' : 'Usuario creado: entra con su legajo y la contraseña provisoria.');
      if (u && legajo === S.usuario.legajo) return entrar();   // si se cambió a sí mismo, refresca nombre y rol
      irA('usuarios');
    });
  });
}

function modalRestablecer(legajo) {
  const u = S.usuarios.find(x => x.legajo === legajo);
  abrirModal(`
    <h2>Restablecer contraseña de ${esc(u.nombre)}</h2>
    <p>Para quien se olvidó la suya: le ponés una provisoria, se la pasás, y al entrar elige una propia. Se le cierran las sesiones abiertas.</p>
    <form id="f-restablecer"><div class="campos"><label class="ancho">Contraseña provisoria (mínimo 6) <input name="password" type="text" autocomplete="off" required></label></div>
    <p class="error"></p><div class="botones"><button class="primario" type="submit">Restablecer</button><button type="button" onclick="cerrarModal()">Cancelar</button></div></form>`);
  const f = $('#f-restablecer');
  f.addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(f, async d => { await api(`/api/usuarios/${legajo}/password`, { metodo: 'POST', datos: d }); cerrarModal(); avisar('Contraseña restablecida.'); irA('usuarios'); });
  });
}

async function altaUsuario(legajo, activo) {
  if (!activo && !confirm('¿Dar de baja este usuario? No va a poder entrar (se le cierra la sesión); lo que registró se conserva.')) return;
  try { await api(`/api/usuarios/${legajo}/${activo ? 'alta' : 'baja'}`, { metodo: 'POST' }); irA('usuarios'); }
  catch (e) { avisar(e.message, true); }
}

// ══════════════════ PANTALLAS DEL DOMINIO ══════════════════
// Clientes, vehículos, flotas, pólizas y compañías. Lo que se decide (reglas, estado de la póliza, "asegurado por",
// cuotas) lo calcula el servidor: acá solo se muestra y se manda lo que cargó el usuario.
// Cada pantalla es "lista" sin parámetro y "ficha" con el id: irA('clientes') / irA('clientes/7').

S.filtros = {
  clientes: { q: '' },
  vehiculos: { q: '', sin_seguro: false },
  polizas: { q: '', estado: '', compania_id: '', incluir_anuladas: false },
};

const ESTADOS_POLIZA = {
  vigente: ['Vigente', 'verde'], por_vencer: ['Por vencer', 'ambar'], a_iniciar: ['A iniciar', 'azul'],
  vencida: ['Vencida', 'rojo'], renovada: ['Renovada', ''], anulada: ['Anulada', 'rojo'],
};
// refacturación = cada cuántos meses se vuelve a facturar (pasarle la cuponera al cliente); la mensual es automática
const FRECUENCIAS = [['mensual', 'Mensual (automática)'], ['trimestral', 'Trimestral'], ['cuatrimestral', 'Cuatrimestral'],
  ['semestral', 'Semestral'], ['anual', 'Anual'], ['ninguna', 'Sin refacturación'], ['bimestral', 'Bimestral']];
const FRECUENCIAS_ELEGIBLES = ['mensual', 'trimestral', 'cuatrimestral', 'semestral', 'anual'];   // las otras, solo si ya estaban
const MESES_FRECUENCIA = { mensual: 1, bimestral: 2, trimestral: 3, cuatrimestral: 4, semestral: 6, anual: 12, ninguna: 0 };
const POSICIONES = [['frente', 'Frente'], ['lateral_izq', 'Lateral izquierdo'], ['lateral_der', 'Lateral derecho'], ['trasera', 'Trasera']];
// sugerencias (texto libre: son los valores que usaba el Excel)
const SUGERENCIAS = {
  uso: ['PARTICULAR', 'COMERCIAL'],
  cobertura: ['TERCEROS', 'RC', 'TERCEROS COMPLETO', 'TODO RIESGO', 'RIESGO TOTAL'],
  medio_pago: ['CUPONERA', 'CBU', 'TARJETA DE CREDITO VISA', 'TARJETA DE CREDITO MASTERCARD'],
};
// categoría de la Ley de Tránsito 24.449 (decreto 779/95); la misma lista que vehiculos.CATEGORIAS del servidor
const CATEGORIAS = [
  ['L1', 'Ciclomotor de 2 ruedas (hasta 50 cm³ y 50 km/h)'], ['L2', 'Ciclomotor de 3 ruedas (hasta 50 cm³ y 50 km/h)'],
  ['L3', 'Motocicleta (2 ruedas, más de 50 cm³ o 50 km/h)'], ['L4', 'Motocicleta con sidecar'], ['L5', 'Triciclo motorizado'],
  ['M1', 'Pasajeros, hasta 8 asientos más el conductor (auto)'], ['M2', 'Pasajeros, más de 8 asientos, hasta 5 t'],
  ['M3', 'Pasajeros, más de 8 asientos, más de 5 t'],
  ['N1', 'Carga, hasta 3,5 t'], ['N2', 'Carga, más de 3,5 t hasta 12 t'], ['N3', 'Carga, más de 12 t'],
  ['O1', 'Remolque o acoplado, hasta 0,75 t'], ['O2', 'Remolque o acoplado, más de 0,75 t hasta 3,5 t'],
  ['O3', 'Remolque o acoplado, más de 3,5 t hasta 10 t'], ['O4', 'Remolque o acoplado, más de 10 t'],
];
const admiteTodoterreno = cat => /^[MN]/.test(cat || '');   // la G solo va en M y N
/** 'N1G' -> 'N1G — Carga, hasta 3,5 t (todoterreno)'. */
function textoCategoria(cat) {
  if (!cat) return '';
  const base = cat.slice(0, 2), desc = (CATEGORIAS.find(([k]) => k === base) || [])[1];
  return `<b>${esc(cat)}</b>${desc ? ' — ' + esc(desc) : ''}${cat.endsWith('G') ? ' (todoterreno)' : ''}`;
}

const ACCIONES = {
  alta: 'Alta', edicion: 'Edición', baja: 'Baja', reactivacion: 'Reactivación', eliminacion: 'Eliminación',
  titular: 'Titular', venta: 'Venta', entra_a_flota: 'Entra a la flota', sale_de_flota: 'Sale de la flota',
  foto: 'Foto', foto_baja: 'Baja de foto', foto_eliminada: 'Foto vieja eliminada',
  vehiculo_vendido: 'Vendió un vehículo', vehiculo_comprado: 'Compró un vehículo',
  vehiculo_agregado: 'Vehículo agregado', vehiculo_quitado: 'Vehículo quitado',
  renovada: 'Renovada', anulacion: 'Anulación', pago: 'Pago de cuota', pago_eliminado: 'Pago eliminado',
  adjunto: 'Póliza adjunta', adjunto_baja: 'Baja de adjunto', adjunto_eliminado: 'Adjunto eliminado',
  renovado: 'Renovado', migracion: 'Migración automática',
  cobertura_vehiculo: 'Cobertura de un vehículo', avisos_cuotas_modo: 'Modo de aviso de cuotas', avisos_cuotas_on: 'Avisos de cuota prendidos', avisos_cuotas_off: 'Avisos de cuota apagados',
};

// ── utilidades de las pantallas ──
const qs = obj => {
  const p = new URLSearchParams();
  Object.entries(obj).forEach(([k, v]) => { if (v !== '' && v != null && v !== false) p.set(k, v); });
  const s = p.toString();
  return s ? '?' + s : '';
};
const fechaHora = iso => iso ? `${fecha(iso)} ${String(iso).slice(11, 16)}` : '';
const nada = '<span class="sutil">—</span>';
const lista = (id, valores) => `<datalist id="${id}">${valores.map(v => `<option value="${esc(v)}">`).join('')}</datalist>`;
const cInput = (name, etiqueta, valor = '', extra = '', clase = '') =>
  `<label class="${clase}">${etiqueta} <input name="${name}" value="${esc(valor ?? '')}" ${extra}></label>`;
const cArea = (name, etiqueta, valor = '', extra = '') => `<label class="ancho">${etiqueta} <textarea name="${name}" ${extra}>${esc(valor ?? '')}</textarea></label>`;
const cSelect = (name, etiqueta, pares, valor, vacio = '', extra = '', clase = '') =>
  `<label class="${clase}">${etiqueta} <select name="${name}" ${extra}>${opcionesSelect(pares, valor, vacio)}</select></label>`;

/** Un formulario en el modal: guarda con enviar() (el error del servidor queda en el formulario). */
function formModal(id, titulo, cuerpo, alGuardar, textoBoton = 'Guardar', intro = '') {
  abrirModal(`<h2>${titulo}</h2>${intro}<form id="${id}"><div class="campos">${cuerpo}</div><p class="error"></p>
    <div class="botones"><button class="primario" type="submit">${textoBoton}</button><button type="button" onclick="cerrarModal()">Cancelar</button></div></form>`);
  const f = $('#' + id);
  f.addEventListener('submit', ev => { ev.preventDefault(); enviar(f, d => alGuardar(d, f)); });
  return f;
}

/** Un botón de acción directa (baja, reactivar, eliminar…): pregunta si hace falta, llama y vuelve a dibujar. */
async function hacer(ruta, { metodo = 'POST', datos, pregunta, listo, ir } = {}) {
  if (pregunta && !confirm(pregunta)) return;
  try {
    await api(ruta, { metodo, datos });
    if (listo) avisar(listo);
    if (ir) irA(ir); else await refrescar();
  } catch (e) { avisar(e.message, true); }
}

/** Busca mientras se escribe (con una pausa corta); `fn` recibe el texto. */
function alEscribir(input, fn) {
  let t;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => fn(input.value.trim()).catch(e => avisar(e.message, true)), 250); });
}
let _consulta = 0;   // descarta la respuesta de una búsqueda vieja que llega tarde

/** Datos de una ficha: pares [título, html ya escapado]; un valor vacío se muestra como —. */
/** Notas de un renglón o de varios: respeta los saltos de línea. */
const nota = t => t ? `<span class="notas">${esc(t)}</span>` : '';
/** Recuadro "Notas" de una ficha: lo que se escribió al cargar o editar. `editar`: onclick del botón (vacío = sin botón). */
const tarjetaNotas = (id, texto, editar = '') => `<div class="tarjeta" id="${id}">${titulo('Notas', editar ? `<button class="chico" onclick="${editar}">Editar</button>` : '')}
  ${texto ? `<p class="notas nota-grande">${esc(texto)}</p>` : '<p class="sutil">Sin notas. Se cargan con <b>Editar</b>.</p>'}</div>`;
const datos = pares => `<dl class="datos">${pares.map(([t, v]) =>
  `<div><dt>${t}</dt><dd>${v === '' || v == null ? nada : v}</dd></div>`).join('')}</dl>`;
const auditoria = x => `<p class="sutil chico">Cargado por ${esc(x.creado_por || '—')} el ${fechaHora(x.creado_en)}${x.modificado_en && x.modificado_en !== x.creado_en
  ? ` · última modificación: ${esc(x.modificado_por || '—')}, ${fechaHora(x.modificado_en)}` : ''}</p>`;
const chipBaja = (activo, texto = 'De baja') => activo ? '' : ` <span class="chip rojo">${texto}</span>`;
const miga = (vista, texto) => `<p class="miga"><a onclick="irA('${vista}')">${texto}</a> ›</p>`;
const titulo = (h3, botones = '') => `<div class="titulo-tarjeta"><h3>${h3}</h3>${botones ? `<div class="botones">${botones}</div>` : ''}</div>`;
const vacio = texto => `<p class="vacio">${texto}</p>`;

function chipEstado(estado, dias) {
  const [t, c] = ESTADOS_POLIZA[estado] || [estado, ''];
  let nota = '';
  if (dias != null && (estado === 'vigente' || estado === 'por_vencer')) nota = dias === 0 ? 'vence hoy' : `faltan ${dias} día${dias === 1 ? '' : 's'}`;
  else if (dias != null && estado === 'vencida') nota = `hace ${-dias} día${dias === -1 ? '' : 's'}`;
  return `<span class="chip ${c}">${esc(t)}</span>${nota ? ` <span class="sutil chico">${nota}</span>` : ''}`;
}
/** "Asegurado por": compañía y póliza (directa o de la flota). Viene deducida del servidor. */
function textoAsegurado(a) {
  if (!a) return nada;
  return `${esc(a.compania)} · <a onclick="irA('polizas/${a.poliza_id}')">póliza ${esc(a.numero)}</a>`
    + `${a.flota ? ` <span class="sutil">(vía flota ${esc(a.flota)})</span>` : ''}${a.cobertura ? ` · ${esc(a.cobertura)}` : ''}${a.hasta ? ` <span class="sutil">hasta ${fecha(a.hasta)}</span>` : ''}`;
}
const chipSeguro = x => x.asegurado_por ? '<span class="chip verde">Asegurado</span>'
  : x.sin_seguro_vigente && x.activo !== 0 && x.activo !== false ? '<span class="chip rojo">Sin seguro vigente</span>' : '';
const enlaceCliente = (id, nombre) => id ? `<a onclick="irA('clientes/${id}')">${esc(nombre)}</a>` : nada;
const enlaceVehiculo = (id, dominio) => id ? `<a onclick="irA('vehiculos/${id}')"><b>${esc(dominio)}</b></a>` : nada;
const enlaceFlota = (id, nombre) => id ? `<a onclick="irA('flotas/${id}')">${esc(nombre)}</a>` : nada;
const cubre = p => p.vehiculo_id ? enlaceVehiculo(p.vehiculo_id, p.dominio) : p.flota_id ? `Flota ${enlaceFlota(p.flota_id, p.flota)}`
  : BIENES[p.tipo] ? esc([BIENES[p.tipo].nombre, ...BIENES[p.tipo].datos.map(([k]) => p[k])].filter(Boolean).join(' '))
  : `Personal${p.cobertura ? ': ' + esc(p.cobertura) : ''}`;
/** Lo que cubre una póliza que no es de un vehículo ni de una flota: los mismos que polizas.BIENES (backend). */
const BIENES = {
  celular: { nombre: 'Celular', datos: [['marca', 'Marca del celular'], ['modelo', 'Modelo del celular']] },
  hogar: { nombre: 'Hogar', datos: [['domicilio', 'Domicilio del hogar']] },
  consorcio: { nombre: 'Consorcio', datos: [['domicilio', 'Domicilio del consorcio']] },
};

/** Tabla de pólizas (lista, fichas e inicio). Con `clave`, las anuladas quedan ocultas tras "Ver ocultos". */
function tablaPolizas(polizas, clave, { sinAsegurado = false } = {}) {
  if (!polizas.length) return vacio('No hay pólizas.');
  const ocultas = polizas.filter(p => p.anulada).length;
  const conNotas = polizas.some(p => p.notas);   // la columna Notas solo si alguna tiene
  return `${clave && ocultas ? casillaOcultos(clave, ocultas) : ''}<table ${clave ? tablaOcultos(clave) : ''}><thead><tr><th>Póliza</th><th>Compañía</th>
    ${sinAsegurado ? '' : '<th>Asegurado</th>'}<th>Cubre</th><th>Vigencia</th><th>Estado</th><th>Cuotas</th>${conNotas ? '<th>Notas</th>' : ''}</tr></thead><tbody>
    ${polizas.map(p => `<tr class="${p.anulada && clave ? 'baja' : ''}"><td><a onclick="irA('polizas/${p.id}')"><b>${esc(p.numero)}</b></a></td>
      <td>${esc(p.compania)}</td>${sinAsegurado ? '' : `<td>${enlaceCliente(p.cliente_id, p.cliente)}</td>`}<td>${cubre(p)}</td>
      <td>${fecha(p.vigencia_desde)} – ${fecha(p.vigencia_hasta)}</td><td>${chipEstado(p.estado, p.dias_para_vencer)}</td>
      <td>${esc(p.cuota_texto)}${p.vencimiento_cuota ? `<br><span class="sutil chico">vence ${fecha(p.vencimiento_cuota)}</span>` : ''}</td>
      ${conNotas ? `<td>${nota(p.notas)}</td>` : ''}</tr>`).join('')}
  </tbody></table>`;
}

/** Tabla de vehículos de la lista (VehículoLista). Con `clave`, los dados de baja quedan ocultos tras "Ver ocultos". */
function tablaVehiculos(vehiculos, clave) {
  if (!vehiculos.length) return vacio('No hay vehículos.');
  const bajas = vehiculos.filter(v => !v.activo).length;
  const conNotas = vehiculos.some(v => v.notas);   // la columna Notas solo si alguno tiene
  return `${clave && bajas ? casillaOcultos(clave, bajas) : ''}<table ${clave ? tablaOcultos(clave) : ''}><thead><tr><th>Dominio</th><th>Marca y modelo</th>
    <th>Categoría</th><th>Año</th><th>Dueño</th><th>Flota</th><th>Asegurado por</th><th>Seguro</th>${conNotas ? '<th>Notas</th>' : ''}</tr></thead><tbody>
    ${vehiculos.map(v => `<tr class="${v.activo ? '' : 'baja'}"><td>${enlaceVehiculo(v.id, v.dominio)}</td><td>${esc([v.marca, v.modelo].filter(Boolean).join(' '))}</td>
      <td>${v.categoria ? esc(v.categoria) : '<span class="chip ambar" title="Editalo para elegir la categoría">Falta</span>'}</td><td>${esc(v.anio)}</td><td>${enlaceCliente(v.cliente_id, v.cliente)}</td><td>${v.flota_id ? enlaceFlota(v.flota_id, v.flota) : ''}</td>
      <td>${textoAsegurado(v.asegurado_por)}</td><td>${v.activo ? chipSeguro(v) : '<span class="chip">De baja</span>'}</td>${conNotas ? `<td>${nota(v.notas)}</td>` : ''}</tr>`).join('')}
  </tbody></table>`;
}

/** El historial de cambios de una ficha (más nuevo primero). antes/después traen solo lo que cambió. */
// lo técnico (auditoría, ids internos, nombre aleatorio del archivo) no le dice nada a quien lee el historial
const _AUDITORIA = new Set(['creado_por', 'creado_en', 'modificado_por', 'modificado_en', 'id', 'archivo', 'tipo_archivo']);
const _valorHist = v => v === null || v === undefined || v === '' ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v);
const _comoObjeto = x => x == null ? {} : typeof x === 'object' ? x : { valor: x };
function detalleHistorial(h) {
  const a = _comoObjeto(h.antes), d = _comoObjeto(h.despues);
  const claves = [...new Set([...Object.keys(a), ...Object.keys(d)])].filter(k => !_AUDITORIA.has(k));
  return claves.map(k => {
    const texto = k in a && k in d ? `${esc(_valorHist(a[k]))} → ${esc(_valorHist(d[k]))}` : esc(_valorHist(k in d ? d[k] : a[k]));
    return `<span class="cambio"><b>${esc(k.replace(/_/g, ' '))}</b>: ${texto}</span>`;
  }).join(' ');
}
function tarjetaHistorial(historial) {
  return `<div class="tarjeta tabla-wrap" id="historial"><h3>Historial de cambios</h3>
    ${historial?.length ? `<table class="historial"><thead><tr><th>Cuándo</th><th>Quién</th><th>Qué</th><th>Detalle</th></tr></thead><tbody>
      ${historial.map(h => `<tr><td><b>${fechaHora(h.cuando)}</b></td><td>${esc(h.usuario)}</td><td>${esc(ACCIONES[h.accion] || h.accion)}</td>
        <td>${detalleHistorial(h)}</td></tr>`).join('')}</tbody></table>` : vacio('Sin cambios registrados.')}</div>`;
}

// ── archivos: se piden con la sesión (fetch + blob) porque un <img src> no manda el header Bearer ──
const _archivos = new Map();
async function urlArchivo(ruta) {
  if (_archivos.has(ruta)) return _archivos.get(ruta);
  const r = await conectar(ruta, { headers: { Authorization: 'Bearer ' + S.token } });
  if (!r.ok) throw new Error(r.status === 404 ? 'El archivo ya no está.' : 'No se pudo abrir el archivo.');
  const url = URL.createObjectURL(await r.blob());
  _archivos.set(ruta, url);
  return url;
}
function cargarImagenes(raiz = document) {
  raiz.querySelectorAll('img[data-archivo]:not([src])').forEach(img =>
    urlArchivo(img.dataset.archivo).then(u => { img.src = u; }).catch(() => { img.alt = 'Imagen no disponible'; }));
}
async function abrirArchivo(ruta) {
  try { window.open(await urlArchivo(ruta), '_blank'); } catch (e) { avisar(e.message, true); }
}
async function subirArchivo(ruta, archivo, campos = {}) {
  if (!archivo) throw new Error('Elegí un archivo.');
  const fd = new FormData();
  fd.append('archivo', archivo);
  Object.entries(campos).forEach(([k, v]) => fd.append(k, v ?? ''));
  const r = await conectar(ruta, { method: 'POST', headers: { Authorization: 'Bearer ' + S.token }, body: fd });
  if (r.status === 401) { salir(); throw new Error('La sesión venció: iniciar sesión de nuevo.'); }
  const cuerpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof cuerpo.detail === 'string' ? cuerpo.detail : 'No se pudo subir el archivo.');
  return cuerpo;
}
const tamanio = n => n >= 1048576 ? (n / 1048576).toLocaleString('es-AR', { maximumFractionDigits: 1 }) + ' MB' : Math.max(1, Math.round((n || 0) / 1024)) + ' KB';

// "Un archivo activo por dueño" (póliza original adjunta, foto del documento): el mismo mecanismo en la API y acá.
// `base` es la ruta de descarga de ese tipo de archivo: /api/poliza-adjuntos o /api/documento-fotos.
const ADJ_POLIZA = '/api/poliza-adjuntos', FOTO_DOC = '/api/documento-fotos';

/** El archivo activo: la imagen en miniatura (se abre en grande), el PDF con un botón para abrirlo. */
function verAdjunto(a, base = ADJ_POLIZA, alt = 'Póliza original') {
  const ruta = `${base}/${Number(a.id)}`;
  return `<div class="adjunto">${a.es_imagen
    ? `<img class="miniatura" data-archivo="${ruta}" alt="${esc(alt)}" title="Abrir en grande" onclick="abrirArchivo('${ruta}')">`
    : `<button class="chico" onclick="abrirArchivo('${ruta}')">Abrir PDF</button>`}
    <div class="sutil chico">${esc(a.nombre)} · ${tamanio(a.tamanio)}<br>subido por ${esc(a.creado_por || '—')} el ${fechaHora(a.creado_en)}</div></div>`;
}
/** Versión chica para una celda de tabla: miniatura o botón "PDF". */
function verAdjuntoChico(a, base, alt) {
  const ruta = `${base}/${Number(a.id)}`;
  return a.es_imagen
    ? `<img class="miniatura chica" data-archivo="${ruta}" alt="${esc(alt)}" title="${esc(a.nombre)}: abrir en grande" onclick="abrirArchivo('${ruta}')">`
    : `<button class="chico" title="${esc(a.nombre)}" onclick="abrirArchivo('${ruta}')">PDF</button>`;
}
/** Los archivos anteriores (archivados o quitados): ocultos tras "Ver ocultos", cada uno se abre con un clic. */
function adjuntosAnteriores(clave, lista, base) {
  return lista.length ? `<div class="separado">${casillaOcultos(clave, lista.length)}<table ${tablaOcultos(clave)}><tbody>
    ${lista.map(a => `<tr class="baja"><td><a onclick="abrirArchivo('${base}/${Number(a.id)}')">${esc(a.nombre)}</a></td>
      <td class="sutil chico">${tamanio(a.tamanio)} · ${fechaHora(a.creado_en)}</td></tr>`).join('')}</tbody></table></div>` : '';
}

// listas para elegir en los formularios: solo lo activo, salvo lo que la fila ya tenía
const activosO = (filas, actual, campo = 'activo') => filas.filter(x => x[campo] || String(x.id) === String(actual ?? ''));
const paresClientes = (cl, actual) => activosO(cl, actual).map(c => [c.id, c.apellido_nombre + (c.documento ? ` (${c.documento})` : '')]);

// ══ CLIENTES ══
VISTAS.clientes = id => id ? fichaCliente(id) : listaClientes();

async function listaClientes() {
  const F = S.filtros.clientes;
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Clientes</h2><div class="botones"><button class="primario" onclick="modalCliente()">Nuevo cliente</button></div></div>
    <div class="tarjeta filtros" id="lista-clientes"><input type="search" id="cl-q" placeholder="Buscar por nombre, DNI/CUIT, mail o dominio" value="${esc(F.q)}"></div>
    <div class="tarjeta tabla-wrap" id="cl-tabla"></div>`;
  alEscribir($('#cl-q'), async q => { F.q = q; await pintarClientes(); });
  await pintarClientes();
}

async function pintarClientes() {
  const n = ++_consulta, q = S.filtros.clientes.q;
  // q busca en nombre, documento, mail y también en el dominio de sus vehículos actuales (lo resuelve la API)
  const clientes = await api('/api/clientes' + qs({ q, incluir_baja: true }));
  if (n !== _consulta || !$('#cl-tabla')) return;
  const bajas = clientes.filter(c => !c.activo).length;
  const conNotas = clientes.some(c => c.notas);   // la columna Notas solo si alguno tiene
  $('#cl-tabla').innerHTML = !clientes.length ? vacio(!q ? 'Todavía no hay clientes: cargá el primero con <b>Nuevo cliente</b>.' : 'Ningún cliente coincide con la búsqueda.')
    : `${casillaOcultos('clientes', bajas)}<table ${tablaOcultos('clientes')}><thead><tr><th>Apellido y nombre</th><th>DNI / CUIT</th><th>Teléfono</th>
      <th>Mail</th><th>Vehículos</th>${conNotas ? '<th>Notas</th>' : ''}<th>Estado</th></tr></thead><tbody>
      ${clientes.map(c => `<tr class="${c.activo ? '' : 'baja'}"><td>${enlaceCliente(c.id, c.apellido_nombre)}</td><td>${esc(c.documento)}</td>
        <td>${esc(c.telefono)}</td><td>${esc(c.mail)}</td><td>${miles(c.vehiculos)}</td>${conNotas ? `<td>${nota(c.notas)}</td>` : ''}
        <td>${c.activo ? '<span class="chip verde">Activo</span>' : '<span class="chip rojo">De baja</span>'}</td></tr>`).join('')}
    </tbody></table>`;
}

function modalCliente(c) {
  formModal('f-cliente', c ? 'Editar ' + esc(c.apellido_nombre) : 'Nuevo cliente', `
    ${cInput('apellido_nombre', 'Apellido y nombre', c?.apellido_nombre, 'required', 'ancho')}
    ${cInput('documento', 'DNI o CUIT (solo números)', c?.documento, 'inputmode="numeric"')}
    ${cInput('telefono', 'Teléfono', c?.telefono)}
    ${cInput('mail', 'Mail', c?.mail, 'inputmode="email"', 'ancho')}
    ${cInput('domicilio', 'Domicilio', c?.domicilio, '', 'ancho')}
    ${cArea('notas', 'Notas', c?.notas)}`,
  async d => {
    const r = await api(c ? '/api/clientes/' + c.id : '/api/clientes', { metodo: c ? 'PUT' : 'POST', datos: d });
    cerrarModal(); avisar(c ? 'Cliente actualizado.' : 'Cliente cargado.'); irA('clientes/' + r.id);
  });
}

async function fichaCliente(id) {
  const [c, docs] = await Promise.all([api('/api/clientes/' + id), documentosDe({ cliente_id: id })]);
  S.actual = c;
  $('#vista').innerHTML = `
    <div class="encabezado" id="ficha-cliente"><div>${miga('clientes', 'Clientes')}<h2>${esc(c.apellido_nombre)}${chipBaja(c.activo)}</h2></div>
      <div class="botones"><button onclick="modalCliente(S.actual)">Editar</button>
        <button class="${c.activo ? 'peligro' : ''}" onclick="hacer('/api/clientes/${c.id}/${c.activo ? 'baja' : 'alta'}', { listo: '${c.activo ? 'Cliente dado de baja.' : 'Cliente reactivado.'}' })">${c.activo ? 'Dar de baja' : 'Reactivar'}</button>
        ${soloAdmin(`<button class="peligro" onclick="hacer('/api/clientes/${c.id}', { metodo: 'DELETE', pregunta: '¿Eliminar este cliente? Es solo para uno cargado por error, sin vehículos, flotas ni pólizas.', listo: 'Cliente eliminado.', ir: 'clientes' })">Eliminar</button>`)}</div></div>
    <div class="tarjeta" id="cl-datos"><h3>Datos</h3>${datos([['DNI / CUIT', esc(c.documento)], ['Teléfono', esc(c.telefono)], ['Mail', esc(c.mail)],
      ['Domicilio', esc(c.domicilio)]])}${auditoria(c)}</div>
    ${tarjetaNotas('cl-notas', c.notas, 'modalCliente(S.actual)')}
    <div class="tarjeta tabla-wrap" id="cl-vehiculos">${titulo('Vehículos', `<button class="chico" onclick="modalVehiculo(null, { cliente_id: ${c.id} })">Nuevo vehículo</button>`)}
      ${c.vehiculos.length || c.vehiculos_anteriores.length ? `${c.vehiculos_anteriores.length ? casillaOcultos('cl-veh', c.vehiculos_anteriores.length) : ''}
      <table ${tablaOcultos('cl-veh')}><thead><tr><th>Dominio</th><th>Marca y modelo</th><th>Año</th><th>Dueño desde</th><th>Asegurado por</th><th>Seguro</th></tr></thead><tbody>
        ${c.vehiculos.map(v => `<tr><td>${enlaceVehiculo(v.vehiculo_id, v.dominio)}</td><td>${esc([v.marca, v.modelo].filter(Boolean).join(' '))}</td>
          <td>${esc(v.anio)}</td><td>${fecha(v.desde)}</td><td>${textoAsegurado(v.asegurado_por)}</td><td>${v.activo ? chipSeguro(v) : '<span class="chip">De baja</span>'}</td></tr>`).join('')}
        ${c.vehiculos_anteriores.map(v => `<tr class="baja"><td>${enlaceVehiculo(v.vehiculo_id, v.dominio)}</td><td>${esc([v.marca, v.modelo].filter(Boolean).join(' '))}</td>
          <td>${esc(v.anio)}</td><td>${fecha(v.desde)} – ${fecha(v.hasta)}</td><td colspan="2"><span class="chip">Ya no es suyo</span></td></tr>`).join('')}
      </tbody></table>` : vacio('No tiene vehículos.')}</div>
    <div class="tarjeta tabla-wrap" id="cl-flotas">${titulo('Flotas', `<button class="chico" onclick="modalFlota(null, ${c.id})">Nueva flota</button>`)}
      ${c.flotas.length ? `${casillaOcultos('cl-flotas', c.flotas.filter(f => !f.activa).length)}<table ${tablaOcultos('cl-flotas')}><thead><tr><th>Flota</th><th>Vehículos</th><th>Notas</th></tr></thead><tbody>
        ${c.flotas.map(f => `<tr class="${f.activa ? '' : 'baja'}"><td>${enlaceFlota(f.id, f.nombre)}</td><td>${miles(f.vehiculos)}</td><td>${nota(f.notas)}</td></tr>`).join('')}
      </tbody></table>` : vacio('No tiene flotas.')}</div>
    <div class="tarjeta tabla-wrap" id="cl-polizas">${titulo('Pólizas', c.activo ? `<button class="chico" onclick="modalPoliza(null, { cliente_id: ${c.id} })">Nueva póliza del cliente</button>` : '')}
      ${tablaPolizas(c.polizas, 'cl-pol', { sinAsegurado: true })}</div>
    ${tarjetaDocumentos('cl-docs', docs, { cliente_id: c.id }, c.activo)}
    ${tarjetaHistorial(c.historial)}`;
  cargarImagenes($('#vista'));   // las fotos de la documentación
}

// ══ VEHÍCULOS ══
VISTAS.vehiculos = id => id ? fichaVehiculo(id) : listaVehiculos();

async function listaVehiculos() {
  const F = S.filtros.vehiculos;
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Vehículos</h2><div class="botones"><button class="primario" onclick="modalVehiculo()">Nuevo vehículo</button></div></div>
    <div class="tarjeta filtros" id="lista-vehiculos"><input type="search" id="ve-q" placeholder="Buscar por dominio, marca, modelo o dueño" value="${esc(F.q)}">
      <label class="check"><input type="checkbox" id="ve-sin" ${F.sin_seguro ? 'checked' : ''}> Solo sin seguro vigente</label></div>
    <div class="tarjeta tabla-wrap" id="ve-tabla"></div>`;
  alEscribir($('#ve-q'), async q => { F.q = q; await pintarVehiculos(); });
  $('#ve-sin').addEventListener('change', ev => { F.sin_seguro = ev.target.checked; pintarVehiculos().catch(e => avisar(e.message, true)); });
  await pintarVehiculos();
}

async function pintarVehiculos() {
  const n = ++_consulta, F = S.filtros.vehiculos;
  const vs = await api('/api/vehiculos' + qs({ q: F.q, sin_seguro: F.sin_seguro, incluir_baja: !F.sin_seguro }));
  if (n !== _consulta || !$('#ve-tabla')) return;
  $('#ve-tabla').innerHTML = vs.length ? tablaVehiculos(vs, 'vehiculos')
    : vacio(F.q || F.sin_seguro ? 'Ningún vehículo coincide.' : 'Todavía no hay vehículos: se cargan desde aquí o desde la ficha del cliente.');
}

/** Alta (con dueño o desde una flota) y edición de un vehículo. `en`: { cliente_id } o { flota_id, flota }. */
async function modalVehiculo(v, en = {}) {
  const [clientes, todos] = await Promise.all([v || en.flota_id ? [] : api('/api/clientes?incluir_baja=true'), api('/api/vehiculos?incluir_baja=true')]);
  // a qué vehículo se puede vincular un remolque sin dominio propio: los activos que no son remolques (ni él mismo)
  S.tractores = todos.filter(t => t.activo && !esRemolque(t.categoria) && !t.vinculado_a && t.id !== v?.id);
  S.remolquesDe = id => todos.filter(r => r.vinculado_a === id && r.id !== v?.id);
  S.esteRemolque = v;
  const propio = v ? !v.vinculado_a : false;   // remolque nuevo: arranca eligiendo el vehículo que lo lleva
  const dueno = v ? '' : en.flota_id
    ? `<p class="ancho sutil">Se carga en la flota <b>${esc(en.flota)}</b>: el dueño es el cliente de la flota.</p>`
    : `${cSelect('cliente_id', 'Dueño', paresClientes(clientes, en.cliente_id), en.cliente_id, 'Elegí el cliente…', 'required', 'ancho')}`;
  const form = formModal('f-vehiculo', v ? 'Editar ' + esc(v.dominio) : (en.flota_id ? 'Cargar vehículo nuevo en la flota' : 'Nuevo vehículo'), `
    <input type="hidden" name="tipo" value="${esc(v?.tipo || '')}">
    ${cSelect('categoria', 'Categoría (Ley de Tránsito)', CATEGORIAS.map(([k, t]) => [k, `${k} — ${t}`]), (v?.categoria || '').slice(0, 2), 'Elegí la categoría…', 'required onchange="ajustarTodoterreno(this.form)"', 'ancho')}
    ${v?.tipo && !v.categoria ? `<p class="ancho sutil chico">Antes figuraba como <b>${esc(v.tipo)}</b>: elegí la categoría que le corresponde.</p>` : ''}
    <label class="check ancho"><input type="checkbox" name="todoterreno" ${v?.categoria?.endsWith('G') ? 'checked' : ''} ${admiteTodoterreno(v?.categoria) ? '' : 'disabled'}> Todoterreno (agrega la G: M1G, N1G…; solo categorías M y N)</label>
    <label class="check ancho" id="ve-propio"><input type="checkbox" name="dominio_propio" ${propio ? 'checked' : ''} onchange="ajustarDominio(this.form)"> Dominio propio (el remolque tiene su propia patente)</label>
    ${cInput('dominio', 'Dominio', v && !v.vinculado_a ? v.dominio : '', 'required autocapitalize="characters"', 'ancho')}
    ${cSelect('vinculado_a', 'Dominio: vehículo que lo lleva', S.tractores.map(t => [t.id, `${t.dominio} — ${[t.marca, t.modelo].filter(Boolean).join(' ')}${t.cliente ? ' (' + t.cliente + ')' : ''}`]),
      v?.vinculado_a, 'Elegí el vehículo…', 'onchange="copiarDeTractor(this.form)"', 'ancho')}
    <p class="ancho sutil chico" id="ve-101"></p>
    ${cInput('marca', 'Marca', v?.marca)}
    ${cInput('modelo', 'Modelo', v?.modelo)}
    ${cInput('anio', 'Año', v?.anio, 'inputmode="numeric"')}
    ${cInput('uso', 'Uso', v?.uso, 'list="dl-uso"')}${lista('dl-uso', SUGERENCIAS.uso)}
    ${dueno}
    ${v ? '' : cInput('desde', en.flota_id ? 'En la flota desde (vacío = hoy)' : 'Dueño desde (vacío = hoy)', '', 'type="date"')}
    ${!v && en.flota_id ? cInput('cobertura', 'Cobertura en la flota (vacía = la de la póliza)', '', 'list="dl-cobertura"') + lista('dl-cobertura', SUGERENCIAS.cobertura) : ''}
    ${cArea('notas', 'Notas', v?.notas)}`,
  async d => {
    let r;
    d.categoria = d.categoria ? d.categoria + (d.todoterreno && admiteTodoterreno(d.categoria) ? 'G' : '') : '';
    if (esRemolque(d.categoria) && !d.dominio_propio) delete d.dominio;   // el servidor lo arma: 101- + el del vehículo
    else d.vinculado_a = '';
    delete d.todoterreno; delete d.dominio_propio;
    if (v) r = await api('/api/vehiculos/' + v.id, { metodo: 'PUT', datos: d });
    else if (en.flota_id) r = await api(`/api/flotas/${en.flota_id}/vehiculos/nuevo`, { metodo: 'POST', datos: d });
    else r = await api('/api/vehiculos', { metodo: 'POST', datos: d });
    cerrarModal(); avisar(v ? 'Vehículo actualizado.' : 'Vehículo cargado.');
    irA(en.flota_id ? 'flotas/' + en.flota_id : 'vehiculos/' + r.id);
  });
  form.dataset.modo = v ? 'editar' : en.flota_id ? 'flota' : 'alta';   // data-modo: qué pasos muestra la Ayuda del formulario
  ajustarDominio(form);
}

/** En el formulario del vehículo: la casilla Todoterreno solo se puede marcar con una categoría M o N. */
function ajustarTodoterreno(form) {
  const casilla = form.elements.todoterreno, sirve = admiteTodoterreno(form.elements.categoria.value);
  casilla.disabled = !sirve;
  if (!sirve) casilla.checked = false;
  ajustarDominio(form);
}

const esRemolque = cat => /^O/.test(cat || '');
/** Un remolque (categoría O) sin "Dominio propio" no escribe dominio: elige el vehículo que lo lleva (101-…). */
function ajustarDominio(form) {
  const E = form.elements, remolque = esRemolque(E.categoria.value), combo = remolque && !E.dominio_propio.checked;
  const mostrar = (el, si) => { el.closest('label').style.display = si ? '' : 'none'; el.disabled = !si; el.required = si; };
  $('#ve-propio', form).style.display = remolque ? '' : 'none';
  mostrar(E.dominio, !combo);
  mostrar(E.vinculado_a, combo);
  const t = S.tractores.find(x => String(x.id) === E.vinculado_a.value);
  $('#ve-101', form).innerHTML = !combo ? '' : t ? `Va a quedar como <b>${esc(dominioRemolque(t))}</b>, vinculado a ese vehículo.`
    : S.tractores.length ? 'Sin patente propia usa la del vehículo que lo lleva, con <b>101-</b> adelante.' : 'No hay vehículos cargados para vincularlo: cargá antes el que lo lleva.';
  $('#ve-101', form).style.display = combo ? '' : 'none';
}

/** Como lo va a guardar el servidor: 101-AB123CD, y si ya lleva otros, 101-AB123CD (1), (2)... (el libre más bajo). */
function dominioRemolque(t) {
  if (S.esteRemolque?.vinculado_a === t.id) return S.esteRemolque.dominio;   // ya estaba con este: conserva el suyo
  const usados = new Set(S.remolquesDe(t.id).map(r => +((r.dominio.match(/\((\d+)\)$/) || [0, 0])[1])));
  let n = 0;
  while (usados.has(n)) n++;
  return `101-${t.dominio}${n ? ` (${n})` : ''}`;
}

/** Al elegir el vehículo que lleva al remolque copia SOLO el dueño (marca, modelo y año del remolque son otros). */
function copiarDeTractor(form) {
  const E = form.elements, t = S.tractores.find(x => String(x.id) === E.vinculado_a.value);
  if (t) {
    if (E.cliente_id && t.cliente_id && [...E.cliente_id.options].some(o => o.value === String(t.cliente_id))) E.cliente_id.value = t.cliente_id;
  }
  ajustarDominio(form);
}

async function modalVenta(v) {
  const clientes = await api('/api/clientes?incluir_baja=true');
  formModal('f-venta', 'Vender ' + esc(v.dominio), `
    ${cSelect('cliente_id', 'Nuevo dueño (comprador)', paresClientes(clientes).filter(([id]) => id !== v.cliente_id), '', 'Elegí el comprador…', 'required', 'ancho')}
    ${cInput('fecha', 'Fecha de la venta (vacío = hoy)', '', 'type="date"')}`,
  async d => {
    await api(`/api/vehiculos/${v.id}/venta`, { metodo: 'POST', datos: d });
    cerrarModal(); avisar('Venta registrada.'); irA('vehiculos/' + v.id);
  }, 'Registrar venta', `<p>Hoy es de <b>${esc(v.cliente || '—')}</b>. La venta cierra su titularidad, abre la del comprador${v.flota ? ` y lo saca de la flota <b>${esc(v.flota)}</b>` : ''}.
    Si tenía una póliza directa, sigue cubriéndolo hasta que venza (no se anula sola). Si el comprador no existe, cargalo antes en <a onclick="cerrarModal(); irA('clientes')">Clientes</a>.</p>`);
}

async function fichaVehiculo(id) {
  const [v, docs] = await Promise.all([api('/api/vehiculos/' + id), documentosDe({ vehiculo_id: id })]);
  S.actual = v;
  const ocultas = v.fotos_ocultas || [];
  const fotoFija = ([pos, nombre]) => {
    const f = v.fotos_vigentes?.[pos], anteriores = ocultas.filter(x => x.posicion === pos);
    return `<div class="foto"><div class="foto-titulo">${nombre}</div>
      ${f ? `<img class="foto-img" data-archivo="/api/fotos/${f.id}" alt="${nombre}" title="Abrir en grande" onclick="abrirArchivo('/api/fotos/${f.id}')">
        <div class="sutil chico">${fechaHora(f.creado_en)} · ${esc(f.creado_por || '')}</div>` : '<div class="foto-vacia">Sin foto</div>'}
      <label class="subir"><input type="file" accept=".jpg,.jpeg,.png" onchange="subirFoto(${v.id}, '${pos}', this)"><span class="boton-falso">${f ? 'Reemplazar' : 'Subir foto'}</span></label>
      ${anteriores.length ? `<details class="anteriores"><summary>Ver anteriores (${anteriores.length})</summary><div class="fotos-anteriores">
        ${anteriores.map(a => `<figure><img data-archivo="/api/fotos/${a.id}" alt="" title="Abrir en grande" onclick="abrirArchivo('/api/fotos/${a.id}')">
          <figcaption>${fecha(a.creado_en)}</figcaption></figure>`).join('')}</div></details>` : ''}</div>`;
  };
  const extra = (f, baja) => `<div class="foto ${baja ? 'baja' : ''}">
    <img class="foto-img" data-archivo="/api/fotos/${f.id}" alt="Foto extra" title="Abrir en grande" onclick="abrirArchivo('/api/fotos/${f.id}')">
    <div>${esc(f.descripcion) || '<span class="sutil">Sin descripción</span>'}</div>
    <div class="sutil chico">${fechaHora(f.creado_en)} · ${esc(f.creado_por || '')}${baja ? ' · <b>dada de baja</b>' : ''}</div>
    ${baja ? '' : `<button class="chico peligro" onclick="hacer('/api/fotos/${f.id}/baja', { pregunta: '¿Dar de baja esta foto? No se borra: queda oculta.', listo: 'Foto dada de baja.' })">Dar de baja</button>`}</div>`;
  const extrasBaja = ocultas.filter(x => x.posicion === 'extra');
  const enFlota = v.flotas.find(f => !f.hasta);
  $('#vista').innerHTML = `
    <div class="encabezado" id="ficha-vehiculo"><div>${miga('vehiculos', 'Vehículos')}<h2>${esc(v.dominio)} <span class="sutil">${esc([v.marca, v.modelo].filter(Boolean).join(' '))}</span>${chipBaja(v.activo)} ${v.activo ? chipSeguro(v) : ''}</h2></div>
      <div class="botones"><button onclick="modalVehiculo(S.actual)">Editar</button>
        <button onclick="modalVenta(S.actual)">Vender</button>
        <button onclick="modalPoliza(null, { vehiculo_id: ${v.id} })">Nueva póliza</button>
        <button class="${v.activo ? 'peligro' : ''}" onclick="hacer('/api/vehiculos/${v.id}/${v.activo ? 'baja' : 'alta'}', { listo: '${v.activo ? 'Vehículo dado de baja.' : 'Vehículo reactivado.'}' })">${v.activo ? 'Dar de baja' : 'Reactivar'}</button>
        ${soloAdmin(`<button class="peligro" onclick="hacer('/api/vehiculos/${v.id}', { metodo: 'DELETE', pregunta: '¿Eliminar este vehículo? Es solo para uno cargado por error, sin pólizas, flotas, fotos ni ventas.', listo: 'Vehículo eliminado.', ir: 'vehiculos' })">Eliminar</button>`)}</div></div>
    <div class="grilla">
      <div class="tarjeta" id="ve-datos"><h3>Datos</h3>${datos([['Dominio', `<b>${esc(v.dominio)}</b>`], ['Marca', esc(v.marca)], ['Modelo', esc(v.modelo)], 
        ...(v.vinculado ? [['Va con', `${enlaceVehiculo(v.vinculado.id, v.vinculado.dominio)} <span class="sutil">(remolque sin dominio propio)</span>`]] : []),
        ...(v.remolques?.length ? [['Remolques', v.remolques.map(r => enlaceVehiculo(r.id, r.dominio)).join(', ')]] : []),
        ['Categoría', v.categoria ? textoCategoria(v.categoria) : `<span class="chip ambar">Falta</span>${v.tipo ? ` <span class="sutil">(antes: ${esc(v.tipo)})</span>` : ''}`], ['Año', esc(v.anio)], ['Uso', esc(v.uso)], ['Dueño', enlaceCliente(v.cliente_id, v.cliente)], ['Dueño desde', fecha(v.titular_desde)],
        ['Flota', v.flota_id ? enlaceFlota(v.flota_id, v.flota) : '']])}${auditoria(v)}</div>
      <div class="tarjeta" id="ve-seguro"><h3>Seguro</h3>
        ${v.asegurado_por ? `<p>Asegurado por ${textoAsegurado(v.asegurado_por)}</p>` : `<p><span class="chip rojo">Sin seguro vigente</span></p>`}
        ${v.poliza_vigente_adjunto ? `<p class="sutil chico">Póliza original${v.asegurado_por?.flota ? ' (la de la flota)' : ''}:</p>${verAdjunto(v.poliza_vigente_adjunto)}`
          : v.asegurado_por ? '<p class="sutil chico">La póliza que lo cubre no tiene la original adjunta (se sube desde la ficha de la póliza).</p>' : ''}
        ${v.historial_seguro.length ? `<h4>Por quién estuvo asegurado</h4><table><thead><tr><th>Compañía</th><th>Póliza</th><th>Vigencia</th></tr></thead><tbody>
          ${v.historial_seguro.map(a => `<tr><td>${esc(a.compania)}</td><td><a onclick="irA('polizas/${a.poliza_id}')">${esc(a.numero)}</a>${a.flota ? ` <span class="sutil">(flota ${esc(a.flota)})</span>` : ''}</td>
            <td>${fecha(a.desde)} – ${fecha(a.hasta)}</td></tr>`).join('')}</tbody></table>` : ''}</div>
    </div>
    ${tarjetaNotas('ve-notas', v.notas, 'modalVehiculo(S.actual)')}
    <div class="grilla">
      <div class="tarjeta tabla-wrap" id="ve-titulares"><h3>Titulares</h3><table><thead><tr><th>Cliente</th><th>Desde</th><th>Hasta</th></tr></thead><tbody>
        ${v.titulares.map(t => `<tr><td>${enlaceCliente(t.cliente_id, t.cliente)}</td><td>${fecha(t.desde)}</td><td>${t.hasta ? fecha(t.hasta) : '<span class="chip verde">Dueño actual</span>'}</td></tr>`).join('')}
      </tbody></table></div>
      <div class="tarjeta tabla-wrap" id="ve-flota"><h3>Flota</h3>
        ${enFlota ? `<p>Pertenece a la flota ${enlaceFlota(enFlota.flota_id, enFlota.flota)} desde el ${fecha(enFlota.desde)}.</p>` : '<p class="sutil">No pertenece a ninguna flota. Se vincula desde la ficha de la flota.</p>'}
        ${v.flotas.some(f => f.hasta) ? `<table><thead><tr><th>Flota</th><th>Desde</th><th>Hasta</th></tr></thead><tbody>
          ${v.flotas.filter(f => f.hasta).map(f => `<tr><td>${enlaceFlota(f.flota_id, f.flota)}</td><td>${fecha(f.desde)}</td><td>${fecha(f.hasta)}</td></tr>`).join('')}</tbody></table>` : ''}</div>
    </div>
    <div class="tarjeta tabla-wrap" id="ve-polizas"><h3>Pólizas</h3>${tablaPolizas(v.polizas, 've-pol')}</div>
    ${tarjetaDocumentos('ve-docs', docs, { vehiculo_id: v.id }, v.activo)}
    <div class="tarjeta" id="ve-fotos">${titulo('Fotos del vehículo')}
      <p class="sutil chico">JPG o PNG, hasta 20 MB. Reemplazar una foto no borra la anterior: queda en "Ver anteriores" (hasta 5 por posición).</p>
      <div class="fotos">${POSICIONES.map(fotoFija).join('')}</div>
      <div class="titulo-tarjeta separado"><h3>Fotos extra</h3><button class="chico" onclick="modalFotoExtra(${v.id})">Agregar foto extra</button></div>
      ${extrasBaja.length ? casillaOcultos('ve-extras', extrasBaja.length) : ''}
      <div ${tablaOcultos('ve-extras')}>${v.fotos_extra.length || extrasBaja.length
        ? `<div class="fotos">${v.fotos_extra.map(f => extra(f, false)).join('')}${extrasBaja.map(f => extra(f, true)).join('')}</div>`
        : vacio('Sin fotos extra (daños, kilometraje, accesorios…).')}</div></div>
    ${tarjetaHistorial(v.historial)}`;
  cargarImagenes($('#vista'));
}

async function subirFoto(vehiculoId, posicion, input) {
  try {
    await subirArchivo(`/api/vehiculos/${vehiculoId}/fotos`, input.files[0], { posicion });
    avisar('Foto guardada.'); irA('vehiculos/' + vehiculoId);
  } catch (e) { avisar(e.message, true); input.value = ''; }
}

function modalFotoExtra(vehiculoId) {
  formModal('f-foto', 'Agregar foto extra', `
    <label class="ancho">Foto (JPG o PNG) <input type="file" name="archivo" accept=".jpg,.jpeg,.png" required></label>
    ${cInput('descripcion', 'Descripción (opcional: "daño puerta trasera", "kilometraje"…)', '', '', 'ancho')}`,
  async (d, f) => {
    await subirArchivo(`/api/vehiculos/${vehiculoId}/fotos`, f.elements.archivo.files[0], { posicion: 'extra', descripcion: d.descripcion });
    cerrarModal(); avisar('Foto agregada.'); irA('vehiculos/' + vehiculoId);
  }, 'Subir');
}

// ══ FLOTAS ══
VISTAS.flotas = id => id ? fichaFlota(id) : listaFlotas();

async function listaFlotas() {
  const fl = await api('/api/flotas?incluir_baja=true');
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Flotas</h2><div class="botones"><button class="primario" onclick="modalFlota()">Nueva flota</button></div></div>
    <p class="sutil">Una flota es un grupo de vehículos de <b>un</b> cliente. Los vehículos de la flota quedan cubiertos por la póliza de la flota.</p>
    <div class="tarjeta tabla-wrap" id="lista-flotas">${fl.length ? `${casillaOcultos('flotas', fl.filter(f => !f.activa).length)}<table ${tablaOcultos('flotas')}>
      <thead><tr><th>Flota</th><th>Cliente</th><th>Vehículos</th><th>Notas</th><th>Estado</th></tr></thead><tbody>
      ${fl.map(f => `<tr class="${f.activa ? '' : 'baja'}"><td>${enlaceFlota(f.id, f.nombre)}</td><td>${enlaceCliente(f.cliente_id, f.cliente)}</td>
        <td>${miles(f.vehiculos)}</td><td>${nota(f.notas)}</td><td>${f.activa ? '<span class="chip verde">Activa</span>' : '<span class="chip rojo">De baja</span>'}</td></tr>`).join('')}
    </tbody></table>` : vacio('Todavía no hay flotas: se crean con <b>Nueva flota</b> o desde la ficha del cliente.')}</div>`;
}

async function modalFlota(fl, clienteId) {
  const clientes = fl ? [] : await api('/api/clientes?incluir_baja=true');
  formModal('f-flota', fl ? 'Editar flota ' + esc(fl.nombre) : 'Nueva flota', `
    ${cInput('nombre', 'Nombre de la flota', fl?.nombre, 'required', 'ancho')}
    ${fl ? `<p class="ancho sutil">Cliente: <b>${esc(fl.cliente)}</b> (no se cambia).</p>`
      : cSelect('cliente_id', 'Cliente (dueño de los vehículos)', paresClientes(clientes, clienteId), clienteId, 'Elegí el cliente…', 'required', 'ancho')}
    ${cArea('notas', 'Notas', fl?.notas)}`,
  async d => {
    const r = await api(fl ? '/api/flotas/' + fl.id : '/api/flotas', { metodo: fl ? 'PUT' : 'POST', datos: d });
    cerrarModal(); avisar(fl ? 'Flota actualizada.' : 'Flota creada: ahora cargale o vinculale vehículos.'); irA('flotas/' + r.id);
  }).dataset.modo = fl ? 'editar' : 'alta';
}

async function modalVincular(fl) {
  const vs = (await api('/api/vehiculos?cliente_id=' + fl.cliente_id)).filter(v => v.flota_id !== fl.id);
  formModal('f-vincular', 'Vincular un vehículo a ' + esc(fl.nombre), `
    ${vs.length ? cSelect('vehiculo_id', 'Vehículo de ' + esc(fl.cliente), vs.map(v => [v.id, `${v.dominio} — ${[v.marca, v.modelo].filter(Boolean).join(' ')}${v.flota ? ` (hoy en la flota ${v.flota})` : ''}`]),
      '', 'Elegí el vehículo…', 'required', 'ancho') : `<p class="ancho">${esc(fl.cliente)} no tiene otros vehículos activos. Usá <b>Cargar vehículo nuevo</b>.</p>`}
    ${cInput('desde', 'En la flota desde (vacío = hoy)', '', 'type="date"')}
    ${cInput('cobertura', 'Cobertura en la flota (vacía = la de la póliza)', '', 'list="dl-cobertura"')}${lista('dl-cobertura', SUGERENCIAS.cobertura)}`,
  async d => {
    await api(`/api/flotas/${fl.id}/vehiculos`, { metodo: 'POST', datos: d });
    cerrarModal(); avisar('Vehículo vinculado a la flota.'); irA('flotas/' + fl.id);
  }, 'Vincular', '<p class="sutil">Solo los vehículos cuyo dueño actual es el cliente de la flota.</p>');
}

/** La cobertura propia de un vehículo dentro de la flota (cada unidad la suya); vacía = la de la póliza de la flota. */
function modalCoberturaFlota(fl, vehiculoId) {
  const v = fl.vehiculos.find(x => x.vehiculo_id === vehiculoId && x.pertenece);
  const dePoliza = fl.asegurada_por?.cobertura;
  formModal('f-cobertura-flota', 'Cobertura de ' + esc(v.dominio) + ' en la flota', `
    ${cInput('cobertura', 'Cobertura de este vehículo', v.cobertura, 'list="dl-cobertura" autofocus', 'ancho')}${lista('dl-cobertura', SUGERENCIAS.cobertura)}`,
  async d => {
    await api(`/api/flotas/${fl.id}/vehiculos/${vehiculoId}/cobertura`, { metodo: 'PUT', datos: d });
    cerrarModal(); avisar('Cobertura guardada.'); irA('flotas/' + fl.id);
  }, 'Guardar', `<p class="sutil">Cada vehículo de la flota puede tener su propia cobertura (riesgo total, terceros completo…).
    Vacía, usa la de la póliza de la flota${dePoliza ? ` (<b>${esc(dePoliza)}</b>)` : ''}.</p>`);
}

function modalQuitar(flotaId, vehiculoId, dominio) {
  formModal('f-quitar', 'Sacar ' + esc(dominio) + ' de la flota', cInput('fecha', 'Fecha de salida (vacío = hoy)', '', 'type="date"'),
    async d => {
      await api(`/api/flotas/${flotaId}/vehiculos/${vehiculoId}/quitar`, { metodo: 'POST', datos: d });
      cerrarModal(); avisar('Vehículo quitado de la flota.'); irA('flotas/' + flotaId);
    }, 'Sacar de la flota', '<p>Queda registrado que estuvo en la flota (se ve con "Ver ocultos"). Deja de estar cubierto por la póliza de la flota.</p>');
}

async function fichaFlota(id) {
  const fl = S.actual = await api('/api/flotas/' + id);
  const fuera = fl.vehiculos.filter(v => !v.pertenece).length;
  const a = fl.asegurada_por;
  $('#vista').innerHTML = `
    <div class="encabezado" id="ficha-flota"><div>${miga('flotas', 'Flotas')}<h2>Flota ${esc(fl.nombre)}${chipBaja(fl.activa)}</h2></div>
      <div class="botones"><button onclick="modalFlota(S.actual)">Editar</button>
        <button onclick="modalPoliza(null, { flota_id: ${fl.id} })">Nueva póliza de la flota</button>
        <button class="${fl.activa ? 'peligro' : ''}" onclick="hacer('/api/flotas/${fl.id}/${fl.activa ? 'baja' : 'alta'}', { listo: '${fl.activa ? 'Flota dada de baja.' : 'Flota reactivada.'}' })">${fl.activa ? 'Dar de baja' : 'Reactivar'}</button>
        ${soloAdmin(`<button class="peligro" onclick="hacer('/api/flotas/${fl.id}', { metodo: 'DELETE', pregunta: '¿Eliminar esta flota? Es solo para una cargada por error, sin vehículos ni pólizas.', listo: 'Flota eliminada.', ir: 'flotas' })">Eliminar</button>`)}</div></div>
    <div class="tarjeta" id="fl-datos"><h3>Datos</h3>${datos([['Cliente', enlaceCliente(fl.cliente_id, fl.cliente)],
      ['Asegurada por', a ? `${esc(a.compania)} · <a onclick="irA('polizas/${a.poliza_id}')">póliza ${esc(a.numero)}</a> <span class="sutil">hasta ${fecha(a.hasta)}</span>` : '<span class="chip rojo">Sin póliza vigente</span>']])}${auditoria(fl)}</div>
    ${tarjetaNotas('fl-notas', fl.notas, 'modalFlota(S.actual)')}
    <div class="tarjeta tabla-wrap" id="fl-vehiculos">${titulo('Vehículos de la flota', `<button class="chico" onclick="modalVehiculo(null, { flota_id: ${fl.id}, flota: S.actual.nombre })">Cargar vehículo nuevo</button>
        <button class="chico" onclick="modalVincular(S.actual)">Vincular vehículo existente</button>`)}
      ${fl.vehiculos.length ? `${fuera ? casillaOcultos('fl-veh', fuera) : ''}<table ${tablaOcultos('fl-veh')}><thead><tr><th>Dominio</th><th>Marca y modelo</th><th>Año</th><th>Cobertura</th><th>Desde</th><th>Hasta</th><th></th></tr></thead><tbody>
        ${fl.vehiculos.map(v => `<tr class="${v.pertenece ? '' : 'baja'}"><td>${enlaceVehiculo(v.vehiculo_id, v.dominio)}</td><td>${esc([v.marca, v.modelo].filter(Boolean).join(' '))}</td>
          <td>${esc(v.anio)}</td><td>${v.cobertura ? `<b>${esc(v.cobertura)}</b>` : `<span class="sutil">la de la póliza${a?.cobertura ? ': ' + esc(a.cobertura) : ''}</span>`}</td>
          <td>${fecha(v.desde)}</td><td>${v.hasta ? fecha(v.hasta) : ''}</td>
          <td>${v.pertenece ? `<div class="botones"><button class="chico" onclick="modalCoberturaFlota(S.actual, ${v.vehiculo_id})">Cobertura</button>
            <button class="chico" onclick="modalQuitar(${fl.id}, ${v.vehiculo_id}, S.actual.vehiculos.find(x => x.vehiculo_id === ${v.vehiculo_id}).dominio)">Sacar de la flota</button></div>` : '<span class="chip">Ya no pertenece</span>'}</td></tr>`).join('')}
      </tbody></table>` : vacio('La flota no tiene vehículos todavía.')}</div>
    <div class="tarjeta tabla-wrap" id="fl-polizas"><h3>Pólizas de la flota</h3>${tablaPolizas(fl.polizas, 'fl-pol')}</div>
    ${tarjetaHistorial(fl.historial)}`;
}

// ══ PÓLIZAS ══
VISTAS.polizas = id => id ? fichaPoliza(id) : listaPolizas();

async function listaPolizas() {
  const F = S.filtros.polizas;
  const companias = await api('/api/companias?incluir_baja=true');
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Pólizas</h2><div class="botones"><button class="primario" onclick="modalPoliza()">Nueva póliza</button></div></div>
    <div class="tarjeta filtros" id="lista-polizas"><input type="search" id="po-q" placeholder="Buscar por número, dominio, asegurado o flota" value="${esc(F.q)}">
      <select id="po-compania">${opcionesSelect(companias.map(c => [c.id, c.nombre]), F.compania_id, 'Todas las compañías')}</select>
      <label class="check"><input type="checkbox" id="po-anuladas" ${F.incluir_anuladas ? 'checked' : ''}> Incluir anuladas</label>
      <div class="chips-filtro ancho" id="po-estados">${[['', 'Todas'], ...Object.entries(ESTADOS_POLIZA).map(([k, [t]]) => [k, t])]
        .map(([k, t]) => `<button type="button" class="chico ${F.estado === k ? 'activo' : ''}" data-estado="${k}">${t}</button>`).join('')}</div></div>
    <div class="tarjeta tabla-wrap" id="po-tabla"></div>`;
  alEscribir($('#po-q'), async q => { F.q = q; await pintarPolizas(); });
  const repintar = () => pintarPolizas().catch(e => avisar(e.message, true));
  $('#po-compania').addEventListener('change', ev => { F.compania_id = ev.target.value; repintar(); });
  $('#po-anuladas').addEventListener('change', ev => { F.incluir_anuladas = ev.target.checked; repintar(); });
  $('#po-estados').addEventListener('click', ev => {
    const b = ev.target.closest('[data-estado]');
    if (!b) return;
    F.estado = b.dataset.estado;
    document.querySelectorAll('#po-estados button').forEach(x => x.classList.toggle('activo', x === b));
    repintar();
  });
  await pintarPolizas();
}

async function pintarPolizas() {
  const n = ++_consulta, F = S.filtros.polizas;
  const ps = await api('/api/polizas' + qs(F));
  if (n !== _consulta || !$('#po-tabla')) return;
  $('#po-tabla').innerHTML = ps.length ? `<p class="sutil chico">${ps.length} póliza${ps.length === 1 ? '' : 's'} · las que vencen más tarde primero</p>${tablaPolizas(ps, null)}`
    : vacio(F.q || F.estado || F.compania_id ? 'Ninguna póliza coincide.' : 'Todavía no hay pólizas: se cargan con <b>Nueva póliza</b> o desde la ficha del vehículo o la flota.');
}

/** Alta, edición y renovación de una póliza. `en`: { vehiculo_id } o { flota_id } para el alta desde una ficha,
 *  { cliente_id } para una personal (desde la ficha del cliente);
 *  { renovar: true } con `p` = la póliza que se renueva (se precargan sus datos; desde = hasta de la anterior).
 *  { volver: ruta }: al guardar se redibuja esa pantalla en vez de abrir la ficha (lo usan Alertas e Inicio). */
async function modalPoliza(p, en = {}) {
  const renovar = !!en.renovar;
  const [companias, vehiculos, flotas, clientes] = await Promise.all([api('/api/companias?incluir_baja=true'),
    renovar ? [] : api('/api/vehiculos?incluir_baja=true'), renovar ? [] : api('/api/flotas?incluir_baja=true'), api('/api/clientes?incluir_baja=true')]);
  const vehiculoId = renovar ? null : p ? p.vehiculo_id : en.vehiculo_id;
  const flotaId = renovar ? null : p ? p.flota_id : en.flota_id;
  // qué cubre al abrir: lo de la póliza que se edita, o lo que dice desde dónde se abrió (vehículo por defecto)
  const cubreAl = p ? p.tipo : flotaId ? 'flota' : en.cliente_id ? 'celular' : 'vehiculo';
  const radio = (valor, texto) => `<label class="check"><input type="radio" name="_cubre" value="${valor}" ${cubreAl === valor ? 'checked' : ''}> ${texto}</label>`;
  const val = k => renovar && ['numero', 'primer_vencimiento', 'notas', 'vigencia_hasta'].includes(k) ? ''
    : renovar && k === 'cliente_id' ? (p.tipo === 'vehiculo' ? '' : p.cliente_id)   // la de un vehículo: el dueño de hoy
    : renovar && k === 'vigencia_desde' ? p.vigencia_hasta
    : !p && k === 'cliente_id' ? en.cliente_id ?? '' : p?.[k] ?? '';
  const cobertura = renovar
    ? `<p class="ancho">Cubre lo mismo que la anterior: ${p.tipo === 'vehiculo' ? `el vehículo <b>${esc(p.dominio)}</b>` : p.tipo === 'flota' ? `la flota <b>${esc(p.flota)}</b>` : BIENES[p.tipo] ? `<b>${cubre(p)}</b>` : 'es una póliza <b>personal</b> del cliente'}.</p>`
    : `<div class="ancho cubre"><span class="sutil">Cubre</span>${radio('vehiculo', 'Un vehículo')}${radio('flota', 'Una flota')}${Object.entries(BIENES).map(([k, b]) => radio(k, 'Un ' + b.nombre.toLowerCase())).join('')}${radio('personal', 'Personal (vida, AP…)')}</div>
      ${cInput('marca', 'Marca del celular', val('marca'), '', 'oculto')}${cInput('modelo', 'Modelo del celular', val('modelo'), '', 'oculto')}
      ${cInput('domicilio', 'Domicilio', val('domicilio'), '', 'ancho oculto')}
      ${cSelect('vehiculo_id', 'Vehículo', activosO(vehiculos, vehiculoId).map(v => [v.id, `${v.dominio} — ${[v.marca, v.modelo].filter(Boolean).join(' ')}${v.cliente ? ' — ' + v.cliente : ''}`]),
        vehiculoId, 'Elegí el vehículo…', '', 'ancho' + (cubreAl === 'vehiculo' ? '' : ' oculto'))}
      ${cSelect('flota_id', 'Flota', activosO(flotas, flotaId, 'activa').map(f => [f.id, `${f.nombre} — ${f.cliente}`]), flotaId, 'Elegí la flota…', '', 'ancho' + (cubreAl === 'flota' ? '' : ' oculto'))}`;
  const f = formModal('f-poliza', renovar ? 'Renovar la póliza ' + esc(p.numero) : p ? 'Editar la póliza ' + esc(p.numero) : 'Nueva póliza', `
    ${cSelect('compania_id', 'Compañía', activosO(companias, val('compania_id'), 'activa').map(c => [c.id, c.nombre]), val('compania_id'), 'Elegí la compañía…', 'required')}
    ${cInput('numero', renovar ? 'Número de la póliza NUEVA' : 'Número de póliza', val('numero'), 'required inputmode="numeric"')}
    ${cobertura}
    ${cSelect('cliente_id', 'Asegurado (titular)', paresClientes(clientes, val('cliente_id')), val('cliente_id'),
      renovar ? 'El dueño actual (por defecto)' : 'El dueño del vehículo o de la flota (por defecto)', '', 'ancho')}
    ${cInput('cobertura', 'Cobertura (en una personal, qué asegura: vida, hogar, AP…)', val('cobertura'), 'list="dl-cobertura"')}${lista('dl-cobertura', SUGERENCIAS.cobertura)}
    ${cInput('zona_riesgo', 'Zona de riesgo', val('zona_riesgo'))}
    ${cInput('vigencia_desde', 'Vigencia desde', val('vigencia_desde'), 'type="date" required')}
    ${cInput('vigencia_hasta', renovar ? 'Vigencia hasta (vacío = mismo plazo que la anterior)' : 'Vigencia hasta (ese día ya no cubre)', val('vigencia_hasta'), 'type="date"' + (renovar ? '' : ' required'))}
    ${cInput('medio_pago', 'Medio de pago', val('medio_pago'), 'list="dl-medio"')}${lista('dl-medio', SUGERENCIAS.medio_pago)}
    ${cInput('cantidad_cuotas', 'Cuotas por refacturación (en cuántas veces se paga: trimestral en 3 = una por mes; en 1 = todo junto)', val('cantidad_cuotas') || 1, 'inputmode="numeric"')}
    ${cSelect('frecuencia_refacturacion', 'Refacturación (cada cuánto se vuelve a facturar)', FRECUENCIAS.filter(([k]) => FRECUENCIAS_ELEGIBLES.includes(k) || k === val('frecuencia_refacturacion')),
      val('frecuencia_refacturacion') || 'mensual', null)}
    ${cInput('primer_vencimiento', 'Vencimiento de la cuota 1', val('primer_vencimiento'), 'type="date"')}
    ${cArea('notas', 'Notas', val('notas'))}`,
  async (d, form) => {
    if (!renovar) {
      const tipo = form.querySelector('[name=_cubre]:checked')?.value;
      if (tipo !== 'vehiculo') d.vehiculo_id = '';
      if (tipo !== 'flota') d.flota_id = '';
      d.bien = BIENES[tipo] ? tipo : '';
    }
    delete d._cubre;
    let r;
    if (renovar) r = await api(`/api/polizas/${p.id}/renovar`, { metodo: 'POST', datos: d });
    else r = await api(p ? '/api/polizas/' + p.id : '/api/polizas', { metodo: p ? 'PUT' : 'POST', datos: d });
    cerrarModal(); avisar(renovar ? 'Renovación cargada: es una póliza nueva, encadenada a la anterior.' : p ? 'Póliza actualizada.' : 'Póliza cargada.');
    if (en.volver) refrescar(en.volver); else irA('polizas/' + r.id);
  }, renovar ? 'Renovar' : 'Guardar', renovar ? '<p class="sutil">Se precargaron los datos de la anterior. La anterior no se toca: queda en la cadena de renovaciones.</p>' : '');
  f.dataset.modo = renovar ? 'renovar' : p ? 'editar' : 'alta';
  // en una personal o un bien no hay dueño de quien deducir el asegurado: se pide, y el texto "por defecto" ya no aplica
  const segunCubre = () => {
    const tipo = f.querySelector('[name=_cubre]:checked').value;
    const delCliente = tipo !== 'vehiculo' && tipo !== 'flota';
    f.elements.vehiculo_id.closest('label').classList.toggle('oculto', tipo !== 'vehiculo');
    f.elements.flota_id.closest('label').classList.toggle('oculto', tipo !== 'flota');
    const pide = Object.fromEntries(BIENES[tipo]?.datos ?? []);
    for (const k of ['marca', 'modelo', 'domicilio']) {
      f.elements[k].closest('label').classList.toggle('oculto', !(k in pide));
      f.elements[k].required = k in pide;
      if (k in pide) f.elements[k].closest('label').firstChild.textContent = pide[k] + ' ';
    }
    f.elements.cliente_id.required = delCliente;
    // en una personal el cliente CONTRATA la póliza, pero puede no estar entre las personas que asegura
    f.elements.cliente_id.closest('label').firstChild.textContent = tipo === 'personal' ? 'Titular (contrata la póliza) ' : 'Asegurado (titular) ';
    f.elements.cliente_id.options[0].textContent = delCliente ? 'Elegí el cliente…' : 'El dueño del vehículo o de la flota (por defecto)';
  };
  if (!renovar) { f.querySelectorAll('[name=_cubre]').forEach(r => r.addEventListener('change', segunCubre)); segunCubre(); }
}

/** Las personas que asegura una póliza personal: la lista y, abajo, el renglón para cargar otra (un tercero con
 *  nombre y DNI opcional; si el DNI es de un cliente cargado, queda como ese cliente). Cada cambio se guarda al toque. */
function tarjetaAsegurados(p) {
  const editable = !p.anulada;
  const titularEsta = p.asegurados.some(a => a.cliente_id === p.cliente_id);
  return `<div class="tarjeta tabla-wrap" id="po-asegurados">${titulo('Personas aseguradas', editable && !titularEsta
      ? `<button class="chico" onclick="agregarAsegurado(${p.id}, { cliente_id: ${p.cliente_id} })">Agregar también al titular</button>` : '')}
    <p class="sutil chico">A quiénes cubre la póliza. El titular (${esc(p.cliente)}) la contrata, pero no está asegurado salvo que figure en esta lista.</p>
    ${p.asegurados.length ? '' : '<p class="sutil">Todavía no hay personas cargadas.</p>'}
    <table class="lista-editable"><thead><tr><th>Nombre</th><th>DNI</th><th></th></tr></thead>
      <tbody>${p.asegurados.map(a => `<tr><td>${a.cliente_id ? enlaceCliente(a.cliente_id, a.nombre) : esc(a.nombre)}
          ${a.cliente_id === p.cliente_id ? ' <span class="chip">Titular</span>' : a.cliente_id ? ' <span class="chip">Cliente</span>' : ''}</td>
        <td>${esc(a.documento)}</td>
        <td>${editable ? `<button type="button" class="chico peligro" onclick="hacer('/api/polizas/${p.id}/asegurados/${a.id}', { metodo: 'DELETE', pregunta: '¿Quitar a esta persona de la póliza? Queda registrado en el historial.', listo: 'Persona quitada.' })">Quitar</button>` : ''}</td></tr>`).join('')}</tbody>
      ${editable ? `<tfoot><tr><td><input id="as-nombre" placeholder="Nombre y apellido" onkeydown="if (event.key === 'Enter') agregarAsegurado(${p.id})"></td>
        <td><input id="as-documento" placeholder="DNI (opcional)" inputmode="numeric" onkeydown="if (event.key === 'Enter') agregarAsegurado(${p.id})"></td>
        <td><button type="button" class="chico" onclick="agregarAsegurado(${p.id})">Agregar</button></td></tr></tfoot>` : ''}</table></div>`;
}
function agregarAsegurado(polizaId, datos) {
  datos ??= { nombre: $('#as-nombre').value, documento: $('#as-documento').value };
  return hacer(`/api/polizas/${polizaId}/asegurados`, { datos, listo: 'Persona agregada.' }).then(() => $('#as-nombre')?.focus());
}

function modalAnular(p) {
  formModal('f-anular', 'Anular la póliza ' + esc(p.numero), cArea('motivo', 'Motivo de la anulación', '', 'required'),
    async d => {
      await api(`/api/polizas/${p.id}/anular`, { metodo: 'POST', datos: d });
      cerrarModal(); avisar('Póliza anulada.'); irA('polizas/' + p.id);
    }, 'Anular', '<p>La póliza anulada deja de cubrir y ya no se modifica. No se borra: queda registrada con su motivo.</p>');
}

/** Registrar el pago de la próxima cuota. `p` es la FICHA de la póliza (GET /api/polizas/{id}); si trae
 *  proximo_vencimiento_sugerido (lo calcula el servidor), se precarga en el campo, que sigue siendo editable.
 *  { volver: ruta }: al guardar se redibuja esa pantalla (Alertas, Inicio) en vez de la ficha de la póliza. */
function modalPago(p, { volver } = {}) {
  const ultima = p.proxima_cuota === p.total_cuotas;
  const frec = FRECUENCIAS.find(([k]) => k === p.frecuencia_refacturacion);
  const sugerido = p.proximo_vencimiento_sugerido || '';
  const conFrecuencia = p.frecuencia_refacturacion && p.frecuencia_refacturacion !== 'ninguna';
  formModal('f-pago', `Registrar pago · ${esc(p.cuota_texto)}`, `
    ${cInput('fecha_pago', 'Fecha de pago', hoyISO(), 'type="date" required')}
    ${ultima ? '<p class="ancho sutil">Es la última cuota: no hay próximo vencimiento.</p>'
      : cInput('nuevo_vencimiento', `Vencimiento de la cuota ${p.proxima_cuota + 1}`, sugerido, 'type="date"')
        + `<p class="ancho sutil chico">${sugerido ? 'Precargado con el que sugiere el sistema; cambialo si la compañía dice otra fecha.'
          : conFrecuencia ? `Si lo dejás vacío se calcula solo: el vencimiento pagado más la refacturación (${esc(frec ? frec[1].toLowerCase() : p.frecuencia_refacturacion)}).`
          : 'Obligatorio: la póliza no tiene frecuencia de refacturación para calcularlo.'}</p>`}
    ${cArea('notas', 'Notas (opcional)', '')}`,
  async d => {
    await api(`/api/polizas/${p.id}/pagos`, { metodo: 'POST', datos: d });
    cerrarModal(); avisar('Pago registrado.');
    if (volver) refrescar(volver); else irA('polizas/' + p.id);
  }, 'Registrar pago', `<p>Póliza <b>${esc(p.numero)}</b> (${esc(p.compania)})${p.vencimiento_cuota ? ` · la cuota ${p.proxima_cuota} vence el <b>${fecha(p.vencimiento_cuota)}</b>` : ''}.</p>`);
}

async function subirAdjuntoPoliza(polizaId, input) {
  try {
    await subirArchivo(`/api/polizas/${polizaId}/adjunto`, input.files[0]);
    avisar('Póliza original guardada.'); irA('polizas/' + polizaId);
  } catch (e) { avisar(e.message, true); input.value = ''; }
}

/** La campanita de la tarjeta Cuotas: prende o apaga los avisos de vencimiento de cuota de esta póliza. */
const botonCampana = p => `<button class="chico campana${p.avisar_cuotas ? ' prendida' : ''}" id="po-campana" aria-pressed="${p.avisar_cuotas ? 'true' : 'false'}"
  title="${p.avisar_cuotas ? 'Apagar' : 'Prender'} los avisos de vencimiento de cuota de esta póliza"
  onclick="hacer('/api/polizas/${p.id}/avisar-cuotas', { datos: { activo: ${!p.avisar_cuotas} }, listo: '${p.avisar_cuotas ? 'Avisos de cuota apagados.' : 'Avisos de cuota prendidos.'}' })"><span aria-hidden="true">${p.avisar_cuotas ? '🔔' : '🔕'}</span> Avisos de cuota: ${p.avisar_cuotas ? 'prendidos' : 'apagados'}</button>`;
/** "3 cuotas por refacturación, una por mes · 12 en la vigencia" (o, con el criterio viejo, "6 cuotas"). */
function planDePagos(p) {
  const n = p.cantidad_cuotas, s = n === 1 ? '' : 's';
  if (!p.cuotas_por_periodo) return `${miles(n)} cuota${s}`;
  const cada = p.espaciado_cuotas === 1 ? 'una por mes' : `una cada ${p.espaciado_cuotas} meses`;
  return `${miles(n)} cuota${s} por refacturación (${n === 1 ? (p.espaciado_cuotas === 1 ? 'una por mes' : 'todo junto') : cada}) · ${miles(p.total_cuotas)} en la vigencia`;
}
/** Modo "solo la refacturación": cuándo toca refacturar (las fechas las calcula el servidor desde la cuota 1). */
function textoRefacturacion(p, frec) {
  const meses = MESES_FRECUENCIA[p.frecuencia_refacturacion];
  if (meses < 2) return `<p class="numero-mediano">${esc(frec ? frec[1] : p.frecuencia_refacturacion)}</p>
    <p>${p.frecuencia_refacturacion === 'mensual' ? 'La refacturación mensual es automática: no hace falta avisar.' : 'Sin refacturación: no hay nada que avisar.'}
      Para que avise, elegí otra refacturación con <b>Editar</b>.</p>`;
  const despues = p.refacturaciones.filter(f => f > p.proxima_refacturacion);
  return `<p class="numero-mediano">Refacturación ${esc(frec ? frec[1].toLowerCase() : p.frecuencia_refacturacion)}</p>
    <p class="sutil chico">Cada ${meses} meses hay que pasarle al cliente la cuponera del período siguiente. Se cuenta desde ${p.primer_vencimiento ? 'la cuota 1' : 'el inicio de la vigencia'} (${fecha(p.primer_vencimiento || p.vigencia_desde)}).</p>
    ${p.proxima_refacturacion ? `<p>Próxima refacturación: <b>${fecha(p.proxima_refacturacion)}</b>${despues.length ? `<br><span class="sutil chico">Después: ${despues.map(fecha).join(', ')}</span>` : ''}</p>`
      : '<p>No quedan refacturaciones antes del fin de la vigencia: lo que sigue es renovar.</p>'}`;
}
async function fichaPoliza(id) {
  const p = S.actual = await api('/api/polizas/' + id);
  const soloUltima = !p.anulada && p.avisar_cuotas && p.modo_aviso_cuotas === 'ultima';   // solo aviso: no se cargan pagos
  const frec = FRECUENCIAS.find(([k]) => k === p.frecuencia_refacturacion);
  const idx = p.cadena.findIndex(x => x.id === p.id);
  $('#vista').innerHTML = `
    <div class="encabezado" id="ficha-poliza"><div>${miga('polizas', 'Pólizas')}<h2>Póliza ${esc(p.numero)} <span class="sutil">${esc(p.compania)}</span> ${chipEstado(p.estado, p.dias_para_vencer)}</h2></div>
      <div class="botones">
        ${p.anulada ? '' : '<button onclick="modalPoliza(S.actual)">Editar</button>'}
        ${p.anulada || p.renovada_por_id ? '' : `<button class="primario" onclick="modalPoliza(S.actual, { renovar: true })">Renovar</button>`}
        ${p.anulada ? '' : '<button class="peligro" onclick="modalAnular(S.actual)">Anular</button>'}
        ${p.anulada ? soloAdmin(`<button onclick="hacer('/api/polizas/${p.id}/desanular', { pregunta: '¿Desanular esta póliza? Vuelve a cubrir, si no choca con otra cargada mientras tanto.', listo: 'Póliza desanulada.' })">Desanular</button>`) : ''}
        ${soloAdmin(`<button class="peligro" onclick="hacer('/api/polizas/${p.id}', { metodo: 'DELETE', pregunta: '¿Eliminar esta póliza? Es solo para una cargada por error, sin pagos ni renovación.', listo: 'Póliza eliminada.', ir: 'polizas' })">Eliminar</button>`)}</div></div>
    ${p.anulada ? `<div class="tarjeta aviso-rojo"><b>Anulada.</b> Motivo: ${esc(p.motivo_anulacion)}</div>` : ''}
    <div class="tarjeta" id="po-datos"><h3>Datos</h3>${datos([['Compañía', `<a onclick="irA('companias/${p.compania_id}')">${esc(p.compania)}</a>`], ['Número', `<b>${esc(p.numero)}</b>`],
      [p.tipo === 'personal' ? 'Titular' : 'Asegurado', enlaceCliente(p.cliente_id, p.cliente)], ['Cubre', cubre(p)], ...(BIENES[p.tipo]?.datos ?? []).map(([k, t]) => [t, esc(p[k])]), ['Cobertura', esc(p.cobertura)], ['Zona de riesgo', esc(p.zona_riesgo)],
      ['Vigencia desde', fecha(p.vigencia_desde)], ['Vigencia hasta', fecha(p.vigencia_hasta)], ['Medio de pago', esc(p.medio_pago)],
      ['Plan de pagos', planDePagos(p)], ['Refacturación', esc(frec ? frec[1] : p.frecuencia_refacturacion)],
      ['Vencimiento de la cuota 1', fecha(p.primer_vencimiento)]])}${auditoria(p)}</div>
    ${tarjetaNotas('po-notas', p.notas, p.anulada ? '' : 'modalPoliza(S.actual)')}
    <div class="grilla">
      <div class="tarjeta" id="po-cuotas">${titulo('Cuotas', (p.anulada ? '' : botonCampana(p)) + (!p.anulada && !soloUltima && p.proxima_cuota != null ? '<button class="chico primario" onclick="modalPago(S.actual)">Registrar pago</button>' : ''))}
        ${p.anulada ? '' : `<div id="po-avisos-cuota">${p.avisar_cuotas ? `<label class="modo-aviso">Avisar
            <select id="po-modo-aviso" onchange="hacer('/api/polizas/${p.id}/avisar-cuotas', { datos: { modo: this.value }, listo: 'Modo de aviso guardado.' })">
              <option value="todas" ${p.modo_aviso_cuotas === 'todas' ? 'selected' : ''}>todas las cuotas (con pagos)</option>
              <option value="ultima" ${p.modo_aviso_cuotas === 'ultima' ? 'selected' : ''}>solo la refacturación (sin pagos)</option>
            </select></label>
          <p class="sutil chico">${p.modo_aviso_cuotas === 'ultima'
            ? 'Solo un aviso, <b>sin cargar pagos</b>: cada vez que hay que <b>refacturar</b> (pasarle al cliente la cuponera del período siguiente) aparece en Alertas, en el mail y en el Cronograma.'
            : 'El vencimiento de <b>cada cuota</b> aparece en Alertas, en el mail y en el Cronograma.'}</p>`
          : '<p class="sutil chico">Avisos de cuota <b>apagados</b>: sus vencimientos no aparecen en Alertas, ni en el mail ni en el Cronograma. Se prenden con la campanita.</p>'}</div>`}
        ${soloUltima ? textoRefacturacion(p, frec)
        : `<p class="numero-mediano">${esc(p.cuota_texto) || nada}</p>
        ${p.vencimiento_cuota ? `<p>Próximo vencimiento: <b>${fecha(p.vencimiento_cuota)}</b></p>` : ''}`}
        ${soloUltima && !p.pagos.length ? '' : p.pagos.length ? `<div class="tabla-wrap"><table><thead><tr><th>Cuota</th><th>Pagada el</th><th>Vencía</th><th>Próximo venc.</th><th>Notas</th><th>Cargó</th></tr></thead><tbody>
          ${p.pagos.map(x => `<tr><td><b>${x.numero_cuota} de ${p.total_cuotas}</b></td><td>${fecha(x.fecha_pago)}</td><td>${fecha(x.vencimiento_pagado)}</td>
            <td>${fecha(x.nuevo_vencimiento)}</td><td>${nota(x.notas)}</td><td class="sutil chico">${esc(x.creado_por)}</td></tr>`).join('')}</tbody></table></div>
          ${soloAdmin(`<button class="chico peligro" onclick="hacer('/api/polizas/${p.id}/pagos/ultimo', { metodo: 'DELETE', pregunta: '¿Borrar el último pago? Es para corregir uno cargado por error; queda en el historial.', listo: 'Último pago borrado.' })">Borrar el último pago</button>`)}`
          : '<p class="sutil">Sin pagos registrados.</p>'}</div>
      <div class="tarjeta" id="po-cadena"><h3>Renovaciones</h3>
        ${p.cadena.length > 1 ? p.cadena.map((x, i) => `<div class="item ${x.id === p.id ? 'actual' : ''}"><span>
            <span class="sutil chico">${i < idx ? 'Anterior' : i > idx ? 'Renovación' : 'Esta póliza'}</span><br>
            ${x.id === p.id ? `<b>${esc(x.numero)}</b>` : `<a onclick="irA('polizas/${x.id}')"><b>${esc(x.numero)}</b></a>`} · ${esc(x.compania)} · ${fecha(x.vigencia_desde)} – ${fecha(x.vigencia_hasta)}</span>
            ${chipEstado(x.estado)}</div>`).join('') : '<p class="sutil">No renueva a otra ni fue renovada todavía.</p>'}</div>
    </div>
    <div class="grilla">
      ${p.tipo === 'personal' ? tarjetaAsegurados(p) : p.tipo !== 'vehiculo' && p.tipo !== 'flota' ? '' : `<div class="tarjeta tabla-wrap" id="po-cubiertos"><h3>Vehículos cubiertos</h3>${p.vehiculos_cubiertos.length ? `<table><thead><tr><th>Dominio</th><th>Cobertura</th><th>Desde</th><th>Hasta</th></tr></thead><tbody>
        ${p.vehiculos_cubiertos.map(v => `<tr><td>${enlaceVehiculo(v.vehiculo_id, v.dominio)}</td><td>${esc(v.cobertura) || nada}</td><td>${fecha(v.desde)}</td><td>${fecha(v.hasta)}</td></tr>`).join('')}</tbody></table>`
        : vacio(p.flota_id ? 'La flota no tuvo vehículos durante la vigencia.' : 'Sin vehículos.')}</div>`}
      <div class="tarjeta" id="po-adjunto">${titulo('Póliza original', p.adjunto && !p.anulada ? `<button class="chico peligro" onclick="hacer('/api/poliza-adjuntos/${p.adjunto.id}/baja', { pregunta: '¿Dar de baja el archivo adjunto? No se borra: queda entre los anteriores.', listo: 'Adjunto dado de baja.' })">Dar de baja</button>` : '')}
        ${p.adjunto ? verAdjunto(p.adjunto) : '<p class="sutil">Sin la póliza original adjunta.</p>'}
        <label class="subir"><input type="file" accept=".jpg,.jpeg,.png,.pdf" onchange="subirAdjuntoPoliza(${p.id}, this)"><span class="boton-falso">${p.adjunto ? 'Reemplazar' : 'Subir la póliza'} (JPG, PNG o PDF)</span></label>
        ${adjuntosAnteriores('po-adj', p.adjuntos_anteriores, ADJ_POLIZA)}</div>
    </div>
    ${tarjetaHistorial(p.historial)}`;
  cargarImagenes($('#vista'));
}

// ══ COMPAÑÍAS ══ (verlas: cualquiera; manejarlas: solo administrador)
VISTAS.companias = id => id ? fichaCompania(id) : listaCompanias();

async function listaCompanias() {
  const cs = await api('/api/companias?incluir_baja=true');
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Compañías</h2><div class="botones">${soloAdmin('<button class="primario" onclick="modalCompania()">Nueva compañía</button>')}</div></div>
    <div class="tarjeta tabla-wrap" id="lista-companias">${cs.length ? `${casillaOcultos('companias', cs.filter(c => !c.activa).length)}<table ${tablaOcultos('companias')}>
      <thead><tr><th>Compañía</th><th>CUIT</th><th>Código de productor</th><th>Teléfono de siniestros</th><th>Pólizas</th>${cs.some(c => c.notas) ? '<th>Notas</th>' : ''}<th>Estado</th></tr></thead><tbody>
      ${cs.map(c => `<tr class="${c.activa ? '' : 'baja'}"><td><a onclick="irA('companias/${c.id}')"><b>${esc(c.nombre)}</b></a></td><td>${esc(c.cuit)}</td>
        <td>${esc(c.codigo_productor)}</td><td>${esc(c.telefono_siniestros)}</td><td>${miles(c.polizas)}</td>${cs.some(c => c.notas) ? `<td>${nota(c.notas)}</td>` : ''}
        <td>${c.activa ? '<span class="chip verde">Activa</span>' : '<span class="chip rojo">De baja</span>'}</td></tr>`).join('')}
    </tbody></table>` : vacio('No hay compañías cargadas.')}</div>`;
}

function modalCompania(c) {
  formModal('f-compania', c ? 'Editar ' + esc(c.nombre) : 'Nueva compañía', `
    ${cInput('nombre', 'Nombre', c?.nombre, 'required', 'ancho')}
    ${cInput('cuit', 'CUIT (11 dígitos)', c?.cuit, 'inputmode="numeric"')}
    ${cInput('codigo_productor', 'Código de productor', c?.codigo_productor)}
    ${cInput('telefono_siniestros', 'Teléfono de siniestros / auxilio', c?.telefono_siniestros)}
    ${cInput('telefono', 'Teléfono de contacto', c?.telefono)}
    ${cInput('mail', 'Mail', c?.mail, 'inputmode="email"')}
    ${cInput('web', 'Web / portal', c?.web)}
    ${cArea('notas', 'Notas', c?.notas)}`,
  async d => {
    const r = await api(c ? '/api/companias/' + c.id : '/api/companias', { metodo: c ? 'PUT' : 'POST', datos: d });
    cerrarModal(); avisar(c ? 'Compañía actualizada.' : 'Compañía cargada.'); irA('companias/' + r.id);
  });
}

async function fichaCompania(id) {
  const c = S.actual = await api('/api/companias/' + id);
  $('#vista').innerHTML = `
    <div class="encabezado" id="ficha-compania"><div>${miga('companias', 'Compañías')}<h2>${esc(c.nombre)}${chipBaja(c.activa, 'De baja')}</h2></div>
      <div class="botones">${soloAdmin(`<button onclick="modalCompania(S.actual)">Editar</button>
        <button class="${c.activa ? 'peligro' : ''}" onclick="hacer('/api/companias/${c.id}/${c.activa ? 'baja' : 'alta'}', { listo: '${c.activa ? 'Compañía dada de baja.' : 'Compañía reactivada.'}' })">${c.activa ? 'Dar de baja' : 'Reactivar'}</button>
        <button class="peligro" onclick="hacer('/api/companias/${c.id}', { metodo: 'DELETE', pregunta: '¿Eliminar esta compañía? Solo se puede si no tiene pólizas.', listo: 'Compañía eliminada.', ir: 'companias' })">Eliminar</button>`)}</div></div>
    <div class="tarjeta" id="co-datos"><h3>Datos</h3>${datos([['CUIT', esc(c.cuit)], ['Código de productor', esc(c.codigo_productor)],
      ['Teléfono de siniestros', esc(c.telefono_siniestros)], ['Teléfono', esc(c.telefono)], ['Mail', esc(c.mail)], ['Web / portal', esc(c.web)]])}${auditoria(c)}</div>
    ${tarjetaNotas('co-notas', c.notas, S.usuario?.es_admin ? 'modalCompania(S.actual)' : '')}
    <div class="tarjeta tabla-wrap" id="co-dominios"><h3>Dominios asegurados hoy (${c.dominios_asegurados.length})</h3>
      ${c.dominios_asegurados.length ? `<table><thead><tr><th>Dominio</th><th>Póliza</th><th>Flota</th><th>Hasta</th></tr></thead><tbody>
        ${c.dominios_asegurados.map(d => `<tr><td>${enlaceVehiculo(d.vehiculo_id, d.dominio)}</td><td><a onclick="irA('polizas/${d.poliza_id}')">${esc(d.numero)}</a></td>
          <td>${esc(d.flota)}</td><td>${fecha(d.hasta)}</td></tr>`).join('')}</tbody></table>` : vacio('Ningún dominio asegurado hoy con esta compañía.')}</div>
    <div class="tarjeta tabla-wrap" id="co-polizas"><h3>Pólizas</h3>${tablaPolizas(c.polizas, 'co-pol')}</div>
    ${tarjetaHistorial(c.historial)}`;
}

// ══════════════════ ALERTAS, CRONOGRAMA, DOCUMENTACIÓN Y CONFIGURACIÓN DEL MAIL ══════════════════
// Niveles (con el ritmo aparece/rojo de Opciones), cuotas estimadas y estados los calcula el servidor: acá se agrupan, se pintan y se
// enlazan. Las acciones (pagar, renovar) reusan los mismos modales de las fichas, con { volver } para redibujar
// la pantalla desde la que se abrieron.

const TIPOS_ALERTA = { vigencia: ['Fin de vigencia', 'azul'], cuota: ['Cuota / refacturación', 'ambar'],
  documentacion: ['Documentación', 'violeta'], sin_seguro: ['Sin seguro', 'rojo'] };
// rojo = urgente (faltan urgente_<tipo> días o menos, Opciones); vencida va en rojo también, con el fondo marcado
const NIVELES_ALERTA = [['vencida', 'Vencidas', 'rojo'], ['urgente', 'Urgentes', 'rojo'], ['proxima', 'Próximas', 'azul']];
const ESTADOS_DOC = { vigente: ['Vigente', 'verde'], por_vencer: ['Por vencer', 'ambar'], vencido: ['Vencido', 'rojo'],
  renovado: ['Renovado', ''], baja: ['De baja', ''] };
const APLICA_A = [['vehiculo', 'Vehículos'], ['cliente', 'Clientes (personas)'], ['ambos', 'Vehículos y clientes']];
const DIAS_SEMANA = [['lunes', 'Lunes'], ['martes', 'Martes'], ['miercoles', 'Miércoles'], ['jueves', 'Jueves'], ['viernes', 'Viernes'],
  ['sabado', 'Sábado'], ['domingo', 'Domingo']];
const SEGURIDAD_SMTP = [['tls', 'STARTTLS (TLS, puerto 587)'], ['ssl', 'SSL (puerto 465)'], ['ninguna', 'Ninguna']];
S.filtros.alertas = { tipo: '' };
S.filtros.documentos = { tipo_id: '', estado: '' };

const cuandoDias = dias => dias == null ? '' : dias === 0 ? 'hoy' : dias > 0 ? `en ${dias} día${dias === 1 ? '' : 's'}` : `hace ${-dias} día${dias === -1 ? '' : 's'}`;
const mayuscula = t => t.charAt(0).toUpperCase() + t.slice(1);

/** A qué ficha lleva una alerta o un evento del cronograma: la póliza; un documento o un "sin seguro", su dueño. */
function destino(x) {
  if (x.poliza_id) return 'polizas/' + Number(x.poliza_id);
  if (x.vehiculo_id) return 'vehiculos/' + Number(x.vehiculo_id);
  if (x.cliente_id) return 'clientes/' + Number(x.cliente_id);
  return 'alertas';
}

// ══ ALERTAS ══
function listaAlertas(alertas) { return `<div class="alertas">${alertas.map(filaAlerta).join('')}</div>`; }

function filaAlerta(a) {
  const [t, c] = TIPOS_ALERTA[a.tipo] || [a.tipo, ''];
  const enlaces = [a.vehiculo_id && a.dominio ? enlaceVehiculo(a.vehiculo_id, a.dominio) : '', a.cliente_id ? enlaceCliente(a.cliente_id, a.cliente) : '']
    .filter(Boolean).join(' · ');
  const accion = {
    cuota: a.solo_aviso ? '' : `<button class="chico primario" onclick="pagarDesdeAlerta(${Number(a.poliza_id)})">Cargar pago</button>`,
    vigencia: `<button class="chico primario" onclick="renovarDesdeAlerta(${Number(a.poliza_id)})">Renovar</button>`,
    documentacion: `<button class="chico primario" onclick="renovarDocumento(${Number(a.documento_id)})">Renovar documento</button>`,
    sin_seguro: `<button class="chico" onclick="modalPoliza(null, { vehiculo_id: ${Number(a.vehiculo_id)}, volver: aqui() })">Nueva póliza</button>`,
  }[a.tipo] || '';
  return `<div class="alerta nivel-${esc(a.nivel)}">
    <div class="alerta-fecha">${a.fecha ? `<b>${fecha(a.fecha)}</b>` : nada}<span class="sutil chico">${cuandoDias(a.dias)}</span></div>
    <div class="alerta-cuerpo"><span class="chip ${c}">${esc(t)}</span>${a.aviso != null ? ` <span class="sutil chico" title="El ritmo de este tipo de alerta (Opciones)">aparece ${Number(a.aviso)} días antes · en rojo desde ${Number(a.urgente_desde)}</span>` : ''}
      <div><a onclick="irA('${destino(a)}')">${esc(a.texto)}</a></div>${enlaces ? `<div class="sutil chico">${enlaces}</div>` : ''}</div>
    <div class="botones">${accion}</div></div>`;
}

/** "Cargar pago" desde una alerta: el MISMO modal de la ficha de la póliza; al guardar se redibuja esta pantalla. */
async function pagarDesdeAlerta(polizaId) {
  try {
    const p = await api('/api/polizas/' + polizaId);
    if (p.anulada || p.proxima_cuota == null) return avisar('Esta póliza ya no tiene cuotas por pagar.', true);
    modalPago(p, { volver: aqui() });
  } catch (e) { avisar(e.message, true); }
}
/** "Renovar" desde una alerta: el mismo modal de renovación de la ficha. */
async function renovarDesdeAlerta(polizaId) {
  try {
    const p = await api('/api/polizas/' + polizaId);
    if (p.anulada || p.renovada_por_id) return avisar('Esta póliza ya fue renovada o está anulada.', true);
    await modalPoliza(p, { renovar: true, volver: aqui() });
  } catch (e) { avisar(e.message, true); }
}

VISTAS.alertas = async () => {
  const F = S.filtros.alertas;
  const todas = await api('/api/alertas');   // todas: los números de cada filtro salen de la misma respuesta
  const al = F.tipo ? todas.filter(a => a.tipo === F.tipo) : todas;
  const cuenta = t => todas.filter(a => !t || a.tipo === t).length;
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Alertas</h2><div class="botones"><button onclick="irA('cronograma')">Ver el cronograma</button>
      <button onclick="irA('documentacion')">Toda la documentación</button></div></div>
    <p class="sutil">Lo que vence hoy, pronto o ya venció, con la anticipación que dicen las Opciones. Cada alerta lleva a su ficha, y desde acá
      mismo se carga el pago, la renovación o el documento nuevo: la alerta se resuelve sola.</p>
    <div class="tarjeta filtros" id="al-filtros"><div class="chips-filtro" id="al-tipos">${[['', 'Todas'], ...Object.entries(TIPOS_ALERTA).map(([k, [t]]) => [k, t])]
      .map(([k, t]) => `<button type="button" class="chico ${F.tipo === k ? 'activo' : ''}" data-tipo="${k}">${t} (${cuenta(k)})</button>`).join('')}</div></div>
    ${al.length ? NIVELES_ALERTA.map(([n, t, c]) => {
      const grupo = al.filter(a => a.nivel === n);
      return grupo.length ? `<div class="tarjeta" id="al-${n}"><h3><span class="chip ${c}">${t}</span> <span class="sutil">${grupo.length}</span></h3>${listaAlertas(grupo)}</div>` : '';
    }).join('') : `<div class="tarjeta">${vacio(F.tipo ? 'No hay alertas de este tipo.' : 'No hay nada por vencer: todo al día.')}</div>`}`;
  $('#al-tipos').addEventListener('click', ev => {
    const b = ev.target.closest('[data-tipo]');
    if (b) { F.tipo = b.dataset.tipo; refrescar(); }
  });
};

// ══ DOCUMENTACIÓN ══ (en las fichas de vehículo y cliente, y el listado general en su pestaña)
/** Los documentos de un dueño con su historial: renovados y de baja quedan ocultos tras "Ver ocultos". */
const documentosDe = dueno => api('/api/documentos' + qs({ ...dueno, incluir_baja: true, incluir_renovados: true }));
const docOculto = d => d.estado === 'renovado' || d.estado === 'baja';

function chipDoc(d) {
  const [t, c] = ESTADOS_DOC[d.estado] || [d.estado, ''];
  const dias = d.dias_para_vencer;
  const nota = dias == null || docOculto(d) ? '' : dias === 0 ? 'vence hoy' : dias > 0 ? `faltan ${dias} día${dias === 1 ? '' : 's'}` : `hace ${-dias} día${dias === -1 ? '' : 's'}`;
  return `<span class="chip ${c}">${esc(t)}</span>${nota ? ` <span class="sutil chico">${nota}</span>` : ''}`;
}

/** El número del documento; los cargados antes de que existiera el campo vienen vacíos y se marcan. */
const numeroDoc = d => d.numero ? `<b>${esc(d.numero)}</b>`
  : '<span class="chip ambar" title="Se cargó antes de que existiera el número: se pide al corregirlo o renovarlo">sin número</span>';
/** "VTV n.º 123" (o solo el tipo, en los viejos sin número). */
const nombreDoc = d => `${esc(d.tipo)}${d.numero ? ' n.º ' + esc(d.numero) : ''}`;

function accionesDoc(d) {
  const id = Number(d.id);
  const detalle = `<button class="chico" onclick="verDocumento(${id})">Detalle</button>`;
  const eliminar = soloAdmin(`<button class="chico peligro" onclick="hacer('/api/documentos/${id}', { metodo: 'DELETE', pregunta: '¿Eliminar este documento? Es solo para uno cargado por error. Si era la renovación de otro, ese vuelve a ser el actual. Sus fotos se borran con él.', listo: 'Documento eliminado.' })">Eliminar</button>`);
  if (d.estado === 'renovado') return detalle;
  if (d.estado === 'baja') return `${detalle}<button class="chico" onclick="hacer('/api/documentos/${id}/alta', { listo: 'Documento reactivado.' })">Reactivar</button>${eliminar}`;
  return `<button class="chico primario" onclick="renovarDocumento(${id})">Renovar</button>
    <button class="chico" onclick="editarDocumento(${id})">Editar</button>${detalle}
    <button class="chico peligro" onclick="hacer('/api/documentos/${id}/baja', { pregunta: '¿Dar de baja este documento? Deja de avisar, pero no se borra.', listo: 'Documento dado de baja.' })">Dar de baja</button>${eliminar}`;
}

/** Tabla de documentos. Con `clave`, renovados y de baja quedan ocultos (y al final). conTitular: columna "De". */
function tablaDocumentos(docs, clave, { conTitular = false } = {}) {
  const ocultos = docs.filter(docOculto).length;
  const orden = clave ? [...docs.filter(d => !docOculto(d)), ...docs.filter(docOculto)] : docs;
  return `${clave && ocultos ? casillaOcultos(clave, ocultos) : ''}<table ${clave ? tablaOcultos(clave) : ''}><thead><tr><th>Documento</th><th>Número</th>
    ${conTitular ? '<th>De</th>' : ''}<th>Vence</th><th>Estado</th><th>Foto</th><th>Notas</th><th></th></tr></thead><tbody>
    ${orden.map(d => `<tr class="${clave && docOculto(d) ? 'baja' : ''}"><td><b>${esc(d.tipo)}</b></td><td>${numeroDoc(d)}</td>
      ${conTitular ? `<td>${d.vehiculo_id ? enlaceVehiculo(d.vehiculo_id, d.dominio) : enlaceCliente(d.cliente_id, d.cliente)}</td>` : ''}
      <td>${fecha(d.vencimiento)}</td><td>${chipDoc(d)}</td><td>${d.foto ? verAdjuntoChico(d.foto, FOTO_DOC, 'Foto') : nada}</td>
      <td>${nota(d.notas)}</td><td><div class="botones">${accionesDoc(d)}</div></td></tr>`).join('')}
  </tbody></table>`;
}

/** La tarjeta "Documentación" de la ficha de un vehículo o un cliente. `dueno`: { vehiculo_id } o { cliente_id }. */
function tarjetaDocumentos(id, docs, dueno, activo) {
  const js = dueno.vehiculo_id ? `{ vehiculo_id: ${Number(dueno.vehiculo_id)} }` : `{ cliente_id: ${Number(dueno.cliente_id)} }`;
  return `<div class="tarjeta tabla-wrap" id="${id}">${titulo('Documentación', activo ? `<button class="chico" onclick="nuevoDocumento(${js})">Nuevo documento</button>` : '')}
    ${docs.length ? tablaDocumentos(docs, id) : vacio(dueno.vehiculo_id ? 'Sin documentación cargada (VTV, oblea GNC, cédulas…).' : 'Sin documentación cargada (licencia de conducir…).')}
    <p class="sutil chico">El vencimiento es el último día válido. <b>Renovar</b> carga el documento nuevo (con su número) y deja el anterior en el historial (Ver ocultos). <b>Detalle</b>: la foto, las renovaciones y el historial.</p></div>`;
}

/** Los tipos que se ofrecen para un dueño: activos (o el que ya tenía) y que se aplican a vehículos o a clientes. */
const tiposPara = (tipos, dueno, actual) => activosO(tipos, actual)
  .filter(t => t.aplica_a === 'ambos' || t.aplica_a === (dueno.vehiculo_id ? 'vehiculo' : 'cliente') || String(t.id) === String(actual ?? ''))
  .map(t => [t.id, t.nombre]);

const ACEPTA_FOTO_DOC = 'accept=".jpg,.jpeg,.png,.pdf"';
/** El campo de la foto (opcional) en los formularios del documento. */
const campoFotoDoc = etiqueta => `<label class="ancho">${etiqueta} <input name="archivo" type="file" ${ACEPTA_FOTO_DOC}>
  <span class="sutil chico">Opcional. JPG, PNG o PDF, hasta 20 MB.</span></label>`;

/** Guarda el documento (alta, corrección o renovación) y después, si se eligió, sube su foto (va aparte, multipart).
 *  Si la foto falla, el documento ya quedó guardado: se avisa y se sube desde "Detalle". */
async function guardarDocumento(form, d, guardar, listo, volver) {
  const archivo = form.elements.archivo?.files[0];
  delete d.archivo;
  const doc = await guardar(d);
  cerrarModal();
  if (archivo) {
    try { await subirArchivo(`/api/documentos/${Number(doc.id)}/foto`, archivo); }
    catch (e) { avisar(`${listo} Pero la foto no se subió: ${e.message} Subila desde "Detalle".`, true); return refrescar(volver); }
  }
  avisar(listo); refrescar(volver);
}

async function nuevoDocumento(dueno) {
  const volver = aqui();
  let tipos;
  try { tipos = await api('/api/documento-tipos'); } catch (e) { return avisar(e.message, true); }
  formModal('f-documento', 'Nuevo documento', `
    ${cSelect('tipo_id', 'Tipo', tiposPara(tipos, dueno), '', 'Elegí el tipo…', 'required', 'ancho')}
    ${cInput('numero', 'Número', '', 'required autocomplete="off" placeholder="Como figura en el papel"')}
    ${cInput('vencimiento', 'Vence (último día válido)', '', 'type="date" required')}
    ${campoFotoDoc('Foto del documento')}
    ${cArea('notas', 'Notas (opcional)', '')}`,
  (d, f) => guardarDocumento(f, d, x => api('/api/documentos', { metodo: 'POST', datos: { ...x, ...dueno } }), 'Documento cargado.', volver),
  'Guardar', '<p class="sutil">Hay un solo documento actual por tipo: si ya hay uno, se <b>renueva</b> desde su renglón.</p>').dataset.modo = 'alta';
}

async function editarDocumento(id) {
  const volver = aqui();
  try {
    const [d, tipos] = await Promise.all([api('/api/documentos/' + id), api('/api/documento-tipos?incluir_baja=true')]);
    formModal('f-documento', `Corregir ${nombreDoc(d)} de ${esc(d.titular)}`, `
      ${cSelect('tipo_id', 'Tipo', tiposPara(tipos, d, d.tipo_id), d.tipo_id, null, 'required', 'ancho')}
      ${cInput('numero', 'Número' + (d.numero ? '' : ' (falta: este documento se cargó sin número)'), d.numero, 'required autocomplete="off"')}
      ${cInput('vencimiento', 'Vence (último día válido)', d.vencimiento, 'type="date" required')}
      ${campoFotoDoc(d.foto ? 'Reemplazar la foto (la actual queda entre las anteriores)' : 'Foto del documento')}
      ${cArea('notas', 'Notas', d.notas)}`,
    (x, f) => guardarDocumento(f, x, y => api('/api/documentos/' + id, { metodo: 'PUT', datos: y }), 'Documento corregido.', volver),
    'Guardar', '<p class="sutil">Para corregir un dato mal cargado. Si el documento se renovó (VTV nueva, licencia renovada), usá <b>Renovar</b>: así queda el historial.</p>').dataset.modo = 'editar';
  } catch (e) { avisar(e.message, true); }
}

/** Renovar un documento: desde su ficha, desde el listado y desde la alerta (mismo modal). */
async function renovarDocumento(id) {
  const volver = aqui();
  try {
    const d = await api('/api/documentos/' + id);
    if (docOculto(d)) return avisar('Este documento ya fue renovado o está de baja.', true);
    formModal('f-doc-renovar', `Renovar ${nombreDoc(d)} de ${esc(d.titular)}`, `
      ${cInput('numero', 'Número del NUEVO', '', 'required autocomplete="off" placeholder="Como figura en el papel"')}
      ${cInput('vencimiento', 'Vence (último día válido)', '', 'type="date" required')}
      ${campoFotoDoc('Foto del documento nuevo')}
      ${cArea('notas', 'Notas (opcional)', '')}`,
    (x, f) => guardarDocumento(f, x, y => api(`/api/documentos/${id}/renovar`, { metodo: 'POST', datos: y }), 'Documento renovado: el anterior queda en el historial.', volver),
    'Renovar', `<p>El actual${d.numero ? ` (n.º <b>${esc(d.numero)}</b>)` : ''} vence el <b>${fecha(d.vencimiento)}</b> ${chipDoc(d)}. La renovación es un registro nuevo, con su número y su foto: el anterior no se toca y queda en el historial con los suyos.</p>`);
  } catch (e) { avisar(e.message, true); }
}

/** Detalle de un documento (modal): datos, foto (subir, reemplazar, quitar; anteriores ocultas), cadena de
 *  renovaciones e historial. A uno de baja no se le suben fotos; a uno renovado sí (para guardar el papel viejo). */
async function verDocumento(id) {
  const volver = aqui();
  let d;
  try { d = S.documento = await api('/api/documentos/' + id); } catch (e) { return avisar(e.message, true); }
  const idx = d.cadena.findIndex(x => x.id === d.id);
  const quitar = d.foto ? `<button type="button" class="chico peligro" onclick="quitarFotoDocumento(${Number(d.foto.id)}, ${Number(d.id)})">Quitar la foto</button>` : '';
  const foto = d.foto ? verAdjunto(d.foto, FOTO_DOC, 'Foto del documento') : '<p class="sutil">Sin foto.</p>';
  abrirModal(`<h2>${nombreDoc(d)} <span class="sutil">de ${esc(d.titular)}</span></h2>
    <p class="sutil">El papel del documento y su historia. El número y el vencimiento se corrigen con <b>Editar</b>; uno nuevo se carga con <b>Renovar</b>.</p>
    <div id="doc-datos">${datos([['Tipo', esc(d.tipo)], ['Número', numeroDoc(d)], ['Vence', fecha(d.vencimiento)], ['Estado', chipDoc(d)]])}</div>
    <div class="bloque" id="doc-notas"><h3>Notas</h3>${d.notas ? `<p class="notas nota-grande">${esc(d.notas)}</p>` : '<p class="sutil">Sin notas. Se cargan con <b>Editar</b>.</p>'}</div>
    <div class="bloque" id="doc-foto">${titulo('Foto del documento', quitar)}${foto}
      ${d.activo ? `<form id="f-doc-foto"><div class="campos">${campoFotoDoc(d.foto ? 'Reemplazar la foto (la actual queda entre las anteriores)' : 'Subir la foto')}</div>
        <p class="error"></p><div class="botones"><button class="primario" type="submit">${d.foto ? 'Reemplazar' : 'Subir foto'}</button></div></form>`
        : '<p class="sutil chico">Está de baja: no se le suben fotos.</p>'}
      ${adjuntosAnteriores('doc-fotos', d.fotos_anteriores, FOTO_DOC)}</div>
    <div class="bloque" id="doc-cadena"><h3>Renovaciones</h3>
      ${d.cadena.length > 1 ? d.cadena.map((x, i) => `<div class="item ${x.id === d.id ? 'actual' : ''}"><span>
          <span class="sutil chico">${i < idx ? 'Anterior' : i > idx ? 'Renovación' : 'Este documento'}</span><br>
          ${x.id === d.id ? numeroDoc(x) : `<a onclick="verDocumento(${Number(x.id)})">${numeroDoc(x)}</a>`} · vence ${fecha(x.vencimiento)}</span>
          ${chipDoc(x)}</div>`).join('') : '<p class="sutil">No renueva a otro ni fue renovado todavía.</p>'}</div>
    <details class="separado" id="doc-historial"><summary>Historial de cambios</summary>${tarjetaHistorial(d.historial)}</details>
    <div class="botones separado"><button type="button" onclick="cerrarModal()">Cerrar</button></div>`);
  cargarImagenes($('#modal-cuerpo'));
  const f = $('#f-doc-foto');
  if (f) f.addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(f, async () => {
      await subirArchivo(`/api/documentos/${Number(d.id)}/foto`, f.elements.archivo.files[0]);
      avisar('Foto guardada.'); await verDocumento(d.id); refrescar(volver);
    });
  });
}

async function quitarFotoDocumento(fotoId, docId) {
  if (!confirm('¿Quitar la foto? No se borra: queda entre las anteriores (Ver ocultos).')) return;
  const volver = aqui();
  try { await api(`${FOTO_DOC}/${fotoId}/baja`, { metodo: 'POST' }); avisar('Foto quitada.'); await verDocumento(docId); refrescar(volver); }
  catch (e) { avisar(e.message, true); }
}

VISTAS.documentacion = async () => {
  const F = S.filtros.documentos;
  const tipos = await api('/api/documento-tipos?incluir_baja=true');
  $('#vista').innerHTML = `
    <div class="encabezado"><h2>Documentación</h2><div class="botones"><button onclick="irA('alertas')">Ver las alertas</button></div></div>
    <p class="sutil">VTV, licencias, obleas… de todos los vehículos y clientes. Se cargan desde la <b>ficha</b> de cada vehículo o cliente; acá se ven juntos y se renuevan.</p>
    <div class="tarjeta filtros" id="lista-documentos"><select id="doc-tipo">${opcionesSelect(tipos.map(t => [t.id, t.nombre]), F.tipo_id, 'Todos los tipos')}</select>
      <div class="chips-filtro" id="doc-estados">${[['', 'Actuales'], ...Object.entries(ESTADOS_DOC).map(([k, [t]]) => [k, t])]
        .map(([k, t]) => `<button type="button" class="chico ${F.estado === k ? 'activo' : ''}" data-estado="${k}">${t}</button>`).join('')}</div></div>
    <div class="tarjeta tabla-wrap" id="doc-tabla"></div>`;
  const repintar = () => pintarDocumentos().catch(e => avisar(e.message, true));
  $('#doc-tipo').addEventListener('change', ev => { F.tipo_id = ev.target.value; repintar(); });
  $('#doc-estados').addEventListener('click', ev => {
    const b = ev.target.closest('[data-estado]');
    if (!b) return;
    F.estado = b.dataset.estado;
    document.querySelectorAll('#doc-estados button').forEach(x => x.classList.toggle('activo', x === b));
    repintar();
  });
  await pintarDocumentos();
};

async function pintarDocumentos() {
  const n = ++_consulta, F = S.filtros.documentos;
  const ds = await api('/api/documentos' + qs(F));
  if (n !== _consulta || !$('#doc-tabla')) return;
  $('#doc-tabla').innerHTML = ds.length ? `<p class="sutil chico">${ds.length} documento${ds.length === 1 ? '' : 's'} · los que vencen antes primero</p>${tablaDocumentos(ds, null, { conTitular: true })}`
    : vacio(F.tipo_id || F.estado ? 'Ningún documento coincide.' : 'Todavía no hay documentación: se carga desde la ficha de cada vehículo o cliente.');
  cargarImagenes($('#doc-tabla'));
}

// ══ CRONOGRAMA ══ (mes: grilla de calendario; año: los 12 meses con cantidades). Navegación en S.crono.
S.crono = (() => { const h = new Date(hoyISO() + 'T00:00'); return { anio: h.getFullYear(), mes: h.getMonth() + 1, vista: 'mes' }; })();
const TIPOS_EVENTO = { vigencia: ['Fin de vigencia', 'Fin'], cuota: ['Cuota / refacturación', 'Cuota'], documentacion: ['Documentación', 'Doc.'] };
const DIAS_CORTOS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
/** Ya resuelto: cuota pagada, póliza o documento renovados (lo dice el servidor en pagada/estado). */
const eventoHecho = e => !!e.pagada || e.estado === 'renovada' || e.estado === 'renovado';

VISTAS.cronograma = () => S.crono.vista === 'anio' ? cronoAnio() : cronoMes();

function cronoNavegar(paso) {
  const C = S.crono;
  if (!paso) { const h = new Date(hoyISO() + 'T00:00'); C.anio = h.getFullYear(); C.mes = h.getMonth() + 1; }
  else if (C.vista === 'anio') C.anio += paso;
  else {
    C.mes += paso;
    if (C.mes < 1) { C.mes = 12; C.anio--; }
    if (C.mes > 12) { C.mes = 1; C.anio++; }
  }
  refrescar('cronograma');
}
function cronoVer(vista, mes) { S.crono.vista = vista; if (mes) S.crono.mes = mes; refrescar('cronograma'); }

function cronoEncabezado(texto) {
  const mes = S.crono.vista !== 'anio';
  return `<div class="encabezado" id="crono-encabezado"><h2>${texto}</h2>
    <div class="botones"><span class="segmentado"><button class="chico ${mes ? 'activo' : ''}" onclick="cronoVer('mes')">Mes</button><button class="chico ${mes ? '' : 'activo'}" onclick="cronoVer('anio')">Año</button></span>
      <button onclick="cronoNavegar(-1)">◄ ${mes ? 'Mes anterior' : S.crono.anio - 1}</button><button onclick="cronoNavegar(0)">Hoy</button>
      <button onclick="cronoNavegar(1)">${mes ? 'Mes siguiente' : S.crono.anio + 1} ►</button></div></div>`;
}

const LEYENDA_CRONO = `<div class="leyenda" id="crono-leyenda">${Object.entries(TIPOS_EVENTO).map(([k, [t]]) => `<span><i class="ev ev-${k}">${t}</i></span>`).join('')}
  <span><i class="ev ev-cuota estimada">Estimada</i> cuota calculada con la refacturación (la real la define cada pago)</span>
  <span><i class="ev ev-vigencia hecho">✓ Hecho</i> cuota pagada, póliza o documento ya renovados</span>
  <span>Clic en un vencimiento para abrir su ficha.</span></div>`;

function eventoCrono(e) {
  const [, corto] = TIPOS_EVENTO[e.tipo] || [e.tipo, e.tipo];
  const hecho = eventoHecho(e);
  const nota = e.estimada ? ' (estimada)' : e.pagada ? ` (pagada${e.fecha_pago ? ' el ' + fecha(e.fecha_pago) : ''})` : hecho ? ' (ya renovada)' : '';
  return `<div class="ev ev-${esc(e.tipo)}${e.estimada ? ' estimada' : ''}${hecho ? ' hecho' : ''}" title="${esc(e.texto + nota)}" onclick="irA('${destino(e)}')">`
    + `${hecho ? '✓ ' : ''}${esc(corto)}${e.numero_cuota ? ' ' + Number(e.numero_cuota) : ''} <b>${esc(e.dominio || e.cliente || '')}</b></div>`;
}

async function cronoMes() {
  const C = S.crono;
  const r = await api(`/api/cronograma?anio=${C.anio}&mes=${C.mes}`);
  const hoy = hoyISO(), dias = new Date(C.anio, C.mes, 0).getDate();
  const blancos = (new Date(C.anio, C.mes - 1, 1).getDay() + 6) % 7;   // la semana empieza el lunes
  let celdas = '<div class="dia fuera"></div>'.repeat(blancos);
  for (let d = 1; d <= dias; d++) {
    const iso = `${C.anio}-${String(C.mes).padStart(2, '0')}-${String(d).padStart(2, '0')}`, ev = r.por_dia[iso] || [], dow = (blancos + d - 1) % 7;
    celdas += `<div class="dia${iso === hoy ? ' hoy' : ''}${ev.length ? '' : ' sin-eventos'}${dow >= 5 ? ' finde' : ''}">
      <div class="dia-num"><span class="dia-semana">${DIAS_CORTOS[dow]} </span>${d}${iso === hoy ? ' <span class="chip azul">hoy</span>' : ''}</div>${ev.map(eventoCrono).join('')}</div>`;
  }
  celdas += '<div class="dia fuera"></div>'.repeat((7 - (blancos + dias) % 7) % 7);
  const cuenta = Object.keys(TIPOS_EVENTO).map(t => [t, r.eventos.filter(e => e.tipo === t).length]).filter(([, n]) => n);
  $('#vista').innerHTML = `${cronoEncabezado(`Cronograma · ${mayuscula(MESES_LARGOS[C.mes - 1])} ${C.anio}`)}
    <div class="tarjeta" id="crono-mes">
      <p class="sutil chico">${r.eventos.length ? cuenta.map(([t, n]) => `${TIPOS_EVENTO[t][0]}: <b>${n}</b>`).join(' · ') : 'Nada vence este mes.'}</p>
      <div class="calendario"><div class="cal-cabecera">${DIAS_CORTOS.map(d => `<div>${d}</div>`).join('')}</div><div class="cal-dias">${celdas}</div></div>
      ${LEYENDA_CRONO}</div>`;
}

async function cronoAnio() {
  const C = S.crono;
  const r = await api('/api/cronograma?anio=' + C.anio);
  const mesHoy = hoyISO().slice(0, 7);
  const meses = MESES_LARGOS.map((nombre, i) => {
    const ev = r.por_mes[String(i + 1)] || [];
    const fila = tipo => {
      const xs = ev.filter(e => e.tipo === tipo);
      if (!xs.length) return '';
      const hechos = xs.filter(eventoHecho).length, estimadas = xs.filter(e => e.estimada).length;
      const notas = [hechos ? `${hechos} hecho${hechos === 1 ? '' : 's'}` : '', estimadas ? `${estimadas} estimada${estimadas === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ');
      return `<div class="mes-fila"><i class="ev ev-${tipo}">${TIPOS_EVENTO[tipo][0]}</i><b>${xs.length}</b>${notas ? `<span class="sutil chico">${notas}</span>` : ''}</div>`;
    };
    const actual = `${C.anio}-${String(i + 1).padStart(2, '0')}` === mesHoy;
    return `<div class="tarjeta mes-anio${actual ? ' actual' : ''}" onclick="cronoVer('mes', ${i + 1})" title="Ver ${nombre} día por día">
      <h3>${mayuscula(nombre)}${actual ? ' <span class="chip azul">este mes</span>' : ''}</h3>
      ${ev.length ? Object.keys(TIPOS_EVENTO).map(fila).join('') : '<p class="sutil chico">Sin vencimientos.</p>'}</div>`;
  });
  $('#vista').innerHTML = `${cronoEncabezado(`Cronograma ${C.anio}`)}
    <p class="sutil">${r.eventos.length} vencimiento${r.eventos.length === 1 ? '' : 's'} en el año. Tocá un mes para verlo día por día.</p>
    <div class="anio-grilla" id="crono-anio">${meses.join('')}</div>`;
}

// ══ OPCIONES: avisos, mail semanal y tipos de documentación (solo administrador) ══
// Cada sección se guarda por separado (PATCH parcial) y se redibuja sola con lo que devolvió el servidor
// (que ordena los avisos, pasa los mails a minúsculas…), sin tocar lo que se esté editando en las otras.

/** Lista editable de una columna (hoy, los destinatarios del mail): cada renglón se corrige o se quita; abajo, un
 *  campo para agregar (Enter o el botón). Como la de repuestos de UltraMantenimiento, sin reordenar (acá el orden no importa). */
const ENTER_AGREGA = `onkeydown="if (event.key === 'Enter') { event.preventDefault(); listaAgregar(this); }"`;
function listaEditable(clave, valores, { placeholder = '', encabezado = '', extra = '' } = {}) {
  return `<table class="lista-editable" data-lista="${clave}" data-extra="${esc(extra)}">
    <thead><tr><th>${encabezado}</th><th></th></tr></thead>
    <tbody>${valores.map(v => listaRenglon(v, extra)).join('')}</tbody>
    <tfoot><tr><td><input data-nuevo placeholder="${esc(placeholder)}" ${extra} ${ENTER_AGREGA}></td>
      <td><button type="button" class="chico" onclick="listaAgregar(this)">Agregar</button></td></tr></tfoot></table>`;
}
const listaRenglon = (v, extra) => `<tr><td><input data-item value="${esc(v)}" ${extra}></td>
  <td><button type="button" class="chico peligro" onclick="this.closest('tr').remove()">Eliminar</button></td></tr>`;
function listaAgregar(el) {
  const tabla = el.closest('table'), campo = $('[data-nuevo]', tabla);
  if (campo.value.trim()) $('tbody', tabla).insertAdjacentHTML('beforeend', listaRenglon(campo.value.trim(), tabla.dataset.extra));
  campo.value = ''; campo.focus();
}
/** Los valores tal como se tipearon (los valida el servidor); lo que quedó escrito abajo sin "Agregar" también cuenta. */
function leerListaEditable(clave) {
  const tabla = $(`table[data-lista="${clave}"]`);
  return [...tabla.querySelectorAll('[data-item], [data-nuevo]')].map(i => i.value.trim()).filter(Boolean);
}

async function datosOpciones() {
  const [op, estado, envios, tipos] = await Promise.all([api('/api/opciones'), api('/api/mail/estado'),
    api('/api/mail/envios?limite=20'), api('/api/documento-tipos?incluir_baja=true')]);
  return { op, estado, envios, tipos };
}

const formSeccion = (id, cuerpo, boton) => `<form id="${id}">${cuerpo}<p class="error"></p><div class="botones"><button class="primario" type="submit">${boton}</button></div></form>`;

// el ritmo de las alertas: un par aviso_<tipo> / urgente_<tipo> por tipo (las claves de la API)
const RITMOS = [
  ['vigencia', 'Fin de vigencia', 'N define también cuándo una póliza pasa a "por vencer".'],
  ['cuota', 'Cuota / refacturación', 'Solo para las pólizas con la campanita prendida (tarjeta Cuotas de su ficha): todas sus cuotas o solo la última, según el modo elegido ahí. Una cuota vencida sin pagar sigue avisando hasta que se carga el pago.'],
  ['documentacion', 'Documentación', 'N define también cuándo un documento pasa a "por vencer".'],
];
/** El aviso de que la contraseña SMTP cargada no se puede leer (falta o cambió la clave de data/): tal cual lo manda el servidor. */
const avisoPasswordSmtp = op => op.smtp_password_error ? `<div class="recuadro aviso-rojo" id="op-smtp-error"><b>La contraseña del mail no se puede usar.</b>
  ${esc(op.smtp_password_error)}<br>Escribila de nuevo abajo y tocá <b>Guardar cuenta</b>: hasta entonces el resumen semanal no sale.</div>` : '';

// cada sección: html(datos) y, si guarda opciones, armar(form leído) -> el body del PATCH
const SECCIONES_OPCIONES = {
  'op-avisos': {
    html: ({ op }) => `<div class="tarjeta" id="op-avisos"><h3>Avisos de vencimiento</h3>
      <p class="sutil">Cada alerta <b>aparece</b> N días antes del vencimiento y se ve todos los días desde ahí, en la app y en el mail;
        se pone <b>en rojo</b> (urgente) cuando faltan M días o menos. Valen para todas las pólizas y documentos.</p>
      ${formSeccion('f-op-avisos', `<div class="ritmos">${RITMOS.map(([t, nombre, nota]) => `<fieldset class="ritmo" id="op-ritmo-${t}"><legend>${nombre}</legend>
        <div class="campos">${cInput('aviso_' + t, 'Aparece N días antes', op['aviso_' + t], 'inputmode="numeric"')}
          ${cInput('urgente_' + t, 'En rojo cuando faltan M días o menos', op['urgente_' + t], 'inputmode="numeric"')}</div>
        <p class="sutil chico">${nota}</p></fieldset>`).join('')}</div>
        <p class="sutil chico">N va de 1 a 365; M de 0 (solo el último día) a 365, y no puede ser mayor que N.</p>`, 'Guardar avisos')}</div>`,
    armar: d => Object.fromEntries(RITMOS.flatMap(([t]) => [['aviso_' + t, d['aviso_' + t]], ['urgente_' + t, d['urgente_' + t]]])),
    listo: 'Avisos guardados.',
  },
  'op-destinatarios': {
    html: ({ op }) => `<div class="tarjeta" id="op-destinatarios"><h3>Resumen por mail: destinatarios</h3>
      <p class="sutil">A quiénes les llega el resumen semanal de vencimientos.</p>
      ${formSeccion('f-op-destinatarios', listaEditable('mails', op.mail_destinatarios,
        { placeholder: 'Mail, por ejemplo productor@ejemplo.com', encabezado: 'Mail', extra: 'inputmode="email" autocomplete="off"' }), 'Guardar destinatarios')}</div>`,
    armar: () => ({ mail_destinatarios: leerListaEditable('mails') }),
    listo: 'Destinatarios guardados.',
  },
  'op-smtp': {
    html: ({ op }) => (S.opciones = op, `<div class="tarjeta" id="op-smtp"><h3>Cuenta que manda el mail (SMTP)</h3>
      <p class="sutil">Los datos de la casilla desde la que sale el resumen. Con Gmail: servidor smtp.gmail.com, puerto 587, STARTTLS y una
        <b>contraseña de aplicación</b> (no la de siempre).</p>
      ${avisoPasswordSmtp(op)}
      ${formSeccion('f-op-smtp', `<div class="campos">
        ${cInput('smtp_servidor', 'Servidor', op.smtp_servidor, 'placeholder="smtp.ejemplo.com" autocomplete="off"')}
        ${cInput('smtp_puerto', 'Puerto', op.smtp_puerto, 'inputmode="numeric"')}
        ${cSelect('smtp_seguridad', 'Seguridad', SEGURIDAD_SMTP, op.smtp_seguridad, null)}
        ${cInput('smtp_usuario', 'Usuario', op.smtp_usuario, 'autocomplete="off"')}
        ${cInput('smtp_remitente', 'Remitente (vacío = el usuario)', op.smtp_remitente, 'inputmode="email"')}
        <label><span>Contraseña ${op.smtp_password_error ? '<span class="chip rojo">hay que volver a cargarla</span>' : op.smtp_password_cargada ? '<span class="chip verde">cargada</span>' : '<span class="chip">sin cargar</span>'}</span>
          <input name="smtp_password" type="password" autocomplete="new-password" placeholder="${op.smtp_password_error ? 'Escribila de nuevo' : op.smtp_password_cargada ? 'Vacío = conservar la cargada' : 'Contraseña o contraseña de aplicación'}"></label>
      </div><p class="sutil chico">La contraseña nunca se muestra y se guarda cifrada. Dejala vacía para conservar la que está.</p>`, 'Guardar cuenta')}
      ${op.smtp_password_cargada ? '<button class="chico peligro separado" onclick="borrarPasswordSmtp()">Borrar la contraseña</button>' : ''}</div>`),
    armar: d => d,
    listo: 'Cuenta guardada.',
  },
  'op-resumen': {
    html: ({ op, estado }) => `<div class="tarjeta" id="op-resumen"><h3>Resumen semanal</h3>
      <p class="sutil">El mail sale solo una vez por semana, el día y la hora elegidos. Si la app estaba apagada, sale al arrancar; nunca dos veces la misma semana.</p>
      ${formSeccion('f-op-resumen', `<div class="campos">${cSelect('resumen_dia', 'Día', DIAS_SEMANA, op.resumen_dia, null)}
        ${cInput('resumen_hora', 'Hora', op.resumen_hora, 'type="time"')}</div>`, 'Guardar día y hora')}
      <h4>Estado del envío</h4>${datos([['Configuración', op.smtp_password_error ? '<span class="chip rojo">Volver a cargar la contraseña</span>'
          : op.mail_configurado ? '<span class="chip verde">Lista</span>' : '<span class="chip ambar">Falta la cuenta o los destinatarios</span>'],
        ['Envío automático', estado.programador_activo ? '<span class="chip verde">Activo</span>' : '<span class="chip">Apagado en este servidor</span>'],
        ['Próximo envío', estado.proximo ? fechaHora(estado.proximo) : ''],
        ['Último resumen', estado.ultimo_envio ? `${fechaHora(estado.ultimo_envio.cuando)} ${chipEnvio(estado.ultimo_envio)}` : '']])}</div>`,
    armar: d => d,
    listo: 'Día y hora guardados.',
  },
  'op-prueba': {
    html: () => `<div class="tarjeta" id="op-prueba"><h3>Probar el mail</h3>
      <p class="sutil">Manda ahora el resumen de hoy con el asunto "[PRUEBA]". No cuenta como el envío de la semana.</p>
      <form id="f-op-prueba"><div class="campos">${cInput('mail', 'Mandar a (vacío = a los destinatarios)', '', 'inputmode="email"', 'ancho')}</div><p class="error"></p>
        <div class="botones"><button class="primario" type="submit">Mandar prueba</button>
          <button type="button" onclick="verVistaPrevia(this)">Vista previa del resumen</button></div></form>
      <div id="op-vista-previa"></div></div>`,
  },
  'op-envios': {
    html: ({ envios }) => `<div class="tarjeta tabla-wrap" id="op-envios"><h3>Envíos</h3>${envios.length ? `<table><thead><tr><th>Cuándo</th><th>Tipo</th><th>Resultado</th>
      <th>A</th><th>Asunto</th><th>Alertas</th><th>Quién</th></tr></thead><tbody>
      ${envios.map(e => `<tr><td><b>${fechaHora(e.cuando)}</b></td><td>${e.tipo === 'prueba' ? 'Prueba' : 'Semanal'}</td><td>${chipEnvio(e)}</td>
        <td class="chico">${(e.destinatarios || []).map(esc).join('<br>')}</td>
        <td>${esc(e.asunto)}${e.error ? `<div class="error chico">${esc(e.error)}</div>` : ''}
          ${e.resumen ? `<details><summary class="chico">Ver lo que decía</summary><pre class="resumen-mail">${esc(e.resumen)}</pre></details>` : ''}</td>
        <td>${miles(e.cantidad_alertas)}</td><td class="sutil chico">${esc(e.usuario)}</td></tr>`).join('')}</tbody></table>`
      : vacio('Todavía no salió ningún mail.')}<p class="sutil chico">Los últimos 20, el más nuevo primero.</p></div>`,
  },
  'op-doc-tipos': {
    html: ({ tipos }) => {
      S.docTipos = tipos;
      const bajas = tipos.filter(t => !t.activo).length;
      return `<div class="tarjeta tabla-wrap" id="op-doc-tipos">${titulo('Tipos de documentación', '<button class="chico" onclick="modalTipoDocumento()">Nuevo tipo</button>')}
        <p class="sutil">Los que se eligen al cargar un documento (VTV, licencia…). Uno de baja ya no se ofrece, pero sus documentos siguen.</p>
        ${bajas ? casillaOcultos('doc-tipos', bajas) : ''}<table ${tablaOcultos('doc-tipos')}><thead><tr><th>Tipo</th><th>Es de</th><th>Documentos</th><th>Estado</th><th></th></tr></thead><tbody>
        ${tipos.map(t => `<tr class="${t.activo ? '' : 'baja'}"><td><b>${esc(t.nombre)}</b></td><td>${esc((APLICA_A.find(([k]) => k === t.aplica_a) || [, t.aplica_a])[1])}</td>
          <td>${miles(t.documentos)}</td><td>${t.activo ? '<span class="chip verde">Activo</span>' : '<span class="chip rojo">De baja</span>'}</td>
          <td><div class="botones"><button class="chico" onclick="modalTipoDocumento(${Number(t.id)})">Editar</button>
            <button class="chico ${t.activo ? 'peligro' : ''}" onclick="hacer('/api/documento-tipos/${Number(t.id)}/${t.activo ? 'baja' : 'alta'}', { listo: '${t.activo ? 'Tipo dado de baja.' : 'Tipo reactivado.'}' })">${t.activo ? 'Dar de baja' : 'Reactivar'}</button>
            ${t.documentos ? '' : `<button class="chico peligro" onclick="hacer('/api/documento-tipos/${Number(t.id)}', { metodo: 'DELETE', pregunta: '¿Eliminar este tipo? Solo se puede si no tiene documentos.', listo: 'Tipo eliminado.' })">Eliminar</button>`}</div></td></tr>`).join('')}
        </tbody></table></div>`;
    },
  },
};
const chipEnvio = e => e.resultado === 'ok' ? '<span class="chip verde">Enviado</span>' : '<span class="chip rojo">Falló</span>';

const seccionesOpciones = conf => Object.values(SECCIONES_OPCIONES).map(s => s.html(conf)).join('');

function conectarOpciones(conf) {
  Object.entries(SECCIONES_OPCIONES).forEach(([id, s]) => { if (s.armar) conectarSeccion(id, conf); });
  const fp = $('#f-op-prueba');
  fp.addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(fp, async d => {
      // el envío queda registrado aunque falle: la tabla se actualiza en los dos casos, sin borrar el error del formulario
      try { const r = await api('/api/mail/prueba', { metodo: 'POST', datos: d }); avisar(`Prueba enviada a ${r.destinatarios.join(', ')}.`); }
      finally { await redibujarSeccion('op-envios', conf); }
    });
  });
}

/** Guarda una sección con PATCH y la redibuja con lo que devolvió el servidor. */
function conectarSeccion(id, conf) {
  const s = SECCIONES_OPCIONES[id], f = $('#' + id + ' form');
  f.addEventListener('submit', ev => {
    ev.preventDefault();
    enviar(f, async d => {
      conf.op = await api('/api/opciones', { metodo: 'PATCH', datos: s.armar(d) });
      avisar(s.listo);
      await redibujarSeccion(id, conf);
      if (id === 'op-smtp' || id === 'op-destinatarios') await redibujarSeccion('op-resumen', conf);   // "configuración lista" depende de las dos
      actualizarContadorAlertas();   // cambiar los avisos cambia qué alertas hay
    });
  });
}

async function redibujarSeccion(id, conf) {
  if (id === 'op-resumen') conf.estado = await api('/api/mail/estado');
  if (id === 'op-envios') conf.envios = await api('/api/mail/envios?limite=20');
  const el = $('#' + id);
  if (!el) return;
  el.outerHTML = SECCIONES_OPCIONES[id].html(conf);
  if (SECCIONES_OPCIONES[id].armar) conectarSeccion(id, conf);
}

async function borrarPasswordSmtp() {
  if (!confirm('¿Borrar la contraseña de la cuenta SMTP? El resumen deja de salir hasta que se cargue otra.')) return;
  try { await api('/api/opciones', { metodo: 'PATCH', datos: { smtp_password_borrar: true } }); avisar('Contraseña borrada.'); await refrescar('opciones'); }
  catch (e) { avisar(e.message, true); }
}

async function verVistaPrevia(boton) {
  const caja = $('#op-vista-previa');
  if (caja.innerHTML) { caja.innerHTML = ''; boton.textContent = 'Vista previa del resumen'; return; }
  try {
    const v = await api('/api/mail/vista-previa');
    caja.innerHTML = `<div class="vista-previa"><p><b>Asunto:</b> ${esc(v.asunto)} <span class="sutil">· ${miles(v.cantidad_alertas)} alertas</span></p>
      ${v.adelanto ? `<p class="recuadro aviso-ambar" id="op-adelanto"><b>Adelanto:</b> en el período habitual no vence nada, así que el resumen trae lo de la
        semana siguiente (7 días más que cada aviso). Si tampoco hubiera nada, diría "sin vencimientos próximos".</p>` : ''}
      <iframe sandbox="" title="Vista previa del mail"></iframe></div>`;
    caja.querySelector('iframe').srcdoc = v.html;   // sandbox sin permisos: el HTML del mail se ve pero no corre nada
    boton.textContent = 'Ocultar la vista previa';
  } catch (e) { avisar(e.message, true); }
}

function modalTipoDocumento(id) {
  const t = id ? S.docTipos.find(x => x.id === id) : null;
  formModal('f-doc-tipo', t ? 'Editar el tipo ' + esc(t.nombre) : 'Nuevo tipo de documentación', `
    ${cInput('nombre', 'Nombre', t?.nombre, 'required', 'ancho')}
    ${cSelect('aplica_a', 'Es de', APLICA_A, t?.aplica_a || 'vehiculo', null, '', 'ancho')}`,
  async d => {
    await api(t ? '/api/documento-tipos/' + id : '/api/documento-tipos', { metodo: t ? 'PUT' : 'POST', datos: d });
    cerrarModal(); avisar(t ? 'Tipo actualizado.' : 'Tipo cargado.'); refrescar('opciones');
  });
}

// ── arranque ──
S.token = leerToken();
if (S.token) entrar(); else mostrarLogin();
