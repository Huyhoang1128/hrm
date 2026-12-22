# -*- coding: utf-8 -*-
"""
Bảng phạt đi muộn / về sớm khi tính công (main_api._calc_penalty) phải lấy phiên bản quy định hiệu lực
NGÀY VI PHẠM. Trước đây lấy bản hiệu lực HÔM NAY → tính lại tháng cũ sau khi HCNS tạo bảng phạt mới bị
áp mức mới.
"""
import datetime as dt

from django.test import TestCase

from hrm.attendance_engine import PolicyLoader
from hrm.attendance_models import AttendancePolicyVersion, PenaltyTierConfig
from hrm.main_api import EmployeeState, Event


def _version(code, start, end, fines, active=False):
    v = AttendancePolicyVersion.objects.create(
        version_code=code, name=code, effective_from=start, effective_to=end, is_active=active)
    tiers = [(10, fines[0]), (30, fines[1]), (60, fines[2]), (120, fines[3])]
    for order, (max_min, fine) in enumerate(tiers):
        PenaltyTierConfig.objects.create(version=v, order=order, max_minutes=max_min,
                                         fine_amount_regular=fine, fine_amount_manager=fine,
                                         deduct_work_credit=0)
    PenaltyTierConfig.objects.create(version=v, order=9, max_minutes=None, fine_amount_regular=0,
                                     fine_amount_manager=0, deduct_work_credit=0.5)
    return v


class PenaltyPolicyByViolationDateTests(TestCase):
    def setUp(self):
        PolicyLoader.clear_cache()
        # Bảng cũ tới 31/12/2026; bảng mới từ 01/01/2027 (đang áp dụng) — số khác nhau để phân biệt.
        _version('cu', dt.date(2024, 8, 1), dt.date(2026, 12, 31), (50_000, 100_000, 120_000, 200_000))
        _version('moi', dt.date(2027, 1, 1), None, (70_000, 140_000, 170_000, 270_000), active=True)

    def tearDown(self):
        PolicyLoader.clear_cache()

    def _fine(self, day, minutes):
        state = EmployeeState('NV00401')
        state._penalty_date = dt.date.fromisoformat(day)
        return state._calc_penalty(minutes)

    def test_phat_theo_bang_hieu_luc_ngay_vi_pham(self):
        self.assertEqual(self._fine('2026-12-20', 45), 120_000)
        self.assertEqual(self._fine('2026-12-31', 5), 50_000)
        self.assertEqual(self._fine('2027-01-02', 45), 170_000)

    def test_apply_rules_ghi_ngay_vi_pham_tu_event(self):
        state = EmployeeState('NV00401')
        state.rules = [{'rule_name': 'khác', 'rule_type': 'LIVESTREAM_RULE', 'conditions': {}}]
        state.apply_rules(Event('livestream', {'date': '2026-12-20', 'status': 'PENDING'}))
        self.assertEqual(state._penalty_date, dt.date(2026, 12, 20))
        state.apply_rules(Event('livestream', {'date': 'không-phải-ngày'}))
        self.assertIsNone(state._penalty_date)

    def test_cham_cong_di_muon_dung_bang_cua_ngay_do(self):
        state = EmployeeState('NV00401')
        state.rules = [{
            'rule_name': 'Ca sáng', 'rule_type': 'SHIFT_RULE_MORNING',
            'conditions': {'start_time': '08:00:00', 'end_time': '12:00:00', 'workday': 0.5},
        }]
        # Muộn 45 phút ngày 20/12/2026 → bảng cũ 120.000đ (bảng mới đang áp dụng là 170.000đ).
        state.apply_rules(Event('attendance', {'date': '2026-12-20', 'check_in': '08:45', 'check_out': '12:00'}))
        self.assertEqual(state.tong_phat, 120_000)
