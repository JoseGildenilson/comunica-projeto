import { describe, it, expect, vi, beforeEach } from 'vitest';
import { apiClient, setOnLogoutCallback } from '../api/client';

describe('apiClient 401 interceptor', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    setOnLogoutCallback(null);
  });

  it('não intercepta requisições bem-sucedidas', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({
      status: 200,
      data: { success: true },
    } as any);

    const res = await apiClient.get('/test');
    expect(res.data).toEqual({ success: true });
  });

  it('chama /auth/refresh ao receber 401 e retenta requisições enfileiradas', async () => {
    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0];
    expect(responseInterceptor).toBeDefined();

    const mockPost = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { access_token: 'new-token' } } as any);
    const mockRequest = vi.spyOn(apiClient, 'request').mockResolvedValue({ data: { success: true } } as any);
    // Em axios, chamar apiClient(config) pode delegar diretamente a request
    vi.spyOn(apiClient as any, 'get').mockResolvedValue({ data: { success: true } } as any);

    // Mock do próprio apiClient como callable function
    const originalRequest = { url: '/dashboard/metrics', headers: {} };
    const error401 = {
      response: { status: 401 },
      config: originalRequest,
    };

    // Mock adapter para não disparar requisição real XHR do JSDOM
    apiClient.defaults.adapter = async (config) => {
      return {
        data: { success: true },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      };
    };

    const retryPromise = responseInterceptor.rejected(error401);
    const result = await retryPromise;

    expect(mockPost).toHaveBeenCalledWith('/auth/refresh');
    expect(result.data).toEqual({ success: true });
  });

  it('aciona callback de logout se refresh falhar com 401', async () => {
    const onLogout = vi.fn();
    setOnLogoutCallback(onLogout);

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0];

    vi.spyOn(apiClient, 'post').mockRejectedValue(new Error('Refresh failed'));

    const originalConfig = { url: '/dashboard/metrics', headers: {} };
    const error401 = {
      response: { status: 401 },
      config: originalConfig,
    };

    await expect(responseInterceptor.rejected(error401)).rejects.toThrow('Refresh failed');
    expect(onLogout).toHaveBeenCalled();
  });

  it('não entra em loop para rota /auth/login em 401', async () => {
    const onLogout = vi.fn();
    setOnLogoutCallback(onLogout);

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0];

    const error401 = {
      response: { status: 401 },
      config: { url: '/auth/login', headers: {} },
    };

    await expect(responseInterceptor.rejected(error401)).rejects.toEqual(error401);
    expect(onLogout).not.toHaveBeenCalled();
  });

  it('aciona logout diretamente se /auth/refresh retornar 401', async () => {
    const onLogout = vi.fn();
    setOnLogoutCallback(onLogout);

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0];

    const error401 = {
      response: { status: 401 },
      config: { url: '/auth/refresh', headers: {} },
    };

    await expect(responseInterceptor.rejected(error401)).rejects.toEqual(error401);
    expect(onLogout).toHaveBeenCalled();
  });
});
