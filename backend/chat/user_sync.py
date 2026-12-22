"""
Tài khoản chat (ChatUser) đi theo tài khoản đăng nhập: username chat = username đăng nhập.

Lỗi cũ: đổi mã nhân viên (User.username đổi theo) nhưng ChatUser vẫn giữ mã cũ. Bộ sinh mã chỉ
nhìn Employee/User nên cấp lại mã cũ cho người mới → tạo ChatUser trùng unique (IntegrityError):
tạo onboarding báo lỗi dù nhân viên đã lưu, và mở Chat cũng vấp lỗi này.

ensure_chat_user():
- đã có tài khoản chat mà username lệch tài khoản đăng nhập → đổi theo (nếu tên đó đang trống)
- username đang bị một tài khoản chat KHÁC giữ mà tài khoản đó đã đổi mã → trả tên cũ về đúng
  mã hiện tại của nó trước
- vẫn trùng (hiếm) → tạo với hậu tố id, không bao giờ ném IntegrityError
"""
import logging

from django.db import transaction

from users.utils import get_user_display_name

from .models import ChatUser, Organization, UsernameHistory

logger = logging.getLogger(__name__)


def _display_name(auth_user):
    employee = getattr(auth_user, 'employee', None)
    return (employee.full_name if employee else '') or get_user_display_name(auth_user)


def _release_username(username, auth_user):
    """Giải phóng `username` cho `auth_user` nếu đang bị một tài khoản chat cũ giữ.
    Trả True nếu tên đang trống (hoặc vừa được giải phóng)."""
    holder = ChatUser.objects.filter(username=username).exclude(auth_user=auth_user).first()
    if holder is None:
        return True
    if holder.auth_user_id is None:
        return False  # hồ sơ chat cũ chưa gắn tài khoản — nhánh "dùng lại" xử lý
    current = holder.auth_user.username
    if current and current != username and not ChatUser.objects.filter(username=current).exists():
        logger.warning('Chat username "%s" của auth_user %s đổi thành "%s" theo mã hiện tại',
                       username, holder.auth_user_id, current)
        holder.username = current
        holder.save(update_fields=['username'])
        UsernameHistory.objects.create(user=holder, username=current)
        return True
    return False


@transaction.atomic
def ensure_chat_user(auth_user):
    """Lấy / tạo tài khoản chat của `auth_user`, đồng bộ username, tên hiển thị, email."""
    org, _ = Organization.objects.get_or_create(name='Default Organization')
    display_name = _display_name(auth_user)
    email = auth_user.email or ''

    chat_user = ChatUser.objects.filter(auth_user=auth_user).first()
    if chat_user is not None:
        fields = []
        if chat_user.username != auth_user.username and _release_username(auth_user.username, auth_user):
            chat_user.username = auth_user.username
            UsernameHistory.objects.create(user=chat_user, username=auth_user.username)
            fields.append('username')
        if chat_user.display_name != display_name:
            chat_user.display_name = display_name
            fields.append('display_name')
        if chat_user.email != email:
            chat_user.email = email
            fields.append('email')
        if fields:
            chat_user.save(update_fields=fields)
        return chat_user

    # Dùng lại hồ sơ chat cũ tạo trước khi có liên kết auth_user.
    legacy = ChatUser.objects.filter(username=auth_user.username, auth_user__isnull=True).first()
    if legacy is not None:
        legacy.auth_user = auth_user
        legacy.org = org
        legacy.display_name = display_name
        legacy.email = email
        legacy.status = ChatUser.Status.ACTIVE
        legacy.save(update_fields=['auth_user', 'org', 'display_name', 'email', 'status'])
        return legacy

    username = auth_user.username
    if not _release_username(username, auth_user):
        username = f'{auth_user.username}-{auth_user.id}'
        logger.warning('Chat username "%s" đã có người dùng — tạo với "%s"', auth_user.username, username)
    chat_user = ChatUser.objects.create(
        auth_user=auth_user, org=org, username=username,
        display_name=display_name, email=email, status=ChatUser.Status.ACTIVE,
    )
    UsernameHistory.objects.create(user=chat_user, username=chat_user.username)
    return chat_user
