# -*- coding: utf-8 -*-
"""Quy định chấm công v1 (phiên bản quy định, bảng phạt, cấu hình phụ cấp / hạn mức): ai đăng nhập cũng xem được,
nhưng tạo / sửa / xoá / kích hoạt chỉ Admin hoặc HCNS. Trước đây chỉ cần đăng nhập → nhân viên bất kỳ sửa được mức
phạt, hệ số, phụ cấp hoặc kích hoạt phiên bản khác.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from employee.models import Employee
from hrm.attendance_engine import PolicyLoader
from hrm.attendance_models import AttendancePolicyConfig, AttendancePolicyVersion, PenaltyTierConfig

BASE = '/api/v1/hrm/attendance/'


def _emp(code, *, is_hr=False, staff=False):
    user = User.objects.create_user(username=code.lower(), password='x', is_staff=staff)
    return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}', is_hr=is_hr)


class AttendancePolicyWritePermissionTests(TestCase):
    def setUp(self):
        PolicyLoader.clear_cache()
        self.staff = _emp('NV00501')
        self.hr = _emp('NV00502', is_hr=True)
        self.admin = _emp('NV00503', staff=True)
        self.active = AttendancePolicyVersion.objects.create(
            version_code='v-dang-dung', name='Đang dùng', effective_from=dt.date(2025, 1, 1), is_active=True)
        self.draft = AttendancePolicyVersion.objects.create(
            version_code='v-nhap', name='Nháp', effective_from=dt.date(2027, 1, 1), is_active=False)
        self.tier = PenaltyTierConfig.objects.create(
            version=self.active, order=1, max_minutes=10, fine_amount_regular=50_000,
            fine_amount_manager=50_000, deduct_work_credit=0)
        AttendancePolicyConfig.objects.get_or_create(version=self.active)

    def tearDown(self):
        PolicyLoader.clear_cache()

    def c(self, emp):
        client = APIClient()
        client.force_authenticate(emp.user)
        return client

    def _write_calls(self, client):
        return [
            client.post(f'{BASE}policy-versions/', {'version_code': 'moi', 'name': 'Mới',
                                                    'effective_from': '2027-06-01'}, format='json'),
            client.patch(f'{BASE}policy-versions/{self.draft.id}/', {'name': 'Đổi tên'}, format='json'),
            client.delete(f'{BASE}policy-versions/{self.draft.id}/'),
            client.post(f'{BASE}policy-versions/{self.draft.id}/activate/'),
            client.post(f'{BASE}penalty-tiers/', {'version_id': self.active.id, 'order': 2, 'max_minutes': 30,
                                                  'fine_amount_regular': 1}, format='json'),
            client.patch(f'{BASE}penalty-tiers/{self.tier.id}/', {'fine_amount_regular': 1}, format='json'),
            client.delete(f'{BASE}penalty-tiers/{self.tier.id}/'),
            client.put(f'{BASE}policy-config/{self.active.id}/', {'parking_allowance_per_day': 1}, format='json'),
        ]

    def test_staff_cannot_write(self):
        for r in self._write_calls(self.c(self.staff)):
            self.assertEqual(r.status_code, 403, (r.request['REQUEST_METHOD'], r.request['PATH_INFO']))
        self.draft.refresh_from_db()
        self.tier.refresh_from_db()
        self.assertEqual(self.draft.name, 'Nháp')
        self.assertFalse(self.draft.is_active)
        self.assertEqual(self.tier.fine_amount_regular, 50_000)
        self.assertFalse(AttendancePolicyVersion.objects.filter(version_code='moi').exists())

    def test_staff_can_still_read(self):
        client = self.c(self.staff)
        for url in (f'{BASE}policy-versions/', f'{BASE}policy-versions/{self.active.id}/',
                    f'{BASE}penalty-tiers/', f'{BASE}policy-config/{self.active.id}/'):
            self.assertEqual(client.get(url).status_code, 200, url)

    def test_hr_and_admin_can_write(self):
        for emp in (self.hr, self.admin):
            client = self.c(emp)
            r = client.patch(f'{BASE}penalty-tiers/{self.tier.id}/', {'fine_amount_regular': 60_000}, format='json')
            self.assertEqual(r.status_code, 200, emp.employee_id)
            r = client.patch(f'{BASE}policy-versions/{self.draft.id}/', {'name': f'Sửa bởi {emp.employee_id}'},
                             format='json')
            self.assertEqual(r.status_code, 200, emp.employee_id)
            r = client.put(f'{BASE}policy-config/{self.active.id}/', {'parking_allowance_per_day': 20_000},
                           format='json')
            self.assertEqual(r.status_code, 200, emp.employee_id)
        self.tier.refresh_from_db()
        self.assertEqual(self.tier.fine_amount_regular, 60_000)
