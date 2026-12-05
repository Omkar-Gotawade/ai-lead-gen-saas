# Campaign Preflight and Guided Setup

## Overview

Campaign Preflight adds a review step before an outbound campaign can be activated. It combines sequence quality, audience eligibility, mailbox configuration, recent sending behavior, and daily-volume information into actionable blockers, warnings, and passing checks.

The feature also adds a guided first-run workspace that walks users from creating a draft campaign through prospect discovery and outreach preparation to readiness review and monitoring. Prospect discovery and AI-assisted drafting use the configured services; neither step sends email. A mailbox and a passing preflight are required before campaign activation.

Preflight is a readiness check, not a guarantee of inbox placement or deliverability.

## Guided first-run flow

The authenticated application exposes `/getting-started` as a guided setup page. It provides five stages:

1. **Create a campaign:** save an editable starter campaign and opening sequence.
2. **Find prospects:** launch real discovery using configured integrations; users explicitly save the prospects they want to add to their account.
3. **Prepare outreach:** generate a personalized draft for a saved prospect using the configured AI service. The operation is confirmed and does not send the draft.
4. **Review readiness:** inspect the campaign's preflight results and resolve blockers.
5. **Launch and monitor:** activate a ready campaign and review campaign and deliverability status.

Discovery warns that external services may consume provider credits and provides progress, cancellation, and error feedback. Other product surfaces provide improved loading and empty states, clearer campaign status, confirmations for consequential actions, and a global feedback link.

## Readiness checks

The backend evaluator in `backend/app/services/campaign_preflight.py` produces a structured summary containing `ready`, blocker and warning counts, enrolled and sendable contact counts, and individual findings with suggested actions.

| Area | Blocking conditions | Advisory conditions |
|---|---|---|
| Sequence | No steps; step indexes are not consecutive from 1; negative delay; incomplete opening email or follow-up body; unsupported template placeholders | AI opening step has no saved fallback body |
| Audience | No enrolled contacts waiting to send, or no currently eligible contacts | Some enrolled contacts are ineligible; eligible contacts may still proceed |
| Mailbox | No complete SMTP or SendGrid configuration | — |
| Deliverability | Recent bounce rate exceeds 2% or spam complaint rate exceeds 0.3%, matching the worker pause thresholds | No sending history to assess |
| Daily volume | — | Configured daily volume is already used; remaining sends are deferred by the worker |

Audience eligibility uses active campaign enrollments and checks for a usable email address, send eligibility, do-not-contact flags, and bounce records. The latest `LeadScore` eligibility is considered alongside the lead's stored eligibility. Worker-level safety checks remain in effect after launch.

The supported template variables are `{{first_name}}`, `{{last_name}}`, `{{company}}`, `{{title}}`, `{{email}}`, `{{phone}}`, and `{{sender_name}}`. The worker renders `phone` from the lead's phone/contact-phone value and tolerates whitespace and case variation in placeholders. Unsupported placeholders are reported before launch.

## API behavior

- `GET /api/campaigns/{campaign_id}/preflight` returns read-only preflight results for a campaign owned by the authenticated user. A campaign that does not belong to the user is not exposed.
- `POST /api/campaigns/{campaign_id}/activate` evaluates preflight before changing campaign status or scheduling enrolled work.
- `PUT /api/campaigns/{campaign_id}` also evaluates preflight when a request transitions a campaign to `active`; this closes the activation path that would otherwise bypass the dedicated activation endpoint.
- If blockers exist, activation returns HTTP `409` with a clear message, blocker list, and preflight details. Advisory warnings do not prevent activation.
- Campaign-list responses include `steps_count`, populated by a grouped sequence-step count query.
- If AI sequence generation fails, the API reports an upstream failure rather than returning a success-shaped empty campaign.

## Frontend behavior

- The campaign editor displays readiness, eligible/enrolled counts, blockers, warnings, and actions for resolving findings. Launch is disabled while blockers exist or readiness cannot be fetched; the server remains the final enforcement point.
- Campaign creation is available before mailbox setup, allowing users to build drafts. Launch readiness explains and links to mailbox setup.
- Live discovery, stopping discovery, campaign activation, test email sends, and relevant destructive actions request confirmation. Discovery progress labels match the actual backend pipeline stages.
- Dashboard health and campaign status presentation avoid substituting fabricated values for unavailable data.
- The global feedback link opens a prefilled email. Configure `VITE_FEEDBACK_EMAIL` in the frontend environment to set its recipient; the example value is blank.

## Main implementation files

- `backend/app/services/campaign_preflight.py` — readiness evaluator.
- `backend/app/routes/campaigns.py` — preflight endpoint, activation enforcement, and campaign step counts.
- `backend/app/schemas/campaign.py` — preflight response models and campaign step count field.
- `backend/app/workers/campaign_worker.py` — placeholder rendering for supported variables.
- `backend/tests/test_campaign_preflight.py` — readiness checks, activation guards, warning behavior, response shape, and rendering tests.
- `frontend/src/pages/GettingStarted.jsx` — five-stage guided setup.
- `frontend/src/pages/CampaignEditor.jsx` — preflight display and launch flow.
- `frontend/src/pages/DiscoverLeadsPage.jsx` — confirmed discovery, progress, and result states.
- `frontend/src/App.jsx`, `frontend/src/components/Layout.jsx`, and `frontend/src/pages/Dashboard.jsx` — onboarding route, feedback affordance, navigation, and truthful dashboard states.
- Related campaign, email, lead, mailbox, and settings UI updates provide consistent confirmations, loading/error handling, and empty-state guidance.

## Validation

- Frontend production build: passed.
- Focused backend preflight tests: **11 passed**.
- The full backend test invocation could not complete because an integration-oriented infrastructure check expects an API server at `localhost:8000`, which was not running.
