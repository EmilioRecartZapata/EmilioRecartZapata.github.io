/* =====================================================================
 *  Puerta de acceso al estudio online (JATOS)
 *
 *  ┌─ LEE ESTO ANTES DE CAMBIAR NADA ──────────────────────────────────┐
 *  │ Esta página es estática: cualquiera puede leer este archivo.      │
 *  │ Por eso hay dos modos, y solo uno protege de verdad:              │
 *  │                                                                   │
 *  │  mode: 'token'   El participante pega el código que le mandaste.  │
 *  │                  El código ES el identificador del study link de  │
 *  │                  JATOS, así que aquí NO se guarda ningún secreto. │
 *  │                  Es el único modo realmente seguro. Recomendado.  │
 *  │                                                                   │
 *  │  mode: 'shared'  Un código compartido abre un enlace que SÍ está  │
 *  │                  escrito más abajo. Cómodo para pilotear, pero    │
 *  │                  cualquiera que mire el código fuente lo ve.      │
 *  │                  Úsalo solo si no te importa que el enlace salga. │
 *  └───────────────────────────────────────────────────────────────────┘
 * ===================================================================== */
(() => {
  'use strict';

  const CONFIG = {
    // Dirección de tu servidor JATOS, sin barra final.
    // Local para probar: 'http://localhost:9000'
    // TEMPORAL: tunel de prueba hacia el JATOS del computador de Emilio.
    // Muere al cerrar el tunel. Para produccion, pon aqui tu servidor JATOS
    // definitivo (p. ej. https://jatos.mindprobe.eu) y vuelve a publicar.
    jatosBase: 'https://message-finished-hair-transformation.trycloudflare.com',

    mode: 'token',          // 'token' (seguro) | 'shared' (cómodo)

    // Solo para mode: 'shared'. El enlace queda visible en este archivo.
    shared: {
      code: 'TET2026',
      studyLink: '',        // p. ej. 'https://tu-jatos.org/publix/abc123.../start'
    },

    // ¿Se abre en la misma pestaña o en una nueva? Misma pestaña evita
    // que el bloqueador de pop-ups la cierre.
    sameTab: true,

    // Antes de mandar a nadie al servidor, comprueba que conteste.
    // Sin esto, si el servidor esta apagado el participante aterriza en la
    // pantalla de error del navegador y cree que la pagina esta rota.
    // El chequeo es best-effort: si falla, igual se ofrece el enlace a mano,
    // porque un falso negativo no puede dejar fuera a alguien que si podia entrar.
    preflight: true,
    preflightTimeoutMs: 6000,
  };

  const $ = (s, el = document) => el.querySelector(s);
  const host = $('#gate');
  if (!host) return;

  const norm = (s) => s.trim().replace(/\s+/g, '').replace(/^["'<]|[">']$/g, '');

  /* El código puede ser el id del study link, o el enlace entero pegado. */
  function buildUrl(code) {
    const c = norm(code);
    if (!c) return null;

    if (CONFIG.mode === 'shared') {
      if (c.toUpperCase() !== CONFIG.shared.code.toUpperCase()) return null;
      return CONFIG.shared.studyLink || null;
    }

    // modo token: el código ES el "study code" que genera JATOS
    // (JATOS → tu estudio → Study Links → New Study Links; p. ej. bmQZOcb4syA)
    if (/^https?:\/\//i.test(c)) return c;              // pegó el enlace completo
    if (!/^[A-Za-z0-9._-]{6,}$/.test(c)) return null;   // forma plausible de study code
    const base = CONFIG.jatosBase.replace(/\/+$/, '');
    return `${base}/publix/${encodeURIComponent(c)}`;
  }

  const input = Object.assign(document.createElement('input'), {
    type: 'text', id: 'gate-code', placeholder: 'Access code',
    autocomplete: 'off', autocapitalize: 'none', spellcheck: false,
  });
  const button = Object.assign(document.createElement('button'), {
    type: 'submit', className: 'gate-btn', textContent: 'Start the study',
  });
  const msg = Object.assign(document.createElement('p'), { className: 'gate-msg' });

  const form = document.createElement('form');
  form.className = 'gate-form';
  form.append(input, button);
  host.append(form, msg);

  function fail(text) {
    msg.textContent = text;
    msg.className = 'gate-msg bad';
    input.focus();
    input.select();
  }

  /* ¿Contesta el servidor del estudio?
   * Va en modo no-cors: no podemos leer la respuesta (es otro origen), pero sí
   * distinguir "contestó algo" de "no existe / no responde", que es justo el
   * fallo que nos interesa: el túnel caído. */
  async function serverResponde(base) {
    if (!CONFIG.preflight) return true;
    const ctrl = new AbortController();
    const to = setTimeout(() => ctrl.abort(), CONFIG.preflightTimeoutMs);
    try {
      await fetch(base.replace(/\/+$/, '') + '/', {
        mode: 'no-cors', cache: 'no-store', redirect: 'follow', signal: ctrl.signal,
      });
      return true;
    } catch {
      return false;                       // DNS muerto, conexión rechazada o timeout
    } finally {
      clearTimeout(to);
    }
  }

  /* Servidor caído: se lo decimos con todas sus letras y le dejamos el enlace
     por si el chequeo se equivocó. */
  function offline(url) {
    msg.className = 'gate-msg bad';
    msg.replaceChildren(
      document.createTextNode(
        'The study server is not responding right now. This is usually temporary — ' +
        'it runs on a lab machine that is not always on. Please try again later, ' +
        'or write to the address below and we will tell you when it is back. '),
      Object.assign(document.createElement('a'), {
        href: url, textContent: 'Try opening it anyway', rel: 'noopener',
      }));
    button.disabled = false;
    button.textContent = 'Try again';
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();

    if (CONFIG.jatosBase.includes('TU-SERVIDOR-JATOS') || !CONFIG.jatosBase.startsWith('http')) {
      fail('This study is not open yet. Please check back, or write to the address below.');
      return;
    }

    const url = buildUrl(input.value);
    if (!url) {
      fail('That code was not recognised. Check it and try again — or write to us if it keeps failing.');
      return;
    }

    msg.textContent = 'Opening the study…';
    msg.className = 'gate-msg ok';
    button.disabled = true;

    if (!(await serverResponde(CONFIG.jatosBase))) { offline(url); return; }

    if (CONFIG.sameTab) location.href = url;
    else {
      const w = window.open(url, '_blank', 'noopener');
      if (!w) location.href = url;          // el navegador bloqueó la pestaña nueva
      button.disabled = false;
      msg.textContent = 'The study opened in a new tab.';
    }
  });

  // ?code=XXXX abre directo: útil para el enlace que mandas por correo
  const pre = new URLSearchParams(location.search).get('code');
  if (pre) { input.value = pre; form.requestSubmit(); }
})();
