export class ApiError extends Error {
  constructor(message, status, details) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

// Task Force Lead and Administration keep the demo backend's original /api
// contract. Only the browser-facing prefix changes so it cannot collide with
// UXFile's submitter/reviewer FastAPI service.
function backendPath(path) {
  return path.startsWith("/api/") ? `/task-admin-api${path.slice(4)}` : path;
}

export async function api(path, options = {}) {
  const response = await fetch(backendPath(path), {
    ...options,
    credentials: "same-origin",
    headers: options.body ? { "Content-Type": "application/json", ...(options.headers || {}) } : options.headers,
  });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) throw new ApiError(payload?.error || "Request failed", response.status, payload?.details);
  return payload;
}

export function post(path, body = {}) {
  return api(path, { method: "POST", body: JSON.stringify(body) });
}
