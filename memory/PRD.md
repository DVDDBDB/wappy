# PRD — WhatsApp Marketing MVP

## Problem Statement (verbatim)
Phase 1: Auth + Meta Spine for a WhatsApp Cloud API marketing app. Single-owner workspace, JWT httpOnly cookie auth, bcrypt hashing, forgot/reset password (link in server logs), left-sidebar shell (6 enabled + 3 "Coming Later"), Settings page for WhatsApp connection (Test Connection, Send Test Message, Sync Templates, Remove demo data), real Meta webhook GET verify + POST signed processing with idempotent storage, MongoDB collections scoped by organization_id, campaign validation service (max 10 recipients, opt-in, approved templates only), placeholder services + feature flags for future phases, pytest coverage. Phase 2 added Inbox + Contacts (two-column Inbox with 24h window, mark-read, status ticks; Contacts CRUD with CSV import/export). Phase 3 added Templates read-only page, Campaigns (list + create wizard + detail with per-recipient status), Dashboard metrics, and hardening (remove-demo confirmation, secrets sweep).

## User Persona
- Solo business owner / marketer running one WhatsApp Business number. Later opens the same workspace to teams and more automation via feature flags.

## Architecture
- Backend: FastAPI + Motor (MongoDB) + PyJWT + bcrypt + httpx. All API routes under `/api/*`.
- Frontend: React 19 + React Router 7 + Tailwind + shadcn/ui + sonner.
- Auth: httpOnly cookie `access_token`, JWT HS256, 8h expiry.
- Collections (org-scoped): organizations, users, contacts, conversations, messages, whatsapp_templates, campaigns, campaign_recipients, webhook_events, status_events, audit_logs, password_reset_tokens.
- Unique indexes: users.email; contacts (organization_id, whatsapp_number); messages.meta_message_id (sparse); whatsapp_templates (org, name, language); status_events (meta_message_id, status).
- Meta: `/app/backend/services/whatsapp_service.py` (test_connection, send_text/template, fetch_templates, process_incoming_message, process_status_update with monotonic status, normalize_phone_number, verify_webhook_signature via constant-time HMAC).

## What's Been Implemented (2026-08)

### Phase 1 — Auth + Meta Spine
- Signup w/ single-owner lock; login/logout/me; forgot-password (logged only) + reset-password
- Left sidebar (6 enabled + 3 "Coming Later")
- Settings → WhatsApp Connection (status card, Test Connection, Send Test Message, Sync Templates, Remove demo data)
- Webhook GET verify (constant-time) + POST signed receiver with idempotency + monotonic status
- Demo seed (4 DEMO: contacts + 2 conversations)
- Campaign validation service, placeholder services, feature flags (all false)

### Phase 2 — Inbox + Contacts
- Contacts CRUD + phone normalization (8-15 intl.), unique per-org number, cascade delete
- CSV import (added/skipped/invalid counts) + CSV export
- Inbox two-column UI: search + unread badges + name + number + polling; 24-hour window enforcement server-side + UI template-picker fallback with exact "The 24-hour service window has closed." message
- Mark-read; failed send records with friendly error

### Phase 3 — Templates + Campaigns + Dashboard + Hardening
- Templates page (read-only, sendable flag = APPROVED && !has_variables)
- Campaigns list + 3-step wizard (name+template → recipients w/ X/10 counter → preview) + AlertDialog confirmation → send now → CampaignDetail page with per-recipient status table + auto-refresh
- Campaign send loops through send_template_message; failures recorded with friendly reason; overall status computed (draft / sent / completed_with_failures)
- Dashboard: connection badge + 6 stat cards (contacts, conversations, sent, delivered, read, failed) + recent 5 conversations with click-through to Inbox
- Remove-demo now behind AlertDialog confirmation
- Webhook status → campaign_recipients wiring already handled by process_status_update

### Tests (all green)
- 37/37 pytest passing (9 Phase 1 + 7 Phase 2 + 6 Phase 3 + 15 API endpoint)
- Runs consistently in ~9s under `-n 2 --dist loadscope`

## Backlog (P0 → P2)
- P1: Dashboard trends (volume + delivery health charts) — currently just stat cards
- P1: Template category filter + "request new template" link out
- P2: All feature-flagged items (AI agents, workflows, team inbox, embedded signup, multi-company, Instagram/RCS/voice, e-commerce, payments, subscriptions, advanced analytics)

## Deployment Notes
- Backend: 0.0.0.0:8001 via supervisor. Frontend: 3000 via craco. External via k8s ingress.
- Env secrets required: `JWT_SECRET`, `META_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN`. Public: `PUBLIC_BASE_URL`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `META_GRAPH_API_VERSION`. Owner bootstrap: `OWNER_EMAIL`, `OWNER_PASSWORD`, `OWNER_NAME`, `ORG_NAME`.

## Test Credentials
See `/app/memory/test_credentials.md`.

## Next Actions
1. Provide Meta Cloud API credentials to flip Settings to Connected and unlock real sends
2. Register the webhook URL from Settings in the Meta app
3. Phase 4+ features via feature flags
