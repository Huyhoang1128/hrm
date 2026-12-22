# -*- coding: utf-8 -*-
"""
Thử việc không được nghỉ phép — xét theo NGÀY NGHỈ so với ngày hết thử việc, không theo loại hợp đồng hiện tại.
Người đã qua ngày hết thử việc mà HCNS chưa kịp đổi hợp đồng: ngày nghỉ sau ngày đó được tạo đơn và engine tính công.
HCNS tạo đơn hộ thì xét người nghỉ, không xét người tạo đơn.
"""
import datetime as dt
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from employee.models import Employee
from hrm.event_models import EmployeeEvent
from hrm.main_api import EmployeeState
from hrm.probation_policy import is_probation_on

HET_THU_VIEC = dt.date(2026, 10, 22)


def _thu_4_sau(days):
    """Thứ 4 đầu tiên cách hôm nay ít nhất `days` ngày (đơn nghỉ phép phải tạo trước hạn)."""
    d = timezone.localdate() + dt.timedelta(days=days)
    return d + dt.timedelta(days=(2 - d.weekday()) % 7)


class IsProbationOnTests(SimpleTestCase):
    def test_xet_theo_ngay(self):
        nv = SimpleNamespace(contract_type='PROBATION', probation_end_date=HET_THU_VIEC)
        self.assertTrue(is_probation_on(nv, dt.date(2026, 10, 22)))
        self.assertFalse(is_probation_on(nv, dt.date(2026, 10, 23)))

    def test_moi_loai_hop_dong_thu_viec(self):
        nv = SimpleNamespace(contract_type='probation_2m', probation_end_date=HET_THU_VIEC)
        self.assertTrue(is_probation_on(nv, dt.date(2026, 10, 1)))

    def test_khong_co_ngay_het_thi_van_thu_viec(self):
        nv = SimpleNamespace(contract_type='PROBATION', probation_end_date=None)
        self.assertTrue(is_probation_on(nv, dt.date(2030, 1, 1)))

    def test_hop_dong_khac_khong_phai_thu_viec(self):
        nv = SimpleNamespace(contract_type='OFFICIAL', probation_end_date=HET_THU_VIEC)
        self.assertFalse(is_probation_on(nv, dt.date(2026, 10, 1)))
        self.assertFalse(is_probation_on(None, dt.date(2026, 10, 1)))


class TaoDonNghiPhepThuViecTests(TestCase):
    def setUp(self):
        self.het = _thu_4_sau(10)
        user = User.objects.create_user(username='nv00414', password='x')
        self.nv = Employee.objects.create(user=user, employee_id='NV00414', full_name='NV thử việc',
                                          contract_type='PROBATION', probation_end_date=self.het)
        self.client = APIClient()
        self.client.force_authenticate(user)

    def _tao(self, ngay, client=None):
        return (client or self.client).post('/api-hrm/monthly-leave-requests/', {
            'employee_id': self.nv.id, 'attendance_date': ngay.isoformat(), 'reason': 'Nghỉ phép',
            'original_status': 'ABSENT', 'expected_status': 'LEAVE_FULL_DAY',
        }, format='json')

    def test_ngay_con_thu_viec_bi_chan(self):
        res = self._tao(self.het)
        self.assertEqual(res.status_code, 403)
        self.assertIn(f'{self.het:%d/%m/%Y}', res.data['error'])

    def test_ngay_sau_het_thu_viec_khong_bi_chan(self):
        res = self._tao(self.het + dt.timedelta(days=1))
        self.assertEqual(res.status_code, 201, res.data)

    def test_hcns_tao_ho_xet_nguoi_nghi(self):
        hr_user = User.objects.create_user(username='nv00415', password='x', is_staff=True)
        Employee.objects.create(user=hr_user, employee_id='NV00415', full_name='HCNS', is_hr=True,
                                contract_type='OFFICIAL')
        hr_client = APIClient()
        hr_client.force_authenticate(hr_user)
        res = self._tao(self.het, client=hr_client)
        self.assertEqual(res.status_code, 403, res.data)


class EngineNghiPhepSauThuViecTests(TestCase):
    def test_don_nghi_phep_sau_ngay_het_thu_viec_duoc_tinh(self):
        nv = Employee.objects.create(
            user=User.objects.create_user(username='nv00416', password='x'), employee_id='NV00416',
            full_name='NV hết thử việc', contract_type='PROBATION', probation_end_date=HET_THU_VIEC,
            start_date=dt.date(2026, 8, 22),
        )
        for day in (HET_THU_VIEC, HET_THU_VIEC + dt.timedelta(days=1)):
            EmployeeEvent.objects.create(employee=nv, event_date=day, event_type='leave_request',
                                         data={'leave_type': 'PAID', 'status': 'APPROVED'})
        result = EmployeeState.replay_month('NV00416', 2026, 10)
        leave_days = {e['date'] for e in result['calendar'] if e.get('event_type') == 'leave_request'}
        self.assertEqual(leave_days, {'2026-10-23'})
