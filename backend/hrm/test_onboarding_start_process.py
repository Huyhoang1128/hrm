"""OnboardingProcess.start_process(): tạo User + Employee đúng field, chạy atomic."""
from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Employee
from hrm.models import OnboardingProcess


class OnboardingStartProcessTests(TestCase):
    def _onb(self, code='ONB-START-1', **kw):
        data = dict(
            onboarding_code=code, candidate_name='Nguyễn Văn Mới', candidate_email='moi@example.com',
            candidate_phone='0900000099', citizen_id='001200000099', permanent_address='Thường trú A',
            current_address='Tạm trú B', bank_name='NH A', bank_account='123', tax_code='0123456789',
            start_date=date(2026, 7, 1), status='DRAFT',
        )
        data.update(kw)
        return OnboardingProcess.objects.create(**data)

    def test_creates_employee_with_mapped_fields(self):
        onb = self._onb()
        self.assertTrue(onb.start_process())
        onb.refresh_from_db()
        self.assertEqual(onb.status, 'IN_PROGRESS')
        emp = onb.employee
        self.assertIsNotNone(emp)
        self.assertEqual(emp.personal_email, 'moi@example.com')
        self.assertEqual(emp.phone_number, '0900000099')
        self.assertEqual(emp.cccd_number, '001200000099')
        self.assertEqual(emp.permanent_residence, 'Thường trú A')
        self.assertEqual(emp.start_date, date(2026, 7, 1))
        self.assertEqual(emp.user.username, emp.employee_id)
        self.assertTrue(onb.tasks.exists())
        self.assertFalse(onb.tasks.filter(status='PENDING').exists())

    def test_not_draft_returns_false(self):
        onb = self._onb(status='IN_PROGRESS')
        self.assertFalse(onb.start_process())
        self.assertIsNone(onb.employee)

    def test_failure_rolls_back_user_and_keeps_draft(self):
        onb = self._onb()
        users_before = User.objects.count()
        with mock.patch.object(Employee.objects, 'create', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                onb.start_process()
        self.assertEqual(User.objects.count(), users_before)
        self.assertEqual(onb.status, 'DRAFT')
        onb.refresh_from_db()
        self.assertEqual(onb.status, 'DRAFT')
        self.assertIsNone(onb.employee)
        # Bấm "Bắt đầu" lại thì chạy được.
        self.assertTrue(onb.start_process())
        onb.refresh_from_db()
        self.assertIsNotNone(onb.employee)
