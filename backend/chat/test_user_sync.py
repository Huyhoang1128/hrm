"""Tài khoản chat đi theo username đăng nhập (chat/user_sync.py): đổi mã nhân viên rồi mã cũ được cấp
lại cho người mới thì tạo chat không trùng unique, và lỗi chat không làm hỏng việc lưu User/Employee."""
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from chat.models import ChatUser, Organization
from chat.signals import add_user_to_public_channels
from chat.user_sync import ensure_chat_user


class ChatUserSyncTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Default Organization')

    def _old_employee_renamed(self):
        """Người cũ: chat tạo khi còn mã NV90801, sau đó tài khoản đăng nhập đổi sang NV90899
        (đổi bằng update() nên không chạy signal)."""
        old = User.objects.create_user(username='NV90801', password='x')
        ensure_chat_user(old)
        User.objects.filter(pk=old.pk).update(username='NV90899')
        old.refresh_from_db()
        return old

    def test_reused_code_frees_stale_chat_username(self):
        old = self._old_employee_renamed()
        self.assertEqual(ChatUser.objects.get(auth_user=old).username, 'NV90801')

        with self.captureOnCommitCallbacks(execute=True):
            new = User.objects.create_user(username='NV90801', password='x')
        self.assertEqual(ChatUser.objects.get(auth_user=new).username, 'NV90801')
        self.assertEqual(ChatUser.objects.get(auth_user=old).username, 'NV90899')

    def test_existing_chat_follows_login_rename(self):
        user = User.objects.create_user(username='NV90802', password='x')
        ensure_chat_user(user)
        user.username = 'NV90898'
        user.save()
        self.assertEqual(ensure_chat_user(user).username, 'NV90898')

    def test_unresolvable_clash_gets_suffix_instead_of_error(self):
        # "NV90803" bị chat của người cũ giữ, mà mã hiện tại của người đó ("NV90897") cũng đã bị một
        # hồ sơ chat khác chiếm → không trả tên được, tạo với hậu tố thay vì lỗi.
        other = User.objects.create_user(username='NV90897', password='x')
        ChatUser.objects.create(auth_user=other, org=self.org, username='NV90803')
        ChatUser.objects.create(org=self.org, username='NV90897')
        new = User.objects.create_user(username='NV90803', password='x')
        chat = ensure_chat_user(new)
        self.assertEqual(chat.username, f'NV90803-{new.id}')
        self.assertEqual(ChatUser.objects.get(auth_user=other).username, 'NV90803')

    def test_signal_never_raises_after_commit(self):
        with patch('chat.signals.add_user_to_public_channels', side_effect=RuntimeError('boom')):
            with self.captureOnCommitCallbacks(execute=True):
                User.objects.create_user(username='NV90804', password='x')
        self.assertTrue(User.objects.filter(username='NV90804').exists())

    def test_add_user_to_public_channels_still_works(self):
        user = User.objects.create_user(username='NV90805', password='x')
        add_user_to_public_channels(user.id)
        self.assertEqual(ChatUser.objects.get(auth_user=user).username, 'NV90805')
