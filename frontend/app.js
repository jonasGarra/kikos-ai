/* =========================================================
   Kikos AI v2 — Frontend PWA + SSE Streaming + Agente Seguro
   Sin credenciales hardcodeadas · Sincronizado con SQLite
   ========================================================= */
(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);

  /* ---------------------------------------------------------
     1. ICONOS SVG
     --------------------------------------------------------- */
  const ICONOS = {
    panelLeft: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
    folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    home: '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 22V12h6v10"/>',
    chevronRight: '<path d="m9 18 6-6-6-6"/>',
    chevronDown: '<path d="m6 9 6 6 6-6"/>',
    messageSquare: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
    paperclip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
    mic: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/>',
    arrowUp: '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    square: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    zap: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
    lightbulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    sparkles: '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>',
    fileText: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
    terminal: '<polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/>',
    cpu: '<rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/><path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/>',
  };

  function icono(nombre, tam = 18) {
    return '<svg class="icon" viewBox="0 0 24 24" width="' + tam + '" height="' + tam +
      '" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      (ICONOS[nombre] || '') + '</svg>';
  }

  document.querySelectorAll('[data-icon]').forEach((n) => {
    n.innerHTML = icono(n.dataset.icon, Number(n.dataset.size) || 18);
  });

  /* ---------------------------------------------------------
     2. CONFIGURACIÓN Y ESTADO
     --------------------------------------------------------- */
  const MODOS = {
    rapido: { nombre: 'Rápido', descripcion: 'Modelos gratis ultrarrápidos', icono: 'zap' },
    pensativo: { nombre: 'Pensativo', descripcion: 'Smart Router por especialidad', icono: 'lightbulb' },
    ultra: { nombre: 'Ultra', descripcion: 'Máxima capacidad y razonamiento', icono: 'sparkles' },
  };

  const PREFS_KEY = 'kikos-ai-prefs-v2';
  const TOKEN_KEY = 'kikos-ai-token-v2';

  function loadPrefs() {
    try {
      const p = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}');
      return {
        theme: p.theme === 'light' ? 'light' : 'dark',
        mode: MODOS[p.mode] ? p.mode : 'pensativo',
        model: typeof p.model === 'string' ? p.model : 'auto',
        agentMode: !!p.agentMode,
        barraOculta: !!p.barraOculta,
      };
    } catch {
      return { theme: 'dark', mode: 'pensativo', model: 'auto', agentMode: false, barraOculta: false };
    }
  }

  const prefs = loadPrefs();
  function savePrefs() {
    try { localStorage.setItem(PREFS_KEY, JSON.stringify(prefs)); } catch {}
  }

  const state = {
    token: sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || null,
    authRequired: true,
    needsSetup: false,
    projects: [],
    expandedProjects: new Set(),
    activeProjectId: null,
    activeSubId: null,
    activeConvId: null,
    messages: [],
    models: [],
    providers: {},
    busqueda: '',
    streaming: false,
    abortCtrl: null,
    drafts: {},
    sysInfo: null,
  };

  /* ---------------------------------------------------------
     3. UTILIDADES DOM Y AVISOS
     --------------------------------------------------------- */
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === 'class') node.className = v;
      else if (k === 'html') node.innerHTML = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else if (v === true) node.setAttribute(k, '');
      else if (v !== false && v != null) node.setAttribute(k, String(v));
    }
    for (const ch of children.flat()) {
      if (ch == null || ch === false) continue;
      node.append(ch.nodeType ? ch : document.createTextNode(String(ch)));
    }
    return node;
  }

  function norm(s) {
    return (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  }

  function formatBytes(b) {
    if (!b || b < 1024) return (b || 0) + ' B';
    if (b < 1048576) return Math.round(b / 1024) + ' KB';
    return (b / 1048576).toFixed(1) + ' MB';
  }

  let avisoTimer = null;
  function toast(msg) {
    const box = $('#aviso');
    box.textContent = msg;
    box.classList.add('visible');
    clearTimeout(avisoTimer);
    avisoTimer = setTimeout(() => box.classList.remove('visible'), 3800);
  }

  /* ---------------------------------------------------------
     4. CLIENTE API CON AUTH
     --------------------------------------------------------- */
  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (state.token) headers['Authorization'] = 'Bearer ' + state.token;
    if (opts.body && !(opts.body instanceof FormData) && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (res.status === 401 && state.authRequired) {
      logout(true);
      throw new Error('Sesión expirada');
    }
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch { data = { message: text }; }
    if (!res.ok) {
      throw new Error(data.detail || data.message || 'Error HTTP ' + res.status);
    }
    return data;
  }

  /* ---------------------------------------------------------
     5. AUTENTICACIÓN REAL (LOGIN / SETUP INICIAL)
     --------------------------------------------------------- */
  const authOverlay = $('#authOverlay');
  const authForm = $('#authForm');
  const authUser = $('#authUser');
  const authPass = $('#authPass');
  const authError = $('#authError');

  function showAuthModal(isSetup) {
    state.needsSetup = isSetup;
    $('#authSubtitle').textContent = isSetup
      ? 'Configuración inicial: crea tu usuario administrador local'
      : 'Inicia sesión con tu cuenta local';
    $('#authSubmit').textContent = isSetup ? 'Crear administrador' : 'Iniciar sesión';
    $('#authHint').textContent = isSetup
      ? 'Tu contraseña se guarda cifrada con scrypt en SQLite local.'
      : 'Protegido con JWT y límite anti fuerza bruta.';
    authError.textContent = '';
    authOverlay.hidden = false;
    authUser.focus();
  }

  function logout(silent = false) {
    state.token = null;
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
    if (state.authRequired) {
      showAuthModal(false);
      if (!silent) toast('Sesión cerrada.');
    }
  }

  authForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    authError.textContent = '';
    const username = authUser.value.trim();
    const password = authPass.value;
    const endpoint = state.needsSetup ? '/api/auth/setup' : '/login';
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        authError.textContent = data.detail || data.message || 'Error de autenticación';
        return;
      }
      state.token = data.token;
      sessionStorage.setItem(TOKEN_KEY, data.token);
      localStorage.setItem(TOKEN_KEY, data.token);
      authPass.value = '';
      authOverlay.hidden = true;
      await bootstrapApp();
    } catch {
      authError.textContent = 'No se pudo conectar con el servidor Kikos AI.';
    }
  });

  /* ---------------------------------------------------------
     6. RENDERIZADOR MARKDOWN SEGURO (CERO XSS)
     --------------------------------------------------------- */
  function escapeHtml(s) {
    return (s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function renderInline(line) {
    let out = escapeHtml(line);
    // Código inline
    out = out.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
    // Enlaces seguros solo http/https
    out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    // Negrita y cursiva
    out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    out = out.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    return out;
  }

  function renderMarkdown(raw) {
    const frag = document.createDocumentFragment();
    if (!raw) return frag;

    // Separamos bloques de código ```lang ... ```
    const parts = raw.split(/(```[\w+-]*\n[\s\S]*?```)/g);
    parts.forEach((part) => {
      const codeMatch = part.match(/^```([\w+-]*)\n([\s\S]*?)```$/);
      if (codeMatch) {
        const lang = codeMatch[1] || 'código';
        const code = codeMatch[2].replace(/\n$/, '');
        const btnCopy = el('button', {
          type: 'button',
          class: 'btn-copiar',
          onclick: async () => {
            try {
              await navigator.clipboard.writeText(code);
              btnCopy.textContent = 'Copiado';
              setTimeout(() => { btnCopy.textContent = 'Copiar'; }, 1500);
            } catch {
              toast('No se pudo copiar al portapapeles.');
            }
          },
        }, 'Copiar');
        const pre = el('pre', {}, el('code', {}, code));
        frag.append(
          el('div', { class: 'code-card' },
            el('div', { class: 'code-head' }, el('span', {}, lang), btnCopy),
            pre
          )
        );
        return;
      }

      const lines = part.split('\n');
      let listEl = null;
      let listTag = null;
      const flushList = () => {
        if (listEl) { frag.append(listEl); listEl = null; listTag = null; }
      };

      lines.forEach((line) => {
        const trimmed = line.trim();
        if (!trimmed) { flushList(); return; }

        const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
        if (hMatch) {
          flushList();
          const h = document.createElement('h' + hMatch[1].length);
          h.innerHTML = renderInline(hMatch[2]);
          frag.append(h);
          return;
        }
        if (trimmed.startsWith('> ')) {
          flushList();
          const bq = document.createElement('blockquote');
          bq.innerHTML = renderInline(trimmed.slice(2));
          frag.append(bq);
          return;
        }
        const ulMatch = trimmed.match(/^[-*]\s+(.+)$/);
        if (ulMatch) {
          if (listTag !== 'ul') { flushList(); listTag = 'ul'; listEl = document.createElement('ul'); }
          const li = document.createElement('li');
          li.innerHTML = renderInline(ulMatch[1]);
          listEl.append(li);
          return;
        }
        const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
        if (olMatch) {
          if (listTag !== 'ol') { flushList(); listTag = 'ol'; listEl = document.createElement('ol'); }
          const li = document.createElement('li');
          li.innerHTML = renderInline(olMatch[1]);
          listEl.append(li);
          return;
        }
        flushList();
        const p = document.createElement('p');
        p.innerHTML = renderInline(line);
        frag.append(p);
      });
      flushList();
    });

    return frag;
  }

  /* ---------------------------------------------------------
     7. NAVEGACIÓN DE PROYECTOS / SUBPROYECTOS / CHATS (SQLite)
     --------------------------------------------------------- */
  function findProject(id) { return state.projects.find((p) => p.id === id) || null; }
  function findSub(subId) {
    for (const p of state.projects) {
      const s = (p.subprojects || []).find((x) => x.id === subId);
      if (s) return { project: p, sub: s };
    }
    return null;
  }
  function getDraft(key) {
    if (!state.drafts[key]) state.drafts[key] = { text: '', files: [] };
    return state.drafts[key];
  }

  async function refreshTree() {
    const data = await api('/api/tree');
    state.projects = data.projects || [];
    if (state.projects.length && state.expandedProjects.size === 0) {
      state.projects.forEach((p) => state.expandedProjects.add(p.id));
    }
    if (!findSub(state.activeSubId)) {
      const firstProj = state.projects[0];
      const firstSub = firstProj && firstProj.subprojects && firstProj.subprojects[0];
      state.activeProjectId = firstProj ? firstProj.id : null;
      state.activeSubId = firstSub ? firstSub.id : null;
      state.activeConvId = firstSub && firstSub.conversations && firstSub.conversations[0]
        ? firstSub.conversations[0].id
        : null;
    }
    renderSidebar();
    renderHeader();
  }

  async function loadConversation(convId) {
    if (!convId) {
      state.activeConvId = null;
      state.messages = [];
      renderSidebar();
      renderHeader();
      renderMessages();
      return;
    }
    const data = await api('/api/conversations/' + convId);
    state.activeConvId = data.conversation.id;
    state.activeProjectId = data.scope.project_id;
    state.activeSubId = data.scope.subproject_id;
    state.messages = data.messages || [];
    renderSidebar();
    renderHeader();
    renderMessages();
    updateComposer();
  }

  function actionBtn(ic, title, fn, danger = false) {
    return el('button', {
      type: 'button',
      class: 'fila-accion' + (danger ? ' peligro' : ''),
      title,
      'aria-label': title,
      html: icono(ic, 14),
      onclick: (ev) => { ev.stopPropagation(); fn(); },
    });
  }

  function renderSidebar() {
    const list = $('#listaProyectos');
    list.replaceChildren();
    const q = norm(state.busqueda.trim());
    let shown = 0;

    state.projects.forEach((proj) => {
      const matchProj = !q || norm(proj.name).includes(q);
      const subs = (proj.subprojects || []).filter((s) => {
        if (matchProj) return true;
        if (norm(s.name).includes(q)) return true;
        return (s.conversations || []).some((c) => norm(c.title).includes(q));
      });
      if (q && !matchProj && subs.length === 0) return;
      shown++;
      const expanded = q ? true : state.expandedProjects.has(proj.id);

      const projRow = el('div', { class: 'fila' + (proj.id === state.activeProjectId ? ' activa' : '') },
        el('button', {
          type: 'button',
          class: 'fila-principal',
          onclick: () => {
            if (state.expandedProjects.has(proj.id)) state.expandedProjects.delete(proj.id);
            else state.expandedProjects.add(proj.id);
            renderSidebar();
          },
        },
          el('span', { class: 'flecha' + (expanded ? ' abierta' : ''), html: icono('chevronRight', 15) }),
          el('span', { class: 'fila-icono', html: icono(proj.is_general ? 'home' : 'folder', 16) }),
          el('span', { class: 'fila-texto' }, proj.name)
        ),
        !proj.is_general && el('div', { class: 'fila-acciones' },
          actionBtn('plus', 'Nuevo subproyecto', () => openCreateSub(proj.id)),
          actionBtn('pencil', 'Renombrar proyecto', () => openRenameProject(proj)),
          actionBtn('trash', 'Eliminar proyecto', () => openDeleteProject(proj), true)
        )
      );

      const subBox = el('div', { class: 'subproyectos' });
      if (expanded) {
        if (subs.length === 0) subBox.append(el('p', { class: 'sub-vacio' }, 'Sin subproyectos'));
        subs.forEach((sub) => {
          const isSubActive = sub.id === state.activeSubId;
          subBox.append(
            el('div', { class: 'fila' + (isSubActive && !state.activeConvId ? ' activa' : '') },
              el('button', {
                type: 'button',
                class: 'fila-principal',
                onclick: () => {
                  state.activeProjectId = proj.id;
                  state.activeSubId = sub.id;
                  const firstConv = sub.conversations && sub.conversations[0];
                  loadConversation(firstConv ? firstConv.id : null);
                  if (isMobile()) toggleSidebar(false);
                },
              },
                el('span', { class: 'fila-icono', html: icono('folder', 14) }),
                el('span', { class: 'fila-texto' }, sub.name)
              ),
              el('div', { class: 'fila-acciones' },
                actionBtn('plus', 'Nueva conversación', () => startNewChat(proj.id, sub.id)),
                !sub.is_general && actionBtn('pencil', 'Renombrar subproyecto', () => openRenameSub(sub)),
                !sub.is_general && actionBtn('trash', 'Eliminar subproyecto', () => openDeleteSub(sub), true)
              )
            )
          );

          const convs = sub.conversations || [];
          if (convs.length) {
            const convBox = el('div', { class: 'conversaciones' });
            convs.forEach((c) => {
              const activeConv = c.id === state.activeConvId;
              convBox.append(
                el('div', { class: 'fila fila-conv' + (activeConv ? ' activa' : '') },
                  el('button', {
                    type: 'button',
                    class: 'fila-principal',
                    onclick: () => {
                      loadConversation(c.id);
                      if (isMobile()) toggleSidebar(false);
                    },
                  },
                    el('span', { class: 'fila-icono', html: icono('messageSquare', 13) }),
                    el('span', { class: 'fila-texto' }, c.title)
                  ),
                  el('div', { class: 'fila-acciones' },
                    actionBtn('pencil', 'Renombrar chat', () => openRenameConv(c)),
                    actionBtn('trash', 'Eliminar chat', () => openDeleteConv(c), true)
                  )
                )
              );
            });
            subBox.append(convBox);
          }
        });
      }

      list.append(el('div', { class: 'proyecto' }, projRow, expanded ? subBox : null));
    });

    if (shown === 0) list.append(el('p', { class: 'sin-resultados' }, 'Sin resultados.'));
  }

  function startNewChat(projectId, subId) {
    state.activeProjectId = projectId;
    state.activeSubId = subId;
    state.activeConvId = null;
    state.messages = [];
    renderSidebar();
    renderHeader();
    renderMessages();
    updateComposer();
    if (!isMobile()) $('#texto').focus();
  }

  function renderHeader() {
    const ruta = $('#rutaActual');
    ruta.replaceChildren();
    const found = findSub(state.activeSubId);
    if (!found) return;
    ruta.append(
      el('span', { class: 'ruta-proyecto' }, found.project.name),
      el('span', { class: 'ruta-sep', html: icono('chevronRight', 14) }),
      el('span', { class: 'ruta-sub' }, found.sub.name)
    );
  }

  /* ---------------------------------------------------------
     8. MENSAJES, HERRAMIENTAS Y TARJETAS DE APROBACIÓN
     --------------------------------------------------------- */
  function createApprovalCard(ap) {
    const card = el('div', { class: 'approval-card' });
    const statusBadge = el('span', { class: 'meta-badge' }, ap.status === 'pending' ? 'Requiere tu permiso' : ap.status);
    const resultBox = el('div', { class: 'approval-result', hidden: !ap.result }, ap.result ? JSON.stringify(ap.result, null, 2) : '');
    const btnApprove = el('button', { type: 'button', class: 'btn btn-sm btn-ok' }, 'Aprobar y ejecutar');
    const btnReject = el('button', { type: 'button', class: 'btn btn-sm btn-secundario' }, 'Rechazar');
    const btns = el('div', { class: 'approval-btns', hidden: ap.status !== 'pending' }, btnApprove, btnReject);

    btnApprove.addEventListener('click', async () => {
      btnApprove.disabled = true;
      btnReject.disabled = true;
      try {
        const res = await api('/api/approvals/' + ap.id + '/approve', { method: 'POST' });
        const updated = res.approval;
        ap.status = updated.status;
        ap.result = updated.result;
        statusBadge.textContent = 'Aprobado';
        btns.hidden = true;
        resultBox.hidden = false;
        resultBox.textContent = updated.result.output || ('Guardado: ' + (updated.result.path || 'OK'));
        toast('Acción ejecutada correctamente.');
      } catch (err) {
        toast('Error: ' + err.message);
        btnApprove.disabled = false;
        btnReject.disabled = false;
      }
    });

    btnReject.addEventListener('click', async () => {
      btnApprove.disabled = true;
      btnReject.disabled = true;
      try {
        await api('/api/approvals/' + ap.id + '/reject', { method: 'POST' });
        ap.status = 'rejected';
        statusBadge.textContent = 'Rechazado';
        btns.hidden = true;
        toast('Acción rechazada.');
      } catch (err) {
        toast('Error: ' + err.message);
      }
    });

    card.append(
      el('div', { class: 'approval-head' }, el('strong', {}, ap.summary), statusBadge),
      el('p', { class: 'approval-reason' }, ap.reason),
      el('pre', { class: 'approval-preview' }, ap.preview),
      btns,
      resultBox
    );
    return card;
  }

  function renderMessageNode(msg, isLastAssistant) {
    if (msg.role === 'user') {
      const burbuja = el('div', { class: 'burbuja' });
      if (msg.attachments && msg.attachments.length) {
        burbuja.append(
          el('div', { class: 'adjuntos' },
            msg.attachments.map((a) => el('span', { class: 'archivo' },
              el('span', { html: icono('fileText', 14) }),
              el('span', {}, a.name),
              el('span', {}, formatBytes(a.size))
            ))
          )
        );
      }
      const txt = el('div', { class: 'msg-texto' });
      txt.append(renderMarkdown(msg.content));
      burbuja.append(txt);
      return el('div', { class: 'msg usuario' }, burbuja);
    }

    const body = el('div', { class: 'msg-cuerpo' });
    const meta = msg.meta || {};

    if (meta.tool_events && meta.tool_events.length) {
      body.append(
        el('div', { class: 'tool-strip' },
          meta.tool_events.map((te) => el('span', { class: 'tool-chip ' + (te.status || 'ok'), title: te.summary || '' },
            el('span', { html: icono('terminal', 12) }),
            te.tool + (te.args && te.args.path ? ' · ' + te.args.path : '')
          ))
        )
      );
    }

    const txt = el('div', { class: 'msg-texto' });
    txt.append(renderMarkdown(msg.content));
    body.append(txt);

    if (meta.approvals && meta.approvals.length) {
      meta.approvals.forEach((ap) => body.append(createApprovalCard(ap)));
    }

    const pie = el('div', { class: 'msg-pie' });
    if (meta.model) pie.append(el('span', { class: 'meta-badge' }, meta.model));
    if (meta.latency_ms) pie.append(el('span', { class: 'meta-badge' }, (meta.latency_ms / 1000).toFixed(1) + 's'));
    if (meta.fallback) pie.append(el('span', { class: 'meta-badge' }, 'Fallback automático'));
    if (meta.redactions > 0) pie.append(el('span', { class: 'meta-badge dlp' }, 'DLP: ' + meta.redactions + ' secreto(s) protegido(s)'));
    if (isLastAssistant && !state.streaming && state.activeConvId) {
      pie.append(el('button', { type: 'button', class: 'btn-regen', onclick: () => sendChat({ regenerate: true }) }, 'Regenerar'));
    }
    if (pie.childNodes.length) body.append(pie);

    return el('div', { class: 'msg ia' }, el('span', { class: 'avatar' }, el('img', { src: '/icon.svg', alt: 'Kikos AI' })), body);
  }

  function renderMessages() {
    const box = $('#mensajes');
    box.replaceChildren();
    if (state.messages.length === 0) {
      const suggestions = [
        { label: 'Inspeccionar estructura del proyecto', prompt: 'Lista los archivos de este workspace y explícame la arquitectura del proyecto.', agent: true },
        { label: 'Estado del sistema y Docker', prompt: 'Comprueba el estado del sistema (CPU, RAM, disco y contenedores Docker activos).', agent: true },
        { label: 'Revisar git status y cambios', prompt: 'Ejecuta git_inspect para ver el estado y últimos commits del repositorio.', agent: true },
        { label: 'Charla rápida', prompt: 'Explícame cómo funciona el modo WAL en SQLite en 4 puntos claros.', agent: false },
      ];
      box.append(
        el('div', { class: 'bienvenida' },
          el('div', { class: 'bienvenida-logo' }, el('img', { src: '/icon.svg', alt: 'Kikos AI' })),
          el('h1', {}, '¿Qué construimos hoy?'),
          el('p', {}, 'Modelos gratuitos auto-cargados con fallback automático y agente local sandboxed con protección anti-fugas.'),
          el('div', { class: 'chips-sugerencias' },
            suggestions.map((s) => el('button', {
              type: 'button',
              class: 'chip-sug',
              onclick: () => {
                if (s.agent && !prefs.agentMode) toggleAgentMode(true);
                $('#texto').value = s.prompt;
                updateComposer();
                sendChat();
              },
            }, s.label))
          )
        )
      );
      return;
    }

    let lastAssistantIdx = -1;
    state.messages.forEach((m, i) => { if (m.role === 'assistant') lastAssistantIdx = i; });
    state.messages.forEach((m, i) => box.append(renderMessageNode(m, i === lastAssistantIdx)));
    const chat = $('#zonaChat');
    chat.scrollTop = chat.scrollHeight;
  }

  /* ---------------------------------------------------------
     9. ENVÍO CON STREAMING SSE REAL + BOTÓN DETENER
     --------------------------------------------------------- */
  function readFileLocal(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = (e) => resolve(e.target.result);
      reader.onerror = () => reject(new Error('No se pudo leer ' + file.name));
      if (file.type.startsWith('image/')) reader.readAsDataURL(file);
      else reader.readAsText(file);
    });
  }

  async function sendChat({ regenerate = false } = {}) {
    if (state.streaming) return;
    const found = findSub(state.activeSubId);
    if (!found) return toast('Crea o selecciona un subproyecto primero.');

    const textarea = $('#texto');
    const draft = getDraft(state.activeSubId);
    const prompt = regenerate ? '' : textarea.value.trim();
    const files = regenerate ? [] : draft.files.slice();
    if (!regenerate && !prompt && files.length === 0) return;

    const attachments = [];
    const images = [];
    for (const f of files) {
      try {
        const content = await readFileLocal(f);
        if (f.type.startsWith('image/')) images.push({ name: f.name, data: content });
        else attachments.push({ name: f.name, content });
      } catch (err) {
        toast(err.message);
      }
    }

    if (!regenerate) {
      state.messages.push({
        role: 'user',
        content: prompt,
        attachments: files.map((f) => ({ name: f.name, size: f.size })),
      });
      textarea.value = '';
      draft.text = '';
      draft.files = [];
      adjustHeight();
      renderAttachments();
    } else if (state.messages.length && state.messages[state.messages.length - 1].role === 'assistant') {
      state.messages.pop();
    }

    // Burbuja viva para streaming
    const liveMsg = {
      role: 'assistant',
      content: '',
      meta: { model: prefs.model !== 'auto' ? prefs.model : 'Seleccionando modelo gratis...', tool_events: [], approvals: [], redactions: 0 },
    };
    state.messages.push(liveMsg);
    state.streaming = true;
    state.abortCtrl = new AbortController();
    updateComposer();
    renderMessages();

    // Referencia directa al nodo vivo para actualizar sin re-renderizar toda la lista
    const box = $('#mensajes');
    const liveNode = box.lastElementChild;
    const liveTextEl = liveNode.querySelector('.msg-texto');
    const liveBody = liveNode.querySelector('.msg-cuerpo');
    const statusLine = el('div', { class: 'escribiendo' },
      el('span', { class: 'escribiendo-puntos' }, el('span'), el('span'), el('span')),
      el('span', {}, prefs.agentMode ? 'Agente inspeccionando...' : 'Conectando con modelo gratis...')
    );
    liveTextEl.append(statusLine);

    const payload = {
      prompt,
      mode: prefs.mode,
      model: prefs.model,
      agent_mode: prefs.agentMode,
      regenerate,
      conversation_id: state.activeConvId,
      subproject_id: state.activeSubId,
    };
    if (attachments.length) payload.attachments = attachments;
    if (images.length) payload.images = images;

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: Object.assign(
          { 'Content-Type': 'application/json' },
          state.token ? { Authorization: 'Bearer ' + state.token } : {}
        ),
        body: JSON.stringify(payload),
        signal: state.abortCtrl.signal,
      });

      if (res.status === 401 && state.authRequired) {
        logout(true);
        return;
      }
      if (!res.ok || !res.body) {
        throw new Error('Error HTTP ' + res.status);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      let firstToken = false;
      let toolStrip = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split('\n\n');
        buffer = chunks.pop() || '';

        for (const chunk of chunks) {
          const line = chunk.split('\n').find((l) => l.startsWith('data:'));
          if (!line) continue;
          let ev;
          try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }

          if (ev.type === 'init' && ev.conversation) {
            state.activeConvId = ev.conversation.id;
          } else if (ev.type === 'route') {
            liveMsg.meta.model = ev.display_name || ev.model;
            statusLine.lastChild.textContent = 'Modelo: ' + liveMsg.meta.model;
          } else if (ev.type === 'tool_start') {
            statusLine.lastChild.textContent = 'Ejecutando herramienta: ' + ev.tool + '...';
          } else if (ev.type === 'tool_result') {
            liveMsg.meta.tool_events.push(ev);
            if (!toolStrip) {
              toolStrip = el('div', { class: 'tool-strip' });
              liveBody.insertBefore(toolStrip, liveTextEl);
            }
            toolStrip.append(
              el('span', { class: 'tool-chip ' + (ev.status || 'ok') },
                el('span', { html: icono('terminal', 12) }),
                ev.tool + (ev.args && ev.args.path ? ' · ' + ev.args.path : '')
              )
            );
          } else if (ev.type === 'approval_required' && ev.approval) {
            liveMsg.meta.approvals.push(ev.approval);
            liveBody.append(createApprovalCard(ev.approval));
          } else if (ev.type === 'redaction') {
            liveMsg.meta.redactions += ev.count || 0;
            toast('DLP protegió ' + (ev.count || 1) + ' secreto(s) antes de enviarlo al modelo.');
          } else if (ev.type === 'token') {
            if (!firstToken) {
              firstToken = true;
              statusLine.remove();
            }
            liveMsg.content += ev.text || '';
            liveTextEl.replaceChildren(renderMarkdown(liveMsg.content));
            const chat = $('#zonaChat');
            chat.scrollTop = chat.scrollHeight;
          } else if (ev.type === 'done') {
            liveMsg.content = ev.reply || liveMsg.content;
            liveMsg.meta = ev.meta || liveMsg.meta;
            if (ev.conversation) state.activeConvId = ev.conversation.id;
          } else if (ev.type === 'error') {
            liveMsg.content = '**Error:** ' + (ev.message || 'Fallo al generar respuesta.');
          }
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        if (!liveMsg.content) liveMsg.content = '*(Respuesta detenida por el usuario)*';
      } else {
        liveMsg.content = '**Error de conexión:** ' + err.message;
      }
    } finally {
      state.streaming = false;
      state.abortCtrl = null;
      updateComposer();
      renderMessages();
      refreshTree().catch(() => {});
      refreshModels(false).catch(() => {});
    }
  }

  /* ---------------------------------------------------------
     10. MODELOS GRATUITOS + TELEMETRÍA + PANELES
     --------------------------------------------------------- */
  async function refreshModels(force = false) {
    const data = await api(force ? '/api/models/refresh' : '/api/models', { method: force ? 'POST' : 'GET' });
    state.models = data.models || [];
    state.providers = data.providers || {};
    const healthy = state.models.filter((m) => m.healthy).length;
    const dot = $('#estadoPunto');
    dot.className = 'estado-punto ' + (healthy > 0 ? 'ok' : 'err');
    $('#etiquetaPool').textContent = healthy > 0
      ? healthy + ' gratis activos'
      : 'Sin modelos (configura .env)';
    updateExactModelLabel();
  }

  async function refreshSystemInfo() {
    try {
      const info = await api('/api/system/info');
      state.sysInfo = info;
      const dCount = (info.docker_containers || []).length;
      $('#sysMiniText').textContent = `CPU ${info.cpu_percent}% · RAM ${info.ram_percent}%` + (dCount ? ` · ${dCount} Docker` : '');
    } catch {
      $('#sysMiniText').textContent = 'Sistema local';
    }
  }

  function openModelsPanel() {
    $('#panelTitulo').textContent = 'Modelos gratuitos auto-cargados';
    const refBtn = $('#panelRefresh');
    refBtn.hidden = false;
    refBtn.onclick = async () => {
      refBtn.disabled = true;
      await refreshModels(true);
      refBtn.disabled = false;
      openModelsPanel();
      toast('Catálogo de modelos gratuitos actualizado.');
    };

    const body = $('#panelContenido');
    body.replaceChildren();

    // Proveedores
    const provCard = el('div', { class: 'panel-card' },
      el('h3', {}, 'Proveedores conectados (Modo Híbrido)'),
      el('div', { class: 'provider-grid' },
        Object.entries(state.providers).map(([name, st]) => {
          const ok = st.reachable && st.count > 0;
          const label = ok ? `${name}: ${st.count}` : (st.configured ? `${name}: sin conexión` : `${name}: sin API key`);
          return el('span', { class: 'provider-pill' + (ok ? ' ok' : '') }, label);
        })
      )
    );
    body.append(provCard);

    // Lista de modelos
    const listCard = el('div', { class: 'panel-card' }, el('h3', {}, `Pool disponible (${state.models.length})`));
    if (state.models.length === 0) {
      listCard.append(el('p', { class: 'modal-texto' },
        'No se detectó ningún modelo gratuito activo. Levanta OmniRoute (`docker compose up -d`), Ollama local o añade una API key gratuita en `.env` (OPENROUTER_API_KEY, GROQ_API_KEY o GEMINI_API_KEY) y pulsa Actualizar.'
      ));
    } else {
      state.models.forEach((m) => {
        const status = m.healthy
          ? (m.avg_latency_ms ? `${m.avg_latency_ms} ms` : 'Online')
          : `Cooldown ${m.cooldown_seconds}s`;
        listCard.append(
          el('div', { class: 'model-row' },
            el('div', {},
              el('strong', {}, m.name),
              el('div', { class: 'model-caps' }, `${m.provider} · ${m.capabilities.join(', ')}`)
            ),
            el('span', { class: 'meta-badge' }, status)
          )
        );
      });
    }
    body.append(listCard);
    $('#panelFondo').hidden = false;
  }

  async function openAgentPanel() {
    $('#panelTitulo').textContent = 'Agente del sistema y Seguridad Anti-fugas';
    $('#panelRefresh').hidden = true;
    const body = $('#panelContenido');
    body.replaceChildren(el('p', { class: 'modal-texto' }, 'Cargando configuración de seguridad...'));
    $('#panelFondo').hidden = false;

    try {
      const [cfg, audit, sys] = await Promise.all([
        api('/api/agent/config'),
        api('/api/agent/audit?limit=25'),
        api('/api/system/info').catch(() => null),
      ]);
      body.replaceChildren();

      body.append(
        el('div', { class: 'panel-card' },
          el('h3', {}, 'Sandbox autorizado (KIKOS_ALLOWED_PATHS)'),
          el('p', { class: 'modal-texto' }, 'El agente solo puede leer o proponer cambios dentro de estas carpetas. Archivos sensibles (.env, claves SSH/PEM, credenciales) y escapes por symlinks están bloqueados siempre, y el filtro DLP enmascara tokens antes de enviar nada a LLMs externos.'),
          el('pre', { class: 'approval-preview' }, (cfg.allowed_paths || []).join('\n') || '(ninguna)')
        )
      );

      if (sys) {
        const dockerLines = (sys.docker_containers || []).map((c) => `• ${c.name} (${c.image}) — ${c.status}`).join('\n') || '(sin contenedores activos)';
        body.append(
          el('div', { class: 'panel-card' },
            el('h3', {}, 'Telemetría del sistema local'),
            el('pre', { class: 'approval-preview' },
              `OS: ${sys.os}\nCPU: ${sys.cpu_percent}% (${sys.cpu_cores} hilos)\nRAM: ${sys.ram_used_gb} / ${sys.ram_total_gb} GB (${sys.ram_percent}%)\nDisco: ${sys.disk_used_gb} / ${sys.disk_total_gb} GB (${sys.disk_percent}%)\nUptime: ${sys.uptime_hours} h\nDocker:\n${dockerLines}`
            )
          )
        );
      }

      const evCard = el('div', { class: 'panel-card' }, el('h3', {}, 'Registro de auditoría reciente'));
      const events = audit.events || [];
      if (!events.length) {
        evCard.append(el('p', { class: 'modal-texto' }, 'Todavía no se ha ejecutado ninguna herramienta del agente.'));
      } else {
        events.forEach((ev) => {
          evCard.append(
            el('div', { class: 'model-row' },
              el('div', {},
                el('strong', {}, `${ev.tool} (${ev.status})`),
                el('div', { class: 'model-caps' }, ev.detail)
              ),
              el('span', { class: 'model-caps' }, (ev.ts || '').slice(11, 19))
            )
          );
        });
      }
      body.append(evCard);
    } catch (err) {
      body.replaceChildren(el('p', { class: 'modal-error' }, err.message));
    }
  }

  /* ---------------------------------------------------------
     11. SELECTORES DE MODO, MODELO EXACTO Y AGENTE
     --------------------------------------------------------- */
  function updateModeButton() {
    const m = MODOS[prefs.mode] || MODOS.pensativo;
    $('#iconoModo').innerHTML = icono(m.icono, 15);
    $('#etiquetaModo').textContent = m.nombre;
  }

  function updateExactModelLabel() {
    if (prefs.model === 'auto') {
      $('#etiquetaModeloExacto').textContent = 'Auto (Gratis)';
      return;
    }
    const found = state.models.find((m) => m.id === prefs.model);
    $('#etiquetaModeloExacto').textContent = found ? found.name : 'Auto (Gratis)';
    if (!found) { prefs.model = 'auto'; savePrefs(); }
  }

  function toggleAgentMode(forceVal) {
    prefs.agentMode = typeof forceVal === 'boolean' ? forceVal : !prefs.agentMode;
    savePrefs();
    $('#btnToggleAgente').setAttribute('aria-pressed', String(prefs.agentMode));
  }

  function renderModeMenu() {
    const menu = $('#menuModo');
    menu.replaceChildren();
    Object.entries(MODOS).forEach(([k, m]) => {
      const sel = k === prefs.mode;
      menu.append(
        el('button', {
          type: 'button',
          class: 'opcion-modelo' + (sel ? ' elegida' : ''),
          onclick: () => {
            prefs.mode = k;
            savePrefs();
            updateModeButton();
            menu.hidden = true;
          },
        },
          el('span', { html: icono(m.icono, 18) }),
          el('span', { class: 'opcion-texto' }, el('strong', {}, m.nombre), el('small', {}, m.descripcion)),
          sel && el('span', { html: icono('check', 15) })
        )
      );
    });
  }

  function renderExactModelMenu() {
    const menu = $('#menuModeloExacto');
    menu.replaceChildren();
    const items = [{ id: 'auto', name: 'Auto (Smart Router Gratis)', provider: 'Rotación automática con fallback', healthy: true }]
      .concat(state.models);
    items.forEach((m) => {
      const sel = m.id === prefs.model;
      menu.append(
        el('button', {
          type: 'button',
          class: 'opcion-modelo' + (sel ? ' elegida' : ''),
          onclick: () => {
            prefs.model = m.id;
            savePrefs();
            updateExactModelLabel();
            menu.hidden = true;
          },
        },
          el('span', { class: 'opcion-texto' },
            el('strong', {}, m.name),
            el('small', {}, m.healthy ? m.provider : `${m.provider} (en pausa ${m.cooldown_seconds}s)`)
          ),
          sel && el('span', { html: icono('check', 15) })
        )
      );
    });
  }

  /* ---------------------------------------------------------
     12. MODALES CRUD
     --------------------------------------------------------- */
  const modal = {
    bg: $('#modalFondo'), form: $('#modalForm'), title: $('#modalTitulo'), text: $('#modalTexto'),
    field: $('#modalCampo'), label: $('#modalEtiqueta'), input: $('#modalInput'), err: $('#modalError'),
    accept: $('#modalAceptar'), cb: null,
  };

  function openModal(opts) {
    modal.title.textContent = opts.title;
    modal.text.textContent = opts.text || '';
    modal.field.hidden = !opts.label;
    modal.err.textContent = '';
    if (opts.label) {
      modal.label.textContent = opts.label;
      modal.input.value = opts.value || '';
      modal.input.placeholder = opts.placeholder || '';
    }
    modal.accept.textContent = opts.okText || 'Aceptar';
    modal.accept.classList.toggle('peligro', !!opts.danger);
    modal.cb = opts.onOk;
    modal.bg.hidden = false;
    if (opts.label) { modal.input.focus(); modal.input.select(); }
  }

  function closeModal() { modal.bg.hidden = true; modal.cb = null; }

  modal.form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const cb = modal.cb;
    try {
      if (!modal.field.hidden) {
        const val = modal.input.value.trim();
        if (!val) { modal.err.textContent = 'Escribe un nombre.'; return; }
        closeModal();
        if (cb) await cb(val);
      } else {
        closeModal();
        if (cb) await cb();
      }
    } catch (err) {
      toast(err.message);
    }
  });
  $('#modalCancelar').addEventListener('click', closeModal);
  modal.bg.addEventListener('mousedown', (e) => { if (e.target === modal.bg) closeModal(); });

  function openCreateProject() {
    openModal({
      title: 'Nuevo proyecto', label: 'Nombre', placeholder: 'Ej. Cefiro / Estudios', okText: 'Crear',
      onOk: async (name) => {
        const created = await api('/api/projects', { method: 'POST', body: JSON.stringify({ name }) });
        state.expandedProjects.add(created.id);
        state.activeProjectId = created.id;
        state.activeSubId = created.default_subproject.id;
        state.activeConvId = null;
        state.messages = [];
        await refreshTree();
        renderMessages();
      },
    });
  }

  function openCreateSub(projectId) {
    openModal({
      title: 'Nuevo subproyecto', label: 'Nombre', placeholder: 'Ej. Backend / Apuntes', okText: 'Crear',
      onOk: async (name) => {
        const sub = await api('/api/projects/' + projectId + '/subprojects', { method: 'POST', body: JSON.stringify({ name }) });
        state.activeProjectId = projectId;
        state.activeSubId = sub.id;
        state.activeConvId = null;
        state.messages = [];
        await refreshTree();
        renderMessages();
      },
    });
  }

  function openRenameProject(proj) {
    openModal({
      title: 'Renombrar proyecto', label: 'Nombre', value: proj.name, okText: 'Guardar',
      onOk: async (name) => {
        await api('/api/projects/' + proj.id, { method: 'PATCH', body: JSON.stringify({ name }) });
        await refreshTree();
      },
    });
  }

  function openRenameSub(sub) {
    openModal({
      title: 'Renombrar subproyecto', label: 'Nombre', value: sub.name, okText: 'Guardar',
      onOk: async (name) => {
        await api('/api/subprojects/' + sub.id, { method: 'PATCH', body: JSON.stringify({ name }) });
        await refreshTree();
      },
    });
  }

  function openRenameConv(conv) {
    openModal({
      title: 'Renombrar conversación', label: 'Título', value: conv.title, okText: 'Guardar',
      onOk: async (title) => {
        await api('/api/conversations/' + conv.id, { method: 'PATCH', body: JSON.stringify({ title }) });
        await refreshTree();
      },
    });
  }

  function openDeleteProject(proj) {
    openModal({
      title: 'Eliminar proyecto', text: `¿Seguro que quieres eliminar «${proj.name}» y sus chats?`, okText: 'Eliminar', danger: true,
      onOk: async () => {
        await api('/api/projects/' + proj.id, { method: 'DELETE' });
        if (state.activeProjectId === proj.id) { state.activeConvId = null; state.messages = []; }
        await refreshTree();
        renderMessages();
      },
    });
  }

  function openDeleteSub(sub) {
    openModal({
      title: 'Eliminar subproyecto', text: `¿Seguro que quieres eliminar «${sub.name}»?`, okText: 'Eliminar', danger: true,
      onOk: async () => {
        await api('/api/subprojects/' + sub.id, { method: 'DELETE' });
        if (state.activeSubId === sub.id) { state.activeConvId = null; state.messages = []; }
        await refreshTree();
        renderMessages();
      },
    });
  }

  function openDeleteConv(conv) {
    openModal({
      title: 'Eliminar conversación', text: `¿Eliminar «${conv.title}»?`, okText: 'Eliminar', danger: true,
      onOk: async () => {
        await api('/api/conversations/' + conv.id, { method: 'DELETE' });
        if (state.activeConvId === conv.id) { state.activeConvId = null; state.messages = []; }
        await refreshTree();
        renderMessages();
      },
    });
  }

  /* ---------------------------------------------------------
     13. COMPOSITOR, ADJUNTOS, TEMA Y EVENTOS
     --------------------------------------------------------- */
  const textarea = $('#texto');
  const btnEnviar = $('#btnEnviar');
  const btnDetener = $('#btnDetener');

  function adjustHeight() {
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 200) + 'px';
  }

  function renderAttachments() {
    const box = $('#adjuntos');
    box.replaceChildren();
    if (!state.activeSubId) return;
    const draft = getDraft(state.activeSubId);
    draft.files.forEach((f) => {
      box.append(
        el('span', { class: 'archivo' },
          el('span', { html: icono('fileText', 14) }),
          el('span', {}, f.name),
          el('span', {}, formatBytes(f.size)),
          el('button', {
            type: 'button',
            class: 'archivo-quitar',
            html: icono('x', 13),
            onclick: () => {
              draft.files = draft.files.filter((x) => x !== f);
              renderAttachments();
              updateComposer();
            },
          })
        )
      );
    });
  }

  function updateComposer() {
    const hasSub = !!state.activeSubId;
    const draft = hasSub ? getDraft(state.activeSubId) : { files: [] };
    const hasContent = textarea.value.trim().length > 0 || draft.files.length > 0;
    btnEnviar.hidden = state.streaming;
    btnDetener.hidden = !state.streaming;
    btnEnviar.disabled = !hasSub || state.streaming || !hasContent;
  }

  function applyTheme() {
    document.documentElement.setAttribute('data-theme', prefs.theme);
    $('#btnTema').innerHTML = icono(prefs.theme === 'dark' ? 'sun' : 'moon', 18);
  }

  const mobileQuery = window.matchMedia('(max-width: 820px)');
  function isMobile() { return mobileQuery.matches; }
  function toggleSidebar(open) {
    const app = $('#app');
    if (isMobile()) app.classList.toggle('barra-abierta', open);
    else { app.classList.toggle('barra-oculta', !open); prefs.barraOculta = !open; savePrefs(); }
  }

  // Eventos UI
  $('#btnTema').addEventListener('click', () => {
    prefs.theme = prefs.theme === 'dark' ? 'light' : 'dark';
    savePrefs();
    applyTheme();
  });
  $('#btnLogout').addEventListener('click', () => logout(false));
  $('#btnModelosDrawer').addEventListener('click', openModelsPanel);
  $('#btnAgenteInfo').addEventListener('click', openAgentPanel);
  $('#sysMini').addEventListener('click', openAgentPanel);
  $('#panelCerrar').addEventListener('click', () => { $('#panelFondo').hidden = true; });
  $('#panelFondo').addEventListener('mousedown', (e) => { if (e.target === $('#panelFondo')) $('#panelFondo').hidden = true; });
  $('#btnNuevoProyecto').addEventListener('click', openCreateProject);
  $('#btnNuevoChat').addEventListener('click', () => {
    if (state.activeProjectId && state.activeSubId) startNewChat(state.activeProjectId, state.activeSubId);
  });
  $('#btnOcultar').addEventListener('click', () => toggleSidebar(false));
  $('#btnMostrar').addEventListener('click', () => toggleSidebar(true));
  $('#fondoOscuro').addEventListener('click', () => toggleSidebar(false));
  $('#btnBuscar').addEventListener('click', () => {
    const box = $('#cajaBusqueda');
    box.hidden = !box.hidden;
    if (!box.hidden) $('#inputBusqueda').focus();
    else { $('#inputBusqueda').value = ''; state.busqueda = ''; renderSidebar(); }
  });
  $('#inputBusqueda').addEventListener('input', (e) => { state.busqueda = e.target.value; renderSidebar(); });
  $('#btnToggleAgente').addEventListener('click', () => toggleAgentMode());

  $('#btnModo').addEventListener('click', () => {
    const m = $('#menuModo');
    $('#menuModeloExacto').hidden = true;
    if (m.hidden) renderModeMenu();
    m.hidden = !m.hidden;
  });
  $('#btnModeloExacto').addEventListener('click', () => {
    const m = $('#menuModeloExacto');
    $('#menuModo').hidden = true;
    if (m.hidden) renderExactModelMenu();
    m.hidden = !m.hidden;
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.selector-modelo')) {
      $('#menuModo').hidden = true;
      $('#menuModeloExacto').hidden = true;
    }
  });

  $('#btnAdjuntar').addEventListener('click', () => $('#inputArchivos').click());
  $('#inputArchivos').addEventListener('change', (e) => {
    if (!state.activeSubId) return;
    const draft = getDraft(state.activeSubId);
    Array.from(e.target.files).forEach((f) => {
      if (!draft.files.some((x) => x.name === f.name)) draft.files.push(f);
    });
    e.target.value = '';
    renderAttachments();
    updateComposer();
  });

  $('#formulario').addEventListener('submit', (e) => { e.preventDefault(); sendChat(); });
  btnDetener.addEventListener('click', () => { if (state.abortCtrl) state.abortCtrl.abort(); });
  textarea.addEventListener('input', () => { adjustHeight(); updateComposer(); });
  textarea.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !window.matchMedia('(hover: none)').matches) {
      e.preventDefault();
      if (!btnEnviar.disabled) sendChat();
    }
  });

  // Dictado por voz (Web Speech API)
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null;
  $('#btnMicrofono').addEventListener('click', () => {
    if (!SpeechRec) return toast('Tu navegador no soporta dictado por voz.');
    if (rec) { rec.stop(); return; }
    rec = new SpeechRec();
    rec.lang = 'es-ES';
    rec.continuous = true;
    const base = textarea.value;
    rec.onstart = () => $('#btnMicrofono').classList.add('grabando');
    rec.onresult = (ev) => {
      let spoken = '';
      for (let i = 0; i < ev.results.length; i++) spoken += ev.results[i][0].transcript;
      textarea.value = (base.trimEnd() + ' ' + spoken.trim()).trim();
      adjustHeight();
      updateComposer();
    };
    rec.onend = () => { rec = null; $('#btnMicrofono').classList.remove('grabando'); };
    rec.onerror = () => { rec = null; $('#btnMicrofono').classList.remove('grabando'); toast('Error de micrófono.'); };
    rec.start();
  });

  /* ---------------------------------------------------------
     14. ARRANQUE Y PWA SERVICE WORKER
     --------------------------------------------------------- */
  async function bootstrapApp() {
    await refreshTree();
    if (state.activeConvId) await loadConversation(state.activeConvId);
    else renderMessages();
    updateComposer();
    refreshModels(false).catch(() => {});
    refreshSystemInfo().catch(() => {});
    setInterval(() => refreshSystemInfo().catch(() => {}), 30000);
  }

  async function init() {
    applyTheme();
    updateModeButton();
    toggleAgentMode(prefs.agentMode);
    $('#app').classList.toggle('barra-oculta', !isMobile() && prefs.barraOculta);

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }

    try {
      const status = await (await fetch('/api/auth/status')).json();
      state.authRequired = !!status.auth_required;
      if (status.auth_required) {
        if (status.needs_setup) {
          showAuthModal(true);
          return;
        }
        if (!state.token) {
          showAuthModal(false);
          return;
        }
        try {
          await api('/api/auth/me');
        } catch {
          return;
        }
      }
      await bootstrapApp();
    } catch {
      toast('No se pudo conectar con el backend Kikos AI.');
    }
  }

  init();
})();
