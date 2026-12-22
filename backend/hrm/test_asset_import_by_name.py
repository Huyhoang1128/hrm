"""Import tài sản: khớp người theo tên không gán bừa khi trùng tên, nhận tên gõ dấu kiểu Mac (NFD) / thừa khoảng trắng.
Danh sách tài sản trả kèm "Mô tả / Ghi chú" để màn chi tiết mở từ dòng danh sách hiện được."""
import unicodedata
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from employee.models import Employee
from hrm.asset_import import resolve_employee
from hrm.models import Asset


def _emp(code, name, **kw):
    user = User.objects.create_user(username=code.lower(), password='x')
    return Employee.objects.create(user=user, employee_id=code, full_name=name, **kw)


class AssetImportByNameTests(TestCase):
    def test_duplicate_name_prefers_working_employee(self):
        today = timezone.localdate()
        _emp('NV90601', 'Nguyễn Văn Trùng', employment_status='INACTIVE', end_date=today - timedelta(days=30))
        working = _emp('NV90602', 'Nguyễn Văn Trùng')
        emp, err = resolve_employee('Nguyễn Văn Trùng')
        self.assertEqual(emp, working)
        self.assertEqual(err, '')

    def test_duplicate_working_names_ask_for_code(self):
        _emp('NV90611', 'Trần Thị Hai')
        _emp('NV90612', 'Trần Thị Hai')
        emp, err = resolve_employee('Trần Thị Hai')
        self.assertIsNone(emp)
        self.assertIn('Có 2 nhân viên trùng tên', err)
        self.assertIn('NV90611, NV90612', err)
        self.assertIn('vui lòng điền mã nhân viên', err)

    def test_decomposed_accents_and_extra_spaces(self):
        target = _emp('NV90621', 'Lê Thị Ánh')
        mac_name = '  ' + unicodedata.normalize('NFD', 'Lê   Thị Ánh') + ' '
        self.assertNotEqual(mac_name.strip(), 'Lê Thị Ánh')
        emp, err = resolve_employee(mac_name)
        self.assertEqual(emp, target)
        self.assertEqual(err, '')

    def test_code_still_wins(self):
        target = _emp('NV90631', 'Phạm Văn Mã')
        _emp('NV90632', 'Phạm Văn Mã')
        self.assertEqual(resolve_employee('nv90631'), (target, ''))


class AssetListDescriptionTests(TestCase):
    def test_list_includes_description(self):
        admin = User.objects.create_superuser('asset-admin', 'a@example.com', 'x')
        Asset.objects.create(asset_code='TS-DESC-1', name='Máy in', description='Kẹt giấy khay 2')
        client = APIClient()
        client.force_authenticate(admin)
        res = client.get('/api-hrm/assets/')
        self.assertEqual(res.status_code, 200)
        rows = res.data['results'] if isinstance(res.data, dict) else res.data
        row = next(r for r in rows if r['name'] == 'Máy in')
        self.assertEqual(row['description'], 'Kẹt giấy khay 2')
