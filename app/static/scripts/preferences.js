(function () {
  const prefs = JSON.parse(document.getElementById('ledger-preferences')?.textContent || '{}');
  const root = document.documentElement;
  const rates = JSON.parse(document.getElementById('ledger-display-rates')?.textContent || '{}');
  function convert(amount, from, to = prefs.primary_currency) {
    if (from === to || Number(amount) === 0) return Number(amount);
    if (!(rates[from] > 0) || !(rates[to] > 0)) return null;
    return Math.round(Number(amount) * rates[from] / rates[to] * 100) / 100;
  }
  function total(rows, key, to = prefs.primary_currency) {
    const values = rows.map(row => convert(row[key], row.currency_code, to));
    return values.includes(null) ? null : values.reduce((sum, value) => sum + value, 0);
  }
  const media = matchMedia('(prefers-color-scheme: dark)');
  function apply(values) {
    Object.assign(prefs, values);
    root.dataset.theme = prefs.theme === 'system' ? (media.matches ? 'dark' : 'light') : (prefs.theme || 'light');
    root.dataset.accent = prefs.accent_color || 'green';
    ['compact_mode', 'reduced_motion', 'sidebar_collapsed', 'hide_amounts'].forEach(key => {
      root.dataset[key.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase())] = String(Boolean(prefs[key]));
    });
    window.dispatchEvent?.(new CustomEvent('ledger:preferences-change', {detail: {...prefs}}));
  }
  function money(amount, currency = prefs.primary_currency) {
    if (prefs.hide_amounts) return '••••';
    if (amount === null || amount === undefined || !Number.isFinite(Number(amount))) return window.t?.('profile.unavailable') || 'Unavailable';
    return new Intl.NumberFormat(prefs.number_format || 'en-US', {
      style: 'currency', currency: currency || 'UAH', currencyDisplay: prefs.currency_display || 'symbol',
      minimumFractionDigits: currency === 'JPY' ? 0 : 2, maximumFractionDigits: currency === 'JPY' ? 0 : 2,
    }).format(amount);
  }
  function date(value, withTime = false, utc = false) {
    const parsed = value instanceof Date ? value : new Date(String(value).replace(' ', 'T'));
    if (Number.isNaN(parsed.getTime())) return '';
    const parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: utc ? prefs.timezone : undefined, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
    }).formatToParts(parsed).reduce((all, item) => ({...all, [item.type]: item.value}), {});
    const formats = {'DD.MM.YYYY': `${parts.day}.${parts.month}.${parts.year}`, 'MM/DD/YYYY': `${parts.month}/${parts.day}/${parts.year}`, 'YYYY-MM-DD': `${parts.year}-${parts.month}-${parts.day}`};
    return (formats[prefs.date_format] || formats['DD.MM.YYYY']) + (withTime ? ` ${parts.hour}:${parts.minute}` : '');
  }
  const originalFetch = window.fetch.bind(window);
  window.fetch = (input, options = {}) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href);
    const method = (options.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (url.origin === location.origin && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      const headers = new Headers(options.headers || (input instanceof Request ? input.headers : undefined));
      headers.set('X-CSRF-Token', document.querySelector('meta[name=csrf-token]')?.content || '');
      options = {...options, headers};
    }
    return originalFetch(input, options);
  };
  window.ledgerPreferences = prefs;
  window.ledgerFormat = {money, date, convert, total};
  window.applyLedgerPreferences = apply;
  media.addEventListener('change', () => apply(prefs));
  apply(prefs);
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('form').forEach(form => {
      if (form.method.toLowerCase() === 'post' && !form.querySelector('[name=csrf_token]')) {
        const input = document.createElement('input');
        input.type = 'hidden'; input.name = 'csrf_token'; input.value = document.querySelector('meta[name=csrf-token]')?.content || '';
        form.append(input);
      }
    });
  });
})();
