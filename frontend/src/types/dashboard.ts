export interface DashboardMetrics {
  equipments_total: number;
  equipments_in_maintenance: number;
  equipments_in_use: number;
  equipments_idle: number;
  by_status?: Record<string, number>;
  by_type?: Record<string, number>;
  by_sector?: Record<string, number>;
}
