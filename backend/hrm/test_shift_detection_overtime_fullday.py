# -*- coding: utf-8 -*-
"""
Tự nhận diện ca cả ngày (vd "Ca kinh doanh" 13:00-21:00 của phòng ban):

1. Phần giờ chấm công nằm trong đơn Tăng ca ĐÃ DUYỆT không dùng để nhận diện ca. NV ca cá nhân 08-12 + 13-17
   nghỉ sáng, vào 12:43, tăng ca đã duyệt 17:00-20:15, ra 20:10 → trước đây bị nhận ca 13-21, "Về sớm 50 phút".
2. Ca nhận diện là ca CẢ NGÀY (workday 1) thì thay cả ca sáng lẫn ca chiều mặc định của ngày đó. Trước đây chỉ
   thay ca cùng loại (chiều) → vào sớm 12:10 vẫn bị ca sáng mặc định áp chồng: đi muộn > 120' → "vắng mặt 0,5".
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Department, Employee, EmployeeAssignmentHistory, Position
from hrm.event_models import EmployeeEvent
from hrm.main_api import EmployeeState
from hrm.models import ShiftConfig

T = dt.time


def _shift(name, code, start, end, kind, **extra):
    return ShiftConfig.objects.create(name=name, code=code, start_time=start, end_time=end, shift_type=kind,
                                      effective_from=dt.date(2026, 1, 1), **extra)


class _CaCaNgayBase(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Phòng KD Test", code="KD_TEST")
        self.pos = Position.objects.create(title="NV KD", code="NV_KD_TEST")
        kd = _shift("Ca kinh doanh", "KD-FULL-T", T(13, 0), T(21, 0), "AFTERNOON", counts_as_night_duty=True)
        kd.apply_to_departments.add(self.dept)

    def _employee(self, code, morning, afternoon):
        emp = Employee.objects.create(
            user=User.objects.create_user(username=code.lower(), password="x"), employee_id=code,
            full_name=code, department=self.dept, position=self.pos, start_date=dt.date(2026, 1, 1),
        )
        for name, sc_code, (start, end), kind in (
            ("Ca sáng", f"{code}-S", morning, "MORNING"),
            ("Ca chiều", f"{code}-C", afternoon, "AFTERNOON"),
        ):
            _shift(name, sc_code, start, end, kind).apply_to_employees.add(emp)
        # Gán ca sau khi tạo NV ghi lịch sử "trước hôm nay chưa có ca cá nhân" — bỏ để kỳ 11 dùng ca hiện tại.
        EmployeeAssignmentHistory.objects.filter(employee=emp).delete()
        return emp

    def _day(self, emp, day, check_in, check_out):
        EmployeeEvent.objects.create(employee=emp, event_date=dt.date(2026, 11, day), event_type="attendance",
                                     check_in=check_in, check_out=check_out)

    def _overtime(self, emp, day, start, end, status="APPROVED"):
        hours = (dt.datetime.combine(dt.date.today(), end) - dt.datetime.combine(dt.date.today(), start)).seconds / 3600
        EmployeeEvent.objects.create(
            employee=emp, event_date=dt.date(2026, 11, day), event_type="overtime", check_in=start, check_out=end,
            overtime_hours=hours, data={"status": status, "registration_type": "OVERTIME", "hours": hours},
        )

    def _replay(self, emp, day):
        result = EmployeeState.replay_month(emp.employee_id, 2026, 11)
        agg = {"delta": {}, "effects": {}}
        for entry in result["calendar"]:
            if entry.get("date") != f"2026-11-{day:02d}":
                continue
            for part in ("delta", "effects"):
                for k, v in (entry.get(part) or {}).items():
                    if isinstance(v, (int, float)):
                        agg[part][k] = agg[part].get(k, 0) + v
        return agg

    @staticmethod
    def _credit(d):
        return d["delta"].get("ngay_du_cong", 0) + d["delta"].get("nua_ngay_cong", 0)


class OvertimeWindowDetectionTests(_CaCaNgayBase):
    def _nv_8_17(self, code):
        return self._employee(code, (T(8, 0), T(12, 0)), (T(13, 0), T(17, 0)))

    def test_tang_ca_da_duyet_khong_bi_nhan_ca_kinh_doanh(self):
        emp = self._nv_8_17("NV00418")
        self._day(emp, 4, T(12, 43), T(20, 10))
        self._overtime(emp, 4, T(17, 0), T(20, 15))
        day = self._replay(emp, 4)
        self.assertEqual(day["effects"].get("early_leave_minutes", 0), 0, day)
        self.assertEqual(day["delta"].get("di_muon_ve_som", 0), 0, day)
        self.assertEqual(day["effects"].get("truc_toi", 0), 0, day)
        self.assertEqual(self._credit(day), 0.5, day)          # chỉ làm buổi chiều

    def test_tang_ca_chua_duyet_giu_nhu_cu(self):
        emp = self._nv_8_17("NV00419")
        self._day(emp, 4, T(12, 43), T(20, 10))
        self._overtime(emp, 4, T(17, 0), T(20, 15), status="PENDING")
        day = self._replay(emp, 4)
        self.assertEqual(day["effects"].get("early_leave_minutes"), 50, day)


class FullDayDetectedShiftTests(_CaCaNgayBase):
    def test_vao_som_ca_kinh_doanh_khong_bi_ca_sang_ap_chong(self):
        emp = self._employee("NV00420", (T(8, 30), T(12, 30)), (T(13, 30), T(17, 30)))
        self._day(emp, 4, T(12, 10), T(21, 0))
        day = self._replay(emp, 4)
        self.assertEqual(self._credit(day), 1.0, day)
        self.assertEqual(day["delta"].get("vang_mat", 0), 0, day)
        self.assertEqual(day["effects"].get("late_minutes", 0), 0, day)
        self.assertEqual(day["effects"].get("truc_toi"), 1, day)  # vẫn nhận ca kinh doanh
