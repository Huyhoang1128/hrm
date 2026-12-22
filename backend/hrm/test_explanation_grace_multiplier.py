"""
Giải trình Đi muộn/Về sớm được duyệt chỉ "cứu" 30 phút đầu; phần còn lại bị phạt theo bậc của số phút
còn lại — với ĐÚNG hệ số x2 (lỗi thứ 7+) đã áp cho lần vi phạm đó vào ngày vi phạm, không phải hệ số
tại lúc đơn được duyệt.

Ví dụ: muộn 51' (lần vi phạm thứ 2, phạt 120k). HCNS duyệt giải trình cuối tháng, lúc đó tháng đã có 6
lần muộn/sớm → phần còn 21' bị tính là lỗi thứ 7: 100k x2 = 200k > 120k gốc → hoàn 0đ. Đúng phải còn
100k (hoàn 20k).
"""
from unittest import mock

from django.test import SimpleTestCase

import hrm.main_api as main_api
from hrm.attendance_engine import _DEFAULT_PENALTY_TABLE, PolicyLoader
from hrm.event import Event
from hrm.main_api import EmployeeState

DAY = "2026-12-03"


def _fake_loader():
    fake = mock.Mock()
    fake.load.return_value = {
        "policy": {"penalty_multiplier_threshold": 7, "penalty_multiplier_value": 2.0},
        "penalty_tiers": list(_DEFAULT_PENALTY_TABLE),
    }
    fake.lookup_penalty.side_effect = PolicyLoader.lookup_penalty
    return fake


def _state(effects, counter_at_approval):
    state = EmployeeState("NV00402")
    state.calendar_result = [{
        "date": DAY, "event_type": "attendance",
        "rules_applied": [{"rule_type": "SHIFT_RULE_MORNING"}],
        "effects": effects, "delta": dict(effects),
    }]
    # Bộ đếm đi muộn/về sớm của tháng tại thời điểm xử lý đơn duyệt.
    state.di_muon_ve_som = counter_at_approval
    return state


def _approval(explanation_type):
    return Event("explanation_approval", {
        "action": "APPROVE", "approval_level": "HR",
        "explanation_type": explanation_type, "date": DAY,
    })


def _late(minutes, penalty):
    return {"di_muon_ve_som": 1, "tong_phat": penalty, "late_penalty": penalty, "late_minutes": minutes}


def _early(minutes, penalty):
    return {"di_muon_ve_som": 1, "tong_phat": penalty, "early_leave_penalty": penalty, "early_leave_minutes": minutes}


class GraceUsesViolationDayMultiplierTests(SimpleTestCase):
    def setUp(self):
        patcher = mock.patch.object(main_api, "_PolicyLoader", _fake_loader())
        patcher.start()
        self.addCleanup(patcher.stop)

    def _refund(self, effects, counter, explanation_type="LATE"):
        state = _state(effects, counter)
        out = state._evaluate_explanation_approval_rule(_approval(explanation_type), {})
        return -out.get("tong_phat", 0)

    def test_loi_thu_2_duyet_luc_cuoi_thang(self):
        # 51' = 120k (không nhân); lúc duyệt đã 6 lần muộn → trước đây hoàn 0.
        self.assertEqual(self._refund(_late(51, 120_000), counter=6), 20_000)

    def test_bo_dem_vuot_xa_nguong_van_dung_he_so_ngay_vi_pham(self):
        self.assertEqual(self._refund(_late(42, 120_000), counter=11), 20_000)
        self.assertEqual(self._refund(_late(85, 200_000), counter=7), 80_000)

    def test_ve_som_cung_quy_tac(self):
        self.assertEqual(self._refund(_early(57, 120_000), counter=8, explanation_type="EARLY_LEAVE"), 20_000)

    def test_ngay_da_nhan_doi_thi_phan_con_lai_cung_nhan_doi(self):
        # Hôm đó đã là lỗi thứ 7+: 51' = 240k; còn 21' = 100k x2 = 200k → hoàn 40k.
        self.assertEqual(self._refund(_late(51, 240_000), counter=9), 40_000)

    def test_bo_dem_thap_khong_doi(self):
        self.assertEqual(self._refund(_late(51, 120_000), counter=1), 20_000)

    def test_trong_30_phut_hoan_toan_bo(self):
        self.assertEqual(self._refund(_late(30, 100_000), counter=10), 100_000)
        self.assertEqual(self._refund(_late(28, 200_000), counter=10), 200_000)

    def test_phan_con_lai_khong_vuot_phat_goc(self):
        state = _state(_late(51, 120_000), counter_at_approval=0)
        self.assertEqual(state._penalty_after_grace(50_000, 51, 21), 50_000)

    def test_phan_con_lai_o_bac_tru_cong_giu_phat_goc(self):
        state = _state(_late(155, 400_000), counter_at_approval=0)
        self.assertEqual(state._penalty_after_grace(400_000, 155, 125), 400_000)


class GraceWithoutPolicyConfigTests(SimpleTestCase):
    def test_bang_cung_khong_nhan_he_so(self):
        with mock.patch.object(main_api, "_PolicyLoader", None):
            state = _state(_late(51, 120_000), counter_at_approval=6)
            out = state._evaluate_explanation_approval_rule(_approval("LATE"), {})
        self.assertEqual(out.get("tong_phat"), -20_000)
