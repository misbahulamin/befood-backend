import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify

from core.models import PublicIdMixin

_SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')


class PolicyType(PublicIdMixin, models.Model):
    """Category/section for Terms & Policy items on public clients."""

    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(
        max_length=160,
        unique=True,
        help_text='URL-safe identifier for anchors and legacy redirects.',
    )
    description = models.TextField(blank=True, default='')
    sort_order = models.IntegerField(
        default=0,
        help_text='Lower values appear first on Terms & Policy pages.',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'created_at', 'id']
        verbose_name = 'Policy type'
        verbose_name_plural = 'Policy types'
        indexes = [
            models.Index(fields=['is_active', 'sort_order']),
            models.Index(fields=['slug']),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        errors = {}
        name = (self.name or '').strip()
        if not name:
            errors['name'] = 'Name is required.'
        else:
            self.name = name

        slug = (self.slug or '').strip().lower()
        if not slug:
            slug = slugify(name) or ''
        if not slug:
            errors['slug'] = 'Slug is required.'
        elif not _SLUG_RE.match(slug):
            errors['slug'] = (
                'Slug must be lowercase letters, numbers, and hyphens only.'
            )
        else:
            self.slug = slug

        if self.description is None:
            self.description = ''
        else:
            self.description = str(self.description).strip()

        if errors:
            raise ValidationError(errors)


class PolicyItem(PublicIdMixin, models.Model):
    """Title and rich-text content belonging to exactly one Policy Type."""

    type = models.ForeignKey(
        PolicyType,
        on_delete=models.PROTECT,
        related_name='items',
    )
    title = models.CharField(max_length=500)
    content = models.TextField()
    is_published = models.BooleanField(default=False)
    sort_order = models.IntegerField(
        default=0,
        help_text='Lower values appear first within the type.',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_policy_items',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_policy_items',
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'created_at', 'id']
        verbose_name = 'Policy item'
        verbose_name_plural = 'Policy items'
        indexes = [
            models.Index(fields=['is_published', 'sort_order']),
            models.Index(fields=['type', 'is_published', 'sort_order']),
        ]

    def __str__(self):
        return self.title[:80]

    def clean(self):
        errors = {}
        title = (self.title or '').strip()
        if not title:
            errors['title'] = 'Title is required.'
        else:
            self.title = title
        content = (self.content or '').strip()
        if not content:
            errors['content'] = 'Content is required.'
        else:
            self.content = content
        if errors:
            raise ValidationError(errors)
