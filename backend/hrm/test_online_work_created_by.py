"""Đơn Làm việc online phải lưu NGƯỜI TẠO như các loại đơn khác.

Trước đây OnlineWorkRequestViewSet.create() gọi serializer.save() không truyền created_by và
OnlineWorkEventCreateSerializer.create() cũng không ghi created_by → mọi đơn Online hiện
"Người tạo: —", kể cả đơn nhân viên tự tạo.
"""
import datetime as dt
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent

URL = '/api-hrm/online-work-requests/'


def _emp(code, dept, *, is_hr=False, manager=None):
    user = User.objects.create_user(username=code.lower(), password='x')
    return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}', department=dept,
                                   is_hr=is_hr, manager=manager, start_date=dt.date(2025, 1, 1),
                                   employment_status='ACTIVE')


@patch('hrm.registration_views.OnlineWorkRequestViewSet.assert_not_locked', return_value=None)
@patch('hrm.deadline_utils.is_locked_effective', return_value=False)
class OnlineWorkCreatedByTests(TestCase):
    def setUp(self):
        dept = Department.objects.create(name='Phòng A', code='PA')
        hr_dept = Department.objects.create(name='Hành chính nhân sự', code='HCNS')
        self.boss = _emp('NV00461', dept)
        self.staff = _emp('NV00462', dept, manager=self.boss)
        self.hr = _emp('NV00463', hr_dept, is_hr=True)

    def _post(self, creator, target):
        client = APIClient()
        client.force_authenticate(creator.user)
        return client.post(URL, {'employee_id': target.id, 'work_date': '2026-12-28', 'reason': 'Làm online chiều: test',
                                 'expected_status': 'HALF_DAY', 'half_day_period': 'AFTERNOON'}, format='json')

    def test_self_created_records_creator(self, *_):
        r = self._post(self.staff, self.staff)
        self.assertEqual(r.status_code, 201, r.data)
        ev = EmployeeEvent.objects.get(pk=r.data['id'])
        self.assertEqual(ev.created_by_id, self.staff.id)
        self.assertEqual(r.data.get('created_by_name'), self.staff.full_name)

    def test_created_on_behalf_records_actual_creator(self, *_):
        for creator in (self.boss, self.hr):
            r = self._post(creator, self.staff)
            self.assertEqual(r.status_code, 201, (creator.employee_id, r.data))
            ev = EmployeeEvent.objects.get(pk=r.data['id'])
            self.assertEqual(ev.employee_id, self.staff.id)
            self.assertEqual(ev.created_by_id, creator.id, creator.employee_id)
