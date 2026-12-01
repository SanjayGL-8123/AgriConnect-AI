// REST API client, JWT access/refresh handling, and WebSocket live-bidding stream

const state = {
  accessToken: localStorage.getItem('agri_access_token') || '',
  refreshToken: localStorage.getItem('agri_refresh_token') || '',
};

export function setTokens(access, refresh) {
  state.accessToken = access || '';
  state.refreshToken = refresh || '';
  if (access) localStorage.setItem('agri_access_token', access);
  else localStorage.removeItem('agri_access_token');
  if (refresh) localStorage.setItem('agri_refresh_token', refresh);
  else localStorage.removeItem('agri_refresh_token');
}

export function hasToken() {
  return Boolean(state.accessToken);
}

async function tryRefresh() {
  if (!state.refreshToken) return false;
  try {
    const res = await fetch('/api/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: state.refreshToken }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    setTokens(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

export async function api(path, { method = 'GET', body = undefined, isForm = false, retry = true } = {}) {
  const headers = {};
  if (!isForm) headers['Content-Type'] = 'application/json';
  if (state.accessToken) headers['Authorization'] = `Bearer ${state.accessToken}`;

  const res = await fetch('/api' + path, {
    method,
    headers,
    body: body === undefined ? undefined : (isForm ? body : JSON.stringify(body)),
  });

  if (res.status === 401 && retry && state.refreshToken) {
    const ok = await tryRefresh();
    if (ok) return api(path, { method, body, isForm, retry: false });
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = typeof data.detail === 'string'
      ? data.detail
      : Array.isArray(data.detail)
        ? data.detail.map(d => d.msg).join('; ')
        : `Request failed (${res.status})`;
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return data;
}

export function inr(val) {
  return '₹' + Number(val ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 2 });
}

export function connectLiveSocket(onEvent) {
  let ws = null;
  let stopped = false;
  let timer = null;

  const open = () => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws/live`);
    ws.onmessage = ev => {
      try {
        onEvent(JSON.parse(ev.data));
      } catch {}
    };
    ws.onclose = () => {
      if (!stopped) timer = setTimeout(open, 2500);
    };
  };
  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    if (ws) ws.close();
  };
}
