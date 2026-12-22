/** Thêm dấu chấm phân cách hàng nghìn, không dùng locale, không làm tròn. Ví dụ: 1000000 → "1.000.000" */
export const formatNumber = (n: number): string => {
  const [intPart, decPart] = n.toString().split('.');
  const formatted = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return decPart ? `${formatted},${decPart}` : formatted;
};

/** Hiển thị tiền VNĐ đầy đủ với dấu chấm phân cách, không làm tròn. Ví dụ: 1000000000 → "1.000.000.000 VNĐ" */
export const formatVND = (n: number): string =>
  `${formatNumber(Number(n || 0))} VNĐ`;

/** Hiển thị tiền VNĐ rút gọn theo đơn vị tỷ/triệu. Dùng ở chỗ không gian hẹp. */
export const formatVNDShort = (n: number): string => {
  const value = Number(n || 0);
  if (Math.abs(value) >= 1_000_000_000)
    return `${(value / 1_000_000_000).toFixed(2)} tỷ`;
  if (Math.abs(value) >= 1_000_000)
    return `${(value / 1_000_000).toFixed(1)} triệu`;
  return formatVND(value);
};

/** Đọc số tiền từ API / file: number, chuỗi Decimal ("6000000.00"), "1.234.567" (dấu chấm
 *  hàng nghìn) hoặc "1,234,567". Không phải số → null. */
export const parseMoney = (value: unknown): number | null => {
  if (value === undefined || value === null) return null;
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  const text = String(value).trim();
  if (!text) return null;
  if (/^-?\d{1,3}(\.\d{3})+$/.test(text)) return Number(text.replace(/\./g, ''));
  if (/^-?\d{1,3}(,\d{3})+$/.test(text)) return Number(text.replace(/,/g, ''));
  if (/^-?\d+(\.\d+)?$/.test(text)) return Number(text);
  return null;
};

/** Hiển thị số tiền: làm tròn tới đồng, dấu chấm hàng nghìn ("12.000.000"). Chỉ dùng để HIỂN
 *  THỊ — giá trị gốc / file Excel giữ nguyên. Trống → `empty`; chữ không phải số giữ nguyên. */
export const formatMoneyDisplay = (value: unknown, empty = '-'): string => {
  if (value === undefined || value === null || String(value).trim() === '') return empty;
  const n = parseMoney(value);
  return n === null ? String(value) : formatNumber(Math.round(n));
};
