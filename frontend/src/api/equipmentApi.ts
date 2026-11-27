import axios from 'axios';
import { attachAuthRefreshInterceptor } from './client';
import {
  Equipment,
  EquipmentCreatePayload,
  EquipmentFilterParams,
  EquipmentListResponse,
  EquipmentMaintenance,
  EquipmentMovement,
  EquipmentTag,
} from '../types/equipment';
import { applyCsrfInterceptor } from './axiosClient';

const API_BASE_URL = import.meta.env.VITE_API_URL || '';

export const equipmentHttpClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1/equipments`,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

export const catalogHttpClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

applyCsrfInterceptor(equipmentHttpClient);
applyCsrfInterceptor(catalogHttpClient);
attachAuthRefreshInterceptor(equipmentHttpClient);
attachAuthRefreshInterceptor(catalogHttpClient);

export const CATEGORY_ENDPOINT_MAP: Record<string, string> = {
  tipo: '/equipment-types',
  localizacao: '/sectors',
  situacao: '/equipment-statuses',
  tipo_manutencao: '/maintenance-types',
};

const tagCategoryCache = new Map<number, string>();

const getCatalogEndpoint = (category: string): string => {
  return CATEGORY_ENDPOINT_MAP[category.toLowerCase()] || '/equipment-types';
};

export const equipmentApi = {
  getEquipments: async (params?: EquipmentFilterParams): Promise<EquipmentListResponse> => {
    const response = await equipmentHttpClient.get<EquipmentListResponse>('', {
      params,
      paramsSerializer: {
        indexes: null, // serializa arrays como ?type=1&type=2
      },
    });
    return response.data;
  },

  getEquipmentDetail: async (id: number): Promise<Equipment> => {
    const response = await equipmentHttpClient.get<Equipment>(`/${id}`);
    return response.data;
  },

  getWindowsKey: async (id: number): Promise<{ windows_product_key: string }> => {
    const response = await equipmentHttpClient.get<{ windows_product_key: string }>(`/${id}/windows-key`);
    return response.data;
  },

  createEquipment: async (payload: EquipmentCreatePayload): Promise<Equipment> => {
    const response = await equipmentHttpClient.post<Equipment>('', payload);
    return response.data;
  },

  updateEquipment: async (id: number, payload: Partial<EquipmentCreatePayload>): Promise<Equipment> => {
    const response = await equipmentHttpClient.put<Equipment>(`/${id}`, payload);
    return response.data;
  },

  getTags: async (category?: string): Promise<EquipmentTag[]> => {
    const response = await equipmentHttpClient.get<EquipmentTag[]>('/tags', {
      params: category ? { category } : undefined,
    });
    if (Array.isArray(response.data)) {
      for (const item of response.data) {
        if (item && item.id && item.category) {
          tagCategoryCache.set(item.id, item.category);
        }
      }
    }
    return response.data;
  },

  createTag: async (category: string, name: string): Promise<EquipmentTag> => {
    const endpoint = getCatalogEndpoint(category);
    try {
      const response = await catalogHttpClient.post<any>(endpoint, { name });
      const created: EquipmentTag = {
        id: response.data.id,
        category,
        name: response.data.name,
        created_at: response.data.created_at || new Date().toISOString(),
      };
      if (created.id) {
        tagCategoryCache.set(created.id, category);
      }
      return created;
    } catch {
      // Fallback para rota unificada /tags
      const response = await equipmentHttpClient.post<EquipmentTag>('/tags', { category, name });
      if (response.data?.id) {
        tagCategoryCache.set(response.data.id, category);
      }
      return response.data;
    }
  },

  updateTag: async (id: number, name: string, category?: string): Promise<EquipmentTag> => {
    const resolvedCategory = category || tagCategoryCache.get(id);
    if (resolvedCategory) {
      const endpoint = getCatalogEndpoint(resolvedCategory);
      try {
        const response = await catalogHttpClient.put<any>(`${endpoint}/${id}`, { name });
        return {
          id: response.data?.id ?? id,
          category: resolvedCategory,
          name: response.data?.name ?? name,
          created_at: response.data?.created_at || new Date().toISOString(),
        };
      } catch {
        // Fallback para rota /tags
      }
    }
    const response = await equipmentHttpClient.put<EquipmentTag>(
      resolvedCategory ? `/tags/${resolvedCategory}/${id}` : `/tags/${id}`,
      { name }
    );
    return response.data;
  },

  deleteTag: async (id: number, category?: string): Promise<{ message: string }> => {
    const resolvedCategory = category || tagCategoryCache.get(id);
    if (resolvedCategory) {
      const endpoint = getCatalogEndpoint(resolvedCategory);
      try {
        const response = await catalogHttpClient.delete<{ message: string }>(`${endpoint}/${id}`);
        tagCategoryCache.delete(id);
        return response.data;
      } catch {
        // Fallback para rota /tags
      }
    }
    const response = await equipmentHttpClient.delete<{ message: string }>(
      resolvedCategory ? `/tags/${resolvedCategory}/${id}` : `/tags/${id}`
    );
    tagCategoryCache.delete(id);
    return response.data;
  },

  recordMovement: async (
    equipmentId: number,
    payload: {
      origin_sector_id?: number;
      destination_sector_id?: number;
      origin_location?: string;
      destination_location?: string;
      movement_date: string;
      notes?: string;
    }
  ): Promise<EquipmentMovement> => {
    const response = await equipmentHttpClient.post<EquipmentMovement>(`/${equipmentId}/movements`, payload);
    return response.data;
  },

  recordMaintenance: async (
    equipmentId: number,
    payload: {
      maintenance_type_id?: number;
      started_at?: string;
      maintenance_date?: string;
      maintenance_type?: string;
      description: string;
      notes?: string;
    }
  ): Promise<EquipmentMaintenance> => {
    const response = await equipmentHttpClient.post<EquipmentMaintenance>(`/${equipmentId}/maintenances`, payload);
    return response.data;
  },

  updateMaintenance: async (
    equipmentId: number,
    maintenanceId: number,
    payload: {
      maintenance_type_id?: number;
      started_at?: string;
      completed_at?: string | null;
      maintenance_date?: string;
      maintenance_type?: string;
      description?: string;
      notes?: string | null;
    }
  ): Promise<EquipmentMaintenance> => {
    const response = await equipmentHttpClient.put<EquipmentMaintenance>(
      `/${equipmentId}/maintenances/${maintenanceId}`,
      payload
    );
    return response.data;
  },

  completeMaintenance: async (
    equipmentId: number,
    maintenanceId: number,
    payload: {
      new_status_id: number;
      completed_at?: string;
      notes?: string;
    }
  ): Promise<EquipmentMaintenance> => {
    const response = await equipmentHttpClient.post<EquipmentMaintenance>(
      `/${equipmentId}/maintenances/${maintenanceId}/complete`,
      payload
    );
    return response.data;
  },

  deleteMaintenance: async (equipmentId: number, maintenanceId: number): Promise<{ message: string }> => {
    const response = await equipmentHttpClient.delete<{ message: string }>(
      `/${equipmentId}/maintenances/${maintenanceId}`
    );
    return response.data;
  },

  getSuggestions: async (field: string, prefix: string, limit: number = 10): Promise<string[]> => {
    const response = await equipmentHttpClient.get<string[]>('/suggestions', {
      params: { field, prefix, limit },
    });
    return response.data;
  },

  exportEquipments: async (params?: Omit<EquipmentFilterParams, 'page' | 'limit'>): Promise<{ data: Blob; filename: string }> => {
    const response = await equipmentHttpClient.get('/export', {
      params,
      responseType: 'blob',
      paramsSerializer: {
        indexes: null,
      },
    });

    let filename = 'patrimonio_export.xlsx';
    const disposition = response.headers['content-disposition'];
    if (disposition && disposition.includes('filename=')) {
      const match = disposition.match(/filename="?([^"]+)"?/);
      if (match && match[1]) {
        filename = match[1];
      }
    }

    return { data: response.data, filename };
  },
};
