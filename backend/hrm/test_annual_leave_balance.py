# -*- coding: utf-8 -*-
"""Số phép năm còn lại: xem không được ghi, tính lại phải idempotent, tự cập nhật khi đơn nghỉ phép đổi trạng thái.

Lỗi cũ: replay_month lấy Employee.annual_leave_balance ĐÃ LƯU làm điểm xuất phát, trừ phép của tháng rồi lưu lại →
mỗi lần mở lịch chấm công / duyệt đơn / báo cáo lại trừ thêm một lượt (số dư âm dần). Xem hrm/annual_leave.py.
"""
import datetime as dt
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APITestCase

from employee.models import Department, Employee
from hrm.annual_leave import compute_annual_leave_balance, refresh_annual_leave_balance
from hrm.event_models import EmployeeEvent
from hrm.main_api import EmployeeState


def _leave(employee, day, half=False, final_status='APPROVED'):
    """Đơn Nghỉ phép tháng + 2 bước duyệt (QLTT rồi HCNS) như taodon_views._create_approval_event."""
    expected = 'HALF_DAY' if half else 'FULL_DAY'
    request = EmployeeEvent.objects.create(
        employee=employee, event_date=day, event_type='explanation',
        data={'explanation_type': 'LEAVE', 'status': final_status, 'date': str(day), 'expected_status': expected,
              **({'half_day_period': 'MORNING'} if half else {})},
    )
    for level in ('DIRECT_MANAGER', 'HR'):
        EmployeeEvent.objects.create(
            employee=employee, event_date=day, event_type='explanation_approval', reference_event=request,
            data={'approved_for_event_id': request.id, 'explanation_type': 'LEAVE', 'date': str(day),
                  'expected_status': expected, 'approval_level': level, 'action': 'APPROVE'},
        )
    return request


class AnnualLeaveBalanceTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(name='Phòng Test Phép', code='TPN')
        cls.user = User.objects.create_user(username='leave_nv', password='x')
        cls.emp = Employee.objects.create(user=cls.user, employee_id='NV00409', full_name='NV phép', department=dept,
                                          start_date=dt.date(2025, 1, 1), contract_type='OFFICIAL')
        _leave(cls.emp, dt.date(2026, 10, 13))               # thứ 3: 1 ngày
        _leave(cls.emp, dt.date(2026, 11, 10))               # thứ 3: 1 ngày
        _leave(cls.emp, dt.date(2026, 11, 17), half=True)    # thứ 3: nửa ngày
        _leave(cls.emp, dt.date(2026, 11, 19), final_status='REJECTED')  # duyệt rồi từ chối lại: không trừ

    def setUp(self):
        # Số dư đang lưu đã bị trừ lặp — xem không được đụng vào.
        Employee.objects.filter(pk=self.emp.pk).update(annual_leave_balance=Decimal('-1635'),
                                                       annual_leave_balance_year=2026)

    def _stored(self):
        self.emp.refresh_from_db()
        return self.emp.annual_leave_balance, self.emp.annual_leave_balance_year

    def test_replay_nhieu_lan_khong_doi_so_du_va_on_dinh(self):
        results = [EmployeeState.replay_month('NV00409', 2026, 11) for _ in range(3)]
        self.assertEqual([r['annual_leave_used'] for r in results], [1.5, 1.5, 1.5])
        self.assertEqual(len({r['state']['remaining_annual_leave'] for r in results}), 1)
        self.assertEqual(self._stored(), (Decimal('-1635.00'), 2026))

    def test_replay_nam_khac_khong_reset_so_du(self):
        EmployeeState.replay_month('NV00409', 2025, 12)
        EmployeeState.replay_month('NV00409', 2027, 1)
        self.assertEqual(self._stored(), (Decimal('-1635.00'), 2026))

    def test_get_calendar_view_khong_ghi_so_du(self):
        self.client.force_authenticate(self.user)
        for _ in range(3):
            response = self.client.get('/api-hrm/attendance/calendar-view/', {'year': 2026, 'month': 11})
            self.assertEqual(response.status_code, 200, response.content[:500])
        self.assertEqual(self._stored(), (Decimal('-1635.00'), 2026))

    def test_tinh_so_du_tu_dau_nam(self):
        # 12 phép năm − (1 tháng 10 + 1,5 tháng 11); đơn bị từ chối lại không trừ. Không phụ thuộc số đang lưu.
        self.assertEqual(compute_annual_leave_balance(self.emp, 2026), Decimal('9.50'))
        self.assertEqual(compute_annual_leave_balance(self.emp, 2025), Decimal('12.00'))
        self.assertEqual(self._stored(), (Decimal('-1635.00'), 2026))

    def test_refresh_idempotent(self):
        for _ in range(3):
            self.assertEqual(refresh_annual_leave_balance(self.emp, 2026), Decimal('9.50'))
            self.assertEqual(self._stored(), (Decimal('9.50'), 2026))
            EmployeeState.replay_month('NV00409', 2026, 11)  # xem xen giữa: không đổi
            self.assertEqual(self._stored(), (Decimal('9.50'), 2026))

    def test_lenh_mac_dinh_dry_run_roi_apply(self):
        out = StringIO()
        call_command('recompute_annual_leave_balance', '--year', '2026', '--employee', 'NV00409', stdout=out)
        self.assertIn('DIFF NV00409 hien_tai=-1635.00 (nam 2026) dung=9.50 (nam 2026) lech=-1644.50', out.getvalue())
        self.assertIn('DRY-RUN', out.getvalue())
        self.assertEqual(self._stored(), (Decimal('-1635.00'), 2026))

        call_command('recompute_annual_leave_balance', '--year', '2026', '--employee', 'NV00409', '--apply',
                     stdout=StringIO())
        self.assertEqual(self._stored(), (Decimal('9.50'), 2026))
        out = StringIO()
        call_command('recompute_annual_leave_balance', '--year', '2026', '--employee', 'NV00409', stdout=out)
        self.assertIn('lech=0', out.getvalue())
        self.assertNotIn('DIFF NV00409', out.getvalue())


class AnnualLeaveRefreshTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(name='Phòng Quy tắc Phép', code='TQP')

    def _emp(self, code, **kw):
        user = User.objects.create_user(username=f'u_{code.lower()}', password='x')
        return Employee.objects.create(user=user, employee_id=code, full_name=code, department=self.dept, **kw)

    def test_so_phep_nam_theo_cau_hinh_cong_ty(self):
        emp = self._emp('NV00410', start_date=dt.date(2025, 1, 1), contract_type='OFFICIAL')
        _leave(emp, dt.date(2026, 9, 8))
        with mock.patch('hrm.annual_leave.annual_leave_days_per_year', return_value=14):
            self.assertEqual(compute_annual_leave_balance(emp, 2026), Decimal('13.00'))

    def test_phep_ca_ngay_thu_7_chi_lam_sang_tinh_nua_ngay(self):
        emp = self._emp('NV00411', start_date=dt.date(2025, 1, 1), contract_type='OFFICIAL')
        _leave(emp, dt.date(2026, 12, 12))  # thứ 7 tuần 2
        self.assertEqual(compute_annual_leave_balance(emp, 2026), Decimal('11.50'))
        Employee.objects.filter(pk=emp.pk).update(saturday_afternoon_always_workday=True)  # làm chiều thứ 7
        emp.refresh_from_db()
        self.assertEqual(compute_annual_leave_balance(emp, 2026), Decimal('11.00'))

    def test_tu_tinh_lai_khi_duyet_huy_tu_choi(self):
        emp = self._emp('NV00412', start_date=dt.date(2025, 1, 1), contract_type='OFFICIAL')
        Employee.objects.filter(pk=emp.pk).update(annual_leave_balance=Decimal('-999'), annual_leave_balance_year=2026)
        with self.captureOnCommitCallbacks(execute=True):
            request = _leave(emp, dt.date(2026, 11, 10), final_status='PENDING')
        emp.refresh_from_db()
        self.assertEqual((emp.annual_leave_balance, emp.annual_leave_balance_year), (Decimal('12.00'), 2026))

        with self.captureOnCommitCallbacks(execute=True):
            request.data = {**request.data, 'status': 'APPROVED'}
            request.save()
        emp.refresh_from_db()
        self.assertEqual(emp.annual_leave_balance, Decimal('11.00'))

        with self.captureOnCommitCallbacks(execute=True):
            request.data = {**request.data, 'status': 'CANCELLED'}
            request.save()
        emp.refresh_from_db()
        self.assertEqual(emp.annual_leave_balance, Decimal('12.00'))

        with self.captureOnCommitCallbacks(execute=True):
            request.data = {**request.data, 'status': 'APPROVED'}
            request.save()
        with self.captureOnCommitCallbacks(execute=True):
            request.delete()
        emp.refresh_from_db()
        self.assertEqual(emp.annual_leave_balance, Decimal('12.00'))

    def test_event_khac_khong_kich_hoat(self):
        emp = self._emp('NV00413', start_date=dt.date(2025, 1, 1), contract_type='OFFICIAL')
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            EmployeeEvent.objects.create(employee=emp, event_date=dt.date(2026, 11, 10), event_type='explanation',
                                         data={'explanation_type': 'LATE', 'status': 'APPROVED'})
            EmployeeEvent.objects.create(employee=emp, event_date=dt.date(2026, 11, 10), event_type='attendance',
                                         data={'check_in': '08:00'})
        self.assertEqual(callbacks, [])
