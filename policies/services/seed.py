"""Idempotent seed for Privacy Policy + Terms shell types."""

from __future__ import annotations

from django.utils import timezone

from policies.models import PolicyItem, PolicyType
from policies.services.sanitize import sanitize_policy_content

PRIVACY_TYPE_NAME = 'প্রাইভেসি পলিসি'
PRIVACY_TYPE_SLUG = 'privacy-policy'
TERMS_TYPE_NAME = 'টার্মস ও কন্ডিশনস'
TERMS_TYPE_SLUG = 'terms-and-conditions'

PRIVACY_INTRO_HTML = sanitize_policy_content(
    """
<p>Befood ("we", "our", or "us") operates the Befood mobile application and
website. This Privacy Policy explains how we collect, use, protect, and handle
your information when you use our services.</p>
<p><em>Last updated: August 1, 2026</em></p>
"""
)

PRIVACY_COLLECT_HTML = sanitize_policy_content(
    """
<h2>Information We Collect</h2>
<h3>1. Personal Information</h3>
<ul>
<li>Full name</li>
<li>Email address</li>
<li>Phone number</li>
<li>Date of birth (if provided)</li>
<li>Gender (if provided)</li>
<li>Profile information</li>
</ul>
<h3>2. Delivery Information</h3>
<ul>
<li>Present address</li>
<li>Building name</li>
<li>Floor number</li>
<li>Flat number</li>
<li>Landmark information</li>
</ul>
<h3>3. Account Information</h3>
<ul>
<li>Login credentials</li>
<li>Account verification information</li>
</ul>
<h3>4. Order Information</h3>
<ul>
<li>Meal packages purchased</li>
<li>Order history</li>
<li>Subscription details</li>
<li>Delivery preferences</li>
</ul>
<h3>5. Payment and Wallet Information</h3>
<ul>
<li>Wallet balance information</li>
<li>Payment transaction records</li>
<li>Payment status</li>
</ul>
"""
)

PRIVACY_USE_HTML = sanitize_policy_content(
    """
<h2>How We Use Your Information</h2>
<p>We use collected information to:</p>
<ul>
<li>Create and manage user accounts</li>
<li>Provide meal subscription services</li>
<li>Process food orders</li>
<li>Deliver meals to customers</li>
<li>Communicate important service updates</li>
<li>Improve our application and services</li>
<li>Provide customer support</li>
<li>Prevent fraud and maintain security</li>
</ul>
"""
)

PRIVACY_SECURITY_HTML = sanitize_policy_content(
    """
<h2>Data Security</h2>
<p>We take reasonable security measures to protect your personal information.
Data transmission between the application and our servers is protected using
secure encryption protocols.</p>
"""
)

PRIVACY_SHARING_HTML = sanitize_policy_content(
    """
<h2>Data Sharing</h2>
<p>We do not sell, rent, or trade your personal information. We only share
information when necessary to provide services, such as delivery fulfillment,
payment processing, or when required by law.</p>
"""
)

PRIVACY_THIRD_PARTY_HTML = sanitize_policy_content(
    """
<h2>Third-Party Services</h2>
<p>Befood may use trusted third-party services for:</p>
<ul>
<li>Payment processing</li>
<li>Cloud storage</li>
<li>Analytics</li>
<li>Application infrastructure</li>
</ul>
<p>These providers handle information according to their own privacy policies.</p>
"""
)

PRIVACY_RETENTION_HTML = sanitize_policy_content(
    """
<h2>Data Retention</h2>
<p>We retain user information while your account remains active or as required
to provide our services. You may request account deletion by contacting us.</p>
"""
)

PRIVACY_DELETION_HTML = sanitize_policy_content(
    """
<h2>Account Deletion</h2>
<p>Users can request deletion of their Befood account and associated personal
data by contacting:</p>
<p>Email: <a href="mailto:support@befood.com.bd">support@befood.com.bd</a></p>
"""
)

PRIVACY_CHILDREN_HTML = sanitize_policy_content(
    """
<h2>Children's Privacy</h2>
<p>Befood is not designed for children under 13 years old. We do not knowingly
collect personal information from children.</p>
"""
)

PRIVACY_CHANGES_HTML = sanitize_policy_content(
    """
<h2>Changes to Privacy Policy</h2>
<p>We may update this Privacy Policy from time to time. Any changes will be
posted on this page with an updated revision date.</p>
"""
)

PRIVACY_CONTACT_HTML = sanitize_policy_content(
    """
<h2>Contact Us</h2>
<p><strong>Befood - Bachelor's e-Food</strong></p>
<p>Website: <a href="https://befood.com.bd" target="_blank" rel="noopener noreferrer">https://befood.com.bd</a></p>
<p>Email: <a href="mailto:support@befood.com.bd">support@befood.com.bd</a></p>
"""
)

PRIVACY_ITEMS = (
    ('Introduction', PRIVACY_INTRO_HTML, 0),
    ('Information We Collect', PRIVACY_COLLECT_HTML, 1),
    ('How We Use Your Information', PRIVACY_USE_HTML, 2),
    ('Data Security', PRIVACY_SECURITY_HTML, 3),
    ('Data Sharing', PRIVACY_SHARING_HTML, 4),
    ('Third-Party Services', PRIVACY_THIRD_PARTY_HTML, 5),
    ('Data Retention', PRIVACY_RETENTION_HTML, 6),
    ('Account Deletion', PRIVACY_DELETION_HTML, 7),
    ("Children's Privacy", PRIVACY_CHILDREN_HTML, 8),
    ('Changes to Privacy Policy', PRIVACY_CHANGES_HTML, 9),
    ('Contact Us', PRIVACY_CONTACT_HTML, 10),
)

TERMS_STUB_HTML = sanitize_policy_content(
    """
<p>Terms and Conditions content will be published here after legal review.</p>
"""
)


def _get_or_create_type(
    *,
    name: str,
    slug: str,
    sort_order: int,
    description: str = '',
) -> tuple[PolicyType, bool]:
    existing = PolicyType.objects.filter(slug=slug).first()
    if existing is not None:
        return existing, False
    by_name = PolicyType.objects.filter(name=name).first()
    if by_name is not None:
        if not by_name.slug:
            by_name.slug = slug
            by_name.save(update_fields=['slug', 'updated_at'])
        return by_name, False
    policy_type = PolicyType(
        name=name,
        slug=slug,
        description=description,
        sort_order=sort_order,
        is_active=True,
    )
    policy_type.full_clean()
    policy_type.save()
    return policy_type, True


def _ensure_item(
    policy_type: PolicyType,
    *,
    title: str,
    content: str,
    sort_order: int,
    is_published: bool,
) -> tuple[PolicyItem, bool]:
    existing = policy_type.items.filter(title=title).first()
    if existing is not None:
        return existing, False
    item = PolicyItem(
        type=policy_type,
        title=title,
        content=content,
        sort_order=sort_order,
        is_published=is_published,
        published_at=timezone.now() if is_published else None,
    )
    item.full_clean()
    item.save()
    return item, True


def seed_policy_catalog() -> dict:
    """
    Seed Privacy (published) and Terms (unpublished stub) types/items.

    Idempotent: skips titles/slugs that already exist.
    """
    privacy_type, privacy_type_created = _get_or_create_type(
        name=PRIVACY_TYPE_NAME,
        slug=PRIVACY_TYPE_SLUG,
        sort_order=0,
        description='Befood privacy policy for website and mobile apps.',
    )
    privacy_items_created = 0
    for title, content, sort_order in PRIVACY_ITEMS:
        _, created = _ensure_item(
            privacy_type,
            title=title,
            content=content,
            sort_order=sort_order,
            is_published=True,
        )
        if created:
            privacy_items_created += 1

    terms_type, terms_type_created = _get_or_create_type(
        name=TERMS_TYPE_NAME,
        slug=TERMS_TYPE_SLUG,
        sort_order=1,
        description='Terms and conditions (unpublished until legal review).',
    )
    _, terms_item_created = _ensure_item(
        terms_type,
        title='Terms and Conditions',
        content=TERMS_STUB_HTML,
        sort_order=0,
        is_published=False,
    )

    return {
        'privacy_type_created': privacy_type_created,
        'privacy_items_created': privacy_items_created,
        'terms_type_created': terms_type_created,
        'terms_item_created': terms_item_created,
        'privacy_type_public_id': str(privacy_type.public_id),
        'terms_type_public_id': str(terms_type.public_id),
    }
