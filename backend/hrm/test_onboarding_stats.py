"""GET /api-hrm/onboardings/stats/ — ô thống kê đầu trang Onboarding (tổng, nghỉ ≤3 / ≤7 ngày, qua thử việc,
theo vị trí). QuerySet.iterator() sau prefetch_related từng làm API này trả 500."""
import datetime as dt

from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from employee.models import Employee, Position
from hrm.models import OnboardingProcess

URL = '/api-hrm/onboardings/stats/'


class OnboardingStatsTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.hr = User.objects.create_user(username='hr-stats', password='x')
        Employee.objects.create(user=cls.hr, employee_id='NV90001', full_name='HCNS', is_hr=True)
        sale = Position.objects.create(title='Sale', code='ST_SALE')
        it = Position.objects.create(title='IT', code='ST_IT')
        start = today - dt.timedelta(days=90)

        def ob(code, position, end_offset=None, official=False):
            emp = Employee.objects.create(
                user=User.objects.create_user(username=code.lower(), password='x'),
                employee_id=code, full_name=f'NV {code}', start_date=start,
                end_date=start + dt.timedelta(days=end_offset) if end_offset is not None else None,
                official_start_date=start + dt.timedelta(days=60) if official else None,
            )
            return OnboardingProcess.objects.create(
                onboarding_code=f'ONB-{code}', candidate_name=emp.full_name, candidate_email=f'{code}@example.com',
                start_date=start, employee=emp, position=position)

        ob('NV90011', sale, end_offset=2)            # nghỉ sau 2 ngày → ≤3 và ≤7
        ob('NV90012', sale, end_offset=6)            # nghỉ sau 6 ngày → chỉ ≤7
        ob('NV90013', sale, official=True)           # qua thử việc
        ob('NV90014', it, official=True)             # qua thử việc
        ob('NV90015', it)                            # đang thử việc
        OnboardingProcess.objects.create(
            onboarding_code='ONB-NO-EMP', candidate_name='Chưa có NV', candidate_email='none@example.com',
            start_date=today, position=None)

    def test_stats_ok_and_counts(self):
        self.client.force_authenticate(self.hr)
        with CaptureQueriesContext(connection) as ctx:
            res = self.client.get(URL)
        self.assertEqual(res.status_code, 200, res.content[:300])
        self.assertEqual(res.data['total'], 6)
        self.assertEqual(res.data['quit_within_3_days'], 1)
        self.assertEqual(res.data['quit_within_7_days'], 2)
        self.assertEqual(res.data['passed_probation'], 2)
        self.assertEqual(res.data['by_position'], [
            {'position': 'Sale', 'count': 3}, {'position': 'IT', 'count': 2}, {'position': 'Khác', 'count': 1},
        ])
        self.assertLess(len(ctx.captured_queries), 12)  # không N+1 theo số onboarding

    def test_stats_filters_by_position(self):
        self.client.force_authenticate(self.hr)
        it = Position.objects.get(code='ST_IT')
        res = self.client.get(URL, {'position': it.pk})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['total'], 2)
        self.assertEqual(res.data['passed_probation'], 1)
