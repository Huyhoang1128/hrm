"""Người mới được cài phòng ban / vị trí trong tuần đầu: lần đổi ĐẦU TIÊN áp từ ngày bắt đầu (ngày đầu không
còn tính theo "chưa có phòng ban"); lệnh backfill_onboarding_employee_sync chạy được và chỉ điền chỗ trống."""
import datetime as dt
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from employee.assignment import AssignmentResolver
from employee.models import Department, Employee, EmployeeAssignmentHistory
from hrm.models import OnboardingProcess, WorkFinalization


class NewHireAnchorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cskh = Department.objects.create(name='CSKH thử', code='T_ANCHOR_CSKH')
        cls.kd = Department.objects.create(name='KD thử', code='T_ANCHOR_KD')
        cls.n = 0

    def setUp(self):
        self.today = timezone.localdate()

    def _employee(self, start, department=None):
        type(self).n += 1
        code = f'NV9{self.n:04d}'
        user = User.objects.create_user(username=f'anchor-{code.lower()}', password='x')
        return Employee.objects.create(user=user, employee_id=code, full_name=code, start_date=start,
                                       department=department)

    def _rows(self, e):
        return list(EmployeeAssignmentHistory.objects.filter(employee=e).order_by('changed_from', 'id'))

    def test_first_change_in_first_week_applies_from_start_date(self):
        start = self.today - dt.timedelta(days=2)
        e = self._employee(start)                      # chưa có phòng ban
        e.department = self.cskh
        e.save()                                       # HCNS cài phòng ban hôm nay
        self.assertEqual([(r.changed_from, r.department_id) for r in self._rows(e)], [(start, None)])
        self.assertEqual(AssignmentResolver().department_on(e, start), self.cskh)

    def test_same_day_follow_up_changes_merge_but_later_days_do_not(self):
        start = self.today - dt.timedelta(days=3)
        e = self._employee(start)
        e.department = self.cskh
        e.save()
        e.department = self.kd                         # cùng ngày đổi tiếp → gộp vào dòng neo
        e.save()
        self.assertEqual(len(self._rows(e)), 1)
        self.assertEqual(AssignmentResolver().department_on(e, start), self.kd)

        # Hôm sau đổi nữa → điều chỉnh thường (áp từ hôm đó).
        EmployeeAssignmentHistory.objects.filter(employee=e).update(created_at=timezone.now() - dt.timedelta(days=1))
        e.department = self.cskh
        e.save()
        self.assertEqual([r.changed_from for r in self._rows(e)], [start, self.today])
        self.assertEqual(AssignmentResolver().department_on(e, start), self.kd)

    def test_old_employees_and_late_changes_are_unchanged(self):
        for days_ago in (8, 200):
            with self.subTest(days_ago=days_ago):
                e = self._employee(self.today - dt.timedelta(days=days_ago), department=self.kd)
                e.department = self.cskh
                e.save()
                self.assertEqual([r.changed_from for r in self._rows(e)], [self.today])

    def test_future_start_and_finalized_month_are_unchanged(self):
        future = self._employee(self.today + dt.timedelta(days=3))
        future.department = self.cskh
        future.save()
        self.assertEqual([r.changed_from for r in self._rows(future)], [self.today])

        start = self.today - dt.timedelta(days=2)
        finalized = self._employee(start)
        WorkFinalization.objects.create(employee=finalized, year=start.year, month=start.month,
                                        employee_code=finalized.employee_id, ho_va_ten='x')
        finalized.department = self.cskh
        finalized.save()
        self.assertEqual([r.changed_from for r in self._rows(finalized)], [self.today])

    def test_scheduled_change_date_is_kept(self):
        start = self.today - dt.timedelta(days=2)
        e = self._employee(start)
        e.department = self.cskh
        e._assignment_changed_from = self.today
        e.save()
        self.assertEqual([r.changed_from for r in self._rows(e)], [self.today])


class BackfillOnboardingEmployeeSyncTests(TestCase):
    def test_fills_blanks_only_and_never_assignment_or_start(self):
        dept = Department.objects.create(name='Phòng cũ', code='T_BF_OLD')
        other = Department.objects.create(name='Phòng onboarding', code='T_BF_NEW')
        user = User.objects.create_user(username='bf1', password='x')
        employee = Employee.objects.create(user=user, employee_id='NV90401', full_name='BF', department=dept,
                                           start_date=dt.date(2026, 5, 4), bank_account='111', gender='')
        OnboardingProcess.objects.create(
            onboarding_code='ONB-BF-1', candidate_name='BF', candidate_email='bf@example.com',
            start_date=dt.date(2026, 5, 1), employee=employee, department=other,
            bank_account='999', bank_name='NH B', citizen_id='012345678901', gender='FEMALE',
        )
        call_command('backfill_onboarding_employee_sync', dry_run=True, stdout=StringIO())
        employee.refresh_from_db()
        self.assertFalse(employee.bank_name)  # dry-run không ghi
        call_command('backfill_onboarding_employee_sync', stdout=StringIO())
        employee.refresh_from_db()
        self.assertEqual((employee.bank_name, employee.cccd_number, employee.gender), ('NH B', '012345678901', 'F'))
        self.assertEqual(employee.bank_account, '111')            # không ghi đè
        self.assertEqual(employee.department, dept)                # không đụng phòng ban
        self.assertEqual(employee.start_date, dt.date(2026, 5, 4))  # không đụng ngày bắt đầu
        self.assertFalse(EmployeeAssignmentHistory.objects.filter(employee=employee).exists())
