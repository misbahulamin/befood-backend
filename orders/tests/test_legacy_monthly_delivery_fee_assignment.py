"""Tests for legacy blank → monthly delivery_fee_method ops assignment."""

from datetime import date
from decimal import Decimal
from io import BytesIO, StringIO

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from PIL import Image

from meals.models import MealCategory
from orders.models import CustomerSubscription
from orders.services.legacy_monthly_delivery_fee_assignment import (
    assign_monthly_to_blank_active_subscriptions,
    eligible_blank_active_queryset,
)
from user_management.models import CustomerProfile
from wallet.models import DeliveryFeePayment
from wallet.services.monthly_delivery_fee_billing import (
    iter_eligible_monthly_subscription_ids,
)


def _meal_image(name: str) -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new('RGB', (10, 10), color='red').save(buffer, format='JPEG')
    return SimpleUploadedFile(
        f'{name}.jpg', buffer.getvalue(), content_type='image/jpeg'
    )


def _make_meal(name='Legacy Assign Package'):
    return MealCategory.objects.create(
        meal_name=name,
        total_price=Decimal('2737.00'),
        meal_thumbnail=_meal_image(name.lower().replace(' ', '-')),
        meal_type=MealCategory.MealType.MONTHLY,
        meal_period=MealCategory.MealPeriod.LUNCH,
        is_active=True,
        is_subscribable=True,
    )


def _make_customer(username: str, phone: str):
    user = User.objects.create_user(
        username=username,
        email=f'{username}@example.com',
        password='StrongPassword123',
        first_name='Legacy',
        last_name='Customer',
    )
    group, _ = Group.objects.get_or_create(name='CUSTOMER')
    user.groups.add(group)
    profile = CustomerProfile.objects.create(
        user=user,
        phone=phone,
        occupation=CustomerProfile.Occupation.STUDENT,
        is_bachelor=True,
        is_email_verified=True,
    )
    return profile


def _make_subscription(
    customer,
    meal,
    *,
    status=CustomerSubscription.Status.ACTIVE,
    method=None,
    period='lunch',
    amount=Decimal('200.00'),
    rule_code='monthly_lunch',
    pricing=None,
):
    return CustomerSubscription.objects.create(
        customer=customer,
        meal=meal,
        meal_name_snapshot=meal.meal_name,
        meal_period_snapshot=period,
        quantity=1,
        status=status,
        started_on=date(2026, 1, 1),
        delivery_fee_method=method,
        delivery_fee_amount_snapshot=amount,
        delivery_fee_rule_code_snapshot=rule_code,
        delivery_fee_pricing_snapshot=pricing if pricing is not None else {'tier': 1},
    )


class LegacyMonthlyDeliveryFeeAssignmentTests(TestCase):
    def setUp(self):
        self.meal = _make_meal()
        self.blank_active = _make_subscription(
            _make_customer('legacy_blank', '1713000001'),
            self.meal,
            method=None,
        )
        self.empty_active = _make_subscription(
            _make_customer('legacy_empty', '1713000002'),
            self.meal,
            method='',
        )
        self.monthly_active = _make_subscription(
            _make_customer('legacy_monthly', '1713000003'),
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
        self.per_meal_active = _make_subscription(
            _make_customer('legacy_per_meal', '1713000004'),
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
            amount=Decimal('20.00'),
            rule_code='per_meal',
        )
        self.blank_cancelled = _make_subscription(
            _make_customer('legacy_cancelled', '1713000005'),
            self.meal,
            status=CustomerSubscription.Status.CANCELLED,
            method=None,
        )

    def test_dry_run_reports_counts_without_writing(self):
        before_payments = DeliveryFeePayment.objects.count()
        result = assign_monthly_to_blank_active_subscriptions(dry_run=True)

        self.assertTrue(result.dry_run)
        self.assertEqual(result.target_count, 2)
        self.assertEqual(result.updated_count, 0)
        self.assertEqual(result.already_monthly_count, 1)
        self.assertEqual(result.per_meal_skipped_count, 1)
        self.assertEqual(result.non_active_blank_excluded_count, 1)

        self.blank_active.refresh_from_db()
        self.empty_active.refresh_from_db()
        self.assertIn(self.blank_active.delivery_fee_method, (None, ''))
        self.assertEqual(self.empty_active.delivery_fee_method, '')
        self.assertEqual(DeliveryFeePayment.objects.count(), before_payments)

    def test_write_assigns_only_blank_actives_and_preserves_other_fields(self):
        before_payments = DeliveryFeePayment.objects.count()
        blank_snap = (
            self.blank_active.meal_period_snapshot,
            self.blank_active.delivery_fee_amount_snapshot,
            self.blank_active.delivery_fee_rule_code_snapshot,
            dict(self.blank_active.delivery_fee_pricing_snapshot),
            self.blank_active.quantity,
        )
        empty_snap = (
            self.empty_active.meal_period_snapshot,
            self.empty_active.delivery_fee_amount_snapshot,
            self.empty_active.delivery_fee_rule_code_snapshot,
            dict(self.empty_active.delivery_fee_pricing_snapshot),
        )
        per_meal_method = self.per_meal_active.delivery_fee_method
        cancelled_method = self.blank_cancelled.delivery_fee_method

        result = assign_monthly_to_blank_active_subscriptions(dry_run=False)

        self.assertFalse(result.dry_run)
        self.assertEqual(result.target_count, 2)
        self.assertEqual(result.updated_count, 2)

        self.blank_active.refresh_from_db()
        self.empty_active.refresh_from_db()
        self.monthly_active.refresh_from_db()
        self.per_meal_active.refresh_from_db()
        self.blank_cancelled.refresh_from_db()

        self.assertEqual(
            self.blank_active.delivery_fee_method,
            CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
        self.assertEqual(
            self.empty_active.delivery_fee_method,
            CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
        self.assertEqual(
            self.monthly_active.delivery_fee_method,
            CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
        self.assertEqual(self.per_meal_active.delivery_fee_method, per_meal_method)
        self.assertEqual(self.blank_cancelled.delivery_fee_method, cancelled_method)

        self.assertEqual(
            (
                self.blank_active.meal_period_snapshot,
                self.blank_active.delivery_fee_amount_snapshot,
                self.blank_active.delivery_fee_rule_code_snapshot,
                dict(self.blank_active.delivery_fee_pricing_snapshot),
                self.blank_active.quantity,
            ),
            blank_snap,
        )
        self.assertEqual(
            (
                self.empty_active.meal_period_snapshot,
                self.empty_active.delivery_fee_amount_snapshot,
                self.empty_active.delivery_fee_rule_code_snapshot,
                dict(self.empty_active.delivery_fee_pricing_snapshot),
            ),
            empty_snap,
        )
        self.assertEqual(DeliveryFeePayment.objects.count(), before_payments)
        self.assertFalse(eligible_blank_active_queryset().exists())

    def test_write_makes_former_blank_eligible_for_monthly_billing_query(self):
        eligible_before = set(iter_eligible_monthly_subscription_ids())
        self.assertNotIn(self.blank_active.pk, eligible_before)

        assign_monthly_to_blank_active_subscriptions(dry_run=False)

        self.blank_active.refresh_from_db()
        self.assertEqual(
            self.blank_active.delivery_fee_method,
            CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
        eligible_after = set(iter_eligible_monthly_subscription_ids())
        self.assertIn(self.blank_active.pk, eligible_after)
        self.assertIn(self.empty_active.pk, eligible_after)
        self.assertNotIn(self.per_meal_active.pk, eligible_after)
        self.assertNotIn(self.blank_cancelled.pk, eligible_after)

    def test_management_command_dry_run_default_exits_zero_without_writes(self):
        out = StringIO()
        call_command('assign_legacy_monthly_delivery_fee', stdout=out)
        output = out.getvalue()

        self.assertIn('mode=dry_run', output)
        self.assertIn('target=2', output)
        self.assertIn('Would update 2', output)

        self.blank_active.refresh_from_db()
        self.assertIn(self.blank_active.delivery_fee_method, (None, ''))

    def test_management_command_dry_run_flag_exits_zero(self):
        out = StringIO()
        call_command(
            'assign_legacy_monthly_delivery_fee',
            '--dry-run',
            stdout=out,
        )
        self.assertIn('Would update 2', out.getvalue())
        self.blank_active.refresh_from_db()
        self.assertIn(self.blank_active.delivery_fee_method, (None, ''))

    def test_management_command_write_persists_monthly(self):
        out = StringIO()
        call_command(
            'assign_legacy_monthly_delivery_fee',
            '--write',
            stdout=out,
        )
        output = out.getvalue()
        self.assertIn('mode=write', output)
        self.assertIn('Updated 2', output)

        self.blank_active.refresh_from_db()
        self.assertEqual(
            self.blank_active.delivery_fee_method,
            CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
