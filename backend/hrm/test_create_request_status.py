# -*- coding: utf-8 -*-
"""
Tạo đơn kèm sẵn status="APPROVED": 3 serializer tạo đơn (đăng ký/tăng ca/nghỉ không phép, làm online, giải trình +
nghỉ phép tháng) lưu nguyên `status` client gửi → có ngay đơn Đã duyệt (được tính công / lương tăng ca) mà QLTT /
HCNS chưa bấm duyệt, bỏ qua cả hạn duyệt. Nay chỉ nhận Nháp / Chờ duyệt (hrm/models.py::validate_create_request_status)
— kể cả HCNS; đơn chỉ thành Đã duyệt qua API duyệt.
"""
from django.contrib.auth.models import User
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent
from hrm.models import CREATE_REQUEST_STATUS_DENIED
from hrm.registration_serializers import OnlineWorkEventCreateSerializer, RegistrationRequestCreateSerializer
from hrm.taodon_views import ExplanationEventCreateSerializer


class CreateRequestStatusApiTests(APITestCase):
    def setUp(self):
        dept = Department.objects.create(name='Kinh doanh', code='KD')

        def emp(code, **kw):
            user = User.objects.create_user(username=code.lower())
            return Employee.objects.create(user=user, employee_id=code, full_name=f'NV {code}',
                                           department=dept, employment_status='ACTIVE', **kw)

        self.nv = emp('NV00101')
        self.hr = emp('NV00102', is_hr=True)

    def test_approved_status_rejected_on_every_create_api(self):
        cases = {
            '/api-hrm/registration-requests/': {
                'employee_id': self.nv.id, 'attendance_date': '2026-12-10', 'registration_type': 'OVERTIME',
                'start_time': '18:00', 'end_time': '20:00', 'reason': 'Tăng ca'},
            '/api-hrm/online-work-requests/': {
                'employee_id': self.nv.id, 'work_date': '2026-12-10', 'reason': 'Ở nhà'},
            '/api-hrm/attendance-explanations/': {
                'employee_id': self.nv.id, 'attendance_date': '2026-12-10', 'original_status': 'LATE',
                'expected_status': 'PRESENT', 'explanation_type': 'LATE', 'reason': 'Kẹt xe'},
            '/api-hrm/monthly-leave-requests/': {
                'employee_id': self.nv.id, 'attendance_date': '2026-12-10', 'original_status': 'ABSENT',
                'expected_status': 'PRESENT', 'reason': 'Việc nhà'},
        }
        # Cả nhân viên lẫn HCNS: đơn chỉ thành Đã duyệt qua API duyệt.
        for actor in (self.nv, self.hr):
            self.client.force_authenticate(actor.user)
            for url, payload in cases.items():
                for status_value in ('APPROVED', 'approved', 'REJECTED'):
                    with self.subTest(actor=actor.employee_id, url=url, status=status_value):
                        res = self.client.post(url, {**payload, 'status': status_value}, format='json')
                        self.assertEqual(res.status_code, 400, res.data)
                        self.assertIn(CREATE_REQUEST_STATUS_DENIED, str(res.data))
        self.assertFalse(EmployeeEvent.objects.filter(employee=self.nv).exists())


class CreateRequestStatusValidatorTests(SimpleTestCase):
    def test_pending_and_draft_still_accepted_and_normalized(self):
        for serializer_cls in (RegistrationRequestCreateSerializer, OnlineWorkEventCreateSerializer,
                               ExplanationEventCreateSerializer):
            s = serializer_cls()
            with self.subTest(serializer=serializer_cls.__name__):
                self.assertEqual(s.validate_status('PENDING'), 'PENDING')
                self.assertEqual(s.validate_status('pending'), 'PENDING')
                self.assertEqual(s.validate_status(' Draft '), 'DRAFT')
                self.assertEqual(s.validate_status(None), 'PENDING')

    def test_default_status_is_pending(self):
        s = RegistrationRequestCreateSerializer()
        self.assertEqual(s.fields['status'].default, 'PENDING')
