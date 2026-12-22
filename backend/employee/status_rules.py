"""Trạng thái làm việc ↔ Ngày nghỉ việc (end_date) — một nguồn duy nhất.

Nhân viên chuyển "Đã nghỉ" mà không có Ngày nghỉ việc thì hệ thống vẫn coi như đang làm (bảng công,
bảng lương, công lễ...). Hai hướng:

1. Bắt buộc có Ngày nghỉ việc khi trạng thái là "Đã nghỉ" ở mọi đường ghi trạng thái qua API: form
   Sửa / Tạo nhân viên (hrm/serializers.py), nút "Vô hiệu hoá" (EmployeeViewSet.deactivate), import
   Excel nhân sự (employee/import_serializers.py). Không kiểm trong Employee.save() để luồng nội bộ /
   dữ liệu cũ không bị vỡ.
2. Không cộng công lễ cho nhân viên đã nghỉ mà chưa có Ngày nghỉ việc
   (hrm/employee_work_utils.is_holiday_creditable).
"""

# Trạng thái bắt buộc phải có Ngày nghỉ việc khi lưu.
END_DATE_REQUIRED_STATUSES = frozenset({'INACTIVE'})

# Trạng thái coi là đã thôi việc.
LEFT_STATUSES = frozenset({'INACTIVE'})

END_DATE_REQUIRED_MESSAGE = (
    'Trạng thái "Đã nghỉ" bắt buộc phải có Ngày nghỉ việc. '
    'Vui lòng điền Ngày nghỉ việc (ngày đầu tiên nhân viên nghỉ) rồi lưu lại.'
)

DEACTIVATE_NEEDS_END_DATE_MESSAGE = (
    'Nhân viên chưa có Ngày nghỉ việc nên chưa vô hiệu hoá được. '
    'Vào "Sửa" để điền Ngày nghỉ việc trước, rồi bấm "Vô hiệu hoá" lại.'
)


def _norm(status) -> str:
    return str(status or '').strip().upper()


def end_date_missing(status, end_date) -> bool:
    """True nếu trạng thái `status` bắt buộc có Ngày nghỉ việc mà `end_date` đang trống."""
    return _norm(status) in END_DATE_REQUIRED_STATUSES and not end_date


def left_without_end_date(employee) -> bool:
    """Nhân viên đã nghỉ nhưng chưa có Ngày nghỉ việc (dữ liệu cũ, trước khi bắt buộc)."""
    return _norm(getattr(employee, 'employment_status', None)) in LEFT_STATUSES and not employee.end_date
