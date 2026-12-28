from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from delivery_zones.models import UnassignedDeliveryDigestRun
from delivery_zones.services.locations import create_location
from delivery_zones.services.unassigned_digest import (
    USER_TYPE_ACTIVE_SUBSCRIBER,
    USER_TYPE_TEST_MEAL,
    build_unassigned_digest_rows,
    compute_digest_gate_datetime,
    customer_assignment_deep_link,
    format_subscription_time,
    is_at_or_after_digest_gate,
    notify_admins_unassigned_delivery_digest,
    run_unassigned_delivery_digest,
    unassigned_active_subscriptions_queryset,
)
from delivery_zones.services.zones import create_zone
from meals.models import MealCategory
from orders.models import (
    CustomerSubscription,
    MealOffSettings,
    OrderWalletSettings,
    TestMealOrder,
)
from user_management.models import AdminProfile, CustomerProfile


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


def _make_customer(username, phone, *, email=None, first_name=None):
    user = User.objects.create_user(
        username=username,
        email=email if email is not None else f'{username}@example.com',
        password='StrongPassword123',
        first_name=first_name or username.title(),
        is_active=True,
    )
    Group.objects.get_or_create(name='CUSTOMER')
    user.groups.add(Group.objects.get(name='CUSTOMER'))
    return CustomerProfile.objects.create(
        user=user,
        phone=phone,
        is_email_verified=True,
    )


def _make_test_meal_order(customer, package, *, order_status=None):
    return TestMealOrder.objects.create(
        customer=customer,
        package=package,
        package_name_snapshot=package.meal_name,
        service_date=date(2026, 11, 16),
        meal_period=TestMealOrder.MealPeriod.LUNCH,
        meal_price=Decimal('150.00'),
        box_charge=Decimal('10.00'),
        total_price=Decimal('160.00'),
        delivery_window_start=time(12, 0),
        delivery_window_end=time(14, 0),
        order_status=order_status or TestMealOrder.OrderStatus.CONFIRMED,
    )


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    TIME_ZONE='Asia/Dhaka',
    FRONTEND_URL='https://app.befood.test',
)
class UnassignedDigestQueryTests(TestCase):
    def setUp(self):
        self.plan = MealCategory.objects.create(
            meal_name='Digest Plan',
            total_price=Decimal('150.00'),
            meal_thumbnail=make_test_image('digest.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        self.zone = create_zone(name='Digest Zone', code='digest-z1', priority=1)
        self.location = create_location(
            name='Digest Loc', zone_public_id=self.zone.public_id, priority=1
        )
        self.default_sub = self.location.sub_locations.get(is_default=True)
        OrderWalletSettings.load()

    def _subscribe(self, customer, *, status=CustomerSubscription.Status.ACTIVE):
        return CustomerSubscription.objects.create(
            customer=customer,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=status,
            started_on=date(2026, 11, 1),
        )

    def test_includes_active_null_sub_location(self):
        customer = _make_customer('digest_unassigned', '1718000101')
        sub = self._subscribe(customer)
        self.assertIsNone(customer.delivery_sub_location_id)

        rows = build_unassigned_digest_rows(meal_period='lunch')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].customer_id, customer.pk)
        self.assertEqual(rows[0].user_type, USER_TYPE_ACTIVE_SUBSCRIBER)
        self.assertEqual(
            list(unassigned_active_subscriptions_queryset().values_list('pk', flat=True)),
            [sub.pk],
        )

    def test_excludes_active_assigned_sub_location(self):
        customer = _make_customer('digest_assigned', '1718000102')
        customer.delivery_sub_location = self.default_sub
        customer.delivery_location = self.location
        customer.save(update_fields=['delivery_sub_location', 'delivery_location', 'updated_at'])
        self._subscribe(customer)

        self.assertEqual(build_unassigned_digest_rows(meal_period='lunch'), [])

    def test_excludes_cancelled_subscription_when_not_test_meal_eligible(self):
        # Cancelled alone must not include when Test Meal rules also fail (quota 0).
        settings_obj = OrderWalletSettings.load()
        settings_obj.test_meal_lifetime_quota = 0
        settings_obj.save(update_fields=['test_meal_lifetime_quota', 'updated_at'])

        customer = _make_customer('digest_cancelled', '1718000103')
        self._subscribe(customer, status=CustomerSubscription.Status.CANCELLED)

        rows = build_unassigned_digest_rows(meal_period='lunch')
        self.assertFalse(any(row.customer_id == customer.pk for row in rows))

    def test_mirrored_location_without_sub_still_unassigned(self):
        customer = _make_customer('digest_bridge', '1718000104')
        customer.delivery_location = self.location
        customer.delivery_sub_location = None
        customer.save(update_fields=['delivery_location', 'delivery_sub_location', 'updated_at'])
        self._subscribe(customer)

        rows = build_unassigned_digest_rows(meal_period='lunch')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].customer_id, customer.pk)

    def test_includes_test_meal_with_counting_order(self):
        customer = _make_customer('digest_tm_order', '1718000110')
        _make_test_meal_order(customer, self.plan)
        rows = build_unassigned_digest_rows(meal_period='dinner')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].customer_id, customer.pk)
        self.assertEqual(rows[0].user_type, USER_TYPE_TEST_MEAL)
        self.assertEqual(rows[0].meal_period, 'dinner')

    def test_includes_eligible_test_meal_never_ordered(self):
        customer = _make_customer('digest_tm_eligible', '1718000111')
        settings_obj = OrderWalletSettings.load()
        settings_obj.test_meal_lifetime_quota = 2
        settings_obj.save(update_fields=['test_meal_lifetime_quota', 'updated_at'])

        rows = build_unassigned_digest_rows(meal_period='lunch')
        match = [row for row in rows if row.customer_id == customer.pk]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].user_type, USER_TYPE_TEST_MEAL)

    def test_excludes_assigned_test_meal(self):
        customer = _make_customer('digest_tm_assigned', '1718000112')
        customer.delivery_sub_location = self.default_sub
        customer.delivery_location = self.location
        customer.save(update_fields=['delivery_sub_location', 'delivery_location', 'updated_at'])
        _make_test_meal_order(customer, self.plan)

        rows = build_unassigned_digest_rows(meal_period='lunch')
        self.assertFalse(any(row.customer_id == customer.pk for row in rows))

    def test_excludes_ineligible_without_counting_order(self):
        customer = _make_customer('digest_tm_ineligible', '1718000113')
        settings_obj = OrderWalletSettings.load()
        settings_obj.test_meal_lifetime_quota = 0
        settings_obj.save(update_fields=['test_meal_lifetime_quota', 'updated_at'])

        rows = build_unassigned_digest_rows(meal_period='lunch')
        self.assertFalse(any(row.customer_id == customer.pk for row in rows))

    def test_dual_qualified_dedupes_as_active_subscriber(self):
        customer = _make_customer('digest_dual', '1718000114')
        self._subscribe(customer)
        _make_test_meal_order(customer, self.plan)

        rows = build_unassigned_digest_rows(meal_period='lunch')
        match = [row for row in rows if row.customer_id == customer.pk]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].user_type, USER_TYPE_ACTIVE_SUBSCRIBER)

    def test_ordered_by_created_at(self):
        older = _make_customer('digest_old', '1718000105')
        newer = _make_customer('digest_new', '1718000106')
        sub_old = self._subscribe(older)
        sub_new = self._subscribe(newer)
        CustomerSubscription.objects.filter(pk=sub_old.pk).update(
            created_at=timezone.now() - timedelta(hours=2)
        )
        CustomerSubscription.objects.filter(pk=sub_new.pk).update(
            created_at=timezone.now() - timedelta(hours=1)
        )

        ids = list(
            unassigned_active_subscriptions_queryset().values_list('customer_id', flat=True)
        )
        self.assertEqual(ids, [older.pk, newer.pk])

    def test_subscription_time_asia_dhaka(self):
        utc = ZoneInfo('UTC')
        created = datetime(2026, 11, 12, 12, 0, 0, tzinfo=utc)
        formatted = format_subscription_time(created)
        self.assertTrue(formatted.startswith('2026-11-12T18:00:00'))
        self.assertIn('+06:00', formatted)

    def test_deep_link_uses_frontend_url_and_tab(self):
        customer = _make_customer('digest_link', '1718000115')
        link = customer_assignment_deep_link(customer)
        self.assertEqual(
            link,
            f'https://app.befood.test/admin/customers/{customer.public_id}?tab=delivery',
        )
        self.assertNotIn('befood.com.bd', link)


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    TIME_ZONE='Asia/Dhaka',
)
class UnassignedDigestGateTests(TestCase):
    def setUp(self):
        self.settings_obj = MealOffSettings.load()
        self.settings_obj.timezone = 'Asia/Dhaka'
        self.settings_obj.lunch_off_time = time(10, 0)
        self.settings_obj.dinner_off_time = time(16, 0)
        self.settings_obj.save()
        self.tz = ZoneInfo('Asia/Dhaka')
        self.service_date = date(2026, 12, 17)

    def test_lunch_gate_is_deadline_plus_five(self):
        gate = compute_digest_gate_datetime(
            service_date=self.service_date,
            meal_period='lunch',
            meal_off_settings=self.settings_obj,
        )
        self.assertEqual(gate, datetime(2026, 12, 17, 10, 5, tzinfo=self.tz))

    def test_dinner_gate_is_deadline_plus_five(self):
        gate = compute_digest_gate_datetime(
            service_date=self.service_date,
            meal_period='dinner',
            meal_off_settings=self.settings_obj,
        )
        self.assertEqual(gate, datetime(2026, 12, 17, 16, 5, tzinfo=self.tz))

    def test_before_gate_not_due(self):
        due, target, gate = is_at_or_after_digest_gate(
            meal_period='lunch',
            service_date=self.service_date,
            now_local=datetime(2026, 12, 17, 10, 4, tzinfo=self.tz),
            meal_off_settings=self.settings_obj,
        )
        self.assertFalse(due)
        self.assertEqual(target, self.service_date)
        self.assertEqual(gate.hour, 10)
        self.assertEqual(gate.minute, 5)

    def test_at_gate_is_due(self):
        due, _, _ = is_at_or_after_digest_gate(
            meal_period='lunch',
            service_date=self.service_date,
            now_local=datetime(2026, 12, 17, 10, 5, tzinfo=self.tz),
            meal_off_settings=self.settings_obj,
        )
        self.assertTrue(due)

    def test_meal_off_change_moves_gate(self):
        self.settings_obj.lunch_off_time = time(11, 30)
        self.settings_obj.save(update_fields=['lunch_off_time', 'updated_at'])
        gate = compute_digest_gate_datetime(
            service_date=self.service_date,
            meal_period='lunch',
            meal_off_settings=MealOffSettings.load(),
        )
        self.assertEqual(gate, datetime(2026, 12, 17, 11, 35, tzinfo=self.tz))


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='noreply@befood.test',
    TIME_ZONE='Asia/Dhaka',
    FRONTEND_URL='https://app.befood.test',
)
class UnassignedDigestEmailTests(TestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='digest_admin',
            email='digest_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)

        self.plan = MealCategory.objects.create(
            meal_name='Digest Email Plan',
            total_price=Decimal('150.00'),
            meal_thumbnail=make_test_image('digest_email.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        OrderWalletSettings.load()
        settings_obj = OrderWalletSettings.load()
        settings_obj.test_meal_lifetime_quota = 0
        settings_obj.save(update_fields=['test_meal_lifetime_quota', 'updated_at'])

    def _subscribe(self, customer):
        return CustomerSubscription.objects.create(
            customer=customer,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 11, 1),
        )

    def test_non_empty_email_has_required_columns_and_deep_link(self):
        customer = _make_customer(
            'digest_mail_user',
            '1718000201',
            email='digest_mail_user@example.com',
            first_name='Karim',
        )
        self._subscribe(customer)
        rows = build_unassigned_digest_rows(meal_period='lunch')

        sent = notify_admins_unassigned_delivery_digest(
            rows=rows, meal_period='lunch', dry_run=False
        )
        self.assertTrue(sent)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn(self.admin_user.email, message.to)
        self.assertIn('Unassigned delivery subscribers — lunch (1)', message.subject)
        body = message.body
        self.assertIn('Karim', body)
        self.assertIn('Active Subscriber', body)
        self.assertIn('lunch', body)
        self.assertIn('Unassigned', body)
        self.assertIn('digest_mail_user@example.com', body)
        deep_link = f'https://app.befood.test/admin/customers/{customer.public_id}?tab=delivery'
        self.assertIn(deep_link, body)
        html = message.alternatives[0][0]
        self.assertIn('<table', html)
        self.assertIn(f'href="{deep_link}"', html)
        self.assertIn('Karim', html)
        self.assertNotIn('password', body.lower())
        self.assertNotIn('token', body.lower())
        self.assertNotIn('befood.com.bd', html)

    def test_test_meal_row_labeled_correctly(self):
        customer = _make_customer('digest_tm_mail', '1718000203', first_name='Tania')
        _make_test_meal_order(customer, self.plan)
        rows = build_unassigned_digest_rows(meal_period='dinner')
        notify_admins_unassigned_delivery_digest(
            rows=rows, meal_period='dinner', dry_run=False
        )
        body = mail.outbox[0].body
        self.assertIn('Test Meal', body)
        self.assertIn(
            f'https://app.befood.test/admin/customers/{customer.public_id}?tab=delivery',
            body,
        )

    def test_missing_contact_fields_use_placeholders(self):
        customer = _make_customer(
            'digest_na',
            None,
            email='',
            first_name='NoContact',
        )
        customer.user.email = ''
        customer.user.save(update_fields=['email'])
        self._subscribe(customer)
        rows = build_unassigned_digest_rows(meal_period='lunch')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].phone, 'N/A')
        self.assertEqual(rows[0].email, 'N/A')

        notify_admins_unassigned_delivery_digest(
            rows=rows, meal_period='lunch', dry_run=False
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('N/A', mail.outbox[0].body)

    def test_empty_run_skips_email(self):
        sent = notify_admins_unassigned_delivery_digest(
            rows=[], meal_period='lunch', dry_run=False
        )
        self.assertFalse(sent)
        self.assertEqual(len(mail.outbox), 0)

    def test_dry_run_does_not_send(self):
        customer = _make_customer('digest_dry', '1718000202')
        self._subscribe(customer)
        rows = build_unassigned_digest_rows(meal_period='lunch')
        sent = notify_admins_unassigned_delivery_digest(
            rows=rows, meal_period='lunch', dry_run=True
        )
        self.assertFalse(sent)
        self.assertEqual(len(mail.outbox), 0)


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='noreply@befood.test',
    TIME_ZONE='Asia/Dhaka',
    FRONTEND_URL='https://app.befood.test',
)
class UnassignedDigestRunHelperTests(TestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='digest_run_admin',
            email='digest_run_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)

        self.plan = MealCategory.objects.create(
            meal_name='Digest Run Plan',
            total_price=Decimal('150.00'),
            meal_thumbnail=make_test_image('digest_run.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        settings_obj = OrderWalletSettings.load()
        settings_obj.test_meal_lifetime_quota = 0
        settings_obj.save(update_fields=['test_meal_lifetime_quota', 'updated_at'])
        self.service_date = date(2026, 12, 17)

    def _subscribe(self, customer):
        return CustomerSubscription.objects.create(
            customer=customer,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 11, 1),
        )

    def test_run_sends_once_and_blocks_second(self):
        customer = _make_customer('digest_run_user', '1718000301')
        self._subscribe(customer)

        first = run_unassigned_delivery_digest(
            meal_period='lunch',
            service_date=self.service_date,
            force=True,
        )
        self.assertEqual(first.candidate_count, 1)
        self.assertTrue(first.email_sent)
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(
            UnassignedDeliveryDigestRun.objects.filter(
                service_date=self.service_date,
                meal_period='lunch',
                status=UnassignedDeliveryDigestRun.Status.COMPLETED,
            ).exists()
        )

        second = run_unassigned_delivery_digest(
            meal_period='lunch',
            service_date=self.service_date,
            force=True,
        )
        self.assertTrue(second.already_completed)
        self.assertEqual(len(mail.outbox), 1)

    def test_lunch_and_dinner_independent(self):
        customer = _make_customer('digest_run_both', '1718000303')
        self._subscribe(customer)

        lunch = run_unassigned_delivery_digest(
            meal_period='lunch',
            service_date=self.service_date,
            force=True,
        )
        dinner = run_unassigned_delivery_digest(
            meal_period='dinner',
            service_date=self.service_date,
            force=True,
        )
        self.assertTrue(lunch.email_sent)
        self.assertTrue(dinner.email_sent)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            UnassignedDeliveryDigestRun.objects.filter(
                service_date=self.service_date,
                status=UnassignedDeliveryDigestRun.Status.COMPLETED,
            ).count(),
            2,
        )

    def test_empty_marks_complete_without_email(self):
        result = run_unassigned_delivery_digest(
            meal_period='lunch',
            service_date=self.service_date,
            force=True,
        )
        self.assertEqual(result.candidate_count, 0)
        self.assertFalse(result.email_sent)
        self.assertEqual(len(mail.outbox), 0)
        run = UnassignedDeliveryDigestRun.objects.get(
            service_date=self.service_date,
            meal_period='lunch',
        )
        self.assertEqual(run.status, UnassignedDeliveryDigestRun.Status.COMPLETED)
        self.assertFalse(run.email_sent)

        again = run_unassigned_delivery_digest(
            meal_period='lunch',
            service_date=self.service_date,
            force=True,
        )
        self.assertTrue(again.already_completed)
        self.assertEqual(len(mail.outbox), 0)

    def test_dry_run_skips_email_and_ledger(self):
        customer = _make_customer('digest_run_dry', '1718000302')
        self._subscribe(customer)
        result = run_unassigned_delivery_digest(
            meal_period='dinner',
            service_date=self.service_date,
            dry_run=True,
            force=True,
        )
        self.assertEqual(result.candidate_count, 1)
        self.assertFalse(result.email_sent)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(
            UnassignedDeliveryDigestRun.objects.filter(
                service_date=self.service_date,
                meal_period='dinner',
            ).exists()
        )

    def test_before_gate_skips_without_ledger(self):
        meal_off = MealOffSettings.load()
        meal_off.timezone = 'Asia/Dhaka'
        meal_off.lunch_off_time = time(10, 0)
        meal_off.save()
        tz = ZoneInfo('Asia/Dhaka')
        result = run_unassigned_delivery_digest(
            meal_period='lunch',
            service_date=self.service_date,
            now_local=datetime(2026, 12, 17, 10, 0, tzinfo=tz),
            force=False,
        )
        self.assertTrue(result.skipped_before_gate)
        self.assertFalse(result.email_sent)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(
            UnassignedDeliveryDigestRun.objects.filter(
                service_date=self.service_date,
                meal_period='lunch',
            ).exists()
        )


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='noreply@befood.test',
    TIME_ZONE='Asia/Dhaka',
    FRONTEND_URL='https://app.befood.test',
)
class UnassignedDigestCommandTests(TestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='digest_cmd_admin',
            email='digest_cmd_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)

        self.plan = MealCategory.objects.create(
            meal_name='Digest Cmd Plan',
            total_price=Decimal('150.00'),
            meal_thumbnail=make_test_image('digest_cmd.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        settings_obj = OrderWalletSettings.load()
        settings_obj.test_meal_lifetime_quota = 0
        settings_obj.save(update_fields=['test_meal_lifetime_quota', 'updated_at'])

    def test_command_success_path_sends_email(self):
        customer = _make_customer('digest_cmd_user', '1718000401', first_name='Salma')
        CustomerSubscription.objects.create(
            customer=customer,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 11, 1),
        )
        call_command(
            'send_unassigned_delivery_digest',
            meal_period='lunch',
            force=True,
            date='2026-12-17',
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Salma', mail.outbox[0].body)
        self.assertIn('lunch', mail.outbox[0].subject)

    def test_command_empty_path_skips_email(self):
        call_command(
            'send_unassigned_delivery_digest',
            meal_period='lunch',
            force=True,
            date='2026-12-17',
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_command_dry_run_no_mail(self):
        customer = _make_customer('digest_cmd_dry', '1718000402')
        CustomerSubscription.objects.create(
            customer=customer,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 11, 1),
        )
        call_command(
            'send_unassigned_delivery_digest',
            dry_run=True,
            force=True,
            meal_period='dinner',
            date='2026-12-17',
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_command_deprecated_slot_still_works(self):
        customer = _make_customer('digest_cmd_slot', '1718000403', first_name='Rafi')
        CustomerSubscription.objects.create(
            customer=customer,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 11, 1),
        )
        call_command(
            'send_unassigned_delivery_digest',
            slot='evening',
            force=True,
            meal_period='lunch',
            date='2026-12-18',
        )
        self.assertEqual(len(mail.outbox), 1)


class ManagedCronInstallerDigestTests(TestCase):
    def test_installer_contains_minute_digest_without_fixed_evening_night(self):
        root = Path(__file__).resolve().parents[2]
        installer = (root / 'scripts' / 'cron' / 'install_managed_cron.sh').read_text(
            encoding='utf-8'
        )
        wrapper = root / 'scripts' / 'cron' / 'run_unassigned_delivery_digest.sh'
        self.assertTrue(wrapper.exists())
        wrapper_text = wrapper.read_text(encoding='utf-8')

        self.assertIn('run_unassigned_delivery_digest.sh', installer)
        self.assertIn('* * * * * ${UNASSIGNED_DIGEST_RUNNER}', installer)
        self.assertNotIn('0 12 * * * ${UNASSIGNED_DIGEST_RUNNER}', installer)
        self.assertNotIn('0 16 * * * ${UNASSIGNED_DIGEST_RUNNER}', installer)
        self.assertNotIn('evening', installer)
        self.assertNotIn('night', installer)
        self.assertIn('0 9 * * *', installer)
        self.assertIn('0 17 * * *', installer)
        self.assertIn('0 2 * * *', installer)
        self.assertIn('0 14 * * *', installer)
        self.assertNotIn('CRON_TZ=', installer)
        self.assertIn('CRON_TZ is not used', installer)

        self.assertTrue(wrapper_text.startswith('#!/usr/bin/env bash'))
        self.assertNotIn('\r', wrapper_text)
        self.assertIn('_cron_env.sh', wrapper_text)
        self.assertIn('PYTHON_BIN=', wrapper_text)
        self.assertIn('send_unassigned_delivery_digest', wrapper_text)
        self.assertIn('cron-unassigned-delivery-digest.log', wrapper_text)
        self.assertIn('flock', wrapper_text)
        self.assertNotIn('python manage.py', wrapper_text)
        self.assertIn('${PYTHON_BIN}', wrapper_text)
        self.assertNotIn('--slot', wrapper_text)
        self.assertNotIn('evening', wrapper_text)
        self.assertNotIn('night', wrapper_text)
