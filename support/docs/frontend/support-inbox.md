# Support Inbox — Mobile & Admin Frontend Integration

This document explains how to integrate BeFood **customer support live chat** for:

1. **Mobile app** (customer)
2. **Admin web panel** (verified admin)

You do **not** need prior knowledge of the backend. Follow the flows in order.

---

## 1. What is this feature?

Each customer has **one permanent Support Conversation** (inbox).

- Customer sends text messages from the mobile app.
- Admin replies from the web Support Inbox.
- Admin can also **start** the thread first (welcome, order follow-up) with `POST .../conversations/start/`. The customer still has exactly one conversation.
- Messages are saved forever (no delete API).
- **REST** loads history (and works as fallback send).
- **WebSocket** delivers messages, typing, and online status instantly (no page refresh).
- If the other side is **offline**, the system uses existing **FCM** (customer) or **admin email** (ops).

Out of scope for v1: images, files, voice, video, canned replies.

---

## 2. Auth (both clients)

| Item | Value |
|------|--------|
| Header | `Authorization: Token <your_token>` |
| Customer login | Existing customer login → Token |
| Admin login | Existing admin login → Token |
| Optional | `X-Client-Type: mobile` or `web` (not required for these endpoints) |

WebSocket auth (recommended):

```text
wss://<api-host>/ws/support/<conversation_public_id>/?token=<your_token>
```

HTTPS/WSS only in production. Do not log the full token.

---

## 3. Endpoint grid

### Customer (mobile)

| Step | Method | Path | Why |
|------|--------|------|-----|
| 1 | `GET` | `/api/v1/support/unread/` | Chat-button badge only. Does **not** mark messages read |
| 2 | `GET` | `/api/v1/support/inbox/` | Open chat: history + marks customer-side messages read |
| 3 | `POST` | `/api/v1/support/messages/` | Fallback send if WebSocket is down |
| 4 | `WS` | `/ws/support/{conversation_public_id}/` | Live send/receive, typing, presence |

### Admin (web panel)

| Step | Method | Path | Why |
|------|--------|------|-----|
| 1 | `GET` | `/api/v1/web/support/conversations/` | Left-pane conversation list |
| 2 | `GET` | `/api/v1/web/support/conversations/{public_id}/` | Open chat + history; clears admin unread |
| 3 | `POST` | `/api/v1/web/support/conversations/{public_id}/reply/` | REST reply fallback |
| 4 | `PATCH` | `/api/v1/web/support/conversations/{public_id}/status/` | Set `open` / `closed` / `archived` |
| 5 | `POST` | `/api/v1/web/support/conversations/start/` | Start or resume the customer's single thread (optional first message) |
| 6 | `WS` | `/ws/support/{conversation_public_id}/` | Live chat for selected thread |

---

## 4. Recommended mobile workflow

```text
App shell (Chat button, any screen)
  → GET /api/v1/support/unread/
  → Show customer_unread_count on the Chat button
  → Do NOT use the generic notifications-inbox unread count for this badge

App open Support screen
  → GET /api/v1/support/inbox/   (this zeros the badge)
  → Read conversation.public_id
  → Connect WebSocket with token
  → Render messages[] oldest → newest
  → On send: prefer WS message.send; if WS disconnected use POST /messages/
  → Show typing / agent online from WS events
  → On FCM type=support_reply: deep-link to Support screen and refresh
```

### 4.0 `GET /api/v1/support/unread/`

**Permission:** authenticated user with `CustomerProfile`.

**Why:** the Chat button needs `customer_unread_count` without opening the thread. `GET /inbox/` marks messages read, so it must not be used for the badge.

**Success `200`**

```json
{
  "conversation_public_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "customer_unread_count": 2
}
```

| Field | Meaning |
|-------|---------|
| `conversation_public_id` | The customer's single support thread |
| `customer_unread_count` | Unread admin/system messages. Unchanged by this call |

**Errors:** `401` unauthenticated, `403` no customer profile.

Poll this endpoint (or refresh it when a push arrives) for the Chat button. Never copy the generic notifications icon badge.

### 4.1 `GET /api/v1/support/inbox/`

**Permission:** authenticated user with `CustomerProfile`.

**Query**

| Param | Default | Max | Meaning |
|-------|---------|-----|---------|
| `page` | 1 | — | Page number |
| `page_size` | 50 | 100 | Messages per page |

**Success `200` example**

```json
{
  "conversation": {
    "public_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "status": "open",
    "last_message": "Lunch missing",
    "last_message_at": "2026-09-04T08:00:00+06:00",
    "customer_unread_count": 0,
    "created_at": "2026-09-04T07:00:00+06:00",
    "updated_at": "2026-09-04T08:00:00+06:00",
    "support_agent_online": true
  },
  "messages": [
    {
      "public_id": "…",
      "sender_type": "customer",
      "body": "Lunch missing",
      "is_read_by_customer": true,
      "is_read_by_admin": false,
      "created_at": "2026-09-04T08:00:00+06:00"
    }
  ],
  "pagination": {
    "count": 1,
    "next": null,
    "previous": null,
    "page_size": 50
  }
}
```

**Field meanings**

| Field | Meaning |
|-------|---------|
| `conversation.public_id` | Stable inbox id — use in WebSocket URL |
| `status` | `open` \| `closed` \| `archived` |
| `customer_unread_count` | Unread admin/system messages for this customer (cleared on this GET) |
| `support_agent_online` | Soft signal: any admin currently connected to support |
| `sender_type` | `customer` \| `admin` \| `system` |
| `is_auto_reply` | `true` for delayed auto-reply system messages (optional on older payloads; treat missing as `false`) |
| `body` | Plain text message (auto-replies store a durable body snapshot) |

**Errors:** `401` unauthenticated, `403` no customer profile.

### 4.2 `POST /api/v1/support/messages/`

**Body (either key works)**

```json
{ "message": "আমার delivery সমস্যা হচ্ছে" }
```

**Success `201`**

```json
{
  "public_id": "…",
  "sender_type": "customer",
  "body": "আমার delivery সমস্যা হচ্ছে",
  "is_read_by_customer": true,
  "is_read_by_admin": false,
  "created_at": "…"
}
```

**Errors:** `400` empty message, `401`, `403`.

Prefer WebSocket `message.send` when connected; use this POST only as fallback so admin still gets the message + offline email if needed.

### 4.3 Mobile WebSocket events

Connect:

```text
wss://api.example.com/ws/support/3fa85f64-5717-4562-b3fc-2c963f66afa6/?token=YOUR_TOKEN
```

**Client → server**

```json
{ "type": "message.send", "payload": { "message": "Hello", "client_message_id": "optional-retry-key" } }
{ "type": "typing.start", "payload": {} }
{ "type": "typing.stop", "payload": {} }
{ "type": "message.read", "payload": {} }
{ "type": "presence.ping", "payload": {} }
```

**Server → client**

```json
{ "type": "message.ack", "payload": { "public_id": "…", "sender_type": "customer", "body": "Hello", "created_at": "…" } }
{ "type": "message.receive", "payload": { "public_id": "…", "sender_type": "admin", "body": "…", "created_at": "…" } }
{ "type": "typing.start", "payload": { "role": "admin", "user_id": 12 } }
{ "type": "typing.stop", "payload": { "role": "admin", "user_id": 12 } }
{ "type": "presence.online", "payload": { "role": "admin", "user_id": 12 } }
{ "type": "presence.offline", "payload": { "role": "admin", "user_id": 12 } }
{ "type": "message.read", "payload": { "reader": "admin", "admin_unread_count": 0 } }
{ "type": "error", "payload": { "detail": "…" } }
```

**UI mapping**

| Event | UI |
|-------|-----|
| `message.ack` | Replace the sender's optimistic bubble with `payload.public_id` |
| `message.receive` | Append peer bubble; if `sender_type=admin` show as support |
| `typing.start` (role=admin) | Show “Support is typing…” |
| `typing.stop` | Hide typing |
| `presence.online` (role=admin) | Green “Support online” |
| `presence.offline` | Offline / away |
| Close `4401` | Re-login |
| Close `4403` / `4404` | Wrong conversation — reload inbox |

**Presence (online / offline)**

Server TTL is `SUPPORT_PRESENCE_TTL_SECONDS` (default **60** seconds). Send `presence.ping` every **30 seconds** (at most half the TTL) while **any** support socket is open:

- Customer conversation socket: `presence.ping` refreshes that thread.
- Admin inbox socket `/ws/support/inbox/`: `presence.ping` refreshes global agent presence.
- Admin conversation socket: `presence.ping` refreshes both agent presence and that thread.

| Client event | Server result |
|--------------|----------------|
| Successful connect | Participant is online; peers may get `presence.online` |
| Reconnect after a drop | Connect again → online again; then `GET` history to fill missed `message.receive` |
| `presence.ping` before TTL | Stays online |
| Socket close, auth expiry, or app session end | `presence.offline` to peers; lookups treat the user as offline |
| No ping until TTL expires | Treated as offline (customer push is no longer skipped) |

Optional REST retry: send header `Idempotency-Key`. Replaying the same key and body returns the original message (`200`). A different body with the same key is `409`. On WebSocket put the same value in `payload.client_message_id` or `payload.idempotency_key`.

### 4.4 FCM (offline customer)

When an admin message is saved — a reply **or** the first message on `POST .../conversations/start/` — and the customer is **not** on that conversation's WebSocket:

| Key | Example |
|-----|---------|
| Notification title | `BeFood Support` |
| Body | Preview of the admin message text (truncated to about 200 characters), for replies and the first message on conversation start |
| `data.type` | `support_reply` |
| `data.screen` | `support_inbox` |
| `data.conversation_public_id` | UUID string |
| `data.message_public_id` | UUID string |

Also stored in existing `/notifications/inbox/` feed.

---

## 5. Recommended admin web workflow

```text
Open Support Inbox page
  → Connect inbox WS: /ws/support/inbox/?token=…
  → GET /api/v1/web/support/conversations/ (default excludes empty threads)
  → Render left list (Messenger-style: avatar, You: prefix, unread, online)
  → Infinite-scroll next pages (do not put page in the URL)
  → On row click:
       GET .../conversations/{public_id}/
       Connect per-conversation WS for that public_id
  → Chat pane: history + live events
  → Send: WS message.send (or POST .../reply/ fallback)
  → On inbox WS conversation.updated: move thread to top of cached list
  → Optional: PATCH .../status/ { "status": "closed" }

Message a customer from the customer list or detail (two-way start)
  → POST /api/v1/web/support/conversations/start/
       { "customer_public_id": "<customer public_id>", "message": "optional" }
  → Open the returned conversation.public_id in the chat pane
  → Connect per-conversation WS
  → If a message was included, conversation.updated already moves the thread to the top
  → If the response has message=null (empty thread), the list hides it until the first send
       (default list excludes last_message_at = null). Keep the returned public_id and
       send with the existing reply or WS path — do not create a second thread.
```

### 5.1 UI layout (suggested)

**Left pane — conversation list**

- Customer name, phone, email, avatar (`profile_picture_url`)  
- Last message + time; prefix `You: ` when `last_message_sender` is `admin`  
- Unread badge (`admin_unread_count`)  
- Online dot (`customer_online`)  
- Status chip only for `closed` / `archived` (hide for `open`)

**Right pane — chat**

- Message history (customer vs admin bubbles)  
- Typing indicator  
- Composer (see keyboard rules below)  
- Status dropdown

**Composer keyboard (Support Inbox UI)**

| Key | Behavior |
|-----|----------|
| Enter | Send the current draft |
| Shift+Enter | Insert a newline; do not send |
| Empty or whitespace-only | Block send. Backend returns `400` |
| Send already in flight | Ignore further Enter / Send clicks until the in-flight request finishes |

On retry, reuse the same `Idempotency-Key` / `client_message_id` so a double submit does not create two rows. The admin web app is not in this repository; implement these rules in that client. Checklist: `support/docs/frontend/admin-composer-follow-up.md`.  

### 5.2 `GET /api/v1/web/support/conversations/`

**Permission:** verified admin (`IsVerifiedAdmin`).

**Ordering:** `last_message_at DESC NULLS LAST`, then `-id`. Empty threads (null `last_message_at`) never sort above messaged threads.

**Query filters (allowlisted)**

| Param | Example | Meaning |
|-------|---------|---------|
| `status` | `open` | Filter by status |
| `has_unread` | `true` | `admin_unread_count > 0` |
| `include_empty` | `true` | Include never-messaged threads (default **false** — empties hidden) |
| `q` | `rahim` | Search name / phone / email / last message |
| `page` | `1` | Page (infinite-scroll client; keep out of URL) |
| `page_size` | `20` (max 100) | Page size |

Unknown filters → `400`. Search/filters also exclude empties unless `include_empty=true`.

**List item fields**

| Field | Meaning |
|-------|---------|
| `public_id` | Conversation id for detail + WS |
| `customer_name` / `phone` / `email` | Identity |
| `customer_public_id` | Link to customer 360 if needed |
| `last_message` / `last_message_at` | Preview |
| `last_message_sender` | `customer` \| `admin` \| `null` (no messages) |
| `admin_unread_count` | Badge |
| `customer_online` | Soft presence from cache |
| `profile_picture_url` | Customer avatar URL (nullable) |
| `status` | open/closed/archived |

### 5.3 `GET /api/v1/web/support/conversations/{public_id}/`

Returns:

```json
{
  "conversation": { "...": "..." },
  "messages": [ ... ],
  "pagination": { "count": 12, "next": null, "previous": null, "page_size": 50 }
}
```

Opening detail **clears admin unread** for that thread.

### 5.4 `POST .../reply/`

```json
{ "message": "আমরা বিষয়টি দেখছি" }
```

→ `201` message object. Prefer WS when connected.

### 5.5 `PATCH .../status/`

```json
{ "status": "closed" }
```

Allowed: `open`, `closed`, `archived`.

A later admin start, admin message, or customer reply sets a `closed` or `archived` thread back to `open`. The UI should treat the returned `status` as the source of truth and not keep a stale "closed" chip.

### 5.6 `POST /api/v1/web/support/conversations/start/`

**Permission:** verified admin (`IsVerifiedAdmin`).

**Why:** message a customer before they write first (welcome, order follow-up). One conversation per customer — this call creates it or reuses it.

**Body**

| Field | Required | Meaning |
|-------|----------|---------|
| `customer_public_id` | yes | `CustomerProfile.public_id` from the admin customer list/detail |
| `message` | no | Admin's first text. `body` is an alias. Omit both to open an empty thread. Whitespace-only is `400`. |

```json
{ "customer_public_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6", "message": "Welcome to BeFood" }
```

**Success `201`** — a new conversation was created (with or without a message):

```json
{
  "created": true,
  "message": {
    "public_id": "…",
    "sender_type": "admin",
    "body": "Welcome to BeFood",
    "is_read_by_customer": false,
    "is_read_by_admin": true,
    "created_at": "2026-09-04T08:00:00+06:00"
  },
  "conversation": {
    "public_id": "…",
    "status": "open",
    "last_message": "Welcome to BeFood",
    "last_message_sender": "admin",
    "customer_unread_count": 1,
    "customer_public_id": "…"
  }
}
```

**Success `200`** — the customer already had a conversation. `created` is `false`. `message` is the new admin message, or `null` when the body was omitted. The `conversation.public_id` is the existing thread. If that thread was `closed` or `archived`, `status` is `open`.

**Errors**

| HTTP | When |
|------|------|
| `400` | `message` / `body` present but empty or whitespace |
| `401` | Missing or invalid token |
| `403` | Authenticated, not a verified admin |
| `404` | No customer for `customer_public_id` (nothing is created) |

**Client rules**

1. Put a **Message customer** action on the admin customer list and detail. Call start with that row's `public_id`.
2. On success, open `conversation.public_id` in the chat pane and connect `/ws/support/{public_id}/`.
3. A start **with** a message broadcasts `message.receive` to the customer and `conversation.updated` (`last_message_sender=admin`) to the admin inbox. Refresh or move that row to the top.
4. A start **without** a message does not appear in the default list (empty threads stay hidden). Open it from the response `public_id`. The next send uses the existing reply/WS path.
5. Do not insert a second local thread for the same customer. Reuse `conversation.public_id`.
6. An offline customer gets the same FCM/inbox alert as an admin reply (`type=support_reply`, `screen=support_inbox`). A push failure does not undo the saved message.

### 5.7 Admin WebSockets

**Inbox-wide (always on while Support Inbox page is open):**

```text
wss://<api-host>/ws/support/inbox/?token=<admin_token>
```

Verified admin only. Non-admin → close `4403`. Subscribes to the admin inbox group without opening a conversation. Prefer this for left-list live updates; poll the list only while this socket is disconnected.

**Per-conversation (selected thread):** same URL/event contract as mobile. Admin may join **any** conversation. On connect, that consumer also joins the inbox group (harmless double membership).

Inbox / list fan-out event:

```json
{
  "type": "conversation.updated",
  "payload": {
    "public_id": "…",
    "last_message": "…",
    "last_message_at": "…",
    "last_message_sender": "customer",
    "admin_unread_count": 1,
    "customer": {
      "public_id": "…",
      "name": "…",
      "phone": "…",
      "email": "…",
      "profile_picture_url": null
    }
  }
}
```

Every successful customer/admin message path (REST and WS) broadcasts this to the inbox group. Use it to move the thread to the top of the cached list without a full refresh.

---

## 6. Permissions matrix

| Actor | Customer REST | Admin REST | Own conversation WS | Other customer WS |
|-------|---------------|------------|---------------------|-------------------|
| Anonymous | 401 | 401 | close 4401 | close 4401 |
| Customer | yes | 403 | yes | close 4403 |
| Verified admin | n/a (use admin APIs) | yes | yes | yes |
| Non-verified staff | — | 403 | — | — |

---

## 7. Message rules (both UIs)

1. Never offer a Delete message button (API does not support it).  
2. Render delayed auto-replies (`sender_type=system` and usually `is_auto_reply=true`) as **BeFood-side chat bubbles** (not broken/unknown). Admin UI should label them **Automated**; mobile may show **BeFood Support**. Human `admin` bubbles stay unchanged. See also `support-auto-reply-settings.md`.  
3. Order messages by `created_at` ascending.  
4. One conversation per customer — do not create multiple threads in UI.  
5. Typing is ephemeral — never save as a message bubble.  
6. Offline customer FCM for auto-replies reuses `type=support_reply` / `screen=support_inbox` (same deep link as admin replies).

---

## 8. Error cheat sheet

| HTTP / WS | Meaning | Client action |
|-----------|---------|---------------|
| `401` | Missing/invalid token | Re-login |
| `403` | Wrong role | Hide feature |
| `400` / `422` | Validation (empty message, bad filter) | Show field error |
| `404` | Unknown conversation or unknown customer on start | Refresh list / re-check the customer |
| WS `4401` | Auth failed | Re-login, reconnect |
| WS `4403` | Forbidden conversation | Reload inbox public_id |
| WS `4404` | Conversation missing | Call GET inbox again |

---

## 9. Quick checklist

**Mobile**

- [ ] Token on REST + WS query  
- [ ] Chat button badge from `GET /api/v1/support/unread/` only (never the generic notifications badge)  
- [ ] Load inbox (marks read) before connecting WS  
- [ ] Prefer WS send; REST fallback; optional idempotency key on retry  
- [ ] Handle `message.ack` to confirm the sender's own post  
- [ ] Handle FCM `support_reply` body as the message preview → open Support  
- [ ] `presence.ping` every 30s; reconnect → online; disconnect → offline  
- [ ] Typing + online indicators  

**Admin**

- [ ] List with filters/search; empties hidden unless `include_empty=true`  
- [ ] Order matches server (nulls last); `last_message_sender` for `You:` prefix  
- [ ] Page-level `/ws/support/inbox/` for list updates  
- [ ] Detail clears unread  
- [ ] Live WS for open thread  
- [ ] Composer: Enter sends, Shift+Enter newline, empty blocked, in-flight duplicate blocked  
- [ ] Status patch  
- [ ] Left list move-to-top on `conversation.updated`  
- [ ] Message customer → `POST .../conversations/start/` → open returned `public_id` (no duplicate thread)  

---

## 10. How to verify quickly

1. Customer Token → `POST /api/v1/support/messages/` with a message.  
2. Admin Token → list shows the conversation with unread.  
3. Open two WS clients (customer + admin); send; confirm `message.receive`.  
4. Send `typing.start`; peer sees typing; no new DB message.  
5. Disconnect customer WS; admin replies via REST; customer gets FCM/inbox alert.

Automated: `python manage.py test support.tests`.

Related backend ops notes: `support/docs/backend/support-inbox-ops.md`.
