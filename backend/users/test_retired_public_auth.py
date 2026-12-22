# -*- coding: utf-8 -*-
"""
API công khai cũ đã gỡ — users/views.RetiredPublicAuthView.

/api/users/register/ (AllowAny) cho bất kỳ ai tự tạo tài khoản và nhận ngay access/refresh token → vào được mọi
API chỉ yêu cầu đăng nhập. Luồng OTP (forgot-password / verify-otp / reset-password) cũng đã gỡ. Cả 4 đường dẫn
nay trả 410 cho mọi method, không cấp token, không tạo / đổi gì.
"""
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

RETIRED = ('/api/users/register/', '/api/users/forgot-password/', '/api/users/verify-otp/',
           '/api/users/reset-password/')


class RetiredPublicAuthTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='0912345678', password='Mat-Khau-Cu-2026',
                                                   email='admin@example.com')
        self.client = APIClient()

    def test_self_registration_closed(self):
        res = self.client.post('/api/users/register/',
                               {'username': 'khach', 'email': 'k@example.com', 'password': 'Abc-12345-xyz'},
                               format='json')
        self.assertEqual(res.status_code, 410)
        self.assertFalse(User.objects.filter(username='khach').exists())
        body = res.json()
        self.assertNotIn('tokens', body)
        self.assertNotIn('access', str(body))

    def test_otp_flow_gives_no_token_and_changes_nothing(self):
        res = self.client.post('/api/users/verify-otp/', {'phone_number': self.admin.username, 'otp_code': '8888'},
                               format='json')
        self.assertEqual(res.status_code, 410)
        self.assertNotIn('reset_token', res.json())
        self.assertEqual(self.client.post('/api/users/forgot-password/', {'phone_number': self.admin.username},
                                          format='json').status_code, 410)
        session = self.client.session
        session[f'reset_token_{self.admin.username}'] = 'tok-123'
        session.save()
        res = self.client.post('/api/users/reset-password/', {'reset_token': 'tok-123', 'new_password': 'Moi-12345-xyz'},
                               format='json')
        self.assertEqual(res.status_code, 410)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('Mat-Khau-Cu-2026'))

    def test_every_method_and_even_with_a_valid_token(self):
        self.client.force_authenticate(self.admin)
        for url in RETIRED:
            for method in ('get', 'post', 'put', 'patch', 'delete'):
                self.assertEqual(getattr(self.client, method)(url).status_code, 410, (method, url))

    def test_public_info_no_longer_lists_registration(self):
        res = self.client.get('/api/users/info/')
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('register', str(res.json()))

    def test_real_login_still_works(self):
        res = self.client.post('/api-hrm/users/token/', {'username': self.admin.username, 'password': 'Mat-Khau-Cu-2026'},
                               format='json')
        self.assertEqual(res.status_code, 200)
        self.assertIn('access', res.json())
