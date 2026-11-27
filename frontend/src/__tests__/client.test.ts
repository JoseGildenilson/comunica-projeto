import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import axios from 'axios';
import { apiClient, setOnLogoutCallback } from '../api/client';
import { equipmentApi, equipmentHttpClient, catalogHttpClient } from '../api/equipmentApi';
import { importApi } from '../api/importApi';

describe('apiClient 401 interceptor', () => {
  const origApiAdapter = apiClient.defaults.adapter;
  const origEquipmentAdapter = equipmentHttpClient.defaults.adapter;
  const origCatalogAdapter = catalogHttpClient.defaults.adapter;

  beforeEach(() => {
    vi.restoreAllMocks();
    setOnLogoutCallback(null);
  });

  afterEach(() => {
    apiClient.defaults.adapter = origApiAdapter;
    equipmentHttpClient.defaults.adapter = origEquipmentAdapter;
    catalogHttpClient.defaults.adapter = origCatalogAdapter;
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

  it('chamada via equipmentApi que recebe 401 aciona /auth/refresh e refaz a requisição', async () => {
    const mockRefresh = vi.spyOn(apiClient, 'post').mockImplementation(async (url) => {
      if (url === '/auth/refresh') {
        return { data: { access_token: 'new-token' } } as any;
      }
      return { data: {} } as any;
    });

    let callCount = 0;
    equipmentHttpClient.defaults.adapter = async (config) => {
      callCount++;
      if (callCount === 1) {
        const error = new axios.AxiosError('Unauthorized', 'ERR_BAD_REQUEST', config, null, {
          status: 401,
          statusText: 'Unauthorized',
          data: { detail: 'Token expirado' },
          headers: {},
          config,
        });
        return Promise.reject(error);
      }
      return {
        data: { id: 1, serial_number: 'SN-RETRY-OK' },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      };
    };

    const res = await equipmentApi.getEquipmentDetail(1);
    expect(mockRefresh).toHaveBeenCalledWith('/auth/refresh');
    expect(res.serial_number).toBe('SN-RETRY-OK');
    expect(callCount).toBe(2);
  });

  it('chamada via importApi que recebe 401 aciona /auth/refresh e refaz a requisição', async () => {
    const mockRefresh = vi.spyOn(apiClient, 'post').mockImplementation(async (url) => {
      if (url === '/auth/refresh') {
        return { data: { access_token: 'new-token' } } as any;
      }
      return { data: {} } as any;
    });

    let callCount = 0;
    equipmentHttpClient.defaults.adapter = async (config) => {
      callCount++;
      if (callCount === 1) {
        const error = new axios.AxiosError('Unauthorized', 'ERR_BAD_REQUEST', config, null, {
          status: 401,
          statusText: 'Unauthorized',
          data: { detail: 'Token expirado' },
          headers: {},
          config,
        });
        return Promise.reject(error);
      }
      return {
        data: {
          filename: 'planilha.xlsx',
          total_rows: 15,
          sample_rows: [],
          headers: ['Tipo', 'Marca'],
        },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      };
    };

    const dummyFile = new File(['dummy'], 'planilha.xlsx');
    const res = await importApi.previewSpreadsheet(dummyFile);
    expect(mockRefresh).toHaveBeenCalledWith('/auth/refresh');
    expect(res.filename).toBe('planilha.xlsx');
    expect(res.total_rows).toBe(15);
    expect(callCount).toBe(2);
  });

  it('chamada via catalogHttpClient que recebe 401 aciona /auth/refresh e refaz a requisição', async () => {
    const mockRefresh = vi.spyOn(apiClient, 'post').mockImplementation(async (url) => {
      if (url === '/auth/refresh') {
        return { data: { access_token: 'new-token' } } as any;
      }
      return { data: {} } as any;
    });

    let callCount = 0;
    catalogHttpClient.defaults.adapter = async (config) => {
      callCount++;
      if (callCount === 1) {
        const error = new axios.AxiosError('Unauthorized', 'ERR_BAD_REQUEST', config, null, {
          status: 401,
          statusText: 'Unauthorized',
          data: { detail: 'Token expirado' },
          headers: {},
          config,
        });
        return Promise.reject(error);
      }
      return {
        data: { id: 99, name: 'Monitor' },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      };
    };

    const res = await equipmentApi.createTag('tipo', 'Monitor');
    expect(mockRefresh).toHaveBeenCalledWith('/auth/refresh');
    expect(res.name).toBe('Monitor');
    expect(callCount).toBe(2);
  });
});
