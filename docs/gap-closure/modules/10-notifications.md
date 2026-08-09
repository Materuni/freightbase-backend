# Module 10: Notifications

**Status:** 🟡 Partial, weaker — the real-time layer is the main gap
**Owner:** _unassigned_
**Thosmamis reference:** `apps/notifications/models/{notification.py, delivery.py, outbox.py, preference.py}`, `consumers.py`, `routing.py` (Django Channels/WebSockets)
**Freightbase location:** `apps/notifications/models/notification.py`

## Current state in Freightbase

`Notification` exists but is minimal: title, body, level, link, read_at. There's no delivery tracking, no outbox/retry pattern, no user preferences, and — most importantly — no real-time transport. Thosmamis pushes notifications live over WebSockets (Django Channels); Freightbase's current model reads as request/poll-based at best (confirm actual frontend behavior — it may just be fetched on page load with no live updates at all).

This is a genuine capability regression from the original, not just a thinner data model — Thosmamis users see notifications appear instantly; Freightbase users currently would not.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Real-time delivery | Django Channels + WebSocket consumers, `routing.py`, `auth.py` for socket authentication | None | P0 — but see decision below on whether this is the right investment right now |
| Event categorization | `event_type`, `category`, `priority` on `Notification` | Only `level` (info/warning/etc. presumably) | P1 |
| Structured payload | `payload` (JSON), `action_payload` (JSON, likely drives clickable actions in the UI) | Only a plain `link` string | P1 |
| Delivery tracking | `NotificationDelivery`: per-channel (in-app/email/sms/etc.) delivery status, retries, error, delivered_at | None | P1 |
| Outbox pattern | `NotificationOutbox`: event_key (idempotency), aggregate type/id, recipients, retry with `next_retry_at`, dead-lettering | None | P1 — this is a solid reliability pattern (events survive a crash mid-delivery), worth keeping |
| User preferences | `NotificationPreference`: sound, volume, quiet hours, per-category overrides | None | P2 |

## Tenant-configuration decisions

- [ ] **Real-time transport approach.** Django Channels requires an ASGI server and Redis channel layer — check if Freightbase's current ASGI setup (`freightbase/asgi.py` exists per the settings structure) is already positioned for this or needs infra work. Decide: full WebSocket parity now, or a cheaper interim (short-poll every N seconds) while other modules get built, with WebSockets scheduled as a dedicated follow-up. Recommend the interim approach — this is infra-heavy relative to its priority against the still-missing Finance/Inventory modules, but shouldn't be dropped indefinitely since it's a visible regression from the original.
- [ ] **Outbox/delivery pattern is architecture, not a tenant setting** — port it regardless of the real-time decision, since it's what makes notification delivery reliable (retries, idempotency) independent of transport.

## Implementation checklist

**Phase A — Data model & reliability pattern**
- [ ] Extend `Notification`: `event_type`, `category`, `priority`, `payload` (JSON), `action_payload` (JSON)
- [ ] `NotificationOutbox` model: event_key, aggregate_type/id, recipients, payload, delivery_status, retries, next_retry_at, dead_lettered_at
- [ ] `NotificationDelivery` model: per-channel delivery record
- [ ] Celery task to process the outbox (retry logic, dead-letter after N attempts)
- [ ] Tests: idempotent event creation (same event_key doesn't double-deliver), retry/backoff behavior, dead-lettering after max retries

**Phase B — Real-time transport (per decision above)**
- [ ] If WebSockets: add Django Channels, ASGI routing, consumer, socket auth (tenant-aware — a socket connection must resolve to the correct tenant schema same as HTTP requests do)
- [ ] If interim polling: document it as an explicit interim, add a short-poll endpoint, and log this as a follow-up item so it doesn't get forgotten

**Phase C — Preferences**
- [ ] `NotificationPreference` model (sound, volume, quiet hours, category overrides) — lower priority, can trail

## Acceptance criteria
- [ ] Notification delivery survives a mid-delivery crash without duplicating or losing the notification (outbox pattern working)
- [ ] A decision on real-time transport is documented and implemented per the decision above — this item should not silently stay "partial" forever
