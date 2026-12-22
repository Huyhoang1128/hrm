# -*- coding: utf-8 -*-
"""/api-hrm/employees/ (danh sách) — lương / thuế / BHXH chỉ hiện cho Admin, HCNS, chính người đó, quản lý trực tiếp.

Danh sách vẫn mở cho mọi người đăng nhập (ô chọn nhân viên ở nhiều màn); trước đây nó trả kèm lương cơ bản, MST,
số BHXH… của cả công ty cho bất kỳ ai.
"""
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from employee.models import Department, Employee, Position
from hrm.serializers import EmployeeListSerializer


def _emp(code, *, is_hr=False, staff=False, manager=None, department=None, position=None):
    user = User.objects.create_user(username=code.lower(), password='x', is_staff=staff)
    return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}', is_hr=is_hr,
                                   manager=manager, department=department, position=position,
                                   basic_salary=Decimal('7000000'), tax_code=f'MST{code}',
                                   social_insurance_number=f'BH{code}')


class EmployeeListSensitiveFieldsTests(TestCase):
    def setUp(self):
        lead = Position.objects.create(title='Trưởng nhóm', code='TN', is_management=True)
        self.boss = _emp('NV00401', position=lead)
        self.owner = _emp('NV00402', manager=self.boss)
        self.other = _emp('NV00403')
        self.hr = _emp('NV00404', is_hr=True)
        self.admin = _emp('NV00405', staff=True)

    def _rows(self, viewer, url='/api-hrm/employees/'):
        c = APIClient()
        c.force_authenticate(viewer.user)
        r = c.get(url, {'page_size': 100})
        self.assertEqual(r.status_code, 200)
        data = r.data.get('results', r.data) if isinstance(r.data, dict) else r.data
        return {row['employee_id']: row for row in data}

    def test_staff_sees_only_own_salary(self):
        rows = self._rows(self.other)
        self.assertIn('NV00402', rows)  # danh sách vẫn mở (ô chọn nhân viên)
        for field in ('basic_salary', 'tax_code', 'social_insurance_number'):
            self.assertIsNone(rows['NV00402'][field], field)
        self.assertEqual(rows['NV00403']['tax_code'], 'MSTNV00403')
        self.assertIsNotNone(rows['NV00403']['basic_salary'])
        # Các trường không nhạy cảm vẫn còn
        self.assertEqual(rows['NV00402']['full_name'], 'NV NV00402')

    def test_hr_admin_and_direct_manager_see_salary(self):
        for viewer in (self.hr, self.admin):
            rows = self._rows(viewer)
            self.assertIsNotNone(rows['NV00403']['basic_salary'], viewer.employee_id)
            self.assertEqual(rows['NV00403']['tax_code'], 'MSTNV00403')
            self.assertEqual(rows['NV00403']['social_insurance_number'], 'BHNV00403')
        rows = self._rows(self.boss)
        self.assertIsNotNone(rows['NV00402']['basic_salary'])

    def test_manager_does_not_see_non_report_salary(self):
        # Quản lý không thuộc HCNS: danh sách bị lọc về cấp dưới trực tiếp; gọi trang phòng ban vẫn ẩn người khác.
        dept = Department.objects.create(name='Phòng X', code='PX')
        Employee.objects.filter(pk__in=[self.owner.pk, self.other.pk]).update(department=dept)
        rows = self._rows(self.boss, f'/api-hrm/departments/{dept.id}/employees/')
        self.assertIsNotNone(rows['NV00402']['basic_salary'])
        self.assertIsNone(rows['NV00403']['basic_salary'])

    def test_hr_lists_outside_main_list_keep_fields_for_hr(self):
        dept = Department.objects.create(name='Phòng Y', code='PY')
        Employee.objects.filter(pk=self.other.pk).update(department=dept)
        rows = self._rows(self.hr, f'/api-hrm/departments/{dept.id}/employees/')
        self.assertEqual(rows['NV00403']['tax_code'], 'MSTNV00403')
        rows = self._rows(self.hr, '/api-hrm/employees/hr_employees/')
        self.assertEqual(rows['NV00404']['tax_code'], 'MSTNV00404')

    def test_no_request_in_context_hides_everything(self):
        data = EmployeeListSerializer(self.other).data
        self.assertIsNone(data['basic_salary'])
        self.assertIsNone(data['tax_code'])
