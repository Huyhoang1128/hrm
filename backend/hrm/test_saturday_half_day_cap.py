# -*- coding: utf-8 -*-
"""
Thứ 7 tuần 2/4 (nghỉ chiều): ngày đó tối đa 0,5 công.
  • phép sáng + vẫn chấm công sáng -> 0,5 (trước: 1,0)
  • phép cả ngày -> 0,5 công, chỉ trừ 0,5 ngày phép (trước: 1,0 / 1 ngày)
  • đơn làm online / công tác buổi chiều đã duyệt vẫn được tính thêm
  • phòng làm chiều thứ 7 (cờ / ngoại lệ lịch) không bị chặn; không có mốc ngày áp dụng.
Kiểm hàm chặn EmployeeState._cap_saturday_half_day trực tiếp (apply_rules gọi nó ngay trước khi ghi công).
"""
import datetime as dt
from types import SimpleNamespace

from django.test import SimpleTestCase

from hrm.main_api import EmployeeState

SAT_WEEK2 = '2026-12-12'   # thứ 7 tuần 2
SAT_WEEK1 = '2026-12-05'   # thứ 7 tuần 1 (làm cả ngày)
SAT_NOV_WEEK4 = '2026-11-28'


def _ev(event_type, date, **data):
    return SimpleNamespace(event_type=event_type, data={'date': date, **data})


class SaturdayHalfDayCapTests(SimpleTestCase):
    def setUp(self):
        self.st = EmployeeState('NV00408')
        self.st.saturday_afternoon_always_workday = False

    def cap(self, event, effects):
        return self.st._cap_saturday_half_day(event, effects)

    def test_phep_sang_cong_cham_cong_sang_la_nua_cong(self):
        first = self.cap(_ev('attendance', SAT_WEEK2), {'nua_ngay_cong': 0.5})
        self.assertEqual(first['nua_ngay_cong'], 0.5)
        leave = self.cap(_ev('explanation_approval', SAT_WEEK2, explanation_type='LEAVE'),
                         {'nghi_phep': 0.5, 'remaining_annual_leave': -0.5, 'nua_ngay_cong': 0.5})
        self.assertEqual(leave['nua_ngay_cong'], 0.0)
        self.assertEqual(leave['nghi_phep'], 0.5)  # phép sáng vẫn là phép sáng

    def test_phep_ca_ngay_tinh_va_tru_nua_ngay(self):
        out = self.cap(_ev('explanation_approval', SAT_WEEK2, explanation_type='LEAVE'),
                       {'nghi_phep': 1.0, 'remaining_annual_leave': -1.0, 'nua_ngay_cong': 1.0})
        self.assertEqual((out['nua_ngay_cong'], out['nghi_phep'], out['remaining_annual_leave']), (0.5, 0.5, -0.5))
        out = self.cap(_ev('leave_request', '2026-12-26'), {'nghi_phep': 1, 'nua_ngay_cong': 1.0})  # tuần 4
        self.assertEqual((out['nua_ngay_cong'], out['nghi_phep']), (0.5, 0.5))

    def test_online_va_cong_tac_chieu_van_tinh(self):
        self.cap(_ev('attendance', SAT_WEEK2), {'nua_ngay_cong': 0.5})
        online = {'nua_ngay_cong': 0.5, 'lam_viec_online': 0.5}
        self.assertEqual(self.cap(_ev('online_work', SAT_WEEK2), online), online)
        trip = {'nua_ngay_cong': 0.5}
        self.assertEqual(self.cap(_ev('explanation_approval', SAT_WEEK2, explanation_type='BUSINESS_TRIP'), trip),
                         trip)

    def test_khong_chan_ngoai_pham_vi(self):
        full = {'nua_ngay_cong': 1.0}
        self.assertEqual(self.cap(_ev('attendance', SAT_WEEK1), dict(full)), full)       # thứ 7 tuần 1
        self.st._saturday_afternoon_by_date[dt.date(2026, 12, 12)] = True                # phòng / ngoại lệ làm chiều
        self.assertEqual(self.cap(_ev('attendance', SAT_WEEK2), dict(full)), full)

    def test_khong_co_moc_ngay_ap_dung(self):
        out = self.cap(_ev('attendance', SAT_NOV_WEEK4), {'nua_ngay_cong': 1.0})
        self.assertEqual(out['nua_ngay_cong'], 0.5)
