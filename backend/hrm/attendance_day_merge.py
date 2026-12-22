"""
Gộp chấm công trong 1 ngày.

Chấm qua app (EmployeeEvent attendance checkin_is_valid=True), máy chấm công / upload file, sửa tay là các
bản ghi riêng; 1 ngày công = giờ vào sớm nhất, giờ ra muộn nhất. Bảng Attendance cũ chỉ có 1 dòng / ngày
(unique nhân viên + ngày + ca) — engine bảng công đọc bảng này — nên dòng đó phải chứa giờ đã gộp, không
phải giờ của riêng 1 nguồn.
"""
import datetime as _dt

from django.db import transaction
from django.utils import timezone


def attendance_time(event, field):
    """Giờ vào/ra của 1 event attendance như replay đọc: data[field] (chuỗi) nếu có, không thì cột model."""
    raw = (event.data or {}).get(field)
    if raw:
        for fmt in ("%H:%M:%S", "%H:%M"):
            try:
                return _dt.datetime.strptime(str(raw), fmt).time()
            except ValueError:
                continue
    return getattr(event, field)


def merged_times(events, extra=()):
    """(giờ vào sớm nhất, giờ ra muộn nhất) của các event attendance + các cặp (vào, ra) thêm."""
    pairs = [(attendance_time(ev, "check_in"), attendance_time(ev, "check_out")) for ev in events]
    pairs.extend(extra)
    ins = [ci for ci, _ in pairs if ci]
    outs = [co for _, co in pairs if co]
    return (min(ins) if ins else None, max(outs) if outs else None)


def day_attendance_events(employee, event_date):
    from hrm.event_models import EmployeeEvent
    return EmployeeEvent.objects.filter(
        employee=employee, event_date=event_date, event_type=EmployeeEvent.EventType.ATTENDANCE,
    )


def refresh_legacy_attendance(employee, event_date, code_prefix="ATT-SYNC", notes=""):
    """Ghi dòng Attendance của ngày = giờ gộp mọi bản ghi chấm công của ngày.

    Ghi vào dòng đã có của ngày (do máy / upload / app tạo) — tạo dòng mới khi ngày đã có dòng sẽ trùng
    unique (nhân viên, ngày, ca) → IntegrityError. Ghi bằng bulk_* như máy chấm công / upload, không qua
    Attendance.save() (rule engine cũ cho trạng thái khác). Trả về dòng đó, hoặc None nếu ngày không có
    giờ nào và chưa có dòng.
    """
    from hrm.device_attendance_views import _attendance_status, _working_hours
    from hrm.models import Attendance

    check_in, check_out = merged_times(day_attendance_events(employee, event_date))
    status = _attendance_status(check_in, check_out)
    hours = _working_hours(event_date, check_in, check_out)
    with transaction.atomic():
        att = (
            Attendance.objects.select_for_update()
            .filter(employee=employee, attendance_date=event_date)
            .order_by("id")
            .first()
        )
        if att is None:
            if check_in is None and check_out is None:
                return None
            att = Attendance(
                attendance_code=f"{code_prefix}-{employee.employee_id}-{event_date.isoformat()}",
                employee=employee, attendance_date=event_date, check_in=check_in, check_out=check_out,
                status=status, shift_type="FULL_DAY", working_hours=hours, notes=notes,
            )
            Attendance.objects.bulk_create([att])
            if att.pk is None:  # DB không trả id sau bulk_create
                att = Attendance.objects.get(attendance_code=att.attendance_code)
            return att
        if (att.check_in, att.check_out, att.status) == (check_in, check_out, status):
            return att
        att.check_in = check_in
        att.check_out = check_out
        att.status = status
        att.working_hours = hours
        att.updated_at = timezone.now()
        Attendance.objects.bulk_update([att], ["check_in", "check_out", "status", "working_hours", "updated_at"])
        return att
