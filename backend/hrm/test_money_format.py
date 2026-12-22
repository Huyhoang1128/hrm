"""Tiền in vào hợp đồng dùng dấu chấm hàng nghìn kiểu VN ("13.000.000"), không phải "13,000,000"."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from employee.models import Employee
from hrm.models import EmployeeContract
from hrm.money_format import format_vnd
from hrm.views import EmployeeContractViewSet, _parse_vnd_amount


class FormatVndTests(SimpleTestCase):
    def test_formats_with_dots(self):
        self.assertEqual(format_vnd(13000000), '13.000.000')
        self.assertEqual(format_vnd('6000000.00'), '6.000.000')
        self.assertEqual(format_vnd(Decimal('577500.25')), '577.500')
        self.assertEqual(format_vnd(999), '999')
        self.assertEqual(format_vnd(-2000005), '-2.000.005')

    def test_empty(self):
        self.assertEqual(format_vnd(None), '')
        self.assertEqual(format_vnd(''), '')
        self.assertEqual(format_vnd('abc', empty='—'), '—')

    def test_round_trip_with_parser(self):
        self.assertEqual(_parse_vnd_amount(format_vnd(Decimal('13000000.00'))), 13_000_000)


class ContractSalaryPlaceholderTests(TestCase):
    def test_basic_salary_uses_dots(self):
        user = User.objects.create_user('nv90701', password='x')
        employee = Employee.objects.create(user=user, employee_id='NV90701', full_name='Nhân Viên Hợp Đồng',
                                           basic_salary=Decimal('13000000'))
        contract = EmployeeContract.objects.create(employee=employee, contract_type='ONE_YEAR',
                                                   start_date=date(2026, 1, 1))
        placeholders = EmployeeContractViewSet()._build_placeholders(contract)
        self.assertEqual(placeholders['{{luong_co_ban}}'], '13.000.000')
        self.assertEqual(placeholders['{{luong_co_ban_bang_chu}}'], 'Mười ba triệu đồng')
