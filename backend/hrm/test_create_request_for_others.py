# -*- coding: utf-8 -*-
"""
Tạo đơn hộ: các API tạo đơn (nghỉ phép tháng, đăng ký / nghỉ không phép, giải trình, làm online) nhận employee_id
trong body mà không kiểm → nhân viên bất kỳ tạo được đơn đứng tên người khác. Nay chỉ chính mình, HCNS/Admin, quản
lý của người đó (QLTT / QL cấp 2 / cấp 3 / trưởng phòng / quản lý của QLTT) — hrm/models.py::create_request_for_other_denied.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from employee.models import Department, Employee
from hrm.models import CREATE_REQUEST_FOR_OTHER_DENIED

START = dt.date(2025, 1, 1)


def _emp(code, dept, *, is_hr=False, staff=False, manager=None):
    user = User.objects.create_user(username=code.lower(), password='x', is_staff=staff)
    return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}', department=dept,
                                   is_hr=is_hr, manager=manager, start_date=START, employment_status='ACTIVE')


class CreateRequestForOthersTests(TestCase):
    """Phòng A: boss (QLTT) → mid → grand; staff có QLTT là boss. Phòng B: other, head_b (trưởng phòng B).
    HCNS: hr (is_hr). Admin: admin (is_staff)."""

    LEAVE = '/api-hrm/monthly-leave-requests/'
    REG = '/api-hrm/registration-requests/'
    EXPL = '/api-hrm/attendance-explanations/'
    ONLINE = '/api-hrm/online-work-requests/'

    def setUp(self):
        dept_a = Department.objects.create(name='Phòng A', code='PA')
        dept_b = Department.objects.create(name='Phòng B', code='PB')
        dept_hr = Department.objects.create(name='Hành chính nhân sự', code='HCNS')
        self.boss = _emp('NV00201', dept_a)
        self.staff = _emp('NV00202', dept_a, manager=self.boss)
        self.mid = _emp('NV00203', dept_a, manager=self.boss)
        self.grand = _emp('NV00204', dept_a, manager=self.mid)
        self.other = _emp('NV00205', dept_b)
        self.head_b = _emp('NV00206', dept_b)
        Department.objects.filter(pk=dept_b.pk).update(manager=self.head_b)
        self.hr = _emp('NV00207', dept_hr, is_hr=True)
        self.admin = _emp('NV00208', None, staff=True)

    def _post(self, creator, url, target, employee_id=None):
        day = '2026-12-20'
        emp_id = target.id if employee_id is None else employee_id
        payload = {
            self.LEAVE: {'employee_id': emp_id, 'attendance_date': day, 'original_status': 'ABSENT',
                         'expected_status': 'PRESENT', 'reason': 'test'},
            self.REG: {'employee_id': emp_id, 'attendance_date': day, 'registration_type': 'UNAUTHORIZED_ABSENCE',
                       'reason': 'test'},
            self.EXPL: {'employee_id': emp_id, 'attendance_date': day, 'original_status': 'LATE',
                        'expected_status': 'PRESENT', 'explanation_type': 'LATE', 'reason': 'test'},
            self.ONLINE: {'employee_id': emp_id, 'work_date': day, 'reason': 'test'},
        }[url]
        client = APIClient()
        client.force_authenticate(creator.user)
        return client.post(url, payload, format='json')

    @staticmethod
    def _denied(r):
        return r.status_code == 403 and (r.data or {}).get('error') == CREATE_REQUEST_FOR_OTHER_DENIED

    def test_staff_cannot_create_for_other(self):
        for url in (self.LEAVE, self.REG, self.EXPL, self.ONLINE):
            for target in (self.other, self.mid):  # phòng khác, đồng nghiệp cùng phòng
                r = self._post(self.staff, url, target)
                self.assertTrue(self._denied(r), (url, target.employee_id, r.status_code, r.data))

    def test_employee_id_variants_cannot_bypass(self):
        for variant in (f'{self.other.id}.0', str(self.other.id), f' {self.other.id} '):
            r = self._post(self.staff, self.REG, self.other, employee_id=variant)
            self.assertTrue(self._denied(r), (variant, r.status_code, r.data))

    def test_allowed_creators_not_blocked(self):
        allowed = [
            (self.staff, self.staff),   # chính mình
            (self.boss, self.staff),    # QLTT
            (self.boss, self.grand),    # cấp dưới gián tiếp (quản lý của quản lý)
            (self.head_b, self.other),  # trưởng phòng
            (self.hr, self.other),      # HCNS: mọi người
            (self.admin, self.other),   # Admin: mọi người
        ]
        for url in (self.LEAVE, self.REG, self.EXPL, self.ONLINE):
            for creator, target in allowed:
                r = self._post(creator, url, target)
                self.assertFalse(self._denied(r), (url, creator.employee_id, target.employee_id, r.data))

    def test_manager_cannot_create_outside_team(self):
        for url in (self.LEAVE, self.REG):
            self.assertTrue(self._denied(self._post(self.boss, url, self.other)), url)
            self.assertTrue(self._denied(self._post(self.mid, url, self.staff)), url)  # đồng cấp

    def test_unknown_or_missing_employee_left_to_serializer(self):
        r = self._post(self.staff, self.REG, self.staff, employee_id=999999)
        self.assertEqual(r.status_code, 400, r.data)
        r = self._post(self.staff, self.REG, self.staff, employee_id='')
        self.assertFalse(self._denied(r), r.data)
