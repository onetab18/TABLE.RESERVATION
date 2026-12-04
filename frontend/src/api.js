import { useEffect, useState } from 'react';

const TOKEN_KEY = 'restaurant_access_token';

export function storeToken(token) {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export const hasToken = () => Boolean(sessionStorage.getItem(TOKEN_KEY));

export async function api(path, { method = 'GET', body, query, signal } = {}) {
  const params = new URLSearchParams(Object.entries(query ?? {}).filter(([, value]) => value !== '' && value != null));
  const token = sessionStorage.getItem(TOKEN_KEY);
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch('/api/v1' + path + (params.size ? '?' + params : ''), {
      method, headers, signal, body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error('Нет связи с сервером. Попробуйте ещё раз.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (token && ['UNAUTHORIZED', 'USER_BLOCKED'].includes(data?.error?.code)) {
      storeToken(null);
      window.dispatchEvent(new Event('session-ended'));
    }
    const error = data?.error;
    throw Object.assign(new Error(error?.message ?? 'Не удалось выполнить запрос'), error);
  }
  return data;
}

export function useApi(path, query, revision = 0) {
  const key = query ? JSON.stringify(query) : '';
  const [state, set] = useState({ loading: Boolean(path) });
  useEffect(() => {
    if (!path) {
      set({ loading: false });
      return;
    }
    const controller = new AbortController();
    set({ loading: true });
    api(path, { query: key ? JSON.parse(key) : undefined, signal: controller.signal }).then(
      data => set({ loading: false, data }),
      error => { if (error.name !== 'AbortError') set({ loading: false, error }); },
    );
    return () => controller.abort();
  }, [path, key, revision]);
  return state;
}
