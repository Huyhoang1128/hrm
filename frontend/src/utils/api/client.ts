import axios from 'axios';
import type { AxiosInstance } from 'axios';

export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
// Create axios instance for Management API
export const managementApi: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  timeout: 300000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// ... rest of the file

// Request interceptor for Management API
managementApi.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('accessToken');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    if (typeof FormData !== 'undefined' && config.data instanceof FormData) {
      delete config.headers['Content-Type'];
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Response interceptor for Management API with auto-refresh
managementApi.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // Nếu 401 và chưa retry
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;

      const refreshToken = localStorage.getItem('refreshToken');

      if (!refreshToken) {
        // Không có refresh token = phiên chắc chắn đã chết (đã bị xoá từ 1
        // lần refresh thất bại trước đó, hoặc chưa từng đăng nhập đúng
        // cách). Trước đây chỉ ném lỗi rồi "để ProtectedRoute tự xử lý" —
        // nhưng ProtectedRoute chỉ đọc AuthContext.user (state React set 1
        // lần lúc đăng nhập, KHÔNG tự đồng bộ lại khi token bị xoá ở đây),
        // nên UI vẫn hiển thị như đang đăng nhập bình thường cho tới khi
        // người dùng bấm 1 hành động MỚI và gặp đúng lỗi kỹ thuật thô này
        // (case thực tế 2026-09-24: điền xong cả form "Thêm tài sản mới"
        // mới lộ ra "No refresh token available" lúc bấm Lưu, không rõ
        // nguyên nhân gì). Điều hướng về /login NGAY khi phát hiện.
        console.log('❌ No refresh token available');
        localStorage.removeItem('accessToken');
        if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
          window.location.href = '/login';
        }
        return Promise.reject(new Error('No refresh token available'));
      }

      try {
        console.log('🔄 Attempting to refresh token...');

        // Call refresh endpoint (KHÔNG dùng managementApi để tránh loop)
        const { data } = await axios.post(`${API_BASE_URL}/api-hrm/users/token/refresh/`, {
          refresh: refreshToken,
        });

        console.log('✅ Token refreshed successfully');

        // Save new access token
        localStorage.setItem('accessToken', data.access);

        // Optional: Update refresh token if backend rotates it
        if (data.refresh) {
          localStorage.setItem('refreshToken', data.refresh);
        }

        // Retry original request with new token
        originalRequest.headers.Authorization = `Bearer ${data.access}`;
        return managementApi(originalRequest);

      } catch (refreshError: any) {
        console.error('❌ Token refresh failed:', refreshError);

        // Chỉ coi là phiên hỏng THẬT SỰ (và điều hướng về /login) khi
        // backend đã XÁC NHẬN refresh token không hợp lệ (401/403). Nếu là
        // lỗi mạng/timeout tạm thời (không có response), KHÔNG xoá token —
        // tránh đăng xuất oan chỉ vì mất mạng thoáng qua; request tiếp theo
        // sẽ tự thử refresh lại bình thường.
        const refreshStatus = refreshError?.response?.status;
        if (refreshStatus === 401 || refreshStatus === 403) {
          localStorage.removeItem('accessToken');
          localStorage.removeItem('refreshToken');
          if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
            window.location.href = '/login';
          }
        }
        return Promise.reject(refreshError);
      }
    }

    return Promise.reject(error);
  }
);
