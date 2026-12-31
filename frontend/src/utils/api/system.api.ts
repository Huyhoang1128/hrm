import axios from 'axios';
import type { AxiosResponse } from 'axios';
import { managementApi, API_BASE_URL } from './client';

// Public (no-auth) axios instance
const publicApi = axios.create({ baseURL: API_BASE_URL, timeout: 10000 });

// Dashboard API
export const publicStatsAPI = {
  getStats: async (): Promise<{ active: number; department_count: number; monthly_leave: number }> => {
    const res = await publicApi.get('/api-hrm/public/stats/');
    return res.data;
  },
};

export interface AttendanceAppDownloadConfig {
  name: string;
  ios_url: string;
  android_url: string;
}

export const attendanceAppDownloadAPI = {
  getConfig: async (): Promise<AttendanceAppDownloadConfig> => {
    const response: AxiosResponse<AttendanceAppDownloadConfig> =
      await managementApi.get('/api-hrm/attendance-app-download/');
    return response.data;
  },
};

export interface OvertimePerson {
  employee_id: number;
  employee_code: string;
  full_name: string;
  department: string;
  legal_entity: string; // mã pháp nhân hiện tại, '' = chưa có
  hours: number;
}

/** Mã BE dùng cho nhóm nhân viên chưa gán pháp nhân (lọc + key trong by_legal_entity). */
export const NO_LEGAL_ENTITY = '__NO_LEGAL_ENTITY__';

export interface OvertimeLegalEntity {
  code: string;
  name: string;
  total_hours: number;
  employee_count: number;
}

export interface OvertimeStats {
  year: number;
  legal_entity: string | null;
  legal_entities: OvertimeLegalEntity[]; // luôn là tổng cả năm của từng pháp nhân, không phụ thuộc bộ lọc
  total_hours: number;
  employee_count: number;
  months: {
    month: number;
    hours: number;
    employee_count: number;
    top: OvertimePerson | null;
    by_legal_entity: Record<string, number>;
  }[];
  top_employees: OvertimePerson[];
}

export const dashboardAPI = {
  getCTOStats: async (): Promise<any> => {
    const response: AxiosResponse<{ success: boolean; data: any }> =
      await managementApi.get('/dashboard/cto/');
    return response.data.data;
  },

  getHRMStats: async (params?: {
    start_date?: string;
    end_date?: string;
    department_id?: number | '';
    all_time?: boolean;
  }): Promise<any> => {
    const response: AxiosResponse<any> =
      await managementApi.get('/api-hrm/dashboard/', { params });
    return response.data;
  },

  // Thống kê tăng ca đã duyệt theo năm, chia theo pháp nhân — Admin / HCNS / quyền "Xem tab Tăng ca"
  getOvertimeStats: async (year: number, legalEntity = ''): Promise<OvertimeStats> => {
    const params: Record<string, string | number> = { year };
    if (legalEntity) params.legal_entity = legalEntity;
    const response: AxiosResponse<OvertimeStats> =
      await managementApi.get('/api-hrm/dashboard/overtime-stats/', { params });
    return response.data;
  },

  clearCache: async (): Promise<void> => {
    await managementApi.post('/dashboard/cache/clear');
  },
};
