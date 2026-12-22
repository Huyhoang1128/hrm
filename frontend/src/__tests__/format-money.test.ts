import { describe, expect, it } from 'vitest';
import { formatMoneyDisplay, parseMoney } from '../utils/formatUtils';

describe('parseMoney', () => {
  it('đọc số, chuỗi Decimal và chuỗi có dấu phân cách hàng nghìn', () => {
    expect(parseMoney(12000000)).toBe(12000000);
    expect(parseMoney('6000000.00')).toBe(6000000);
    expect(parseMoney('1.234.567')).toBe(1234567);
    expect(parseMoney('1,234,567')).toBe(1234567);
    expect(parseMoney('577500.25')).toBe(577500.25);
    expect(parseMoney('-130000')).toBe(-130000);
  });

  it('không phải số → null', () => {
    expect(parseMoney(null)).toBeNull();
    expect(parseMoney('')).toBeNull();
    expect(parseMoney('Có')).toBeNull();
    expect(parseMoney(Number.NaN)).toBeNull();
  });
});

describe('formatMoneyDisplay', () => {
  it('dấu chấm hàng nghìn, không còn phần lẻ Decimal', () => {
    expect(formatMoneyDisplay('6000000.00')).toBe('6.000.000');
    expect(formatMoneyDisplay(12000000)).toBe('12.000.000');
    expect(formatMoneyDisplay('12,000,000')).toBe('12.000.000');
    expect(formatMoneyDisplay('700000.0')).toBe('700.000');
  });

  it('làm tròn tới đồng khi hiện', () => {
    expect(formatMoneyDisplay(577500.25)).toBe('577.500');
    expect(formatMoneyDisplay('577500.5')).toBe('577.501');
  });

  it('trống → giá trị mặc định; chữ giữ nguyên', () => {
    expect(formatMoneyDisplay(null)).toBe('-');
    expect(formatMoneyDisplay('', '')).toBe('');
    expect(formatMoneyDisplay('Có')).toBe('Có');
    expect(formatMoneyDisplay('-')).toBe('-');
  });
});
