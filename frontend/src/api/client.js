export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, status, payload = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

let traceListener = null;

export function setApiTraceListener(listener) {
  traceListener = listener;
}

function emitTrace(entry) {
  if (typeof traceListener === 'function') {
    traceListener(entry);
  }
}

export async function apiRequest(path, options = {}) {
  const {
    method = 'GET',
    token = null,
    json = undefined,
    form = undefined,
    multipart = undefined,
  } = options;

  const headers = {};
  let body;

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  if (multipart !== undefined) {
    body = multipart;
  } else if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(json);
  } else if (form !== undefined) {
    headers['Content-Type'] = 'application/x-www-form-urlencoded';
    body = new URLSearchParams(form).toString();
  }

  const url = `${API_BASE_URL}${path}`;
  const startedAt = performance.now();

  let response;
  try {
    response = await fetch(url, { method, headers, body });
  } catch (err) {
    const durationMs = Math.round(performance.now() - startedAt);
    emitTrace({
      id: `${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
      method,
      path,
      status: 0,
      durationMs,
      ok: false,
      response: { error: `Network error calling ${url}: ${err.message}` },
      timestamp: new Date().toLocaleTimeString(),
    });
    throw new ApiError(
      `Cannot reach FastAPI backend at ${API_BASE_URL}. Make sure uvicorn is running.`,
      0,
    );
  }

  const durationMs = Math.round(performance.now() - startedAt);
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }

  emitTrace({
    id: `${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
    method,
    path,
    status: response.status,
    durationMs,
    ok: response.ok,
    response: data,
    timestamp: new Date().toLocaleTimeString(),
  });

  if (!response.ok) {
    const detail =
      typeof data?.detail === 'string'
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((d) => `${d.loc?.slice(-1)[0] || 'field'}: ${d.msg}`).join('; ')
          : `Request failed with HTTP ${response.status}`;
    throw new ApiError(detail, response.status, data);
  }

  return data;
}
