(function initAdmin() {
  const $ = (id) => document.getElementById(id);
  if (!$('adminName')) return;
  let csrfToken = '';
  let users = [];
  let plants = [];
  let chats = [];
  const dateLabel = (stamp) => stamp ? new Date(stamp * 1000).toLocaleString('ru-RU') : '—';
  const cell = (row, value) => {
    const td = document.createElement('td');
    td.textContent = value == null ? '—' : String(value);
    row.appendChild(td);
    return td;
  };
  function showSection(name) {
    document.querySelectorAll('.admin-section').forEach(section => section.classList.toggle('active', section.id === `section-${name}`));
    document.querySelectorAll('.admin-nav a').forEach(link => link.classList.toggle('active', link.dataset.section === name));
    const titles = { overview: 'Обзор', users: 'Пользователи', plants: 'Корпус растений', chats: 'История чатов' };
    $('pageTitle').textContent = titles[name] || 'Обзор';
    if (location.hash !== `#${name}`) history.replaceState(null, '', `#${name}`);
  }
  document.querySelectorAll('.admin-nav a').forEach(link => link.addEventListener('click', event => {
    event.preventDefault(); showSection(link.dataset.section);
  }));
  document.querySelectorAll('[data-go]').forEach(button => button.addEventListener('click', () => showSection(button.dataset.go)));

  function renderUsers() {
    const query = $('userSearch').value.trim().toLowerCase();
    const visible = users.filter(user => `${user.display_name} ${user.username}`.toLowerCase().includes(query));
    $('userCount').textContent = `${visible.length} из ${users.length}`;
    const body = $('usersTable'); body.replaceChildren();
    visible.forEach(user => {
      const row = document.createElement('tr');
      cell(row, user.display_name); cell(row, user.username); cell(row, user.role === 'admin' ? 'Администратор' : 'Пользователь');
      const status = cell(row, user.is_active ? 'Активен' : 'Заблокирован');
      const actions = document.createElement('td');
      const toggle = document.createElement('button');
      toggle.className = 'admin-secondary'; toggle.type = 'button';
      toggle.textContent = user.is_active ? 'Заблокировать' : 'Разблокировать';
      toggle.disabled = user.role === 'admin' && user.id === window.currentAdminId;
      toggle.addEventListener('click', async () => {
        try {
          await apiRequest(`/admin/users/${encodeURIComponent(user.id)}`, { method: 'PATCH', body: JSON.stringify({ active: !user.is_active }) }, csrfToken);
          user.is_active = !user.is_active; renderUsers();
        } catch (error) { alert(error.message); }
      });
      const remove = document.createElement('button');
      remove.className = 'danger-action'; remove.type = 'button'; remove.textContent = 'Удалить';
      remove.disabled = user.id === window.currentAdminId;
      remove.addEventListener('click', async () => {
        if (!confirm(`Удалить аккаунт ${user.username}? Его чаты и сессии будут удалены.`)) return;
        try {
          await apiRequest(`/admin/users/${encodeURIComponent(user.id)}`, { method: 'DELETE' }, csrfToken);
          users = users.filter(item => item.id !== user.id); renderUsers();
        } catch (error) { alert(error.message); }
      });
      actions.append(toggle, remove); row.appendChild(actions); body.appendChild(row);
    });
    if (!visible.length) { const row = document.createElement('tr'); const td = cell(row, 'Пользователи не найдены'); td.colSpan = 5; body.appendChild(row); }
  }

  function renderPlants() {
    const query = $('plantSearch').value.trim().toLowerCase();
    const visible = plants.filter(plant => `${plant.plant_name} ${plant.scientific_name} ${plant.family} ${plant.genus}`.toLowerCase().includes(query));
    $('plantCount').textContent = `${visible.length} записей`;
    const body = $('plantTable'); body.replaceChildren();
    visible.forEach(plant => {
      const row = document.createElement('tr');
      cell(row, plant.document_id); cell(row, plant.plant_name); cell(row, plant.scientific_name); cell(row, plant.family);
      const source = document.createElement('td');
      if (plant.source_url) {
        try {
          const url = new URL(plant.source_url);
          if (['https:', 'http:'].includes(url.protocol)) {
            const link = document.createElement('a'); link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
            link.textContent = plant.source_title || 'Первоисточник'; source.appendChild(link);
          } else source.textContent = plant.source_title || 'Недопустимая ссылка';
        } catch (_) { source.textContent = plant.source_title || 'Недопустимая ссылка'; }
      } else source.textContent = plant.source_title || '—';
      row.appendChild(source); cell(row, plant.record_status); body.appendChild(row);
    });
  }

  function renderChats() {
    const body = $('chatsTable'); body.replaceChildren();
    chats.forEach(chat => {
      const row = document.createElement('tr');
      cell(row, chat.title); cell(row, chat.display_name); cell(row, chat.username); cell(row, chat.message_count); cell(row, dateLabel(chat.updated_at));
      body.appendChild(row);
    });
    if (!chats.length) { const row = document.createElement('tr'); const td = cell(row, 'Сохранённых чатов пока нет'); td.colSpan = 5; body.appendChild(row); }
  }

  async function loadAll() {
    const auth = await apiRequest('/auth/me');
    if (auth.user.role !== 'admin') { location.href = '/'; return; }
    csrfToken = auth.csrf_token;
    window.currentAdminId = auth.user.id;
    $('adminName').textContent = auth.user.display_name;
    $('adminAvatar').textContent = (auth.user.display_name || 'A').slice(0, 1).toUpperCase();

    const [statsResponse, userResponse, chatResponse, plantResponse] = await Promise.all([
      apiRequest('/admin/stats'), apiRequest('/admin/users'), apiRequest('/admin/chats'), apiRequest('/admin/plants')
    ]);
    const stats = statsResponse.stats;
    $('statUsers').textContent = stats.users;
    $('statActive').textContent = stats.active_users;
    $('statChats').textContent = stats.chats;
    $('statMessages').textContent = stats.messages;
    $('corpusStatus').textContent = `${statsResponse.corpus.documents} документов · ${statsResponse.corpus.chunks} фрагментов · BM25`;
    $('llmStatus').textContent = statsResponse.llm_configured ? 'LLM настроена' : 'LLM выключена';
    $('llmDetail').textContent = statsResponse.llm_configured ? 'Провайдер настроен. Доступность проверяется при запросе.' : 'В интерфейсе доступен режим BM25; включите провайдера в .env.';
    $('photoStatus').textContent = statsResponse.identification_configured ? 'Фото-ID настроен' : 'Фото-ID не настроен';
    $('photoDetail').textContent = statsResponse.identification_configured ? 'Ключ задан. Доступность проверяется при запросе к Pl@ntNet.' : 'Добавьте PLANTNET_API_KEY на backend.';
    users = userResponse.users || []; plants = plantResponse.plants || []; chats = chatResponse.chats || [];
    renderUsers(); renderPlants(); renderChats();
  }

  $('userSearch').addEventListener('input', renderUsers);
  $('plantSearch').addEventListener('input', renderPlants);
  $('adminLogout').addEventListener('click', async () => {
    try { await apiRequest('/auth/logout', { method: 'POST' }, csrfToken); } catch (_) { }
    location.href = '/login.html';
  });
  loadAll().catch(error => {
    if (error.status !== 401) alert(`Не удалось загрузить административные данные: ${error.message}`);
  });
  showSection(location.hash.slice(1) || 'overview');
})();
