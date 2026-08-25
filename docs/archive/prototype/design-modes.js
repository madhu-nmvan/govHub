(function () {
  "use strict";

  const LEGACY_MODES = {
    "#eds-colors": "hybrid",
    "#eds-full": "reference",
  };
  const SAVED_MODE_ALIASES = {
    brand: "hybrid",
    eds: "reference",
  };
  const STORAGE_KEY = "govhub.ui-treatment";
  const VALID_MODES = new Set(["current", "reference", "hybrid"]);

  const LABELS = {
    current: "Current",
    reference: "Adnan",
    hybrid: "Hybrid",
  };

  function savedMode() {
    try {
      const storedMode = window.localStorage.getItem(STORAGE_KEY);
      const mode = SAVED_MODE_ALIASES[storedMode] || storedMode;
      return VALID_MODES.has(mode) ? mode : null;
    } catch {
      return null;
    }
  }

  function saveMode(mode) {
    try {
      window.localStorage.setItem(STORAGE_KEY, mode);
    } catch {
      // The treatment still applies for this page when storage is unavailable.
    }
  }

  function initialMode() {
    const legacyMode = LEGACY_MODES[window.location.hash];
    if (legacyMode) {
      saveMode(legacyMode);
      history.replaceState(null, "", window.location.pathname + window.location.search);
      return legacyMode;
    }
    return savedMode() || "current";
  }

  let activeMode = initialMode();

  function setDocumentMode(mode) {
    document.documentElement.dataset.designVariant = mode;
    document.documentElement.style.colorScheme = "light";
  }

  function carryModeAcrossPages() {
    document.querySelectorAll('a[href$=".html"], a[href*=".html#"]').forEach((link) => {
      const href = link.getAttribute("href");
      if (!href || /^(?:https?:|mailto:|tel:)/i.test(href)) return;
      link.setAttribute("href", href.split("#")[0]);
    });
  }

  function updateSwitcher(mode) {
    const switcher = document.getElementById("design-variant-switcher");
    if (!switcher) return;

    switcher.dataset.activeVariant = mode;
    switcher.querySelectorAll("button[data-variant]").forEach((button) => {
      const active = button.dataset.variant === mode;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });

    const liveLabel = switcher.querySelector("[data-current-variant]");
    if (liveLabel) liveLabel.textContent = LABELS[mode];
  }

  function applyMode(mode = activeMode) {
    activeMode = VALID_MODES.has(mode) ? mode : "current";
    setDocumentMode(activeMode);
    updateSwitcher(activeMode);
    carryModeAcrossPages();
  }

  function mountSwitcher() {
    if (document.getElementById("design-variant-switcher")) return;

    const switcher = document.createElement("section");
    switcher.className = "design-variant-switcher";
    switcher.id = "design-variant-switcher";
    switcher.setAttribute("aria-label", "Choose a UI treatment");
    switcher.innerHTML = `
      <span class="design-variant-label">
        <small>UI treatment</small>
        <strong data-current-variant>Current</strong>
      </span>
      <span class="design-variant-options" role="group" aria-label="UI treatment">
        <button type="button" data-variant="current" aria-pressed="false">Current</button>
        <button type="button" data-variant="reference" aria-pressed="false">Adnan</button>
        <button type="button" data-variant="hybrid" aria-pressed="false">Hybrid</button>
      </span>`;

    switcher.addEventListener("click", (event) => {
      const button = event.target.closest("button[data-variant]");
      if (!button) return;
      saveMode(button.dataset.variant);
      history.replaceState(null, "", window.location.pathname + window.location.search);
      applyMode(button.dataset.variant);
    });

    document.body.appendChild(switcher);
    applyMode();
  }

  setDocumentMode(activeMode);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountSwitcher, { once: true });
  } else {
    mountSwitcher();
  }
})();
