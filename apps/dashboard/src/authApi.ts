const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

type ErrorDetail = string | { code?: string; message?: string };

export interface DashboardUser {
  id: string;
  email: string;
  fullName: string;
}

interface UserWire {
  id: string;
  email: string;
  full_name: string;
}

export class AuthApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = 'AuthApiError';
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: 'include',
    headers: {
      'content-type': 'application/json',
      ...init.headers,
    },
  });
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null) as { detail?: ErrorDetail } | T | null;
  if (!response.ok) {
    const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : undefined;
    const message = typeof detail === 'string'
      ? detail
      : detail?.message ?? 'Could not complete the request.';
    throw new AuthApiError(message, response.status);
  }
  return body as T;
}

function mapUser(user: UserWire): DashboardUser {
  return { id: user.id, email: user.email, fullName: user.full_name };
}

export async function getCurrentUser(signal?: AbortSignal): Promise<DashboardUser> {
  return mapUser(await request<UserWire>('/api/v1/auth/me', { signal }));
}

export async function login(email: string, password: string): Promise<DashboardUser> {
  return mapUser(await request<UserWire>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  }));
}

export async function logout(): Promise<void> {
  await request<void>('/api/v1/auth/logout', { method: 'POST' });
}
