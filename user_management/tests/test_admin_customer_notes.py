from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from user_management.models import AdminProfile, CustomerAdminNote, CustomerProfile


class AdminCustomerNotesAPITests(APITestCase):
    def setUp(self):
        self.admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')

        self.admin = User.objects.create_user(
            username='admin-notes',
            email='admin-notes@example.com',
            password='StrongPassword123',
            first_name='Ops',
            last_name='Admin',
            is_active=True,
        )
        AdminProfile.objects.create(user=self.admin, is_verified=True)
        self.admin.groups.add(self.admin_group)
        self.admin_token = Token.objects.create(user=self.admin)

        customer_user = User.objects.create_user(
            username='notes-customer',
            email='notes-customer@example.com',
            password='StrongPassword123',
            first_name='Nora',
            last_name='Customer',
            is_active=True,
        )
        customer_user.groups.add(self.customer_group)
        self.customer = CustomerProfile.objects.create(
            user=customer_user,
            phone='1755555555',
            is_email_verified=True,
        )

        other_user = User.objects.create_user(
            username='notes-other',
            email='notes-other@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        other_user.groups.add(self.customer_group)
        self.other_customer = CustomerProfile.objects.create(
            user=other_user,
            phone='1766666666',
            is_email_verified=True,
        )

        self.notes_url = reverse(
            'web_customers:admin-customer-notes',
            kwargs={'public_id': self.customer.public_id},
        )

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')

    def _auth_customer(self):
        token = Token.objects.create(user=self.customer.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_unauthenticated_notes_denied(self):
        response = self.client.get(self.notes_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        create = self.client.post(self.notes_url, {'body': 'Secret'}, format='json')
        self.assertEqual(create.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(CustomerAdminNote.objects.count(), 0)

    def test_customer_cannot_access_notes(self):
        self._auth_customer()
        response = self.client.get(self.notes_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        create = self.client.post(self.notes_url, {'body': 'Nope'}, format='json')
        self.assertEqual(create.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(CustomerAdminNote.objects.count(), 0)

    def test_unknown_customer_returns_404(self):
        self._auth_admin()
        url = reverse(
            'web_customers:admin-customer-notes',
            kwargs={'public_id': uuid4()},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(CustomerAdminNote.objects.count(), 0)

    def test_empty_notes_list(self):
        self._auth_admin()
        response = self.client.get(self.notes_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 0)
        self.assertEqual(response.data['results'], [])

    def test_create_and_list_notes_newest_first(self):
        self._auth_admin()
        first = self.client.post(
            self.notes_url,
            {'body': '  First note  '},
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data['body'], 'First note')
        self.assertEqual(first.data['created_by'], 'Ops Admin')
        self.assertIn('public_id', first.data)
        self.assertIn('created_at', first.data)

        second = self.client.post(
            self.notes_url,
            {'body': 'Second note'},
            format='json',
        )
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)

        listed = self.client.get(self.notes_url)
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(listed.data['count'], 2)
        bodies = [item['body'] for item in listed.data['results']]
        self.assertEqual(bodies, ['Second note', 'First note'])

        earlier = CustomerAdminNote.objects.get(public_id=first.data['public_id'])
        self.assertEqual(earlier.body, 'First note')
        self.assertEqual(earlier.created_by_id, self.admin.id)

    def test_notes_are_scoped_to_customer(self):
        self._auth_admin()
        self.client.post(self.notes_url, {'body': 'Only for Nora'}, format='json')
        other_url = reverse(
            'web_customers:admin-customer-notes',
            kwargs={'public_id': self.other_customer.public_id},
        )
        response = self.client.get(other_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 0)
        self.assertEqual(response.data['results'], [])

    def test_blank_body_rejected(self):
        self._auth_admin()
        response = self.client.post(self.notes_url, {'body': '   '}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CustomerAdminNote.objects.count(), 0)

    def test_body_over_max_length_rejected(self):
        self._auth_admin()
        response = self.client.post(
            self.notes_url,
            {'body': 'x' * 4001},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CustomerAdminNote.objects.count(), 0)

    def test_mutation_routes_rejected(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Immutable note'},
            format='json',
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        note_public_id = created.data['public_id']
        detail_url = f'{self.notes_url}{note_public_id}/'

        for method in ('put', 'patch', 'delete'):
            response = getattr(self.client, method)(
                detail_url,
                {'body': 'Changed'},
                format='json',
            )
            self.assertIn(
                response.status_code,
                (status.HTTP_404_NOT_FOUND, status.HTTP_405_METHOD_NOT_ALLOWED),
            )

        note = CustomerAdminNote.objects.get(public_id=note_public_id)
        self.assertEqual(note.body, 'Immutable note')

    def test_former_admin_display_name(self):
        note = CustomerAdminNote.objects.create(
            customer=self.customer,
            body='Legacy note',
            created_by=None,
        )
        self._auth_admin()
        response = self.client.get(self.notes_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = next(
            item for item in response.data['results'] if str(item['public_id']) == str(note.public_id)
        )
        self.assertEqual(row['created_by'], 'Former admin')
