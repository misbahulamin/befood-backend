from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from user_management.models import CustomerAdminNote, CustomerAdminNoteRevision

NOTE_BODY_MAX_LENGTH = 4000


def update_customer_admin_note(note: CustomerAdminNote, *, body: str, actor) -> CustomerAdminNote:
    """Update a note body in place and retain the previous body as a revision.

    Same trimmed body is a no-op (no revision, no updater stamp change).
    Never mutates created_by / created_at.
    """
    trimmed = (body or '').strip()
    if not trimmed:
        raise ValidationError({'body': ['This field may not be blank.']})
    if len(trimmed) > NOTE_BODY_MAX_LENGTH:
        raise ValidationError(
            {
                'body': [
                    f'Ensure this field has no more than {NOTE_BODY_MAX_LENGTH} characters.',
                ]
            }
        )

    if trimmed == note.body:
        return note

    with transaction.atomic():
        CustomerAdminNoteRevision.objects.create(
            note=note,
            body=note.body,
            edited_by=actor,
        )
        note.body = trimmed
        note.updated_by = actor
        note.updated_at = timezone.now()
        note.save(update_fields=['body', 'updated_by', 'updated_at'])

    return note
