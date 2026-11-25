(function () {
  const page = document.getElementById('profilePage');
  if (!page) return;
  const t = key => window.t('profile.' + key);
  let user = JSON.parse(document.getElementById('profile-data').textContent);
  let active = page.dataset.section;
  const forms = [...page.querySelectorAll('[data-profile-form]')];
  const snapshots = new Map();
  // Read controls directly so disabling them during a request does not change dirty state.
  const serial = form => JSON.stringify([...form.elements]
    .filter(input => input.name && input.name !== 'csrf_token' && !['submit', 'reset', 'button'].includes(input.type))
    .filter(input => !['checkbox', 'radio'].includes(input.type) || input.checked)
    .map(input => [input.name, input.value]));
  forms.forEach(form => snapshots.set(form, serial(form)));
  let avatarUrl;
  let pendingNavigation;
  let busy = 0;
  let leaving = false;
  const unsaved = document.getElementById('unsavedDialog');
  const hasChanges = () => forms.some(form => snapshots.get(form) !== serial(form)) || Boolean(document.getElementById('avatarFile').files.length);
  const appearanceForm = forms.find(form => form.dataset.profileForm === 'appearance');
  function status(form, state, message) {
    const node = form.querySelector('.profile-form-status');
    if (node) { node.dataset.state = state; node.textContent = message; }
  }
  function clearErrors(form) {
    form.querySelectorAll('.field-error,.profile-form-error').forEach(node => node.textContent = '');
    form.querySelectorAll('[aria-invalid]').forEach(node => node.removeAttribute('aria-invalid'));
  }
  function updateDirty(form) {
    const dirty = snapshots.get(form) !== serial(form);
    status(form, dirty ? 'dirty' : '', dirty ? t('unsaved_status') : '');
  }
  function previewAppearance() {
    const data = new FormData(appearanceForm);
    window.applyLedgerPreferences({...user.preferences, theme: data.get('theme'), accent_color: data.get('accent_color'),
      reduced_motion: appearanceForm.elements.reduced_motion.checked});
  }
  function rememberForm(form) {
    [...form.elements].forEach(input => {
      if (input.type === 'checkbox' || input.type === 'radio') input.defaultChecked = input.checked;
      else if (input.tagName === 'SELECT') [...input.options].forEach(option => option.defaultSelected = option.selected);
      else if ('defaultValue' in input) input.defaultValue = input.value;
    });
    snapshots.set(form, serial(form));
  }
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
  }
  async function submit(form, task) {
    if (busy) return;
    clearErrors(form);
    const controls = [...form.querySelectorAll('button,input,select,textarea')];
    const previous = controls.map(node => node.disabled);
    const button = form.querySelector('[type=submit]');
    const buttonText = button?.textContent;
    if (button) button.textContent = t('saving');
    status(form, 'saving', t('saving'));
    controls.forEach(node => node.disabled = true);
    form.setAttribute('aria-busy', 'true'); busy++;
    let failed = false;
    try { await task(); status(form, 'saved', t('saved')); }
    catch (error) { failed = true; showError(form, error); status(form, 'error', t('save_failed')); }
    finally {
      controls.forEach((node, index) => node.disabled = previous[index]); form.removeAttribute('aria-busy'); busy--;
      if (button) button.textContent = buttonText;
      if (form.id === 'avatarForm') {
        form.querySelector('[type=submit]').disabled = !document.getElementById('avatarFile').files.length;
        document.getElementById('removeAvatar').disabled = !user.avatar_url;
      }
      if (failed) {
        const field = form.querySelector('[aria-invalid=true]');
        const target = field || form.querySelector('.profile-form-error');
        if (!field) target?.setAttribute('tabindex', '-1');
        target?.focus();
      }
    }
  }
  function toast(message) { window.ledgerUI?.showToast(message, 'success'); }
  function refreshUser(data) {
    user = data;
    document.querySelectorAll('[data-profile-name]').forEach(node => node.textContent = data.full_name || data.username);
    document.querySelectorAll('[data-profile-email]').forEach(node => node.textContent = data.email);
    document.querySelectorAll('.user-name').forEach(node => node.textContent = data.username);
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
    if (active === 'appearance' && snapshots.get(appearanceForm) !== serial(appearanceForm)) previewAppearance();
  }
  async function asyncBlock(container, loader, renderer, placeholders) {
    container.setAttribute('aria-busy', 'true');
    container.replaceChildren(...(placeholders || [el('p', t('loading'), 'profile-loading')]));
    try { const data = await loader(); container.replaceChildren(); renderer(data); }
    catch (error) {
      const failure = el('div', undefined, 'profile-load-error');
      failure.append(el('p', error.message, 'profile-empty'));
      const retry = el('button', t('retry'), 'btn-cancel profile-button');
      retry.type = 'button';
      retry.addEventListener('click', () => asyncBlock(container, loader, renderer, placeholders)); failure.append(retry); container.replaceChildren(failure);
    } finally { container.setAttribute('aria-busy', 'false'); }
  }
  function loadOverview() {
    const container = document.getElementById('profileSummary');
    const keys = ['balance','income','expenses','active_budgets','transactions','accounts'];
    const placeholders = keys.map(key => {
      const card = el('div', undefined, 'profile-card profile-stat');
      const skeleton = el('strong', '', 'profile-skeleton');
      skeleton.setAttribute('aria-hidden', 'true');
      card.append(el('span', t(key)), skeleton);
      return card;
    });
    return asyncBlock(container, () => api('/api/profile/overview'), ({summary}) => {
      keys.forEach((key, index) => {
        const card = el('div', undefined, 'profile-card profile-stat');
        card.append(el('span', t(key)), el('strong', index < 3 ? window.ledgerFormat.money(summary[key], summary.currency) : summary[key], index < 3 ? 'financial-amount' : ''));
        container.append(card);
      });
      if (['balance','income','expenses'].some(key => summary[key] === null)) container.append(el('p', t('rates_missing'), 'profile-notice'));
    }, placeholders);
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
        const button = el('button', t('revoke'), 'btn-cancel profile-button');
        button.addEventListener('click', async () => {
          button.disabled = true;
          try { const data = await api('/api/profile/sessions/' + item.id, {method:'DELETE'}); if (data.logged_out) { leaving = true; location.href = '/login'; } else { loadSessions(); loadEvents(); } }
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
    pendingNavigation = callback; if (!unsaved.open) unsaved.showModal();
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.hasAttribute('download') || link.target === '_blank') return;
    if (link.dataset.sectionLink) { event.preventDefault(); guard(() => navigate(link.dataset.sectionLink)); }
    else if ((hasChanges() || busy) && !link.closest('dialog')) { event.preventDefault(); guard(() => { leaving = true; location.href = link.href; }); }
  });
  window.addEventListener('popstate', () => {
    const target = new URL(location.href).searchParams.get('section') || 'overview';
    if (hasChanges()) { history.pushState({}, '', '?section=' + active); guard(() => navigate(target)); }
    else navigate(target, false);
  });
  window.addEventListener('beforeunload', event => { if (!leaving && (hasChanges() || busy)) { event.preventDefault(); event.returnValue = ''; } });
  document.querySelectorAll('[data-dialog-close]').forEach(button => button.addEventListener('click', () => button.closest('dialog').close()));
  document.getElementById('discardChanges').addEventListener('click', () => {
    forms.forEach(form => form.reset()); document.getElementById('avatarForm').reset(); releaseAvatarPreview(); refreshUser(user);
    unsaved.close(); pendingNavigation?.();
    pendingNavigation = null;
  });
  forms.forEach(form => {
    // Every error is associated with its field, including hand-written selects.
    form.querySelectorAll('[data-error-for]').forEach(error => {
      const input = form.elements.namedItem(error.dataset.errorFor);
      if (!input) return;
      error.id ||= `error-${form.dataset.profileForm}-${input.name}`;
      input.setAttribute('aria-describedby', error.id);
    });
    form.addEventListener('input', () => updateDirty(form));
    form.addEventListener('change', () => {
      updateDirty(form);
      if (form === appearanceForm) previewAppearance();
    });
    form.addEventListener('reset', () => queueMicrotask(() => {
      clearErrors(form); updateDirty(form);
      if (form === appearanceForm) window.applyLedgerPreferences(user.preferences);
    }));
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (busy) return;
      const data = Object.fromEntries(new FormData(form)); delete data.csrf_token;
      form.querySelectorAll('input[type=checkbox]').forEach(input => data[input.name] = input.checked);
      form.querySelectorAll('input[type=number]').forEach(input => data[input.name] = Number(input.value));
      if ('first_day_of_week' in data) data.first_day_of_week = Number(data.first_day_of_week);
      if ('default_account_id' in data) data.default_account_id = data.default_account_id ? Number(data.default_account_id) : null;
      submit(form, async () => {
        const result = await api(form.dataset.endpoint, json(form.dataset.method || 'PATCH', data));
        const oldLanguage = user.preferences.language;
        if (result.profile) {
          // Reflect canonical server values (e.g. trimmed names and lower-case email).
          const values = form.dataset.profileForm === 'personal' ? result.profile : result.profile.preferences;
          [...form.elements].forEach(input => {
            if (!(input.name in values)) return;
            if (input.type === 'checkbox') input.checked = Boolean(values[input.name]);
            else if (input.type === 'radio') input.checked = input.value === values[input.name];
            else input.value = values[input.name] ?? '';
          });
          rememberForm(form); refreshUser(result.profile);
        } else {
          form.querySelectorAll('input[type=password]').forEach(input => input.value = '');
          rememberForm(form); loadSessions(); loadEvents();
        }
        toast(result.message || t('saved'));
        if (active === 'notifications') loadNotifications();
        if (oldLanguage !== user.preferences.language) { leaving = true; location.reload(); }
      });
    });
  });
  const avatarForm = document.getElementById('avatarForm');
  const avatarFile = document.getElementById('avatarFile');
  function releaseAvatarPreview() {
    if (avatarUrl) URL.revokeObjectURL(avatarUrl);
    avatarUrl = undefined;
    avatarForm.querySelector('[type=submit]').disabled = !avatarFile.files.length;
  }
  avatarFile.addEventListener('change', () => {
    const file = avatarFile.files[0];
    clearErrors(avatarForm); releaseAvatarPreview();
    if (!file) return refreshUser(user);
    const error = file.size > 5 * 1024 * 1024 ? 'image_too_large' : !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) ? 'invalid_image' : null;
    if (error) { avatarFile.value = ''; releaseAvatarPreview(); refreshUser(user); showError(avatarForm, new Error(t(error))); return; }
    avatarUrl = URL.createObjectURL(file); const image = el('img'); image.src = avatarUrl; image.alt = t('avatar');
    document.getElementById('avatarPreview').replaceChildren(image);
  });
  avatarForm.addEventListener('submit', event => {
    event.preventDefault(); const data = new FormData(avatarForm);
    submit(avatarForm, async () => { const result = await api('/api/profile/avatar', {method:'POST',body:data}); avatarForm.reset(); releaseAvatarPreview(); refreshUser(result.profile); toast(t('saved')); });
  });
  document.getElementById('removeAvatar').addEventListener('click', () => submit(avatarForm, async () => { const result = await api('/api/profile/avatar', {method:'DELETE'}); avatarForm.reset(); releaseAvatarPreview(); refreshUser(result.profile); toast(t('saved')); }));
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
