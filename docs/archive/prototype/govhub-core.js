(function () {
  "use strict";

  const defaults = {
    apiBase: "",
    timeoutMs: 10000,
    storage: true,
    namespace: "govhub.frontend.v1",
  };

  const config = Object.freeze({ ...defaults, ...(window.GOVHUB_CONFIG || {}) });

  function text(value, fallback = "") {
    if (value === null || value === undefined) return fallback;
    const result = String(value).trim();
    return result || fallback;
  }

  function number(value, fallback = 0, minimum = -Infinity, maximum = Infinity) {
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) return fallback;
    return Math.min(maximum, Math.max(minimum, parsed));
  }

  function boolean(value, fallback = false) {
    if (typeof value === "boolean") return value;
    if (typeof value === "string") {
      if (/^(true|yes|1)$/i.test(value)) return true;
      if (/^(false|no|0)$/i.test(value)) return false;
    }
    if (typeof value === "number") return value !== 0;
    return fallback;
  }

  function array(value, fallback = []) {
    return Array.isArray(value) ? value : Array.isArray(fallback) ? fallback : [];
  }

  function object(value, fallback = {}) {
    return value && typeof value === "object" && !Array.isArray(value) ? value : fallback;
  }

  function date(value, fallback = new Date()) {
    const parsed = Object.prototype.toString.call(value) === "[object Date]" ? new Date(value.getTime()) : new Date(value);
    if (!Number.isNaN(parsed.getTime())) return parsed;
    const replacement = Object.prototype.toString.call(fallback) === "[object Date]" ? new Date(fallback.getTime()) : new Date(fallback);
    return Number.isNaN(replacement.getTime()) ? new Date() : replacement;
  }

  function id(value, fallback = "item") {
    const normalized = text(value, fallback).replace(/[^a-zA-Z0-9_.:-]+/g, "-").replace(/^-+|-+$/g, "");
    return normalized || fallback;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      "'": "&#39;",
      '"': "&quot;",
    })[character]);
  }

  function sanitizeHtml(value) {
    const template = document.createElement("template");
    template.innerHTML = String(value ?? "");
    const allowed = new Set(["ARTICLE", "DIV", "SECTION", "P", "STRONG", "EM", "UL", "OL", "LI", "BR", "SPAN", "SMALL", "H2", "H3", "H4", "TIME", "DETAILS", "SUMMARY"]);
    const allowedAttributes = new Set(["class", "role", "aria-label", "datetime", "title"]);
    const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_ELEMENT);
    const elements = [];
    while (walker.nextNode()) elements.push(walker.currentNode);
    elements.forEach((element) => {
      if (!allowed.has(element.tagName)) {
        element.replaceWith(...element.childNodes);
        return;
      }
      [...element.attributes].forEach((attribute) => {
        if (!allowedAttributes.has(attribute.name)) element.removeAttribute(attribute.name);
      });
    });
    return template.innerHTML;
  }

  function safeUrl(value, fallback = "#") {
    const candidate = text(value);
    if (!candidate) return fallback;
    if (/^(?:#|\/|\.\/|\.\.\/)/.test(candidate)) return candidate;
    try {
      const parsed = new URL(candidate, window.location.href);
      return /^(https?:|mailto:|tel:)$/.test(parsed.protocol) ? candidate : fallback;
    } catch {
      return fallback;
    }
  }

  function route(value) {
    const target = safeUrl(value);
    if (target === "#") return target;
    const treatment = /^#eds-(?:colors|full)$/.test(window.location.hash) ? window.location.hash : "";
    return target.split("#")[0] + treatment;
  }

  function clone(value) {
    if (value === null || typeof value !== "object") return value;
    if (Object.prototype.toString.call(value) === "[object Date]") return new Date(value.getTime());
    if (Array.isArray(value)) return value.map(clone);
    return Object.entries(value).reduce((copy, [key, entry]) => {
      if (key !== "__proto__" && key !== "constructor" && key !== "prototype") copy[key] = clone(entry);
      return copy;
    }, {});
  }

  function atPath(source, path) {
    return text(path).split(".").filter(Boolean).reduce((current, key) => current?.[key], source);
  }

  function injectedData() {
    const inline = document.querySelector("#govhub-data[type='application/json']");
    if (!inline) return window.GOVHUB_DATA || {};
    try {
      return { ...JSON.parse(inline.textContent || "{}"), ...(window.GOVHUB_DATA || {}) };
    } catch {
      return window.GOVHUB_DATA || {};
    }
  }

  function storageKey(path) {
    return `${config.namespace}.${path}`;
  }

  function load(path, fallback) {
    if (!config.storage) return clone(fallback);
    try {
      const raw = window.localStorage.getItem(storageKey(path));
      return raw === null ? clone(fallback) : JSON.parse(raw);
    } catch {
      return clone(fallback);
    }
  }

  function save(path, value) {
    if (config.storage) {
      try {
        window.localStorage.setItem(storageKey(path), JSON.stringify(value));
      } catch {
        window.dispatchEvent(new CustomEvent("govhub:storage-error", { detail: { path } }));
      }
    }
    window.dispatchEvent(new CustomEvent("govhub:data-change", { detail: { path, value: clone(value) } }));
    return value;
  }

  function clear(path) {
    try {
      if (path) window.localStorage.removeItem(storageKey(path));
      else Object.keys(window.localStorage).filter((key) => key.startsWith(`${config.namespace}.`)).forEach((key) => window.localStorage.removeItem(key));
    } catch {
      return false;
    }
    return true;
  }

  function resolve(path, fallback, normalizer = (value) => value) {
    const injected = atPath(injectedData(), path);
    const source = injected === undefined ? load(path, fallback) : injected;
    try {
      return normalizer(clone(source));
    } catch {
      return normalizer(clone(fallback));
    }
  }

  function collection(path, fallback, normalizer = (value) => value) {
    return resolve(path, fallback, (value) => array(value, fallback).map((item, index) => normalizer(object(item), index)).filter(Boolean));
  }

  function percentage(part, total) {
    const denominator = number(total, 0, 0);
    if (!denominator) return 0;
    return Math.round((number(part, 0, 0) / denominator) * 100);
  }

  function formatTimestamp(value, reference = new Date()) {
    const target = date(value, reference);
    const sameDay = target.toDateString() === reference.toDateString();
    const time = target.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    if (sameDay) return time;
    const sameYear = target.getFullYear() === reference.getFullYear();
    const day = target.toLocaleDateString([], { month: "short", day: "numeric", ...(sameYear ? {} : { year: "numeric" }) });
    return `${day} · ${time}`;
  }

  function emit(name, detail = {}) {
    window.dispatchEvent(new CustomEvent(`govhub:${name}`, { detail: clone(detail) }));
  }

  async function request(path, options = {}) {
    if (!config.apiBase) return { ok: false, offline: true, data: null, status: 0 };
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), number(options.timeoutMs, config.timeoutMs, 1000));
    try {
      const response = await fetch(`${config.apiBase.replace(/\/$/, "")}/${String(path).replace(/^\//, "")}`, {
        ...options,
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        signal: controller.signal,
      });
      const contentType = response.headers.get("content-type") || "";
      const data = contentType.includes("application/json") ? await response.json() : await response.text();
      return { ok: response.ok, offline: false, data, status: response.status };
    } catch (error) {
      return { ok: false, offline: false, data: null, status: 0, error: text(error?.message, "Request failed") };
    } finally {
      window.clearTimeout(timer);
    }
  }

  function download(name, content, type = "application/json") {
    const blob = new Blob([content], { type });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = text(name, "govhub-export.json");
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  function downloadJson(name, value) {
    download(name, JSON.stringify(value, null, 2));
  }

  function renderFailure(container, title, error) {
    if (!container) return;
    container.innerHTML = `<section class="shell-error" role="alert"><strong>${escapeHtml(title)}</strong><span>${escapeHtml(text(error?.message, "The view could not be rendered."))}</span><button type="button" data-shell-reload>Reload view</button></section>`;
    container.querySelector("[data-shell-reload]")?.addEventListener("click", () => window.location.reload());
  }

  function guardedRender(container, title, render) {
    try {
      return render();
    } catch (error) {
      renderFailure(container, title, error);
      emit("render-error", { title, message: text(error?.message) });
      return undefined;
    }
  }

  window.GovHubCore = Object.freeze({
    config,
    text,
    number,
    boolean,
    array,
    object,
    date,
    id,
    escapeHtml,
    sanitizeHtml,
    safeUrl,
    route,
    clone,
    resolve,
    collection,
    load,
    save,
    clear,
    percentage,
    formatTimestamp,
    emit,
    request,
    download,
    downloadJson,
    renderFailure,
    guardedRender,
  });
})();
