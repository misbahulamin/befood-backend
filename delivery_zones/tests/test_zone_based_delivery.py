from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from delivery_zones.models import DeliveryLocation, DeliveryZone
from delivery_zones.services.assignment import (
    assign_customer_location,
    clear_customer_location,
    derived_zone,
)
from delivery_zones.services.errors import DeliveryZoneError
from delivery_zones.services.locations import (
    create_location,
    delete_location_if_empty,
    move_location_to_zone,
    update_location,
)
from delivery_zones.services.ops import build_ops_summary
from delivery_zones.services.zones import (
    assign_delivery_man,
    create_zone,
    delete_zone_if_empty,
)
from meals.models import (
    Ingredient,
    MealCategory,
    MealCycle,
    MealCyclePlan,
    MonthlyMenuSchedule,
    MonthlyMenuSlot,
    MonthlyMenuSlotItem,
)
from orders.models import CustomerSubscription, GuestMealOrder, OrderDelivery
from user_management.models import (
    AdminProfile,
    CustomerDeliveryPlace,
    CustomerProfile,
    RiderProfile,
)


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


class DeliveryZoneServiceTests(TestCase):
    def setUp(self):
        Group.objects.get_or_create(name='DELIVERY_MAN')
        rider_user = User.objects.create_user(
            username='rider1',
            email='rider1@example.com',
            password='StrongPassword123',
            first_name='Rahim',
            is_active=True,
        )
        self.rider = RiderProfile.objects.create(
            user=rider_user,
            phone='1711000001',
            approval_status=RiderProfile.ApprovalStatus.APPROVED,
            is_verified=True,
            is_email_verified=True,
            verified_at=timezone.now(),
        )
        pending_user = User.objects.create_user(
            username='rider_pending',
            email='pending@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.pending_rider = RiderProfile.objects.create(
            user=pending_user,
            phone='1711000002',
            approval_status=RiderProfile.ApprovalStatus.PENDING,
            is_verified=False,
            is_email_verified=True,
        )

    def test_create_zone_and_priority_uniqueness(self):
        z1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        self.assertEqual(z1.priority, 1)
        with self.assertRaises(DeliveryZoneError) as ctx:
            create_zone(name='Zone X', code='zone-x', priority=1)
        self.assertEqual(ctx.exception.code, 'PRIORITY_CONFLICT')

    def test_assign_rider_uniqueness_and_approval(self):
        z1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        z2 = create_zone(name='Zone 2', code='zone-2', priority=2)
        assign_delivery_man(z1, delivery_man_public_id=self.rider.public_id)
        z1.refresh_from_db()
        self.assertEqual(z1.assigned_delivery_man_id, self.rider.pk)

        with self.assertRaises(DeliveryZoneError) as ctx:
            assign_delivery_man(z2, delivery_man_public_id=self.rider.public_id)
        self.assertEqual(ctx.exception.code, 'DELIVERY_MAN_ALREADY_ASSIGNED')

        with self.assertRaises(DeliveryZoneError) as ctx2:
            assign_delivery_man(z2, delivery_man_public_id=self.pending_rider.public_id)
        self.assertEqual(ctx2.exception.code, 'DELIVERY_MAN_NOT_APPROVED')

    def test_delete_zone_with_locations_blocked(self):
        zone = create_zone(name='Zone 1', code='zone-1', priority=1)
        create_location(name='Chawkbazar', zone_public_id=zone.public_id, priority=1)
        with self.assertRaises(DeliveryZoneError) as ctx:
            delete_zone_if_empty(zone)
        self.assertEqual(ctx.exception.code, 'ZONE_HAS_LOCATIONS')


class DeliveryLocationCascadeTests(TestCase):
    def setUp(self):
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        user = User.objects.create_user(
            username='cust1',
            email='cust1@example.com',
            password='StrongPassword123',
            first_name='Karim',
            is_active=True,
        )
        user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=user,
            phone='1712000001',
            is_email_verified=True,
        )
        self.zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        self.zone2 = create_zone(name='Zone 2', code='zone-2', priority=2)
        self.location = create_location(
            name='Chawkbazar',
            zone_public_id=self.zone1.public_id,
            priority=1,
        )
        assign_customer_location(self.customer, location_public_id=self.location.public_id)

    def test_cascade_on_location_move(self):
        self.assertEqual(derived_zone(self.customer).pk, self.zone1.pk)
        move_location_to_zone(self.location, zone_public_id=self.zone2.public_id)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.delivery_location_id, self.location.pk)
        self.assertEqual(derived_zone(self.customer).pk, self.zone2.pk)

    def test_delete_location_with_customers_blocked(self):
        with self.assertRaises(DeliveryZoneError) as ctx:
            delete_location_if_empty(self.location)
        self.assertEqual(ctx.exception.code, 'LOCATION_HAS_CUSTOMERS')

    def test_inactive_location_assign_rejected(self):
        update_location(self.location, status=DeliveryLocation.Status.INACTIVE)
        clear_customer_location(self.customer)
        with self.assertRaises(DeliveryZoneError) as ctx:
            assign_customer_location(
                self.customer, location_public_id=self.location.public_id
            )
        self.assertEqual(ctx.exception.code, 'LOCATION_INACTIVE')


class DeliveryZoneAPITests(APITestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='dz_admin',
            email='dz_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_token = Token.objects.create(user=self.admin_user)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.customer_user = User.objects.create_user(
            username='dz_cust',
            email='dz_cust@example.com',
            password='StrongPassword123',
            first_name='Rahim',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1713000001',
            is_email_verified=True,
        )
        self.customer_token = Token.objects.create(user=self.customer_user)

        Group.objects.get_or_create(name='DELIVERY_MAN')
        rider_user = User.objects.create_user(
            username='dz_rider',
            email='dz_rider@example.com',
            password='StrongPassword123',
            first_name='Rider',
            is_active=True,
        )
        rider_user.groups.add(Group.objects.get(name='DELIVERY_MAN'))
        self.rider = RiderProfile.objects.create(
            user=rider_user,
            phone='1713000002',
            approval_status=RiderProfile.ApprovalStatus.APPROVED,
            is_verified=True,
            is_email_verified=True,
            verified_at=timezone.now(),
        )
        self.rider_token = Token.objects.create(user=rider_user)

        self.plan = MealCategory.objects.create(
            meal_name='Student Package',
            total_price=Decimal('2737.00'),
            meal_thumbnail=make_test_image('dz_plan.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        self.service_date = date(2026, 9, 18)

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')

    def _auth_rider(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.rider_token.key}')

    def _auth_customer(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.customer_token.key}')

    def test_admin_zone_location_crud_and_permissions(self):
        resp = self.client.post(
            '/api/v1/web/delivery-zones/',
            {'name': 'Zone 1', 'code': 'zone-1', 'priority': 1},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

        self._auth_admin()
        resp = self.client.post(
            '/api/v1/web/delivery-zones/',
            {'name': 'Zone 1', 'code': 'zone-1', 'priority': 1},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        zone_id = resp.data['public_id']

        resp = self.client.post(
            '/api/v1/web/delivery-locations/',
            {
                'name': 'Chawkbazar',
                'zone_public_id': zone_id,
                'priority': 1,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        location_id = resp.data['public_id']

        resp = self.client.patch(
            f'/api/v1/web/delivery-zones/{zone_id}/assign-delivery-man/',
            {'delivery_man_public_id': str(self.rider.public_id)},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            resp.data['assigned_delivery_man']['public_id'], str(self.rider.public_id)
        )

        resp = self.client.patch(
            f'/api/v1/web/customers/{self.customer.public_id}/delivery-location/',
            {'delivery_location_public_id': location_id},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['delivery_location']['name'], 'Chawkbazar')
        self.assertEqual(resp.data['delivery_zone']['public_id'], zone_id)

        detail = self.client.get(f'/api/v1/web/customers/{self.customer.public_id}/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data['delivery_location']['public_id'], location_id)
        self.assertEqual(detail.data['delivery_zone']['public_id'], zone_id)

        listed = self.client.get(
            '/api/v1/web/customers/',
            {'zone_public_id': zone_id},
        )
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        ids = [row['public_id'] for row in listed.data['results']]
        self.assertIn(str(self.customer.public_id), ids)

        locations_listed = self.client.get(
            '/api/v1/web/delivery-locations/',
            {'zone_public_id': zone_id},
        )
        self.assertEqual(locations_listed.status_code, status.HTTP_200_OK)
        location_row = next(
            row
            for row in locations_listed.data['results']
            if row['public_id'] == location_id
        )
        self.assertEqual(location_row['customer_count'], 1)

    def test_inactive_location_assign_api(self):
        self._auth_admin()
        zone = create_zone(name='Zone 1', code='zone-1', priority=1)
        location = create_location(
            name='DC Road', zone_public_id=zone.public_id, priority=1
        )
        update_location(location, status=DeliveryLocation.Status.INACTIVE)
        resp = self.client.patch(
            f'/api/v1/web/customers/{self.customer.public_id}/delivery-location/',
            {'delivery_location_public_id': str(location.public_id)},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(resp.data['error_code'], 'LOCATION_INACTIVE')

    def _seed_delivery(self, customer, location, meal_period='lunch'):
        assign_customer_location(customer, location_public_id=location.public_id)
        subscription = CustomerSubscription.objects.filter(
            customer=customer,
            status=CustomerSubscription.Status.ACTIVE,
        ).first()
        if subscription is None:
            subscription = CustomerSubscription.objects.create(
                customer=customer,
                meal=self.plan,
                meal_name_snapshot=self.plan.meal_name,
                meal_period_snapshot='both',
                status=CustomerSubscription.Status.ACTIVE,
                started_on=self.service_date,
            )
        return OrderDelivery.objects.create(
            subscription=subscription,
            service_date=self.service_date,
            meal_period=meal_period,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
            delivery_label_snapshot='Home',
            delivery_full_address_snapshot='House 1',
            delivery_area_snapshot=location.name,
            delivery_city_snapshot='Chattogram',
        )

    def test_ops_summary_and_board(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        zone2 = create_zone(name='Zone 2', code='zone-2', priority=2)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        loc2 = create_location(
            name='DC Road', zone_public_id=zone1.public_id, priority=2
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        self._seed_delivery(self.customer, loc1, 'lunch')
        other_user = User.objects.create_user(
            username='dz_cust2',
            email='dz_cust2@example.com',
            password='StrongPassword123',
            first_name='Abul',
            is_active=True,
        )
        other = CustomerProfile.objects.create(
            user=other_user,
            phone='1713000003',
            is_email_verified=True,
        )
        self._seed_delivery(other, loc2, 'lunch')

        unassigned_user = User.objects.create_user(
            username='dz_cust3',
            email='dz_cust3@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        unassigned = CustomerProfile.objects.create(
            user=unassigned_user,
            phone='1713000004',
            is_email_verified=True,
        )
        sub = CustomerSubscription.objects.create(
            customer=unassigned,
            meal=self.plan,
            meal_name_snapshot=self.plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=self.service_date,
        )
        OrderDelivery.objects.create(
            subscription=sub,
            service_date=self.service_date,
            meal_period='lunch',
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
        )

        summary = build_ops_summary(
            service_date=self.service_date, meal_period='lunch'
        )
        self.assertEqual(summary['unassigned_location_count'], 1)
        zone_payload = next(z for z in summary['zones'] if z['code'] == 'zone-1')
        self.assertEqual(zone_payload['counts']['scheduled'], 2)
        self.assertEqual(len(zone_payload['locations']), 2)

        resp = self.client.get(
            '/api/v1/web/delivery-zones/ops/summary/',
            {
                'service_date': self.service_date.isoformat(),
                'meal_period': 'lunch',
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['unassigned_location_count'], 1)

        # Today-board zone filter
        board = self.client.get(
            '/api/v1/web/orders/today-board/',
            {
                'service_date': self.service_date.isoformat(),
                'meal_period': 'lunch',
                'zone_public_id': str(zone1.public_id),
            },
        )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        self.assertEqual(len(board.data), 2)

        legacy = self.client.get(
            '/api/v1/web/orders/today-board/',
            {
                'service_date': self.service_date.isoformat(),
                'meal_period': 'lunch',
            },
        )
        self.assertEqual(legacy.status_code, status.HTTP_200_OK)
        self.assertEqual(len(legacy.data), 3)

        # Deliveryman board (active meal only; client date/period ignored)
        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            rider_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {
                    'service_date': self.service_date.isoformat(),
                    'meal_period': 'dinner',
                },
            )
        self.assertEqual(rider_board.status_code, status.HTTP_200_OK)
        self.assertEqual(rider_board.data['active_meal_period'], 'lunch')
        self.assertEqual(rider_board.data['total_count'], 2)
        self.assertNotIn('dinner', rider_board.data['periods'])
        self.assertEqual(rider_board.data['periods']['lunch']['total_count'], 2)
        locations = rider_board.data['periods']['lunch']['locations']
        self.assertEqual(locations[0]['location_name'], 'Chawkbazar')
        self.assertEqual(locations[1]['location_name'], 'DC Road')
        customer_row = locations[0]['sub_locations'][0]['customers'][0]
        self.assertEqual(customer_row['customer_phone'], '1713000001')
        self.assertNotIn('wallet_balance', customer_row)
        self.assertEqual(customer_row['meal_name'], 'Student Package')
        self.assertEqual(customer_row['menu_items_label'], '')

        # Customer denied
        self._auth_customer()
        denied = self.client.get(
            '/user_management/deliveryman/deliveries/today-board/',
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        # No zone → empty
        DeliveryZone.objects.filter(pk=zone1.pk).update(assigned_delivery_man=None)
        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            empty = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
            )
        self.assertEqual(empty.status_code, status.HTTP_200_OK)
        self.assertIsNone(empty.data['zone'])
        self.assertEqual(empty.data['periods'], {})
        self.assertEqual(empty.data['total_count'], 0)

        # zone2 unused to silence lint
        self.assertTrue(DeliveryZone.objects.filter(pk=zone2.pk).exists())

    def test_deliveryman_board_pre_lunch_empty_and_dinner_only(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        self._seed_delivery(self.customer, loc1, 'lunch')
        self._seed_delivery(self.customer, loc1, 'dinner')

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, None),
        ):
            empty = self.client.get('/user_management/deliveryman/deliveries/today-board/')
        self.assertEqual(empty.status_code, status.HTTP_200_OK)
        self.assertIsNone(empty.data['active_meal_period'])
        self.assertEqual(empty.data['periods'], {})
        self.assertIn('No active meal', empty.data.get('message', ''))

        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.DINNER),
        ):
            dinner_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/'
            )
        self.assertEqual(dinner_board.status_code, status.HTTP_200_OK)
        self.assertEqual(dinner_board.data['active_meal_period'], 'dinner')
        self.assertEqual(dinner_board.data['total_count'], 1)
        self.assertIn('dinner', dinner_board.data['periods'])
        self.assertNotIn('lunch', dinner_board.data['periods'])

    def _seed_published_lunch_menu(self, *ingredient_names: str):
        ingredients = []
        for name in ingredient_names:
            ingredients.append(
                Ingredient.objects.create(
                    name=name,
                    price_per_kg=Decimal('100.00'),
                    customers_per_kg=Decimal('5.00'),
                    is_active=True,
                )
            )
        cycle = MealCycle.objects.create(
            year=self.service_date.year, month=self.service_date.month
        )
        plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.plan,
            status=MealCyclePlan.Status.FINALIZED,
        )
        schedule = MonthlyMenuSchedule.objects.create(
            plan=plan,
            status=MonthlyMenuSchedule.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        slot = MonthlyMenuSlot.objects.create(
            schedule=schedule,
            service_date=self.service_date,
            meal_period=MonthlyMenuSlot.MealPeriod.LUNCH,
        )
        for ingredient in ingredients:
            MonthlyMenuSlotItem.objects.create(slot=slot, ingredient=ingredient)
        return slot

    def test_deliveryman_board_menu_label_and_no_wallet(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        self._seed_delivery(self.customer, loc1, 'lunch')
        self._seed_published_lunch_menu('vat', 'dhal', 'vegetable', 'chicken')

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/'
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        row = board.data['periods']['lunch']['locations'][0]['sub_locations'][0]['customers'][0]
        self.assertNotIn('wallet_balance', row)
        self.assertEqual(row['meal_name'], 'Student Package')
        self.assertEqual(
            row['menu_items_label'],
            'chicken + dhal + vat + vegetable',
        )

    def test_deliveryman_board_includes_building_floor_flat_from_place(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed_delivery(self.customer, loc1, 'lunch')
        place = CustomerDeliveryPlace.objects.create(
            customer_profile=self.customer,
            label='Home',
            full_address='Mcs tower,muradpur Chittagong',
            area='Muradpur',
            city='Chittagong',
            building_name='Me likely hostel',
            floor='5',
            flat_number='619',
        )
        delivery.delivery_place = place
        delivery.delivery_full_address_snapshot = 'Mcs tower,muradpur Chittagong'
        delivery.save(
            update_fields=[
                'delivery_place',
                'delivery_full_address_snapshot',
                'updated_at',
            ]
        )

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/'
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        row = board.data['periods']['lunch']['locations'][0]['sub_locations'][0][
            'customers'
        ][0]
        self.assertEqual(row['full_address'], 'Mcs tower,muradpur Chittagong')
        self.assertEqual(row['building_name'], 'Me likely hostel')
        self.assertEqual(row['floor'], '5')
        self.assertEqual(row['flat_number'], '619')

    def test_deliveryman_board_empty_building_floor_flat_when_missing(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        self._seed_delivery(self.customer, loc1, 'lunch')

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/'
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        row = board.data['periods']['lunch']['locations'][0]['sub_locations'][0][
            'customers'
        ][0]
        self.assertEqual(row['full_address'], 'House 1')
        self.assertIn('building_name', row)
        self.assertIn('floor', row)
        self.assertIn('flat_number', row)
        self.assertEqual(row['building_name'], '')
        self.assertEqual(row['floor'], '')
        self.assertEqual(row['flat_number'], '')

    def test_deliveryman_board_omits_low_balance_blocked_customers(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        self._seed_delivery(self.customer, loc1, 'lunch')

        blocked_user = User.objects.create_user(
            username='dz_blocked',
            email='dz_blocked@example.com',
            password='StrongPassword123',
            first_name='Blocked',
            is_active=True,
        )
        blocked = CustomerProfile.objects.create(
            user=blocked_user,
            phone='1713000044',
            is_email_verified=True,
            meal_service_blocked_low_balance=True,
        )
        self._seed_delivery(blocked, loc1, 'lunch')

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/'
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        self.assertEqual(board.data['total_count'], 1)
        self.assertEqual(board.data['periods']['lunch']['total_count'], 1)
        locations = board.data['periods']['lunch']['locations']
        self.assertEqual(len(locations), 1)
        self.assertEqual(locations[0]['delivery_count'], 1)
        phones = [row['customer_phone'] for row in locations[0]['sub_locations'][0]['customers']]
        self.assertEqual(phones, ['1713000001'])

    def test_deliveryman_board_all_blocked_yields_empty_period(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        self.customer.meal_service_blocked_low_balance = True
        self.customer.save(update_fields=['meal_service_blocked_low_balance'])
        self._seed_delivery(self.customer, loc1, 'lunch')

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/'
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        self.assertEqual(board.data['active_meal_period'], 'lunch')
        self.assertEqual(board.data['zone']['code'], 'zone-1')
        self.assertEqual(board.data['total_count'], 0)
        self.assertEqual(board.data['periods']['lunch']['total_count'], 0)
        self.assertEqual(board.data['periods']['lunch']['locations'], [])

    def test_deliveryman_delivered_board_keeps_meal_stop_blocked_completed(self):
        """Delivered history stays visible after customer becomes meal-stop blocked."""
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        delivery = self._seed_delivery(self.customer, loc1, 'lunch')
        delivery.status = OrderDelivery.DeliveryStatus.DELIVERED
        delivery.marked_at = timezone.now()
        delivery.delivered_at = timezone.now()
        delivery.delivered_by_rider = self.rider
        delivery.save()

        blocked_user = User.objects.create_user(
            username='dz_blocked_sched',
            email='dz_blocked_sched@example.com',
            password='StrongPassword123',
            first_name='BlockedSched',
            is_active=True,
        )
        blocked = CustomerProfile.objects.create(
            user=blocked_user,
            phone='1713000045',
            is_email_verified=True,
            meal_service_blocked_low_balance=True,
        )
        self._seed_delivery(blocked, loc1, 'lunch')

        self.customer.meal_service_blocked_low_balance = True
        self.customer.save(update_fields=['meal_service_blocked_low_balance'])

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            delivered_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'delivered'},
            )
            scheduled_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'scheduled'},
            )

        self.assertEqual(delivered_board.status_code, status.HTTP_200_OK)
        self.assertEqual(delivered_board.data['total_count'], 1)
        delivered_ids = {
            row['delivery_public_id']
            for loc in delivered_board.data['periods']['lunch']['locations']
            for sub in loc['sub_locations']
            for row in sub['customers']
        }
        self.assertEqual(delivered_ids, {str(delivery.public_id)})

        self.assertEqual(scheduled_board.status_code, status.HTTP_200_OK)
        self.assertEqual(scheduled_board.data['total_count'], 0)

    def test_deliveryman_mark_delivery_zone_scoped_and_idempotent(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        zone2 = create_zone(name='Zone 2', code='zone-2', priority=2)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        loc2 = create_location(
            name='Other', zone_public_id=zone2.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed_delivery(self.customer, loc1, 'lunch')

        other_user = User.objects.create_user(
            username='dz_foreign',
            email='dz_foreign@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        foreign_customer = CustomerProfile.objects.create(
            user=other_user,
            phone='1713000099',
            is_email_verified=True,
        )
        foreign = self._seed_delivery(foreign_customer, loc2, 'lunch')

        self._auth_rider()
        # Foreign zone denied
        denied = self.client.post(
            f'/user_management/deliveryman/deliveries/{foreign.public_id}/mark/',
            {'status': 'delivered'},
            format='json',
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ), patch(
            'notifications.services.meal_delivery_notifications.notify_meal_delivered',
            return_value=None,
        ):
            first = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
            self.assertEqual(first.status_code, status.HTTP_200_OK)
            self.assertEqual(first.data['status'], 'delivered')

            second = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
            self.assertEqual(second.status_code, status.HTTP_200_OK)
            self.assertEqual(second.data['status'], 'delivered')

        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.DELIVERED)
        self.assertEqual(delivery.delivered_by_rider_id, self.rider.pk)
        self.assertIsNotNone(delivery.marked_at)
        self.assertIsNotNone(delivery.delivered_at)

    def test_deliveryman_mark_rejects_low_balance_blocked_customer(self):
        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        self.customer.meal_service_blocked_low_balance = True
        self.customer.save(update_fields=['meal_service_blocked_low_balance'])
        delivery = self._seed_delivery(self.customer, loc1, 'lunch')

        self._auth_rider()
        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ) as charge_mock:
            resp = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
        self.assertEqual(resp.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(resp.data['error_code'], 'MEAL_SERVICE_BLOCKED_LOW_BALANCE')
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SCHEDULED)
        charge_mock.assert_not_called()

    def test_deliveryman_mark_then_auto_delivery_no_double_charge(self):
        from orders.services.auto_meal_delivery import run_auto_delivery

        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed_delivery(self.customer, loc1, 'lunch')

        self._auth_rider()
        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ), patch(
            'notifications.services.meal_delivery_notifications.notify_meal_delivered',
            return_value=None,
        ):
            first = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
            self.assertEqual(first.status_code, status.HTTP_200_OK)

            result = run_auto_delivery(
                service_date=self.service_date,
                meal_period=OrderDelivery.MealPeriod.LUNCH,
                acquire_lock=False,
            )

        self.assertEqual(result.candidate_count, 0)
        self.assertEqual(result.delivered, 0)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.DELIVERED)

    def test_admin_mark_still_allows_low_balance_blocked_customer(self):
        from orders.services.order_delivery import mark_delivery

        self._auth_admin()
        zone1 = create_zone(name='Zone 1', code='zone-1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        self.customer.meal_service_blocked_low_balance = True
        self.customer.save(update_fields=['meal_service_blocked_low_balance'])
        delivery = self._seed_delivery(self.customer, loc1, 'lunch')

        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ):
            updated = mark_delivery(
                delivery,
                OrderDelivery.DeliveryStatus.DELIVERED,
                marked_by=self.admin_user,
            )
        self.assertEqual(updated.status, OrderDelivery.DeliveryStatus.DELIVERED)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.DELIVERED)

    def test_deliveryman_assign_zone_api(self):
        self._auth_admin()
        zone = create_zone(name='Zone 1', code='zone-1', priority=1)
        resp = self.client.patch(
            f'/user_management/admin/deliverymen/{self.rider.public_id}/assign-zone/',
            {'zone_public_id': str(zone.public_id)},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['assigned_zone']['public_id'], str(zone.public_id))

    def test_reorder_locations_shifts_the_full_sequence(self):
        self._auth_admin()
        zone = self.client.post(
            '/api/v1/web/delivery-zones/',
            {'name': 'Zone 2', 'code': 'zone-2', 'priority': 2},
            format='json',
        )
        self.assertEqual(zone.status_code, status.HTTP_201_CREATED)
        zone_id = zone.data['public_id']
        names = ['Zamal Khan', 'IUC', 'Chawkbazar', 'Olikha', 'Khpashgola']
        public_ids = []
        for index, name in enumerate(names, start=1):
            created = self.client.post(
                '/api/v1/web/delivery-locations/',
                {
                    'name': name,
                    'zone_public_id': zone_id,
                    'priority': index,
                    'centroid_latitude': f'22.35000{index}',
                    'centroid_longitude': f'91.78000{index}',
                },
                format='json',
            )
            self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
            public_ids.append(created.data['public_id'])
            self.assertEqual(
                Decimal(created.data['centroid_latitude']),
                Decimal(f'22.35000{index}'),
            )

        moved = [public_ids[4], *public_ids[:4]]
        partial = self.client.patch(
            f'/api/v1/web/delivery-zones/{zone_id}/locations/reorder/',
            {
                'locations': [
                    {'public_id': public_id, 'priority': index}
                    for index, public_id in enumerate(moved[:4], start=1)
                ]
            },
            format='json',
        )
        self.assertEqual(partial.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(
            DeliveryLocation.objects.get(public_id=public_ids[0]).priority,
            1,
        )

        reordered = self.client.patch(
            f'/api/v1/web/delivery-zones/{zone_id}/locations/reorder/',
            {
                'locations': [
                    {'public_id': public_id, 'priority': index}
                    for index, public_id in enumerate(moved, start=1)
                ]
            },
            format='json',
        )
        self.assertEqual(reordered.status_code, status.HTTP_200_OK, reordered.data)

        reloaded = self.client.get(
            '/api/v1/web/delivery-locations/',
            {'zone_public_id': zone_id, 'page_size': 100},
        )
        self.assertEqual(reloaded.status_code, status.HTTP_200_OK)
        by_id = {row['public_id']: row for row in reloaded.data['results']}
        self.assertEqual(by_id[public_ids[4]]['name'], 'Khpashgola')
        self.assertEqual(by_id[public_ids[4]]['priority'], 1)
        self.assertEqual(by_id[public_ids[0]]['priority'], 2)
        self.assertEqual(by_id[public_ids[1]]['priority'], 3)
        self.assertEqual(by_id[public_ids[2]]['priority'], 4)
        self.assertEqual(by_id[public_ids[3]]['priority'], 5)
        self.assertEqual(
            DeliveryLocation.objects.get(public_id=public_ids[4]).priority,
            1,
        )

class DeliverymanTodayOpsTests(APITestCase):
    """Pending/delivered tabs, today-summary, package fields (deliveryman-today-delivery-ops)."""

    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='ops_admin',
            email='ops_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.customer_user = User.objects.create_user(
            username='ops_cust',
            email='ops_cust@example.com',
            password='StrongPassword123',
            first_name='Karim',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1714000001',
            is_email_verified=True,
        )

        Group.objects.get_or_create(name='DELIVERY_MAN')
        rider_user = User.objects.create_user(
            username='ops_rider',
            email='ops_rider@example.com',
            password='StrongPassword123',
            first_name='Rahim',
            last_name='Khan',
            is_active=True,
        )
        rider_user.groups.add(Group.objects.get(name='DELIVERY_MAN'))
        self.rider = RiderProfile.objects.create(
            user=rider_user,
            phone='1714000002',
            approval_status=RiderProfile.ApprovalStatus.APPROVED,
            is_verified=True,
            is_email_verified=True,
            verified_at=timezone.now(),
        )
        self.rider_token = Token.objects.create(user=rider_user)

        other_rider_user = User.objects.create_user(
            username='ops_rider2',
            email='ops_rider2@example.com',
            password='StrongPassword123',
            first_name='Other',
            is_active=True,
        )
        other_rider_user.groups.add(Group.objects.get(name='DELIVERY_MAN'))
        self.other_rider = RiderProfile.objects.create(
            user=other_rider_user,
            phone='1714000003',
            approval_status=RiderProfile.ApprovalStatus.APPROVED,
            is_verified=True,
            is_email_verified=True,
            verified_at=timezone.now(),
        )
        self.other_rider_token = Token.objects.create(user=other_rider_user)

        self.plan = MealCategory.objects.create(
            meal_name='Student Package',
            total_price=Decimal('2737.00'),
            meal_thumbnail=make_test_image('ops_student.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        self.plan_regular = MealCategory.objects.create(
            meal_name='Regular Package',
            total_price=Decimal('3500.00'),
            meal_thumbnail=make_test_image('ops_regular.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        self.service_date = date(2026, 9, 18)

    def _auth_rider(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.rider_token.key}')

    def _auth_other_rider(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.other_rider_token.key}')

    def _seed(self, customer, location, meal_period='lunch', plan=None):
        plan = plan or self.plan
        assign_customer_location(customer, location_public_id=location.public_id)
        subscription = CustomerSubscription.objects.create(
            customer=customer,
            meal=plan,
            meal_name_snapshot=plan.meal_name,
            meal_period_snapshot='both',
            status=CustomerSubscription.Status.ACTIVE,
            started_on=self.service_date,
        )
        return OrderDelivery.objects.create(
            subscription=subscription,
            service_date=self.service_date,
            meal_period=meal_period,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
            delivery_label_snapshot='Home',
            delivery_full_address_snapshot='House 1',
            delivery_area_snapshot=location.name,
            delivery_city_snapshot='Chattogram',
        )

    def test_pending_vs_delivered_board_and_mark_moves_stop(self):
        zone1 = create_zone(name='Zone 1', code='ops-z1', priority=1)
        zone2 = create_zone(name='Zone 2', code='ops-z2', priority=2)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        loc2 = create_location(
            name='Foreign Loc', zone_public_id=zone2.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        d1 = self._seed(self.customer, loc1, 'lunch')
        other_user = User.objects.create_user(
            username='ops_foreign_c',
            email='ops_foreign_c@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        foreign_customer = CustomerProfile.objects.create(
            user=other_user,
            phone='1714000099',
            is_email_verified=True,
        )
        foreign = self._seed(foreign_customer, loc2, 'lunch')

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            pending = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'scheduled'},
            )
            delivered_empty = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'delivered'},
            )

        self.assertEqual(pending.status_code, status.HTTP_200_OK)
        self.assertEqual(pending.data['total_count'], 1)
        row = pending.data['periods']['lunch']['locations'][0]['sub_locations'][0]['customers'][0]
        self.assertEqual(row['delivery_public_id'], str(d1.public_id))
        self.assertEqual(row['package_name'], 'Student Package')
        self.assertEqual(row['meal_name'], 'Student Package')
        self.assertEqual(row['package_public_id'], str(self.plan.public_id))
        self.assertIn('status', row)
        self.assertIsNone(row['delivered_at'])
        self.assertEqual(delivered_empty.data['total_count'], 0)

        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ), patch(
            'notifications.services.meal_delivery_notifications.notify_meal_delivered',
            return_value=None,
        ):
            mark = self.client.post(
                f'/user_management/deliveryman/deliveries/{d1.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
        self.assertEqual(mark.status_code, status.HTTP_200_OK)

        # Foreign zone never on board / mark
        denied = self.client.post(
            f'/user_management/deliveryman/deliveries/{foreign.public_id}/mark/',
            {'status': 'delivered'},
            format='json',
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            pending2 = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
            )
            delivered = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'delivered'},
            )

        self.assertEqual(pending2.data['total_count'], 0)
        self.assertEqual(delivered.data['total_count'], 1)
        drow = delivered.data['periods']['lunch']['locations'][0]['sub_locations'][0]['customers'][0]
        self.assertEqual(drow['delivery_public_id'], str(d1.public_id))
        self.assertIsNotNone(drow['delivered_at'])
        self.assertEqual(drow['delivered_by_rider_public_id'], str(self.rider.public_id))
        self.assertEqual(drow['delivered_by_name'], 'Rahim Khan')
        public_ids = {
            c['delivery_public_id']
            for loc in delivered.data['periods']['lunch']['locations']
            for sub in loc['sub_locations']
            for c in sub['customers']
        }
        self.assertNotIn(str(foreign.public_id), public_ids)

    def test_today_summary_metrics_and_package_breakdown(self):
        zone1 = create_zone(name='Zone 1', code='ops-sum-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        d1 = self._seed(self.customer, loc1, 'lunch', plan=self.plan)
        other_user = User.objects.create_user(
            username='ops_cust2',
            email='ops_cust2@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        c2 = CustomerProfile.objects.create(
            user=other_user, phone='1714000011', is_email_verified=True
        )
        d2 = self._seed(c2, loc1, 'lunch', plan=self.plan)
        other_user3 = User.objects.create_user(
            username='ops_cust3',
            email='ops_cust3@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        c3 = CustomerProfile.objects.create(
            user=other_user3, phone='1714000012', is_email_verified=True
        )
        self._seed(c3, loc1, 'lunch', plan=self.plan_regular)

        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ), patch(
            'notifications.services.meal_delivery_notifications.notify_meal_delivered',
            return_value=None,
        ):
            from orders.services.order_delivery import mark_delivery

            mark_delivery(
                d1,
                OrderDelivery.DeliveryStatus.DELIVERED,
                marked_by=self.rider.user,
                rider=self.rider,
                logistics_source='deliveryman',
            )
            mark_delivery(
                d2,
                OrderDelivery.DeliveryStatus.DELIVERED,
                marked_by=self.rider.user,
                rider=self.rider,
                logistics_source='deliveryman',
            )

        self._auth_rider()
        with patch(
            'delivery_zones.services.today_summary.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            summary = self.client.get(
                '/user_management/deliveryman/deliveries/today-summary/',
                {'service_date': '2020-01-01', 'meal_period': 'dinner'},
            )

        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        self.assertEqual(summary.data['total'], 3)
        self.assertEqual(summary.data['delivered'], 2)
        self.assertEqual(summary.data['pending'], 1)
        self.assertEqual(summary.data['active_meal_period'], 'lunch')
        # Stop counts remain; additive box metrics are present (no guests seeded here).
        self.assertEqual(summary.data['regular_meal_quantity'], 3)
        self.assertEqual(summary.data['guest_meal_quantity'], 0)
        self.assertEqual(summary.data['total_meal_quantity'], 3)
        self.assertEqual(summary.data['delivered_meal_quantity'], 2)
        self.assertEqual(summary.data['pending_meal_quantity'], 1)
        by_name = {p['package_name']: p['count'] for p in summary.data['packages']}
        self.assertEqual(by_name['Student Package'], 2)
        self.assertEqual(by_name['Regular Package'], 1)

        # Other rider in different zone sees empty / not this summary
        zone2 = create_zone(name='Zone 2', code='ops-sum-z2', priority=2)
        assign_delivery_man(zone2, delivery_man_public_id=self.other_rider.public_id)
        self._auth_other_rider()
        with patch(
            'delivery_zones.services.today_summary.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            other_summary = self.client.get(
                '/user_management/deliveryman/deliveries/today-summary/',
            )
        self.assertEqual(other_summary.status_code, status.HTTP_200_OK)
        self.assertEqual(other_summary.data['total'], 0)
        self.assertEqual(other_summary.data['packages'], [])

        # Customer denied
        cust_token = Token.objects.create(user=self.customer_user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {cust_token.key}')
        denied = self.client.get(
            '/user_management/deliveryman/deliveries/today-summary/',
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_today_summary_keeps_delivered_after_meal_stop_blocks_pending(self):
        """Delivered KPI keeps completed stops; pending still omits meal-stop peers."""
        zone1 = create_zone(name='Zone 1', code='ops-mealstop-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        delivered = self._seed(self.customer, loc1, 'lunch', plan=self.plan)
        delivered.status = OrderDelivery.DeliveryStatus.DELIVERED
        delivered.marked_at = timezone.now()
        delivered.delivered_at = timezone.now()
        delivered.delivered_by_rider = self.rider
        delivered.save()

        peer_user = User.objects.create_user(
            username='ops_mealstop_peer',
            email='ops_mealstop_peer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        peer = CustomerProfile.objects.create(
            user=peer_user,
            phone='1714000031',
            is_email_verified=True,
            meal_service_blocked_low_balance=True,
        )
        self._seed(peer, loc1, 'lunch', plan=self.plan)

        self.customer.meal_service_blocked_low_balance = True
        self.customer.save(update_fields=['meal_service_blocked_low_balance'])

        self._auth_rider()
        with patch(
            'delivery_zones.services.today_summary.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            summary = self.client.get(
                '/user_management/deliveryman/deliveries/today-summary/',
            )

        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        self.assertEqual(summary.data['delivered'], 1)
        self.assertEqual(summary.data['pending'], 0)
        self.assertEqual(summary.data['total'], 1)

    def test_mark_delivered_then_meal_stop_keeps_delivered_history(self):
        """User scenario: mark → post-charge meal-stop → delivered board/summary stay."""
        zone1 = create_zone(name='Zone 1', code='ops-postcharge-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed(self.customer, loc1, 'lunch', plan=self.plan)

        blocked_peer_user = User.objects.create_user(
            username='ops_postcharge_peer',
            email='ops_postcharge_peer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        blocked_peer = CustomerProfile.objects.create(
            user=blocked_peer_user,
            phone='1714000032',
            is_email_verified=True,
            meal_service_blocked_low_balance=True,
        )
        self._seed(blocked_peer, loc1, 'lunch', plan=self.plan)

        self._auth_rider()
        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ), patch(
            'notifications.services.meal_delivery_notifications.notify_meal_delivered',
            return_value=None,
        ):
            mark = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
        self.assertEqual(mark.status_code, status.HTTP_200_OK)

        # Simulate post-charge meal-stop evaluation flipping the flag.
        self.customer.meal_service_blocked_low_balance = True
        self.customer.save(update_fields=['meal_service_blocked_low_balance'])

        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ), patch(
            'delivery_zones.services.today_summary.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            delivered_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'delivered'},
            )
            scheduled_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'scheduled'},
            )
            summary = self.client.get(
                '/user_management/deliveryman/deliveries/today-summary/',
            )

        self.assertEqual(delivered_board.status_code, status.HTTP_200_OK)
        self.assertEqual(delivered_board.data['total_count'], 1)
        delivered_ids = {
            row['delivery_public_id']
            for loc in delivered_board.data['periods']['lunch']['locations']
            for sub in loc['sub_locations']
            for row in sub['customers']
        }
        self.assertEqual(delivered_ids, {str(delivery.public_id)})

        self.assertEqual(scheduled_board.status_code, status.HTTP_200_OK)
        self.assertEqual(scheduled_board.data['total_count'], 0)

        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        self.assertEqual(summary.data['delivered'], 1)
        self.assertEqual(summary.data['pending'], 0)
        self.assertEqual(summary.data['total'], 1)

    def test_include_delivered_legacy_still_works(self):
        zone1 = create_zone(name='Zone 1', code='ops-legacy-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        d1 = self._seed(self.customer, loc1, 'lunch')
        d1.status = OrderDelivery.DeliveryStatus.DELIVERED
        d1.marked_at = timezone.now()
        d1.delivered_at = timezone.now()
        d1.delivered_by_rider = self.rider
        d1.save()
        self._seed(
            CustomerProfile.objects.create(
                user=User.objects.create_user(
                    username='ops_pend',
                    email='ops_pend@example.com',
                    password='StrongPassword123',
                    is_active=True,
                ),
                phone='1714000020',
                is_email_verified=True,
            ),
            loc1,
            'lunch',
        )

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            both = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'include_delivered': 'true'},
            )
        self.assertEqual(both.data['total_count'], 2)

    def test_board_and_summary_guest_meal_box_totals(self):
        zone1 = create_zone(name='Zone 1', code='ops-guest-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed(self.customer, loc1, 'lunch', plan=self.plan)

        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery.subscription,
            delivery=delivery,
            service_date=self.service_date,
            meal_period='lunch',
            quantity=2,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('140.00'),
            status=GuestMealOrder.Status.SCHEDULED,
        )
        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery.subscription,
            delivery=delivery,
            service_date=self.service_date,
            meal_period='lunch',
            quantity=3,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('210.00'),
            status=GuestMealOrder.Status.SCHEDULED,
        )
        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery.subscription,
            delivery=delivery,
            service_date=self.service_date,
            meal_period='lunch',
            quantity=9,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('630.00'),
            status=GuestMealOrder.Status.CANCELLED,
        )

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'scheduled'},
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        row = board.data['periods']['lunch']['locations'][0]['sub_locations'][0][
            'customers'
        ][0]
        self.assertEqual(row['meal_quantity'], 1)
        self.assertEqual(row['regular_meal_quantity'], 1)
        self.assertEqual(row['guest_quantity'], 5)
        self.assertEqual(row['total_meal_quantity'], 6)
        self.assertEqual(
            row['total_meal_quantity'],
            row['regular_meal_quantity'] + row['guest_quantity'],
        )

        with patch(
            'delivery_zones.services.today_summary.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            summary = self.client.get(
                '/user_management/deliveryman/deliveries/today-summary/',
            )
        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        # Stop counts unchanged.
        self.assertEqual(summary.data['total'], 1)
        self.assertEqual(summary.data['pending'], 1)
        self.assertEqual(summary.data['delivered'], 0)
        # Box metrics reconcile with board row.
        self.assertEqual(summary.data['regular_meal_quantity'], 1)
        self.assertEqual(summary.data['guest_meal_quantity'], 5)
        self.assertEqual(summary.data['total_meal_quantity'], 6)
        self.assertEqual(summary.data['pending_meal_quantity'], 6)
        self.assertEqual(summary.data['delivered_meal_quantity'], 0)
        self.assertEqual(summary.data['packages'][0]['count'], 1)

    def test_today_summary_guest_meal_box_totals_for_dinner(self):
        zone1 = create_zone(name='Zone 1', code='ops-guest-dinner-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed(self.customer, loc1, 'dinner', plan=self.plan)

        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery.subscription,
            delivery=delivery,
            service_date=self.service_date,
            meal_period='dinner',
            quantity=3,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('210.00'),
            status=GuestMealOrder.Status.SCHEDULED,
        )
        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery.subscription,
            delivery=delivery,
            service_date=self.service_date,
            meal_period='dinner',
            quantity=4,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('280.00'),
            status=GuestMealOrder.Status.CANCELLED,
        )

        self._auth_rider()
        with patch(
            'delivery_zones.services.today_summary.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.DINNER),
        ):
            summary = self.client.get(
                '/user_management/deliveryman/deliveries/today-summary/',
            )
        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        self.assertEqual(summary.data['active_meal_period'], 'dinner')
        self.assertEqual(summary.data['total'], 1)
        self.assertEqual(summary.data['regular_meal_quantity'], 1)
        self.assertEqual(summary.data['guest_meal_quantity'], 3)
        self.assertEqual(summary.data['total_meal_quantity'], 4)
        self.assertEqual(summary.data['pending_meal_quantity'], 4)
        self.assertEqual(summary.data['delivered_meal_quantity'], 0)

    def test_board_guest_quantity_isolation_and_zero_guest(self):
        zone1 = create_zone(name='Zone 1', code='ops-guest-iso-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        other_user = User.objects.create_user(
            username='ops_cust_iso',
            email='ops_cust_iso@example.com',
            password='StrongPassword123',
            first_name='Other',
            is_active=True,
        )
        other_user.groups.add(customer_group)
        other_customer = CustomerProfile.objects.create(
            user=other_user,
            phone='1714000099',
            is_email_verified=True,
        )

        delivery_a = self._seed(self.customer, loc1, 'lunch', plan=self.plan)
        delivery_b = self._seed(
            other_customer, loc1, 'lunch', plan=self.plan_regular
        )

        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery_a.subscription,
            delivery=delivery_a,
            service_date=self.service_date,
            meal_period='lunch',
            quantity=2,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('140.00'),
            status=GuestMealOrder.Status.SCHEDULED,
        )
        # Guest on another stop must not leak into delivery_a totals.
        GuestMealOrder.objects.create(
            customer=other_customer,
            subscription=delivery_b.subscription,
            delivery=delivery_b,
            service_date=self.service_date,
            meal_period='lunch',
            quantity=4,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('280.00'),
            status=GuestMealOrder.Status.SCHEDULED,
        )

        self._auth_rider()
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'scheduled'},
            )
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        customers = board.data['periods']['lunch']['locations'][0]['sub_locations'][0][
            'customers'
        ]
        by_id = {row['delivery_public_id']: row for row in customers}
        row_a = by_id[str(delivery_a.public_id)]
        row_b = by_id[str(delivery_b.public_id)]
        self.assertEqual(row_a['regular_meal_quantity'], 1)
        self.assertEqual(row_a['guest_quantity'], 2)
        self.assertEqual(row_a['total_meal_quantity'], 3)
        self.assertEqual(row_b['regular_meal_quantity'], 1)
        self.assertEqual(row_b['guest_quantity'], 4)
        self.assertEqual(row_b['total_meal_quantity'], 5)

    def test_delivered_board_retains_guest_quantity_after_mark(self):
        zone1 = create_zone(name='Zone 1', code='ops-guest-del-z1', priority=1)
        loc1 = create_location(
            name='Chawkbazar', zone_public_id=zone1.public_id, priority=1
        )
        assign_delivery_man(zone1, delivery_man_public_id=self.rider.public_id)
        delivery = self._seed(self.customer, loc1, 'lunch', plan=self.plan)
        GuestMealOrder.objects.create(
            customer=self.customer,
            subscription=delivery.subscription,
            delivery=delivery,
            service_date=self.service_date,
            meal_period='lunch',
            quantity=2,
            base_meal_price=Decimal('60.00'),
            box_price=Decimal('10.00'),
            unit_price=Decimal('70.00'),
            total_amount=Decimal('140.00'),
            status=GuestMealOrder.Status.SCHEDULED,
        )

        self._auth_rider()
        with patch(
            'orders.services.order_delivery.charge_delivered_meal',
            return_value=None,
        ), patch(
            'notifications.services.meal_delivery_notifications.notify_meal_delivered',
            return_value=None,
        ), patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(self.service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            mark = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
            self.assertEqual(mark.status_code, status.HTTP_200_OK)
            # Idempotent re-mark should not inflate guest totals.
            mark_again = self.client.post(
                f'/user_management/deliveryman/deliveries/{delivery.public_id}/mark/',
                {'status': 'delivered'},
                format='json',
            )
            self.assertIn(
                mark_again.status_code,
                (
                    status.HTTP_200_OK,
                    status.HTTP_409_CONFLICT,
                    status.HTTP_400_BAD_REQUEST,
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                ),
            )
            delivered_board = self.client.get(
                '/user_management/deliveryman/deliveries/today-board/',
                {'status': 'delivered'},
            )
        self.assertEqual(delivered_board.status_code, status.HTTP_200_OK)
        row = delivered_board.data['periods']['lunch']['locations'][0][
            'sub_locations'
        ][0]['customers'][0]
        self.assertEqual(row['meal_quantity'], 1)
        self.assertEqual(row['regular_meal_quantity'], 1)
        self.assertEqual(row['guest_quantity'], 2)
        self.assertEqual(row['total_meal_quantity'], 3)
        guest = GuestMealOrder.objects.get(delivery=delivery)
        self.assertEqual(guest.status, GuestMealOrder.Status.DELIVERED)


class DeliverySubLocationServiceTests(TestCase):
    def setUp(self):
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        user = User.objects.create_user(
            username='sub_cust',
            email='sub_cust@example.com',
            password='StrongPassword123',
            first_name='Rahim',
            is_active=True,
        )
        user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=user,
            phone='1715000001',
            is_email_verified=True,
        )
        self.zone = create_zone(name='Zone 1', code='sub-z1', priority=1)
        self.location = create_location(
            name='Chawkbazar', zone_public_id=self.zone.public_id, priority=1
        )
        # create_location seeds a default sub-location at priority 1
        from delivery_zones.models import DeliverySubLocation

        self.default_sub = DeliverySubLocation.objects.get(
            location=self.location, is_default=True
        )

    def test_settings_legacy_flag_readable(self):
        from django.conf import settings

        self.assertTrue(
            getattr(settings, 'DELIVERY_SUB_LOCATION_LEGACY_LOCATION_ASSIGN', False)
        )

    def test_create_duplicate_priority_rejected(self):
        from delivery_zones.services.sub_locations import create_sub_location

        with self.assertRaises(DeliveryZoneError) as ctx:
            create_sub_location(
                name='Gate A',
                location_public_id=self.location.public_id,
                priority=1,
            )
        self.assertEqual(ctx.exception.code, 'PRIORITY_CONFLICT')

    def test_create_and_delete_with_customers_blocked(self):
        from delivery_zones.services.assignment import assign_customer_sub_location
        from delivery_zones.services.sub_locations import (
            create_sub_location,
            delete_sub_location_if_empty,
        )

        gate_a = create_sub_location(
            name='Gate A',
            location_public_id=self.location.public_id,
            priority=2,
        )
        assign_customer_sub_location(
            self.customer, sub_location_public_id=gate_a.public_id
        )
        with self.assertRaises(DeliveryZoneError) as ctx:
            delete_sub_location_if_empty(gate_a)
        self.assertEqual(ctx.exception.code, 'SUB_LOCATION_HAS_CUSTOMERS')

    def test_move_sub_location_cascades_derived_zone(self):
        from delivery_zones.services.assignment import (
            assign_customer_sub_location,
            derived_zone,
        )
        from delivery_zones.services.sub_locations import (
            create_sub_location,
            move_sub_location_to_location,
        )

        zone2 = create_zone(name='Zone 2', code='sub-z2', priority=2)
        loc2 = create_location(
            name='DC Road', zone_public_id=zone2.public_id, priority=1
        )
        gate_a = create_sub_location(
            name='Gate A',
            location_public_id=self.location.public_id,
            priority=2,
        )
        assign_customer_sub_location(
            self.customer, sub_location_public_id=gate_a.public_id
        )
        self.assertEqual(derived_zone(self.customer).pk, self.zone.pk)
        move_sub_location_to_location(gate_a, location_public_id=loc2.public_id)
        self.customer.refresh_from_db()
        self.assertEqual(derived_zone(self.customer).pk, zone2.pk)

    def test_location_delete_blocked_when_sub_has_customers(self):
        from delivery_zones.services.assignment import assign_customer_sub_location
        from delivery_zones.services.sub_locations import create_sub_location

        gate_a = create_sub_location(
            name='Gate A',
            location_public_id=self.location.public_id,
            priority=2,
        )
        assign_customer_sub_location(
            self.customer, sub_location_public_id=gate_a.public_id
        )
        with self.assertRaises(DeliveryZoneError) as ctx:
            delete_location_if_empty(self.location)
        self.assertEqual(ctx.exception.code, 'LOCATION_HAS_CUSTOMERS')

    def test_legacy_assign_maps_to_default_sub(self):
        from delivery_zones.services.assignment import assign_customer_location

        assign_customer_location(
            self.customer, location_public_id=self.location.public_id
        )
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.delivery_sub_location_id, self.default_sub.pk)
        self.assertEqual(self.customer.delivery_location_id, self.location.pk)

    def test_legacy_assign_rejected_when_flag_false(self):
        from django.test import override_settings

        from delivery_zones.services.assignment import assign_customer_location

        with override_settings(DELIVERY_SUB_LOCATION_LEGACY_LOCATION_ASSIGN=False):
            with self.assertRaises(DeliveryZoneError) as ctx:
                assign_customer_location(
                    self.customer, location_public_id=self.location.public_id
                )
        self.assertEqual(ctx.exception.code, 'LEGACY_LOCATION_ASSIGN_DISABLED')


class DeliverySubLocationAPITests(APITestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='sub_admin',
            email='sub_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_token = Token.objects.create(user=self.admin_user)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.customer_user = User.objects.create_user(
            username='sub_api_cust',
            email='sub_api_cust@example.com',
            password='StrongPassword123',
            first_name='Karim',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1715000002',
            is_email_verified=True,
        )
        self.zone = create_zone(name='Zone 1', code='sub-api-z1', priority=1)
        self.location = create_location(
            name='Chawkbazar', zone_public_id=self.zone.public_id, priority=1
        )

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')

    def test_create_list_filter_and_auth(self):
        resp = self.client.post(
            '/api/v1/web/delivery-sub-locations/',
            {
                'name': 'Gate A',
                'location_public_id': str(self.location.public_id),
                'priority': 2,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

        self._auth_admin()
        resp = self.client.post(
            '/api/v1/web/delivery-sub-locations/',
            {
                'name': 'Gate A',
                'location_public_id': str(self.location.public_id),
                'priority': 2,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['name'], 'Gate A')
        self.assertEqual(resp.data['location']['public_id'], str(self.location.public_id))

        listed = self.client.get(
            '/api/v1/web/delivery-sub-locations/',
            {'location_public_id': str(self.location.public_id)},
        )
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        names = [row['name'] for row in listed.data['results']]
        self.assertIn('Gate A', names)
        self.assertIn('Chawkbazar', names)  # default

        loc_detail = self.client.get(
            f'/api/v1/web/delivery-locations/{self.location.public_id}/'
        )
        self.assertGreaterEqual(loc_detail.data['sub_location_count'], 2)

        zone_list = self.client.get('/api/v1/web/delivery-zones/')
        zone_row = next(
            row
            for row in zone_list.data['results']
            if row['public_id'] == str(self.zone.public_id)
        )
        self.assertGreaterEqual(zone_row['sub_location_count'], 2)

    def test_assign_sub_location_and_clear(self):
        from delivery_zones.models import DeliverySubLocation
        from delivery_zones.services.sub_locations import create_sub_location

        self._auth_admin()
        gate_a = create_sub_location(
            name='Gate A',
            location_public_id=self.location.public_id,
            priority=2,
        )
        resp = self.client.patch(
            f'/api/v1/web/customers/{self.customer.public_id}/delivery-location/',
            {'delivery_sub_location_public_id': str(gate_a.public_id)},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['delivery_sub_location']['name'], 'Gate A')
        self.assertEqual(resp.data['delivery_location']['name'], 'Chawkbazar')
        self.assertEqual(resp.data['delivery_zone']['public_id'], str(self.zone.public_id))

        detail = self.client.get(f'/api/v1/web/customers/{self.customer.public_id}/')
        self.assertEqual(detail.data['delivery_sub_location']['public_id'], str(gate_a.public_id))

        clear = self.client.patch(
            f'/api/v1/web/customers/{self.customer.public_id}/delivery-location/',
            {'delivery_sub_location_public_id': None},
            format='json',
        )
        self.assertEqual(clear.status_code, status.HTTP_200_OK)
        self.assertIsNone(clear.data['delivery_sub_location'])
        self.assertIsNone(clear.data['delivery_location'])

        # unused import guard for model presence
        self.assertTrue(DeliverySubLocation.objects.filter(pk=gate_a.pk).exists())

    def test_legacy_location_assign_api_and_contract_reject(self):
        from django.test import override_settings

        self._auth_admin()
        resp = self.client.patch(
            f'/api/v1/web/customers/{self.customer.public_id}/delivery-location/',
            {'delivery_location_public_id': str(self.location.public_id)},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(resp.data['delivery_sub_location'])

        with override_settings(DELIVERY_SUB_LOCATION_LEGACY_LOCATION_ASSIGN=False):
            reject = self.client.patch(
                f'/api/v1/web/customers/{self.customer.public_id}/delivery-location/',
                {'delivery_location_public_id': str(self.location.public_id)},
                format='json',
            )
        self.assertEqual(reject.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(reject.data['error_code'], 'LEGACY_LOCATION_ASSIGN_DISABLED')

    def test_filter_by_sub_location_and_board_nesting(self):
        from delivery_zones.models import DeliverySubLocation
        from delivery_zones.services.sub_locations import create_sub_location

        dm_group, _ = Group.objects.get_or_create(name='DELIVERY_MAN')
        rider_user = User.objects.create_user(
            username='sub_rider',
            email='sub_rider@example.com',
            password='StrongPassword123',
            first_name='Rider',
            is_active=True,
        )
        rider_user.groups.add(dm_group)
        rider = RiderProfile.objects.create(
            user=rider_user,
            phone='1715000099',
            approval_status=RiderProfile.ApprovalStatus.APPROVED,
            is_verified=True,
            is_email_verified=True,
            verified_at=timezone.now(),
        )
        assign_delivery_man(self.zone, delivery_man_public_id=rider.public_id)

        gate_a = create_sub_location(
            name='Gate A', location_public_id=self.location.public_id, priority=2
        )
        gate_b = create_sub_location(
            name='Gate B', location_public_id=self.location.public_id, priority=3
        )
        # Re-point default to keep priority 1 as Chawkbazar default; create Gate A/B above.

        plan = MealCategory.objects.create(
            meal_name='Sub Lunch',
            total_price=Decimal('120.00'),
            meal_thumbnail=make_test_image('sub.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        service_date = date(2026, 9, 18)

        def seed(customer, sub):
            from delivery_zones.services.assignment import assign_customer_sub_location

            assign_customer_sub_location(customer, sub_location_public_id=sub.public_id)
            sub_obj = CustomerSubscription.objects.create(
                customer=customer,
                meal=plan,
                meal_name_snapshot=plan.meal_name,
                meal_period_snapshot='both',
                status=CustomerSubscription.Status.ACTIVE,
                started_on=service_date,
            )
            return OrderDelivery.objects.create(
                subscription=sub_obj,
                service_date=service_date,
                meal_period='lunch',
                status=OrderDelivery.DeliveryStatus.SCHEDULED,
                delivery_label_snapshot='Home',
                delivery_full_address_snapshot='House',
                delivery_area_snapshot=self.location.name,
                delivery_city_snapshot='Chattogram',
            )

        other_user = User.objects.create_user(
            username='sub_api_cust2',
            email='sub_api_cust2@example.com',
            password='StrongPassword123',
            first_name='Abul',
            is_active=True,
        )
        other = CustomerProfile.objects.create(
            user=other_user, phone='1715000003', is_email_verified=True
        )
        seed(self.customer, gate_a)
        seed(other, gate_b)

        self._auth_admin()
        filtered = self.client.get(
            '/api/v1/web/customers/',
            {'sub_location_public_id': str(gate_a.public_id)},
        )
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        ids = [row['public_id'] for row in filtered.data['results']]
        self.assertEqual(ids, [str(self.customer.public_id)])

        summary = build_ops_summary(service_date=service_date, meal_period='lunch')
        self.assertEqual(summary['unassigned_sub_location_count'], 0)
        zone_payload = next(z for z in summary['zones'] if z['code'] == 'sub-api-z1')
        loc_payload = next(
            loc for loc in zone_payload['locations'] if loc['name'] == 'Chawkbazar'
        )
        sub_names = [s['name'] for s in loc_payload['sub_locations']]
        self.assertIn('Gate A', sub_names)
        self.assertIn('Gate B', sub_names)

        rider_token = Token.objects.create(user=rider_user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {rider_token.key}')
        with patch(
            'delivery_zones.services.board.get_current_delivery_period',
            return_value=(service_date, OrderDelivery.MealPeriod.LUNCH),
        ):
            board = self.client.get('/user_management/deliveryman/deliveries/today-board/')
        self.assertEqual(board.status_code, status.HTTP_200_OK)
        locations = board.data['periods']['lunch']['locations']
        self.assertEqual(len(locations), 1)
        subs = locations[0]['sub_locations']
        self.assertEqual(subs[0]['sub_location_name'], 'Gate A')
        self.assertEqual(subs[1]['sub_location_name'], 'Gate B')

        # silence unused
        self.assertTrue(DeliverySubLocation.objects.filter(pk=gate_a.pk).exists())
