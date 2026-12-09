from django.db.models import Count, Prefetch, Q, QuerySet
from django.utils import timezone

from policies.models import PolicyItem, PolicyType


class PolicyTypeDeleteError(Exception):
    """Raised when a Policy Type cannot be deleted because items remain."""

    def __init__(
        self,
        message: str = 'Cannot delete Policy Type while items exist.',
    ):
        self.message = message
        super().__init__(message)


def get_public_policy_catalog() -> QuerySet[PolicyType]:
    """
    Active Policy Types that have at least one published item.

    Nested items are prefetched with is_published=True only, ordered by
    sort_order ascending.
    """
    published_qs = PolicyItem.objects.filter(is_published=True).order_by(
        'sort_order',
        'created_at',
        'id',
    )
    return (
        PolicyType.objects.filter(is_active=True)
        .annotate(
            published_count=Count(
                'items',
                filter=Q(items__is_published=True),
            )
        )
        .filter(published_count__gt=0)
        .prefetch_related(Prefetch('items', queryset=published_qs))
        .order_by('sort_order', 'created_at', 'id')
    )


def delete_policy_type(policy_type: PolicyType) -> None:
    """Hard-delete a type only when it has no items (PROTECT-safe)."""
    if policy_type.items.exists():
        raise PolicyTypeDeleteError(
            'Cannot delete Policy Type while items exist. '
            'Delete or move the items first.'
        )
    policy_type.delete()


def apply_publish_state(item: PolicyItem) -> None:
    """
    Apply publish lifecycle rules on a Policy Item (before save).

    - First publish (is_published True, published_at null) sets published_at now.
    - Unpublish keeps historical published_at.
    """
    if item.is_published and item.published_at is None:
        item.published_at = timezone.now()
