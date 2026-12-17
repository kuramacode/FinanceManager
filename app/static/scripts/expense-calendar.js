const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

function parseCalendarDayData() {
  const node = document.getElementById("expense-calendar-day-data");
  if (!node?.textContent) return {};

  try {
    return JSON.parse(node.textContent);
  } catch (error) {
    console.error("Failed to parse expense calendar day data", error);
    return {};
  }
}

function buildStateFlag(flag) {
  const pill = document.createElement("span");
  pill.className = `day-state-pill day-state-pill--${flag.tone}`;
  pill.textContent = flag.label;
  return pill;
}

function buildDetailItem(item) {
  const article = document.createElement("article");
  article.className = `expense-day-detail-item${item.is_planned ? " expense-day-detail-item--planned" : ""}`;

  const main = document.createElement("div");
  main.className = "expense-day-detail-main";

  const icon = document.createElement("div");
  icon.className = "expense-day-detail-icon";
  icon.textContent = item.emoji || "#";

  const copy = document.createElement("div");
  copy.className = "expense-day-detail-copy";

  const top = document.createElement("div");
  top.className = "expense-day-detail-top";

  const title = document.createElement("div");
  title.className = "expense-day-detail-title";
  title.textContent = item.title || "";
  top.appendChild(title);

  copy.appendChild(top);

  if (item.meta_text) {
    const meta = document.createElement("div");
    meta.className = "expense-day-detail-meta";
    meta.textContent = item.meta_text;
    copy.appendChild(meta);
  }

  if (item.note) {
    const note = document.createElement("div");
    note.className = "expense-day-detail-note";
    note.textContent = item.note;
    copy.appendChild(note);
  }

  if (Array.isArray(item.state_flags) && item.state_flags.length) {
    const tags = document.createElement("div");
    tags.className = "expense-day-detail-tags";
    item.state_flags.forEach(flag => tags.appendChild(buildStateFlag(flag)));
    copy.appendChild(tags);
  }

  const value = document.createElement("div");
  value.className = "expense-day-detail-value";
  value.textContent = item.amount_text || "";

  main.appendChild(icon);
  main.appendChild(copy);
  article.appendChild(main);
  article.appendChild(value);
  return article;
}

function prepareCalendarDayDetail(detail) {
  const actualItems = Array.isArray(detail.actual_items) ? detail.actual_items : [];
  const plannedItems = Array.isArray(detail.planned_items) ? detail.planned_items : [];

  return {
    iso: detail.iso || "",
    subtitleText: [detail.weekday, detail.date_label].filter(Boolean).join(", "),
    actualTotalText: detail.actual_total_text || "",
    plannedTotalText: detail.planned_total_text || "",
    hasActual: actualItems.length > 0,
    hasPlanned: plannedItems.length > 0,
    hasContent: actualItems.length > 0 || plannedItems.length > 0,
    actualNodes: actualItems.map(item => buildDetailItem(item)),
    plannedNodes: plannedItems.map(item => buildDetailItem(item)),
  };
}

function prepareCalendarDayData(rawDayData) {
  return Object.fromEntries(
    Object.entries(rawDayData).map(([iso, detail]) => [iso, prepareCalendarDayDetail(detail)])
  );
}

function setSummaryCard(card, valueNode, value) {
  if (!card || !valueNode) return;
  card.hidden = !value;
  valueNode.textContent = value || "";
}

function getFocusableElements(root) {
  if (!root) return [];

  return Array.from(root.querySelectorAll(FOCUSABLE_SELECTOR)).filter(element => {
    if (element.closest("[hidden]")) return false;
    return element.getClientRects().length > 0;
  });
}

function getDayCellRoot(trigger) {
  return trigger?.closest(".calendar-day, .analytics-cell, .minimal-cell") || null;
}

function initExpenseCalendarPage() {
  const page = document.querySelector(".expense-calendar-page");
  const overlay = document.getElementById("expenseCalendarDayModal");
  if (!page || !overlay) return;

  const dayData = prepareCalendarDayData(parseCalendarDayData());
  const panel = overlay.querySelector(".expense-day-modal");
  const subtitle = document.getElementById("expenseCalendarDayModalSubtitle");
  const actualTotalCard = document.getElementById("expenseCalendarActualTotalCard");
  const actualTotalValue = document.getElementById("expenseCalendarDayActualTotal");
  const plannedTotalCard = document.getElementById("expenseCalendarPlannedTotalCard");
  const plannedTotalValue = document.getElementById("expenseCalendarDayPlannedTotal");
  const emptyState = document.getElementById("expenseCalendarDayEmpty");
  const actualSection = document.getElementById("expenseCalendarDayActualSection");
  const plannedSection = document.getElementById("expenseCalendarDayPlannedSection");
  const actualList = document.getElementById("expenseCalendarDayActualList");
  const plannedList = document.getElementById("expenseCalendarDayPlannedList");

  if (!panel || !subtitle || !actualSection || !plannedSection || !actualList || !plannedList) {
    return;
  }

  const state = {
    activeIso: "",
    activeTrigger: null,
    isOpen: false,
    lastFocusedElement: null,
  };

  page.querySelectorAll("[data-calendar-day-trigger]").forEach(trigger => {
    trigger.setAttribute("aria-expanded", "false");
  });

  function syncScrollLock() {
    document.body.classList.toggle("expense-calendar-modal-open", state.isOpen);
  }

  function setActiveTrigger(nextTrigger) {
    if (state.activeTrigger === nextTrigger) return;

    if (state.activeTrigger) {
      state.activeTrigger.removeAttribute("data-selected");
      state.activeTrigger.setAttribute("aria-expanded", "false");
      getDayCellRoot(state.activeTrigger)?.classList.remove("is-selected");
    }

    state.activeTrigger = nextTrigger || null;

    if (state.activeTrigger) {
      state.activeTrigger.dataset.selected = "true";
      state.activeTrigger.setAttribute("aria-expanded", state.isOpen ? "true" : "false");
      getDayCellRoot(state.activeTrigger)?.classList.add("is-selected");
    }
  }

  function renderPreparedDetail(detail) {
    subtitle.textContent = detail.subtitleText;
    setSummaryCard(actualTotalCard, actualTotalValue, detail.actualTotalText);
    setSummaryCard(plannedTotalCard, plannedTotalValue, detail.plannedTotalText);

    actualSection.hidden = !detail.hasActual;
    plannedSection.hidden = !detail.hasPlanned;
    emptyState.classList.toggle("is-visible", !detail.hasContent);

    actualList.replaceChildren(...detail.actualNodes);
    plannedList.replaceChildren(...detail.plannedNodes);
  }

  function focusIntoModal() {
    const focusTarget = getFocusableElements(panel)[0] || panel;
    focusTarget.focus({ preventScroll: true });
  }

  function openOverlay(detail, trigger) {
    if (!detail) return;
    if (state.isOpen && state.activeIso === detail.iso) return;

    state.lastFocusedElement = trigger || document.activeElement;
    state.isOpen = true;
    state.activeIso = detail.iso;

    if (trigger) {
      setActiveTrigger(trigger);
    } else if (state.activeTrigger) {
      state.activeTrigger.setAttribute("aria-expanded", "true");
    }

    renderPreparedDetail(detail);
    overlay.setAttribute("aria-hidden", "false");
    overlay.classList.add("is-open");
    syncScrollLock();

    window.requestAnimationFrame(focusIntoModal);
  }

  function closeOverlay({ returnFocus = true } = {}) {
    if (!state.isOpen) return;

    const focusTarget = returnFocus ? state.lastFocusedElement : null;

    state.isOpen = false;
    state.activeIso = "";
    overlay.classList.remove("is-open");
    overlay.setAttribute("aria-hidden", "true");
    syncScrollLock();

    if (state.activeTrigger) {
      state.activeTrigger.setAttribute("aria-expanded", "false");
    }

    if (focusTarget && focusTarget.isConnected && typeof focusTarget.focus === "function") {
      window.requestAnimationFrame(() => focusTarget.focus({ preventScroll: true }));
    }
  }

  function handleTriggerClick(event) {
    const trigger = event.target.closest("[data-calendar-day-trigger]");
    if (!trigger || !page.contains(trigger) || trigger.disabled) return;

    const detail = dayData[trigger.dataset.calendarDayTrigger];
    if (!detail) return;

    openOverlay(detail, trigger);
  }

  function handleDocumentKeydown(event) {
    if (!state.isOpen) return;

    if (event.key === "Escape") {
      event.preventDefault();
      closeOverlay();
      return;
    }

    if (event.key !== "Tab") return;

    const focusableElements = getFocusableElements(overlay);
    if (focusableElements.length === 0) {
      event.preventDefault();
      panel.focus({ preventScroll: true });
      return;
    }

    const firstElement = focusableElements[0];
    const lastElement = focusableElements[focusableElements.length - 1];
    const activeElement = document.activeElement;

    if (event.shiftKey && activeElement === firstElement) {
      event.preventDefault();
      lastElement.focus({ preventScroll: true });
      return;
    }

    if (!event.shiftKey && activeElement === lastElement) {
      event.preventDefault();
      firstElement.focus({ preventScroll: true });
    }
  }

  page.addEventListener("click", handleTriggerClick);

  overlay.querySelectorAll('[data-close="expenseCalendarDayModal"]').forEach(button => {
    button.addEventListener("click", () => closeOverlay());
  });

  overlay.addEventListener("click", event => {
    if (event.target === overlay) {
      closeOverlay();
    }
  });

  document.addEventListener("keydown", handleDocumentKeydown);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initExpenseCalendarPage);
} else {
  initExpenseCalendarPage();
}
