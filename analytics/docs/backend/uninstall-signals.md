# Installation Uninstall Signal Policy

## States

| Status | Meaning |
|--------|---------|
| `active` | Recent meaningful activity |
| `inactive` | Prolonged silence (default 30 days) |
| `possibly_uninstalled` | Weak removal signal received |
| `confirmed_removal` | Reliable platform removal event only |
| `unknown` | Not yet classified |

## FCM invalid ≠ confirmed uninstall

When push delivery reports an invalid/unregistered FCM token, analytics may set:

- `status = possibly_uninstalled`
- `removal_signal_source = fcm_invalid`
- `removal_detected_at = now`

It **must not** set `confirmed_removal` / `confirmed_removal_at` from FCM invalid alone.

Confirmed removal requires an explicitly documented reliable platform removal signal via `mark_confirmed_removal()`.
