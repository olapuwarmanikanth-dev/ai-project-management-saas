# Case study: a multi-tenant task manager where the AI can only suggest

## The problem

Team task managers are the standard full-stack exercise, and they hide three hard parts:

1. **Tenant isolation.** One missing `WHERE organization_id = …` leaks a customer's data. The leak is easiest to miss in places nobody reads twice: a CSV export, a dashboard aggregate, the context sent to an AI model.
2. **Roles that hold up at the edges.** For example: who may manage an owner, what happens to the last owner, and whether a removed member keeps a valid token.
3. **AI that adds work without taking control.** A model that writes straight to the database turns every prompt injection into a data change.

## Approach

**One way in for every object.**
- Every tenant-owned table carries `organization_id`.
- Every route loads objects through one helper, which returns 404 for another organisation's ids. Returning 404 rather than 403 means outsiders cannot even confirm that an id exists.
- Lists, search, the dashboard, CSV export and the AI project snapshot all filter by the caller's organisation in SQL.
- The tests attack this directly:
  - a sweep over every id route using another organisation's ids;
  - writes that reference a foreign project, label or assignee;
  - an end-to-end test that changes the URL.

**Tokens that can be revoked.**
- Access tokens are 30-minute JWTs that carry a `token_version`.
- Sign-out and password reset bump the version, so every existing token stops working at once, with no token blocklist to maintain.
- Membership and role are read from the database on every request, so a removed member or a demoted admin loses access on their next request.

**AI output is a draft, never an action.**
- The task-breakdown endpoint stores the model's JSON as an `ai_generations` row with status `draft`. It creates no tasks.
- The user edits the draft in the UI. The confirm endpoint then re-validates the *user's* edited tasks and creates them. The model's output is never trusted at that point.
- The model is given no tools. The brief is escaped and marked as data.
- Output that fails the strict schema, a refusal or a truncated reply returns 502 and stores nothing.
- The project summary is built only from one project the caller can see. Any "blocker" that points at a task id outside that set is dropped, so the model cannot invent a link.
- Every confirmation is audited.

**Operational details often skipped in demos.**
- CSV export neutralises spreadsheet formulas.
- CSV import is a dry run by default and reports each row: created, duplicate or error.
- The reminder job is idempotent: a unique key per user, task and day means re-runs never send the same reminder twice.
- Email is held in an outbox unless SMTP is configured.
- Migrations are checked for drift in CI, and a Docker compose smoke test drives the API through nginx.

## Results

- **Automated tests, all passing locally:**
  - 60 backend tests on PostgreSQL;
  - 16 frontend component tests;
  - 5 Playwright end-to-end tests against the real API and database: register → create project → assign → complete → export; board, calendar and AI draft → confirm; invitation → join as viewer; cross-organisation access; mobile.
- **Ruff and mypy strict** report no issues on the backend; **oxlint and tsc** report none on the frontend.
- **Isolation:** no id route, list or export returns another organisation's data in the tests. Cross-tenant access returns 404.
- **AI safety in the tests:**
  - An injected "delete every project" line in a brief leaves every project in place and becomes, at most, draft text.
  - Six kinds of malformed model output save nothing.

These are test results, not production measurements. The app has not been deployed or used by real teams. The AI quality has only been exercised with the offline mock provider.

## What I would do next

- Deploy the free-tier blueprint (`render.yaml` plus a hosted Postgres) and add an uptime check.
- Run an automated accessibility audit (axe) in the Playwright suite, and test with a screen reader.
- Run the Anthropic provider against a small set of real briefs and measure how much users edit the drafts.
- Move the rate limiter and the reminder scheduler out of the process (Redis or Postgres advisory locks) so the API can run as more than one instance.
- Allow reordering within a board column (the `position` field already exists).
