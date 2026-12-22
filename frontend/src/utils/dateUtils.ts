/**
 * Convert YYYY-MM-DD (API format) → DD/MM/YYYY (display format)
 */
export function toDisplayDate(s: string | null | undefined): string {
  if (!s) return '';
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) return `${m[3]}/${m[2]}/${m[1]}`;
  return s;
}

/**
 * Convert DD/MM/YYYY (display format) → YYYY-MM-DD (API format)
 * Trả về chuỗi rỗng nếu không parse được.
 */
export function toApiDate(s: string | null | undefined): string {
  if (!s) return '';
  const m = s.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (m) return `${m[3]}-${m[2]}-${m[1]}`;
  // Nếu đã là YYYY-MM-DD thì giữ nguyên
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  return '';
}

/**
 * Format để hiển thị (dùng trong JSX text, không phải input)
 */
export function formatDate(s: string | null | undefined): string {
  if (!s) return 'Chưa có dữ liệu';
  return toDisplayDate(s) || s;
}

// ── Hiển thị NGÀY LỊCH ──────────────────────────────────────────────────────
//
// Không dùng toLocaleDateString cho ngày lịch: nó định dạng theo múi giờ mặc
// định của Intl, còn lịch chấm công dựng ngày và gửi API theo getDate() (giờ của
// Date). Trên một số máy (Safari/macOS) hai múi giờ này lệch nhau nên bấm ô 14/11
// mà tiêu đề lại ghi 13/11. new Date('YYYY-MM-DD') còn là 0h UTC, ở múi giờ âm
// lùi mất 1 ngày. Các hàm dưới chỉ đọc ngày/tháng/năm bằng getDate()... (cùng
// cách dựng ô lịch) nên luôn khớp ngày người dùng đã bấm.

const pad2 = (n: number) => String(n).padStart(2, '0');
const WEEKDAYS_VI = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'];

/** Mốc NỘP đơn: submitted_at (top-level, trong data hoặc event_data), thiếu thì created_at.
 *  Đơn HCNS tạo hộ / nhập sau sự việc có created_at là lúc gõ vào hệ thống, nên timeline dựa
 *  trên created_at hiện "duyệt trước khi tạo"; submitted_at cũng là mốc báo cáo vi phạm dùng
 *  để chấm hạn. */
export function requestSubmittedAt(ev: any): string {
  return ev?.submitted_at || ev?.data?.submitted_at || ev?.event_data?.submitted_at || ev?.created_at || '';
}

/** 'YYYY-MM-DD' của một Date theo giờ của Date (đúng chuỗi gửi API cho ngày đó). */
export function dateKey(d: Date): string {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

/** Đọc một ngày lịch: chuỗi chỉ có ngày ('YYYY-MM-DD') dựng 0h theo giờ máy;
 *  chuỗi có giờ (created_at...) là một thời điểm thật. Không đọc được → null. */
export function toCalendarDate(value: Date | string | null | undefined): Date | null {
  if (!value) return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  const m = value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

/**
 * Hiển thị một ngày lịch: '14/11/2026'; weekday: 'Thứ Bảy, 14/11/2026';
 * long: 'Thứ Bảy, 14 tháng 11, 2026'. Trống → `fallback`; chuỗi không đọc được
 * thì trả nguyên chuỗi.
 */
export function formatDay(
  value: Date | string | null | undefined,
  opts: { weekday?: boolean; long?: boolean; fallback?: string } = {},
): string {
  const fallback = opts.fallback ?? '';
  if (!value) return fallback;
  const d = toCalendarDate(value);
  if (!d) return typeof value === 'string' ? value : fallback;
  if (opts.long) return `${WEEKDAYS_VI[d.getDay()]}, ${d.getDate()} tháng ${d.getMonth() + 1}, ${d.getFullYear()}`;
  const day = `${pad2(d.getDate())}/${pad2(d.getMonth() + 1)}/${d.getFullYear()}`;
  return opts.weekday ? `${WEEKDAYS_VI[d.getDay()]}, ${day}` : day;
}
