import { describe, it, expect, beforeEach } from 'vitest';
import { getCookie, applyCsrfInterceptor } from '../api/axiosClient';
import { api as authHttpClient } from '../api/authApi';
import { equipmentHttpClient } from '../api/equipmentApi';
import axios from 'axios';

describe('axiosClient e proteção CSRF Double-Submit Cookie', () => {
  beforeEach(() => {
    document.cookie = 'csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  it('extrai valor do cookie corretamente via getCookie', () => {
    expect(getCookie('csrf_token')).toBeNull();
    document.cookie = 'csrf_token=abc123token; path=/';
    expect(getCookie('csrf_token')).toBe('abc123token');
  });

  it('injeta X-CSRF-Token apenas em métodos mutáveis (POST, PUT, PATCH, DELETE)', async () => {
    document.cookie = 'csrf_token=secret-csrf-value; path=/';
    const instance = applyCsrfInterceptor(axios.create());

    const handlers = (instance.interceptors.request as any).handlers;
    const fulfilled = handlers[handlers.length - 1].fulfilled;

    const postCfg = fulfilled({ method: 'post', headers: {} });
    expect(postCfg.headers['X-CSRF-Token']).toBe('secret-csrf-value');

    const putCfg = fulfilled({ method: 'PUT', headers: {} });
    expect(putCfg.headers['X-CSRF-Token']).toBe('secret-csrf-value');

    const delCfg = fulfilled({ method: 'delete', headers: {} });
    expect(delCfg.headers['X-CSRF-Token']).toBe('secret-csrf-value');

    const getCfg = fulfilled({ method: 'get', headers: {} });
    expect(getCfg.headers['X-CSRF-Token']).toBeUndefined();
  });

  it('aplica interceptor CSRF tanto no cliente authApi quanto no equipmentHttpClient', () => {
    document.cookie = 'csrf_token=shared-csrf-999; path=/';

    const authHandlers = (authHttpClient.interceptors.request as any).handlers;
    expect(authHandlers.length).toBeGreaterThan(0);
    const authCfg = authHandlers[authHandlers.length - 1].fulfilled({
      method: 'post',
      headers: {},
    });
    expect(authCfg.headers['X-CSRF-Token']).toBe('shared-csrf-999');

    const eqHandlers = (equipmentHttpClient.interceptors.request as any).handlers;
    expect(eqHandlers.length).toBeGreaterThan(0);
    const eqCfg = eqHandlers[eqHandlers.length - 1].fulfilled({
      method: 'put',
      headers: {},
    });
    expect(eqCfg.headers['X-CSRF-Token']).toBe('shared-csrf-999');
  });
});
