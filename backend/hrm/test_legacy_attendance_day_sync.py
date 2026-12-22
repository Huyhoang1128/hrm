# -*- coding: utf-8 -*-
"""
Bảng Attendance cũ (màn "Chi tiết chấm công ngày", 1 dòng/ngày) phải chứa giờ gộp mọi bản ghi chấm công
của ngày. Trước đây luồng app ghi đè dòng bằng riêng giờ app (mất giờ ra của máy), và nếu máy đã tạo dòng
trước thì app tạo dòng thứ 2 → trùng unique (nhân viên, ngày, ca) → IntegrityError.
"""
import datetime as dt
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from employee.models import Employee
from hrm.event_models import EmployeeEvent
from hrm.mobile_checkin_views import _sync_attendance_record
from hrm.models import Attendance

PUSH_URL = "/api/v1/hrm/attendance-device/push/"
DAY = dt.date(2026, 11, 2)


@patch("hrm.shift_config_utils.get_registered_shift_configs_for_date", return_value=None)
@patch("hrm.shift_config_utils.load_shift_configs_for_employee", return_value=[])
@patch("hrm.shift_config_utils.get_all_candidate_shifts_for_employee", return_value=[])
@patch("hrm.overtime_reconciliation.reconcile_onsite_overtime", return_value=[])
class LegacyAttendanceDaySyncTests(TestCase):
    def setUp(self):
        hr_user = User.objects.create_user(username="hcns", password="x", is_staff=True)
        Employee.objects.create(user=hr_user, employee_id="NV00001", full_name="HCNS", is_hr=True)
        self.nv = Employee.objects.create(
            user=User.objects.create_user(username="nv00407", password="x"),
            employee_id="NV00407", full_name="Nhân Viên App",
        )
        self.client = APIClient()
        self.client.force_authenticate(hr_user)

    def _push(self, when):
        rec = {"device_user_id": "NV00407", "punch_time": when, "punch": 0, "device_name": "MCC00002"}
        res = self.client.post(PUSH_URL, {"records": [rec]}, format="json")
        self.assertEqual(res.status_code, 200, res.data)

    def _app(self, check_in, check_out=None):
        """Bản ghi chấm công qua app + đồng bộ Attendance như mobile_checkin_views."""
        event, _ = EmployeeEvent.objects.update_or_create(
            employee=self.nv, event_date=DAY, event_type="attendance", checkin_is_valid=True,
            defaults={"check_in": check_in, "check_out": check_out},
        )
        _sync_attendance_record(self.nv, DAY, event.check_in, event.check_out)

    def _row(self):
        rows = list(Attendance.objects.filter(employee=self.nv, attendance_date=DAY))
        self.assertEqual(len(rows), 1)
        return rows[0].check_in, rows[0].check_out

    def test_vao_app_roi_ra_may(self, *_):
        self._app(dt.time(8, 26))
        self._push("2026-11-02T17:46:10")
        self.assertEqual(self._row(), (dt.time(8, 26), dt.time(17, 46, 10)))
        # App đồng bộ lại (vd bấm check-in lần nữa) không được xoá giờ ra của máy
        self._app(dt.time(8, 26))
        self.assertEqual(self._row(), (dt.time(8, 26), dt.time(17, 46, 10)))

    def test_may_truoc_app_sau_khong_trung_dong(self, *_):
        self._push("2026-11-02T07:55:00")
        self._app(dt.time(12, 5), dt.time(17, 40))
        self.assertEqual(self._row(), (dt.time(7, 55), dt.time(17, 40)))

    def test_lenh_resync_chi_ghi_khi_apply(self, *_):
        EmployeeEvent.objects.create(
            employee=self.nv, event_date=DAY, event_type="attendance", checkin_is_valid=True, check_in=dt.time(8, 26),
        )
        EmployeeEvent.objects.create(
            employee=self.nv, event_date=DAY, event_type="attendance", check_out=dt.time(17, 46),
        )
        Attendance.objects.create(
            attendance_code="ATT-MOB-NV00407-2026-11-02", employee=self.nv, attendance_date=DAY,
            check_in=dt.time(8, 26), status="PRESENT",
        )

        out = StringIO()
        call_command("resync_legacy_attendance", "2026-11-01", "2026-11-03", stdout=out)
        self.assertIn("NV00407 2026-11-02: Attendance 08:26:00–— -> 08:26:00–17:46:00", out.getvalue())
        self.assertEqual(self._row(), (dt.time(8, 26), None))

        call_command("resync_legacy_attendance", "2026-11-01", "2026-11-03", "--apply", stdout=StringIO())
        self.assertEqual(self._row(), (dt.time(8, 26), dt.time(17, 46)))
        out = StringIO()
        call_command("resync_legacy_attendance", "2026-11-01", "2026-11-03", stdout=out)
        self.assertIn(": 0 ngày", out.getvalue())
