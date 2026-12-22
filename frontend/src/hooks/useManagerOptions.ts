import { useEffect, useState } from 'react';
import { employeesAPI } from '../utils/api';

export interface ManagerOption {
  value: string;
  label: string;
}

interface ManagerCandidate {
  id: number;
  employee_id?: string;
  full_name?: string;
  position_title?: string | null;
  department?: number | string | null;
  department_name?: string | null;
  employment_status?: string;
  end_date?: string | null;
}

/** Vị trí thường là trưởng phòng / trưởng nhóm: tên vị trí bắt đầu bằng "Trưởng phòng" / "Trưởng nhóm". */
export const isLeaderTitle = (title?: string | null): boolean =>
  /^\s*trưởng\s+(phòng|nhóm)/i.test((title || '').normalize('NFC'));

/**
 * Lựa chọn cho ô "Trưởng phòng": chỉ nhân viên đang làm (người đang được chọn vẫn giữ).
 * Thứ tự: người của phòng này (và bộ phận con) có vị trí "Trưởng phòng / Trưởng nhóm…" (gợi ý)
 * → người khác của phòng này → mọi nhân viên khác.
 */
export function buildManagerOptions(
  employees: ManagerCandidate[],
  currentId: string | undefined,
  departmentIds: number[],
  today: string,
): { options: ManagerOption[]; suggested: number } {
  const working = (e: ManagerCandidate) =>
    e.employment_status !== 'INACTIVE' && !(e.end_date && String(e.end_date) < today);
  const inDept = (e: ManagerCandidate) => departmentIds.includes(Number(e.department));
  const rank = (e: ManagerCandidate) => (inDept(e) ? (isLeaderTitle(e.position_title) ? 0 : 1) : 2);
  const list = employees
    .filter((e) => working(e) || String(e.id) === currentId)
    .sort((a, b) => rank(a) - rank(b)
      || String(a.full_name || '').localeCompare(String(b.full_name || ''), 'vi'));
  const options = list.map((e) => ({
    value: String(e.id),
    label: `${rank(e) === 0 ? '★ Gợi ý · ' : ''}${e.full_name} (${e.employee_id})`
      + `${e.position_title ? ` – ${e.position_title}` : ''}`
      + `${!inDept(e) && e.department_name ? ` · ${e.department_name}` : ''}`,
  }));
  return {
    options: [{ value: '', label: 'Chưa chỉ định' }, ...options],
    suggested: list.filter((e) => rank(e) === 0).length,
  };
}

/** Ô "Trưởng phòng" ở trang tạo / sửa phòng ban: nạp danh sách nhân viên một lần. */
export function useManagerOptions(
  currentId?: string,
  departmentIds: number[] = [],
): { options: ManagerOption[]; loading: boolean; suggested: number } {
  const [employees, setEmployees] = useState<ManagerCandidate[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    employeesAPI
      .list({ page_size: 1000 })
      .then((res) => { if (alive) setEmployees((res?.results || []) as unknown as ManagerCandidate[]); })
      .catch(() => { if (alive) setEmployees([]); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);

  const today = new Date().toLocaleDateString('sv-SE');
  return { ...buildManagerOptions(employees, currentId, departmentIds, today), loading };
}
