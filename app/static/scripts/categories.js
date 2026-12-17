const EMOJIS = [
  "🛒", "🍔", "🚗", "🏠", "💊", "🎮", "✈️", "📚", "☕", "🎬",
  "💪", "🐾", "👗", "⚡", "📱", "🎵", "🏥", "🎁", "💀", "🌱",
  "💼", "🏦", "💰", "📈", "🎓", "🔧",
];
const UI_LOCALE = window.ledgerI18n?.locale || "en-US";
const IS_UK_LOCALE = UI_LOCALE.toLowerCase().startsWith("uk");

let categories = [];
let editId = null;
let deleteId = null;
let selectedEmoji = EMOJIS[0];
let selectedType = "expense";
let activeFilter = "all";
let searchQuery = "";
let feedbackTimer = null;
const modalState = new Map();

function tr(key, replacements = {}, fallback = "") {
  return window.ledgerI18n?.t(key, replacements, fallback) || fallback || key;
}

const DEFAULT_COPY = {
  load_failed: IS_UK_LOCALE ? "Не вдалося завантажити категорії. Оновіть сторінку і спробуйте ще раз." : "Failed to load categories. Please refresh and try again.",
  name_required: IS_UK_LOCALE ? "Назва категорії обов'язкова." : "Category name is required.",
  delete_title: IS_UK_LOCALE ? "Видалити категорію" : "Delete Category",
  delete_desc: IS_UK_LOCALE ? "Видалити {name}? Після цього транзакціям може знадобитися нова категорія." : "Delete {name}? Transactions already linked to this category may need a new category afterwards.",
  save_failed: IS_UK_LOCALE ? "Не вдалося зберегти категорію. Спробуйте ще раз." : "Failed to save category. Please try again.",
  delete_failed: IS_UK_LOCALE ? "Не вдалося видалити категорію. Спробуйте ще раз." : "Failed to delete category. Please try again.",
  created: IS_UK_LOCALE ? "Категорію створено." : "Category created successfully.",
  updated: IS_UK_LOCALE ? "Категорію оновлено." : "Category updated successfully.",
  deleted: IS_UK_LOCALE ? "Категорію видалено." : "Category deleted successfully.",
};

function escHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function syncBodyLock() {
  document.body.style.overflow = document.querySelector(".modal-overlay.open") ? "hidden" : "";
}

function getFocusableElements(container) {
  const selector = [
    "a[href]",
    "button:not([disabled])",
    "input:not([type='hidden']):not([disabled])",
    "select:not([disabled])",
    "textarea:not([disabled])",
    "[tabindex]:not([tabindex='-1'])",
  ].join(", ");

  return [...container.querySelectorAll(selector)].filter(element => !element.hasAttribute("hidden"));
}

function getOpenOverlays() {
  return [...document.querySelectorAll(".modal-overlay.open")];
}

function openOverlay(id) {
  const overlay = document.getElementById(id);
  if (!overlay) return;

  modalState.set(id, {
    focusTarget: document.activeElement instanceof HTMLElement ? document.activeElement : null,
  });

  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");
  syncBodyLock();

  window.requestAnimationFrame(() => {
    getFocusableElements(overlay)[0]?.focus();
  });
}

function closeOverlay(id, { restoreFocus = true } = {}) {
  const overlay = document.getElementById(id);
  if (!overlay) return;

  overlay.classList.remove("open");
  overlay.setAttribute("aria-hidden", "true");
  syncBodyLock();

  const state = modalState.get(id);
  modalState.delete(id);

  if (restoreFocus && state?.focusTarget?.focus) {
    window.requestAnimationFrame(() => state.focusTarget.focus());
  }
}

function trapModalFocus(event, overlay) {
  if (event.key !== "Tab") return;

  const focusable = getFocusableElements(overlay);
  if (!focusable.length) return;

  const first = focusable[0];
  const last = focusable[focusable.length - 1];

  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
    return;
  }

  if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function showFeedback(message, type = "error") {
  const feedback = document.getElementById("categoriesFeedback");
  if (!feedback || !message) return;

  feedback.hidden = false;
  feedback.className = `categories-feedback is-${type}`;
  feedback.textContent = message;
  window.ledgerUI?.showToast(message, type);

  if (feedbackTimer) {
    clearTimeout(feedbackTimer);
  }

  feedbackTimer = window.setTimeout(() => {
    feedback.hidden = true;
    feedback.textContent = "";
  }, 4200);
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch (_) {
    payload = null;
  }

  if (!response.ok) {
    throw new Error(payload?.error || payload?.message || `HTTP ${response.status}`);
  }

  return payload;
}

async function loadCategories() {
  try {
    const data = await apiRequest("/api/category");
    categories = Array.isArray(data) ? data : [];
    render();
  } catch (error) {
    console.error("Failed to load categories:", error);
    showFeedback(tr("categories.load_failed", {}, DEFAULT_COPY.load_failed));
  }
}

function filteredCategories() {
  const query = searchQuery.toLowerCase();

  return categories.filter(category => {
    const matchesFilter = activeFilter === "all" || category.type === activeFilter;
    const haystack = [category.name, category.desc || "", category.type].join(" ").toLowerCase();
    return matchesFilter && haystack.includes(query);
  });
}

function renderGrid(gridId, emptyId, sectionId, countId, items, hidden) {
  const section = document.getElementById(sectionId);
  const grid = document.getElementById(gridId);
  const empty = document.getElementById(emptyId);
  const count = document.getElementById(countId);

  if (!section || !grid || !empty || !count) return;

  if (hidden) {
    section.style.display = "none";
    return;
  }

  section.style.display = "";
  count.textContent = String(items.length);

  if (!items.length) {
    grid.innerHTML = "";
    empty.style.display = "block";
    return;
  }

  empty.style.display = "none";
  grid.innerHTML = items.map((category, index) => `
    <article class="cat-card ${category.type}-card${category.built_in ? " builtin-card" : ""}" style="animation-delay:${index * 0.04}s">
      <div class="cat-icon">${escHtml(category.emoji)}</div>
      <div class="cat-info">
        <div class="cat-name-row">
          <span class="cat-name">${escHtml(category.name)}</span>
          ${category.built_in ? `<span class="cat-builtin-badge">${escHtml(tr("common.built_in_category"))}</span>` : ""}
        </div>
        <div class="cat-meta">${category.desc ? escHtml(category.desc) : ""}</div>
      </div>
      <span class="cat-badge ${category.type}">${escHtml(category.type === "income" ? tr("common.types.income") : tr("common.types.expense"))}</span>
      ${category.built_in ? "" : `
        <div class="cat-actions">
          <button type="button" class="cat-action-btn edit" data-action="edit" data-id="${category.id}" aria-label="${escHtml(tr("common.buttons.edit"))}" title="${escHtml(tr("common.buttons.edit"))}">
            <svg viewBox="0 0 15 15" fill="none" width="13" height="13">
              <path d="M10.5 1.5l3 3-9 9H1.5v-3l9-9z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>
            </svg>
          </button>
          <button type="button" class="cat-action-btn delete" data-action="delete" data-id="${category.id}" aria-label="${escHtml(tr("common.buttons.delete"))}" title="${escHtml(tr("common.buttons.delete"))}">
            <svg viewBox="0 0 15 15" fill="none" width="13" height="13">
              <path d="M2 4h11M6 4V2.5h3V4M5.5 4v7.5h4V4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
          </button>
        </div>
      `}
    </article>
  `).join("");
}

function render() {
  const filtered = filteredCategories();
  const expenses = filtered.filter(category => category.type === "expense");
  const incomes = filtered.filter(category => category.type === "income");

  renderGrid("grid-expense", "empty-expense", "section-expense", "count-expense", expenses, activeFilter === "income");
  renderGrid("grid-income", "empty-income", "section-income", "count-income", incomes, activeFilter === "expense");
}

function buildEmojiPicker() {
  const row = document.getElementById("emoji-row");
  if (!row) return;

  row.innerHTML = EMOJIS.map(emoji => `
    <button type="button" class="emoji-btn${emoji === selectedEmoji ? " selected" : ""}" data-emoji="${emoji}" aria-label="${emoji}" title="${emoji}">
      ${emoji}
    </button>
  `).join("");

  row.querySelectorAll(".emoji-btn").forEach(button => {
    button.addEventListener("click", () => {
      selectedEmoji = button.dataset.emoji || EMOJIS[0];
      row.querySelectorAll(".emoji-btn").forEach(item => item.classList.remove("selected"));
      button.classList.add("selected");
    });
  });
}

function syncTypeToggle() {
  document.querySelectorAll(".type-btn").forEach(button => {
    button.classList.toggle("active", button.dataset.type === selectedType);
  });
}

function resetCategoryForm() {
  editId = null;
  selectedEmoji = EMOJIS[0];
  selectedType = "expense";

  document.getElementById("categoryModalTitle").innerHTML = tr("categories.modal_new_title");
  document.getElementById("categoryModalSubtitle").textContent = tr("categories.modal_new_subtitle");
  document.getElementById("field-name").value = "";
  document.getElementById("field-desc").value = "";
  document.getElementById("btn-submit").textContent = tr("common.buttons.create");

  syncTypeToggle();
  buildEmojiPicker();
}

function openAdd() {
  resetCategoryForm();
  openOverlay("categoryModal");
}

function openEdit(id) {
  const category = categories.find(item => item.id === id);
  if (!category) return;

  editId = id;
  selectedEmoji = category.emoji || EMOJIS[0];
  selectedType = category.type || "expense";

  document.getElementById("categoryModalTitle").innerHTML = tr("categories.modal_edit_title");
  document.getElementById("categoryModalSubtitle").textContent = tr("categories.modal_edit_subtitle");
  document.getElementById("field-name").value = category.name || "";
  document.getElementById("field-desc").value = category.desc || "";
  document.getElementById("btn-submit").textContent = tr("common.buttons.save_changes", {}, tr("common.buttons.save"));

  syncTypeToggle();
  buildEmojiPicker();
  openOverlay("categoryModal");
}

function openDelete(id) {
  const category = categories.find(item => item.id === id);
  if (!category) return;

  deleteId = id;
  document.getElementById("categoryDeleteTitle").textContent = tr("categories.delete_title", {}, DEFAULT_COPY.delete_title);
  document.getElementById("categoryDeleteDescription").textContent = tr(
    "categories.delete_desc",
    { name: category.name },
    DEFAULT_COPY.delete_desc.replace("{name}", category.name),
  );
  openOverlay("categoryDeleteModal");
}

async function submitCategoryForm(event) {
  event.preventDefault();

  const nameField = document.getElementById("field-name");
  const name = nameField.value.trim();
  if (!name) {
    showFeedback(tr("categories.name_required", {}, DEFAULT_COPY.name_required));
    nameField.focus();
    return;
  }

  const payload = {
    emoji: selectedEmoji,
    name,
    desc: document.getElementById("field-desc").value.trim(),
    type: selectedType,
  };

  try {
    const isEdit = editId !== null;
    const saved = await apiRequest(isEdit ? `/api/category/${editId}` : "/api/category", {
      method: isEdit ? "PUT" : "POST",
      body: JSON.stringify(payload),
    });

    if (isEdit) {
      const index = categories.findIndex(item => item.id === editId);
      if (index !== -1) categories[index] = saved;
    } else {
      categories.unshift(saved);
    }

    render();
    closeOverlay("categoryModal");
    showFeedback(
      isEdit
        ? tr("categories.updated", {}, DEFAULT_COPY.updated)
        : tr("categories.created", {}, DEFAULT_COPY.created),
      "success",
    );
  } catch (error) {
    console.error("Failed to save category:", error);
    showFeedback(tr("categories.save_failed", {}, DEFAULT_COPY.save_failed));
  }
}

async function confirmDelete() {
  if (deleteId === null) return;

  const button = document.getElementById("categoryDeleteConfirm");
  try {
    if (button) button.disabled = true;
    await apiRequest(`/api/category/${deleteId}`, { method: "DELETE" });
    categories = categories.filter(item => item.id !== deleteId);
    render();
    closeOverlay("categoryDeleteModal");
    showFeedback(tr("categories.deleted", {}, DEFAULT_COPY.deleted), "success");
  } catch (error) {
    console.error("Failed to delete category:", error);
    showFeedback(tr("categories.delete_failed", {}, DEFAULT_COPY.delete_failed));
  } finally {
    deleteId = null;
    if (button) button.disabled = false;
  }
}

function initCategoryPage() {
  document.getElementById("btn-add-cat")?.addEventListener("click", openAdd);
  document.getElementById("categoryForm")?.addEventListener("submit", submitCategoryForm);
  document.getElementById("categoryDeleteConfirm")?.addEventListener("click", confirmDelete);

  document.querySelectorAll(".type-btn").forEach(button => {
    button.addEventListener("click", () => {
      selectedType = button.dataset.type || "expense";
      syncTypeToggle();
    });
  });

  document.querySelectorAll("#categoryFilterTabs .filter-tab").forEach(button => {
    button.addEventListener("click", () => {
      activeFilter = button.dataset.filter || "all";
      document.querySelectorAll("#categoryFilterTabs .filter-tab").forEach(item => item.classList.remove("active"));
      button.classList.add("active");
      render();
    });
  });

  document.getElementById("search-input")?.addEventListener("input", event => {
    searchQuery = event.target.value.trim();
    render();
  });

  document.getElementById("grid-expense")?.addEventListener("click", handleGridAction);
  document.getElementById("grid-income")?.addEventListener("click", handleGridAction);

  document.querySelectorAll("[data-close]").forEach(button => {
    button.addEventListener("click", () => closeOverlay(button.dataset.close));
  });

  document.querySelectorAll(".modal-overlay").forEach(overlay => {
    overlay.addEventListener("click", event => {
      if (event.target === overlay) {
        closeOverlay(overlay.id);
      }
    });
  });

  document.addEventListener("keydown", event => {
    const topOverlay = getOpenOverlays().slice(-1)[0];
    if (!topOverlay) return;

    if (event.key === "Escape") {
      event.preventDefault();
      closeOverlay(topOverlay.id);
      return;
    }

    trapModalFocus(event, topOverlay);
  });

  loadCategories();
}

function handleGridAction(event) {
  const button = event.target.closest("[data-action]");
  if (!button) return;

  const id = Number(button.dataset.id);
  if (button.dataset.action === "edit") {
    openEdit(id);
    return;
  }

  if (button.dataset.action === "delete") {
    openDelete(id);
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initCategoryPage);
} else {
  initCategoryPage();
}
