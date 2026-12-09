from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from user_management.models import (
    AdminProfile,
    CustomerAdminNote,
    CustomerAdminNoteRevision,
    CustomerProfile,
)
from user_management.services.admin_customer_notes import update_customer_admin_note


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

        self.other_admin = User.objects.create_user(
            username='admin-notes-other',
            email='admin-notes-other@example.com',
            password='StrongPassword123',
            first_name='Other',
            last_name='Admin',
            is_active=True,
        )
        AdminProfile.objects.create(user=self.other_admin, is_verified=True)
        self.other_admin.groups.add(self.admin_group)
        self.other_admin_token = Token.objects.create(user=self.other_admin)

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

    def _auth_other_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.other_admin_token.key}')

    def _auth_customer(self):
        token = Token.objects.create(user=self.customer.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def _note_detail_url(self, note_public_id, customer_public_id=None):
        return reverse(
            'web_customers:admin-customer-note-detail',
            kwargs={
                'public_id': customer_public_id or self.customer.public_id,
                'note_public_id': note_public_id,
            },
        )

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

    def test_note_detail_route_name_resolves(self):
        detail_url = self._note_detail_url(uuid4())
        self.assertIn('/notes/', detail_url)
        self.assertTrue(detail_url.endswith('/'))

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
        self.assertIsNone(first.data['updated_by'])
        self.assertIsNone(first.data['updated_at'])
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
        for item in listed.data['results']:
            self.assertIsNone(item['updated_by'])
            self.assertIsNone(item['updated_at'])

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

    def test_put_and_delete_routes_rejected(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Immutable note'},
            format='json',
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        note_public_id = created.data['public_id']
        detail_url = self._note_detail_url(note_public_id)

        for method in ('put', 'delete'):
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

    def test_patch_latest_note_preserves_order_and_creates_revision(self):
        self._auth_admin()
        older = self.client.post(self.notes_url, {'body': 'Older note'}, format='json')
        newer = self.client.post(self.notes_url, {'body': 'Latest note'}, format='json')
        self.assertEqual(older.status_code, status.HTTP_201_CREATED)
        self.assertEqual(newer.status_code, status.HTTP_201_CREATED)

        created_at_before = CustomerAdminNote.objects.get(
            public_id=newer.data['public_id'],
        ).created_at
        detail_url = self._note_detail_url(newer.data['public_id'])
        patched = self.client.patch(
            detail_url,
            {'body': '  Latest note edited  '},
            format='json',
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK)
        self.assertEqual(patched.data['body'], 'Latest note edited')
        self.assertEqual(patched.data['created_by'], 'Ops Admin')
        self.assertEqual(patched.data['updated_by'], 'Ops Admin')
        self.assertIsNotNone(patched.data['updated_at'])

        note = CustomerAdminNote.objects.get(public_id=newer.data['public_id'])
        self.assertEqual(note.body, 'Latest note edited')
        self.assertEqual(note.created_by_id, self.admin.id)
        self.assertEqual(note.created_at, created_at_before)
        self.assertEqual(note.updated_by_id, self.admin.id)
        self.assertEqual(CustomerAdminNoteRevision.objects.filter(note=note).count(), 1)
        revision = note.revisions.get()
        self.assertEqual(revision.body, 'Latest note')
        self.assertEqual(revision.edited_by_id, self.admin.id)

        listed = self.client.get(self.notes_url)
        bodies = [item['body'] for item in listed.data['results']]
        self.assertEqual(bodies, ['Latest note edited', 'Older note'])

    def test_patch_history_note_does_not_become_latest(self):
        self._auth_admin()
        older = self.client.post(self.notes_url, {'body': 'History note'}, format='json')
        newer = self.client.post(self.notes_url, {'body': 'Latest note'}, format='json')
        detail_url = self._note_detail_url(older.data['public_id'])

        patched = self.client.patch(
            detail_url,
            {'body': 'History note edited'},
            format='json',
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK)
        self.assertEqual(patched.data['body'], 'History note edited')

        listed = self.client.get(self.notes_url)
        bodies = [item['body'] for item in listed.data['results']]
        self.assertEqual(bodies, ['Latest note', 'History note edited'])
        self.assertEqual(listed.data['results'][0]['public_id'], newer.data['public_id'])
        self.assertEqual(listed.data['results'][1]['public_id'], older.data['public_id'])

    def test_other_admin_can_edit_note(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Created by Ops'},
            format='json',
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)

        self._auth_other_admin()
        patched = self.client.patch(
            self._note_detail_url(created.data['public_id']),
            {'body': 'Edited by Other'},
            format='json',
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK)
        self.assertEqual(patched.data['created_by'], 'Ops Admin')
        self.assertEqual(patched.data['updated_by'], 'Other Admin')
        self.assertEqual(patched.data['body'], 'Edited by Other')

        note = CustomerAdminNote.objects.get(public_id=created.data['public_id'])
        self.assertEqual(note.created_by_id, self.admin.id)
        self.assertEqual(note.updated_by_id, self.other_admin.id)

    def test_patch_blank_and_too_long_rejected(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Keep me'},
            format='json',
        )
        detail_url = self._note_detail_url(created.data['public_id'])

        blank = self.client.patch(detail_url, {'body': '   '}, format='json')
        self.assertEqual(blank.status_code, status.HTTP_400_BAD_REQUEST)

        too_long = self.client.patch(
            detail_url,
            {'body': 'x' * 4001},
            format='json',
        )
        self.assertEqual(too_long.status_code, status.HTTP_400_BAD_REQUEST)

        note = CustomerAdminNote.objects.get(public_id=created.data['public_id'])
        self.assertEqual(note.body, 'Keep me')
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

    def test_patch_unauthorized_and_forbidden(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Protected'},
            format='json',
        )
        detail_url = self._note_detail_url(created.data['public_id'])

        self.client.credentials()
        unauth = self.client.patch(detail_url, {'body': 'Nope'}, format='json')
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        self._auth_customer()
        forbidden = self.client.patch(detail_url, {'body': 'Nope'}, format='json')
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        note = CustomerAdminNote.objects.get(public_id=created.data['public_id'])
        self.assertEqual(note.body, 'Protected')
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

    def test_patch_wrong_customer_or_unknown_note_returns_404(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Scoped note'},
            format='json',
        )
        wrong_customer = self.client.patch(
            self._note_detail_url(
                created.data['public_id'],
                customer_public_id=self.other_customer.public_id,
            ),
            {'body': 'Cross customer'},
            format='json',
        )
        self.assertEqual(wrong_customer.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(wrong_customer.data.get('detail'), 'Note not found.')

        unknown_note = self.client.patch(
            self._note_detail_url(uuid4()),
            {'body': 'Missing'},
            format='json',
        )
        self.assertEqual(unknown_note.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(unknown_note.data.get('detail'), 'Note not found.')

        note = CustomerAdminNote.objects.get(public_id=created.data['public_id'])
        self.assertEqual(note.body, 'Scoped note')
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

    def test_patch_unknown_customer_vs_unknown_note_details_differ(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Distinguish 404s'},
            format='json',
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)

        unknown_customer = self.client.patch(
            self._note_detail_url(
                created.data['public_id'],
                customer_public_id=uuid4(),
            ),
            {'body': 'Missing customer'},
            format='json',
        )
        self.assertEqual(unknown_customer.status_code, status.HTTP_404_NOT_FOUND)
        customer_detail = unknown_customer.data.get('detail')
        self.assertNotEqual(customer_detail, 'Note not found.')

        unknown_note = self.client.patch(
            self._note_detail_url(uuid4()),
            {'body': 'Missing note'},
            format='json',
        )
        self.assertEqual(unknown_note.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(unknown_note.data.get('detail'), 'Note not found.')
        self.assertNotEqual(unknown_note.data.get('detail'), customer_detail)

        note = CustomerAdminNote.objects.get(public_id=created.data['public_id'])
        self.assertEqual(note.body, 'Distinguish 404s')
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

    def test_same_body_patch_skips_revision(self):
        self._auth_admin()
        created = self.client.post(
            self.notes_url,
            {'body': 'Unchanged'},
            format='json',
        )
        detail_url = self._note_detail_url(created.data['public_id'])
        patched = self.client.patch(
            detail_url,
            {'body': '  Unchanged  '},
            format='json',
        )
        self.assertEqual(patched.status_code, status.HTTP_200_OK)
        self.assertEqual(patched.data['body'], 'Unchanged')
        self.assertIsNone(patched.data['updated_by'])
        self.assertIsNone(patched.data['updated_at'])
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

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
        self.assertIsNone(row['updated_by'])
        self.assertIsNone(row['updated_at'])


class UpdateCustomerAdminNoteServiceTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='svc-admin',
            email='svc-admin@example.com',
            password='StrongPassword123',
            first_name='Svc',
            last_name='Admin',
            is_active=True,
        )
        customer_user = User.objects.create_user(
            username='svc-customer',
            email='svc-customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer = CustomerProfile.objects.create(
            user=customer_user,
            phone='1777777777',
            is_email_verified=True,
        )
        self.note = CustomerAdminNote.objects.create(
            customer=self.customer,
            body='Original',
            created_by=self.admin,
        )

    def test_happy_path_creates_revision(self):
        updated = update_customer_admin_note(
            self.note,
            body=' Revised ',
            actor=self.admin,
        )
        self.assertEqual(updated.body, 'Revised')
        self.assertEqual(updated.updated_by_id, self.admin.id)
        self.assertIsNotNone(updated.updated_at)
        self.assertEqual(updated.created_by_id, self.admin.id)
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 1)
        self.assertEqual(self.note.revisions.get().body, 'Original')

    def test_blank_body_raises_validation_error(self):
        from rest_framework.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            update_customer_admin_note(self.note, body='   ', actor=self.admin)
        self.note.refresh_from_db()
        self.assertEqual(self.note.body, 'Original')
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

    def test_same_body_skips_revision(self):
        updated = update_customer_admin_note(
            self.note,
            body='Original',
            actor=self.admin,
        )
        self.assertEqual(updated.body, 'Original')
        self.assertIsNone(updated.updated_by_id)
        self.assertEqual(CustomerAdminNoteRevision.objects.count(), 0)

    def test_cross_admin_editor(self):
        other = User.objects.create_user(
            username='svc-other',
            email='svc-other@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        updated = update_customer_admin_note(
            self.note,
            body='Edited by other',
            actor=other,
        )
        self.assertEqual(updated.created_by_id, self.admin.id)
        self.assertEqual(updated.updated_by_id, other.id)
        self.assertEqual(self.note.revisions.get().edited_by_id, other.id)
