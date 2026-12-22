import { describe, expect, it } from 'vitest';
import { dateKey, formatDay, requestSubmittedAt, toCalendarDate } from '../utils/dateUtils';

describe('formatDay — hiển thị ngày lịch đúng ngày đã bấm', () => {
  // Ô lịch chấm công dựng ngày bằng new Date('YYYY-MM-DD' + 'T00:00:00') = 0h giờ máy.
  const cell = new Date('2026-11-14T00:00:00');

  it('Date: lấy đúng ngày/tháng/năm của Date, khớp chuỗi gửi API', () => {
    expect(formatDay(cell)).toBe('14/11/2026');
    expect(dateKey(cell)).toBe('2026-11-14');
    expect(formatDay(cell, { weekday: true })).toBe('Thứ Bảy, 14/11/2026');
    expect(formatDay(cell, { long: true })).toBe('Thứ Bảy, 14 tháng 11, 2026');
  });

  it('không phụ thuộc múi giờ của Intl (toLocaleDateString)', () => {
    const original = Date.prototype.toLocaleDateString;
    // Giả lập trình duyệt có múi giờ Intl khác giờ máy: toLocaleDateString lùi 1 ngày.
    Date.prototype.toLocaleDateString = function (
      this: Date,
      locales?: Intl.LocalesArgument,
      options?: Intl.DateTimeFormatOptions,
    ) {
      return original.call(this, locales, { ...options, timeZone: 'Pacific/Pago_Pago' });
    };
    try {
      expect(formatDay(cell)).toBe('14/11/2026');
    } finally {
      Date.prototype.toLocaleDateString = original;
    }
  });

  it("chuỗi 'YYYY-MM-DD' giữ nguyên phần ngày", () => {
    expect(formatDay('2026-11-14')).toBe('14/11/2026');
    expect(formatDay('2026-01-05', { weekday: true })).toBe('Thứ Hai, 05/01/2026');
    expect(dateKey(toCalendarDate('2026-03-01')!)).toBe('2026-03-01');
  });

  it('trống / không đọc được → fallback', () => {
    expect(formatDay(null, { fallback: 'N/A' })).toBe('N/A');
    expect(formatDay('', { fallback: '-' })).toBe('-');
    expect(formatDay('không phải ngày', { fallback: '-' })).toBe('không phải ngày');
    expect(formatDay(new Date('x'), { fallback: '-' })).toBe('-');
    expect(toCalendarDate('x')).toBeNull();
  });
});

describe('requestSubmittedAt — mốc nộp đơn cho timeline', () => {
  it('ưu tiên submitted_at (top-level → data → event_data), thiếu thì created_at', () => {
    expect(requestSubmittedAt({ submitted_at: 'A', data: { submitted_at: 'B' }, created_at: 'C' })).toBe('A');
    expect(requestSubmittedAt({ data: { submitted_at: 'B' }, created_at: 'C' })).toBe('B');
    expect(requestSubmittedAt({ event_data: { submitted_at: 'E' }, created_at: 'C' })).toBe('E');
    expect(requestSubmittedAt({ created_at: 'C' })).toBe('C');
    expect(requestSubmittedAt(null)).toBe('');
  });
});
