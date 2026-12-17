(function initMobileShell() {
  const toggle = document.getElementById("mobileNavToggle");
  const overlay = document.getElementById("mobileNavOverlay");
  const drawer = document.getElementById("mobileNavDrawer");

  if (!toggle || !overlay || !drawer) return;

  const focusableSelector = [
    "a[href]",
    "button:not([disabled])",
    "input:not([type='hidden']):not([disabled])",
    "select:not([disabled])",
    "textarea:not([disabled])",
    "[tabindex]:not([tabindex='-1'])",
  ].join(", ");

  let lastFocused = null;

  function getFocusable() {
    return [...drawer.querySelectorAll(focusableSelector)].filter(element => !element.hasAttribute("hidden"));
  }

  function isOpen() {
    return drawer.classList.contains("open");
  }

  function openDrawer() {
    if (isOpen()) return;

    lastFocused = document.activeElement instanceof HTMLElement ? document.activeElement : toggle;
    overlay.classList.add("open");
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    toggle.setAttribute("aria-expanded", "true");
    document.body.classList.add("shell-nav-open");

    window.requestAnimationFrame(() => {
      getFocusable()[0]?.focus();
    });
  }

  function closeDrawer({ restoreFocus = true } = {}) {
    if (!isOpen()) return;

    overlay.classList.remove("open");
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    toggle.setAttribute("aria-expanded", "false");
    document.body.classList.remove("shell-nav-open");

    if (restoreFocus && lastFocused?.focus) {
      window.requestAnimationFrame(() => lastFocused.focus());
    }
  }

  function trapFocus(event) {
    if (!isOpen() || event.key !== "Tab") return;

    const focusable = getFocusable();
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

  toggle.addEventListener("click", () => {
    if (isOpen()) {
      closeDrawer();
      return;
    }

    openDrawer();
  });

  overlay.addEventListener("click", () => closeDrawer());
  drawer.querySelectorAll("[data-mobile-nav-close]").forEach(button => {
    button.addEventListener("click", () => closeDrawer());
  });
  drawer.querySelectorAll("a[href]").forEach(link => {
    link.addEventListener("click", () => closeDrawer({ restoreFocus: false }));
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && isOpen()) {
      event.preventDefault();
      closeDrawer();
      return;
    }

    trapFocus(event);
  });
})();

(function initLedgerToast() {
  const viewport = document.getElementById("ledgerToastViewport");
  if (!viewport) return;

  const TITLE_BY_TYPE = {
    success: "Success",
    error: "Error",
    warning: "Warning",
    info: "Notice",
  };

  function removeToast(toast) {
    toast.classList.remove("is-visible");
    window.setTimeout(() => toast.remove(), 180);
  }

  function showToast(message, type = "info", options = {}) {
    if (!message) return;

    const toast = document.createElement("section");
    toast.className = `ledger-toast is-${type}`;

    const title = document.createElement("div");
    title.className = "ledger-toast-title";
    title.textContent = options.title || window.t?.(`profile.${type}`) || TITLE_BY_TYPE[type] || TITLE_BY_TYPE.info;

    const copy = document.createElement("div");
    copy.className = "ledger-toast-message";
    copy.textContent = message;

    toast.append(title, copy);
    viewport.appendChild(toast);

    window.requestAnimationFrame(() => {
      toast.classList.add("is-visible");
    });

    const duration = Number(options.duration) > 0 ? Number(options.duration) : 4200;
    window.setTimeout(() => removeToast(toast), duration);
  }

  window.ledgerUI = Object.assign(window.ledgerUI || {}, {
    showToast,
  });
})();
