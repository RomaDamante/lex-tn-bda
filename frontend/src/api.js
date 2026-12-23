// Appels au serveur FastAPI. En développement, Vite redirige /api vers le serveur.

const BASE = import.meta.env.VITE_API_URL || "";
const SESSION_KEY = "lextn-admin-session";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Session administrateur : conservée le temps de l'onglet (sessionStorage).
export const session = {
  get() {
    try {
      const value = JSON.parse(sessionStorage.getItem(SESSION_KEY));
      return value && value.expires_at * 1000 > Date.now() ? value : null;
    } catch {
      return null;
    }
  },
  set(value) {
    try { sessionStorage.setItem(SESSION_KEY, JSON.stringify(value)); } catch { /* stockage indisponible */ }
  },
  clear() {
    try { sessionStorage.removeItem(SESSION_KEY); } catch { /* stockage indisponible */ }
  },
};

async function request(path, { method = "GET", body, auth = false } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) {
    const current = session.get();
    if (current) headers.Authorization = `Bearer ${current.token}`;
  }
  let response;
  try {
    response = await fetch(`${BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError("network", 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && auth) session.clear();
    const detail = data?.detail;
    const message = Array.isArray(detail) ? detail.map((d) => d.msg).join(" ; ") : detail;
    throw new ApiError(message || `HTTP ${response.status}`, response.status);
  }
  return data;
}

// Réponse en flux (NDJSON) : un objet JSON par ligne, transmis à onEvent dès son arrivée.
async function stream(path, body, onEvent) {
  let response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError("network", 0);
  }
  if (!response.ok || !response.body) {
    const data = await response.json().catch(() => null);
    throw new ApiError(data?.detail || `HTTP ${response.status}`, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, end).trim();
      buffer = buffer.slice(end + 1);
      if (line) onEvent(JSON.parse(line));
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}

const query = (params = {}) =>
  new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString();

export const api = {
  ask: (body) => request("/api/ask", { method: "POST", body }),
  askStream: (body, onEvent) => stream("/api/ask/stream", body, onEvent),
  search: (params) => request(`/api/search?${query(params)}`),
  facets: () => request("/api/facets"),
  documents: (params) => request(`/api/documents?${query(params)}`),
  document: (id, article) => request(`/api/documents/${id}?${query({ article })}`),
  article: (id) => request(`/api/articles/${id}`),

  login: (username, password) => request("/api/auth/login", { method: "POST", body: { username, password } }),
  me: () => request("/api/auth/me", { auth: true }),
  admin: {
    stats: () => request("/api/admin/stats", { auth: true }),
    logs: (params) => request(`/api/admin/logs?${query(params)}`, { auth: true }),
    index: (body) => request("/api/admin/index", { method: "POST", body, auth: true }),
    indexStatus: () => request("/api/admin/index", { auth: true }),
    importDocument: (body) => request("/api/admin/documents", { method: "POST", body, auth: true }),
    deleteDocument: (id) => request(`/api/admin/documents/${id}`, { method: "DELETE", auth: true }),
    users: () => request("/api/admin/users", { auth: true }),
    createUser: (body) => request("/api/admin/users", { method: "POST", body, auth: true }),
    updateUser: (id, body) => request(`/api/admin/users/${id}`, { method: "PATCH", body, auth: true }),
  },
};
