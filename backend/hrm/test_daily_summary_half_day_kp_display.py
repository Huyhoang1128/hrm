# -*- coding: utf-8 -*-
"""
Bảng công chi tiết (Chốt công → "Bảng công chi tiết" / Xuất Excel) — ngày có đơn Nghỉ không phép:
  - đi làm ca sáng, nghỉ không phép ca chiều (hoặc ngược lại) → hiện 0.5 công;
  - nghỉ không phép cả ngày → hiện "KP".
Trước đây ngày đi làm 0.5 công vẫn ra day_type "KP" nên ô hiện "KP" (che mất số 0.5).
Chỉ đổi ký hiệu hiển thị: số ngày Nghỉ không phép (kp_amount, cột Nghỉ không phép) giữ nguyên.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent
from hrm.finalization_views import _build_finalization_record, _daily_summary_for_display, _serialize_record
from hrm.models import ShiftConfig, WorkFinalization

T = dt.time


class DisplayRuleTests(SimpleTestCase):
    def test_kp_co_cong_hien_so_cong_kp_khong_cong_giu_kp(self):
        items = [
            {"day": 1, "day_type": "KP", "work_credit": 0.5, "kp_amount": 0.5},   # sáng làm, chiều KP
            {"day": 2, "day_type": "KP", "work_credit": 0, "kp_amount": 1.0},     # KP cả ngày
            {"day": 3, "day_type": "KP", "work_credit": 0, "kp_amount": 0.5},     # KP nửa ngày, buổi kia không làm
            {"day": 4, "day_type": "P", "work_credit": 0.5, "kp_amount": 0.5},    # phép + KP nửa ngày: giữ P
            {"day": 5, "day_type": "", "work_credit": 1.0, "kp_amount": 0.0},
        ]
        out = _daily_summary_for_display(items)
        self.assertEqual([d["day_type"] for d in out], ["", "KP", "KP", "P", ""])
        self.assertEqual([d["work_credit"] for d in out], [0.5, 0, 0, 0.5, 1.0])
        self.assertEqual([d["kp_amount"] for d in out], [0.5, 1.0, 0.5, 0.5, 0.0])
        self.assertEqual(items[0]["day_type"], "KP")  # không sửa dữ liệu bản chốt đã lưu

    def test_ban_chot_khong_co_daily_summary(self):
        self.assertEqual(_daily_summary_for_display(None), [])
        self.assertEqual(_daily_summary_for_display([]), [])


class HalfDayKpFinalizationTests(TestCase):
    """Chốt công thật (engine replay) rồi trả về như màn Chốt công / Bảng công chi tiết."""

    def setUp(self):
        dept = Department.objects.create(name="CS Test KP", code="CS_TEST_KP")
        for name, code, start, end, kind in (
            ("Ca sáng", "KP-SANG", T(8, 30), T(12, 0), "MORNING"),
            ("Ca chiều", "KP-CHIEU", T(13, 30), T(17, 30), "AFTERNOON"),
        ):
            shift = ShiftConfig.objects.create(name=name, code=code, start_time=start, end_time=end,
                                               shift_type=kind, effective_from=dt.date(2026, 1, 1))
            shift.apply_to_departments.add(dept)
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="nv00417", password="x"),
            employee_id="NV00417", full_name="NV KP Nửa Ngày", department=dept, start_date=dt.date(2026, 1, 1),
        )
        # 03/11: đi làm ca sáng, đơn KP ca chiều đã duyệt
        self._att(3, T(8, 25), T(12, 2))
        self._kp(3, "HALF_DAY", "AFTERNOON")
        # 04/11: đơn KP ca sáng, đi làm ca chiều
        self._att(4, T(13, 25), T(17, 35))
        self._kp(4, "HALF_DAY", "MORNING")
        # 05/11: nghỉ không phép cả ngày
        self._kp(5, "ABSENT", None)

    def _att(self, day, check_in, check_out):
        EmployeeEvent.objects.create(employee=self.emp, event_date=dt.date(2026, 11, day), event_type="attendance",
                                     check_in=check_in, check_out=check_out)

    def _kp(self, day, expected_status, period):
        data = {"status": "APPROVED", "date": f"2026-11-{day:02d}", "expected_status": expected_status}
        if period:
            data["half_day_period"] = period
        EmployeeEvent.objects.create(employee=self.emp, event_date=dt.date(2026, 11, day),
                                     event_type=EmployeeEvent.EventType.UNAUTHORIZED_ABSENCE, data=data)

    def test_bang_cong_chi_tiet(self):
        fields = _build_finalization_record(self.emp, 2026, 11)
        stored = {d["day"]: d for d in fields["raw_state"]["daily_summary"]}
        # bản chốt lưu: cả 3 ngày đều day_type "KP" (trước đây trả thẳng ra → ô 0.5 công hiện "KP")
        self.assertEqual([stored[d]["day_type"] for d in (3, 4, 5)], ["KP", "KP", "KP"])
        self.assertEqual((stored[3]["work_credit"], stored[3]["kp_amount"]), (0.5, 0.5))
        self.assertEqual((stored[4]["work_credit"], stored[4]["kp_amount"]), (0.5, 0.5))
        self.assertEqual((stored[5]["work_credit"], stored[5]["kp_amount"]), (0, 1.0))
        self.assertEqual(fields["nghi_khong_phep_thang"], 2.0)

        rec = WorkFinalization.objects.create(employee=self.emp, year=2026, month=11, **fields)
        row = _serialize_record(rec)
        served = {d["day"]: d for d in row["daily_summary"]}
        self.assertEqual((served[3]["day_type"], served[3]["work_credit"]), ("", 0.5))
        self.assertEqual((served[4]["day_type"], served[4]["work_credit"]), ("", 0.5))
        self.assertEqual((served[5]["day_type"], served[5]["work_credit"]), ("KP", 0))
        self.assertEqual(float(row["nghi_khong_phep"]), 2.0)  # cột Nghỉ không phép giữ nguyên
