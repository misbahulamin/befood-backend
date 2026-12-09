# Browser Session Authentication

## Quick summary

| Concern | Behavior |
|---------|----------|
| Token envelope | Unchanged (`token`, `user`, `customer_profile`, …) |
| Django session | Established on customer auth success (email / phone verify / Google / Facebook) |
| DRF stack | AuthSession → Token → SessionAuthentication |
| Logout current | Revoke current AuthSession/Token if present + `django.contrib.auth.logout` |
| Logout all | `force_logout_user` + clear Django session on that request |
| Local cookies | `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` = False in base; True in prod |

## Helper

`user_management.api.browser_session.establish_browser_session(request, user)`  
`user_management.api.browser_session.clear_browser_session(request)`

## Verify

```bash
python manage.py test user_management.tests.test_browser_session_auth user_management.tests.test_customer_auth user_management.tests.test_multi_provider_auth
```
