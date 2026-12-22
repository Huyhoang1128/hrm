"""Lịch chấm công (calendar-view) trả `submitted_at` cho từng đơn trong ngày.

Đơn HCNS dựng lại / nhập theo đợt / tạo hộ có created_at (lúc ghi CSDL) muộn hơn lúc
nhân sự nộp đơn, nên timeline lấy created_at hiện "duyệt trước khi tạo". FE ưu tiên
`submitted_at`, lùi về created_at khi không có.
"""
import datetime as dt

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent

URL = "/api-hrm/attendance/calendar-view/"
DAY = dt.date(2026, 11, 10)


class CalendarRegistrationSubmittedAtTests(APITestCase):
    def setUp(self):
        dept = Department.objects.create(name="Phòng lịch", code="KT_LICH")
        self.user = User.objects.create_user(username="lich-nv", password="x")
        self.emp = Employee.objects.create(
            user=self.user, employee_id="NV00471", full_name="NV lịch", department=dept,
            start_date=dt.date(2025, 1, 1),
        )
        self.client.force_authenticate(self.user)

    def _registrations(self):
        res = self.client.get(URL, {"year": DAY.year, "month": DAY.month})
        self.assertEqual(res.status_code, 200, res.content[:300])
        day = next(d for d in res.data["data"]["calendar"] if d["date"] == DAY.isoformat())
        return {r["id"]: r for r in day["registrations"]}

    def test_tra_submitted_at_cua_don(self):
        submitted = "2026-11-09T16:05:00+07:00"
        with_ts = EmployeeEvent.objects.create(
            employee=self.emp, event_date=DAY, event_type=EmployeeEvent.EventType.OVERTIME,
            data={"registration_type": "OVERTIME", "status": "PENDING", "submitted_at": submitted},
        )
        without_ts = EmployeeEvent.objects.create(
            employee=self.emp, event_date=DAY, event_type=EmployeeEvent.EventType.ONLINE_WORK,
            data={"status": "PENDING"},
        )
        regs = self._registrations()
        self.assertEqual(regs[with_ts.id]["submitted_at"], submitted)
        self.assertIsNone(regs[without_ts.id]["submitted_at"])
        self.assertIsNotNone(regs[without_ts.id]["created_at"])
