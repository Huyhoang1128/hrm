"""Các lỗi nhỏ ở lịch sử import chấm công, báo cáo vi phạm và tạo đơn giải trình / nghỉ phép.

1. GET /api-hrm/attendance-import-logs/ trả 500 (serializer đòi trường `success` mà model không có).
2. Tham số id / năm sai kiểu ở báo cáo vi phạm trả 500 thay vì 400.
3. Đơn nghỉ phép tháng cùng buổi tạo được 2 lần.
4. Giải trình đi muộn / về sớm / quên chấm công cho ngày chưa tới vẫn được nhận.
"""
import datetime as dt

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from employee.models import Department, Employee
from hrm.event_models import EmployeeEvent
from hrm.models import AttendanceImportLog


def _weekday_ahead(days):
    d = timezone.localdate() + dt.timedelta(days=days)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


class _AdminCase(APITestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(username="kt-admin", password="x")
        self.admin = Employee.objects.create(user=self.admin_user, employee_id="NV00101", full_name="Admin test")
        self.dept = Department.objects.create(name="Phòng kiểm thử", code="KT_TEST")
        self.emp = Employee.objects.create(
            user=User.objects.create_user(username="kt-nv", password="x"),
            employee_id="NV00102", full_name="NV kiểm thử", department=self.dept,
        )
        self.client.force_authenticate(self.admin_user)


def _rows(response):
    data = response.data
    return data["results"] if isinstance(data, dict) and "results" in data else data


class AttendanceImportLogListTests(_AdminCase):
    def setUp(self):
        super().setUp()
        self.ok = AttendanceImportLog.objects.create(
            import_code="IMP-KT-OK", file_name="cc.xlsx", file_size=10, total_records=3,
            imported_records=3, imported_by=self.admin, completed_at=timezone.now())
        self.bad = AttendanceImportLog.objects.create(
            import_code="IMP-KT-BAD", file_name="loi.xlsx", file_size=10, error_log="Traceback…")
        self.pending = AttendanceImportLog.objects.create(
            import_code="IMP-KT-PEND", file_name="dang.xlsx", file_size=10)

    def test_list_returns_model_fields(self):
        r = self.client.get("/api-hrm/attendance-import-logs/")
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.content[:500])
        by_code = {row["import_code"]: row for row in _rows(r)}
        self.assertEqual(by_code["IMP-KT-OK"]["imported_by_name"], "Admin test")
        self.assertEqual(by_code["IMP-KT-OK"]["imported_records"], 3)
        self.assertEqual(
            {c: by_code[c]["status"] for c in by_code},
            {"IMP-KT-OK": "success", "IMP-KT-BAD": "failed", "IMP-KT-PEND": "pending"},
        )
        self.assertTrue(by_code["IMP-KT-BAD"]["has_error"])
        self.assertFalse(by_code["IMP-KT-OK"]["has_error"])

    def test_retrieve_and_status_filter(self):
        self.assertEqual(self.client.get(f"/api-hrm/attendance-import-logs/{self.ok.id}/").status_code, 200)

        def codes(flt):
            r = self.client.get("/api-hrm/attendance-import-logs/", {"status": flt})
            self.assertEqual(r.status_code, 200)
            return {row["import_code"] for row in _rows(r)}

        self.assertEqual(codes("success"), {"IMP-KT-OK"})
        self.assertEqual(codes("failed"), {"IMP-KT-BAD"})
        self.assertEqual(codes("pending"), {"IMP-KT-PEND"})

    def test_stats_and_details(self):
        r = self.client.get("/api-hrm/attendance-import-logs/stats/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data["successful_imports"], r.data["failed_imports"], r.data["pending_imports"]),
                         (1, 1, 1))
        r = self.client.get(f"/api-hrm/attendance-import-logs/{self.ok.id}/details/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data["import_log"]["has_error"])


class ViolationReportBadParamsTests(_AdminCase):
    def test_violation_report_bad_year_month_department(self):
        for params in ({"year": 0, "month": 11}, {"year": 99999, "month": 11}, {"year": "abc", "month": 11},
                       {"year": 2026, "month": 13}, {"year": 2026, "month": 0},
                       {"year": 2026, "month": 11, "department_id": "abc"}):
            r = self.client.get("/api-hrm/violation-report/", params)
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, (params, r.content[:300]))

    def test_penalty_override_non_numeric_employee(self):
        r = self.client.post("/api-hrm/violation-report/penalty-override/", {
            "employee_id": "abc", "event_date": "2026-11-03", "violation_code": "NO_REQUEST",
            "reason": "x", "action": "waive",
        }, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, r.content[:300])


class LeaveOverlapTests(_AdminCase):
    URL = "/api-hrm/monthly-leave-requests/"

    def setUp(self):
        super().setUp()
        self.day = _weekday_ahead(14)

    def _leave(self, day=None, expected="ABSENT", period="", end=None, employee=None):
        payload = {
            "employee_id": (employee or self.emp).id, "attendance_date": (day or self.day).isoformat(),
            "original_status": "ABSENT", "expected_status": expected, "half_day_period": period,
            "reason": "Việc riêng",
        }
        if end:
            payload["end_date"] = end.isoformat()
        return self.client.post(self.URL, payload, format="json")

    def test_full_day_twice_blocked_with_existing_code(self):
        first = self._leave()
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.content[:500])
        second = self._leave()
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        msg = str(second.data)
        self.assertIn("đã có đơn nghỉ phép cả ngày", msg)
        ev = EmployeeEvent.objects.get(employee=self.emp, event_date=self.day)
        self.assertIn(ev.data["request_code"], msg)
        # Nửa ngày cũng đụng đơn cả ngày.
        self.assertEqual(self._leave(expected="HALF_DAY", period="AFTERNOON").status_code, 400)

    def test_half_days_other_half_allowed(self):
        self.assertEqual(self._leave(expected="HALF_DAY", period="MORNING").status_code, 201)
        again = self._leave(expected="HALF_DAY", period="MORNING")
        self.assertEqual(again.status_code, 400)
        self.assertIn("chỉ tạo thêm được nửa ngày còn lại", str(again.data))
        self.assertEqual(self._leave().status_code, 400)  # cả ngày đụng buổi sáng
        self.assertEqual(self._leave(expected="HALF_DAY", period="AFTERNOON").status_code, 201)
        self.assertEqual(self._leave(expected="HALF_DAY", period="AFTERNOON").status_code, 400)

    def test_multi_day_overlap(self):
        self.assertEqual(self._leave(expected="HALF_DAY", period="AFTERNOON").status_code, 201)
        start = self.day - dt.timedelta(days=2)
        r = self._leave(day=start, end=self.day + dt.timedelta(days=1))
        self.assertEqual(r.status_code, 400)
        self.assertIn(f"{self.day:%d/%m/%Y}", str(r.data))
        # Khoảng sau đó, không đụng -> được.
        later = self.day + dt.timedelta(days=7)
        self.assertEqual(self._leave(day=later, end=later + dt.timedelta(days=2)).status_code, 201)
        # Đơn 1 ngày rơi vào giữa khoảng nhiều ngày đã tạo -> chặn.
        mid = self._leave(day=later + dt.timedelta(days=1))
        self.assertEqual(mid.status_code, 400)
        self.assertIn("đã có đơn nghỉ phép cả ngày", str(mid.data))

    def test_rejected_or_cancelled_or_other_employee_do_not_block(self):
        for st in ("REJECTED", "CANCELLED"):
            EmployeeEvent.objects.create(
                employee=self.emp, event_date=self.day, event_type=EmployeeEvent.EventType.EXPLANATION,
                data={"explanation_type": "LEAVE", "expected_status": "ABSENT", "status": st,
                      "request_code": f"NPM-OLD-{st}"})
        other = Employee.objects.create(user=User.objects.create_user(username="kt-nv2", password="x"),
                                        employee_id="NV00103", full_name="NV khác", department=self.dept)
        self.assertEqual(self._leave(employee=other).status_code, 201)
        self.assertEqual(self._leave().status_code, 201)


class FutureExplanationTests(_AdminCase):
    URL = "/api-hrm/attendance-explanations/"

    def _post(self, explanation_type, day, **extra):
        payload = {
            "employee_id": self.emp.id, "attendance_date": day.isoformat(),
            "original_status": "LATE", "expected_status": "PRESENT",
            "explanation_type": explanation_type, "reason": "Kẹt xe", **extra,
        }
        return self.client.post(self.URL, payload, format="json")

    def test_after_the_fact_types_blocked_for_future(self):
        future = timezone.localdate() + dt.timedelta(days=5)
        for t, extra in (("LATE", {}), ("EARLY_LEAVE", {}), ("LATE_EARLY", {}), ("INCOMPLETE_ATTENDANCE", {}),
                         ("MACHINE_ERROR", {"forgot_punch_type": "checkin", "forgot_checkin_time": "08:00"})):
            r = self._post(t, future, **extra)
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, (t, r.content[:300]))
            self.assertIn("chưa tới", str(r.data))

    def test_today_and_past_allowed(self):
        today = timezone.localdate()
        self.assertEqual(self._post("LATE", today).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self._post("EARLY_LEAVE", today - dt.timedelta(days=1)).status_code,
                         status.HTTP_201_CREATED)

    def test_advance_types_not_blocked(self):
        # Công tác / Nghỉ phép là đơn xin TRƯỚC — ngày tương lai phải tạo được.
        future = _weekday_ahead(10)
        r = self._post("BUSINESS_TRIP", future, original_status="ABSENT")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.content[:300])
        r = self._post("LEAVE", future + dt.timedelta(days=1 if future.weekday() < 4 else 3),
                       original_status="ABSENT", expected_status="ABSENT")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.content[:300])
