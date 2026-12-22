import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from employee.models import Employee

from .models import Conversation, ConversationMember
from .user_sync import ensure_chat_user

logger = logging.getLogger(__name__)


def add_user_to_public_channels(auth_user_id):
    User = get_user_model()
    auth_user = User.objects.filter(id=auth_user_id, is_active=True).first()
    if not auth_user:
        return

    # Tạo / đồng bộ tài khoản chat theo username đăng nhập, không vấp trùng tên (chat/user_sync.py).
    chat_user = ensure_chat_user(auth_user)

    public_channels = Conversation.objects.filter(
        org=chat_user.org,
        type=Conversation.Type.PUBLIC,
        archived_at__isnull=True,
    )
    for channel in public_channels:
        membership, created = ConversationMember.objects.get_or_create(
            conversation=channel,
            user=chat_user,
            defaults={'role': ConversationMember.Role.MEMBER},
        )
        if not created and membership.left_at is not None:
            membership.left_at = None
            membership.save(update_fields=['left_at'])


def _safe_add_user_to_public_channels(auth_user_id):
    """Chạy SAU khi transaction đã commit — User/Employee đã lưu xong. Lỗi chat ở đây không được
    nổi lên request (trước đây làm "Tạo onboarding" báo thất bại dù nhân viên đã được tạo)."""
    try:
        add_user_to_public_channels(auth_user_id)
    except Exception:
        logger.exception('Không đồng bộ được tài khoản chat cho auth_user %s', auth_user_id)


@receiver(post_save, sender=get_user_model(), dispatch_uid='chat_add_user_to_public_channels')
def sync_new_user_to_public_channels(sender, instance, **kwargs):
    if instance.is_active:
        # Onboarding may create/update related records in the same transaction.
        transaction.on_commit(lambda: _safe_add_user_to_public_channels(instance.id))


@receiver(post_save, sender=Employee, dispatch_uid='chat_add_new_employee_to_public_channels')
def sync_new_employee_to_public_channels(sender, instance, created, **kwargs):
    """Onboarding hook: add a newly-created employee to every public channel."""
    if created and instance.user_id and instance.user.is_active:
        transaction.on_commit(lambda: _safe_add_user_to_public_channels(instance.user_id))
