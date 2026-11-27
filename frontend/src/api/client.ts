import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from 'axios';
import { applyCsrfInterceptor } from './axiosClient';

const API_BASE_URL = import.meta.env.VITE_API_URL || '';

export const apiClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

let isRefreshing = false;
let failedQueue: Array<{
  resolve: (value?: unknown) => void;
  reject: (reason?: unknown) => void;
}> = [];

let onLogoutCallback: (() => void) | null = null;

export const setOnLogoutCallback = (cb: (() => void) | null) => {
  onLogoutCallback = cb;
};

const processQueue = (error: unknown) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve();
    }
  });
  failedQueue = [];
};

export const attachAuthRefreshInterceptor = (instance: AxiosInstance) => {
  instance.interceptors.response.use(
    (response) => response,
    async (error: AxiosError) => {
      const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

      if (!error.response || error.response.status !== 401) {
        return Promise.reject(error);
      }

      // Rotas de login ou refresh que retornam 401 não devem disparar novo refresh
      const url = originalRequest?.url || '';
      if (url.includes('/auth/login') || url.includes('/auth/refresh')) {
        if (onLogoutCallback && url.includes('/auth/refresh')) {
          onLogoutCallback();
        }
        return Promise.reject(error);
      }

      if (originalRequest._retry) {
        return Promise.reject(error);
      }

      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then(() => instance(originalRequest))
          .catch((err) => Promise.reject(err));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        await apiClient.post('/auth/refresh');
        processQueue(null);
        return instance(originalRequest);
      } catch (refreshError) {
        processQueue(refreshError);
        if (onLogoutCallback) {
          onLogoutCallback();
        }
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }
  );
};

applyCsrfInterceptor(apiClient);
attachAuthRefreshInterceptor(apiClient);
