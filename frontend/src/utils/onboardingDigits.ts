/** Kiểm tra ô chỉ gồm chữ số của form nhận việc — giới hạn lấy từ GET /api-hrm/system-rules/ (section "onboarding"). */

/** Đúng `min` chữ số (hoặc từ `min` tới `max`). Chưa có quy định (`min` undefined) thì chỉ kiểm tra là số. */
export const digitsError = (val: string, min?: number, max?: number): string => {
  if (!/^\d*$/.test(val)) return 'Chỉ được nhập số';
  if (min === undefined) return '';
  const hi = max ?? min;
  if (val.length > hi) return `Tối đa ${hi} chữ số`;
  if (val.length > 0 && val.length < min) return min === hi ? `Còn thiếu ${min - val.length} số` : `Tối thiểu ${min} chữ số`;
  return '';
};

/** Số chữ số phải là MỘT trong `options` (vd mã BHXH: 10 hoặc 12 — 11 không hợp lệ). */
export const digitOptionsError = (val: string, options?: number[]): string => {
  if (!/^\d*$/.test(val)) return 'Chỉ được nhập số';
  if (!options?.length || !val) return '';
  const sorted = [...options].sort((a, b) => a - b);
  const hi = sorted[sorted.length - 1];
  if (val.length > hi) return `Tối đa ${hi} chữ số`;
  if (sorted.includes(val.length)) return '';
  return `Phải có ${sorted.join(' hoặc ')} chữ số (hiện ${val.length})`;
};

/** Độ dài tối đa cho ô nhập (maxLength) từ danh sách độ dài hợp lệ. */
export const maxDigits = (options?: number[]): number | undefined =>
  options?.length ? Math.max(...options) : undefined;
