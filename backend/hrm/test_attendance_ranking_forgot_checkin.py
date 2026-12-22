"""
Xếp hạng đi sớm: ngày quên check-in (chỉ có giờ ra) vẫn là ngày làm việc nhưng không
phải ngày đi sớm — trước đây bị bỏ qua nên tỉ lệ đi sớm vẫn 100%.
"""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Department, Employee
from hrm.attendance_models import AttendanceRanking
from hrm.constant import ExplanationType
from hrm.event_models import EmployeeEvent
from hrm.models import ShiftConfig
from hrm.ranking_views import _compute_ranking_for_month

YEAR, MONTH = 2026, 10


def _t(h, m):
    return datetime.time(h, m)


def _day(d):
    return datetime.date(YEAR, MONTH, d)


class ForgotCheckinRankingTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(code="PB-RANK", name="Phòng kiểm thử xếp hạng")
        ShiftConfig.objects.create(
            name="Ca hành chính", code="RANK-HC", start_time=_t(8, 30), end_time=_t(17, 30),
            effective_from=datetime.date(2026, 1, 1), is_default=True,
        )

    def _emp(self, code):
        user = User.objects.create_user(username=f"rank-{code}", password="x")
        return Employee.objects.create(user=user, employee_id=code, full_name=code, department=self.dept)

    def _att(self, emp, d, check_in=None, check_out=None):
        return EmployeeEvent.objects.create(
            employee=emp, event_date=_day(d), event_type=EmployeeEvent.EventType.ATTENDANCE,
            check_in=check_in, check_out=check_out, data={},
        )

    def _row(self, emp):
        return AttendanceRanking.objects.get(employee=emp, year=YEAR, month=MONTH)

    def test_forgot_checkin_day_counts_as_not_early(self):
        emp = self._emp("NV00301")
        for d in (1, 2, 3):
            self._att(emp, d, _t(7, 30), _t(17, 35))
        self._att(emp, 31, None, _t(17, 39))  # quên check-in

        _compute_ranking_for_month(YEAR, MONTH)
        row = self._row(emp)
        self.assertEqual(row.total_working_days, 4)
        self.assertEqual(row.early_days, 3)
        self.assertEqual(row.on_time_days, 3)
        self.assertEqual(row.total_early_minutes, 180)

    def test_forgot_checkin_with_approved_explanation_stays_on_time(self):
        emp = self._emp("NV00302")
        self._att(emp, 31, None, _t(17, 39))
        EmployeeEvent.objects.create(
            employee=emp, event_date=_day(31), event_type=EmployeeEvent.EventType.EXPLANATION,
            data={"status": "APPROVED", "explanation_type": ExplanationType.INCOMPLETE_ATTENDANCE},
        )

        _compute_ranking_for_month(YEAR, MONTH)
        row = self._row(emp)
        self.assertEqual(row.total_working_days, 1)  # không đếm trùng ở nhánh "giải trình không có event"
        self.assertEqual(row.on_time_days, 1)
        self.assertEqual(row.early_days, 0)

    def test_day_with_checkin_and_separate_checkout_only_event_uses_checkin(self):
        emp = self._emp("NV00303")
        self._att(emp, 5, None, _t(17, 40))
        self._att(emp, 5, _t(8, 0), None)

        _compute_ranking_for_month(YEAR, MONTH)
        row = self._row(emp)
        self.assertEqual(row.total_working_days, 1)
        self.assertEqual(row.early_days, 1)
        self.assertEqual(row.total_early_minutes, 30)

    def test_forgot_checkin_drops_employee_below_full_record(self):
        top_before = self._emp("NV00304")  # sớm hơn nhưng quên check-in 1 ngày
        clean = self._emp("NV00305")
        for d in range(1, 16):
            self._att(top_before, d, _t(7, 0), _t(17, 35))
            self._att(clean, d, _t(8, 20), _t(17, 35))
        self._att(top_before, 31, None, _t(17, 39))

        _compute_ranking_for_month(YEAR, MONTH)
        self.assertEqual(self._row(clean).rank_early, 1)
        self.assertEqual(self._row(top_before).rank_early, 2)
