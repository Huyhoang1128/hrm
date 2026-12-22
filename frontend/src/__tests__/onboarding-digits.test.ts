/** Ô số của form nhận việc — src/utils/onboardingDigits.ts (giới hạn lấy từ system rules của backend). */
import { describe, it, expect } from 'vitest';
import { digitOptionsError, digitsError, maxDigits } from '../utils/onboardingDigits';

describe('digitsError', () => {
  it('đúng số chữ số / khoảng', () => {
    expect(digitsError('0123456789', 10)).toBe('');
    expect(digitsError('012', 10)).toBe('Còn thiếu 7 số');
    expect(digitsError('012345678901', 10, 13)).toBe('');
    expect(digitsError('12a', 10)).toBe('Chỉ được nhập số');
  });
});

describe('digitOptionsError — mã BHXH 10 hoặc 12 số', () => {
  const options = [10, 12];
  it('nhận 10 và 12 số', () => {
    expect(digitOptionsError('0123456789', options)).toBe('');
    expect(digitOptionsError('001200000001', options)).toBe('');
    expect(digitOptionsError('', options)).toBe('');
  });
  it('11 số / thiếu số báo rõ', () => {
    expect(digitOptionsError('01234567890', options)).toBe('Phải có 10 hoặc 12 chữ số (hiện 11)');
    expect(digitOptionsError('0123', options)).toBe('Phải có 10 hoặc 12 chữ số (hiện 4)');
  });
  it('quá dài / không phải số', () => {
    expect(digitOptionsError('0123456789012', options)).toBe('Tối đa 12 chữ số');
    expect(digitOptionsError('01234x', options)).toBe('Chỉ được nhập số');
  });
  it('chưa tải quy định thì chỉ kiểm tra là số', () => {
    expect(digitOptionsError('01234567890', undefined)).toBe('');
    expect(maxDigits(undefined)).toBeUndefined();
    expect(maxDigits(options)).toBe(12);
  });
});
