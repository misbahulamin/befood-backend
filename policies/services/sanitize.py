"""Server-side HTML sanitization for Policy Item content (TipTap-aligned)."""

from __future__ import annotations

import re

import bleach
from bleach.css_sanitizer import CSSSanitizer

# Tags used by the shared admin RichTextEditor / TipTap feature set for policies.
ALLOWED_TAGS = frozenset(
    {
        'p',
        'br',
        'strong',
        'b',
        'em',
        'i',
        'u',
        's',
        'strike',
        'a',
        'h1',
        'h2',
        'h3',
        'h4',
        'ul',
        'ol',
        'li',
        'blockquote',
        'span',
        'div',
        'hr',
    }
)

ALLOWED_ATTRIBUTES = {
    'a': ['href', 'title', 'rel', 'target'],
    'p': ['class', 'style'],
    'h1': ['class', 'style'],
    'h2': ['class', 'style'],
    'h3': ['class', 'style'],
    'h4': ['class', 'style'],
    'span': ['class', 'style'],
    'div': ['class', 'style'],
    'li': ['class', 'style'],
    'ul': ['class'],
    'ol': ['class'],
    'blockquote': ['class', 'style'],
}

ALLOWED_PROTOCOLS = frozenset({'http', 'https', 'mailto', 'tel'})

_CSS_SANITIZER = CSSSanitizer(
    allowed_css_properties=[
        'text-align',
        'color',
        'background-color',
    ]
)

_TAG_RE = re.compile(r'<[^>]+>')
_WHITESPACE_RE = re.compile(r'\s+')


def visible_text(html: str) -> str:
    """Return visible text with tags stripped (for blank checks)."""
    text = _TAG_RE.sub(' ', html or '')
    text = bleach.clean(text, tags=[], strip=True)
    return _WHITESPACE_RE.sub(' ', text).strip()


def sanitize_policy_content(html: str) -> str:
    """
    Sanitize Policy Item HTML to the TipTap allowlist.

    Strips scripts, event handlers, and disallowed tags/attributes.
    Does not raise; callers should reject blank results after sanitization.
    """
    raw = html or ''
    cleaned = bleach.clean(
        raw,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=ALLOWED_PROTOCOLS,
        css_sanitizer=_CSS_SANITIZER,
        strip=True,
    )
    return cleaned.strip()
