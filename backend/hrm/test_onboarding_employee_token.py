"""POST /api-hrm/onboardings/{id}/generate_employee_token/ — link còn hạn thì giữ nguyên token (link đã gửi
email / Zalo vẫn dùng được), chỉ tạo mới khi chưa có / hết hạn hoặc force."""
import datetime as dt

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APITestCase

from hrm.models import OnboardingProcess

URL = '/api-hrm/onboardings/'


class OnboardingEmployeeTokenTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(User.objects.create_superuser('onb-token-admin', 'a@example.com', 'x'))
        self.onb = OnboardingProcess.objects.create(
            onboarding_code='ONB-TOKEN-1', candidate_name='Ứng viên', candidate_email='uv@example.com',
            start_date=dt.date(2026, 7, 1), status='IN_PROGRESS')

    def _post(self, **body):
        return self.client.post(f'{URL}{self.onb.pk}/generate_employee_token/', body, format='json')

    def test_valid_token_is_reused_and_extended(self):
        emailed = self.onb.generate_employee_token()
        OnboardingProcess.objects.filter(pk=self.onb.pk).update(token_expires_at=timezone.now() + dt.timedelta(hours=1))
        res = self._post()
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.data['data']['token'], emailed)
        self.assertTrue(res.data['data']['reused'])
        self.assertTrue(res.data['data']['employee_form_url'].endswith(emailed))
        self.onb.refresh_from_db()
        self.assertGreater(self.onb.token_expires_at, timezone.now() + dt.timedelta(days=1))

        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'/api-hrm/employee-onboarding-form/by-token/{emailed}/').status_code, 200)

    def test_missing_or_expired_token_gets_new_one(self):
        res = self._post()
        first = res.data['data']['token']
        self.assertTrue(first)
        self.assertFalse(res.data['data']['reused'])

        OnboardingProcess.objects.filter(pk=self.onb.pk).update(token_expires_at=timezone.now() - dt.timedelta(minutes=1))
        res = self._post()
        self.assertNotEqual(res.data['data']['token'], first)
        self.assertFalse(res.data['data']['reused'])

    def test_force_rotates_token(self):
        first = self._post().data['data']['token']
        res = self._post(force=True)
        renewed = res.data['data']['token']
        self.assertNotEqual(renewed, first)
        self.assertFalse(res.data['data']['reused'])
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'/api-hrm/employee-onboarding-form/by-token/{first}/').status_code, 404)

    def test_self_update_link_is_replaced(self):
        old = self.onb.generate_employee_token()
        OnboardingProcess.objects.filter(pk=self.onb.pk).update(is_self_update=True)
        res = self._post()
        self.assertNotEqual(res.data['data']['token'], old)
        self.onb.refresh_from_db()
        self.assertFalse(self.onb.is_self_update)
