(() => {
  const Core = window.GovHubCore;
  const navToggle = document.querySelector("#workspace-nav-toggle");
  const mobileNavButton = document.querySelector("#workspace-mobile-nav");
  const profile = document.querySelector("#workspace-profile");
  const profileMenu = document.querySelector("#workspace-profile-menu");
  const notificationButton = document.querySelector("#workspace-notifications");
  const notificationPanel = document.querySelector("#workspace-notification-panel");
  const toast = document.querySelector("#workspace-toast");
  const modal = document.querySelector("#workspace-modal");
  const modalTitle = document.querySelector("#workspace-modal-title");
  const modalBody = document.querySelector("#workspace-modal-body");
  const modalForm = document.querySelector("#workspace-modal-form");
  const modalSubmit = document.querySelector("#workspace-modal-submit");
  const modalCancel = modalForm?.querySelector(".workspace-modal-footer [data-close-modal]");
  let modalHandler = null;

  const escapeHtml = Core.escapeHtml;

  function icon(name) {
    return `<svg aria-hidden="true"><use href="#icon-${Core.id(name, "grid")}" /></svg>`;
  }

  function setNavCollapsed(collapsed) {
    document.body.classList.toggle("dashboard-nav-collapsed", collapsed);
    navToggle?.setAttribute("aria-expanded", String(!collapsed));
    navToggle?.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
  }

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.hidden = false;
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => { toast.hidden = true; }, 2600);
  }

  function closeModal() {
    if (!modal) return;
    modal.hidden = true;
    modalHandler = null;
    modalForm?.reset();
  }

  function openModal({ title, body, submitLabel = "Save", onSubmit, wide = false }) {
    if (!modal) return;
    modalTitle.textContent = title;
    modalBody.innerHTML = body;
    modalSubmit.textContent = submitLabel;
    modalSubmit.hidden = submitLabel === "";
    if (modalCancel) modalCancel.textContent = submitLabel === "" ? "Close" : "Cancel";
    modal.querySelector(".workspace-dialog")?.classList.toggle("wide", wide);
    modalHandler = onSubmit || null;
    modal.hidden = false;
    window.requestAnimationFrame(() => {
      modalBody.querySelector("input, select, textarea, button")?.focus();
    });
  }

  navToggle?.addEventListener("click", () => {
    if (window.matchMedia("(max-width: 700px)").matches) {
      document.body.classList.remove("mobile-dashboard-nav-open");
      return;
    }
    setNavCollapsed(!document.body.classList.contains("dashboard-nav-collapsed"));
  });

  mobileNavButton?.addEventListener("click", () => {
    document.body.classList.add("mobile-dashboard-nav-open");
  });

  profile?.addEventListener("click", () => {
    const open = profileMenu.hidden;
    profileMenu.hidden = !open;
    profile.setAttribute("aria-expanded", String(open));
  });

  profileMenu?.addEventListener("click", (event) => {
    const action = event.target.closest("button");
    if (!action) return;
    showToast(`${Core.text(action.textContent, "Profile action")} selected`);
    profileMenu.hidden = true;
    profile?.setAttribute("aria-expanded", "false");
  });

  notificationButton?.addEventListener("click", () => {
    const open = notificationPanel.hidden;
    notificationPanel.hidden = !open;
    notificationButton.setAttribute("aria-expanded", String(open));
  });

  modalForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    if (modalHandler && modalHandler(new FormData(modalForm), modalForm) === false) return;
    closeModal();
  });

  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-close-modal]")) closeModal();
    if (!event.target.closest("#workspace-profile-menu, #workspace-profile") && profileMenu) {
      profileMenu.hidden = true;
      profile?.setAttribute("aria-expanded", "false");
    }
    if (!event.target.closest("#workspace-notification-panel, #workspace-notifications") && notificationPanel) {
      notificationPanel.hidden = true;
      notificationButton?.setAttribute("aria-expanded", "false");
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeModal();
      document.body.classList.remove("mobile-dashboard-nav-open");
      if (notificationPanel) notificationPanel.hidden = true;
      if (profileMenu) profileMenu.hidden = true;
    }
  });

  setNavCollapsed(true);
  window.GovHubUI = { escapeHtml, icon, showToast, openModal, closeModal, setNavCollapsed, safeUrl: Core.safeUrl, route: Core.route };
})();
