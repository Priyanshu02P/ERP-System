const API = '/api/v1';

// CSRF token is kept strictly in memory (never localStorage/sessionStorage).
let _csrfToken = '';
let _authHooks = {
  onUnauthorized: null,
  onPasswordChangeRequired: null,
  onSandboxExpired: null,
};

export function setCsrfToken(token) {
  _csrfToken = token || '';
}

export function registerAuthHooks(hooks) {
  _authHooks = { ..._authHooks, ...hooks };
}

const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

export async function api(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  if (UNSAFE_METHODS.has(method) && _csrfToken) {
    headers['X-CSRF-Token'] = _csrfToken;
  }

  const res = await fetch(`${API}${path}`, {
    credentials: 'same-origin',
    ...options,
    method,
    headers,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let code = null;
    try {
      const j = await res.json();
      detail = j.detail || detail;
      code = j.code || null;
    } catch (e) {
      // response wasn't JSON — keep default detail
    }

    if (res.status === 401 && path !== '/auth/login' && path !== '/auth/me') {
      _authHooks.onUnauthorized?.();
    } else if (res.status === 403 && code === 'password_change_required') {
      _authHooks.onPasswordChangeRequired?.();
    } else if (res.status === 410 && code === 'sandbox_expired') {
      _authHooks.onSandboxExpired?.();
    }

    const err = new Error(detail);
    err.status = res.status;
    err.code = code;
    throw err;
  }
  if (res.status === 204) return null;
  return res.json();
}
