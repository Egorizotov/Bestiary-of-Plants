/* Flora frontend: same-origin API, HttpOnly sessions, server-side chat history. */
(function initTheme() {
  const key = 'flora-theme';
  const button = document.getElementById('themeToggle');
  const apply = (theme) => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem(key, theme);
    if (button) button.textContent = theme === 'dark' ? '☀️' : '🌙';
  };
  if (button) button.addEventListener('click', () => {
    apply(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
  });
  apply(document.documentElement.getAttribute('data-theme') || localStorage.getItem(key) || 'light');
})();

function showToast(message) {
  const element = document.createElement('div');
  element.className = 'toast';
  element.textContent = message;
  document.body.appendChild(element);
  requestAnimationFrame(() => element.classList.add('show'));
  setTimeout(() => {
    element.classList.remove('show');
    setTimeout(() => element.remove(), 320);
  }, 3000);
}

const API_BASE = `${(document.querySelector('meta[name="api-base-url"]')?.content || '').replace(/\/$/, '')}/api/v1`;

async function apiRequest(path, options = {}, csrfToken = '') {
  const headers = new Headers(options.headers || {});
  const method = (options.method || 'GET').toUpperCase();
  if (method !== 'GET' && method !== 'HEAD' && csrfToken) headers.set('X-CSRF-Token', csrfToken);
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers, credentials: 'same-origin' });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    if (!location.pathname.endsWith('/login.html') && !location.pathname.endsWith('login.html') && !location.pathname.endsWith('register.html')) {
      location.href = '/login.html';
    }
    const authError = new Error(data.detail?.message || 'Требуется войти в аккаунт.');
    authError.status = 401;
    throw authError;
  }
  if (!response.ok) {
    const detail = data.detail;
    const message = (detail && typeof detail === 'object' && detail.message) ||
      (typeof detail === 'string' ? detail : 'Не удалось выполнить запрос.');
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return data;
}

/* ---- Chat page ------------------------------------------------------------------ */
(function initChat() {
  const listEl = document.getElementById('chatList');
  if (!listEl) return;

  const messagesEl = document.getElementById('messages');
  const form = document.getElementById('composerForm');
  const input = document.getElementById('composerInput');
  const newChatBtn = document.getElementById('newChatBtn');
  const sendBtn = document.getElementById('sendBtn');
  const serviceStatus = document.getElementById('serviceStatus');
  const photoBtn = document.getElementById('photoBtn');
  const photoInput = document.getElementById('photoInput');
  const photoPanel = document.getElementById('photoPanel');
  const photoPreview = document.getElementById('photoPreview');
  const photoName = document.getElementById('photoName');
  const identifyBtn = document.getElementById('identifyBtn');
  const cancelPhotoBtn = document.getElementById('cancelPhotoBtn');
  const llmToggle = document.getElementById('llmToggle');
  const llmModeText = document.getElementById('llmModeText');
  const userNameEl = document.getElementById('currentUserName');
  const userAvatarEl = document.getElementById('currentUserAvatar');
  const logoutBtn = document.getElementById('logoutBtn');
  const adminLink = document.getElementById('adminLink');
  const ACTIVE_KEY = 'bestiary-active-chat-v2';

  let chats = [];
  let activeId = localStorage.getItem(ACTIVE_KEY) || '';
  let csrfToken = '';
  let busy = false;
  let selectedFile = null;
  let previewUrl = null;
  let identificationAvailable = false;
  let llmAvailable = false;

  function formatTime(epoch) {
    if (!epoch) return '';
    return new Date(epoch * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  function renderList() {
    listEl.replaceChildren();
    chats.forEach((chat, index) => {
      const item = document.createElement('li');
      item.className = `chat-item${chat.id === activeId ? ' active' : ''}`;
      item.style.animationDelay = `${Math.min(index, 12) * 25}ms`;

      const open = document.createElement('button');
      open.type = 'button';
      open.className = 'chat-item-open';
      open.setAttribute('aria-current', chat.id === activeId ? 'true' : 'false');
      const title = document.createElement('span');
      title.className = 'chat-item-title';
      title.textContent = chat.title || 'Новый чат';
      const time = document.createElement('span');
      time.className = 'chat-item-time';
      time.textContent = chat.message_count ? `${chat.message_count} сообщ. · ${formatTime(chat.updated_at)}` : 'Пустой чат';
      open.append(title, time);
      open.addEventListener('click', () => openChat(chat.id));

      const actions = document.createElement('div');
      actions.className = 'chat-item-actions';
      const rename = document.createElement('button');
      rename.type = 'button';
      rename.className = 'chat-item-action';
      rename.textContent = 'Переименовать';
      rename.addEventListener('click', async () => {
        const nextTitle = window.prompt('Новое название чата:', chat.title || 'Новый чат');
        if (nextTitle === null) return;
        const cleaned = nextTitle.trim();
        if (!cleaned) { showToast('Название чата не может быть пустым.'); return; }
        try {
          await apiRequest(`/chats/${encodeURIComponent(chat.id)}`, {
            method: 'PATCH', body: JSON.stringify({ title: cleaned })
          }, csrfToken);
          await refreshChats();
        } catch (error) { showToast(error.message); }
      });

      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'chat-item-action chat-item-delete';
      remove.textContent = 'Удалить';
      remove.addEventListener('click', async () => {
        if (!window.confirm(`Удалить чат «${chat.title || 'Новый чат'}» и всю его историю?`)) return;
        try {
          await apiRequest(`/chats/${encodeURIComponent(chat.id)}`, { method: 'DELETE' }, csrfToken);
          if (activeId === chat.id) activeId = '';
          await refreshChats();
          await openChat(activeId);
        } catch (error) { showToast(error.message); }
      });
      actions.append(rename, remove);
      item.append(open, actions);
      listEl.appendChild(item);
    });
  }

  function addSourceList(container, sources) {
    if (!Array.isArray(sources) || !sources.length) return;
    const wrapper = document.createElement('div');
    wrapper.className = 'source-list';
    const heading = document.createElement('strong');
    heading.textContent = 'Источники и найденные фрагменты';
    wrapper.appendChild(heading);
    sources.forEach((source) => {
      const item = document.createElement('div');
      item.className = 'source-item';
      const title = document.createElement('span');
      title.className = 'source-item-title';
      title.textContent = `[${source.source_ref || 'Источник'}] ${source.title || source.document_id || 'Материал'}`;
      item.appendChild(title);
      if (source.scientific_name) {
        const latin = document.createElement('em');
        latin.textContent = source.scientific_name;
        item.appendChild(latin);
      }
      const sourceTitle = document.createElement('small');
      sourceTitle.textContent = source.source_title || 'Название источника не указано';
      item.appendChild(sourceTitle);
      if (source.snippet) {
        const snippet = document.createElement('p');
        snippet.className = 'source-snippet';
        snippet.textContent = source.snippet;
        item.appendChild(snippet);
      }
      if (source.source_url) {
        try {
          const url = new URL(source.source_url);
          if (['https:', 'http:'].includes(url.protocol)) {
            const link = document.createElement('a');
            link.href = url.href;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = 'Открыть первоисточник ↗';
            item.appendChild(link);
          }
        } catch (_) { /* invalid links are omitted */ }
      }
      wrapper.appendChild(item);
    });
    container.appendChild(wrapper);
  }

  function renderIdentification(container, message) {
    const note = document.createElement('p');
    note.textContent = message.content || 'Предварительные варианты идентификации.';
    container.appendChild(note);
    const payload = message.payload || {};
    const candidates = document.createElement('div');
    candidates.className = 'plant-candidates';
    (payload.candidates || []).forEach((candidate) => {
      const card = document.createElement('div');
      card.className = 'plant-candidate';
      const name = document.createElement('strong');
      name.textContent = (candidate.common_names || [])[0] || candidate.scientific_name || 'Неизвестный вид';
      const scientific = document.createElement('em');
      scientific.textContent = candidate.scientific_name || '';
      const score = document.createElement('small');
      score.textContent = Number.isFinite(candidate.score) ? `Оценка Pl@ntNet: ${(candidate.score * 100).toFixed(1)}% (не гарантия)` : 'Оценка сервиса не указана';
      const choose = document.createElement('button');
      choose.type = 'button';
      choose.textContent = 'Искать сведения об этом растении';
      choose.addEventListener('click', () => {
        const queryName = (candidate.common_names || [])[0] || candidate.scientific_name;
        if (queryName) sendQuestion(`Расскажи о растении ${queryName} по материалам базы.`);
      });
      card.append(name, scientific, score, choose);
      candidates.appendChild(card);
    });
    if ((payload.predicted_organs || []).length) {
      const organs = document.createElement('small');
      organs.textContent = `Распознанные части растения: ${(payload.predicted_organs || []).map(x => x?.organ || x).join(', ')}`;
      candidates.appendChild(organs);
    }
    container.appendChild(candidates);
    const attribution = document.createElement('small');
    attribution.className = 'plantnet-attribution';
    attribution.textContent = 'Идентификация растений предоставлена Pl@ntNet API. Результат предварительный; проверьте вид по нескольким признакам.';
    container.appendChild(attribution);
  }

  function addBubble(message, animate = true) {
    const empty = messagesEl.querySelector('.empty-state');
    if (empty) empty.remove();
    const div = document.createElement('div');
    div.className = `msg ${message.role === 'user' ? 'user' : 'bot'}`;
    if (!animate) div.style.animation = 'none';
    if (message.kind === 'identify') {
      renderIdentification(div, message);
    } else {
      const text = document.createElement('div');
      text.className = 'message-text';
      text.textContent = message.content || '';
      div.appendChild(text);
      const payload = message.payload || {};
      if (payload.warning) {
        const warning = document.createElement('div');
        warning.className = 'message-warning';
        warning.textContent = payload.warning;
        div.appendChild(warning);
      }
      if (message.role === 'assistant' && payload.generation_mode) {
        const retrieval = payload.retrieval || {};
        const labels = { agentic_rag: 'Agentic RAG', rag: 'RAG с нейросетью', retrieval_only: 'BM25 без генерации' };
        const meta = document.createElement('small');
        meta.className = 'message-meta';
        meta.textContent = `${labels[payload.generation_mode] || payload.generation_mode} · фрагментов: ${retrieval.total_context_chunks || 0}`;
        div.appendChild(meta);
      }
      addSourceList(div, payload.sources);
    }
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return div;
  }

  function renderMessages(chat) {
    messagesEl.replaceChildren();
    const messages = chat?.messages || [];
    if (!messages.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.innerHTML = '<div class="empty-icon">🌿</div><h2>О каком растении хотите узнать?</h2><p>Задайте вопрос по базе знаний или загрузите фотографию растения для предварительного распознавания.</p>';
      messagesEl.appendChild(empty);
      return;
    }
    messages.forEach((message) => addBubble(message, false));
  }

  async function refreshChats() {
    const data = await apiRequest('/chats');
    chats = data.chats || [];
    if (!chats.some((chat) => chat.id === activeId)) activeId = chats[0]?.id || '';
    if (!activeId) {
      const created = await apiRequest('/chats', { method: 'POST', body: JSON.stringify({ title: 'Новый чат' }) }, csrfToken);
      activeId = created.chat.id;
      chats = [created.chat];
    }
    localStorage.setItem(ACTIVE_KEY, activeId);
    renderList();
  }

  async function openChat(chatId) {
    if (busy) return;
    activeId = chatId;
    localStorage.setItem(ACTIVE_KEY, activeId);
    renderList();
    const data = await apiRequest(`/chats/${encodeURIComponent(chatId)}`);
    renderMessages(data.chat);
  }

  function setBusy(value) {
    busy = value;
    sendBtn.disabled = value;
    identifyBtn.disabled = value || !identificationAvailable;
    photoBtn.disabled = value || !identificationAvailable;
    input.disabled = value;
    sendBtn.setAttribute('aria-busy', value ? 'true' : 'false');
  }

  async function sendQuestion(rawText) {
    const text = String(rawText || '').trim();
    if (!text || busy || !activeId) return;
    input.value = '';
    setBusy(true);
    const loader = addBubble({ role: 'assistant', content: 'Ищу материалы в базе знаний…', payload: {} });
    try {
      const data = await apiRequest(`/chats/${encodeURIComponent(activeId)}/messages`, {
        method: 'POST',
        body: JSON.stringify({ query: text, limit: 5, use_llm: Boolean(llmAvailable && llmToggle.checked) })
      }, csrfToken);
      loader.remove();
      const result = data.result || {};
      await refreshChats();
      renderMessages(data.chat);
      if (result.status === 'insufficient_data') showToast('В доступном корпусе недостаточно сведений.');
    } catch (error) {
      loader.remove();
      if (error.status !== 401) addBubble({ role: 'assistant', content: `Не удалось выполнить запрос. ${error.message}`, payload: {} });
    } finally {
      setBusy(false);
      input.focus();
    }
  }

  async function identifySelectedImage() {
    if (!selectedFile || busy || !activeId) return;
    if (selectedFile.size > 10 * 1024 * 1024) { showToast('Изображение должно быть меньше 10 МБ.'); return; }
    setBusy(true);
    identifyBtn.textContent = 'Распознавание…';
    const loader = addBubble({ role: 'assistant', content: 'Передаю фото в Pl@ntNet для предварительной идентификации…', payload: {} });
    try {
      const formData = new FormData();
      formData.append('image', selectedFile);
      formData.append('organ', 'auto');
      const data = await apiRequest(`/chats/${encodeURIComponent(activeId)}/identify`, { method: 'POST', body: formData }, csrfToken);
      loader.remove();
      await refreshChats();
      renderMessages(data.chat);
      clearSelectedImage();
    } catch (error) {
      loader.remove();
      if (error.status !== 401) addBubble({ role: 'assistant', content: `Распознавание недоступно. ${error.message}`, payload: {} });
    } finally {
      setBusy(false);
      identifyBtn.textContent = 'Распознать растение';
    }
  }

  function clearSelectedImage() {
    selectedFile = null;
    photoInput.value = '';
    photoPanel.hidden = true;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    photoPreview.removeAttribute('src');
  }

  async function bootstrap() {
    const auth = await apiRequest('/auth/me');
    csrfToken = auth.csrf_token;
    const user = auth.user;
    userNameEl.textContent = user.display_name || user.username;
    userAvatarEl.textContent = (user.display_name || user.username || 'U').slice(0, 1).toUpperCase();
    adminLink.hidden = user.role !== 'admin';

    const config = await apiRequest('/config');
    llmAvailable = Boolean(config.llm_configured);
    identificationAvailable = Boolean(config.identification_configured);
    llmToggle.disabled = !llmAvailable;
    llmToggle.checked = llmAvailable;
    llmModeText.textContent = llmAvailable ? 'Ответ нейросетью' : 'Нейросеть не подключена';
    identifyBtn.disabled = !identificationAvailable;
    photoBtn.disabled = !identificationAvailable;
    const llmLabel = llmAvailable ? `LLM настроена: ${config.llm_provider} · ${config.llm_model}` : 'режим BM25';
    const photoLabel = identificationAvailable ? 'фото-ID настроен' : 'фото-ID требует PLANTNET_API_KEY';
    serviceStatus.textContent = `База подключена · собственный BM25 · ${llmLabel} · ${photoLabel}`;
    await refreshChats();
    await openChat(activeId);
  }

  form.addEventListener('submit', (event) => { event.preventDefault(); sendQuestion(input.value); });
  newChatBtn.addEventListener('click', async () => {
    if (busy) return;
    try {
      const data = await apiRequest('/chats', { method: 'POST', body: JSON.stringify({ title: 'Новый чат' }) }, csrfToken);
      activeId = data.chat.id;
      await refreshChats();
      renderMessages(data.chat);
      input.focus();
    } catch (error) { showToast(error.message); }
  });
  photoBtn.addEventListener('click', () => { if (identificationAvailable) photoInput.click(); });
  photoInput.addEventListener('change', () => {
    const file = photoInput.files?.[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png'].includes(file.type)) { showToast('Поддерживаются JPEG и PNG.'); photoInput.value = ''; return; }
    selectedFile = file;
    photoName.textContent = file.name;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(file);
    photoPreview.src = previewUrl;
    photoPanel.hidden = false;
  });
  identifyBtn.addEventListener('click', identifySelectedImage);
  cancelPhotoBtn.addEventListener('click', clearSelectedImage);
  logoutBtn.addEventListener('click', async () => {
    try { await apiRequest('/auth/logout', { method: 'POST' }, csrfToken); }
    catch (_) { /* the session may already have expired */ }
    location.href = '/login.html';
  });
  llmToggle.addEventListener('change', () => {
    llmModeText.textContent = llmToggle.checked ? 'Ответ нейросетью' : 'Только BM25';
  });

  bootstrap().catch((error) => {
    if (error.status !== 401) {
      serviceStatus.textContent = `Не удалось открыть приложение: ${error.message}`;
      showToast('Не удалось загрузить аккаунт и историю чатов.');
    }
  });
})();

/* ---- Login / registration forms ------------------------------------------------ */
(function initAuthForms() {
  const loginForm = document.getElementById('loginForm');
  const registerForm = document.getElementById('registerForm');
  const form = loginForm || registerForm;
  if (!form) return;

  const message = document.getElementById('authMessage');
  function showError(text) {
    if (message) { message.textContent = text; message.hidden = false; }
    else showToast(text);
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const isRegister = Boolean(registerForm);
    const username = document.getElementById('login').value.trim();
    const password = document.getElementById('password').value;
    const payload = { username, password };
    if (isRegister) payload.display_name = document.getElementById('name').value.trim();

    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(username)) {
      showError('Логин: от 3 до 32 символов, латинские буквы, цифры, точка, дефис или подчёркивание.'); return;
    }
    if (password.length < 10 || password.length > 128) {
      showError('Пароль должен содержать от 10 до 128 символов.'); return;
    }
    if (isRegister && (payload.display_name.length < 2 || payload.display_name.length > 60)) {
      showError('Имя должно содержать от 2 до 60 символов.'); return;
    }

    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true;
    const originalText = submit.textContent;
    submit.textContent = isRegister ? 'СОЗДАЁМ АККАУНТ…' : 'ВХОД…';
    try {
      const endpoint = isRegister ? '/auth/register' : '/auth/login';
      await apiRequest(endpoint, { method: 'POST', body: JSON.stringify(payload) });
      location.href = '/';
    } catch (error) {
      showError(error.message);
    } finally {
      submit.disabled = false;
      submit.textContent = originalText;
    }
  });
})();
