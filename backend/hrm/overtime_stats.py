"""
GET /api-hrm/dashboard/overtime-stats/?year=2026&legal_entity=<mã> — thống kê tăng ca cho tab
"Tăng ca" trên Dashboard.

Số liệu = giờ tăng ca ĐÃ DUYỆT, chỉ loại Tăng ca thật (is_overtime_event — không tính Công tác /
Làm thêm giờ… cũng lưu dưới event_type overtime), số giờ theo event_hours. Đây là giờ đăng ký đã
duyệt, KHÔNG phải giờ trả lương (bảng lương còn đối chiếu chấm công nên có thể thấp hơn).

Trả về: tổng giờ năm, số người có tăng ca, 12 tháng (giờ, số người, người nhiều nhất tháng, giờ
từng pháp nhân), top 10 người nhiều giờ nhất năm.

Chia theo pháp nhân = Employee.company_unit HIỆN TẠI của nhân viên (NV chưa gán → "Chưa có pháp
nhân"). `legal_entities` luôn tính trên toàn bộ dữ liệu năm (để FE hiện tổng từng pháp nhân);
`?legal_entity=<mã>` (hoặc NO_LEGAL_ENTITY) lọc phần còn lại.

Quyền: Admin / HCNS (is_hr) / người có cờ EmployeePermission.can_view_dashboard_overtime — có giờ
của từng người nên không mở cho mọi người xem Dashboard.
"""
import datetime as _dt
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from employee.models import CompanyUnit

from .event_models import EmployeeEvent
from .models import EmployeePermission, _is_hr

TOP_LIMIT = 10
OVERTIME_REG_TYPE = 'OVERTIME'
NO_LEGAL_ENTITY = '__NO_LEGAL_ENTITY__'
NO_LEGAL_ENTITY_NAME = 'Chưa có pháp nhân'


def is_overtime_event(event) -> bool:
    """Đơn Tăng ca thật — đơn cũ không có registration_type cũng tính là Tăng ca."""
    if getattr(event, 'event_type', None) != EmployeeEvent.EventType.OVERTIME:
        return False
    reg_type = str((event.data or {}).get('registration_type') or OVERTIME_REG_TYPE).upper()
    return reg_type == OVERTIME_REG_TYPE


def _num(value):
    if value in (None, ''):
        return None
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return None


def event_hours(event) -> float:
    d = event.data or {}
    for value in (d.get('overtime_hours'), d.get('hours'), d.get('total_hours'), event.overtime_hours):
        hours = _num(value)
        if hours:
            return hours
    return 0.0


def _can_view(user) -> bool:
    # Admin = staff / superuser (giống users.utils.get_user_role và DashboardAPIView)
    if user.is_staff or user.is_superuser:
        return True
    employee = getattr(user, 'employee', None)
    if employee is None:
        return False
    if _is_hr(employee):
        return True
    return EmployeePermission.objects.filter(employee=employee, can_view_dashboard_overtime=True).exists()


def _entity_code(employee) -> str:
    return employee.company_unit.code if employee.company_unit_id else NO_LEGAL_ENTITY


def _person(employee, hours):
    return {
        'employee_id': employee.id,
        'employee_code': employee.employee_id,
        'full_name': employee.full_name,
        'department': employee.department.name if employee.department_id else '',
        'legal_entity': employee.company_unit.code if employee.company_unit_id else '',
        'hours': round(hours, 2),
    }


def _legal_entities(entity_hours, entity_people) -> list:
    """Mọi pháp nhân đang hoạt động (kể cả 0 giờ) + pháp nhân đã ngừng còn giờ + "Chưa có pháp
    nhân" nếu có giờ — thứ tự cố định theo tên để FE giữ màu theo pháp nhân."""
    codes = [c for c in entity_hours if c != NO_LEGAL_ENTITY]
    units = CompanyUnit.objects.filter(Q(is_active=True) | Q(code__in=codes)).order_by('name')
    result = [{
        'code': unit.code,
        'name': unit.name,
        'total_hours': round(entity_hours.get(unit.code, 0.0), 2),
        'employee_count': len(entity_people.get(unit.code, ())),
    } for unit in units]
    if entity_hours.get(NO_LEGAL_ENTITY):
        result.append({
            'code': NO_LEGAL_ENTITY,
            'name': NO_LEGAL_ENTITY_NAME,
            'total_hours': round(entity_hours[NO_LEGAL_ENTITY], 2),
            'employee_count': len(entity_people[NO_LEGAL_ENTITY]),
        })
    return result


def overtime_stats(year: int, legal_entity: str = '') -> dict:
    """`legal_entity` = mã CompanyUnit (hoặc NO_LEGAL_ENTITY); rỗng = tất cả pháp nhân."""
    events = (
        EmployeeEvent.objects
        .filter(event_type=EmployeeEvent.EventType.OVERTIME, event_date__year=year, data__status='APPROVED')
        .select_related('employee', 'employee__department', 'employee__company_unit')
    )
    by_month = defaultdict(lambda: defaultdict(float))          # tháng -> employee_id -> giờ
    by_month_entity = defaultdict(lambda: defaultdict(float))   # tháng -> pháp nhân -> giờ
    by_employee = defaultdict(float)
    entity_hours = defaultdict(float)
    entity_people = defaultdict(set)
    employees = {}
    for ev in events:
        if not is_overtime_event(ev):
            continue
        hours = event_hours(ev)
        if hours <= 0:
            continue
        entity = _entity_code(ev.employee)
        entity_hours[entity] += hours
        entity_people[entity].add(ev.employee_id)
        if legal_entity and entity != legal_entity:
            continue
        employees[ev.employee_id] = ev.employee
        by_month[ev.event_date.month][ev.employee_id] += hours
        by_month_entity[ev.event_date.month][entity] += hours
        by_employee[ev.employee_id] += hours

    months = []
    for month in range(1, 13):
        people = by_month.get(month, {})
        top_id = max(people, key=people.get) if people else None
        months.append({
            'month': month,
            'hours': round(sum(people.values()), 2),
            'employee_count': len(people),
            'top': _person(employees[top_id], people[top_id]) if top_id else None,
            'by_legal_entity': {code: round(h, 2) for code, h in by_month_entity.get(month, {}).items()},
        })

    ranked = sorted(by_employee.items(), key=lambda kv: (-kv[1], employees[kv[0]].employee_id or ''))
    return {
        'year': year,
        'legal_entity': legal_entity or None,
        'legal_entities': _legal_entities(entity_hours, entity_people),
        'total_hours': round(sum(by_employee.values()), 2),
        'employee_count': len(by_employee),
        'months': months,
        'top_employees': [_person(employees[eid], hours) for eid, hours in ranked[:TOP_LIMIT]],
    }


class OvertimeStatsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _can_view(request.user):
            return Response({'error': 'Bạn không có quyền xem thống kê tăng ca'},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            year = int(request.query_params.get('year') or _dt.date.today().year)
        except (TypeError, ValueError):
            return Response({'error': 'Năm không hợp lệ'}, status=status.HTTP_400_BAD_REQUEST)
        if not 2000 <= year <= 2100:
            return Response({'error': 'Năm không hợp lệ'}, status=status.HTTP_400_BAD_REQUEST)
        legal_entity = (request.query_params.get('legal_entity') or '').strip()
        if legal_entity and legal_entity != NO_LEGAL_ENTITY:
            unit = CompanyUnit.objects.filter(Q(code__iexact=legal_entity) | Q(name__iexact=legal_entity)).first()
            if unit is None:
                return Response({'error': 'Pháp nhân không hợp lệ'}, status=status.HTTP_400_BAD_REQUEST)
            legal_entity = unit.code
        return Response(overtime_stats(year, legal_entity))
