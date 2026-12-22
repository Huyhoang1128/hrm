"""
POST /api/v1/hrm/attendance-device/push/ — nhận lượt quẹt từ máy ZKTeco (tool
sync chạy tự động hằng ngày) thay cho việc HCNS upload file chấm công ngày 15.

Kết quả ghi DB phải tương đương luồng upload file (upload_serializers.py):
EmployeeEvent(attendance) + Attendance cũ, lượt quẹt lẻ xếp theo ca, đối soát
tăng ca ONSITE — và gửi lại cùng dữ liệu nhiều lần phải an toàn.
"""
import datetime as dt
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from employee.models import Employee
from hrm.event_models import EmployeeEvent
from hrm.models import Attendance

URL = "/api/v1/hrm/attendance-device/push/"
EDIT_URL = "/api/v1/hrm/attendance/edit-attendance/"
NGAY = dt.date(2026, 10, 5)


def _rec(code, when, device="MCC00001", punch=0):
    return {"device_user_id": code, "punch_time": when, "punch": punch, "device_name": device}


# Không có ca cấu hình -> lone_punch_is_checkout dùng khung hành chính 08:00-17:30.
@patch("hrm.shift_config_utils.get_registered_shift_configs_for_date", return_value=None)
@patch("hrm.shift_config_utils.load_shift_configs_for_employee", return_value=[])
@patch("hrm.shift_config_utils.get_all_candidate_shifts_for_employee", return_value=[])
@patch("hrm.overtime_reconciliation.reconcile_onsite_overtime", return_value=[])
class DeviceAttendancePushTests(TestCase):
    def setUp(self):
        hr_user = User.objects.create_user(username="hcns", password="x")
        self.hr = Employee.objects.create(user=hr_user, employee_id="NV00001", full_name="HCNS", is_hr=True)
        nv_user = User.objects.create_user(username="nv", password="x")
        self.nv = Employee.objects.create(user=nv_user, employee_id="NV80011", full_name="Nhân Viên")
        self.client = APIClient()
        self.client.force_authenticate(hr_user)

    def _push(self, *records):
        return self.client.post(URL, {"records": list(records)}, format="json")

    def _event(self, day=NGAY):
        return EmployeeEvent.objects.get(
            employee=self.nv, event_date=day, event_type="attendance", checkin_is_valid__isnull=True,
        )

    def _edit(self, check_in, check_out):
        """HCNS bấm "Sửa chấm công" trên HRM: form gửi cả 2 ô dạng HH:MM, ô không
        sửa thì gửi lại giá trị đang hiện."""
        self.hr.user.is_staff = True  # quyền sửa chấm công
        self.hr.user.save()
        res = self.client.post(EDIT_URL, {
            "employee_id": self.nv.id, "date": NGAY.isoformat(), "check_in": check_in, "check_out": check_out,
        }, format="json")
        self.assertIn(res.status_code, (200, 201), res.data)
        return res

    def test_chỉ_hcns_được_đẩy(self, *_):
        other = User.objects.create_user(username="khac", password="x")
        Employee.objects.create(user=other, employee_id="NV09999", full_name="Khác")
        self.client.force_authenticate(other)
        self.assertEqual(self._push(_rec("NV80011", "2026-10-05T08:01:00")).status_code, 403)
        self.assertFalse(EmployeeEvent.objects.filter(event_type="attendance").exists())

    def test_ghi_cả_event_lẫn_bảng_attendance_cũ(self, *_):
        res = self._push(
            _rec("NV80011", "2026-10-05T17:41:10", device="MCC00002"),
            _rec("NV80011", "2026-10-05T08:02:30"),
            _rec("NV80011", "2026-10-05T12:00:00"),
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data["processed"], res.data["skipped"], res.data["days_updated"]), (3, 0, 1))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(8, 2, 30), dt.time(17, 41, 10)))
        self.assertEqual(ev.data["import_source"], "device_push")
        self.assertEqual(ev.data["status"], "PRESENT")
        self.assertEqual(len(ev.data["raw_records"]), 3)
        att = Attendance.objects.get(employee=self.nv, attendance_date=NGAY)
        self.assertEqual(ev.data["attendance_id"], att.id)
        self.assertEqual((att.check_in, att.check_out, att.status), (dt.time(8, 2, 30), dt.time(17, 41, 10), "PRESENT"))
        self.assertEqual(att.import_batch, "device_push")

    def test_gửi_lại_cùng_dữ_liệu_không_đổi_gì(self, *_):
        recs = [_rec("NV80011", "2026-10-05T08:02:30"), _rec("NV80011", "2026-10-05T17:41:10")]
        self._push(*recs)
        before = self._event().updated_at if hasattr(EmployeeEvent, "updated_at") else None
        res = self._push(*recs)
        self.assertEqual((res.data["processed"], res.data["skipped"], res.data["days_updated"]), (0, 2, 0))
        self.assertEqual(EmployeeEvent.objects.filter(event_type="attendance").count(), 1)
        self.assertEqual(Attendance.objects.count(), 1)
        if before is not None:
            self.assertEqual(self._event().updated_at, before)

    def test_gửi_dần_trong_ngày_rồi_bổ_sung_giờ_ra(self, *_):
        self._push(_rec("NV80011", "2026-10-05T08:02:30"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out, ev.data["status"]), (dt.time(8, 2, 30), None, "HALF_DAY"))
        self._push(_rec("NV80011", "2026-10-05T08:02:30"), _rec("NV80011", "2026-10-05T17:35:00"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(8, 2, 30), dt.time(17, 35)))
        att = Attendance.objects.get(employee=self.nv, attendance_date=NGAY)
        self.assertEqual((att.check_in, att.check_out, att.status), (dt.time(8, 2, 30), dt.time(17, 35), "PRESENT"))

    def test_quẹt_đúp_sát_nhau_tính_là_1_lần(self, *_):
        """08:00 + 08:03 là bấm lại vì máy chưa kêu — không được thành vào 08:00 /
        ra 08:03 (cả ngày bị tính về sớm) mà là quên chấm công ra."""
        self._push(_rec("NV80011", "2026-10-05T08:00:05"), _rec("NV80011", "2026-10-05T08:03:00"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(8, 0, 5), None))
        self.assertEqual(len(ev.data["raw_records"]), 2)  # vẫn lưu đủ dữ liệu gốc

    def test_lượt_quẹt_lẻ_lúc_về_là_giờ_ra(self, *_):
        self._push(_rec("NV80011", "2026-10-05T17:20:00"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (None, dt.time(17, 20)))
        att = Attendance.objects.get(employee=self.nv, attendance_date=NGAY)
        self.assertEqual((att.check_in, att.check_out, att.status), (None, dt.time(17, 20), "HALF_DAY"))

    def test_lượt_lẻ_đã_lưu_nhầm_giờ_vào_được_xếp_lại(self, *_):
        """Upload file cũ lưu 17:04 vào giờ vào: đẩy lại từ máy phải chuyển thành
        giờ ra, không giữ lại giờ vào 17:04 trùng chính lượt đó."""
        Attendance.objects.create(employee=self.nv, attendance_date=NGAY, check_in=dt.time(17, 4), status="HALF_DAY")
        self._push(_rec("NV80011", "2026-10-05T17:04:00"))
        att = Attendance.objects.get(employee=self.nv, attendance_date=NGAY)
        self.assertEqual((att.check_in, att.check_out), (None, dt.time(17, 4)))

    def test_giờ_trong_file_upload_không_bị_máy_ghi_đè(self, *_):
        """Upload file là HCNS chốt giờ (upload ghi đè máy, không ngược lại): máy
        dùng lại event đó, lưu thêm lượt quẹt nhưng giữ giờ trong file."""
        att = Attendance.objects.create(
            employee=self.nv, attendance_date=NGAY, check_in=dt.time(8, 10), check_out=dt.time(17, 0), status="PRESENT",
        )
        EmployeeEvent.objects.create(
            employee=self.nv, event_date=NGAY, event_type="attendance",
            check_in=dt.time(8, 10), check_out=dt.time(17, 0),
            data={"attendance_id": att.id, "status": "PRESENT", "import_source": "attendance_upload"},
        )
        recs = [_rec("NV80011", "2026-10-05T08:05:00"), _rec("NV80011", "2026-10-05T17:35:00")]
        res = self._push(*recs)
        self.assertEqual(res.data["days_updated"], 1)
        self.assertEqual(EmployeeEvent.objects.filter(event_type="attendance").count(), 1)
        self.assertEqual(Attendance.objects.count(), 1)
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out, ev.data["import_source"]), (dt.time(8, 10), dt.time(17, 0), "device_push"))
        self.assertEqual((ev.data["manual_fields"], len(ev.data["raw_records"])), (["check_in", "check_out"], 2))
        att.refresh_from_db()
        self.assertEqual((att.check_in, att.check_out), (dt.time(8, 10), dt.time(17, 0)))
        # Job hằng ngày quét lại: import_source đã sang máy nhưng vẫn giữ giờ trong file
        res = self._push(*recs)
        self.assertEqual(res.data["days_updated"], 0)
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(8, 10), dt.time(17, 0)))

    def test_file_upload_để_trống_giờ_ra_thì_máy_điền(self, *_):
        EmployeeEvent.objects.create(
            employee=self.nv, event_date=NGAY, event_type="attendance", check_in=dt.time(8, 10),
            data={"status": "HALF_DAY", "import_source": "attendance_upload"},
        )
        self._push(_rec("NV80011", "2026-10-05T08:05:00"), _rec("NV80011", "2026-10-05T17:35:00"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out, ev.data["status"]), (dt.time(8, 10), dt.time(17, 35), "PRESENT"))
        self.assertEqual(ev.data["manual_fields"], ["check_in"])

    def test_giờ_hcns_sửa_trên_hrm_không_bị_máy_ghi_đè(self, *_):
        """Quẹt 08:31, HCNS sửa thành 08:30: job quét lại không được đưa về 08:31;
        quẹt ra sau đó (realtime) vẫn điền giờ ra."""
        self._push(_rec("NV80011", "2026-10-05T08:31:10"))
        self._edit("08:30", None)
        res = self._push(_rec("NV80011", "2026-10-05T08:31:10"))
        self.assertEqual(res.data["days_updated"], 0)
        self.assertEqual(self._event().check_in, dt.time(8, 30))
        self._push(_rec("NV80011", "2026-10-05T08:31:10"), _rec("NV80011", "2026-10-05T17:35:00", device="MCC00002"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out, ev.data["status"]), (dt.time(8, 30), dt.time(17, 35), "PRESENT"))
        self.assertEqual((ev.data["manual_fields"], len(ev.data["raw_records"])), (["check_in"], 2))
        att = Attendance.objects.get(employee=self.nv, attendance_date=NGAY)
        self.assertEqual((att.check_in, att.check_out), (dt.time(8, 30), dt.time(17, 35)))

    def test_sửa_tay_chỉ_giữ_ô_hcns_đã_đổi(self, *_):
        """Form gửi lại cả ô không sửa (HH:MM, mất giây): ô đó máy vẫn tính lại."""
        self._push(_rec("NV80011", "2026-10-05T08:02:30"), _rec("NV80011", "2026-10-05T17:41:10"))
        self._edit("08:02", "18:00")
        ev = self._event()
        self.assertEqual(
            (ev.check_in, ev.check_out, ev.data["manual_fields"]), (dt.time(8, 2, 30), dt.time(18, 0), ["check_out"]),
        )
        self._push(_rec("NV80011", "2026-10-05T07:55:00"), _rec("NV80011", "2026-10-05T17:41:10"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(7, 55), dt.time(18, 0)))

    def test_hcns_nhập_giờ_trên_hrm_trước_khi_máy_đẩy_lên(self, *_):
        """Ngày chưa có dữ liệu máy: HCNS nhập giờ tạo event; máy đẩy lên sau dùng
        lại event đó và không ghi đè giờ HCNS đã nhập."""
        self._edit("08:30", None)
        self._push(_rec("NV80011", "2026-10-05T08:45:00"), _rec("NV80011", "2026-10-05T17:35:00"))
        self.assertEqual(EmployeeEvent.objects.filter(event_type="attendance").count(), 1)
        ev = self._event()
        self.assertEqual(
            (ev.check_in, ev.check_out, ev.data["manual_fields"]), (dt.time(8, 30), dt.time(17, 35), ["check_in"]),
        )

    def test_giờ_sửa_cờ_sai_ô_vẫn_giữ(self, *_):
        """Quẹt lẻ 07:46, giờ ra 17:35 nhập tay nhưng cờ manual_fields lại ghi giờ vào:
        lần quét lại sau không được đưa giờ ra về trống."""
        self._push(_rec("NV80011", "2026-10-05T07:46:24"))
        ev = self._event()
        ev.check_out = dt.time(17, 35)
        ev.data = {**ev.data, "manual_fields": ["check_in"]}
        ev.save()
        self._push(_rec("NV80011", "2026-10-05T07:46:24"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(7, 46, 24), dt.time(17, 35)))

    def test_giờ_sửa_cũ_không_cờ_vẫn_giữ(self, *_):
        """Bản sửa cũ (trước khi có cờ) / sửa ngoài form: giờ vào 07:40 không trùng lượt quẹt
        nào thì máy giữ; giờ ra trùng lượt quẹt thì vẫn tính lại theo lượt mới."""
        self._push(_rec("NV80011", "2026-10-05T17:39:52"))
        EmployeeEvent.objects.filter(pk=self._event().pk).update(check_in=dt.time(7, 40))
        self._push(_rec("NV80011", "2026-10-05T17:39:52"), _rec("NV80011", "2026-10-05T17:45:00"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(7, 40), dt.time(17, 45)))
        self.assertEqual(ev.data["manual_fields"], ["check_in"])

    def test_không_đụng_event_chấm_công_app_mobile(self, *_):
        mobile = EmployeeEvent.objects.create(
            employee=self.nv, event_date=NGAY, event_type="attendance", checkin_is_valid=True,
            check_in=dt.time(7, 58), data={"source": "mobile"},
        )
        self._push(_rec("NV80011", "2026-10-05T08:02:30"), _rec("NV80011", "2026-10-05T17:41:10"))
        mobile.refresh_from_db()
        self.assertEqual((mobile.check_in, mobile.check_out, mobile.data), (dt.time(7, 58), None, {"source": "mobile"}))
        self.assertEqual(self._event().check_out, dt.time(17, 41, 10))

    def test_lỗi_từng_record_không_chặn_record_khác(self, *_):
        tomorrow = (timezone.localdate() + dt.timedelta(days=1)).isoformat()
        res = self._push(
            _rec("NV80009", "2026-10-05T08:00:00"),            # mã không có trong HRM
            _rec("NV80011", "05/10/2026 08:00"),              # sai định dạng
            _rec("NV80011", f"{tomorrow}T08:00:00"),          # đồng hồ máy lệch sang tương lai
            {"device_user_id": "NV80011", "punch_time": "2026-10-05T08:00:00"},  # thiếu punch
            _rec("NV80011", "2026-10-05T08:02:30"),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["processed"], 1)
        self.assertEqual(sorted(e["index"] for e in res.data["errors"]), [0, 1, 2, 3])
        self.assertIn("NV80009", res.data["errors"][0]["error"])
        self.assertIn("tương lai", res.data["errors"][2]["error"])
        self.assertEqual(EmployeeEvent.objects.filter(event_type="attendance").count(), 1)

    def test_record_không_phải_object(self, *_):
        res = self._push("rác", _rec("NV80011", "2026-10-05T08:02:30"))
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.data["processed"], [e["index"] for e in res.data["errors"]]), (1, [0]))

    def test_đối_soát_tăng_ca_chỉ_cho_ngày_đã_trọn_vẹn(self, reconcile, *_):
        today = timezone.localdate()
        self._push(
            _rec("NV80011", f"{NGAY.isoformat()}T08:02:30"),
            _rec("NV80011", f"{NGAY.isoformat()}T17:41:10"),
            _rec("NV80011", f"{today.isoformat()}T08:00:00"),
        )
        reconcile.assert_called_once()
        pairs = reconcile.call_args[0][0]
        self.assertEqual([(e.id, d) for e, d in pairs], [(self.nv.id, NGAY)])
        reconcile.reset_mock()
        # Gửi lại không có gì mới -> không đối soát lại
        self._push(_rec("NV80011", f"{NGAY.isoformat()}T08:02:30"))
        reconcile.assert_not_called()

    def test_giờ_có_múi_giờ_được_quy_về_giờ_việt_nam(self, *_):
        self._push(_rec("NV80011", "2026-10-05T01:02:30+00:00"), _rec("NV80011", "2026-10-05T10:41:10+00:00"))
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(8, 2, 30), dt.time(17, 41, 10)))


@patch("hrm.shift_config_utils.get_registered_shift_configs_for_date", return_value=None)
@patch("hrm.shift_config_utils.load_shift_configs_for_employee", return_value=[])
@patch("hrm.shift_config_utils.get_all_candidate_shifts_for_employee", return_value=[])
@patch("hrm.overtime_reconciliation.reconcile_onsite_overtime", return_value=[])
class UploadKeepsManualEditTests(TestCase):
    """Upload file chấm công không ghi đè giờ HCNS đã sửa tay trên HRM, chỉ điền ô trống."""

    def setUp(self):
        hr_user = User.objects.create_user(username="hcns", password="x", is_staff=True)
        self.hr = Employee.objects.create(user=hr_user, employee_id="NV00001", full_name="HCNS", is_hr=True)
        nv_user = User.objects.create_user(username="nv", password="x")
        self.nv = Employee.objects.create(user=nv_user, employee_id="NV80011", full_name="Nhân Viên")
        self.client = APIClient()
        self.client.force_authenticate(hr_user)

    def _upload(self, check_in, check_out):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from hrm.models import AttendanceImportLog
        from hrm.upload_serializers import AttendanceUploadSerializer

        content = f"Mã nhân viên,Ngày,Giờ vào,Giờ ra\nNV80011,{NGAY.isoformat()},{check_in},{check_out}\n"
        file = SimpleUploadedFile("cham_cong.csv", content.encode("utf-8"), content_type="text/csv")
        log = AttendanceImportLog.objects.create(file_name=file.name, file_size=file.size, imported_by=self.hr)
        return AttendanceUploadSerializer().process_attendance_file(file, log)

    def _event(self):
        return EmployeeEvent.objects.get(employee=self.nv, event_date=NGAY, event_type="attendance")

    def test_upload_giữ_giờ_sửa_tay_và_điền_ô_trống(self, *_):
        Attendance.objects.create(employee=self.nv, attendance_date=NGAY, check_in=dt.time(8, 31), status="HALF_DAY")
        EmployeeEvent.objects.create(
            employee=self.nv, event_date=NGAY, event_type="attendance", check_in=dt.time(8, 30),
            data={"source": "manual_edit", "manual_fields": ["check_in"]},
        )
        self._upload("08:31", "17:35")
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out), (dt.time(8, 30), dt.time(17, 35)))
        self.assertEqual((ev.data["import_source"], ev.data["manual_fields"]), ("attendance_upload", ["check_in"]))
        att = Attendance.objects.get(employee=self.nv, attendance_date=NGAY)
        self.assertEqual((att.check_in, att.check_out), (dt.time(8, 30), dt.time(17, 35)))

    def test_upload_không_đổi_gì_thì_giữ_nguyên(self, *_):
        Attendance.objects.create(
            employee=self.nv, attendance_date=NGAY, check_in=dt.time(8, 30), check_out=dt.time(17, 35), status="PRESENT",
        )
        EmployeeEvent.objects.create(
            employee=self.nv, event_date=NGAY, event_type="attendance",
            check_in=dt.time(8, 30), check_out=dt.time(17, 35),
            data={"source": "manual_edit", "manual_fields": ["check_in", "check_out"]},
        )
        res = self._upload("08:31", "17:40")
        self.assertEqual(res["import_result"]["duplicates"][0]["action"], "kept_manual_edit")
        ev = self._event()
        self.assertEqual((ev.check_in, ev.check_out, ev.data["source"]), (dt.time(8, 30), dt.time(17, 35), "manual_edit"))
