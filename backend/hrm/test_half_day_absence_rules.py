"""
Ngày được duyệt nghỉ không phép nửa ngày: bỏ buổi nghỉ khỏi ca của ngày đó.

Ví dụ: nghỉ chiều nhưng vướng việc nên bấm ra 14:30 → trước đây bị tính về sớm so với giờ hết ca chiều
(16:30, phạt) và đơn quên chấm công cho đủ 1 công theo timeline. Đúng: 0.5 công, không phạt. Ngược lại
nghỉ sáng mà đến lúc 11h cũng không bị tính đi muộn so với giờ vào ca sáng.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent
from hrm.main_api import EmployeeState
from hrm.models import ShiftConfig

SPLIT = [
    {"rule_name": "ShiftConfig: Ca 1 sáng", "rule_type": "SHIFT_RULE_MORNING",
     "conditions": {"start_time": "07:30:00", "end_time": "11:30:00", "workday": 0.5}},
    {"rule_name": "ShiftConfig: Ca 1 chiều", "rule_type": "SHIFT_RULE_AFTERNOON",
     "conditions": {"start_time": "12:30:00", "end_time": "16:30:00", "workday": 0.5}},
    {"rule_name": "Default Paid Leave Rule", "rule_type": "LEAVE_RULE_PAID",
     "conditions": {"workday": 1.0}},
]
BLOCK = [
    {"rule_name": "ShiftConfig: Ca hành chính", "rule_type": "SHIFT_RULE_MORNING",
     "conditions": {"start_time": "08:30:00", "end_time": "17:30:00", "workday": 1.0,
                    "break_start": "12:00:00", "break_end": "13:00:00"}},
]
BLOCK_NO_BREAK = [
    {"rule_name": "ShiftConfig: Ca dài", "rule_type": "SHIFT_RULE_AFTERNOON",
     "conditions": {"start_time": "13:00:00", "end_time": "21:00:00", "workday": 1.0}},
]


def _types(rules):
    return [r["rule_type"] for r in rules]


class HalfDayAbsenceRulesTests(SimpleTestCase):
    def test_ca_tach_doi_nghi_chieu_bo_rule_chieu(self):
        out = EmployeeState._apply_half_day_absence(SPLIT, "AFTERNOON")
        self.assertEqual(_types(out), ["SHIFT_RULE_MORNING", "LEAVE_RULE_PAID"])

    def test_ca_tach_doi_nghi_sang_bo_rule_sang(self):
        out = EmployeeState._apply_half_day_absence(SPLIT, "MORNING")
        self.assertEqual(_types(out), ["SHIFT_RULE_AFTERNOON", "LEAVE_RULE_PAID"])

    def test_ca_lien_khoi_nghi_chieu_cat_tai_gio_nghi_trua(self):
        out = EmployeeState._apply_half_day_absence(BLOCK, "AFTERNOON")
        self.assertEqual(out[0]["conditions"]["start_time"], "08:30:00")
        self.assertEqual(out[0]["conditions"]["end_time"], "12:00:00")
        self.assertEqual(out[0]["conditions"]["workday"], 0.5)

    def test_ca_lien_khoi_nghi_sang_bat_dau_sau_gio_nghi_trua(self):
        out = EmployeeState._apply_half_day_absence(BLOCK, "MORNING")
        self.assertEqual(out[0]["conditions"]["start_time"], "13:00:00")
        self.assertEqual(out[0]["conditions"]["end_time"], "17:30:00")
        self.assertEqual(out[0]["conditions"]["workday"], 0.5)

    def test_khong_sua_rule_goc(self):
        EmployeeState._apply_half_day_absence(BLOCK, "AFTERNOON")
        self.assertEqual(BLOCK[0]["conditions"]["end_time"], "17:30:00")
        self.assertEqual(BLOCK[0]["conditions"]["workday"], 1.0)

    def test_ca_lien_khoi_khong_co_gio_nghi_trua_giu_nguyen(self):
        self.assertEqual(EmployeeState._apply_half_day_absence(BLOCK_NO_BREAK, "AFTERNOON"), BLOCK_NO_BREAK)

    def test_khong_ro_buoi_thi_giu_nguyen(self):
        self.assertEqual(EmployeeState._apply_half_day_absence(SPLIT, "UNKNOWN"), SPLIT)


class ActualAbsencePeriodTests(SimpleTestCase):
    """Đơn ghi nhầm buổi ("nghỉ chiều" nhưng vào 12:33, làm hết buổi chiều) → đảo lại theo giờ chấm."""

    def test_don_nghi_chieu_nhung_vao_buoi_chieu_thi_la_nghi_sang(self):
        self.assertEqual(EmployeeState._actual_absence_period(SPLIT, "AFTERNOON", "12:33:00", "17:30:00"), "MORNING")

    def test_don_nghi_sang_nhung_ra_truoc_ca_chieu_thi_la_nghi_chieu(self):
        self.assertEqual(EmployeeState._actual_absence_period(SPLIT, "MORNING", "07:30:00", "11:40:00"), "AFTERNOON")

    def test_nghi_chieu_ve_muon_van_la_nghi_chieu(self):
        self.assertEqual(EmployeeState._actual_absence_period(SPLIT, "AFTERNOON", None, "14:30:00"), "AFTERNOON")

    def test_nghi_sang_den_som_luc_11h_van_la_nghi_sang(self):
        self.assertEqual(EmployeeState._actual_absence_period(SPLIT, "MORNING", "11:00:00", "16:35:00"), "MORNING")

    def test_ca_lien_khoi_dung_gio_nghi_trua(self):
        self.assertEqual(EmployeeState._actual_absence_period(BLOCK, "AFTERNOON", "13:05:00", "17:30:00"), "MORNING")

    def test_khong_co_moc_giua_ngay_thi_giu_nguyen(self):
        self.assertEqual(
            EmployeeState._actual_absence_period(BLOCK_NO_BREAK, "AFTERNOON", "13:05:00", "21:00:00"), "AFTERNOON",
        )


class HalfDayAbsenceReplayTests(TestCase):
    """Tính công thật (replay_month) cho ngày có đơn nghỉ không phép nửa ngày đã duyệt."""

    DAY = dt.date(2026, 10, 13)  # thứ 3

    def setUp(self):
        dept = Department.objects.create(name="Phòng Test KP nửa ngày", code="TEST_KP_NUA")
        for name, code, start, end, kind in (
            ("Ca 1 sáng", "KPN-SANG", dt.time(7, 30), dt.time(11, 30), "MORNING"),
            ("Ca 1 chiều", "KPN-CHIEU", dt.time(12, 30), dt.time(16, 30), "AFTERNOON"),
        ):
            shift = ShiftConfig.objects.create(name=name, code=code, start_time=start, end_time=end,
                                               shift_type=kind, effective_from=dt.date(2026, 1, 1))
            shift.apply_to_departments.add(dept)
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="nv00405", password="x"),
            employee_id="NV00405", full_name="NV KP nửa ngày", department=dept, start_date=dt.date(2026, 1, 1),
        )

    def _absence(self, period, status="APPROVED"):
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=self.DAY, event_type=EmployeeEvent.EventType.UNAUTHORIZED_ABSENCE,
            data={"status": status, "registration_type": "UNAUTHORIZED_ABSENCE", "date": self.DAY.isoformat(),
                  "expected_status": "HALF_DAY", "half_day_period": period},
        )

    def _attendance(self, check_in, check_out):
        EmployeeEvent.objects.create(employee=self.emp, event_date=self.DAY, event_type="attendance",
                                     check_in=check_in, check_out=check_out)

    def _forgot(self, forgot_in, actual_out):
        explanation = EmployeeEvent.objects.create(
            employee=self.emp, event_date=self.DAY, event_type="explanation",
            data={"explanation_type": "INCOMPLETE_ATTENDANCE", "status": "APPROVED", "date": self.DAY.isoformat(),
                  "expected_status": "PRESENT", "forgot_punch_type": "checkin",
                  "forgot_checkin_time": forgot_in, "actual_check_out": actual_out},
        )
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=self.DAY, event_type="explanation_approval", reference_event=explanation,
            data={"approved_for_event_id": explanation.id, "explanation_type": "INCOMPLETE_ATTENDANCE",
                  "date": self.DAY.isoformat(), "expected_status": "PRESENT", "forgot_punch_type": "checkin",
                  "forgot_checkin_time": forgot_in, "actual_check_out": actual_out,
                  "approval_level": "HR", "action": "APPROVE", "approved_at": "2026-10-14T09:00:00+07:00"},
        )

    def _day(self):
        result = EmployeeState.replay_month("NV00405", self.DAY.year, self.DAY.month)
        total = {}
        for entry in result["calendar"]:
            if entry.get("date") == self.DAY.isoformat():
                for part in ("delta", "effects"):
                    for k, v in (entry.get(part) or {}).items():
                        if isinstance(v, (int, float)):
                            total[f"{part}.{k}"] = total.get(f"{part}.{k}", 0) + v
        return total

    def _credit(self, total):
        return total.get("delta.nua_ngay_cong", 0) + total.get("delta.ngay_du_cong", 0)

    def test_nghi_chieu_ra_luc_14h30_khong_bi_ve_som(self):
        self._absence("AFTERNOON")
        self._attendance(dt.time(7, 25), dt.time(14, 30))
        total = self._day()
        self.assertEqual(self._credit(total), 0.5, total)
        self.assertEqual(total.get("delta.tong_phat", 0), 0, total)
        self.assertEqual(total.get("delta.di_muon_ve_som", 0), 0, total)

    def test_nghi_sang_den_luc_11h_khong_bi_di_muon(self):
        self._absence("MORNING")
        self._attendance(dt.time(11, 0), dt.time(16, 35))
        total = self._day()
        self.assertEqual(self._credit(total), 0.5, total)
        self.assertEqual(total.get("delta.tong_phat", 0), 0, total)
        self.assertEqual(total.get("delta.vang_mat", 0), 0, total)

    def test_don_chua_duyet_van_tinh_nhu_cu(self):
        self._absence("AFTERNOON", status="PENDING")
        self._attendance(dt.time(7, 25), dt.time(14, 30))
        total = self._day()
        self.assertGreater(total.get("delta.tong_phat", 0), 0, total)

    def test_quen_cham_cong_vao_ngay_nghi_nua_ngay_toi_da_nua_cong(self):
        # Quên chấm vào (khai 07:30), ra 14:30 → timeline 7h dài hơn ngưỡng cả ngày, nhưng chiều đã nghỉ.
        self._absence("AFTERNOON")
        self._attendance(None, dt.time(14, 30))
        self._forgot("07:30", "14:30")
        total = self._day()
        self.assertEqual(self._credit(total), 0.5, total)
