import { describe, expect, it } from 'vitest';
import { buildManagerOptions, isLeaderTitle } from '../hooks/useManagerOptions';

const emp = (id: number, full_name: string, extra: Record<string, unknown> = {}) => ({
  id, full_name, employee_id: `NV9${String(id).padStart(4, '0')}`, employment_status: 'ACTIVE', ...extra,
});

describe('buildManagerOptions', () => {
  const today = '2026-12-22';

  it('luôn có "Chưa chỉ định" đầu tiên', () => {
    const { options } = buildManagerOptions([], undefined, [], today);
    expect(options).toEqual([{ value: '', label: 'Chưa chỉ định' }]);
  });

  it('gợi ý trưởng phòng / trưởng nhóm của phòng này lên đầu', () => {
    const { options, suggested } = buildManagerOptions([
      emp(1, 'An', { department: 9, department_name: 'Kho' }),
      emp(2, 'Bình', { department: 5, position_title: 'Nhân viên' }),
      emp(3, 'Chi', { department: 5, position_title: 'Trưởng phòng Kế toán' }),
    ], undefined, [5], today);
    expect(options.map((o) => o.value)).toEqual(['', '3', '2', '1']);
    expect(options[1].label.startsWith('★ Gợi ý')).toBe(true);
    expect(options[3].label).toContain('· Kho');
    expect(suggested).toBe(1);
  });

  it('bỏ người đã nghỉ, trừ người đang được chọn', () => {
    const list = [
      emp(1, 'An', { employment_status: 'INACTIVE' }),
      emp(2, 'Bình', { end_date: '2026-01-01' }),
      emp(3, 'Chi'),
    ];
    expect(buildManagerOptions(list, undefined, [], today).options.map((o) => o.value)).toEqual(['', '3']);
    expect(buildManagerOptions(list, '1', [], today).options.map((o) => o.value)).toEqual(['', '1', '3']);
  });

  it('nhận diện tên vị trí trưởng phòng / trưởng nhóm', () => {
    expect(isLeaderTitle('Trưởng nhóm bán hàng')).toBe(true);
    expect(isLeaderTitle('Phó trưởng phòng')).toBe(false);
    expect(isLeaderTitle(null)).toBe(false);
  });
});
