"""Unit tests for shared Test/Guest meal-order window eligibility."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from orders.models import MealOffSettings
from orders.services.meal_order_window import (
    REASON_DEADLINE_PASSED,
    REASON_OPEN,
    REASON_UNPUBLISHED,
    build_order_window_eligibility,
    is_order_window_closed,
)


class MealOrderWindowClosedTests(SimpleTestCase):
    def setUp(self):
        self.settings_obj = MealOffSettings(
            timezone='Asia/Dhaka',
            lunch_off_time=time(2, 0),
            dinner_off_time=time(15, 0),
        )
        self.tz = ZoneInfo('Asia/Dhaka')
        self.service = date(2026, 12, 17)

    def test_exact_deadline_is_closed(self):
        at_deadline = datetime(2026, 12, 17, 2, 0, 0, tzinfo=self.tz)
        self.assertTrue(
            is_order_window_closed(
                self.service,
                'lunch',
                now=at_deadline,
                settings_obj=self.settings_obj,
            )
        )

    def test_before_deadline_is_open(self):
        before = datetime(2026, 12, 17, 1, 59, 0, tzinfo=self.tz)
        self.assertFalse(
            is_order_window_closed(
                self.service,
                'lunch',
                now=before,
                settings_obj=self.settings_obj,
            )
        )

    def test_dinner_before_deadline_remains_open(self):
        now = datetime(2026, 12, 17, 14, 59, 0, tzinfo=self.tz)
        self.assertFalse(
            is_order_window_closed(
                self.service,
                'dinner',
                now=now,
                settings_obj=self.settings_obj,
            )
        )


class MealOrderWindowDefaultSelectionTests(SimpleTestCase):
    def setUp(self):
        self.settings_obj = MealOffSettings(
            timezone='Asia/Dhaka',
            lunch_off_time=time(2, 0),
            dinner_off_time=time(15, 0),
        )
        self.tz = ZoneInfo('Asia/Dhaka')
        self.always_published = lambda _d, _p: True

    def test_just_after_midnight_both_open_defaults_lunch(self):
        now = datetime(2026, 12, 17, 0, 10, 0, tzinfo=self.tz)
        result = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=self.always_published,
        )
        self.assertEqual(result.default_service_date, date(2026, 12, 17))
        self.assertEqual(result.default_meal_period, 'lunch')
        by_period = {p.period: p for p in result.periods}
        self.assertTrue(by_period['lunch'].is_open)
        self.assertTrue(by_period['dinner'].is_open)
        self.assertEqual(by_period['lunch'].reason_code, REASON_OPEN)
        self.assertFalse(result.is_empty)

    def test_after_lunch_only_dinner_remains(self):
        now = datetime(2026, 12, 17, 2, 10, 0, tzinfo=self.tz)
        result = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=self.always_published,
        )
        self.assertEqual(result.default_service_date, date(2026, 12, 17))
        self.assertEqual(result.default_meal_period, 'dinner')
        by_period = {p.period: p for p in result.periods}
        self.assertFalse(by_period['lunch'].is_open)
        self.assertEqual(by_period['lunch'].reason_code, REASON_DEADLINE_PASSED)
        self.assertTrue(by_period['dinner'].is_open)

    def test_after_both_deadlines_advances_to_next_day(self):
        now = datetime(2026, 12, 17, 15, 0, 0, tzinfo=self.tz)
        result = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=self.always_published,
        )
        self.assertEqual(result.default_service_date, date(2026, 12, 18))
        self.assertEqual(result.default_meal_period, 'lunch')
        self.assertFalse(result.is_empty)

    def test_exact_dinner_deadline_advances(self):
        now = datetime(2026, 12, 17, 15, 0, 0, tzinfo=self.tz)
        self.assertTrue(
            is_order_window_closed(
                date(2026, 12, 17),
                'dinner',
                now=now,
                settings_obj=self.settings_obj,
            )
        )

    def test_unpublished_period_disabled(self):
        now = datetime(2026, 12, 17, 0, 10, 0, tzinfo=self.tz)

        def published(service_date, meal_period):
            return meal_period == 'dinner'

        result = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=published,
        )
        self.assertEqual(result.default_meal_period, 'dinner')
        by_period = {p.period: p for p in result.periods}
        self.assertFalse(by_period['lunch'].is_open)
        self.assertEqual(by_period['lunch'].reason_code, REASON_UNPUBLISHED)
        self.assertTrue(by_period['dinner'].is_open)

    def test_no_future_published_yields_empty(self):
        now = datetime(2026, 12, 17, 15, 0, 0, tzinfo=self.tz)
        result = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=lambda _d, _p: False,
            look_ahead_days=3,
        )
        self.assertTrue(result.is_empty)
        self.assertIsNone(result.default_service_date)
        self.assertIsNone(result.default_meal_period)
        self.assertEqual(result.empty_reason_code, 'NO_ORDERABLE_WINDOW')

    def test_requested_date_has_its_own_period_flags(self):
        """After today's lunch cutoff, tomorrow's lunch is still open."""
        now = datetime(2026, 12, 30, 11, 35, 0, tzinfo=self.tz)

        today = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=self.always_published,
        ).to_dict()
        tomorrow = build_order_window_eligibility(
            now=now,
            settings_obj=self.settings_obj,
            is_published=self.always_published,
            service_date=date(2026, 12, 31),
        ).to_dict()

        self.assertEqual(today['service_date'], '2026-12-30')
        self.assertEqual([p['is_open'] for p in today['periods']], [False, True])
        self.assertEqual(tomorrow['service_date'], '2026-12-31')
        self.assertEqual([p['is_open'] for p in tomorrow['periods']], [True, True])
        self.assertEqual(tomorrow['default_service_date'], '2026-12-30')
