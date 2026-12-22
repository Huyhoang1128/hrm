"""Báo cáo vi phạm — phát hiện ngày "Nghỉ không tạo đơn" từ dữ liệu chấm công thật.

- Chính ngày nghỉ việc (end_date = ngày đầu tiên không còn đi làm) không phải ngày vắng.
- Ngày nghỉ hẳn không có dòng chấm công nào (máy chấm công chỉ tạo dòng khi có quẹt)
  vẫn được phát hiện.
- Dấu vết duyệt / từ chối không che ngày vắng.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent
from hrm.violation_report_views import LeaveViolationReportView

# Thứ 2 -> thứ 6, đều đã qua.
MON = dt.date(2026, 11, 16)
WEEK = [MON + dt.timedelta(days=i) for i in range(5)]


class AbsentDaysDetectionTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Phòng kiểm thử vắng", code="KT_VANG")
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="kt-vang", password="x"),
            employee_id="NV00201", full_name="NV kiểm thử vắng", department=self.dept,
        )

    def _punch(self, day, emp=None):
        EmployeeEvent.objects.create(
            employee=emp or self.emp, event_date=day, event_type="attendance",
            check_in=dt.time(8, 0), check_out=dt.time(17, 30), data={},
        )

    def _empty_row(self, day, emp=None):
        EmployeeEvent.objects.create(
            employee=emp or self.emp, event_date=day, event_type="attendance", data={},
        )

    def _absent_days(self):
        rows = LeaveViolationReportView()._from_absent_days(WEEK[0], WEEK[-1], None)
        return sorted(
            (r["event_date"], r["violation_code"]) for r in rows if r["employee_id"] == self.emp.id
        )

    def test_ngay_khong_co_dong_cham_cong_van_la_nghi_khong_don(self):
        for d in WEEK:
            if d != WEEK[2]:
                self._punch(d)
        self.assertEqual(self._absent_days(), [(WEEK[2].isoformat(), "NO_REQUEST")])

    def test_chinh_ngay_nghi_viec_khong_tinh(self):
        Employee.objects.filter(pk=self.emp.pk).update(end_date=WEEK[3])
        self._punch(WEEK[0])
        self._punch(WEEK[1])
        self._empty_row(WEEK[2])
        self._empty_row(WEEK[3])
        self.assertEqual(self._absent_days(), [(WEEK[2].isoformat(), "NO_REQUEST")])

    def test_dau_vet_tu_choi_don_khong_che_ngay_vang(self):
        for d in WEEK:
            if d != WEEK[2]:
                self._punch(d)
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=WEEK[2], event_type="unauthorized_absence",
            data={"status": "REJECTED", "request_code": "NKP-KT-1"},
        )
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=WEEK[2], event_type="request_approval",
            data={"action": "reject"},
        )
        self.assertEqual(self._absent_days(), [(WEEK[2].isoformat(), "NO_REQUEST")])

    def test_don_hop_le_van_che_ngay_vang(self):
        for d in WEEK:
            if d != WEEK[2]:
                self._punch(d)
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=WEEK[2], event_type="unauthorized_absence",
            data={"status": "APPROVED", "request_code": "NKP-KT-2"},
        )
        self.assertEqual(self._absent_days(), [])
