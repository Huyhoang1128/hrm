"""
Số ngày phép năm còn lại (Employee.annual_leave_balance / annual_leave_balance_year).

  số dư năm Y = số phép năm (CompanyConfig.annual_leave_days_per_year, mặc định 12)
              − phép đã dùng năm Y: đơn "Nghỉ phép tháng" (giải trình LEAVE) đang APPROVED có ngày thuộc Y —
                1 ngày, nửa ngày 0,5; thứ 7 tuần 2/4 nghỉ chiều tối đa 0,5 (khớp engine: main_api
                _cap_saturday_half_day).

Tính lại từ dữ liệu gốc mỗi lần (không lấy số dư đã lưu làm điểm xuất phát) → chạy bao nhiêu lần cũng cùng kết quả.

Chỉ refresh_annual_leave_balance() ghi số dư: tự gọi khi đơn nghỉ phép đổi trạng thái (signal ở hrm/apps.py, duyệt
hàng loạt ở taodon_views) và lệnh recompute_annual_leave_balance. replay_month KHÔNG đọc/ghi số dư — trước đây nó
lấy số đã lưu, trừ phép của tháng rồi lưu lại nên mỗi lần mở lịch / duyệt đơn lại trừ thêm một lượt.
"""
import datetime as _dt
import logging
from decimal import Decimal

logger = logging.getLogger(__name__)

DEFAULT_ANNUAL_LEAVE_DAYS = 12
LEAVE = 'LEAVE'


def annual_leave_days_per_year() -> int:
    from hrm.models import CompanyConfig
    config = CompanyConfig.objects.filter(is_active=True).order_by('-effective_from').first()
    return config.annual_leave_days_per_year if config else DEFAULT_ANNUAL_LEAVE_DAYS


def _saturday_morning_only(employee, day, resolver) -> bool:
    """Thứ 7 tuần 2/4 mà nhân viên không làm chiều (cờ nhân viên / lịch phòng ban của ngày đó)."""
    if day.weekday() != 5 or (day.day - 1) // 7 + 1 not in (2, 4):
        return False
    return not resolver.saturday_afternoon_workday(employee, day)


def annual_leave_used(employee, year: int) -> Decimal:
    """Số ngày phép đã dùng trong `year` — đơn Nghỉ phép tháng đang APPROVED."""
    from employee.schedule import ScheduleResolver
    from hrm.event_models import EmployeeEvent
    rows = EmployeeEvent.objects.filter(
        employee=employee,
        event_type=EmployeeEvent.EventType.EXPLANATION,
        data__explanation_type=LEAVE,
        data__status='APPROVED',
        event_date__year=year,
    ).values_list('event_date', 'data')
    resolver = None
    used = Decimal('0')
    for event_date, data in rows:
        days = Decimal('0.5') if (data or {}).get('expected_status') == 'HALF_DAY' else Decimal('1')
        if days > Decimal('0.5') and event_date.weekday() == 5:
            resolver = resolver or ScheduleResolver()
            if _saturday_morning_only(employee, event_date, resolver):
                days = Decimal('0.5')
        used += days
    return used


def compute_annual_leave_balance(employee, year: int) -> Decimal:
    return (Decimal(annual_leave_days_per_year()) - annual_leave_used(employee, year)).quantize(Decimal('0.01'))


def refresh_annual_leave_balance(employee, year: int) -> Decimal:
    """Tính lại và GHI số dư năm `year` (chỉ gọi từ thao tác ghi, không gọi khi xem)."""
    from employee.models import Employee
    balance = compute_annual_leave_balance(employee, year)
    Employee.objects.filter(pk=employee.pk).update(annual_leave_balance=balance, annual_leave_balance_year=year)
    return balance


def schedule_refresh(employee_id, year):
    """Tính lại số phép sau khi giao dịch hiện tại commit. Lỗi không được làm hỏng thao tác duyệt đơn — chỉ ghi log."""
    from django.db import transaction

    def _run():
        try:
            from employee.models import Employee
            employee = Employee.objects.filter(pk=employee_id).first()
            if employee is not None:
                refresh_annual_leave_balance(employee, year)
        except Exception:  # noqa: BLE001
            logger.exception('[phép năm] Không tính lại được số phép employee_id=%s năm %s', employee_id, year)

    transaction.on_commit(_run)


def on_leave_event_changed(sender, instance, **kwargs):
    """Signal post_save / post_delete EmployeeEvent: đơn Nghỉ phép tháng tạo / duyệt / từ chối / huỷ / xoá."""
    if getattr(instance, 'event_type', None) != 'explanation':
        return
    if (instance.data or {}).get('explanation_type') != LEAVE or not instance.event_date:
        return
    event_date = instance.event_date
    if isinstance(event_date, str):
        try:
            event_date = _dt.date.fromisoformat(event_date[:10])
        except ValueError:
            return
    schedule_refresh(instance.employee_id, event_date.year)
