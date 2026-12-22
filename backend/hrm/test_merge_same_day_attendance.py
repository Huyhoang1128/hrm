# -*- coding: utf-8 -*-
"""
Ngày chấm lẫn app + máy chấm công: vào qua app, ra qua máy → 2 EmployeeEvent attendance riêng.
replay_month (lịch chấm công, chốt công) xử lý từng bản ghi nên bản nào cũng thiếu 1 đầu → báo
"Quên chấm công". Phải gộp thành 1 ngày: giờ vào sớm nhất, giờ ra muộn nhất.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Employee
from hrm.event_models import EmployeeEvent
from hrm.main_api import EmployeeState, _merge_same_day_attendance

DAY = dt.date(2026, 11, 2)


class MergeSameDayAttendanceTests(TestCase):
    def setUp(self):
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="nv00406", password="x"),
            employee_id="NV00406", full_name="Nhân Viên Gộp", start_date=dt.date(2026, 1, 1),
        )

    def _att(self, day=DAY, **fields):
        return EmployeeEvent.objects.create(employee=self.emp, event_date=day, event_type="attendance", **fields)

    def _day_delta(self, day=DAY):
        result = EmployeeState.replay_month("NV00406", day.year, day.month)
        entries = [e for e in result["calendar"] if e.get("date") == day.isoformat()]
        total = {}
        for entry in entries:
            for k, v in (entry.get("delta") or {}).items():
                total[k] = total.get(k, 0) + v
        return total

    def test_vao_app_ra_may_khong_bi_quen_cham_cong(self):
        self._att(check_in=dt.time(8, 26), checkin_is_valid=True)
        self._att(check_out=dt.time(17, 46), data={"import_source": "device_push", "status": "HALF_DAY"})
        merged_day = self._day_delta()

        EmployeeEvent.objects.all().delete()
        self._att(check_in=dt.time(8, 26), check_out=dt.time(17, 46))
        single_day = self._day_delta()

        self.assertEqual(merged_day.get("quen_cham_cong", 0), 0, merged_day)
        self.assertEqual(merged_day, single_day)

    def test_gop_vao_som_nhat_ra_muon_nhat_giu_event_khac(self):
        app = self._att(check_in=dt.time(8, 26), checkin_is_valid=True)
        device = self._att(check_in=dt.time(8, 31), check_out=dt.time(17, 46), data={"check_in": "08:31"})
        other_day = self._att(day=DAY + dt.timedelta(days=1), check_in=dt.time(8, 0))
        leave = EmployeeEvent.objects.create(employee=self.emp, event_date=DAY, event_type="leave_request", data={})

        merged = _merge_same_day_attendance([app, device, other_day, leave])

        self.assertEqual([e.id for e in merged], [app.id, other_day.id, leave.id])
        self.assertEqual((merged[0].check_in, merged[0].check_out), (dt.time(8, 26), dt.time(17, 46)))
        # bản gộp chỉ trong bộ nhớ, DB giữ nguyên
        app.refresh_from_db()
        self.assertIsNone(app.check_out)
