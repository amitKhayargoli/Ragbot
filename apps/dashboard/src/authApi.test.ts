import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthApiError, getCurrentUser, login, logout } from './authApi';

function response(value: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(value), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('dashboard authentication API', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('restores the current cookie session', async () => {
    const fetchMock = vi.fn().mockResolvedValue(response({
      id: 'user-1',
      email: 'owner@example.com',
      full_name: 'Dashboard Owner',
    }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(getCurrentUser()).resolves.toEqual({
      id: 'user-1',
      email: 'owner@example.com',
      fullName: 'Dashboard Owner',
    });
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/auth/me', expect.objectContaining({
      credentials: 'include',
    }));
  });

  it('submits credentials without persisting the password', async () => {
    const fetchMock = vi.fn().mockResolvedValue(response({
      id: 'user-1',
      email: 'owner@example.com',
      full_name: 'Dashboard Owner',
    }));
    vi.stubGlobal('fetch', fetchMock);

    await login('owner@example.com', 'secret password');

    expect(fetchMock).toHaveBeenCalledWith('/api/v1/auth/login', expect.objectContaining({
      method: 'POST',
      credentials: 'include',
      body: JSON.stringify({ email: 'owner@example.com', password: 'secret password' }),
    }));
  });

  it('surfaces authentication errors and sends logout', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ detail: { message: 'Invalid email or password.' } }, 401))
      .mockResolvedValueOnce(response(undefined, 204));
    vi.stubGlobal('fetch', fetchMock);

    await expect(login('owner@example.com', 'wrong')).rejects.toEqual(
      new AuthApiError('Invalid email or password.', 401),
    );
    await expect(logout()).resolves.toBeUndefined();
    expect(fetchMock).toHaveBeenLastCalledWith('/api/v1/auth/logout', expect.objectContaining({
      method: 'POST',
      credentials: 'include',
    }));
  });
});
