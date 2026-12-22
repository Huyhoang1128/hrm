"""
Đơn đăng ký Ca 2 theo ngày: payload phải cho biết HCNS đã mở khoá CA2 chưa
(`da_mo_khoa`) và quản lý còn bấm duyệt được không (`co_the_duyet`) — khớp đúng
chốt chặn của approve-ca2 (quá hạn nhưng đã mở khoá vẫn duyệt được). Trước đây FE
tự suy từ `is_past_deadline` nên ẩn hẳn nút duyệt dù đã mở khoá.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from employee.models import Employee
from hrm.deadline_exception_models import DeadlineExceptionGrant
from hrm.shift_registration_models import ShiftRegistration, ShiftRegistrationDay
from hrm.shift_registration_views import _ca2_day_brief, ca2_mo_khoa_set


class Ca2DayBriefUnlockTests(TestCase):
    def setUp(self):
        self.hr = Employee.objects.create(
            user=User.objects.create_user(username="ca2-hr"), employee_id="NV00451", full_name="HCNS", is_hr=True,
        )
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="ca2-nv"), employee_id="NV00452", full_name="NV",
        )
        today = timezone.localdate()
        monday = today - timedelta(days=today.weekday())
        self.reg = ShiftRegistration.objects.create(employee=self.emp, week_start_date=monday)

    def _day(self, d, status=ShiftRegistrationDay.Status.PENDING):
        return ShiftRegistrationDay.objects.create(registration=self.reg, date=d, ca_choice=2, status=status)

    def test_chua_qua_han_thi_duyet_duoc(self):
        brief = _ca2_day_brief(self._day(timezone.localdate() + timedelta(days=2)))
        self.assertFalse(brief["is_past_deadline"])
        self.assertFalse(brief["da_mo_khoa"])
        self.assertTrue(brief["co_the_duyet"])

    def test_qua_han_chua_mo_khoa_thi_khong_duyet_duoc(self):
        brief = _ca2_day_brief(self._day(timezone.localdate() - timedelta(days=1)))
        self.assertTrue(brief["is_past_deadline"])
        self.assertFalse(brief["co_the_duyet"])

    def test_qua_han_da_mo_khoa_van_duyet_duoc(self):
        day = self._day(timezone.localdate() - timedelta(days=1))
        DeadlineExceptionGrant.objects.create(
            employee=self.emp, event_date=day.date, request_type="CA2", granted_by=self.hr,
        )
        brief = _ca2_day_brief(day)
        self.assertTrue(brief["is_past_deadline"])
        self.assertTrue(brief["da_mo_khoa"])
        self.assertTrue(brief["co_the_duyet"])
        # Nạp mở khoá theo lô cho cả danh sách cho cùng kết quả.
        batch = _ca2_day_brief(day, mo_khoa=ca2_mo_khoa_set([day]))
        self.assertTrue(batch["da_mo_khoa"])
        self.assertTrue(batch["co_the_duyet"])

    def test_mo_khoa_da_thu_hoi_khong_tinh(self):
        day = self._day(timezone.localdate() - timedelta(days=1))
        DeadlineExceptionGrant.objects.create(
            employee=self.emp, event_date=day.date, request_type="CA2", granted_by=self.hr,
            revoked_at=timezone.now(),
        )
        self.assertFalse(_ca2_day_brief(day)["da_mo_khoa"])
        self.assertEqual(ca2_mo_khoa_set([day]), set())

    def test_da_duyet_roi_thi_khong_con_nut_duyet(self):
        brief = _ca2_day_brief(self._day(timezone.localdate() + timedelta(days=2),
                                         status=ShiftRegistrationDay.Status.APPROVED))
        self.assertFalse(brief["co_the_duyet"])
