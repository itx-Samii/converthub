export const byId = id => document.getElementById(id);
export const readPreference = (key, fallback) => {
  try { return JSON.parse(localStorage.getItem('converthub.' + key)) ?? fallback; }
  catch { return fallback; }
};
export const writePreference = (key, value) => {
  try { localStorage.setItem('converthub.' + key, JSON.stringify(value)); }
  catch { /* Keep the current interface usable without browser storage. */ }
};

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (['disabled','checked','required'].includes(key)) node[key] = Boolean(value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter(child => child != null));
  return node;
}

export async function api(url, method = 'GET', data, binary = false) {
  const options = {method, credentials: 'same-origin'};
  if (data instanceof FormData) options.body = data;
  else if (!['GET','HEAD'].includes(method)) {
    options.headers = {'Content-Type':'application/json'};
    options.body = JSON.stringify(data ?? {});
  }
  let response;
  try { response = await fetch(url, options); }
  catch { throw new Error('Could not reach ConvertHub. Check your connection and try again.'); }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const detail = error.detail || error.error || error.message;
    const message = typeof detail === 'string' ? detail : detail?.message;
    const failure = new Error(message || 'Request failed (' + response.status + ').');
    failure.status = response.status;
    throw failure;
  }
  if (binary) return response.blob();
  const result = await response.text();
  return result ? JSON.parse(result) : null;
}

export function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 ** 2) return +(bytes / 1024).toFixed(1) + ' KB';
  if (bytes < 1024 ** 3) return +(bytes / (1024 ** 2)).toFixed(1) + ' MB';
  return +(bytes / (1024 ** 3)).toFixed(1) + ' GB';
}

export function theme(mode) {
  document.documentElement.dataset.theme = mode;
  document.querySelector('.theme').setAttribute('aria-pressed', String(mode === 'dark'));
  writePreference('theme', mode);
}

export function safeLink(value) {
  if (!value) return null;
  try {
    const url = new URL(value, location.origin);
    return url.origin === location.origin && url.pathname.startsWith('/api/') ? url.href : null;
  } catch { return null; }
}
