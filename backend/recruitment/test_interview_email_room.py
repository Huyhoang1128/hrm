"""Email mời phỏng vấn / thư offer gửi thật qua Gmail (giờ địa phương), huỷ / dời lịch phỏng vấn trả / dời phòng họp."""
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APITestCase

from hrm.models import MeetingRoom, MeetingRoomBooking
from recruitment.candidate_models import Candidate
from recruitment.models import Job
from recruitment.pipeline_models import Application, Interview, Offer

BASE = '/api/v1/recruitment'
GMAIL = 'hrm.utils.send_email_via_gmail'


def local_dt(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute))


class RecruitmentFixture(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('rec-admin', 'admin@example.com', 'x')
        self.client.force_authenticate(self.admin)
        self.job = Job.objects.create(title='Sale', description='JD')
        self.candidate = Candidate.objects.create(full_name='Ứng Viên Một', email='uv1@example.com')
        self.application = Application.objects.create(candidate=self.candidate, job=self.job)
        self.room_a = MeetingRoom.objects.create(name='Phòng A', code='PA', capacity=4)
        self.room_b = MeetingRoom.objects.create(name='Phòng B', code='PB', capacity=8)
        self.tomorrow = timezone.localdate() + timedelta(days=1)


class InterviewEmailTests(RecruitmentFixture):
    def test_schedule_sends_invitation_in_local_time(self):
        when = local_dt(self.tomorrow, 9, 30)
        with mock.patch(GMAIL, return_value=True) as gmail:
            res = self.client.post(f'{BASE}/applications/{self.application.pk}/schedule-interview/',
                                   {'scheduled_at': when.isoformat(), 'duration_minutes': 60}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        gmail.assert_called_once()
        self.assertEqual(gmail.call_args.kwargs['to'], 'uv1@example.com')
        self.assertIn('09:30', gmail.call_args.kwargs['body'])
        self.assertIn('sớm nhất có thể', gmail.call_args.kwargs['html_body'])
        self.assertEqual(res.data['email_status'], 'sent')
        self.assertTrue(Interview.objects.get(pk=res.data['id']).interview_email_sent)

    def test_schedule_still_succeeds_when_gmail_fails(self):
        when = local_dt(self.tomorrow, 10)
        with mock.patch(GMAIL, return_value=False):
            res = self.client.post(f'{BASE}/applications/{self.application.pk}/schedule-interview/',
                                   {'scheduled_at': when.isoformat()}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['email_status'], 'failed')
        self.assertIn('email_error', res.data)
        self.assertFalse(Interview.objects.get(pk=res.data['id']).interview_email_sent)

    def test_send_interview_email_endpoint(self):
        interview = Interview.objects.create(application=self.application, scheduled_at=local_dt(self.tomorrow, 14))
        url = f'{BASE}/interviews/{interview.pk}/send-interview-email/'
        with mock.patch(GMAIL, return_value=True) as gmail:
            res = self.client.post(url, {}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        gmail.assert_called_once()
        self.assertEqual(res.data['status'], 'sent')
        interview.refresh_from_db()
        self.assertTrue(interview.interview_email_sent)

        Interview.objects.filter(pk=interview.pk).update(interview_email_sent=False)
        with mock.patch(GMAIL, return_value=False):
            res = self.client.post(url, {}, format='json')
        self.assertEqual(res.status_code, 502, res.content)
        interview.refresh_from_db()
        self.assertFalse(interview.interview_email_sent)

    def test_send_offer_email(self):
        offer = Offer.objects.create(application=self.application, proposed_salary=10000000, allowances=0)
        url = f'{BASE}/offers/{offer.pk}/send-offer-email/'
        with mock.patch(GMAIL, return_value=True) as gmail:
            res = self.client.post(url, {}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        gmail.assert_called_once()
        self.assertEqual(gmail.call_args.kwargs['to'], 'uv1@example.com')
        offer.refresh_from_db()
        self.assertIsNotNone(offer.sent_at)

        Offer.objects.filter(pk=offer.pk).update(sent_at=None)
        with mock.patch(GMAIL, return_value=False):
            res = self.client.post(url, {}, format='json')
        self.assertEqual(res.status_code, 502, res.content)
        offer.refresh_from_db()
        self.assertIsNone(offer.sent_at)


class InterviewRoomBookingTests(RecruitmentFixture):
    def _schedule(self, hour, room=None):
        data = {'scheduled_at': local_dt(self.tomorrow, hour).isoformat(), 'duration_minutes': 60}
        if room:
            data['room_id'] = room.pk
        with mock.patch(GMAIL, return_value=True):
            res = self.client.post(f'{BASE}/applications/{self.application.pk}/schedule-interview/', data, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        return Interview.objects.get(pk=res.data['id'])

    def test_cancel_releases_room(self):
        interview = self._schedule(9, self.room_a)
        self.assertTrue(MeetingRoomBooking.objects.filter(pk=interview.room_booking_id).exists())
        booking_id = interview.room_booking_id
        res = self.client.post(f'{BASE}/interviews/{interview.pk}/cancel/', {}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertFalse(MeetingRoomBooking.objects.filter(pk=booking_id).exists())
        interview.refresh_from_db()
        self.assertEqual(interview.status, 'CANCELLED')
        self.assertIsNone(interview.room_booking_id)

    def test_reschedule_moves_booking(self):
        interview = self._schedule(9, self.room_a)
        new_start = local_dt(self.tomorrow, 15)
        res = self.client.patch(f'{BASE}/interviews/{interview.pk}/', {'scheduled_at': new_start.isoformat()},
                                format='json')
        self.assertEqual(res.status_code, 200, res.content)
        booking = MeetingRoomBooking.objects.get(pk=interview.room_booking_id)
        self.assertEqual(booking.start_time, new_start)
        self.assertEqual(booking.end_time, new_start + timedelta(minutes=60))
        self.assertEqual(MeetingRoomBooking.objects.count(), 1)

    def test_reschedule_into_busy_room_is_400_and_keeps_old_time(self):
        interview = self._schedule(9, self.room_a)
        old_start = interview.scheduled_at
        MeetingRoomBooking.objects.create(room=self.room_a, title='Họp khác',
                                          start_time=local_dt(self.tomorrow, 15), end_time=local_dt(self.tomorrow, 16))
        res = self.client.patch(f'{BASE}/interviews/{interview.pk}/',
                                {'scheduled_at': local_dt(self.tomorrow, 15, 30).isoformat()}, format='json')
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn('room_id', res.data)
        interview.refresh_from_db()
        self.assertEqual(interview.scheduled_at, old_start)
        self.assertEqual(MeetingRoomBooking.objects.get(pk=interview.room_booking_id).start_time, old_start)

    def test_reschedule_to_other_room_updates_location(self):
        interview = self._schedule(9, self.room_a)
        res = self.client.patch(f'{BASE}/interviews/{interview.pk}/', {'room_id': self.room_b.pk}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        interview.refresh_from_db()
        self.assertEqual(MeetingRoomBooking.objects.get(pk=interview.room_booking_id).room, self.room_b)
        self.assertEqual(interview.location, 'Phòng B (PB)')

    def test_reschedule_to_past_rejected(self):
        interview = self._schedule(9, self.room_a)
        past = timezone.now() - timedelta(hours=2)
        res = self.client.patch(f'{BASE}/interviews/{interview.pk}/', {'scheduled_at': past.isoformat()}, format='json')
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn('scheduled_at', res.data)
