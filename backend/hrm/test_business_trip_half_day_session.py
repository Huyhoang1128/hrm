"""
Đơn công tác nửa ngày (BUSINESS_TRIP, HALF_DAY) cho buổi KHÁC buổi bị đi muộn phải được cộng công.

Ví dụ: vào 08:31 (muộn 1 phút buổi sáng), ra 12:02, đơn công tác CA CHIỀU đã duyệt → trước đây chỉ 0.5
công: engine không cộng 0.5 của đơn nửa ngày khi ngày có lỗi đi muộn/về sớm (quy tắc cho đơn công tác
dùng để giải trình CHÍNH buổi bị muộn — test_business_trip_half_day_credit), không xét đơn buổi nào.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent
from hrm.main_api import EmployeeState
from hrm.models import ShiftConfig

DAY = dt.date(2026, 10, 22)  # thứ 5


class BusinessTripHalfDaySessionTests(TestCase):
    def setUp(self):
        dept = Department.objects.create(name="Phòng Test Công tác", code="TEST_CT_BUOI")
        for name, code, start, end, kind in (
            ("Ca sáng", "CT-BUOI-SANG", dt.time(8, 30), dt.time(12, 0), "MORNING"),
            ("Ca chiều", "CT-BUOI-CHIEU", dt.time(13, 30), dt.time(17, 30), "AFTERNOON"),
        ):
            shift = ShiftConfig.objects.create(
                name=name, code=code, start_time=start, end_time=end, shift_type=kind,
                effective_from=dt.date(2026, 1, 1),
            )
            shift.apply_to_departments.add(dept)
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="nv00404", password="x"),
            employee_id="NV00404", full_name="NV Công tác", department=dept, start_date=dt.date(2026, 1, 1),
        )

    def _day(self, check_in, check_out, period):
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=DAY, event_type="attendance", check_in=check_in, check_out=check_out,
        )
        data = {
            "explanation_type": "BUSINESS_TRIP", "status": "APPROVED", "date": DAY.isoformat(),
            "expected_status": "HALF_DAY", "half_day_period": period,
        }
        explanation = EmployeeEvent.objects.create(
            employee=self.emp, event_date=DAY, event_type="explanation", data=data,
        )
        # Như taodon_views._create_approval_event: KHÔNG chép half_day_period sang bản duyệt
        EmployeeEvent.objects.create(
            employee=self.emp, event_date=DAY, event_type="explanation_approval", reference_event=explanation,
            data={
                "approved_for_event_id": explanation.id, "explanation_type": "BUSINESS_TRIP",
                "date": DAY.isoformat(), "expected_status": "HALF_DAY",
                "approval_level": "HR", "action": "APPROVE", "approved_at": "2026-10-23T09:00:00+07:00",
            },
        )
        result = EmployeeState.replay_month("NV00404", DAY.year, DAY.month)
        total = {}
        for entry in result["calendar"]:
            if entry.get("date") == DAY.isoformat():
                for k, v in (entry.get("delta") or {}).items():
                    total[k] = total.get(k, 0) + v
        return total

    def test_cong_tac_chieu_sau_buoi_sang_di_muon_du_1_cong(self):
        total = self._day(dt.time(8, 31), dt.time(12, 2), "AFTERNOON")
        self.assertEqual(total.get("nua_ngay_cong", 0) + total.get("ngay_du_cong", 0), 1.0, total)

    def test_cong_tac_sang_giai_trinh_chinh_buoi_muon_van_nua_cong(self):
        # Đơn công tác buổi sáng giải trình chính buổi sáng bị muộn → không cộng thêm
        total = self._day(dt.time(8, 31), dt.time(12, 2), "MORNING")
        self.assertEqual(total.get("nua_ngay_cong", 0) + total.get("ngay_du_cong", 0), 0.5, total)
