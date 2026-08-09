# Module 10: Notifications

**Status:** 🟡 Partial, weaker — outbox/reliability pattern is the main gap; real-time transport is cheaper to add than first assessed
**Owner:** _unassigned_
**Thosmamis reference:** `apps/notifications/{models/{notification.py, delivery.py, outbox.py, preference.py}, views/{notification_views.py, preference_views.py}, services/{outbox_processor.py, factory.py, recipient_resolver.py, event_emitter.py}, consumers.py, routing.py}`
**Freightbase location:** `apps/notifications/{models/notification.py, views/notifications.py, services.py}`
**Verification:** models + views + services + the actual WebSocket consumer code read in both repos — this changes the recommendation from the original pass

## Current state in Freightbase

`Notification` exists but is minimal: title, body, level, link, read_at, behind `NotificationListView`/`MarkNotificationReadView`/`MarkAllNotificationsReadView`. There's a deliberate single-entry-point `notify()` function in `services.py` — a good pattern (matches the intent of Thosmamis's `event_emitter.py`), just far thinner: single recipient only, no idempotency, no retry, no multi-channel.

**Correction to the original pass's recommendation, after actually reading `consumers.py`:** Thosmamis's `NotificationConsumer` is a small, standard `AsyncJsonWebsocketConsumer` — connect (join a group), disconnect (leave), and a `notification_message` handler that forwards a group-sent event to the socket. This is boilerplate-level Django Channels code, not a complex subsystem. The original doc recommended an interim polling approach because it assumed the WebSocket layer itself was the expensive part — having read the actual consumer, **the real-time transport is not the hard part; the outbox/retry/multi-channel delivery pattern is.** Revise the recommendation: build the outbox pattern first regardless (as originally planned), but don't defer WebSockets as long as previously suggested — once tenant-aware channel groups are worked out (group name needs to include the tenant schema/subdomain so tenant A's events never reach tenant B's socket), adding the consumer itself is a small, well-scoped task, not a large infra investment.

This remains a genuine capability regression from the original — Thosmamis users see notifications appear instantly; Freightbase users currently would not — but it's a cheaper fix than previously estimated.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Real-time delivery | Django Channels + WebSocket consumers (small, standard code — see above), `routing.py`, socket auth | None | P1 — no longer P0-blocked on infra concerns, see revised recommendation |
| Unread count / detail / action endpoints | `NotificationUnreadCountView`, `NotificationDetailView`, `NotificationActionView` (handles `action_payload` clicks) | Not present — only list/mark-read/mark-all-read | P2 |
| Outbox metrics | `NotificationOutboxMetricsView` — observability into delivery pipeline health | None | P2 (depends on outbox existing first) |
| Event categorization | `event_type`, `category`, `priority` on `Notification` | Only `level` (info/warning/etc. presumably) | P1 |
| Structured payload | `payload` (JSON), `action_payload` (JSON, drives clickable actions in the UI — confirmed by `NotificationActionView`'s existence) | Only a plain `link` string | P1 |
| Delivery tracking | `NotificationDelivery`: per-channel (in-app/email/sms/etc.) delivery status, retries, error, delivered_at | None | P1 |
| Outbox pattern | `NotificationOutbox` + `outbox_processor.py`/`recipient_resolver.py`: event_key (idempotency), aggregate type/id, recipients, retry with `next_retry_at`, dead-lettering | None | P1 — this is a solid reliability pattern (events survive a crash mid-delivery), worth keeping |
| User preferences | `NotificationPreference` + `NotificationPreferenceView`: sound, volume, quiet hours, per-category overrides | None | P2 |

## Tenant-configuration decisions

- [ ] **Real-time transport approach — revised.** Having read the actual `NotificationConsumer` (a small `AsyncJsonWebsocketConsumer`, not a complex subsystem), don't defer this as an "interim polling" fallback the way the first pass suggested — the consumer itself is cheap to build once the tenant-aware channel-group naming is decided (group name must include the tenant schema/subdomain, mirroring how HTTP requests already resolve tenant from subdomain, so a socket in tenant A's group never receives tenant B's events). Build the outbox pattern first (it's transport-independent), then add the WebSocket layer as a normal-priority follow-up, not a deferred one.
- [ ] **Outbox/delivery pattern is architecture, not a tenant setting** — port it regardless of transport sequencing, since it's what makes notification delivery reliable (retries, idempotency) independent of transport.

## Implementation checklist

**Phase A — Data model & reliability pattern**
- [ ] Extend `Notification`: `event_type`, `category`, `priority`, `payload` (JSON), `action_payload` (JSON)
- [ ] `NotificationOutbox` model: event_key, aggregate_type/id, recipients, payload, delivery_status, retries, next_retry_at, dead_lettered_at
- [ ] `NotificationDelivery` model: per-channel delivery record
- [ ] `recipient_resolver`-equivalent (how an event maps to which users get notified — check Thosmamis's logic before reinventing, e.g. role-based fan-out)
- [ ] Celery task to process the outbox (retry logic, dead-letter after N attempts)
- [ ] Tests: idempotent event creation (same event_key doesn't double-deliver), retry/backoff behavior, dead-lettering after max retries

**Phase B — Real-time transport (no longer deferred — build once Phase A's outbox exists)**
- [ ] Add Django Channels, ASGI routing, `NotificationConsumer`-equivalent
- [ ] Tenant-aware channel group naming (schema/subdomain in the group name) + socket auth
- [ ] Tests: a tenant-A socket connection never receives a tenant-B event, even under a deliberately-crafted attempt

**Phase C — Remaining endpoints & preferences**
- [ ] `NotificationUnreadCountView`, `NotificationDetailView`, `NotificationActionView`, `NotificationOutboxMetricsView` equivalents
- [ ] `NotificationPreference` model (sound, volume, quiet hours, category overrides)

## Acceptance criteria
- [ ] Notification delivery survives a mid-delivery crash without duplicating or losing the notification (outbox pattern working)
- [ ] Real-time delivery works and is tenant-isolated — verified by a cross-tenant-leak test, not just "it connects"
