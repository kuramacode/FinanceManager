(function () {
  const page = document.getElementById('profilePage');
  if (!page) return;
  const t = key => window.t('profile.' + key);
  let user = JSON.parse(document.getElementById('profile-data').textContent);
  let active = page.dataset.section;
  const forms = [...page.querySelectorAll('[data-profile-form]')];
  const snapshots = new Map();
  const serial = form => JSON.stringify([...new FormData(form).entries()].filter(([key]) => key !== 'csrf_token'));
  forms.forEach(form => snapshots.set(form, serial(form)));
  let avatarUrl;
  let pendingNavigation;
  let busy = 0;
  let leaving = false;
  const unsaved = document.getElementById('unsavedDialog');
  const hasChanges = () => forms.some(form => snapshots.get(form) !== serial(form)) || Boolean(document.getElementById('avatarFile').files.length);
  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  async function api(url, options = {}) {
    let response;
    try { response = await fetch(url, options); } catch (_) { throw new Error(t('server_error')); }
    let data;
    try { data = await response.json(); } catch (_) { throw new Error(t('server_error')); }
    if (!response.ok) {
      const error = new Error(data.error || t('server_error'));
      error.fields = data.errors || {};
      throw error;
    }
    return data;
  }
  const json = (method, data) => ({method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
  function showError(form, error) {
    const box = form.querySelector('.profile-form-error');
    if (box) box.textContent = error.message;
    Object.entries(error.fields || {}).forEach(([name, message]) => {
      const field = form.elements.namedItem(name);
      field?.setAttribute('aria-invalid', 'true');
      const label = form.querySelector(`[data-error-for="${CSS.escape(name)}"]`);
      if (label) label.textContent = message;
    });
    form.querySelector('[aria-invalid=true]')?.focus();
  }
  async function submit(form, task) {
    form.querySelectorAll('.field-error,.profile-form-error').forEach(node => node.textContent = '');
    form.querySelectorAll('[aria-invalid]').forEach(node => node.removeAttribute('aria-invalid'));
    const controls = [...form.querySelectorAll('button,input,select,textarea')];
    const previous = controls.map(node => node.disabled);
    controls.forEach(node => node.disabled = true);
    form.setAttribute('aria-busy', 'true'); busy++;
    try { await task(); } catch (error) { showError(form, error); }
    finally {
      controls.forEach((node, index) => node.disabled = previous[index]); form.removeAttribute('aria-busy'); busy--;
      if (form.id === 'avatarForm') {
        form.querySelector('[type=submit]').disabled = !document.getElementById('avatarFile').files.length;
        document.getElementById('removeAvatar').disabled = !user.avatar_url;
      }
    }
  }
  function toast(message) { window.ledgerUI?.showToast(message, 'success'); }
  function refreshUser(data) {
    user = data;
    document.querySelectorAll('[data-profile-name]').forEach(node => node.textContent = data.full_name || data.username);
    document.querySelectorAll('[data-profile-email]').forEach(node => node.textContent = data.email);
    document.querySelectorAll('.user-name,.profile-account-badge').forEach(node => node.textContent = data.username);
    document.querySelectorAll('[data-profile-avatar],.user-avatar').forEach(node => {
      node.replaceChildren();
      if (data.avatar_url) { const image = el('img'); image.src = data.avatar_url; image.alt = t('avatar'); node.append(image); }
      else node.textContent = data.initials;
    });
    document.getElementById('removeAvatar').disabled = !data.avatar_url;
    document.getElementById('completionLabel').textContent = data.completion + '%';
    document.getElementById('completionProgress').value = data.completion;
    document.querySelector('[data-profile-currency]').textContent = data.preferences.primary_currency;
    document.querySelector('[data-profile-language]').textContent = data.preferences.language === 'uk' ? 'Українська' : 'English';
    window.applyLedgerPreferences(data.preferences);
  }
  async function asyncBlock(container, loader, renderer) {
    container.setAttribute('aria-busy', 'true');
    container.replaceChildren(el('p', t('loading'), 'profile-skeleton'));
    try { const data = await loader(); container.replaceChildren(); renderer(data); }
    catch (error) {
      container.replaceChildren(el('p', error.message, 'profile-empty'));
      const retry = el('button', t('retry'), 'p-button');
      retry.addEventListener('click', () => asyncBlock(container, loader, renderer)); container.append(retry);
    } finally { container.setAttribute('aria-busy', 'false'); }
  }
  function loadOverview() {
    const container = document.getElementById('profileSummary');
    return asyncBlock(container, () => api('/api/profile/overview'), ({summary}) => {
      ['balance','income','expenses','active_budgets','transactions','accounts'].forEach((key, index) => {
        const card = el('div', undefined, 'profile-card profile-stat');
        card.append(el('span', t(key)), el('strong', index < 3 ? window.ledgerFormat.money(summary[key], summary.currency) : summary[key]));
        container.append(card);
      });
      if (['balance','income','expenses'].some(key => summary[key] === null)) container.append(el('p', t('rates_missing'), 'profile-notice'));
    });
  }
  function loadEvents() {
    const container = document.querySelector(`#section-${active} [data-events]`);
    if (!container) return;
    return asyncBlock(container, () => api('/api/profile/events'), ({events}) => {
      if (!events.length) container.append(el('p', t('no_activity'), 'profile-empty'));
      events.forEach(event => {
        const row = el('div', undefined, 'profile-event');
        const date = el('time', window.ledgerFormat.date(event.date, true, true)); date.dateTime = event.date;
        row.append(el('span', event.label), date); container.append(row);
      });
    });
  }
  function loadSessions() {
    const container = document.getElementById('profileSessions');
    return asyncBlock(container, () => api('/api/profile/sessions'), ({sessions}) => {
      sessions.forEach(item => {
        const row = el('div', undefined, 'profile-session'); const info = el('div', item.device);
        if (item.current) info.append(el('span', t('current_session'), 'profile-session-tag'));
        info.append(el('small', `${t('last_active')} · ${window.ledgerFormat.date(item.last_active_at, true, true)}`));
        const button = el('button', t('revoke'), 'p-button');
        button.addEventListener('click', async () => {
          button.disabled = true;
          try { const data = await api('/api/profile/sessions/' + item.id, {method:'DELETE'}); if (data.logged_out) location.href = '/login'; else { loadSessions(); loadEvents(); } }
          catch(error) { window.ledgerUI.showToast(error.message, 'error'); button.disabled = false; }
        });
        row.append(info, button); container.append(row);
      });
    });
  }
  function loadNotifications() {
    const container = document.getElementById('profileNotifications');
    return asyncBlock(container, () => api('/api/profile/notifications'), ({notifications}) => {
      if (!notifications.length) container.append(el('p', t('no_notifications'), 'profile-empty'));
      notifications.forEach(message => container.append(el('p', message, 'profile-notification')));
    });
  }
  function loadSection() {
    if (active === 'overview') { loadOverview(); loadEvents(); }
    if (active === 'security') { loadSessions(); loadEvents(); }
    if (active === 'notifications') loadNotifications();
  }
  function navigate(section, push = true) {
    if (!document.getElementById('section-' + section)) section = 'overview';
    active = section;
    page.querySelectorAll('.profile-section').forEach(node => node.hidden = node.dataset.section !== section);
    page.querySelectorAll('.profile-nav a').forEach(link => {
      if (link.dataset.sectionLink === section) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');
    });
    if (push) history.pushState({}, '', '?section=' + section);
    document.getElementById('heading-' + section).focus({preventScroll:true}); loadSection();
  }
  function guard(callback) {
    if (busy) return;
    if (!hasChanges()) return callback();
    pendingNavigation = callback; unsaved.showModal();
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || link.hasAttribute('download')) return;
    if (link.dataset.sectionLink) { event.preventDefault(); guard(() => navigate(link.dataset.sectionLink)); }
    else if (hasChanges() && !link.closest('dialog')) { event.preventDefault(); guard(() => location.href = link.href); }
  });
  window.addEventListener('popstate', () => {
    const target = new URL(location.href).searchParams.get('section') || 'overview';
    if (hasChanges()) { history.pushState({}, '', '?section=' + active); guard(() => navigate(target)); }
    else navigate(target, false);
  });
  window.addEventListener('beforeunload', event => { if (!leaving && (hasChanges() || busy)) { event.preventDefault(); event.returnValue = ''; } });
  document.querySelectorAll('[data-dialog-close]').forEach(button => button.addEventListener('click', () => button.closest('dialog').close()));
  document.getElementById('discardChanges').addEventListener('click', () => {
    forms.forEach(form => form.reset()); document.getElementById('avatarForm').reset(); refreshUser(user);
    unsaved.close(); pendingNavigation?.();
  });
  forms.forEach(form => {
    form.addEventListener('submit', event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(form)); delete data.csrf_token;
      form.querySelectorAll('input[type=checkbox]').forEach(input => data[input.name] = input.checked);
      form.querySelectorAll('input[type=number]').forEach(input => data[input.name] = Number(input.value));
      if ('first_day_of_week' in data) data.first_day_of_week = Number(data.first_day_of_week);
      if ('default_account_id' in data) data.default_account_id = data.default_account_id ? Number(data.default_account_id) : null;
      const before = serial(form);
      submit(form, async () => {
        const result = await api(form.dataset.endpoint, json(form.dataset.method || 'PATCH', data));
        const oldLanguage = user.preferences.language;
        if (result.profile) refreshUser(result.profile);
        else { form.reset(); loadSessions(); loadEvents(); }
        // The controls are disabled during submission; retain the actual submitted snapshot.
        snapshots.set(form, form.dataset.profileForm === 'password' ? JSON.stringify([['current_password',''],['new_password',''],['confirm_password','']]) : before);
        [...form.elements].forEach(input => {
          if (input.type === 'checkbox' || input.type === 'radio') input.defaultChecked = input.checked;
          else if (input.tagName === 'SELECT') [...input.options].forEach(option => option.defaultSelected = option.selected);
          else if ('defaultValue' in input) input.defaultValue = input.type === 'password' ? '' : input.value;
        });
        toast(result.message || t('saved'));
        if (active === 'notifications') loadNotifications();
        if (oldLanguage !== user.preferences.language) { leaving = true; location.reload(); }
      });
    });
  });
  const avatarForm = document.getElementById('avatarForm');
  const avatarFile = document.getElementById('avatarFile');
  avatarFile.addEventListener('change', () => {
    const file = avatarFile.files[0];
    avatarForm.querySelector('[type=submit]').disabled = !file;
    if (avatarUrl) URL.revokeObjectURL(avatarUrl);
    if (!file) return refreshUser(user);
    if (file.size > 5 * 1024 * 1024) { showError(avatarForm, new Error(t('image_too_large'))); avatarFile.value=''; return; }
    avatarUrl = URL.createObjectURL(file); const image = el('img'); image.src = avatarUrl; image.alt = t('avatar');
    document.getElementById('avatarPreview').replaceChildren(image);
  });
  avatarForm.addEventListener('submit', event => {
    event.preventDefault(); const data = new FormData(avatarForm);
    submit(avatarForm, async () => { const result = await api('/api/profile/avatar', {method:'POST',body:data}); avatarForm.reset(); refreshUser(result.profile); toast(t('saved')); });
  });
  document.getElementById('removeAvatar').addEventListener('click', () => submit(avatarForm, async () => { const result = await api('/api/profile/avatar', {method:'DELETE'}); avatarForm.reset(); refreshUser(result.profile); toast(t('saved')); }));
  document.getElementById('revokeOthers').addEventListener('click', async event => {
    event.target.disabled = true;
    try { const result = await api('/api/profile/sessions/revoke-others', {method:'POST'}); toast(result.message); loadSessions(); loadEvents(); }
    catch(error) { window.ledgerUI.showToast(error.message, 'error'); } finally { event.target.disabled = false; }
  });
  document.getElementById('refreshNotifications').addEventListener('click', loadNotifications);
  document.getElementById('openDelete').addEventListener('click', () => document.getElementById('deleteDialog').showModal());
  document.getElementById('deleteForm').addEventListener('submit', event => {
    event.preventDefault(); const form = event.target; const data = Object.fromEntries(new FormData(form));
    submit(form, async () => { await api('/api/profile/account', json('DELETE', data)); leaving = true; location.href='/login'; });
  });
  loadSection();
})();
