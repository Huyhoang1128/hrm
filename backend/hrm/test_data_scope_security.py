# -*- coding: utf-8 -*-
"""Phạm vi dữ liệu: nhân viên THƯỜNG không đọc / làm được dữ liệu của người khác.

Mỗi lớp test 1 lỗ (trước đây chỉ cần đăng nhập): nhân viên thường bị chặn (hoặc chỉ thấy của mình), còn HCNS /
Admin / quản lý đúng phạm vi vẫn dùng được như trước.
"""
import datetime as dt
from io import BytesIO

import openpyxl
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from employee.models import Department, Employee, Position
from hrm.models import EmployeeContract, EmployeePermission
from hrm.violation_models import ViolationPenaltyOverride

START = dt.date(2025, 1, 1)


def _emp(code, dept, *, is_hr=False, staff=False, manager=None, position=None):
    user = User.objects.create_user(username=code.lower(), password='x', is_staff=staff)
    return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}', department=dept,
                                   is_hr=is_hr, manager=manager, position=position, start_date=START,
                                   employment_status='ACTIVE')


class _Org(TestCase):
    """Phòng A: boss (QLTT, chức vụ quản lý) → mid → grand; staff có QLTT là boss.
    Phòng B: other, head_b (trưởng phòng B). HCNS: hr (is_hr). Admin: admin (is_staff)."""

    def setUp(self):
        self.dept_a = Department.objects.create(name='Phòng A', code='PA')
        self.dept_b = Department.objects.create(name='Phòng B', code='PB')
        self.dept_hr = Department.objects.create(name='Hành chính nhân sự', code='HCNS')
        lead = Position.objects.create(title='Trưởng nhóm', code='TN', is_management=True)
        self.boss = _emp('NV00301', self.dept_a, position=lead)
        self.staff = _emp('NV00302', self.dept_a, manager=self.boss)
        self.mid = _emp('NV00303', self.dept_a, manager=self.boss)
        self.grand = _emp('NV00304', self.dept_a, manager=self.mid)
        self.other = _emp('NV00305', self.dept_b)
        self.head_b = _emp('NV00306', self.dept_b)
        Department.objects.filter(pk=self.dept_b.pk).update(manager=self.head_b)
        self.hr = _emp('NV00307', self.dept_hr, is_hr=True)
        self.admin = _emp('NV00308', None, staff=True)

    def c(self, emp):
        client = APIClient()
        client.force_authenticate(emp.user)
        return client

    @staticmethod
    def _ids(r):
        data = r.data['results'] if isinstance(r.data, dict) and 'results' in r.data else r.data
        return {row['id'] for row in data}


class FinalizationExportExcelScopeTests(_Org):
    """Excel chốt công dùng CHUNG phạm vi với danh sách chốt công."""
    URL = '/api-hrm/work-finalization/export-excel/'
    ALL = {'NV00301', 'NV00302', 'NV00303', 'NV00304', 'NV00305', 'NV00306', 'NV00307', 'NV00308'}

    def _codes(self, emp, **params):
        r = self.c(emp).get(self.URL, {'year': 2026, 'month': 11, **params})
        self.assertEqual(r.status_code, 200, emp.employee_id)
        ws = openpyxl.load_workbook(BytesIO(r.content)).active
        return {v for row in ws.iter_rows(values_only=True) for v in row if isinstance(v, str)} & self.ALL

    def _list_codes(self, emp, **params):
        r = self.c(emp).get('/api-hrm/work-finalization/', {'year': 2026, 'month': 11, **params})
        self.assertEqual(r.status_code, 200)
        return {row.get('ma_nv') for row in r.data['results']} & self.ALL

    def test_staff_gets_nobody_else(self):
        self.assertFalse(self._codes(self.staff) - {'NV00302'})

    def test_manager_direct_reports_only(self):
        codes = self._codes(self.boss)
        self.assertTrue({'NV00302', 'NV00303'} <= codes)
        self.assertFalse(codes & {'NV00304', 'NV00305', 'NV00306', 'NV00307'})

    def test_export_never_wider_than_list(self):
        for emp in (self.staff, self.boss, self.mid):
            self.assertTrue(self._codes(emp) <= self._list_codes(emp) | {emp.employee_id}, emp.employee_id)

    def test_department_filter_cannot_widen_scope(self):
        self.assertNotIn('NV00305', self._codes(self.staff, department_id=self.dept_b.id))
        self.assertNotIn('NV00305', self._codes(self.boss, department_id=self.dept_b.id))

    def test_hr_and_admin_whole_company(self):
        for emp in (self.hr, self.admin):
            codes = self._codes(emp)
            self.assertTrue({'NV00302', 'NV00305', 'NV00301', 'NV00307'} <= codes, emp.employee_id)
        self.assertEqual(self._codes(self.hr, department_id=self.dept_b.id), {'NV00305', 'NV00306'})


class EmployeeContractScopeTests(_Org):
    URL = '/api-hrm/employee-contracts/'

    def setUp(self):
        super().setUp()
        self.own = EmployeeContract.objects.create(employee=self.staff, contract_type='PROBATION')
        self.theirs = EmployeeContract.objects.create(employee=self.other, contract_type='PROBATION')

    def test_staff_sees_only_own(self):
        client = self.c(self.staff)
        r = client.get(self.URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._ids(r), {self.own.id})
        self.assertEqual(self._ids(client.get(self.URL, {'employee_id': self.other.id})), set())
        self.assertEqual(client.get(f'{self.URL}{self.theirs.id}/').status_code, 404)
        self.assertEqual(client.get(f'{self.URL}{self.own.id}/').status_code, 200)
        self.assertEqual(client.get(f'{self.URL}my-contracts/').status_code, 200)
        self.assertEqual(client.get(f'{self.URL}expiring-alert/').status_code, 200)

    def test_staff_cannot_write_or_list_company(self):
        client = self.c(self.staff)
        self.assertEqual(client.post(self.URL, {'employee': self.other.id, 'contract_type': 'PROBATION'},
                                     format='json').status_code, 403)
        self.assertEqual(client.patch(f'{self.URL}{self.own.id}/', {'notes': 'x'}, format='json').status_code, 403)
        self.assertEqual(client.delete(f'{self.URL}{self.theirs.id}/').status_code, 403)
        self.assertEqual(client.post(f'{self.URL}{self.theirs.id}/mark_signed/').status_code, 403)
        self.assertEqual(client.post(f'{self.URL}{self.theirs.id}/cancel_contract/').status_code, 403)
        self.assertEqual(client.get(f'{self.URL}renewal-candidates/').status_code, 403)
        self.assertEqual(client.get(f'{self.URL}expiring_soon/').status_code, 403)
        self.assertTrue(EmployeeContract.objects.filter(pk=self.theirs.pk).exists())

    def test_manager_is_not_hr_for_contracts(self):
        self.assertEqual(self._ids(self.c(self.boss).get(self.URL, {'employee_id': self.staff.id})), set())

    def test_hr_and_admin_see_all(self):
        for emp in (self.hr, self.admin):
            r = self.c(emp).get(self.URL)
            self.assertEqual(r.status_code, 200)
            self.assertTrue({self.own.id, self.theirs.id} <= self._ids(r), emp.employee_id)
            self.assertEqual(self.c(emp).get(f'{self.URL}renewal-candidates/').status_code, 200)


class AttendanceDataScopeTests(_Org):
    CREDITS = '/api-hrm/monthly-work-credits/'
    SUMMARY = '/api/v1/hrm/attendance/monthly-summary/{}/2026/11/'
    EVENT_LOG = '/api/v1/hrm/attendance/event-log/'

    def test_monthly_work_credits(self):
        q = {'year': 2026, 'month': 11}
        self.assertEqual(self.c(self.staff).get(self.CREDITS, {**q, 'employee_id': self.other.id}).status_code, 403)
        self.assertEqual(self.c(self.staff).get(self.CREDITS, {**q, 'department_id': self.dept_b.id}).status_code,
                         403)
        self.assertEqual(self.c(self.staff).get(self.CREDITS, {**q, 'employee_id': self.staff.id}).status_code, 200)
        self.assertEqual(self.c(self.boss).get(self.CREDITS, {**q, 'employee_id': self.staff.id}).status_code, 200)
        self.assertEqual(self.c(self.head_b).get(self.CREDITS, {**q, 'department_id': self.dept_b.id}).status_code,
                         200)
        for emp in (self.hr, self.admin):
            self.assertEqual(self.c(emp).get(self.CREDITS, {**q, 'employee_id': self.other.id}).status_code, 200)

    def test_monthly_work_credits_no_params_is_self_only(self):
        r = self.c(self.staff).get(self.CREDITS, {'year': 2026, 'month': 11})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('NV00305', str(r.data))
        self.assertNotIn('NV00301', str(r.data))

    def test_monthly_summary(self):
        self.assertEqual(self.c(self.staff).get(self.SUMMARY.format(self.other.id)).status_code, 403)
        for emp, target in ((self.staff, self.staff), (self.boss, self.staff), (self.hr, self.other),
                            (self.admin, self.other)):
            self.assertNotEqual(self.c(emp).get(self.SUMMARY.format(target.id)).status_code, 403, emp.employee_id)

    def test_event_log(self):
        self.assertEqual(self.c(self.staff).get(self.EVENT_LOG, {'employee_id': self.other.id}).status_code, 403)
        self.assertEqual(self.c(self.staff).get(self.EVENT_LOG).status_code, 200)
        self.assertEqual(self.c(self.boss).get(self.EVENT_LOG, {'employee_id': self.staff.id}).status_code, 200)
        self.assertEqual(self.c(self.hr).get(self.EVENT_LOG, {'employee_id': self.other.id}).status_code, 200)
        self.assertEqual(self.c(self.admin).get(self.EVENT_LOG).status_code, 200)


class HrListsScopeTests(_Org):
    PERMS = '/api-hrm/employee-permissions/'

    def setUp(self):
        super().setUp()
        self.perm_staff = EmployeePermission.objects.create(employee=self.staff)
        self.perm_other = EmployeePermission.objects.create(employee=self.other, can_approve_leave=True)

    def test_hr_employees(self):
        self.assertEqual(self.c(self.staff).get('/api-hrm/employees/hr_employees/').status_code, 403)
        for emp in (self.hr, self.admin):
            self.assertEqual(self.c(emp).get('/api-hrm/employees/hr_employees/').status_code, 200)

    def test_employee_permissions_staff_only_own(self):
        client = self.c(self.staff)
        r = client.get(self.PERMS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._ids(r), {self.perm_staff.id})
        self.assertEqual(client.get(f'{self.PERMS}{self.perm_other.id}/').status_code, 404)
        self.assertEqual(client.get(f'{self.PERMS}stats/').status_code, 403)
        self.assertEqual(client.get(f'{self.PERMS}employee_permissions/',
                                    {'employee_id': self.other.id}).status_code, 403)
        self.assertEqual(client.get(f'{self.PERMS}employee_permissions/',
                                    {'employee_id': self.staff.id}).status_code, 200)
        self.assertEqual(client.get(f'{self.PERMS}my_permissions/').status_code, 200)
        self.assertNotIn('NV00305', client.get(f'{self.PERMS}export/').content.decode('utf-8'))

    def test_employee_permissions_hr_admin_all(self):
        for emp in (self.hr, self.admin):
            r = self.c(emp).get(self.PERMS)
            self.assertEqual(r.status_code, 200)
            self.assertTrue({self.perm_staff.id, self.perm_other.id} <= self._ids(r), emp.employee_id)
            self.assertEqual(self.c(emp).get(f'{self.PERMS}stats/').status_code, 200)


class ViolationReportApplyOverrideScopeTests(_Org):
    """Dòng "Áp phạt" tay của HCNS cũng theo phạm vi người xem + lọc phòng ban."""
    URL = '/api-hrm/violation-report/'

    def setUp(self):
        super().setUp()
        for emp in (self.staff, self.other):
            ViolationPenaltyOverride.objects.create(employee=emp, event_date=dt.date(2026, 12, 3),
                                                    violation_code='LATE_CREATED', action='apply',
                                                    reason='test', created_by=self.hr)

    def _ids(self, emp, **params):
        r = self.c(emp).get(self.URL, {'year': 2026, 'month': 12, **params})
        self.assertEqual(r.status_code, 200, r.data)
        return {row['employee_id'] for row in r.data['rows'] if row['violation_code'] == 'LATE_CREATED'}

    def test_staff_sees_only_own_applied_row(self):
        self.assertEqual(self._ids(self.staff), {self.staff.id})
        self.assertEqual(self._ids(self.mid), set())

    def test_manager_sees_team_only(self):
        self.assertEqual(self._ids(self.boss), {self.staff.id})

    def test_hr_sees_all_and_department_filter_applies(self):
        self.assertEqual(self._ids(self.hr), {self.staff.id, self.other.id})
        self.assertEqual(self._ids(self.hr, department_id=self.dept_b.id), {self.other.id})
        self.assertEqual(self._ids(self.admin, department_id=self.dept_a.id), {self.staff.id})


class HrmDashboardScopeTests(_Org):
    URL = '/api-hrm/dashboard/'

    def test_staff_without_dashboard_flag_blocked(self):
        self.assertEqual(self.c(self.staff).get(self.URL).status_code, 403)
        self.assertEqual(self.c(self.boss).get(self.URL).status_code, 403)

    def test_dashboard_flag_hr_admin_allowed(self):
        EmployeePermission.objects.create(employee=self.staff, can_view_dashboard_recruitment=True)
        r = self.c(self.staff).get(self.URL)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('basic_salary_fund_by_department', r.data)  # quỹ lương vẫn chỉ Admin
        self.assertEqual(self.c(self.hr).get(self.URL).status_code, 200)
        r = self.c(self.admin).get(self.URL)
        self.assertEqual(r.status_code, 200)
        self.assertIn('basic_salary_fund_by_department', r.data)
