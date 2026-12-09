# Support Inbox — Backend / Ops Notes

## New dependencies

Add / already listed in `requirements.txt`:

- `channels>=4.1,<5`
- `channels-redis>=4.2,<5`
- `daphne>=4.1,<5`

Install:

```bash
pip install -r requirements.txt
```

## Redis

Channel layer + presence cache need Redis in staging/production.

Env (either works; `CHANNEL_REDIS_URL` preferred):

```bash
CHANNEL_REDIS_URL=redis://127.0.0.1:6379/0
# or
REDIS_URL=redis://127.0.0.1:6379/0
```

Optional:

```bash
SUPPORT_PRESENCE_TTL_SECONDS=60
SUPPORT_MESSAGE_MAX_LENGTH=5000
```

Local tests use `InMemoryChannelLayer` automatically when `manage.py test` runs (`core.settings.local`).

### When Redis is unavailable

Channel broadcasts are best-effort. If Redis is down:

1. REST send, reply, start, and mark-read still succeed. The row is already saved.
2. Live `message.receive` / `conversation.updated` are skipped and a warning is logged (`Support channel broadcast failed`).
3. Clients recover by reloading history: customer `GET /api/v1/support/inbox/`, admin conversation detail.
4. Restore Redis (`CHANNEL_REDIS_URL` or `REDIS_URL`), then restart Daphne so new sockets join groups again.
5. Presence keys live in the same cache. After Redis returns, users look offline until they reconnect and send `presence.ping` (every 30s while a support socket is open; TTL default 60s). Do not treat a missing key as online.

Optional send retry safety: `Idempotency-Key` (REST) or `client_message_id` (WebSocket), cache TTL `SUPPORT_IDEMPOTENCY_TTL_SECONDS` (default 86400).

## Migration

```bash
python manage.py migrate support
```

Migrations:

- `support/migrations/0001_support_conversation_message.py`
- `support/migrations/0002_last_message_sender_nulls_last_ordering.py` — adds `last_message_sender`; replaces list index with `last_message_at DESC NULLS LAST, id DESC` on PostgreSQL (SQLite gets a plain composite index; ORM still orders nulls last)

Models:

- `SupportConversation` — one per `CustomerProfile`; denormalized `last_message_sender` (`customer` \| `admin` \| null)
- `SupportMessage` — immutable history

Admin list defaults: exclude `last_message_at IS NULL` unless `include_empty=true`.

## Admin-initiated start

`POST /api/v1/web/support/conversations/start/` (`IsVerifiedAdmin`).

Body: `customer_public_id` (required UUID) and optional `message` or `body`.

Behavior:

1. Unknown `customer_public_id` → `404`. No conversation or message is created.
2. `get_or_create_conversation` loads the customer's single `SupportConversation`. The `customer` one-to-one constraint prevents a second row. A concurrent insert that raises `IntegrityError` is refetched, so both callers see the same `public_id`.
3. `201` when that call created the row (`created: true`). `200` when the row already existed (`created: false`).
4. Optional text is written with `post_message(sender_type=admin)` and `schedule_offline_notifications` — same unread counters, timestamps, WebSocket `message.receive` / `conversation.updated`, and offline customer FCM/inbox as an admin reply. Broadcast or FCM failure does not roll back the row.
5. An empty start (no message) stays off the default admin list until the first message, because `last_message_at` is still null. The response `public_id` is how the client opens it.
6. Whitespace-only `message` / `body` → `400` before any write.

## Reopen on start and on reply

`closed` and `archived` are terminal until someone continues the thread.

- Start calls `reopen_if_terminal` before it returns, so a start with no message still comes back `open`.
- `post_message` reopens inside its transaction for `customer` and `admin` messages. `system` messages do not change status.
- A customer REST/WS reply and an admin reply therefore also move the thread back to `open`.

No migration. Existing rows stay valid.

## ASGI / process model

`core/asgi.py` uses Channels `ProtocolTypeRouter` (HTTP + WebSocket).

**Recommended production split (lowest blast radius):**

1. Keep **Gunicorn** for HTTP REST (existing).
2. Run **Daphne** (or Uvicorn) for WebSockets on the same ASGI app.
3. Nginx routes `/ws/` to Daphne with Upgrade headers; everything else to Gunicorn.

Example Daphne:

```bash
daphne -b 0.0.0.0 -p 8001 core.asgi:application
```

Example nginx snippet:

```nginx
location /ws/ {
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 86400;
}
```

Alternatively run **all** traffic through Daphne/Uvicorn (single ASGI service).

`runserver` alone is not enough for multi-worker WS in production; use Daphne for `/ws/`.

## WebSocket URLs

```text
# Admin inbox fan-out (verified admin only; no conversation required)
ws://<host>/ws/support/inbox/?token=<drf-token>
wss://<host>/ws/support/inbox/?token=<drf-token>

# Per-conversation chat
ws://<host>/ws/support/<conversation_public_id>/?token=<drf-token>
wss://<host>/ws/support/<conversation_public_id>/?token=<drf-token>
```

## REST mounts

- Customer: `/api/v1/support/`
- Admin: `/api/v1/web/support/`

## Manual test checklist

1. `python manage.py check`
2. `python manage.py test support.tests`
3. Customer REST send + inbox
4. Admin list / detail / reply / status / start (`POST .../conversations/start/`)
5. WS connect with token; deny other customer
6. Typing does not create DB rows
7. Offline admin reply → FCM path (mock/credentials)
8. Offline customer message → admin email (mail outbox / SMTP)

## Frontend docs

See `support/docs/frontend/support-inbox.md` for mobile + admin panel contracts.
