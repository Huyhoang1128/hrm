# -*- coding: utf-8 -*-
"""
POST /api-hrm/users/token/refresh/ — web HRM gia hạn access token khi gặp 401. Thiếu route này (404) thì hết hạn
access token là bị đẩy ra trang đăng nhập. Frontend chỉ xoá token + về trang đăng nhập khi refresh trả 401/403,
nên refresh token hỏng / tài khoản bị khoá phải ra 401.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

LOGIN = '/api-hrm/users/token/'
REFRESH = '/api-hrm/users/token/refresh/'
PROFILE = '/api/users/profile/'


class HRMTokenRefreshTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='NV90001', password='mat-khau-2026', email='nv@example.com')
        self.client = APIClient()
        res = self.client.post(LOGIN, {'username': 'NV90001', 'password': 'mat-khau-2026'}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.refresh = res.json()['refresh']

    def test_refresh_gives_a_working_access_token(self):
        res = self.client.post(REFRESH, {'refresh': self.refresh}, format='json')
        self.assertEqual(res.status_code, 200)
        access = res.json()['access']
        self.assertEqual(str(AccessToken(access)['user_id']), str(self.user.pk))
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(self.client.get(PROFILE).status_code, 200)

    def test_expired_access_then_refresh(self):
        """Đúng luồng web: access hết hạn → 401 → refresh → gọi lại được."""
        expired = AccessToken.for_user(self.user)
        expired.set_exp(lifetime=-timedelta(seconds=1))
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {expired}')
        self.assertEqual(self.client.get(PROFILE).status_code, 401)
        self.client.credentials()
        access = self.client.post(REFRESH, {'refresh': self.refresh}, format='json').json()['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(self.client.get(PROFILE).status_code, 200)

    def test_bad_refresh_is_401_so_frontend_logs_out(self):
        self.assertEqual(self.client.post(REFRESH, {'refresh': 'khong-hop-le'}, format='json').status_code, 401)

    def test_locked_account_cannot_refresh(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        self.assertEqual(self.client.post(REFRESH, {'refresh': self.refresh}, format='json').status_code, 401)

    def test_old_path_unchanged(self):
        self.assertEqual(
            self.client.post('/api/users/token/refresh/', {'refresh': self.refresh}, format='json').status_code, 200)
