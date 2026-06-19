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

function syncCalendarModalScrollLock(overlay) {
  document.body.style.overflow = overlay?.classList.contains("open") ? "hidden" : "";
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

function renderDetailList(container, items) {
  if (!container) return;
  container.replaceChildren(...items.map(item => buildDetailItem(item)));
}

function setSummaryCard(card, valueNode, value) {
  if (!card || !valueNode) return;
  card.hidden = !value;
  valueNode.textContent = value || "";
}

function initExpenseCalendarPage() {
  const dayData = parseCalendarDayData();
  const overlay = document.getElementById("expenseCalendarDayModal");
  if (!overlay) return;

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

  function closeOverlay() {
    overlay.classList.remove("open");
    syncCalendarModalScrollLock(overlay);
  }

  function openOverlay(detail) {
    const actualItems = Array.isArray(detail.actual_items) ? detail.actual_items : [];
    const plannedItems = Array.isArray(detail.planned_items) ? detail.planned_items : [];
    const hasContent = actualItems.length > 0 || plannedItems.length > 0;

    subtitle.textContent = `${detail.weekday || ""}, ${detail.date_label || ""}`.replace(/^,\s*/, "");
    setSummaryCard(actualTotalCard, actualTotalValue, detail.actual_total_text || "");
    setSummaryCard(plannedTotalCard, plannedTotalValue, detail.planned_total_text || "");

    actualSection.hidden = actualItems.length === 0;
    plannedSection.hidden = plannedItems.length === 0;
    emptyState.classList.toggle("is-visible", !hasContent);

    renderDetailList(actualList, actualItems);
    renderDetailList(plannedList, plannedItems);

    overlay.classList.add("open");
    syncCalendarModalScrollLock(overlay);
  }

  document.querySelectorAll("[data-calendar-day-trigger]").forEach(trigger => {
    trigger.addEventListener("click", () => {
      const detail = dayData[trigger.dataset.calendarDayTrigger];
      if (detail) openOverlay(detail);
    });
  });

  document.querySelectorAll('[data-close="expenseCalendarDayModal"]').forEach(button => {
    button.addEventListener("click", closeOverlay);
  });

  overlay.addEventListener("click", event => {
    if (event.target === overlay) closeOverlay();
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && overlay.classList.contains("open")) {
      closeOverlay();
    }
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initExpenseCalendarPage);
} else {
  initExpenseCalendarPage();
}
