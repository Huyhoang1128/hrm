"""
Đồng bộ lại bảng Attendance cũ (màn "Chi tiết chấm công ngày") theo giờ gộp các bản ghi chấm công trong ngày.

Ngày chấm lẫn app + máy chấm công trước bản sửa gộp: luồng app ghi đè dòng Attendance bằng riêng giờ app
→ "Thiếu giờ ra" dù máy đã có giờ ra. Lệnh chỉ xét các ngày có >= 2 bản ghi chấm công, in giờ Attendance
hiện tại -> giờ gộp. Mặc định chỉ xem; thêm --apply mới ghi.

Usage:
  python manage.py resync_legacy_attendance 2026-10-01 2026-11-30 [--employee NV00001] [--apply]
"""
import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from hrm.attendance_day_merge import day_attendance_events, merged_times, refresh_legacy_attendance
from hrm.event_models import EmployeeEvent
from hrm.models import Attendance


def _fmt(t):
    return t.strftime("%H:%M:%S") if t else "—"


class Command(BaseCommand):
    help = "Đồng bộ lại bảng Attendance cũ theo giờ gộp app + máy chấm công (mặc định chỉ xem)"

    def add_arguments(self, parser):
        parser.add_argument("date_from", type=str, help="YYYY-MM-DD")
        parser.add_argument("date_to", type=str, help="YYYY-MM-DD")
        parser.add_argument("--employee", type=str, default=None, help="Mã nhân viên")
        parser.add_argument("--apply", action="store_true", help="Ghi DB (mặc định chỉ in danh sách sẽ sửa)")

    def handle(self, *args, **opts):
        try:
            date_from = datetime.date.fromisoformat(opts["date_from"])
            date_to = datetime.date.fromisoformat(opts["date_to"])
        except ValueError as exc:
            raise CommandError(f"Ngày không hợp lệ: {exc}")

        events = EmployeeEvent.objects.filter(
            event_type=EmployeeEvent.EventType.ATTENDANCE, event_date__range=(date_from, date_to),
        )
        if opts["employee"]:
            events = events.filter(employee__employee_id=opts["employee"])
        days = (
            events.values("employee_id", "event_date")
            .annotate(n=Count("id"))
            .filter(n__gte=2)
            .order_by("event_date", "employee_id")
        )

        changed = 0
        for row in days:
            day = row["event_date"]
            day_events = list(day_attendance_events(row["employee_id"], day).select_related("employee"))
            employee = day_events[0].employee
            check_in, check_out = merged_times(day_events)
            att = Attendance.objects.filter(employee=employee, attendance_date=day).order_by("id").first()
            current = (att.check_in, att.check_out) if att else (None, None)
            if current == (check_in, check_out):
                continue
            changed += 1
            self.stdout.write(
                f"{employee.employee_id} {day}: Attendance {_fmt(current[0])}–{_fmt(current[1])}"
                f" -> {_fmt(check_in)}–{_fmt(check_out)} ({row['n']} bản ghi chấm công)"
            )
            if opts["apply"]:
                refresh_legacy_attendance(employee, day)

        verb = "Đã sửa" if opts["apply"] else "Sẽ sửa (chạy lại với --apply để ghi)"
        self.stdout.write(self.style.SUCCESS(f"{verb}: {changed} ngày"))
