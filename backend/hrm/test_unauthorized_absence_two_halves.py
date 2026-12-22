"""
Nghỉ không phép nửa ngày: đã có đơn buổi sáng (chờ duyệt/đã duyệt) thì vẫn tạo được
đơn cho NỬA NGÀY CÒN LẠI; chỉ chặn đơn đụng buổi. Sáng + chiều đếm là 1 ngày nghỉ
không phép và ngày hiện nhãn "Nghỉ không phép" (cả ngày).
"""
import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase

from employee.models import Employee
from hrm.attendance_views import AttendanceCalendarView
from hrm.event_models import EmployeeEvent
from hrm.registration_serializers import RegistrationRequestCreateSerializer

DAY = dt.date(2030, 3, 4)  # tương lai: không vướng hạn tạo đơn


def _kp(employee, period=None, status="APPROVED", save=True):
    data = {
        "registration_type": "UNAUTHORIZED_ABSENCE", "status": status,
        "expected_status": "HALF_DAY" if period else "ABSENT", "half_day_period": period or "",
    }
    ev = EmployeeEvent(
        employee=employee, event_date=DAY,
        event_type=EmployeeEvent.EventType.UNAUTHORIZED_ABSENCE, data=data,
    )
    if save:
        ev.save()
    return ev


class UnauthorizedAbsenceTwoHalvesTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(username="kp-2-buoi", password="x")
        self.emp = Employee.objects.create(user=user, employee_id="NV00491", full_name="NV Nghỉ Hai Buổi")

    def _validate(self, period=None):
        s = RegistrationRequestCreateSerializer(data={
            "employee_id": self.emp.id, "attendance_date": DAY.isoformat(),
            "registration_type": "UNAUTHORIZED_ABSENCE", "reason": "Có việc đột xuất",
            "expected_status": "HALF_DAY" if period else "ABSENT", "half_day_period": period or "",
        })
        return s.is_valid(), s.errors

    def test_con_nua_ngay_thi_tao_duoc_dung_buoi_thi_chan(self):
        _kp(self.emp, "MORNING")
        self.assertEqual(self._validate("AFTERNOON"), (True, {}))
        ok, errors = self._validate("MORNING")
        self.assertFalse(ok)
        self.assertIn("ca sáng", str(errors["attendance_date"]))
        self.assertIn("nửa ngày còn lại", str(errors["attendance_date"]))
        self.assertFalse(self._validate()[0])  # cả ngày đụng buổi sáng

    def test_don_ca_ngay_chan_moi_buoi_don_da_huy_bo_qua(self):
        _kp(self.emp, status="PENDING")
        self.assertFalse(self._validate("AFTERNOON")[0])
        EmployeeEvent.objects.filter(employee=self.emp).update(data={
            "registration_type": "UNAUTHORIZED_ABSENCE", "status": "CANCELLED", "expected_status": "ABSENT",
        })
        self.assertTrue(self._validate("AFTERNOON")[0])

    def test_don_bi_tu_choi_khong_chiem_buoi(self):
        _kp(self.emp, "MORNING", status="REJECTED")
        self.assertTrue(self._validate("MORNING")[0])

    def test_sang_cong_chieu_tinh_1_ngay(self):
        morning, afternoon = _kp(self.emp, "MORNING", save=False), _kp(self.emp, "AFTERNOON", save=False)
        days = AttendanceCalendarView._unauthorized_absence_days
        self.assertEqual(days("UNAUTHORIZED_ABSENCE", [morning]), 0.5)
        self.assertEqual(days("UNAUTHORIZED_ABSENCE", [morning, afternoon]), 1.0)
        # Chiều còn chờ duyệt: bảng chốt công (chỉ đơn đã duyệt) vẫn 0.5, lịch (gồm chờ duyệt) 1.0.
        afternoon.data["status"] = "PENDING"
        self.assertEqual(days("UNAUTHORIZED_ABSENCE", [morning, afternoon]), 0.5)
        self.assertEqual(days("UNAUTHORIZED_ABSENCE", [morning, afternoon], include_pending=True), 1.0)

    def test_so_ngay_cua_ngay_nghi_khong_phep(self):
        morning, afternoon = _kp(self.emp, "MORNING", save=False), _kp(self.emp, "AFTERNOON", save=False)
        amount = AttendanceCalendarView._unauthorized_absence_amount
        self.assertEqual(amount([morning]), 0.5)
        self.assertEqual(amount([morning, afternoon]), 1.0)
        self.assertEqual(amount([_kp(self.emp, save=False)]), 1.0)
