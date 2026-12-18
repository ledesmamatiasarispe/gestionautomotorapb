'use strict';
// ── Ayuda guiada: recorrido paso a paso por la pantalla que se está viendo ──
// Mismo patrón que el recorrido de GNC API (Cargar moldeo / Trabajos): un overlay transparente que bloquea los clics
// de fondo, un "agujero" (#ayuda-spot) que oscurece todo menos el control que se explica, con un box-shadow gigante,
// y un globo (#ayuda-tip) con "Paso X de N", título, texto y Saltar / Atrás / Siguiente (Listo en el último).
// Teclado: ← → para moverse, Esc para cerrar.
//
// Todo vive en este archivo: el motor y los pasos de cada pantalla. De app.js solo usa irA, api y S (la sesión y la
// ficha abierta en S.actual): la pantalla actual se deduce del hash (ver claveActual), y los formularios que se abren
// en el modal reciben su propio botón "Ayuda" al aparecer (ver el observador del final).
//
// Cada paso es { el, titulo, texto, si }:
//   el     función que busca el elemento EN EL MOMENTO, por id, clase o texto de botón (o una lista de elementos, que se
//          resaltan juntos). Si no encuentra nada visible el paso se saltea SIN error: por eso, si se cambia un texto
//          de botón o un id en app.js, hay que revisar acá (el chequeo de pasos huérfanos de CLAUDEREADME 8.H lo detecta).
//   si     (opcional) cuándo corresponde el paso según el ESTADO, no según el DOM: solo administrador, póliza anulada,
//          formulario en modo renovación… Un paso que corresponde y no encuentra su elemento es un paso huérfano.
//   Un paso sin `el` es una explicación general, centrada.
// Las claves de PASOS son la pantalla ('clientes' = listado, 'clientes-ficha' = la ficha con id, 'cronograma-anio')
// o el id del <form> del modal ('f-poliza').
(function () {
  // ── buscar elementos ──
  const visible = el => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const todos = (sel, raiz = document) => raiz ? [...raiz.querySelectorAll(sel)].filter(visible) : [];
  const uno = (sel, raiz = document) => todos(sel, raiz)[0] || null;
  /** El primer elemento visible de `sel` cuyo texto contiene `t`. */
  const conTexto = (sel, t, raiz = document) => todos(sel, raiz).find(e => e.textContent.includes(t)) || null;
  const vista = () => document.getElementById('vista');
  const modal = () => document.getElementById('modal');
  const enVista = sel => uno(sel, vista());
  const boton = (t, raiz) => conTexto('button', t, raiz || vista());
  /** Un boton cuyo texto es exactamente `t` ("Renovar" no tiene que encontrar "Renovar documento"). */
  const botonExacto = (t, raiz) => todos('button', raiz || vista()).find(e => e.textContent.trim() === t) || null;
  /** El botón de texto exacto `t` en cualquier renglón de alerta (están repartidas en los grupos vencidas/urgentes/próximas). */
  const botonAlerta = t => todos('.alerta button', vista()).find(e => e.textContent.trim() === t) || null;
  /** Un boton de la cabecera de la ficha (no los de igual nombre de sus tablas). */
  const cabecera = t => botonExacto(t, enVista('.encabezado .botones'));
  const tarjeta = t => conTexto('.tarjeta h3', t, vista())?.closest('.tarjeta') || null;
  /** En el modal: el <label> del campo `name` (así se resalta junto con su título). */
  const campo = name => { const el = modal().querySelector(`[name="${name}"]`); return visible(el) ? el.closest('label') || el : null; };
  /** El texto de introducción del formulario (el párrafo entre el título y los campos). */
  const intro = () => uno('#modal-cuerpo > p', modal());
  /** El modo del formulario abierto (data-modo, lo pone app.js): alta, editar, renovar, flota. */
  const modo = () => modal().querySelector('form[id]')?.dataset.modo || '';
  const esAdmin = () => !!(typeof S !== 'undefined' && S.usuario?.es_admin);
  const ficha = () => (typeof S !== 'undefined' && S.actual) || {};

  // ── el motor ──
  let pasos = [], paso = 0, gen = 0, dentroDelModal = false;
  let completo = false;   // tour completo: los pasos llevan `ir` (la pantalla donde se muestran) y no se filtran de antemano
  let overlay, spot, tip;

  function armar() {
    if (overlay) return;
    overlay = document.createElement('div');
    overlay.id = 'ayuda-overlay';
    overlay.innerHTML = '<div id="ayuda-spot"></div><div id="ayuda-tip" role="dialog" aria-live="polite"></div>';
    spot = overlay.firstChild; tip = overlay.lastChild;
    tip.addEventListener('click', ev => {
      const a = ev.target.closest('[data-ayuda-accion]')?.dataset.ayudaAccion;
      if (a === 'cerrar') cerrar(); else if (a === 'siguiente') siguiente(); else if (a === 'anterior') anterior();
    });
  }

  const abierto = () => !!overlay && overlay.classList.contains('abierto');
  const corresponde = p => { try { return !p.si || !!p.si(); } catch { return false; } };

  function iniciar(lista, opciones = {}) {
    armar();
    completo = !!opciones.completo;
    // un paso que hoy no tiene a qué apuntar no cuenta: así "Paso X de N" dice la verdad y "Atrás" no rebota.
    // En el tour completo no se puede saber de antemano (el elemento está en otra pantalla): se decide al mostrarlo.
    pasos = lista.filter(corresponde);
    if (!completo) pasos = pasos.filter(p => !p.el || elementos(p).length);
    if (!pasos.length) return;
    paso = 0;
    // un <dialog> abierto vive en la capa superior: el overlay tiene que ir adentro suyo para quedar por encima
    dentroDelModal = !!modal()?.open;
    (dentroDelModal ? modal() : document.body).appendChild(overlay);
    overlay.classList.add('abierto');
    window.addEventListener('resize', reposicionar);
    window.addEventListener('scroll', reposicionar, true);
    document.addEventListener('keydown', teclado, true);
    mostrar();
  }

  function cerrar() {
    if (!abierto()) return;
    overlay.classList.remove('abierto');
    window.removeEventListener('resize', reposicionar);
    window.removeEventListener('scroll', reposicionar, true);
    document.removeEventListener('keydown', teclado, true);
    gen++;
  }

  function teclado(e) {
    const accion = { Escape: cerrar, ArrowRight: siguiente, ArrowLeft: anterior }[e.key];
    if (!accion) return;
    e.preventDefault(); e.stopPropagation();   // Esc no cierra el modal de abajo, ni las flechas mueven el cursor del campo
    accion();
  }

  function siguiente() { if (paso >= pasos.length - 1) return cerrar(); paso++; mostrar(); }
  function anterior() { if (paso <= 0) return; paso--; mostrar(); }

  function elementos(p) {
    if (!p.el) return [];
    let r;
    try { r = p.el(); } catch { r = null; }
    return (Array.isArray(r) ? r : [r]).filter(visible);
  }

  function esperando(texto) {
    tip.innerHTML = `<div class="ayuda-texto">${texto}</div>`;
    ubicar([]);
  }

  function mostrar(intentos = 0) {
    const p = pasos[paso], g = ++gen;
    let destino = typeof p.ir === 'function' ? p.ir() : p.ir;
    if (destino && typeof destino.then === 'function') {   // `ir` asíncrono (busca una ficha con datos): se resuelve una vez
      esperando('Buscando un ejemplo…');
      destino.then(d => d, () => undefined).then(d => { p.ir = d; if (g === gen && abierto()) mostrar(); });
      return;
    }
    if (destino === null) {   // la pantalla no se puede mostrar (no hay con qué): se saltea
      pasos.splice(paso, 1);
      if (paso >= pasos.length) return cerrar();
      return mostrar();
    }
    if (destino && (location.hash.slice(1) || 'inicio') !== destino) {   // el paso es de otra pantalla: se abre y se espera
      esperando('Abriendo la pantalla…');
      window.scrollTo(0, 0);
      irA(destino);   // de app.js; usa replaceState, así que no dispara el hashchange que cierra el recorrido
      return esperarPantalla(g, () => mostrar());
    }
    const els = elementos(p);
    // los listados se dibujan en dos tiempos (la tarjeta y después la tabla): se le da un momento antes de rendirse
    if (p.el && !els.length && intentos < 8) { setTimeout(() => { if (g === gen && abierto()) mostrar(intentos + 1); }, 150); return; }
    // si el elemento no está, se saltea; salvo en el tour completo, donde el paso explica igual (centrado)
    if (p.el && !els.length && !completo) {
      pasos.splice(paso, 1);
      if (paso >= pasos.length) return cerrar();
      return mostrar();
    }
    const ultimo = paso === pasos.length - 1;
    tip.innerHTML = `
      <div class="ayuda-paso">Paso ${paso + 1} de ${pasos.length}</div>
      <div class="ayuda-titulo">${p.titulo}</div>
      <div class="ayuda-texto">${p.texto}</div>
      <div class="ayuda-botones">
        <button type="button" data-ayuda-accion="cerrar">Saltar</button>
        <span>${paso > 0 ? '<button type="button" data-ayuda-accion="anterior">&#8249; Atrás</button>' : ''}
          <button type="button" class="primario" data-ayuda-accion="siguiente">${ultimo ? 'Listo' : 'Siguiente &#8250;'}</button></span>
      </div>`;
    tip.querySelector('.primario').focus({ preventScroll: true });
    if (els.length) els[0].scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    ubicar(els);   // ya mismo, sin esperar al primer cuadro: si no, se ve un instante el agujero del paso anterior
    seguir(els, g);
  }

  // Mientras dura el scroll suave se sigue al elemento cuadro a cuadro (en vez de adivinar cuánto tarda), hasta que
  // queda quieto unos cuadros seguidos. `g` cancela el seguimiento de un paso viejo si se avanzó rápido.
  function seguir(els, g) {
    let quietos = 0, cuadros = 0, antes = '';
    const tick = () => {
      if (g !== gen || !abierto()) return;
      const r = ubicar(els), ahora = r ? r.top + ',' + r.left : '';
      quietos = ahora === antes ? quietos + 1 : 0; antes = ahora;
      if (quietos < 6 && ++cuadros < 180) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /** Espera a que la pantalla termine de cargar (deja de decir "Cargando…") y sigue; `g` lo cancela si se avanzó o cerró. */
  function esperarPantalla(g, seguirCon, intentos = 0) {
    if (g !== gen || !abierto()) return;
    if (cargando() && intentos < 60) return setTimeout(() => esperarPantalla(g, seguirCon, intentos + 1), 100);
    seguirCon();
  }
  const cargando = () => { const v = vista(); return v?.children.length === 1 && v.textContent.trim() === 'Cargando…'; };

  function reposicionar() { if (abierto()) ubicar(elementos(pasos[paso])); }

  /** Pone el agujero sobre la unión de los elementos y el globo debajo (o arriba, si abajo no entra). */
  function ubicar(els) {
    const W = window.innerWidth, H = window.innerHeight, m = 10;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    if (!els.length) {   // explicación general: sin agujero, el globo en el centro
      Object.assign(spot.style, { top: H / 2 + 'px', left: W / 2 + 'px', width: '0px', height: '0px' });
      spot.classList.add('sin-elemento');
      tip.style.top = Math.max(m, (H - th) / 2) + 'px';
      tip.style.left = Math.max(m, (W - tw) / 2) + 'px';
      return null;
    }
    spot.classList.remove('sin-elemento');
    const rs = els.map(e => e.getBoundingClientRect());
    const pad = 6;
    const r = { top: Math.min(...rs.map(x => x.top)) - pad, left: Math.min(...rs.map(x => x.left)) - pad,
      bottom: Math.max(...rs.map(x => x.bottom)) + pad, right: Math.max(...rs.map(x => x.right)) + pad };
    // lo que se va de la pantalla no hace falta dibujarlo (una tabla larga, por ejemplo)
    const v = { top: Math.max(r.top, 2), left: Math.max(r.left, 2), bottom: Math.min(r.bottom, H - 2), right: Math.min(r.right, W - 2) };
    Object.assign(spot.style, { top: v.top + 'px', left: v.left + 'px',
      width: Math.max(0, v.right - v.left) + 'px', height: Math.max(0, v.bottom - v.top) + 'px' });
    let top = v.bottom + 12;
    if (top + th > H - m) top = v.top - th - 12;              // abajo no entra: arriba
    if (top < m) top = H - th - m;                            // tampoco: abajo de todo, encima del elemento
    let left = W < 640 ? (W - tw) / 2 : v.left;               // en el celular, centrado
    left = Math.min(Math.max(m, left), W - tw - m);
    tip.style.top = Math.max(m, top) + 'px';
    tip.style.left = Math.max(m, left) + 'px';
    return v;
  }

  // Si se cambia de pantalla o se cierra el modal en el medio, el recorrido ya no tiene sentido.
  window.addEventListener('hashchange', cerrar);

  // ── los pasos de cada pantalla ──
  const COMO_VER_OCULTOS = 'Marcá <b>Ver ocultos</b> (el número dice cuántos hay) y aparecen tachados, con el botón para reactivarlos. Se recuerda mientras navegás.';
  const BAJA_NO_ES_ELIMINAR = '<b>Dar de baja no es eliminar</b>: lo saca de los listados pero conserva todo (pólizas, historial). <b>Eliminar</b> (solo administrador) es para algo cargado por error y sin nada vinculado.';
  const HISTORIAL = { el: () => enVista('#historial'), titulo: 'Historial de cambios', texto: 'Quién cambió qué y cuándo, con el valor de antes y el de después. No se edita ni se borra: es la trazabilidad de la ficha.' };

  const PASOS = {
    inicio: () => [
      { titulo: 'Inicio', texto: 'La pantalla de entrada: un resumen de la cartera con lo que pide atención hoy.' },
      { el: () => enVista('#inicio-alertas'), titulo: 'Para atender ya', texto: 'Las alertas <b>vencidas</b> y <b>urgentes</b> (las primeras ocho). Desde cada una se carga el pago, la renovación o el documento nuevo sin salir de acá; <b>Ver todas las alertas</b> lleva al listado completo.' },
      { el: () => uno('#menu a[data-vista="alertas"]'), titulo: 'El número rojo', texto: 'En la pestaña <b>Alertas</b>: cuántas hay vencidas o urgentes. Se actualiza solo al moverte por la app.' },
      { el: () => enVista('#inicio-contadores'), titulo: 'Los contadores', texto: 'Clientes, vehículos, pólizas vigentes y por vencer, y vehículos <b>sin seguro vigente</b>. Tocá cualquiera para ir al listado ya filtrado.' },
      { el: () => enVista('#inicio-por-vencer'), titulo: 'Pólizas por vencer', texto: 'Las que terminan dentro del aviso de vigencia (Opciones). Desde la ficha de cada una se carga la <b>renovación</b>.' },
      { el: () => enVista('#inicio-sin-seguro'), titulo: 'Sin seguro vigente', texto: 'Vehículos activos que hoy no cubre ninguna póliza, ni propia ni de su flota. Los de una flota asegurada no aparecen: los cubre la póliza de la flota.' },
      { el: () => document.getElementById('menu'), titulo: 'Las pestañas', texto: 'Las pantallas del día a día: Inicio, Alertas, Cronograma, Clientes, Vehículos y Pólizas.' },
      { el: () => document.getElementById('menu-mas-boton'), titulo: 'Más', texto: 'Lo que se usa menos: <b>Flotas</b>, <b>Compañías</b>, <b>Documentación</b> y, para un administrador, <b>Usuarios</b>. Queda marcado cuando estás en una de esas pantallas.' },
      { el: () => [document.getElementById('ayuda-boton'), document.getElementById('tour-boton')], titulo: 'Ayuda y Tour completo', texto: '<b>Ayuda</b> explica la pantalla en la que estés, control por control (los formularios tienen la suya). <b>Tour completo</b> recorre toda la app en el orden en que se trabaja.' },
      { el: () => uno('.barra .usuario'), titulo: 'Tu sesión', texto: 'Tu nombre, <b>Cambiar contraseña</b>, <b>Opciones</b> (versión; y para un administrador, avisos, mail y tipos de documentación) y <b>Salir</b>.' },
    ],

    alertas: () => [
      { titulo: 'Alertas', texto: 'Todo lo que vence hoy, pronto o ya venció: fin de vigencia, documentación, vehículos sin seguro y, si los avisos de cuota están prendidos en <b>Opciones</b> (vienen apagados), cuotas y refacturaciones. Las calcula el sistema con la anticipación de <b>Opciones</b>; nadie las carga a mano.' },
      { el: () => enVista('#al-tipos'), titulo: 'Por tipo', texto: 'Dejá un solo tipo de alerta. El número dice cuántas hay de cada uno.' },
      { el: () => [enVista('#al-vencida'), enVista('#al-urgente'), enVista('#al-proxima')].filter(Boolean)[0], titulo: 'Por nivel', texto: '<b>Vencidas</b> (ya pasó), <b>urgentes</b> en rojo (faltan los días de "en rojo" de Opciones o menos) y <b>próximas</b> (ya aparecieron, falta más). Cada alerta dice con qué ritmo se calculó. Tocá su texto para abrir la ficha.' },
      { el: () => botonAlerta('Cargar pago'), titulo: 'Cargar pago', texto: 'En las de cuota o refacturación. <b>El pago se carga desde la alerta</b>: el mismo formulario de la ficha de la póliza, con el próximo vencimiento ya sugerido. Al guardarlo la alerta se resuelve sola. Con los avisos de cuota apagados, el pago se carga desde la ficha de la póliza.' },
      { el: () => botonAlerta('Renovar'), titulo: 'Renovar', texto: 'En las de fin de vigencia: carga la póliza <b>nueva</b>, precargada con los datos de la que vence. La vieja no se toca.' },
      { el: () => botonAlerta('Renovar documento'), titulo: 'Renovar documento', texto: 'En las de documentación: cargás el número y el vencimiento del documento nuevo (y su foto, si querés); el anterior queda en el historial.' },
      { el: () => botonAlerta('Nueva póliza'), titulo: 'Nueva póliza', texto: 'En las de "sin seguro": carga una póliza para ese vehículo.' },
      { el: () => uno('.encabezado .botones', vista()), titulo: 'Atajos', texto: 'El <b>cronograma</b> muestra los mismos vencimientos en el calendario; <b>Toda la documentación</b>, también la que todavía no avisa.' },
    ],

    cronograma: () => [
      { el: () => enVista('#crono-encabezado .segmentado'), titulo: 'Cronograma', texto: 'Los vencimientos en el calendario. <b>Mes</b> muestra cada día; <b>Año</b>, los 12 meses con cuántos hay de cada tipo.' },
      { el: () => [boton('Mes anterior'), boton('Hoy'), boton('Mes siguiente')].filter(Boolean), titulo: 'Moverse', texto: 'Las flechas pasan al mes anterior o al siguiente; <b>Hoy</b> vuelve al actual.' },
      { el: () => enVista('#crono-mes > p'), titulo: 'El resumen del mes', texto: 'Cuántos vencimientos de cada tipo caen en el mes.' },
      { el: () => enVista('.calendario'), titulo: 'El mes', texto: 'Cada día con sus vencimientos en colores: <b>fin de vigencia</b> (azul), <b>cuotas</b> (ámbar, solo con los avisos de cuota prendidos en Opciones) y <b>documentación</b> (violeta). Hoy está resaltado.' },
      { el: () => enVista('.calendario .ev'), titulo: 'Un vencimiento', texto: 'Tocalo para abrir su ficha (la póliza, o el vehículo o cliente del documento). Pasando el mouse se lee completo.' },
      { el: () => enVista('#crono-leyenda'), titulo: 'Estimadas y hechas', texto: 'Las cuotas <b>estimadas</b> (punteadas) salen de la refacturación: la fecha cierta la define cada pago. Lo ya resuelto (cuota pagada, póliza o documento renovados) aparece tachado con ✓.' },
    ],
    'cronograma-anio': () => [
      { el: () => enVista('#crono-encabezado .segmentado'), titulo: 'Vista del año', texto: 'Los 12 meses juntos, para ver de un vistazo qué meses vienen cargados. <b>Mes</b> vuelve a la grilla día por día.' },
      { el: () => enVista('#crono-encabezado .botones'), titulo: 'Moverse', texto: 'Las flechas pasan al año anterior o al siguiente; <b>Hoy</b> vuelve al actual.' },
      { el: () => enVista('#crono-anio'), titulo: 'Los meses', texto: 'Cada tarjeta dice cuántos vencimientos de cada tipo hay, y cuántos ya están hechos o son estimados. Tocá un mes para verlo día por día.' },
      { el: () => enVista('.mes-anio.actual'), titulo: 'Este mes', texto: 'El mes en curso está marcado en azul.' },
    ],

    clientes: () => [
      { el: () => enVista('#lista-clientes'), titulo: 'Clientes', texto: 'Los asegurados. Escribí para buscar por <b>nombre</b>, <b>DNI/CUIT</b> o mail; con un <b>dominio</b> encuentra a su dueño actual.' },
      { el: () => boton('Nuevo cliente'), titulo: 'Nuevo cliente', texto: 'Todo empieza por el cliente: sus vehículos, flotas y pólizas se cargan después, desde su ficha.' },
      { el: () => enVista('#cl-tabla table'), titulo: 'El listado', texto: 'Cada cliente con cuántos vehículos tiene hoy. Tocá el nombre para abrir su ficha.' },
      { el: () => enVista('#cl-tabla .ver-ocultos'), titulo: 'Ver ocultos', texto: 'Los clientes dados de baja no se borran: quedan ocultos. ' + COMO_VER_OCULTOS },
    ],
    'clientes-ficha': () => [
      { el: () => enVista('#ficha-cliente'), titulo: 'Ficha del cliente', texto: 'Todo lo del cliente en una pantalla: datos, vehículos, flotas, pólizas, documentación e historial.' },
      { el: () => cabecera('Editar'), titulo: 'Editar', texto: 'Corrige sus datos. Queda en el historial qué cambió.' },
      { el: () => cabecera('Dar de baja') || cabecera('Reactivar'), titulo: 'Dar de baja', texto: BAJA_NO_ES_ELIMINAR },
      { si: esAdmin, el: () => cabecera('Eliminar'), titulo: 'Eliminar', texto: 'Solo para un cliente cargado por error, sin vehículos, flotas, pólizas ni documentación. Si tiene algo, el sistema no deja: se da de baja.' },
      { el: () => enVista('#cl-datos'), titulo: 'Datos', texto: 'DNI/CUIT, contacto y notas. Abajo, quién lo cargó y quién lo modificó por última vez.' },
      { el: () => enVista('#cl-vehiculos'), titulo: 'Sus vehículos', texto: 'Los que tiene hoy, con <b>por quién está asegurado</b> cada uno (sale de la póliza vigente, propia o de la flota). Los que <b>vendió</b> quedan ocultos: marcá Ver ocultos.' },
      { el: () => boton('Nuevo vehículo', enVista('#cl-vehiculos')), titulo: 'Nuevo vehículo', texto: 'Carga un vehículo ya a nombre de este cliente.' },
      { el: () => enVista('#cl-flotas'), titulo: 'Sus flotas', texto: 'Grupos de sus vehículos que se aseguran juntos con una sola póliza. <b>Nueva flota</b> la crea a su nombre.' },
      { el: () => enVista('#cl-polizas'), titulo: 'Sus pólizas', texto: 'Las pólizas de las que es titular (también las viejas de vehículos que ya vendió). Las anuladas quedan ocultas. <b>Nueva póliza del cliente</b> carga una que no es de un vehículo: un celular, un hogar, un consorcio o una personal (vida, AP…).' },
      { el: () => enVista('#cl-docs'), titulo: 'Documentación', texto: 'Lo que es de la persona, como la <b>licencia de conducir</b>, con su número, su vencimiento y la foto si se subió. <b>Renovar</b> carga la nueva y deja la anterior en el historial (Ver ocultos); <b>Detalle</b> muestra la foto y las renovaciones.' },
      HISTORIAL,
    ],

    vehiculos: () => [
      { el: () => enVista('#ve-q'), titulo: 'Vehículos', texto: 'Los dominios de la cartera. Buscá por dominio (con o sin guiones), marca, modelo o dueño.' },
      { el: () => enVista('#ve-sin')?.closest('label'), titulo: 'Solo sin seguro vigente', texto: 'Deja los que hoy no cubre ninguna póliza, ni propia ni de su flota: los que hay que asegurar.' },
      { el: () => boton('Nuevo vehículo'), titulo: 'Nuevo vehículo', texto: 'Dominio, datos y su dueño. También se carga desde la ficha del cliente o de la flota.' },
      { el: () => enVista('#ve-tabla table'), titulo: 'El listado', texto: 'Cada vehículo con su dueño, su flota, <b>asegurado por</b> (compañía y póliza, directa o de la flota) y el estado del seguro. Tocá el dominio para abrir la ficha.' },
      { el: () => enVista('#ve-tabla .ver-ocultos'), titulo: 'Ver ocultos', texto: 'Los vehículos dados de baja no se borran: quedan ocultos con sus pólizas, fotos e historial. ' + COMO_VER_OCULTOS },
    ],
    'vehiculos-ficha': () => [
      { el: () => enVista('#ficha-vehiculo'), titulo: 'Ficha del vehículo', texto: 'Arriba el dominio y si hoy está asegurado. Abajo: datos, seguro, titulares, flota, pólizas, documentación, fotos e historial.' },
      { el: () => cabecera('Editar'), titulo: 'Editar', texto: 'Corrige marca, modelo, tipo, año o uso. El dueño no se edita: cambia con una venta.' },
      { el: () => cabecera('Vender'), titulo: 'Vender', texto: 'Elegís el comprador y la fecha: se cierra el titular actual, se abre el nuevo y sale de su flota, todo junto. Su póliza directa sigue hasta que venza.' },
      { el: () => cabecera('Nueva póliza'), titulo: 'Nueva póliza', texto: 'Carga una póliza para este vehículo. Si ya lo cubre otra en esas fechas, el sistema no deja: <b>un dominio se asegura con una sola compañía a la vez</b>.' },
      { el: () => cabecera('Dar de baja') || cabecera('Reactivar'), titulo: 'Dar de baja', texto: BAJA_NO_ES_ELIMINAR },
      { el: () => enVista('#ve-seguro'), titulo: 'Seguro', texto: 'Por quién está asegurado hoy (la póliza directa o la de su flota), con la <b>póliza original</b> adjunta si se subió, y por quién estuvo asegurado antes.' },
      { el: () => enVista('#ve-titulares'), titulo: 'Titulares', texto: 'Todos los dueños que tuvo, con las fechas. Uno a la vez: el actual dice "Dueño actual".' },
      { el: () => enVista('#ve-flota'), titulo: 'Flota', texto: 'Si pertenece a una flota, y las que tuvo antes. Se vincula y se saca desde la ficha de la flota.' },
      { el: () => enVista('#ve-polizas'), titulo: 'Pólizas', texto: 'Todas las suyas, con su estado. Las de su flota se ven en la ficha de la flota.' },
      { el: () => enVista('#ve-docs'), titulo: 'Documentación', texto: 'VTV, oblea GNC, cédulas… con su <b>número</b>, su vencimiento (el último día válido) y la foto del papel si se subió (tocala para verla en grande). <b>Renovar</b> carga la nueva y la anterior queda en el historial; <b>Detalle</b> muestra la foto, las renovaciones y el historial; <b>Dar de baja</b> deja de avisar.' },
      { el: () => enVista('#ve-fotos .fotos'), titulo: 'Fotos fijas', texto: 'Frente, laterales y trasera: una vigente por posición. Sirven de constancia del estado del vehículo al asegurarlo y quedan con quién y cuándo las subió.' },
      { el: () => enVista('#ve-fotos .subir'), titulo: 'Subir o reemplazar', texto: 'JPG o PNG. <b>Reemplazar no borra</b>: la anterior se archiva. Se guardan las <b>5 anteriores</b> por posición; al archivar la sexta se elimina la más vieja.' },
      { el: () => enVista('#ve-fotos details.anteriores'), titulo: 'Ver anteriores', texto: 'Las fotos archivadas de esa posición, con su fecha. Tocá una para verla en grande.' },
      { el: () => boton('Agregar foto extra'), titulo: 'Fotos extra', texto: 'Sin límite y con una descripción ("daño puerta trasera", "kilometraje"). No se borran: se dan de baja y quedan en Ver ocultos.' },
      HISTORIAL,
    ],

    flotas: () => [
      { el: () => enVista('#lista-flotas'), titulo: 'Flotas', texto: 'Grupos de vehículos de <b>un mismo cliente</b> que se aseguran con una sola póliza. Tocá el nombre para abrir la ficha.' },
      { el: () => boton('Nueva flota'), titulo: 'Nueva flota', texto: 'Nombre y cliente. Después se le cargan o vinculan los vehículos, y la póliza de la flota.' },
      { el: () => enVista('#lista-flotas .ver-ocultos'), titulo: 'Ver ocultos', texto: 'Las flotas dadas de baja. ' + COMO_VER_OCULTOS },
    ],
    'flotas-ficha': () => [
      { el: () => enVista('#ficha-flota'), titulo: 'Ficha de la flota', texto: 'Su cliente, la póliza que la asegura, sus vehículos, sus pólizas y el historial.' },
      { el: () => enVista('#fl-datos'), titulo: 'Asegurada por', texto: 'La póliza vigente de la flota. <b>Los vehículos de la flota quedan asegurados por esa póliza</b>: no necesitan una propia y de ahí sale su "asegurado por".' },
      { el: () => boton('Nueva póliza de la flota'), titulo: 'Póliza de la flota', texto: 'Una sola póliza para todos. Cubre a cada vehículo mientras pertenezca a la flota.' },
      { el: () => enVista('#fl-vehiculos'), titulo: 'Vehículos de la flota', texto: 'Los que están hoy, con desde cuándo. Un vehículo está en una sola flota a la vez.' },
      { el: () => boton('Cargar vehículo nuevo'), titulo: 'Cargar vehículo nuevo', texto: 'Da de alta un vehículo que ya queda en la flota, a nombre del cliente de la flota.' },
      { el: () => boton('Vincular vehículo existente'), titulo: 'Vincular vehículo existente', texto: 'Suma uno que ya estaba cargado. Solo se ofrecen los vehículos del cliente de la flota.' },
      { el: () => boton('Sacar de la flota'), titulo: 'Sacar de la flota', texto: 'Con la fecha de salida: desde ese día deja de cubrirlo la póliza de la flota. Una venta lo saca sola.' },
      { el: () => enVista('#fl-vehiculos .ver-ocultos'), titulo: 'Los que ya no pertenecen', texto: 'Los que salieron (por venta o porque se sacaron) quedan registrados. ' + COMO_VER_OCULTOS },
      { el: () => enVista('#fl-polizas'), titulo: 'Pólizas de la flota', texto: 'La vigente y las anteriores, con su estado.' },
      { el: () => cabecera('Dar de baja') || cabecera('Reactivar'), titulo: 'Dar de baja', texto: BAJA_NO_ES_ELIMINAR },
      HISTORIAL,
    ],

    polizas: () => [
      { el: () => enVista('#po-q'), titulo: 'Pólizas', texto: 'Buscá por número, dominio, titular, flota, cobertura, marca o modelo del celular, o domicilio del hogar o consorcio.' },
      { el: () => enVista('#po-compania'), titulo: 'Compañía', texto: 'Deja las de una sola aseguradora.' },
      { el: () => enVista('#po-estados'), titulo: 'Por estado', texto: '<b>Vigente</b>, <b>Por vencer</b> (dentro del aviso), <b>A iniciar</b> (una renovación cargada antes de tiempo), <b>Vencida</b>, <b>Renovada</b> y <b>Anulada</b>. Lo calcula el sistema con las fechas: nadie lo marca a mano.' },
      { el: () => enVista('#po-anuladas')?.closest('label'), titulo: 'Incluir anuladas', texto: 'Las anuladas no se borran: no aparecen salvo que lo marques.' },
      { el: () => boton('Nueva póliza'), titulo: 'Nueva póliza', texto: 'Compañía, número y qué cubre: <b>un vehículo, una flota, un celular, un hogar, un consorcio</b> o es personal (vida, AP…). Un dominio se asegura con <b>una sola compañía a la vez</b>: si las fechas chocan con otra póliza, el sistema te dice con cuál.' },
      { el: () => enVista('#po-tabla table'), titulo: 'El listado', texto: 'Cada póliza con su titular, qué cubre (vehículo, flota, celular, hogar, consorcio o personal), la vigencia, el estado y la cuota que sigue. Tocá el número para abrir la ficha.' },
    ],
    'polizas-ficha': () => [
      { el: () => enVista('#ficha-poliza'), titulo: 'Ficha de la póliza', texto: 'Número, compañía y estado. Abajo: datos, cuotas, renovaciones, lo que cubre (los vehículos, o en una personal las personas aseguradas), la póliza original y el historial.' },
      { si: () => ficha().tipo === 'personal', el: () => enVista('#po-asegurados'), titulo: 'Personas aseguradas', texto: 'A quiénes cubre esta póliza personal. El <b>titular</b> (el cliente que la contrata) no queda asegurado solo por serlo: si también está cubierto, se suma con <b>Agregar también al titular</b>. Pueden ser otros clientes o terceros. Abajo se escribe el nombre y el DNI (opcional) y se toca <b>Agregar</b>; si el DNI es de un cliente ya cargado, queda vinculado a su ficha. Quitar a alguien queda en el historial, y al renovar la póliza la lista se copia.' },
      { si: () => ficha().anulada, el: () => enVista('.aviso-rojo'), titulo: 'Anulada', texto: 'Con su motivo. Ya no cubre ni se modifica, pero no se borra.' },
      { si: () => !ficha().anulada, el: () => cabecera('Editar'), titulo: 'Editar', texto: 'Para corregir un dato mal cargado. Si la póliza se renovó, no se edita: se usa <b>Renovar</b>.' },
      { si: () => !ficha().anulada && !ficha().renovada_por_id, el: () => cabecera('Renovar'), titulo: 'Renovar', texto: '<b>Renovar es cargar una póliza nueva</b>, con su número, encadenada a esta y desde el día en que esta termina. Esta no se toca: queda en la cadena.' },
      { si: () => !ficha().anulada, el: () => cabecera('Anular'), titulo: 'Anular', texto: 'Con un motivo obligatorio. Deja de cubrir (libera el vehículo para otra póliza), pero queda registrada.' },
      { si: () => ficha().anulada && esAdmin(), el: () => cabecera('Desanular'), titulo: 'Desanular', texto: 'Solo administrador, para corregir una anulación por error. Vuelve a cubrir si no choca con otra cargada mientras tanto.' },
      { si: esAdmin, el: () => cabecera('Eliminar'), titulo: 'Eliminar', texto: 'Solo para una cargada por error, sin pagos ni renovación. Si no, se anula.' },
      { el: () => enVista('#po-datos'), titulo: 'Datos y vigencia', texto: 'La vigencia va <b>desde</b> un día <b>hasta</b> otro, y el día "hasta" ya no cubre: así la renovación empieza ese mismo día sin superponerse.' },
      { el: () => enVista('#po-cuotas'), titulo: 'Cuotas', texto: '"Cuota n de N" según el plan de pagos. Las cuotas no se generan todas de antemano: <b>cada pago registra el vencimiento de la siguiente</b>. Pagada la última, no avisa más. Los pagos se registran acá estén o no prendidos los avisos de cuota.' },
      { si: () => !ficha().anulada, el: () => enVista('#po-campana'), titulo: 'Campanita: avisos de cuota', texto: 'Prende o apaga los avisos de vencimiento de cuota <b>de esta póliza</b>: prendidos, sus cuotas aparecen en <b>Alertas</b>, en el <b>mail</b> y en el <b>cronograma</b>. Vienen apagados; la renovación copia cómo estaba la anterior.' },
      { si: () => !ficha().anulada && ficha().avisar_cuotas, el: () => enVista('#po-modo-aviso'), titulo: 'Modo de aviso', texto: '<b>Todas las cuotas</b>: avisa el vencimiento de cada una y se registran los pagos. <b>Solo la refacturación</b>: es solo un aviso, <b>sin cargar pagos</b>: cada vez que hay que volver a facturar (trimestral: cada 3 meses, contando desde la cuota 1) avisa en el último mes del período, para pasarle al cliente la cuponera siguiente. La mensual es automática y no avisa.' },
      { si: () => !ficha().anulada && ficha().proxima_cuota != null, el: () => boton('Registrar pago'), titulo: 'Registrar pago', texto: 'Fecha de pago y vencimiento de la cuota siguiente (sugerido con la refacturación). Con los avisos de cuota prendidos, también desde la alerta de la cuota.' },
      { si: () => esAdmin() && ficha().pagos?.length, el: () => boton('Borrar el último pago'), titulo: 'Borrar el último pago', texto: 'Solo administrador, para corregir un pago mal cargado. Los pagos no se editan, y el borrado queda en el historial.' },
      { el: () => enVista('#po-cadena'), titulo: 'Renovaciones', texto: 'La cadena completa: la que esta renueva y la que la renovó, con su estado.' },
      { si: () => ['vehiculo', 'flota'].includes(ficha().tipo), el: () => enVista('#po-cubiertos'), titulo: 'Vehículos cubiertos', texto: 'El vehículo, o los de la flota mientras estuvieron en ella durante la vigencia.' },
      { el: () => enVista('#po-adjunto'), titulo: 'Póliza original', texto: 'Foto o PDF de la póliza que mandó la compañía. La imagen se ve en miniatura y el PDF se abre. La ficha del vehículo muestra la de su póliza vigente.' },
      { el: () => enVista('#po-adjunto .subir'), titulo: 'Subir la póliza', texto: 'JPG, PNG o PDF, hasta 20 MB. Subir otra archiva la anterior (Ver ocultos), no la borra.' },
      HISTORIAL,
    ],

    companias: () => [
      { el: () => enVista('#lista-companias'), titulo: 'Compañías', texto: 'Las aseguradoras con las que trabaja el productor, con cuántas pólizas tiene cada una. Tocá el nombre para abrir la ficha.' },
      { si: esAdmin, el: () => boton('Nueva compañía'), titulo: 'Nueva compañía', texto: 'Solo un administrador maneja las compañías: nombre, CUIT, código de productor, teléfono de siniestros y contacto.' },
      { el: () => enVista('#lista-companias .ver-ocultos'), titulo: 'Ver ocultos', texto: 'Las compañías dadas de baja: no se ofrecen para pólizas nuevas, pero sus pólizas siguen. ' + COMO_VER_OCULTOS },
    ],
    'companias-ficha': () => [
      { el: () => enVista('#ficha-compania'), titulo: 'Ficha de la compañía', texto: 'Sus datos de contacto, los dominios que asegura hoy y todas sus pólizas.' },
      { si: esAdmin, el: () => [cabecera('Editar'), cabecera('Dar de baja') || cabecera('Reactivar'), cabecera('Eliminar')].filter(Boolean), titulo: 'Editar, dar de baja, eliminar', texto: 'Solo administrador. Eliminar solo se puede si no tiene pólizas; si tiene, se da de baja.' },
      { el: () => enVista('#co-datos'), titulo: 'Datos', texto: 'El código de productor y el teléfono de siniestros o auxilio, a mano para cuando haga falta.' },
      { el: () => enVista('#co-dominios'), titulo: 'Dominios asegurados hoy', texto: 'Los vehículos que hoy cubre una póliza de esta compañía, directa o de flota. Se <b>deduce</b> de las pólizas: no se carga a mano.' },
      { el: () => enVista('#co-polizas'), titulo: 'Pólizas', texto: 'Todas las de la compañía, con su estado. Las anuladas quedan ocultas.' },
      HISTORIAL,
    ],

    documentacion: () => [
      { titulo: 'Documentación', texto: 'Los documentos con vencimiento de <b>todos</b> los vehículos y clientes: VTV, licencias, obleas… Se cargan desde la <b>ficha</b> de cada vehículo o cliente; acá se ven juntos.' },
      { el: () => enVista('#doc-tipo'), titulo: 'Tipo', texto: 'Deja un solo tipo de documento. Los tipos los maneja un administrador en Opciones.' },
      { el: () => enVista('#doc-estados'), titulo: 'Estado', texto: '<b>Actuales</b> son los que están en uso (sin renovar ni de baja). También se ven los vencidos, por vencer, renovados y dados de baja.' },
      { el: () => enVista('#doc-tabla table'), titulo: 'El listado', texto: 'Cada documento con su <b>número</b>, su dueño (tocalo para ir a la ficha), cuándo vence (el último día válido), su estado y la foto si tiene. Los cargados antes de que existiera el número dicen <b>sin número</b>: se les pide al corregirlos o renovarlos.' },
      { el: () => botonExacto('Detalle', enVista('#doc-tabla')), titulo: 'Detalle', texto: 'La foto del documento (subir, reemplazar o quitar), las anteriores y la cadena de renovaciones con el número de cada una.' },
      { el: () => botonExacto('Renovar', enVista('#doc-tabla')), titulo: 'Renovar', texto: 'Carga el documento nuevo con su número y su vencimiento. El anterior no se pisa: queda como "renovado" en el historial, con su número y su foto.' },
      { el: () => botonExacto('Editar', enVista('#doc-tabla')), titulo: 'Editar', texto: 'Solo para corregir un dato mal cargado. Si el documento se renovó de verdad, usá Renovar.' },
      { el: () => botonExacto('Dar de baja', enVista('#doc-tabla')), titulo: 'Dar de baja', texto: 'Deja de avisar (por ejemplo, una oblea de GNC que ya no corresponde) pero no se borra.' },
    ],

    usuarios: () => [
      { titulo: 'Usuarios', texto: 'Quiénes entran al sistema. Un <b>usuario</b> usa la app en el día a día; un <b>administrador</b> además la configura, maneja compañías y usuarios, y es el único que elimina.' },
      { el: () => boton('Nuevo usuario'), titulo: 'Nuevo usuario', texto: 'Legajo, nombre y una contraseña provisoria: al entrar por primera vez le pide elegir una propia.' },
      { el: () => enVista('table'), titulo: 'El listado', texto: 'Cada usuario con su rol y su estado. "Contraseña provisoria" quiere decir que todavía no eligió la suya.' },
      { el: () => enVista('.ver-ocultos'), titulo: 'Ver ocultos', texto: 'Los usuarios dados de baja no se borran: quedan ocultos. ' + COMO_VER_OCULTOS },
      { el: () => boton('Editar'), titulo: 'Editar', texto: 'Nombre y si es administrador. El legajo no cambia.' },
      { el: () => boton('Restablecer contraseña'), titulo: 'Restablecer contraseña', texto: 'Para quien se olvidó la suya: le ponés una provisoria, se la pasás, y al entrar elige otra. Se le cierran las sesiones abiertas.' },
      { el: () => boton('Dar de baja') || boton('Reactivar'), titulo: 'Dar de baja', texto: 'Ya no puede entrar, pero <b>lo que registró se conserva</b>. Siempre tiene que quedar al menos un administrador activo.' },
    ],

    opciones: () => [
      { titulo: 'Opciones', texto: 'Ajustes de la app. Se entra desde <b>Opciones</b>, arriba a la derecha. Los avisos, el mail y los tipos de documentación solo los ve y los cambia un administrador.' },
      { el: () => document.getElementById('op-version'), titulo: 'Versión y actualizaciones', texto: 'Qué versión está instalada y si hay una más nueva. Cada vez que arranca, la app la busca sola y al entrar un administrador le pregunta si quiere instalarla '
        + '(si responde <b>Ahora no</b>, no vuelve a preguntar por una semana). <b>Buscar ahora</b> y <b>Actualizar ahora</b> aparecen acá cuando corresponden; la base de datos no se toca.' },
      { si: () => !esAdmin(), el: () => tarjeta('Configuración'), titulo: 'Configuración', texto: 'Los avisos, el resumen por mail y los tipos de documentación los configura un administrador.' },
      { si: esAdmin, el: () => enVista('#op-avisos'), titulo: 'Avisos de vencimiento', texto: 'Un par de números por tipo de alerta (fin de vigencia, cuotas, documentación). Valen para todas las pólizas y documentos: son globales, no por compañía. Cada sección se guarda con su propio botón.' },
      { si: esAdmin, el: () => enVista('#op-ritmo-vigencia [name=aviso_vigencia]')?.closest('label'), titulo: 'Aparece N días antes', texto: 'Cuántos días antes del vencimiento <b>aparece</b> la alerta; desde ahí se ve <b>todos los días</b> hasta resolverla (en la app y en el mail). En fin de vigencia y documentación, N es también cuándo pasan a "por vencer". Entre 1 y 365.' },
      { si: esAdmin, el: () => enVista('#op-ritmo-vigencia [name=urgente_vigencia]')?.closest('label'), titulo: 'En rojo cuando faltan M días', texto: 'Cuándo la alerta se pone <b>en rojo</b> (urgente) y suma al número rojo de la pestaña Alertas. 0 = solo el último día. No puede ser mayor que N.' },
      { si: esAdmin, el: () => [enVista('#op-ritmo-cuota'), enVista('#op-ritmo-documentacion')].filter(Boolean), titulo: 'Cuotas y documentación', texto: 'El mismo par para las cuotas y refacturaciones y para la documentación: cada tipo tiene su propio ritmo. El de cuotas solo cuenta con los avisos de cuota prendidos.' },
      { si: esAdmin, el: () => enVista('#op-destinatarios'), titulo: 'Destinatarios', texto: 'A quiénes les llega el resumen semanal. Un mail por renglón; no se pueden repetir.' },
      { si: esAdmin, el: () => enVista('#op-smtp'), titulo: 'Cuenta SMTP', texto: 'La casilla desde la que sale el mail. Con Gmail hace falta una <b>contraseña de aplicación</b>.' },
      { si: () => esAdmin() && !!(typeof S !== 'undefined' && S.opciones?.smtp_password_error), el: () => enVista('#op-smtp-error'), titulo: 'Hay que volver a cargar la contraseña', texto: 'La contraseña guardada no se puede leer: falta o cambió la clave que la cifra (pasa si se copió solo la base, sin la carpeta data entera). Escribila de nuevo y tocá <b>Guardar cuenta</b>; hasta entonces el resumen no sale.' },
      { si: esAdmin, el: () => enVista('#op-smtp [name=smtp_password]')?.closest('label'), titulo: 'La contraseña', texto: '<b>Nunca se muestra</b> y se guarda <b>cifrada</b>: el cartel dice si está cargada, el campo vacío la conserva y <b>Borrar la contraseña</b> la saca.' },
      { si: esAdmin, el: () => enVista('#op-resumen'), titulo: 'Resumen semanal', texto: 'El día y la hora en que sale solo. Si la app estaba apagada, sale al arrancar; nunca dos veces la misma semana. Abajo, cuándo es el próximo envío.' },
      { si: esAdmin, el: () => enVista('#op-prueba'), titulo: 'Probar', texto: '<b>Mandar prueba</b> envía ahora el resumen de hoy (a un mail o a los destinatarios) para ver que la cuenta funciona. <b>Vista previa</b> muestra lo que saldría, sin mandarlo. Si en el período habitual no vence nada, el resumen trae lo de la semana siguiente y la vista previa lo marca como <b>adelanto</b>.' },
      { si: esAdmin, el: () => enVista('#op-envios'), titulo: 'Envíos', texto: 'Cada mail que salió (o falló, con el motivo), a quién y qué decía.' },
      { si: esAdmin, el: () => enVista('#op-doc-tipos'), titulo: 'Tipos de documentación', texto: 'VTV, licencia, oblea GNC… y los que quieras sumar, indicando si son de vehículos, de clientes o de los dos. Uno de baja ya no se ofrece, pero sus documentos siguen.' },
      { si: esAdmin, el: () => enVista('#op-importar'), titulo: 'Traer datos de otra instalación', texto: 'Para pasar a esta versión los datos de una instalación anterior (la carpeta de la versión vieja, o la carpeta <b>data</b> de otra PC): se escribe la ruta en <b>esta PC servidor</b> y <b>Revisar</b> muestra qué se trae y qué hay acá. <b>Importar</b> reemplaza todo lo de acá (no lo suma) por la base, los adjuntos y la clave de la otra; antes lo respalda en la carpeta data. Después se entra con los usuarios de la base importada.' },
    ],

    // ── formularios del modal ──
    'f-cliente': () => [
      { el: () => campo('apellido_nombre'), titulo: 'Apellido y nombre', texto: 'Obligatorio. Es como aparece en listados, fichas y alertas.' },
      { el: () => campo('documento'), titulo: 'DNI o CUIT', texto: 'Solo números: DNI de 7 u 8 dígitos o CUIT de 11. No se puede repetir: así no quedan dos fichas de la misma persona.' },
      { el: () => [campo('telefono'), campo('mail')], titulo: 'Contacto', texto: 'Teléfono y mail (opcionales). El mail se valida.' },
      { el: () => [campo('domicilio'), campo('notas')], titulo: 'Domicilio y notas', texto: 'Lo que convenga tener a mano ("prefiere WhatsApp").' },
    ],
    'f-vehiculo': () => [
      { si: () => modo() === 'editar', titulo: 'Editar el vehículo', texto: 'Acá se corrigen los datos. El <b>dueño no se cambia</b> desde acá: cambia con una <b>venta</b>, para que quede la historia de titulares.' },
      { si: () => modo() === 'flota', el: () => conTexto('p', 'Se carga en la flota', modal()), titulo: 'Alta en la flota', texto: 'El vehículo se carga ya dentro de la flota, a nombre del cliente de la flota, y queda cubierto por la póliza de la flota.' },
      { el: () => [campo('categoria'), campo('todoterreno')], titulo: 'Categoría', texto: 'Obligatoria. La categoría de la Ley de Tránsito 24.449: L motos, M pasajeros, N carga y O remolques o acoplados. Marcá Todoterreno para agregarle la G (M1G, N1G…): solo se puede en M y N.' },
      { el: () => campo('dominio_propio'), titulo: 'Dominio propio', texto: 'Solo aparece en los remolques (categoría O). Marcalo si el remolque tiene su propia patente; si no, elegís el vehículo que lo lleva.' },
      { el: () => campo('vinculado_a'), titulo: 'Vehículo que lo lleva', texto: 'El remolque sin patente usa la del vehículo que lo lleva, con 101- adelante (101-AB123CD), y queda vinculado a él. Un vehículo puede llevar varios: el segundo queda 101-AB123CD (1), el tercero (2)… Al elegirlo se copia solo su dueño (lo podés cambiar); marca, modelo y año se cargan aparte porque son los del remolque.' },
      { el: () => campo('dominio'), titulo: 'Dominio', texto: 'La patente: AAA123, AA123BB, 123ABC o A123BCD. Podés escribirla con guiones o espacios: se guarda sin ellos. No se repite.' },
      { el: () => [campo('marca'), campo('modelo'), campo('anio')], titulo: 'Marca, modelo y año', texto: 'Opcionales, para reconocerlo en los listados.' },
      { el: () => campo('uso'), titulo: 'Uso', texto: 'Texto libre; al escribir aparecen sugerencias (PARTICULAR, COMERCIAL…).' },
      { si: () => modo() === 'alta', el: () => campo('cliente_id'), titulo: 'Dueño', texto: 'El cliente al que pertenece hoy. Si no existe, cargalo antes en Clientes.' },
      { si: () => modo() !== 'editar', el: () => campo('desde'), titulo: 'Desde', texto: 'Desde cuándo es suyo (o desde cuándo está en la flota). Vacío: hoy.' },
    ],
    'f-venta': () => [
      { el: intro, titulo: 'Qué hace la venta', texto: 'Cierra la titularidad del dueño actual y abre la del comprador, y lo saca de su flota, todo junto. Su póliza directa <b>sigue cubriéndolo</b> hasta que venza: no se anula sola.' },
      { el: () => campo('cliente_id'), titulo: 'Comprador', texto: 'El nuevo dueño. Tiene que estar cargado como cliente.' },
      { el: () => campo('fecha'), titulo: 'Fecha', texto: 'El día de la venta. Vacío: hoy. No puede ser anterior a cuando el vendedor pasó a ser dueño.' },
    ],
    'f-foto': () => [
      { el: () => campo('archivo'), titulo: 'La foto', texto: 'JPG o PNG, hasta 20 MB. Se revisa que el archivo sea de verdad una imagen.' },
      { el: () => campo('descripcion'), titulo: 'Descripción', texto: 'Para saber qué muestra: "daño puerta trasera", "kilometraje"…' },
    ],
    'f-flota': () => [
      { el: () => campo('nombre'), titulo: 'Nombre', texto: 'Por ejemplo "Reparto". No se repite para el mismo cliente.' },
      { si: () => modo() === 'alta', el: () => campo('cliente_id'), titulo: 'Cliente', texto: 'El dueño de los vehículos: una flota es de <b>un solo cliente</b> y solo admite vehículos suyos. Después no se cambia.' },
      { el: () => campo('notas'), titulo: 'Notas', texto: 'Lo que sirva para identificarla.' },
    ],
    'f-vincular': () => [
      { el: intro, titulo: 'Vincular', texto: 'Suma a la flota un vehículo ya cargado. Desde ese día lo cubre la póliza de la flota.' },
      { el: () => campo('vehiculo_id') || conTexto('p', 'no tiene otros vehículos', modal()), titulo: 'Vehículo', texto: 'Solo los del cliente de la flota. Si está en otra flota o queda cubierto dos veces en las mismas fechas, el sistema avisa.' },
      { el: () => campo('desde'), titulo: 'Desde', texto: 'Desde cuándo está en la flota. Vacío: hoy.' },
    ],
    'f-quitar': () => [
      { el: intro, titulo: 'Sacar de la flota', texto: 'No se borra: queda registrado que estuvo (se ve con Ver ocultos). Desde la fecha de salida deja de cubrirlo la póliza de la flota.' },
      { el: () => campo('fecha'), titulo: 'Fecha de salida', texto: 'Vacío: hoy.' },
    ],
    'f-poliza': () => [
      { si: () => modo() === 'renovar', el: intro, titulo: 'Renovación', texto: '<b>Renovar es cargar una póliza nueva</b>, encadenada a la anterior. Se precargó todo menos el número; la anterior no se toca.' },
      { el: () => campo('compania_id'), titulo: 'Compañía', texto: 'Solo las activas. Al renovar se puede cambiar de compañía.' },
      { el: () => campo('numero'), titulo: 'Número', texto: 'Se guarda solo con dígitos ("12,345,678" queda 12345678) y no se repite en la misma compañía. Al renovar, es el número de la póliza <b>nueva</b>.' },
      { si: () => modo() !== 'renovar', el: () => [uno('.cubre', modal()), campo('vehiculo_id'), campo('flota_id')].filter(Boolean), titulo: 'Qué cubre', texto: 'Un vehículo <b>o</b> una flota, nunca las dos cosas; o un bien del cliente: un <b>celular</b> (marca y modelo), un <b>hogar</b> o un <b>consorcio</b> (domicilio); o <b>Personal</b> (vida, accidentes personales…), con lo que asegura en <b>Cobertura</b>. Un cliente puede tener varias de estas a la vez. Un dominio se asegura con <b>una sola compañía a la vez</b>: si las fechas chocan con otra póliza (propia o de su flota), el sistema te dice con cuál.' },
      { si: () => modo() === 'renovar', el: () => conTexto('p', 'Cubre lo mismo', modal()), titulo: 'Qué cubre', texto: 'Lo mismo que la anterior.' },
      { si: () => ['celular', 'hogar', 'consorcio'].includes(modal().querySelector('[name=_cubre]:checked')?.value),
        el: () => [campo('marca'), campo('modelo'), campo('domicilio')].filter(Boolean), titulo: 'Datos del bien', texto: 'Lo que identifica lo asegurado: del <b>celular</b>, la marca y el modelo; del <b>hogar</b> o el <b>consorcio</b>, el domicilio. Son obligatorios, y al renovar se copian.' },
      { el: () => campo('cliente_id'), titulo: 'Titular', texto: 'En un vehículo o una flota, vacío = el dueño; elegí otro solo si la póliza la contrata otra persona. En un bien o una personal es obligatorio: el cliente titular. En una <b>personal</b> el titular la contrata pero <b>no queda asegurado</b> por eso: las personas cubiertas se cargan después, en la ficha de la póliza.' },
      { el: () => [campo('cobertura'), campo('zona_riesgo')], titulo: 'Cobertura y zona', texto: 'Texto libre, como figura en la póliza (TERCEROS, RC…; la localidad).' },
      { el: () => [campo('vigencia_desde'), campo('vigencia_hasta')], titulo: 'Vigencia', texto: 'El plazo en que el seguro cubre. El día "hasta" ya no cubre: la renovación empieza ese mismo día sin chocar. Al renovar, "hasta" vacío = el mismo plazo que la anterior.' },
      { el: () => campo('medio_pago'), titulo: 'Medio de pago', texto: 'Cuponera, CBU, tarjeta…' },
      { el: () => [campo('cantidad_cuotas'), campo('frecuencia_refacturacion'), campo('primer_vencimiento')], titulo: 'Plan de cuotas', texto: 'En cuántas cuotas se paga, cada cuánto se refactura y cuándo vence la primera. Con eso salen las alertas de cuota (con los avisos de cuota prendidos en Opciones); después, <b>cada pago</b> fija el vencimiento siguiente.' },
      { el: () => campo('notas'), titulo: 'Notas', texto: 'Lo que no entre en los otros campos.' },
    ],
    'f-anular': () => [
      { el: intro, titulo: 'Anular', texto: 'La póliza deja de cubrir (el vehículo queda libre para otra) y ya no se modifica. No se borra.' },
      { el: () => campo('motivo'), titulo: 'Motivo', texto: 'Obligatorio: queda registrado en la póliza y en el historial.' },
    ],
    'f-pago': () => [
      { el: intro, titulo: 'La cuota', texto: 'Qué póliza y qué cuota se paga, y cuándo vencía. Este mismo formulario se abre desde la ficha de la póliza y, con los avisos de cuota prendidos, desde la <b>alerta</b> de la cuota.' },
      { el: () => campo('fecha_pago'), titulo: 'Fecha de pago', texto: 'Cuándo se pagó. Por ahora se registra solo la fecha, sin importe.' },
      { el: () => campo('nuevo_vencimiento') || conTexto('p', 'última cuota', modal()), titulo: 'Próximo vencimiento', texto: 'Cuándo vence la cuota siguiente: viene sugerido con la refacturación y se corrige si la compañía dice otra fecha. Es lo que mueve la alerta. En la última cuota no hay próximo.' },
      { el: () => campo('notas'), titulo: 'Notas', texto: 'Opcional: comprobante, medio usado…' },
    ],
    'f-documento': () => [
      { el: intro, titulo: 'Un documento actual por tipo', texto: 'Cada vehículo o cliente tiene uno vigente por tipo. Si ya tiene uno, se <b>renueva</b> desde su renglón; corregir es solo para un dato mal cargado.' },
      { el: () => campo('tipo_id'), titulo: 'Tipo', texto: 'VTV, licencia… Solo se ofrecen los que corresponden (de vehículo o de persona). Los tipos los maneja un administrador en Opciones.' },
      { el: () => campo('numero'), titulo: 'Número', texto: '<b>Obligatorio</b>: el n.º de oblea, de licencia, del certificado de VTV… como figura en el papel. Aparece en los listados, en la alerta y en el mail. Un documento viejo cargado sin número lo pide al corregirlo.' },
      { el: () => campo('vencimiento'), titulo: 'Vence', texto: 'El <b>último día válido</b>: ese día todavía vale; desde el siguiente está vencido.' },
      { el: () => campo('archivo'), titulo: 'Foto del documento', texto: '<b>Opcional</b>: una foto o un escaneo del papel (JPG, PNG o PDF, hasta 20 MB). Al corregir, elegir otra la <b>reemplaza</b> y la anterior queda guardada. También se sube después, desde <b>Detalle</b>.' },
      { el: () => campo('notas'), titulo: 'Notas', texto: 'Planta, categoría de la licencia…' },
    ],
    'f-doc-renovar': () => [
      { el: intro, titulo: 'Renovar', texto: 'La renovación es un registro nuevo: el actual no se pisa y queda en el historial como "renovado", con su número y su foto.' },
      { el: () => campo('numero'), titulo: 'Número del nuevo', texto: '<b>Obligatorio</b>: el número del documento <b>nuevo</b> (la oblea o la licencia renovada traen otro).' },
      { el: () => campo('vencimiento'), titulo: 'Nuevo vencimiento', texto: 'El del documento nuevo (último día válido); tiene que ser posterior al actual.' },
      { el: () => campo('archivo'), titulo: 'Foto del nuevo', texto: '<b>Opcional</b>: la foto o el PDF del papel nuevo. La renovación empieza sin foto: la del anterior se queda con el anterior.' },
      { el: () => campo('notas'), titulo: 'Notas', texto: 'Opcional.' },
    ],
    'f-doc-foto': () => [
      { el: intro, titulo: 'Detalle del documento', texto: 'Sus datos, la foto del papel, las renovaciones y el historial. Se abre con <b>Detalle</b> desde la ficha del vehículo o del cliente, o desde Documentación.' },
      { el: () => uno('#doc-datos', modal()), titulo: 'Número y vencimiento', texto: 'Se corrigen con <b>Editar</b> en el renglón del documento; uno nuevo se carga con <b>Renovar</b>.' },
      { si: () => !!S.documento?.foto, el: () => uno('#doc-foto .adjunto', modal()), titulo: 'La foto', texto: 'La imagen en miniatura (tocala para verla en grande) o el botón para abrir el PDF, con quién la subió y cuándo.' },
      { el: () => campo('archivo'), titulo: 'Subir o reemplazar', texto: 'JPG, PNG o PDF, hasta 20 MB. <b>Reemplazar no borra</b>: la anterior queda entre las anteriores. A un documento de baja no se le suben fotos; a uno renovado sí, para guardar el papel viejo.' },
      { si: () => !!S.documento?.foto, el: () => botonExacto('Quitar la foto', modal()), titulo: 'Quitar la foto', texto: 'El documento queda sin foto, pero la foto <b>no se borra</b>: pasa a las anteriores.' },
      { si: () => !!S.documento?.fotos_anteriores?.length, el: () => uno('#doc-foto .ver-ocultos', modal()), titulo: 'Fotos anteriores', texto: 'Las reemplazadas o quitadas, ocultas. Marcá <b>Ver ocultos</b> y tocá una para abrirla.' },
      { el: () => uno('#doc-cadena', modal()), titulo: 'Renovaciones', texto: 'La cadena completa, del más viejo al más nuevo, con el número y el vencimiento de cada uno. Tocá otro para ver el suyo.' },
      { el: () => uno('#doc-historial', modal()), titulo: 'Historial', texto: 'Quién lo cargó, corrigió, renovó o le cambió la foto, y cuándo.' },
    ],
    'f-doc-tipo': () => [
      { el: () => campo('nombre'), titulo: 'Nombre', texto: 'No se repite (sin importar mayúsculas).' },
      { el: () => campo('aplica_a'), titulo: 'Es de', texto: 'Si se carga a un <b>vehículo</b> (VTV), a un <b>cliente</b> (licencia) o a cualquiera de los dos.' },
    ],
    'f-compania': () => [
      { el: () => campo('nombre'), titulo: 'Nombre', texto: 'No se repite (sin importar mayúsculas).' },
      { el: () => campo('cuit'), titulo: 'CUIT', texto: '11 dígitos, opcional.' },
      { el: () => [campo('codigo_productor'), campo('telefono_siniestros')], titulo: 'Datos de trabajo', texto: 'El código de productor y el teléfono de siniestros o auxilio, a mano para cuando haga falta.' },
      { el: () => [campo('telefono'), campo('mail'), campo('web')], titulo: 'Contacto', texto: 'Teléfono, mail y el portal de la compañía.' },
    ],
    'f-usuario': () => [
      { el: () => campo('legajo'), titulo: 'Legajo', texto: 'Con este número entra al sistema. No se puede repetir ni cambiar después.' },
      { el: () => campo('nombre'), titulo: 'Nombre', texto: 'Cómo aparece en la app y en el historial ("cargado por…").' },
      { si: () => modo() === 'alta', el: () => campo('password'), titulo: 'Contraseña provisoria', texto: 'Mínimo 6 caracteres. Se la pasás a la persona y, al entrar por primera vez, la app le pide elegir una propia.' },
      { el: () => campo('es_admin'), titulo: 'Administrador', texto: 'Marcalo solo para quien tiene que configurar el sistema, manejar compañías y usuarios, y eliminar lo cargado por error.' },
    ],
    'f-restablecer': () => [
      { el: () => campo('password'), titulo: 'Contraseña provisoria', texto: 'Mínimo 6. Se la pasás y al entrar elige una propia. Se le cierran las sesiones abiertas.' },
    ],
    'f-password': () => [
      { el: () => campo('actual'), titulo: 'Contraseña actual', texto: 'La que usaste para entrar (si es la primera vez, la provisoria que te pasaron).' },
      { el: () => [campo('nueva'), campo('repetida')], titulo: 'La nueva', texto: 'Mínimo 6 caracteres y distinta de la actual. Se escribe dos veces para no equivocarse. Al guardarla se cierran tus otras sesiones abiertas.' },
    ],
  };

  // ── tour completo: el flujo real de trabajo, navegando entre pantallas ──
  // Compañía -> Cliente -> Vehículo o Flota -> Póliza -> Alertas y Cronograma -> pago desde la alerta -> Renovar ->
  // Documentación -> Opciones -> Ayuda. Cada paso lleva `ir` (la pantalla donde se muestra): el motor la abre y espera.
  // Los pasos de una ficha buscan un ejemplo con datos (ejemplo()); con la base vacía caen en el listado y, como el
  // tour no saltea pasos sin elemento, se explican igual en el centro: los textos están escritos para leerse así.
  /** La pestaña del menú; si está dentro de "Más", el botón "Más". */
  const menu = v => uno(`#menu a[data-vista="${v}"]`) || document.getElementById('menu-mas-boton');
  const BUSCAR = {   // dónde buscar un ejemplo de cada ficha, y cuál conviene mostrar
    companias: ['/api/companias', x => x.activa && x.polizas],
    clientes: ['/api/clientes', x => x.activo && x.vehiculos],
    vehiculos: ['/api/vehiculos', x => x.activo && x.asegurado_por && !x.flota_id],
    flotas: ['/api/flotas', x => x.activa && x.vehiculos],
    polizas: ['/api/polizas', x => !x.anulada && x.vencimiento_cuota && ['vigente', 'por_vencer'].includes(x.estado)],
  };

  const TOUR = () => {
    const elegidos = new Map();   // un mismo ejemplo para todo el recorrido
    const ejemplo = tipo => async () => {
      if (!elegidos.has(tipo)) {
        const [ruta, mejor] = BUSCAR[tipo];
        let id = null;
        try { const xs = await api(ruta); id = (xs.find(mejor) || xs[0])?.id ?? null; } catch { /* sin datos: el listado */ }
        elegidos.set(tipo, id);
      }
      const id = elegidos.get(tipo);
      return id ? `${tipo}/${id}` : tipo;
    };
    return [
      { ir: 'inicio', titulo: 'Tour completo', texto: 'Un recorrido por <b>toda la app</b> en el orden en que se trabaja, abriendo cada pantalla. Salís cuando quieras con <b>Saltar</b> o Esc, y te movés con las flechas ← →.' },
      { ir: 'inicio', titulo: 'Cómo se conecta todo', texto: 'Las <b>compañías</b> emiten pólizas. Un <b>cliente</b> es dueño de <b>vehículos</b> (y puede agruparlos en <b>flotas</b>). Una <b>póliza</b> cubre un vehículo o una flota, '
        + 'un bien del cliente (celular, hogar, consorcio) o es <b>personal</b>, con sus personas aseguradas. De sus fechas salen solas las <b>alertas</b> y el <b>cronograma</b> '
        + '(y de sus cuotas, si se prenden en Opciones). Nada de eso se marca a mano.' },
      { ir: 'inicio', el: () => document.getElementById('menu'), titulo: 'Las pestañas', texto: 'Arriba, las pantallas del día a día. Flotas, Compañías, Documentación y Usuarios están en <b>Más</b>.' },

      { ir: 'companias', el: () => enVista('#lista-companias'), titulo: '1 · Compañías', texto: 'Las aseguradoras (La Segunda, ATM y las que se sumen), con su código de productor y teléfono de siniestros. Las maneja un administrador; se llega desde <b>Más</b>.' },
      { ir: ejemplo('companias'), el: () => enVista('#co-dominios'), titulo: 'Lo que asegura cada una', texto: 'La ficha de una compañía muestra los <b>dominios que asegura hoy</b>. No se cargan a mano: salen de sus pólizas vigentes.' },

      { ir: 'clientes', el: () => enVista('#lista-clientes'), titulo: '2 · Clientes', texto: 'Todo empieza por el asegurado. Se busca por nombre, DNI/CUIT, mail o el dominio de uno de sus vehículos.' },
      { ir: ejemplo('clientes'), el: () => enVista('#cl-vehiculos'), titulo: 'La ficha del cliente', texto: 'Junta sus vehículos (con <b>por quién está asegurado</b> cada uno), sus flotas, sus pólizas y su documentación. Desde acá se le carga un vehículo, una flota o una póliza del cliente (celular, hogar, consorcio o personal).' },

      { ir: ejemplo('vehiculos'), el: () => enVista('#ve-titulares'), titulo: '3 · Vehículos', texto: 'Cada dominio tiene <b>un dueño a la vez</b>. Cuando se vende, la <b>venta</b> cierra un titular y abre el otro, y la historia queda en la ficha.' },
      { ir: ejemplo('vehiculos'), el: () => enVista('#ve-fotos'), titulo: 'Sus fotos', texto: 'Cuatro fijas (frente, laterales, trasera) y extras con descripción. Reemplazar no borra: se guardan las <b>5 anteriores</b> por posición, como constancia del estado del vehículo.' },
      { ir: ejemplo('vehiculos'), el: () => enVista('#ve-seguro'), titulo: 'Asegurado por', texto: 'Sale de la póliza vigente que lo cubre, propia o de su flota, con la póliza original adjunta. Si no hay ninguna, dice <b>Sin seguro vigente</b>.' },
      { ir: ejemplo('flotas'), el: () => enVista('#fl-vehiculos'), titulo: '… o una Flota', texto: 'Varios vehículos de <b>un mismo cliente</b> asegurados con una sola póliza. Los de la flota no necesitan póliza propia: <b>los cubre la de la flota</b> mientras pertenezcan a ella.' },

      { ir: 'polizas', el: () => boton('Nueva póliza'), titulo: '4 · Pólizas', texto: 'Cada póliza cubre <b>un vehículo o una flota</b>, o un bien del cliente (celular, hogar, consorcio), o es <b>personal</b> (vida, AP…). Un dominio se asegura con <b>una sola compañía a la vez</b>: si las fechas chocan con otra póliza, el sistema no la deja cargar.' },
      { ir: 'polizas', el: () => enVista('#po-estados'), titulo: 'Los estados', texto: 'Vigente, por vencer, a iniciar, vencida, renovada o anulada: el sistema los calcula con las fechas.' },
      { ir: ejemplo('polizas'), el: () => enVista('#po-datos'), titulo: 'Vigencia', texto: 'Desde y hasta: el día "hasta" ya no cubre, así la renovación empieza ese día sin superponerse.' },
      { ir: 'polizas', titulo: 'Pólizas personales', texto: 'En una <b>personal</b> (vida, accidentes personales…) el cliente es el <b>titular</b>: la contrata, pero no queda asegurado por eso. En la ficha de la póliza, el cuadro <b>Personas aseguradas</b> lista a quiénes cubre, con un renglón abajo para cargar otra: el titular si también está cubierto, otros clientes o terceros.' },
      { ir: ejemplo('polizas'), el: () => enVista('#po-cuotas'), titulo: 'Plan de cuotas', texto: '"Cuota n de N". No se generan todas de antemano: <b>cada pago registra el vencimiento de la siguiente</b>, y con eso se mueven la alerta y el cronograma (si la póliza tiene prendida la campanita de avisos de cuota).' },
      { ir: ejemplo('polizas'), el: () => enVista('#po-adjunto'), titulo: 'La póliza original', texto: 'Foto o PDF de la póliza que mandó la compañía. La ficha de cada vehículo cubierto la muestra.' },

      { ir: 'alertas', el: () => [enVista('#al-vencida'), enVista('#al-urgente'), enVista('#al-proxima')].filter(Boolean)[0], titulo: '5 · Alertas', texto: 'Lo que vence pronto o ya venció: vigencias, documentación, vehículos sin seguro y, si se prenden en Opciones, cuotas, con la anticipación de Opciones. El número rojo de la pestaña dice cuántas son urgentes o vencidas.' },
      { ir: 'alertas', el: () => boton('Cargar pago'), titulo: 'El pago se carga desde la alerta', texto: 'Con los avisos de cuota prendidos, en una alerta de cuota <b>Cargar pago</b> abre el formulario con el próximo vencimiento sugerido. Al guardarlo la alerta se resuelve y, si quedan cuotas, aparece la siguiente cuando corresponda.' },
      { ir: 'cronograma', el: () => enVista('.calendario'), titulo: '6 · Cronograma', texto: 'Los mismos vencimientos en el calendario, mes a mes o el año entero. Las cuotas (con los avisos de cuota prendidos) aparecen <b>estimadas</b> (punteadas) hasta que el pago anterior fija la fecha real.' },

      { ir: ejemplo('polizas'), el: () => cabecera('Renovar'), titulo: '7 · Renovar', texto: '<b>Renovar es cargar una póliza nueva</b>, con número nuevo, encadenada a la anterior, que no se pisa. Se hace desde la ficha o desde la alerta de fin de vigencia; la cadena queda a la vista.' },

      { ir: 'documentacion', el: () => enVista('#lista-documentos'), titulo: '8 · Documentación', texto: 'VTV, licencias, obleas… de todos los vehículos y clientes, con su vencimiento. Avisan como las pólizas. Se llega desde <b>Más</b>.' },
      { ir: ejemplo('vehiculos'), el: () => enVista('#ve-docs'), titulo: 'Se carga en la ficha', texto: 'Cada documento se carga en la ficha de su vehículo o cliente, con su <b>número</b> (obligatorio) y, si querés, la <b>foto</b> del papel. <b>Renovar</b> carga el nuevo y deja el anterior en el historial.' },

      { ir: 'opciones', si: esAdmin, el: () => enVista('#op-avisos'), titulo: '9 · Opciones: avisos', texto: 'Los avisos de <b>cuota</b> vienen apagados: se prenden acá. Por cada tipo de alerta, dos números: <b>aparece N días antes</b> (y se ve todos los días desde ahí) y <b>en rojo cuando faltan M días o menos</b>. Es una configuración <b>global</b>, para todas las pólizas y documentos.' },
      { ir: 'opciones', si: esAdmin, el: () => enVista('#op-resumen'), titulo: 'El mail semanal', texto: 'Con la cuenta SMTP y los destinatarios cargados, el resumen de vencimientos sale solo el día y la hora elegidos. Se puede probar y ver cada envío.' },
      { ir: 'opciones', si: () => !esAdmin(), el: () => document.getElementById('op-version'), titulo: '9 · Opciones', texto: 'La versión instalada. Los avisos y el mail semanal los configura un administrador.' },
      { ir: 'usuarios', si: esAdmin, el: () => menu('usuarios'), titulo: 'Usuarios', texto: 'Quiénes entran (en <b>Más</b>). Un administrador además configura, maneja compañías y usuarios, y elimina lo cargado por error. Siempre queda al menos un administrador activo.' },

      { ir: 'clientes', titulo: 'Nada se pierde', texto: '<b>Dar de baja no es eliminar</b>: oculta y conserva todo (se ve con Ver ocultos). Eliminar es solo para algo cargado por error y sin nada vinculado. Y cada ficha tiene su <b>historial de cambios</b>.' },
      { ir: 'inicio', el: () => document.getElementById('ayuda-boton'), titulo: 'Ayuda en cada pantalla', texto: 'El botón <b>Ayuda</b> explica, control por control, la pantalla en la que estés, y cada formulario tiene el suyo junto al título. Este tour se puede repetir cuando quieras.' },
    ];
  };

  /** Qué pasos corresponden a lo que se ve: el formulario del modal si hay uno abierto, si no la pantalla según el hash
   *  (listado o ficha; el cronograma, según la vista de mes o de año). */
  function claveActual() {
    const form = modal()?.open && modal().querySelector('form[id]');
    if (form && PASOS[form.id]) return form.id;
    const [v, param] = (location.hash.slice(1) || 'inicio').split('/');
    let k = v;
    if (v === 'cronograma' && typeof S !== 'undefined' && S.crono?.vista === 'anio') k = 'cronograma-anio';
    else if (param && PASOS[v + '-ficha']) k = v + '-ficha';
    return PASOS[k] ? k : 'inicio';
  }

  function ayudaPantalla() {
    if (abierto()) return;
    // si se toca mientras la pantalla todavía dice "Cargando…", se espera un poco a que termine
    let intentos = 0;
    const probar = () => {
      if (cargando() && ++intentos < 40) return setTimeout(probar, 100);
      iniciar(PASOS[claveActual()]());
    };
    probar();
  }

  function ayudaModal() {
    const form = modal().querySelector('form[id]');
    if (form && PASOS[form.id]) iniciar(PASOS[form.id]());
  }

  // ── los botones ──
  document.addEventListener('click', ev => {
    if (ev.target.closest('#ayuda-boton')) ayudaPantalla();
    else if (ev.target.closest('#tour-boton')) { if (!abierto()) iniciar(TOUR(), { completo: true }); }
    else if (ev.target.closest('.ayuda-boton-modal')) ayudaModal();
  });

  // Los formularios del modal que tienen recorrido reciben su botón "Ayuda" junto al título, apenas se abren.
  const cuerpo = document.getElementById('modal-cuerpo');
  if (cuerpo) new MutationObserver(() => {
    const form = cuerpo.querySelector('form[id]'), h2 = cuerpo.querySelector('h2');
    if (!form || !PASOS[form.id] || !h2 || h2.querySelector('.ayuda-boton-modal')) return;
    h2.insertAdjacentHTML('beforeend', ' <button type="button" class="ayuda-boton ayuda-boton-modal" title="Cómo se usa este formulario"><span class="ayuda-icono">?</span> Ayuda</button>');
  }).observe(cuerpo, { childList: true });

  // Esc con el recorrido abierto cierra el recorrido, no el modal; y si el modal se cierra, el recorrido también.
  const dlg = modal();
  if (dlg) {
    dlg.addEventListener('cancel', ev => { if (abierto() && dentroDelModal) { ev.preventDefault(); cerrar(); } }, true);
    dlg.addEventListener('close', () => { if (dentroDelModal) cerrar(); });
  }

  /** Para el chequeo de pasos huérfanos (CLAUDEREADME 8.H); la app no lo usa. Los pasos de `clave` (o de lo que se ve)
   *  que corresponden según `si` y no encuentran su elemento visible. */
  function revisar(clave = claveActual()) {
    const lista = PASOS[clave] ? PASOS[clave]() : [];
    const aplican = lista.filter(corresponde);
    return { clave, total: lista.length, aplican: aplican.length,
      huerfanos: aplican.filter(p => p.el && !elementos(p).length).map(p => p.titulo) };
  }

  window.Ayuda = { pantalla: ayudaPantalla, tour: () => iniciar(TOUR(), { completo: true }), iniciar, cerrar,
    revisar, claveActual, claves: () => Object.keys(PASOS), pasosTour: TOUR, elementos, corresponde };
})();
