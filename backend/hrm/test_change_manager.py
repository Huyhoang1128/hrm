"""Đổi quản lý trực tiếp hàng loạt (POST /api-hrm/employees/change_manager/): chỉ chuyển cấp dưới đang làm việc
(gồm thử việc). Người đã nghỉ / tạm nghỉ / tạm dừng giữ nguyên quản lý cũ."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from employee.models import Employee

URL = '/api-hrm/employees/change_manager/'


class ChangeManagerWorkingOnlyTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_superuser(username='cm-admin', password='x'))
        self.old = self._emp('NV90301', 'Quản lý cũ')
        self.new = self._emp('NV90302', 'Quản lý mới')
        today = timezone.localdate()
        self.working = self._emp('NV90311', 'Đang làm', manager=self.old)
        self.probation = self._emp('NV90312', 'Thử việc', manager=self.old, contract_type='PROBATION')
        self.leaving_later = self._emp('NV90313', 'Sắp nghỉ', manager=self.old, end_date=today + timedelta(days=5))
        self.left_by_date = self._emp('NV90314', 'Nghỉ theo ngày', manager=self.old,
                                      end_date=today - timedelta(days=3))
        self.left_today = self._emp('NV90315', 'Nghỉ hôm nay', manager=self.old, end_date=today)
        self.left_status = self._emp('NV90316', 'Trạng thái đã nghỉ', manager=self.old, employment_status='INACTIVE')
        self.left_inactive = self._emp('NV90317', 'Đã vô hiệu hoá', manager=self.old, is_active=False)
        self.paused = self._emp('NV90318', 'Tạm dừng', manager=self.old, employment_status='PAUSED')
        self.suspended = self._emp('NV90319', 'Tạm nghỉ', manager=self.old, employment_status='SUSPENDED')

    def _emp(self, code, name, **kwargs):
        user = User.objects.create_user(username=f'cm-{code}', password='x')
        return Employee.objects.create(user=user, employee_id=code, full_name=name, **kwargs)

    def _manager_code(self, emp):
        emp.refresh_from_db()
        return emp.manager.employee_id if emp.manager else None

    def test_only_working_subordinates_move(self):
        resp = self.client.post(URL, {'old_manager_id': self.old.id, 'new_manager_id': self.new.id}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertEqual(body['count'], 3)
        self.assertEqual(body['kept_count'], 6)
        self.assertEqual([e['employee_id'] for e in body['employees']], ['NV90311', 'NV90312', 'NV90313'])
        self.assertIn('giữ nguyên 6 người', body['message'])

        for emp in (self.working, self.probation, self.leaving_later):
            self.assertEqual(self._manager_code(emp), 'NV90302', emp.full_name)
        for emp in (self.left_by_date, self.left_today, self.left_status, self.left_inactive,
                    self.paused, self.suspended):
            self.assertEqual(self._manager_code(emp), 'NV90301', emp.full_name)

    def test_new_manager_reporting_to_old_is_not_self_assigned(self):
        self.new.manager = self.old
        self.new.save(update_fields=['manager'])
        resp = self.client.post(URL, {'old_manager_id': self.old.id, 'new_manager_id': self.new.id}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['count'], 3)
        self.assertEqual(self._manager_code(self.new), 'NV90301')
