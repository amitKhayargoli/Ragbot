const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

export type ErrorDetail = string | { code?: string; message?: string; [key: string]: unknown };

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
    readonly context: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isFormData = typeof FormData !== 'undefined' && init.body instanceof FormData;
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: 'include',
    headers: {
      ...(isFormData ? {} : { 'content-type': 'application/json' }),
      ...init.headers,
    },
  });
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null) as { detail?: ErrorDetail } | T | null;
  if (!response.ok) {
    const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : undefined;
    const message = typeof detail === 'string'
      ? detail
      : detail?.message ?? `Request failed with status ${response.status}.`;
    const code = typeof detail === 'object' ? detail.code : undefined;
    const context = typeof detail === 'object' ? detail : {};
    if (response.status === 401 && typeof window !== 'undefined') {
      window.dispatchEvent(new Event('ragbot:session-expired'));
    }
    throw new ApiError(message, response.status, code, context);
  }
  return body as T;
}
