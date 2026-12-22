"""
Trang Phê duyệt (/api-hrm/duyet-don/):

- `month=0` nghĩa là "Tất cả các tháng" ở frontend, nhưng chuỗi "0" vẫn truthy nên
  trước đây lọt vào `event_date__month=0` và danh sách trả về RỖNG (duyệt xong 1 đơn,
  FE nạp lại đơn của nhân viên đó với month=0 -> mọi đơn của họ biến mất).
- Sắp xếp luôn có tie-break `-id` để thứ tự ổn định giữa các lần phân trang.
- Mỗi đơn trả `can_self_cancel` để chủ đơn huỷ được ngay tại trang (chỉ tính cho
  đơn của chính người đang xem).
"""
from datetime import date
from unittest.mock import MagicMock

from django.contrib.auth.models import User
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from employee.models import Employee
from hrm.duyet_don_views import DuyetDonAPIView
from hrm.event_models import EmployeeEvent


class _FakeQS:
    """Ghi lại mọi lời gọi filter/order_by để khẳng định cái nào được áp."""

    def __init__(self):
        self.filters = []
        self.orderings = []

    def filter(self, **kwargs):
        self.filters.append(kwargs)
        return self

    def order_by(self, *args):
        self.orderings.append(args)
        return self


def _request(**params):
    request = MagicMock()
    request.query_params = params
    return request


class DuyetDonLocThangTests(SimpleTestCase):
    def _apply(self, **params):
        qs = _FakeQS()
        DuyetDonAPIView()._apply_filters(qs, _request(**params))
        return qs

    def test_month_0_khong_duoc_loc_theo_thang(self):
        qs = self._apply(month="0", year="2026")
        self.assertEqual(
            [f for f in qs.filters if "event_date__month" in f], [],
            "month=0 nghĩa là Tất cả — không được lọc theo tháng",
        )

    def test_month_hop_le_van_loc_binh_thuong(self):
        qs = self._apply(month="10", year="2026")
        self.assertIn({"event_date__year": "2026", "event_date__month": "10"}, qs.filters)

    def test_month_rac_khong_lam_vo_api(self):
        for xau in ("", "abc", "13", "-1", "0"):
            qs = self._apply(month=xau, year="2026")
            self.assertEqual(
                [f for f in qs.filters if "event_date__month" in f], [],
                f"month={xau!r} không hợp lệ thì phải bỏ qua, không lọc",
            )

    def test_sap_xep_luon_co_tie_break_id(self):
        self.assertEqual(self._apply().orderings[-1], ("-created_at", "-id"))
        self.assertEqual(self._apply(ordering="event_date").orderings[-1], ("event_date", "-id"))
        # Trường không nằm trong whitelist -> quay về mặc định, vẫn có tie-break.
        self.assertEqual(self._apply(ordering="status").orderings[-1], ("-created_at", "-id"))


class DuyetDonCanSelfCancelTests(APITestCase):
    URL = "/api-hrm/duyet-don/"

    def setUp(self):
        self.mgr_user = User.objects.create_user(username="dd-mgr")
        self.manager = Employee.objects.create(user=self.mgr_user, employee_id="NV00401", full_name="QLTT")
        self.employee = Employee.objects.create(
            user=User.objects.create_user(username="dd-nv"), employee_id="NV00402",
            full_name="NV", manager=self.manager,
        )

    def _overtime(self, employee, code):
        return EmployeeEvent.objects.create(
            employee=employee, event_date=date(2026, 12, 1), event_type=EmployeeEvent.EventType.OVERTIME,
            data={"registration_type": "OVERTIME", "status": "PENDING", "request_code": code, "reason": "x"},
        )

    def _items(self, user, **params):
        self.client.force_authenticate(user)
        res = self.client.get(self.URL, params)
        self.assertEqual(res.status_code, 200, res.data)
        rows = res.data["results"] if isinstance(res.data, dict) and "results" in res.data else res.data
        return {row["request_code"]: row for row in rows}

    def test_chu_don_thay_co_tu_huy_don_cua_minh(self):
        self._overtime(self.manager, "TC-MINH")
        self._overtime(self.employee, "TC-CAP-DUOI")
        items = self._items(self.mgr_user, month="0", year="2026")
        self.assertTrue(items["TC-MINH"]["can_self_cancel"])
        # Đơn của cấp dưới: người xem không phải chủ đơn -> không tự huỷ.
        self.assertFalse(items["TC-CAP-DUOI"]["can_self_cancel"])

    def test_don_da_duyet_khong_tu_huy(self):
        ev = self._overtime(self.manager, "TC-DA-DUYET")
        ev.data = {**ev.data, "status": "APPROVED"}
        ev.save()
        items = self._items(self.mgr_user)
        self.assertFalse(items["TC-DA-DUYET"]["can_self_cancel"])
