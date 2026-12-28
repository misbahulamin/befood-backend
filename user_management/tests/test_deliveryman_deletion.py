from unittest import mock

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from delivery_zones.models import DeliveryZone
from user_management.models import AdminProfile, CustomerProfile, RiderProfile
from user_management.services.deliveryman_auth import DELIVERY_MAN_GROUP

PASSWORD = 'StrongPassword123'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DeliverymanDeletionTests(TestCase):
    def setUp(self):
        self.url = reverse('user_management:deliveryman-delete')
        self.user = User.objects.create_user(
            'karim', 'rider@example.com', PASSWORD, first_name='Karim', last_name='Hossain'
        )
        self.user.groups.add(Group.objects.get_or_create(name=DELIVERY_MAN_GROUP)[0])
        self.profile = RiderProfile.objects.create(
            user=self.user,
            phone='1812345678',
            address='Dhaka',
            license_number='L-1',
            is_email_verified=True,
            is_verified=True,
            approval_status=RiderProfile.ApprovalStatus.APPROVED,
        )
        self.zone = DeliveryZone.objects.create(name='Zone 1', code='zone-1', priority=1, assigned_delivery_man=self.profile)
        self.token = Token.objects.create(user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def delete(self, password=PASSWORD):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, {'password': password}, format='json')

    def test_erases_personal_data_and_ends_access(self):
        self.assertEqual(self.delete().status_code, 204)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.zone.refresh_from_db()
        stored = ' '.join(
            str(value)
            for row in (self.user, self.profile)
            for value in (getattr(row, field.attname) for field in row._meta.concrete_fields)
        )
        for private in ('rider@example.com', 'karim', 'Karim', 'Hossain', '1812345678', 'Dhaka', 'L-1'):
            self.assertNotIn(private, stored)
        self.assertFalse(self.user.is_active)
        self.assertFalse(self.user.has_usable_password())
        self.assertIsNone(self.zone.assigned_delivery_man)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.client.get(reverse('user_management:deliveryman-me')).status_code, 401)

    def test_same_email_and_phone_can_register_again(self):
        self.delete()
        response = APIClient().post(
            reverse('user_management:deliveryman-register'),
            {
                'email': 'rider@example.com',
                'first_name': 'Karim',
                'last_name': 'Hossain',
                'phone': '1812345678',
                'address': 'Dhaka',
                'password': PASSWORD,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201)

    def test_wrong_password_changes_nothing(self):
        response = self.delete('wrong')
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'rider@example.com')
        self.assertTrue(Token.objects.filter(user=self.user).exists())

    def test_requires_a_verified_delivery_man(self):
        self.assertEqual(APIClient().post(self.url, {'password': PASSWORD}).status_code, 401)
        customer = User.objects.create_user('customer', 'customer@example.com', PASSWORD)
        client = APIClient()
        client.force_authenticate(customer)
        self.assertEqual(client.post(self.url, {'password': PASSWORD}).status_code, 403)

    def test_customer_account_of_the_same_user_survives(self):
        CustomerProfile.objects.get_or_create(user=self.user)
        self.assertEqual(self.delete().status_code, 204)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertEqual(self.user.email, 'rider@example.com')
        self.assertTrue(self.user.check_password(PASSWORD))
        self.assertIsNone(self.profile.phone)
        self.assertFalse(self.profile.is_verified)

    @mock.patch(
        'wallet.services.funding_notifications.resolve_funding_admin_emails', return_value=['admin@example.com']
    )
    def test_admins_learn_which_zone_is_open(self, _recipients):
        self.delete()
        self.assertEqual(mail.outbox[0].to, ['admin@example.com'])
        self.assertIn('Zone 1', mail.outbox[0].body)
        self.assertNotIn('rider@example.com', mail.outbox[0].body)

    @mock.patch('user_management.services.deliveryman_deletion.send_mail', side_effect=OSError)
    @mock.patch(
        'wallet.services.funding_notifications.resolve_funding_admin_emails', return_value=['admin@example.com']
    )
    def test_email_failure_does_not_undo_deletion(self, _recipients, _send):
        with self.assertLogs('user_management.services.deliveryman_deletion', 'ERROR'):
            self.assertEqual(self.delete().status_code, 204)

    def test_deleted_account_cannot_be_approved_again(self):
        self.delete()
        admin = User.objects.create_user('admin', 'admin@example.com', PASSWORD)
        AdminProfile.objects.create(user=admin, is_verified=True)
        admin.groups.add(Group.objects.get_or_create(name='ADMIN')[0])
        client = APIClient()
        client.force_authenticate(admin)
        url = reverse('user_management:admin-deliveryman-approve', kwargs={'public_id': self.profile.public_id})
        self.assertEqual(client.post(url).status_code, 422)
