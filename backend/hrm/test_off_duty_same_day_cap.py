"""
Đơn Ra trực (OFF_DUTY) được duyệt cộng 1 công cho ngày đó. Nhiều đơn Ra trực cùng ngày (vd nhập trùng)
trước đây mỗi đơn cộng thêm 1 công → 1 ngày thành 2 công. Nay tối đa 1 công/ngày.
"""
from django.test import TestCase

from hrm.event import Event
from hrm.main_api import EmployeeState

OT_RULE = {"rule_name": "Default Overtime Rule", "rule_type": "OVERTIME_RULE", "conditions": {}, "priority": 0}


def _off_duty(day):
    return Event("off_duty", {"date": day, "status": "APPROVED", "registration_type": "OFF_DUTY"})


class OffDutySameDayCapTests(TestCase):
    def _state(self):
        state = EmployeeState("NV00403")
        state.rules = [dict(OT_RULE)]
        return state

    def test_hai_don_ra_truc_cung_ngay_chi_1_cong(self):
        state = self._state()
        state.apply_rules(_off_duty("2026-11-13"))
        state.apply_rules(_off_duty("2026-11-13"))
        self.assertEqual(state.tong_ngay_cong, 1.0)

    def test_don_ra_truc_ngay_khac_van_cong_rieng(self):
        state = self._state()
        state.apply_rules(_off_duty("2026-11-13"))
        state.apply_rules(_off_duty("2026-11-14"))
        self.assertEqual(state.tong_ngay_cong, 2.0)

    def test_don_chua_duyet_khong_chiem_cho(self):
        state = self._state()
        state.apply_rules(Event("off_duty", {"date": "2026-11-13", "status": "PENDING", "registration_type": "OFF_DUTY"}))
        state.apply_rules(_off_duty("2026-11-13"))
        self.assertEqual(state.tong_ngay_cong, 1.0)
