"""Thông báo không chọn phạm vi (phòng ban / vị trí / nhân viên) = gửi cho tất cả. Form đăng thông báo gửi multipart
không có apply_to_all → trước đây lưu apply_to_all=False, thông báo "gửi cho không ai" (nhân viên bấm "Đã đọc" bị 403)."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APITestCase

from employee.models import Department, Employee
from hrm.models import CompanyAnnouncement

URL = '/api-hrm/company-announcements/'


class AnnouncementScopeTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('ann-admin', 'ann@example.com', 'x')
        self.dept = Department.objects.create(name='Phòng thông báo', code='ANN-D')
        self.other_dept = Department.objects.create(name='Phòng khác', code='ANN-O')
        self.staff_user = User.objects.create_user('ann-staff', password='x')
        self.staff = Employee.objects.create(user=self.staff_user, employee_id='NV90501', full_name='NV thường',
                                             department=self.dept)

    def _post(self, data):
        self.client.force_authenticate(self.admin)
        # Giống form AnnouncementList: gửi is_active, KHÔNG gửi apply_to_all.
        payload = {'title': 'Thông báo', 'content': 'Nội dung', 'is_active': 'true',
                   'effective_from': timezone.localdate().isoformat()}
        payload.update(data)
        res = self.client.post(URL, payload, format='multipart')
        self.assertEqual(res.status_code, 201, res.content[:500])
        return CompanyAnnouncement.objects.get(pk=res.data['id'])

    def test_modal_without_apply_to_all_sends_to_everyone(self):
        ann = self._post({})
        self.assertTrue(ann.apply_to_all)
        self.assertTrue(ann.should_apply_to_employee(self.staff))
        self.client.force_authenticate(self.staff_user)
        self.assertEqual(self.client.post(f'{URL}{ann.pk}/acknowledge/').status_code, 200)

    def test_with_department_scope_still_limited(self):
        ann = self._post({'departments': [self.other_dept.pk]})
        self.assertFalse(ann.apply_to_all)
        self.assertFalse(ann.targets_everyone)
        self.assertFalse(ann.should_apply_to_employee(self.staff))

    def test_old_record_without_scope_targets_everyone(self):
        ann = CompanyAnnouncement.objects.create(
            announcement_code='ANN-NO-SCOPE', title='Cũ', content='x', apply_to_all=False,
            effective_from=timezone.localdate() - timedelta(days=1), is_active=True,
        )
        self.assertTrue(ann.targets_everyone)
        self.assertTrue(ann.should_apply_to_employee(self.staff))

        self.client.force_authenticate(self.staff_user)
        res = self.client.get(URL, {'home_feed': 'true', 'page_size': 50})
        self.assertEqual(res.status_code, 200)
        rows = res.data['results'] if isinstance(res.data, dict) else res.data
        row = next(r for r in rows if r['id'] == ann.pk)
        self.assertTrue(row['apply_to_all'])
        self.assertEqual(self.client.post(f'{URL}{ann.pk}/acknowledge/').status_code, 200)
