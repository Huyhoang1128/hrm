"""
Tính lại số phép năm còn lại (Employee.annual_leave_balance) từ dữ liệu gốc — xem hrm/annual_leave.py.

Mặc định CHỈ IN so sánh (dry-run), không ghi gì. Thêm --apply để ghi.

    python manage.py recompute_annual_leave_balance                 # năm hiện tại, mọi nhân viên, dry-run
    python manage.py recompute_annual_leave_balance --year 2026 --employee NV00001 --employee NV00002
    python manage.py recompute_annual_leave_balance --apply         # GHI số dư đúng

Số dư đúng năm Y = số phép năm (cấu hình công ty) − phép đã dùng trong Y (đơn Nghỉ phép tháng APPROVED).
"""
from collections import Counter
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from employee.models import Employee
from hrm.annual_leave import compute_annual_leave_balance


def _bucket(diff: Decimal) -> str:
    d = abs(diff)
    if d <= 1:
        return '0 < |lệch| ≤ 1'
    if d <= 12:
        return '1 < |lệch| ≤ 12'
    if d <= 100:
        return '12 < |lệch| ≤ 100'
    if d <= 1000:
        return '100 < |lệch| ≤ 1000'
    return '|lệch| > 1000'


class Command(BaseCommand):
    help = 'Tính lại số phép năm còn lại từ đơn nghỉ phép đã duyệt (mặc định dry-run, --apply để ghi).'

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, default=None, help='Năm cần tính (mặc định: năm hiện tại).')
        parser.add_argument('--employee', action='append', default=[], help='Mã nhân viên (lặp được).')
        parser.add_argument('--apply', action='store_true', help='GHI số dư đúng vào DB (mặc định chỉ in).')
        parser.add_argument('--examples', type=int, default=10, help='Số ví dụ lệch nhiều nhất in ra.')

    def handle(self, *args, **opts):
        year = opts['year'] or timezone.localdate().year
        employees = Employee.objects.order_by('employee_id')
        if opts['employee']:
            employees = employees.filter(employee_id__in=opts['employee'])

        rows, buckets = [], Counter()
        for employee in employees.iterator():
            current = Decimal(employee.annual_leave_balance)
            correct = compute_annual_leave_balance(employee, year)
            diff = current - correct
            if diff == 0 and employee.annual_leave_balance_year == year:
                buckets['khớp'] += 1
                continue
            buckets[_bucket(diff) if diff else 'chỉ lệch năm'] += 1
            rows.append((employee, current, correct, diff))
            self.stdout.write(
                f'DIFF {employee.employee_id} hien_tai={current} (nam {employee.annual_leave_balance_year}) '
                f'dung={correct} (nam {year}) lech={diff}'
            )

        self.stdout.write(f'SUMMARY nam={year} tong_nv={sum(buckets.values())} lech={len(rows)} {dict(buckets)}')
        for employee, current, correct, diff in sorted(rows, key=lambda r: r[3])[:opts['examples']]:
            self.stdout.write(f'EXAMPLE {employee.employee_id} {employee.full_name}: '
                              f'hien_tai={current} dung={correct} lech={diff}')

        if not opts['apply']:
            self.stdout.write('DRY-RUN: không ghi gì. Thêm --apply để ghi số dư đúng.')
            return
        with transaction.atomic():
            for employee, _current, correct, _diff in rows:
                Employee.objects.filter(pk=employee.pk).update(
                    annual_leave_balance=correct, annual_leave_balance_year=year,
                )
        self.stdout.write(f'APPLIED đã ghi {len(rows)} nhân viên.')
