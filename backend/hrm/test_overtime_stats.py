"""hrm/overtime_stats.py — thống kê tăng ca cho tab "Tăng ca" trên Dashboard: chỉ đơn Tăng ca đã
duyệt, cộng theo tháng / người / pháp nhân; quyền Admin / HCNS / cờ can_view_dashboard_overtime."""
import datetime as dt
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from hrm import overtime_stats

UNIT_A = SimpleNamespace(code='CTA', name='Công ty A')
UNIT_B = SimpleNamespace(code='CTB', name='Công ty B')


def _emp(pk, code, name, dept='Kinh doanh', unit=UNIT_A):
    return SimpleNamespace(id=pk, employee_id=code, full_name=name, department_id=1,
                           department=SimpleNamespace(name=dept),
                           company_unit_id=1 if unit else None, company_unit=unit)


A = _emp(1, 'NV001', 'Nguyễn A')
B = _emp(2, 'NV002', 'Trần B', dept='Kỹ thuật', unit=UNIT_B)
C = _emp(3, 'NV003', 'Lê C', unit=None)


def _ot(emp, day, hours, reg_type='OVERTIME', in_data=True):
    data = {'status': 'APPROVED'}
    if in_data:
        data['overtime_hours'] = hours
    if reg_type is not None:
        data['registration_type'] = reg_type
    return SimpleNamespace(event_type='overtime', data=data, overtime_hours=None if in_data else hours,
                           event_date=day, employee_id=emp.id, employee=emp)


class _QS(list):
    def select_related(self, *a):
        return self

    def order_by(self, *a):
        return self

    def first(self):
        return self[0] if self else None


def _stats(events, legal_entity=''):
    with mock.patch.object(overtime_stats.EmployeeEvent.objects, 'filter', return_value=_QS(events)), \
            mock.patch.object(overtime_stats.CompanyUnit.objects, 'filter', return_value=_QS([UNIT_A, UNIT_B])):
        return overtime_stats.overtime_stats(2026, legal_entity)


class OvertimeStatsTests(SimpleTestCase):
    def test_cong_theo_thang_va_nguoi_nhieu_nhat(self):
        data = _stats([
            _ot(A, dt.date(2026, 11, 3), 2),
            _ot(A, dt.date(2026, 12, 1), 3),
            _ot(B, dt.date(2026, 12, 2), 4.5, in_data=False),  # giờ chỉ nằm ở field model
            _ot(B, dt.date(2026, 12, 9), 1, reg_type=None),     # đơn cũ không có registration_type
        ])
        self.assertEqual(data['total_hours'], 10.5)
        self.assertEqual(data['employee_count'], 2)
        dec = data['months'][11]
        self.assertEqual((dec['hours'], dec['employee_count'], dec['top']['employee_code']), (8.5, 2, 'NV002'))
        self.assertEqual(data['months'][10]['top']['employee_code'], 'NV001')
        self.assertIsNone(data['months'][0]['top'])
        self.assertEqual([p['employee_code'] for p in data['top_employees']], ['NV002', 'NV001'])

    def test_khong_tinh_cong_tac(self):
        data = _stats([_ot(A, dt.date(2026, 12, 1), 8, reg_type='BUSINESS_TRIP'), _ot(A, dt.date(2026, 12, 2), 2)])
        self.assertEqual(data['total_hours'], 2)

    def test_chia_theo_phap_nhan(self):
        data = _stats([_ot(A, dt.date(2026, 12, 1), 3), _ot(B, dt.date(2026, 12, 2), 4.5),
                       _ot(C, dt.date(2026, 11, 5), 1)])
        none = overtime_stats.NO_LEGAL_ENTITY
        self.assertEqual(
            [(e['code'], e['total_hours'], e['employee_count']) for e in data['legal_entities']],
            [('CTA', 3, 1), ('CTB', 4.5, 1), (none, 1, 1)],
        )
        self.assertEqual(data['months'][11]['by_legal_entity'], {'CTA': 3, 'CTB': 4.5})
        self.assertEqual(data['months'][10]['by_legal_entity'], {none: 1})
        self.assertEqual([p['legal_entity'] for p in data['top_employees']], ['CTB', 'CTA', ''])

    def test_loc_mot_phap_nhan_van_giu_tong_tung_phap_nhan(self):
        data = _stats([_ot(A, dt.date(2026, 12, 1), 3), _ot(B, dt.date(2026, 12, 2), 4.5)], legal_entity='CTB')
        self.assertEqual((data['total_hours'], data['employee_count']), (4.5, 1))
        self.assertEqual([p['employee_code'] for p in data['top_employees']], ['NV002'])
        self.assertEqual([e['total_hours'] for e in data['legal_entities']], [3, 4.5])

    def test_phap_nhan_0_gio_van_hien(self):
        data = _stats([_ot(A, dt.date(2026, 12, 1), 2)])
        self.assertEqual([(e['code'], e['total_hours']) for e in data['legal_entities']], [('CTA', 2), ('CTB', 0)])


class OvertimeStatsPermissionTests(SimpleTestCase):
    def _get(self, user, year='2026', **params):
        req = APIRequestFactory().get('/api-hrm/dashboard/overtime-stats/', {'year': year, **params})
        force_authenticate(req, user=user)
        with mock.patch.object(overtime_stats, 'overtime_stats', return_value={'ok': True}) as stats:
            response = overtime_stats.OvertimeStatsAPIView.as_view()(req)
        response.stats_call = stats.call_args
        return response

    def _staff_user(self):
        return SimpleNamespace(is_staff=False, is_superuser=False, is_authenticated=True,
                               employee=SimpleNamespace(is_hr=False))

    def _perm(self, allowed):
        qs = mock.Mock()
        qs.exists.return_value = allowed
        return mock.patch.object(overtime_stats.EmployeePermission.objects, 'filter', return_value=qs)

    def test_nhan_vien_khong_co_co_bi_chan(self):
        with self._perm(False):
            self.assertEqual(self._get(self._staff_user()).status_code, 403)

    def test_co_co_xem_tab_tang_ca(self):
        with self._perm(True):
            self.assertEqual(self._get(self._staff_user()).status_code, 200)

    def test_hcns_xem_duoc(self):
        user = SimpleNamespace(is_staff=False, is_superuser=False, is_authenticated=True,
                               employee=SimpleNamespace(is_hr=True))
        self.assertEqual(self._get(user).status_code, 200)

    def test_nam_sai_tra_400(self):
        user = SimpleNamespace(is_staff=True, is_superuser=False, is_authenticated=True)
        self.assertEqual(self._get(user, year='abc').status_code, 400)

    def test_loc_phap_nhan_chuan_hoa_ma(self):
        user = SimpleNamespace(is_staff=True, is_superuser=False, is_authenticated=True)
        with mock.patch.object(overtime_stats.CompanyUnit.objects, 'filter', return_value=_QS([UNIT_B])):
            response = self._get(user, legal_entity='ctb')
        self.assertEqual(response.stats_call.args, (2026, 'CTB'))
        with mock.patch.object(overtime_stats.CompanyUnit.objects, 'filter', return_value=_QS([])):
            self.assertEqual(self._get(user, legal_entity='XYZ').status_code, 400)
        response = self._get(user, legal_entity=overtime_stats.NO_LEGAL_ENTITY)
        self.assertEqual(response.stats_call.args, (2026, overtime_stats.NO_LEGAL_ENTITY))
