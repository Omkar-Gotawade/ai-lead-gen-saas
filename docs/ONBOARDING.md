# Prosario onboarding

This workflow is additive. Existing campaigns, mailboxes, discovery jobs, and sending continue to use their current records and routes.

## What a new user does

1. After sign-in, a user with no prior campaigns, leads, or mailbox sees **Welcome**.
2. **Get Started** opens the four-step business wizard. Drafts save automatically. **Skip for now** returns to the dashboard and can be resumed from Getting started or Settings → Business profile.
3. **Explore Demo** shows labeled sample data. The demo API rejects send, launch, discovery, research, and generation, so it cannot email anyone or call paid providers.
4. **Guided campaign** creates a normal draft campaign, then uses the existing discovery, research, email generation, and preflight services. Launch requires an explicit confirmation. Critical preflight findings block activation on the server.

Accounts that already have a campaign, lead, or mailbox are marked skipped and are not sent back to the welcome screen.

## Feature flag

Set `ONBOARDING_ENABLED=false` to hide the workflow. Campaign, discovery, and sending routes stay available. The welcome screen is not shown when the flag is off.

## Data

Migration `015_onboarding` adds:

- `business_profiles`
- `user_onboarding_states`
- `onboarding_events`
- `user_feedback`
- `website_analyses`
- `guided_campaign_states`

The migration only creates missing tables. It does not change or delete existing campaign, lead, or mailbox data. `downgrade` drops only those new tables.

Apply it with:

```bash
cd backend
alembic upgrade head
```

The API process also creates missing tables from the SQLAlchemy models on startup. Run the Alembic revision anyway so production databases have a recorded migration.

## Website analysis

Public `http` and `https` URLs on ports 80 and 443 can be analyzed. Loopback, private, link-local, and metadata addresses are rejected, including redirect targets. Page text is treated as untrusted data. Suggestions are saved only after the user applies them. If analysis fails, the wizard continues with manual entry.

No new provider is required. Analysis uses the existing OpenRouter configuration when `OPENROUTER_API_KEY` is set. Without that key, only visible page metadata is returned and unknown fields stay empty.

## Rollback

1. Set `ONBOARDING_ENABLED=false` and restart the API and frontend build. Core sending keeps working.
2. To remove the new tables after the flag has been off, run `alembic downgrade cbe53f97b98e` from `backend`. That deletes onboarding data only.

## Limits

- Website analysis runs in the request, with an 8 second timeout and a 200 KB page cap. It does not crawl the site into the lead database.
- Guided discovery calls the existing lead-discovery job queue. If the worker is down, the job is marked failed and the user can enter prospects another way.
- Checklist progress is derived from saved profile, campaign, lead, research, generation, mailbox, preflight, and launch state.
- Readiness findings do not promise inbox placement.
- A conversational onboarding assistant, industry templates, and adaptive strategy recommendations are not part of this release.
