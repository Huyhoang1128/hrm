"""Form "Điền thông tin nhân sự" qua token: lỗi giữa chừng không được để lại cờ "đã hoàn thành" (form bị khoá
mà hồ sơ nhân viên vẫn trống); tên file dài / bỏ trống nơi khai sinh không làm lỗi DB."""
import datetime as dt
import io
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image
from rest_framework import serializers
from rest_framework.test import APIClient

from employee.models import CompanyUnit, Department, Employee, Position
from hrm.models import OnboardingProcess
from hrm.serializers import EmployeeOnboardingFormSerializer
from hrm.utils import MAX_S3_KEY_LENGTH, _fit_key_filename

URL = '/api-hrm/employee-onboarding-form/submit/tok-atomic-001/'


def _fail_after_marking_completed(self, instance, validated_data):
    instance.employee_info_completed = True
    instance.employee_info_completed_at = timezone.now()
    instance.save()
    raise serializers.ValidationError({'vneid_screenshot': 'Không thể lưu ảnh VNeID: timeout'})


def _jpeg(name):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(buf, 'JPEG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


class OnboardingFormSubmitAtomicTests(TestCase):
    def setUp(self):
        Department.objects.create(code='ATM-D', name='Phòng Atomic')
        Position.objects.create(code='ATM-P', title='Nhân viên Atomic', level=1)
        self.unit = CompanyUnit.objects.create(code='ATM', name='Đơn vị Atomic', prefix_code='NV')
        self.onboarding = OnboardingProcess.objects.create(
            onboarding_code='ONB-ATOMIC-1', candidate_name='Ứng Viên', candidate_email='atomic@example.com',
            start_date=timezone.localdate(), status='DRAFT',
            employee_token='tok-atomic-001', token_expires_at=timezone.now() + dt.timedelta(days=3),
        )
        self.s3 = MagicMock()
        self.s3.generate_presigned_url.return_value = 'https://s3.test/put'

    def _payload(self, **kw):
        data = {
            'candidate_name': 'Nguyễn Văn A', 'date_of_birth': '1995-05-01', 'gender': 'MALE',
            'candidate_phone': '0900000001', 'education_level': 'BACHELOR', 'ethnicity': 'Kinh',
            'birth_place': 'Hà Nội', 'nationality': 'Việt Nam', 'facebook_link': 'https://facebook.com/a',
            'company_unit': 'ATM', 'region': 'Miền Bắc', 'block': 'Khối Marketing',
            'sub_department': 'Phòng Atomic', 'position': 'Nhân viên Atomic', 'job_rank': 'STAFF',
            'work_form': 'FULL_TIME', 'work_location': 'VP_HA_NOI',
            'citizen_id': '001200000001', 'citizen_id_issue_date': '2021-06-01',
            'citizen_id_issue_place': 'POLICE_ADMIN', 'permanent_address': 'Thường trú',
            'current_address': 'Hiện tại', 'marital_status': 'SINGLE',
            'emergency_contact_name': 'Người Thân', 'emergency_contact_relationship': 'Mẹ',
            'emergency_contact_phone': '0900000003', 'emergency_contact_dob': '1970-01-01',
            'emergency_contact_occupation': 'Nội trợ', 'emergency_contact_address': 'Hà Nội',
            'salary': '10000000', 'bank_account': '111', 'bank_name': 'NH A', 'bank_account_holder': 'NGUYEN VAN A',
            'vneid_screenshot': _jpeg('vneid.jpg'),
            'citizen_id_file': SimpleUploadedFile('cccd.pdf', b'%PDF-1.4', content_type='application/pdf'),
        }
        data.update(kw)
        return data

    def _post(self, **kw):
        with patch('boto3.client', return_value=self.s3), \
                patch('requests.put', return_value=MagicMock(status_code=200)):
            return APIClient().post(URL, self._payload(**kw), format='multipart')

    def test_failure_midway_does_not_lock_form(self):
        with patch.object(EmployeeOnboardingFormSerializer, 'update', _fail_after_marking_completed):
            res = self._post()
        self.assertEqual(res.status_code, 400, res.content[:500])
        self.assertIn('VNeID', str(res.data['errors']))
        self.onboarding.refresh_from_db()
        self.assertFalse(self.onboarding.employee_info_completed)

    def test_long_file_names_keep_key_within_column(self):
        long_name = '1794368732644_42482692526609447_7192837465019283746_n.jpg'
        res = self._post(
            vneid_screenshot=_jpeg(long_name),
            citizen_id_file=SimpleUploadedFile(
                'Ban scan CCCD hai mat rat rat dai cua nhan vien moi vao lam ngay dau tien.pdf', b'%PDF-1.4',
                content_type='application/pdf'),
        )
        self.assertEqual(res.status_code, 200, res.content[:500])
        self.onboarding.refresh_from_db()
        self.assertTrue(self.onboarding.employee_info_completed)
        self.assertEqual(self.onboarding.status, 'IN_PROGRESS')  # start_process tạo nhân viên khi nộp form
        key = Employee.objects.get(pk=self.onboarding.employee_id).vneid_screenshot.name
        self.assertTrue(key.startswith('vneid_screenshots/') and key.endswith('.jpg'), key)
        self.assertLessEqual(len(key), Employee._meta.get_field('vneid_screenshot').max_length)
        self.assertTrue(self.onboarding.citizen_id_file.endswith('.pdf'))
        self.assertLessEqual(len(self.onboarding.citizen_id_file), MAX_S3_KEY_LENGTH)

    def test_blank_birth_place_copied_as_empty_string(self):
        # Employee.birth_place NOT NULL: chép None sang hồ sơ nhân viên làm lỗi DB.
        employee = Employee.objects.create(user=User.objects.create_user('nv90101'), employee_id='NV90101',
                                           full_name='Ứng Viên')
        OnboardingProcess.objects.filter(pk=self.onboarding.pk).update(employee=employee)
        self.onboarding.refresh_from_db()
        serializer = EmployeeOnboardingFormSerializer(
            self.onboarding, data={'candidate_name': 'Nguyễn Văn A', 'birth_place': ''}, partial=True, context={})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        employee.refresh_from_db()
        self.assertEqual(employee.birth_place, '')

    def test_fit_key_filename(self):
        self.assertEqual(_fit_key_filename('vneid.jpg', 29), 'vneid.jpg')
        self.assertEqual(_fit_key_filename('a' * 40 + '.jpeg', 20), 'a' * 15 + '.jpeg')
        self.assertEqual(_fit_key_filename(r'C:\fakepath\cccd.pdf', 29), 'cccd.pdf')
        self.assertEqual(len(_fit_key_filename('x' * 60, 10)), 10)
