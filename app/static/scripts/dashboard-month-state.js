(function () {
  const panel = document.getElementById("monthStatePanel");
  const content = document.getElementById("monthStateContent");
  const badge = document.getElementById("monthStateBadge");

  if (!panel || !content || !badge) {
    return;
  }

  const tr = window.t || ((key, replacements = {}, fallback = "") => {
    let value = fallback || key;
    Object.entries(replacements || {}).forEach(([name, replacement]) => {
      value = value.replace(`{${name}}`, String(replacement));
    });
    return value;
  });

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMoney(amount, currency, digits) {
    if (window.ledgerFormat) return window.ledgerFormat.money(amount, currency);
    const number = Number(amount || 0);
    const fractionDigits = Number.isInteger(number) ? 0 : 2;
    const resolvedDigits = typeof digits === "number" ? digits : fractionDigits;

    try {
      return new Intl.NumberFormat(window.ledgerI18n?.locale || "en-US", {
        style: "currency",
        currency: currency || "UAH",
        maximumFractionDigits: resolvedDigits,
        minimumFractionDigits: resolvedDigits,
      }).format(number);
    } catch (_) {
      return `${number.toFixed(resolvedDigits)} ${currency || "UAH"}`;
    }
  }

  function formatDayDate(value) {
    if (!value) return "";
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return String(value);

    try {
      return new Intl.DateTimeFormat(window.ledgerI18n?.locale || "en-US", {
        day: "numeric",
        month: "short",
      }).format(parsed);
    } catch (_) {
      return parsed.toISOString().slice(0, 10);
    }
  }

  function renderLoading() {
    badge.className = "month-state-badge";
    badge.textContent = tr("dashboard.month_state.loading");
    content.innerHTML = `
      <div class="month-state-placeholder">
        <div class="month-state-loading-grid" aria-hidden="true">
          <div class="month-state-skeleton"></div>
          <div class="month-state-skeleton"></div>
          <div class="month-state-skeleton"></div>
          <div class="month-state-skeleton"></div>
        </div>
        <div class="month-state-feedback-copy">${escapeHtml(tr("dashboard.month_state.loading"))}</div>
      </div>
    `;
  }

  function renderError(message) {
    badge.className = "month-state-badge is-critical";
    badge.textContent = tr("dashboard.month_state.badge_critical", {}, "Critical");
    content.innerHTML = `
      <div class="month-state-feedback">
        <div class="month-state-feedback-title">${escapeHtml(tr("dashboard.month_state.error_title"))}</div>
        <div class="month-state-feedback-copy">${escapeHtml(message || tr("dashboard.month_state.error_copy"))}</div>
        <button type="button" class="btn-primary month-state-feedback-action" id="monthStateRetry">
          ${escapeHtml(tr("dashboard.month_state.retry"))}
        </button>
      </div>
    `;
    document.getElementById("monthStateRetry")?.addEventListener("click", loadMonthState);
  }

  function renderEmpty() {
    badge.className = "month-state-badge";
    badge.textContent = tr("dashboard.month_state.empty_title");
    content.innerHTML = `
      <div class="month-state-feedback">
        <div class="month-state-feedback-title">${escapeHtml(tr("dashboard.month_state.empty_title"))}</div>
        <div class="month-state-feedback-copy">${escapeHtml(tr("dashboard.month_state.empty_copy"))}</div>
      </div>
    `;
  }

  function badgeText(state) {
    if (state === "critical") {
      return tr("dashboard.month_state.badge_critical", {}, "Critical");
    }
    if (state === "warning") {
      return tr("dashboard.month_state.badge_warning", {}, "Caution");
    }
    return tr("dashboard.month_state.badge_healthy", {}, "Healthy");
  }

  function stateCopy(state) {
    if (state === "critical") {
      return tr("dashboard.month_state.state_critical");
    }
    if (state === "warning") {
      return tr("dashboard.month_state.state_warning");
    }
    return tr("dashboard.month_state.state_healthy");
  }

  function renderOverspentItems(items) {
    if (!items.length) {
      return `<div class="month-state-note">${escapeHtml(tr("dashboard.month_state.overspent_empty"))}</div>`;
    }

    return `
      <div class="month-state-list">
        ${items.map(item => `
          <div class="month-state-item">
            <div class="month-state-item-main">
              <div class="month-state-item-title">${escapeHtml(item.label)}</div>
              <div class="month-state-item-sub">
                ${escapeHtml(item.details || tr("dashboard.month_state.overspent_budget", { name: item.budget_name || item.label }))}
              </div>
            </div>
            <div class="month-state-item-value critical">+${escapeHtml(formatMoney(item.overspent_amount, item.currency_code))}</div>
          </div>
        `).join("")}
      </div>
    `;
  }

  function renderUpcomingItems(items) {
    if (!items.length) {
      return `<div class="month-state-note">${escapeHtml(tr("dashboard.month_state.upcoming_empty"))}</div>`;
    }

    return `
      <div class="month-state-list">
        ${items.map(item => `
          <div class="month-state-item">
            <div class="month-state-item-main">
              <div class="month-state-item-title">${escapeHtml(item.title)}</div>
              <div class="month-state-item-sub">
                ${escapeHtml(formatDayDate(item.due_date))}
                ·
                ${escapeHtml(item.days_left === 0
                  ? tr("dashboard.month_state.due_today")
                  : tr("dashboard.month_state.due_in_days", { count: item.days_left }))}
              </div>
              <div class="month-state-meta">
                <span class="month-state-pill${item.is_required ? " required" : ""}">
                  ${escapeHtml(item.is_required
                    ? tr("dashboard.month_state.required_badge")
                    : tr("dashboard.month_state.optional_badge"))}
                </span>
              </div>
            </div>
            <div class="month-state-item-value">${escapeHtml(formatMoney(item.amount, item.currency_code))}</div>
          </div>
        `).join("")}
      </div>
    `;
  }

  function renderMonthState(data) {
    if (!data || !data.has_data) {
      renderEmpty();
      return;
    }

    const state = data.state || "healthy";
    const currency = data.target_currency || "UAH";
    const limitValue = `${formatMoney(data.daily_safe_limit, currency, 0)} / day`;
    const runRate = formatMoney(data.current_run_rate, currency, 0);
    const requiredReserve = formatMoney(data.planned_required_expenses, currency);
    const shortfall = formatMoney(data.shortfall_amount, currency);
    const previewTitles = (data.preview_expenses || []).map(item => item.title).filter(Boolean).join(", ");
    const previewAfter = formatMoney(data.safe_limit_after_upcoming_payments, currency, 0);

    badge.className = `month-state-badge is-${state}`;
    badge.textContent = badgeText(state);

    const previewNote = previewTitles
      ? tr("dashboard.month_state.preview_drop", {
          titles: previewTitles,
          before: runRate,
          after: previewAfter,
        })
      : tr("dashboard.month_state.run_rate", { amount: runRate });

    const limitNotes = data.daily_safe_limit < 0
      ? `
          <div class="month-state-note strong">${escapeHtml(tr("dashboard.month_state.safe_limit_negative"))}</div>
          <div class="month-state-note">${escapeHtml(tr("dashboard.month_state.safe_limit_shortfall", { amount: shortfall }))}</div>
        `
      : `
          <div class="month-state-note">${escapeHtml(tr("dashboard.month_state.safe_limit_hint", { amount: requiredReserve }))}</div>
          <div class="month-state-note strong">${escapeHtml(stateCopy(state))}</div>
          <div class="month-state-note">${escapeHtml(previewNote)}</div>
        `;

    const conversionNote = data.has_conversion_gap
      ? `<div class="month-state-footnote">${escapeHtml(tr("dashboard.month_state.conversion_note"))}</div>`
      : "";

    content.innerHTML = `
      <div class="month-state-grid">
        <article class="month-state-card">
          <div class="month-state-card-head">
            <div class="month-state-label">${escapeHtml(tr("dashboard.month_state.days_left"))}</div>
          </div>
          <div class="month-state-value">${escapeHtml(String(data.days_left || 0))}</div>
          <div class="month-state-note">${escapeHtml(tr("dashboard.month_state.period_end", { date: formatDayDate(data.month_end) }))}</div>
        </article>

        <article class="month-state-card is-${state}">
          <div class="month-state-card-head">
            <div class="month-state-label">${escapeHtml(tr("dashboard.month_state.safe_limit"))}</div>
          </div>
          <div class="month-state-value small">${escapeHtml(limitValue)}</div>
          ${limitNotes}
        </article>

        <article class="month-state-card">
          <div class="month-state-card-head">
            <div class="month-state-label">${escapeHtml(tr("dashboard.month_state.overspent"))}</div>
          </div>
          ${renderOverspentItems(data.overspent_categories || [])}
        </article>

        <article class="month-state-card">
          <div class="month-state-card-head">
            <div class="month-state-label">${escapeHtml(tr("dashboard.month_state.upcoming"))}</div>
          </div>
          ${renderUpcomingItems(data.upcoming_expenses || [])}
        </article>
      </div>
      ${conversionNote}
    `;
  }

  async function loadMonthState() {
    renderLoading();
    try {
      const response = await fetch(panel.dataset.endpoint, {
        headers: {
          Accept: "application/json",
        },
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload?.error || tr("dashboard.month_state.error_copy"));
      }
      renderMonthState(payload);
    } catch (error) {
      renderError(error?.message || tr("dashboard.month_state.error_copy"));
    }
  }

  loadMonthState();
})();
