"""Trạng thái "Đã nghỉ" bắt buộc Ngày nghỉ việc (employee/status_rules.py): form Sửa / Tạo, nút Vô hiệu hoá,
import Excel; nhân viên đã nghỉ mà chưa có Ngày nghỉ việc không được cộng công lễ. Kích hoạt / vô hiệu hoá
ghi người thao tác vào lịch sử trạng thái."""
import datetime as dt

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APITestCase

from employee.import_serializers import EmployeeImportSerializer
from employee.models import Employee, EmployeeStatusHistory
from employee.status_rules import DEACTIVATE_NEEDS_END_DATE_MESSAGE, END_DATE_REQUIRED_MESSAGE
from hrm.employee_work_utils import is_holiday_creditable
from hrm.finalization_views import _build_daily_summary
from hrm.models import HolidayConfig
from hrm.serializers import EmployeeCreateSerializer, EmployeeSerializer

HOLIDAY = dt.date(2026, 11, 24)


def _emp(code, **kw):
    user = User.objects.create_user(username=f'u_{code.lower()}')
    kw.setdefault('start_date', dt.date(2026, 1, 1))
    return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}', gender='F', **kw)


class HolidayCreditLeftWithoutEndDateTests(TestCase):
    def test_inactive_without_end_date_gets_no_holiday_credit(self):
        e = _emp('NV90201', employment_status='INACTIVE')
        self.assertFalse(is_holiday_creditable(e, HOLIDAY))

    def test_active_without_end_date_still_credited(self):
        e = _emp('NV90202', employment_status='ACTIVE')
        self.assertTrue(is_holiday_creditable(e, HOLIDAY))

    def test_inactive_with_end_date_follows_date_rule(self):
        e = _emp('NV90203', employment_status='INACTIVE', end_date=dt.date(2026, 11, 20))
        self.assertTrue(is_holiday_creditable(e, dt.date(2026, 9, 2)))   # lễ trước khi nghỉ
        self.assertFalse(is_holiday_creditable(e, HOLIDAY))              # lễ sau khi nghỉ

    def test_daily_summary_of_month_has_no_holiday_credit(self):
        HolidayConfig.objects.create(name='Ngày lễ thử', holiday_date=HOLIDAY, is_recurring=False, is_active=True)
        left = _emp('NV90204', employment_status='INACTIVE')
        working = _emp('NV90205', employment_status='ACTIVE')

        def day(e):
            return next(d for d in _build_daily_summary([], 2026, 11, e) if d['date'] == HOLIDAY.isoformat())

        self.assertEqual(day(left)['holiday_credit'], 0.0)
        self.assertEqual(day(working)['holiday_credit'], 1.0)


class EmployeeFormRequiresEndDateTests(TestCase):
    def _patch(self, emp, data):
        s = EmployeeSerializer(emp, data=data, partial=True)
        return s.is_valid(), s.errors

    def test_set_inactive_without_end_date_is_rejected(self):
        e = _emp('NV90211', employment_status='ACTIVE')
        ok, errors = self._patch(e, {'employment_status': 'INACTIVE', 'end_date': None})
        self.assertFalse(ok)
        self.assertEqual([str(x) for x in errors['end_date']], [END_DATE_REQUIRED_MESSAGE])

    def test_status_only_patch_on_employee_without_end_date_is_rejected(self):
        e = _emp('NV90212', employment_status='ACTIVE')
        ok, errors = self._patch(e, {'employment_status': 'INACTIVE'})
        self.assertFalse(ok)
        self.assertIn('end_date', errors)

    def test_clearing_end_date_of_inactive_employee_is_rejected(self):
        e = _emp('NV90213', employment_status='INACTIVE', end_date=dt.date(2026, 9, 1))
        ok, errors = self._patch(e, {'end_date': None})
        self.assertFalse(ok)
        self.assertIn('end_date', errors)

    def test_set_inactive_with_end_date_is_saved(self):
        e = _emp('NV90214', employment_status='ACTIVE')
        s = EmployeeSerializer(e, data={'employment_status': 'INACTIVE', 'end_date': '2026-09-01'}, partial=True)
        self.assertTrue(s.is_valid(), s.errors)
        s.save()
        e.refresh_from_db()
        self.assertEqual((e.employment_status, e.end_date), ('INACTIVE', dt.date(2026, 9, 1)))

    def test_other_status_without_end_date_is_fine(self):
        e = _emp('NV90215', employment_status='ACTIVE')
        ok, errors = self._patch(e, {'employment_status': 'PAUSED', 'end_date': None})
        self.assertTrue(ok, errors)

    def test_editing_other_fields_of_legacy_record_still_allowed(self):
        # Hồ sơ cũ "Đã nghỉ" trống ngày nghỉ việc: sửa SĐT (không đụng trạng thái / ngày nghỉ) vẫn lưu được.
        e = _emp('NV90216', employment_status='INACTIVE')
        ok, errors = self._patch(e, {'phone_number': '0912345678'})
        self.assertTrue(ok, errors)

    def test_create_inactive_without_end_date_is_rejected(self):
        s = EmployeeCreateSerializer(data={
            'employee_id': 'NV90217', 'full_name': 'NV mới', 'gender': 'F',
            'username': 'nv90217', 'password': 'Xx-12345678-pw', 'employment_status': 'INACTIVE',
        })
        self.assertFalse(s.is_valid())
        self.assertIn('end_date', s.errors)


class ActivateDeactivateTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='hcns_admin', password='x')
        self.client.force_authenticate(self.admin)

    def test_deactivate_without_end_date_is_rejected(self):
        e = _emp('NV90221', employment_status='ACTIVE')
        resp = self.client.post(f'/api-hrm/employees/{e.id}/deactivate/')
        self.assertEqual(resp.status_code, 400, resp.content[:300])
        self.assertEqual(resp.json()['message'], DEACTIVATE_NEEDS_END_DATE_MESSAGE)
        e.refresh_from_db()
        self.assertEqual((e.employment_status, e.is_active), ('ACTIVE', True))

    def test_deactivate_and_activate_record_actor(self):
        e = _emp('NV90222', employment_status='ACTIVE', end_date=dt.date(2026, 12, 1))
        resp = self.client.post(f'/api-hrm/employees/{e.id}/deactivate/')
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        e.refresh_from_db()
        self.assertEqual((e.employment_status, e.is_active), ('INACTIVE', False))
        row = EmployeeStatusHistory.objects.filter(employee=e, to_status='INACTIVE').latest('id')
        self.assertEqual(row.changed_by, self.admin)

        resp = self.client.post(f'/api-hrm/employees/{e.id}/activate/')
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        row = EmployeeStatusHistory.objects.filter(employee=e, to_status='ACTIVE').latest('id')
        self.assertEqual(row.changed_by, self.admin)


class ImportRequiresEndDateTests(TestCase):
    def _import(self, rows):
        body = 'Mã nhân viên,Họ và tên,Trạng thái làm việc,Ngày nghỉ việc\n' + '\n'.join(rows) + '\n'
        s = EmployeeImportSerializer(data={'file': SimpleUploadedFile('nv.csv', body.encode('utf-8'))})
        self.assertTrue(s.is_valid(), s.errors)
        return s.save()

    def test_row_set_inactive_without_end_date_fails(self):
        e = _emp('NV90231', employment_status='ACTIVE')
        summary = self._import(['NV90231,NV 1,Đã nghỉ,'])
        self.assertEqual((summary['updated'], summary['failed']), (0, 1))
        self.assertIn(END_DATE_REQUIRED_MESSAGE, summary['errors'][-1]['errors'])
        e.refresh_from_db()
        self.assertEqual(e.employment_status, 'ACTIVE')

    def test_row_set_inactive_with_end_date_ok(self):
        e = _emp('NV90232', employment_status='ACTIVE')
        summary = self._import(['NV90232,NV 2,Đã nghỉ,01/09/2026'])
        self.assertEqual((summary['updated'], summary['failed']), (1, 0), summary['errors'])
        e.refresh_from_db()
        self.assertEqual((e.employment_status, e.end_date), ('INACTIVE', dt.date(2026, 9, 1)))

    def test_row_inactive_uses_existing_end_date(self):
        _emp('NV90233', employment_status='ACTIVE', end_date=dt.date(2026, 10, 1))
        summary = self._import(['NV90233,NV 3,Đã nghỉ,'])
        self.assertEqual((summary['updated'], summary['failed']), (1, 0), summary['errors'])

    def test_new_employee_row_inactive_without_end_date_fails(self):
        summary = self._import(['NV90234,NV 4,Đã nghỉ,'])
        self.assertEqual((summary['created'], summary['failed']), (0, 1))
        self.assertFalse(Employee.objects.filter(employee_id='NV90234').exists())
