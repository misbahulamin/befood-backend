import json
import uuid
from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from delivery_zones.models import DeliveryLocation, DeliverySubLocation, DeliveryZone
from meals.models import MealCategory
from notifications.models import Notification, PushCampaign
from notifications.services.notification_filter import resolve_target_users
from orders.models import CustomerSubscription
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import Wallet


def make_test_image(name='meal.jpg', size=(20, 20), color='red'):
    buffer = BytesIO()
    Image.new('RGB', size, color).save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


def _make_customer(username: str, email: str, *, phone: str, **profile_fields) -> User:
    user = User.objects.create_user(
        username=username,
        email=email,
        password='StrongPassword123',
        is_active=True,
    )
    CustomerProfile.objects.create(user=user, phone=phone, **profile_fields)
    return user


@override_settings(MEDIA_ROOT='test_media')
class AdminPushAreaFilterTests(APITestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin = User.objects.create_user(
            username='area-admin',
            email='area-admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        AdminProfile.objects.create(user=self.admin, is_verified=True)
        self.admin.groups.add(admin_group)
        self.admin_token = Token.objects.create(user=self.admin)

        self.customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.customer_token = Token.objects.create(
            user=_make_customer('area-plain', 'area-plain@example.com', phone='1900000001')
        )
        self.customer_token.user.groups.add(self.customer_group)

        self.zone_a = DeliveryZone.objects.create(name='Zone A', code='zone-a', priority=1)
        self.zone_b = DeliveryZone.objects.create(name='Zone B', code='zone-b', priority=2)
        self.loc_a1 = DeliveryLocation.objects.create(name='Loc A1', zone=self.zone_a, priority=1)
        self.loc_a2 = DeliveryLocation.objects.create(name='Loc A2', zone=self.zone_a, priority=2)
        self.loc_b1 = DeliveryLocation.objects.create(name='Loc B1', zone=self.zone_b, priority=1)
        self.sub_a1 = DeliverySubLocation.objects.create(name='Sub A1', location=self.loc_a1, priority=1)
        self.sub_a2 = DeliverySubLocation.objects.create(name='Sub A2', location=self.loc_a1, priority=2)
        self.sub_a3 = DeliverySubLocation.objects.create(name='Sub A3', location=self.loc_a2, priority=1)
        self.sub_b1 = DeliverySubLocation.objects.create(name='Sub B1', location=self.loc_b1, priority=1)

        self.cust_a1 = _make_customer(
            'area-a1',
            'area-a1@example.com',
            phone='1910000001',
            delivery_sub_location=self.sub_a1,
            delivery_location=self.loc_a1,
        )
        self.cust_a2 = _make_customer(
            'area-a2',
            'area-a2@example.com',
            phone='1910000002',
            delivery_sub_location=self.sub_a2,
            delivery_location=self.loc_a1,
        )
        self.cust_a3 = _make_customer(
            'area-a3',
            'area-a3@example.com',
            phone='1910000003',
            delivery_sub_location=self.sub_a3,
            delivery_location=self.loc_a2,
        )
        self.cust_b1 = _make_customer(
            'area-b1',
            'area-b1@example.com',
            phone='1910000004',
            delivery_sub_location=self.sub_b1,
            delivery_location=self.loc_b1,
        )
        # Legacy customer: no sub-location, mirrored location only.
        self.cust_legacy = _make_customer(
            'area-legacy',
            'area-legacy@example.com',
            phone='1910000005',
            delivery_location=self.loc_a1,
        )
        # Authoritative sub-location (zone B) with a stale mirrored zone A location.
        self.cust_stale = _make_customer(
            'area-stale',
            'area-stale@example.com',
            phone='1910000006',
            delivery_sub_location=self.sub_b1,
            delivery_location=self.loc_a1,
        )
        self.cust_none = _make_customer('area-none', 'area-none@example.com', phone='1910000007')

        self.preview_url = reverse('web_notifications:admin-push-preview')
        self.send_url = reverse('web_notifications:admin-push-send')

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')

    def _auth_customer(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.customer_token.key}')

    def _resolved_ids(self, filters):
        qs = resolve_target_users({'type': 'filter', 'filters': filters})
        return set(qs.values_list('id', flat=True))

    def _area_ids(self, *customers):
        return {customer.id for customer in customers}

    def _preview(self, target):
        return self.client.post(self.preview_url, {'target': target}, format='json')

    # ---- filter resolution semantics ----

    def test_single_zone_filter_targets_only_that_zone(self):
        ids = self._resolved_ids({'zone_public_ids': [str(self.zone_a.public_id)]})
        self.assertEqual(
            ids,
            self._area_ids(self.cust_a1, self.cust_a2, self.cust_a3, self.cust_legacy),
        )

    def test_multi_zone_filter_targets_union(self):
        ids = self._resolved_ids(
            {'zone_public_ids': [str(self.zone_a.public_id), str(self.zone_b.public_id)]}
        )
        self.assertEqual(
            ids,
            self._area_ids(
                self.cust_a1,
                self.cust_a2,
                self.cust_a3,
                self.cust_b1,
                self.cust_legacy,
                self.cust_stale,
            ),
        )
        self.assertNotIn(self.cust_none.id, ids)

    def test_location_filter(self):
        ids = self._resolved_ids({'location_public_ids': [str(self.loc_a1.public_id)]})
        self.assertEqual(ids, self._area_ids(self.cust_a1, self.cust_a2, self.cust_legacy))

    def test_sub_location_filter_multiple_values(self):
        ids = self._resolved_ids(
            {
                'sub_location_public_ids': [
                    str(self.sub_a1.public_id),
                    str(self.sub_a2.public_id),
                ]
            }
        )
        self.assertEqual(ids, self._area_ids(self.cust_a1, self.cust_a2))

    def test_combined_area_and_account_filters(self):
        self.cust_a2.is_active = False
        self.cust_a2.save(update_fields=['is_active'])

        Wallet.objects.create(customer=self.cust_a1.customer_profile)
        meal = MealCategory.objects.create(
            meal_name='Area Plan',
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            total_price=Decimal('1000.00'),
            meal_thumbnail=make_test_image('area-meal.jpg'),
            is_active=True,
            is_subscribable=True,
        )
        CustomerSubscription.objects.create(
            customer=self.cust_a1.customer_profile,
            meal=meal,
            meal_name_snapshot=meal.meal_name,
            meal_period_snapshot='both',
            quantity=1,
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date.today(),
        )

        ids = self._resolved_ids(
            {
                'zone_public_ids': [str(self.zone_a.public_id)],
                'is_active': True,
                'has_wallet': True,
                'has_active_subscription': True,
            }
        )
        self.assertEqual(ids, self._area_ids(self.cust_a1))

    def test_legacy_customer_without_sub_location_falls_back_to_mirrored_location(self):
        loc_ids = self._resolved_ids({'location_public_ids': [str(self.loc_a1.public_id)]})
        zone_ids = self._resolved_ids({'zone_public_ids': [str(self.zone_a.public_id)]})
        self.assertIn(self.cust_legacy.id, loc_ids)
        self.assertIn(self.cust_legacy.id, zone_ids)

    def test_authoritative_sub_location_wins_over_stale_mirror(self):
        zone_a_ids = self._resolved_ids({'zone_public_ids': [str(self.zone_a.public_id)]})
        zone_b_ids = self._resolved_ids({'zone_public_ids': [str(self.zone_b.public_id)]})
        self.assertNotIn(self.cust_stale.id, zone_a_ids)
        self.assertIn(self.cust_stale.id, zone_b_ids)

    # ---- hierarchy + list validation ----

    def test_hierarchy_location_outside_selected_zone_returns_400(self):
        self._auth_admin()
        response = self._preview(
            {
                'type': 'filter',
                'filters': {
                    'zone_public_ids': [str(self.zone_a.public_id)],
                    'location_public_ids': [str(self.loc_b1.public_id)],
                },
            }
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('location_public_ids', json.dumps(response.data))

    def test_hierarchy_sub_location_outside_selected_location_returns_400(self):
        self._auth_admin()
        response = self._preview(
            {
                'type': 'filter',
                'filters': {
                    'location_public_ids': [str(self.loc_a1.public_id)],
                    'sub_location_public_ids': [str(self.sub_b1.public_id)],
                },
            }
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('sub_location_public_ids', json.dumps(response.data))

    def test_list_validation_rejects_non_list_value(self):
        self._auth_admin()
        response = self._preview(
            {'type': 'filter', 'filters': {'zone_public_ids': str(self.zone_a.public_id)}}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_validation_rejects_blank_entry(self):
        self._auth_admin()
        response = self._preview({'type': 'filter', 'filters': {'zone_public_ids': ['']}})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_validation_rejects_malformed_uuid(self):
        self._auth_admin()
        response = self._preview({'type': 'filter', 'filters': {'zone_public_ids': ['not-a-uuid']}})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_validation_rejects_more_than_100_entries(self):
        self._auth_admin()
        too_many = [str(uuid.uuid4()) for _ in range(101)]
        response = self._preview({'type': 'filter', 'filters': {'zone_public_ids': too_many}})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # ---- preview endpoint ----

    def test_preview_unauthenticated_returns_401(self):
        response = self._preview({'type': 'all'})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_preview_customer_returns_403(self):
        self._auth_customer()
        response = self._preview({'type': 'all'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_preview_filtered_count_matches_send_total_targets(self):
        self._auth_admin()
        target = {'type': 'filter', 'filters': {'zone_public_ids': [str(self.zone_a.public_id)]}}

        preview = self._preview(target)
        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(preview.data['target_type'], 'filtered_users')

        payload = {
            'title': 'Area parity',
            'body': 'Parity check body',
            'notification_type': 'system',
            'data': {'screen': 'home'},
            'target': target,
        }
        with patch('notifications.api.admin_notification_views.enqueue_dispatch'):
            send = self.client.post(self.send_url, payload, format='json')
        self.assertEqual(send.status_code, status.HTTP_202_ACCEPTED)

        campaign = PushCampaign.objects.get(public_id=send.data['public_id'])
        self.assertEqual(preview.data['eligible_count'], campaign.total_targets)
        self.assertEqual(campaign.total_targets, 4)

    def test_preview_broadcast_without_confirmation(self):
        self._auth_admin()
        with patch(
            'notifications.services.notification_sender.BROADCAST_CONFIRMATION_THRESHOLD',
            1,
        ):
            response = self._preview({'type': 'all'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['target_type'], 'all_users')
        self.assertGreaterEqual(response.data['eligible_count'], 1)

    def test_preview_creates_no_campaign_or_inbox_rows(self):
        self._auth_admin()
        before_campaigns = PushCampaign.objects.count()
        before_notifications = Notification.objects.count()
        response = self._preview(
            {'type': 'filter', 'filters': {'zone_public_ids': [str(self.zone_a.public_id)]}}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(PushCampaign.objects.count(), before_campaigns)
        self.assertEqual(Notification.objects.count(), before_notifications)

    def test_preview_rejects_unknown_filter_key(self):
        self._auth_admin()
        response = self._preview({'type': 'filter', 'filters': {'unsupported_key': True}})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
