(function () {
  "use strict";

  const MODES = {
    "#eds-colors": "brand",
    "#eds-full": "eds",
  };

  const LABELS = {
    current: "Current",
    brand: "EDS colors",
    eds: "EDS full",
  };

  function modeFromHash() {
    return MODES[window.location.hash] || "current";
  }

  function hashForMode(mode) {
    if (mode === "brand") return "#eds-colors";
    if (mode === "eds") return "#eds-full";
    return "";
  }

  function setDocumentMode(mode) {
    document.documentElement.dataset.designVariant = mode;
    document.documentElement.style.colorScheme = "light";
  }

  function carryModeAcrossPages(mode) {
    const hash = hashForMode(mode);
    document.querySelectorAll('a[href$=".html"], a[href*=".html#"]').forEach((link) => {
      const href = link.getAttribute("href");
      if (!href || /^(?:https?:|mailto:|tel:)/i.test(href)) return;
      link.setAttribute("href", href.split("#")[0] + hash);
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

  function applyMode() {
    const mode = modeFromHash();
    setDocumentMode(mode);
    updateSwitcher(mode);
    carryModeAcrossPages(mode);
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
        <button type="button" data-variant="brand" aria-pressed="false">EDS colors</button>
        <button type="button" data-variant="eds" aria-pressed="false">EDS full</button>
      </span>`;

    switcher.addEventListener("click", (event) => {
      const button = event.target.closest("button[data-variant]");
      if (!button) return;
      const nextHash = hashForMode(button.dataset.variant);
      if (window.location.hash === nextHash) {
        applyMode();
      } else if (nextHash) {
        window.location.hash = nextHash;
      } else {
        history.replaceState(null, "", window.location.pathname + window.location.search);
        applyMode();
      }
    });

    document.body.appendChild(switcher);
    applyMode();
  }

  setDocumentMode(modeFromHash());
  window.addEventListener("hashchange", applyMode);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountSwitcher, { once: true });
  } else {
    mountSwitcher();
  }
})();
