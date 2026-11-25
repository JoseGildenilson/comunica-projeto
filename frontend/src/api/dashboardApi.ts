import { apiClient } from './client';
import { DashboardMetrics } from '../types/dashboard';

export const dashboardHttpClient = apiClient;

export const dashboardApi = {
  getMetrics: async (): Promise<DashboardMetrics> => {
    const response = await apiClient.get<DashboardMetrics>('/dashboard/metrics');
    return response.data;
  },
};
