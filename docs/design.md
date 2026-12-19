# TaskFlow — design

A multi-user, multi-tenant project and task manager with one bounded AI feature: it drafts a task breakdown from a project brief, and it summarises a project's activity and blockers. AI output is always a draft. A person edits and confirms it before anything is saved, and no AI path can delete data, invite users or change permissions.

## Product scope

| Area | Included |
|---|---|
| Accounts | register, sign in, sign out (server-side token revocation), password reset through an email outbox (development) or SMTP (when configured) |
| Workspaces | create, rename; invite by email (single-use, hashed, expiring token bound to the invited address); roles owner / admin / member / viewer; role changes and removal; audit trail |
| Work | projects (archive), tasks with subtasks (`parent_task_id`), labels, priority, status, due date, assignee, comments, attachment metadata (no file bytes stored or served), activity history |
| Views | list (search, filter, sort, pagination), kanban (status columns; keyboard: move left/right buttons), calendar (month grid by due date) |
| Notifications | in-app (assignment, comment on your task, due soon); per-user preferences; email only when `EMAIL_ENABLED` + SMTP configured |
| Reporting | dashboard (status counts, overdue, workload by assignee, 14-day completion trend), CSV export (audited), CSV import with validation, dry run and duplicate handling |
| AI | `POST /ai/task-breakdown` (draft) → user edits → `POST /ai/generations/{id}/confirm` saves tasks; `POST /ai/summarize` over data the caller can see; mock provider for demo/CI; Anthropic adapter optional; feature flag `AI_ENABLED` |
| Ops | Alembic migrations, seed data (`taskflow seed`), health/ready, rate limits, structured logs with emails masked, reminder job (in-process scheduler + `taskflow reminders`), job status endpoint |

## Roles and permissions

| Action | owner | admin | member | viewer |
|---|:-:|:-:|:-:|:-:|
| Read projects, tasks, comments, activity, dashboard | ✓ | ✓ | ✓ | ✓ |
| Create/edit tasks, comments, labels; move on kanban | ✓ | ✓ | ✓ | – |
| Delete a task / comment | ✓ | ✓ | own comments; tasks they created | – |
| Create, edit, archive projects | ✓ | ✓ | ✓ | – |
| Delete a project | ✓ | ✓ | – | – |
| CSV export | ✓ | ✓ | ✓ | ✓ |
| CSV import | ✓ | ✓ | ✓ | – |
| AI task breakdown / confirm | ✓ | ✓ | ✓ | – |
| AI summary | ✓ | ✓ | ✓ | ✓ |
| Invite, change roles, remove members | ✓ | ✓ (not owners, cannot grant owner) | – | – |
| Rename workspace, audit log | ✓ | ✓ | – | – |
| Transfer ownership / grant owner | ✓ | – | – | – |

There is always at least one owner. The last owner cannot be demoted or removed.

**Tenant isolation.** Every tenant-owned row carries `organization_id`. Every query is filtered by the caller's active organisation, and the role is re-read from the membership on every request. Objects in another organisation return **404**, so the API does not reveal whether they exist. Tests try cross-tenant reads, writes, moves (a task into another org's project), label and assignee injection, and ID guessing on every route family.

## Authentication trade-off

Access tokens are short-lived JWTs (30 min) sent as `Authorization: Bearer`. The token names the user, the active organisation and a `token_version`. Sign-out and password reset bump `users.token_version`, so every issued token is revoked immediately, and there is no refresh token to steal. Because nothing rides in cookies, CSRF does not apply. The cost is that a stolen token is usable until revoked or expired. Mitigations: CSP, a strict CORS allowlist, sessionStorage (cleared when the tab closes), and a short expiry. Cookie sessions with CSRF tokens would be the choice for a server-rendered app. For an SPA plus API on separate origins, bearer tokens are simpler to secure correctly.

Passwords: argon2id, minimum 10 characters. Login, register and reset are rate-limited per IP. Login does not reveal whether an email exists (timing is equalised with a dummy hash).

## Data model

```mermaid
erDiagram
  users ||--o{ memberships : has
  organizations ||--o{ memberships : has
  organizations ||--o{ invitations : issues
  organizations ||--o{ projects : owns
  projects ||--o{ tasks : contains
  tasks ||--o{ tasks : "subtasks (parent_task_id)"
  organizations ||--o{ labels : owns
  tasks ||--o{ task_labels : tagged
  labels ||--o{ task_labels : tags
  tasks ||--o{ comments : has
  tasks ||--o{ attachments_metadata : has
  organizations ||--o{ activity_events : logs
  users ||--o{ notifications : receives
  organizations ||--o{ ai_generations : records
  organizations ||--o{ audit_events : logs
```

Tables: `users`, `organizations`, `memberships` (unique user+org), `invitations` (token sha256, expiry, accepted_at), `password_resets` (token sha256, expiry, used_at), `email_outbox`, `projects`, `tasks` (status, priority, due_date, assignee_id, parent_task_id, position, completed_at, search index), `labels` (unique org+name), `task_labels`, `comments`, `attachments_metadata`, `activity_events`, `notifications` (unique dedupe key), `ai_generations` (draft/confirmed/discarded, provider, model, tokens), `audit_events`, `job_runs`. Every tenant table has an `organization_id` foreign key and index. Timestamps are `timestamptz` in UTC.

Search uses `ILIKE` on title and description through bound parameters, backed by a trigram index (`pg_trgm`). Sort and filter columns come from an allowlist, never from raw SQL.

## API (`/api/v1`)

- **Auth:** `POST /auth/register`, `/auth/login`, `/auth/logout`, `/auth/password-reset/request`, `/auth/password-reset/confirm`, `/auth/switch-organization`; `GET /auth/me`.
- **Organisations:** `POST /organizations`, `PATCH /organizations/current`, `GET /organizations/current/members`, `PATCH /members/{user_id}`, `DELETE /members/{user_id}`, `POST /invitations`, `GET /invitations`, `DELETE /invitations/{id}`, `POST /invitations/accept`.
- **Projects:** `GET/POST /projects`, `GET/PATCH/DELETE /projects/{id}`, `GET /projects/{id}/export.csv`, `POST /projects/{id}/import` (`dry_run`).
- **Tasks:** `GET /tasks?project_id&status&assignee_id&label_id&priority&due_before&due_after&q&parent_id&sort&order&limit&offset`, `POST /tasks`, `GET/PATCH/DELETE /tasks/{id}`, `GET /tasks/calendar?month=YYYY-MM`.
- **Comments, attachments, activity:** `GET/POST /tasks/{id}/comments`, `DELETE /comments/{id}`, `GET/POST /tasks/{id}/attachments`, `DELETE /attachments/{id}`, `GET /tasks/{id}/activity`.
- **Labels:** `GET/POST /labels`, `PATCH/DELETE /labels/{id}`.
- **Notifications:** `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`, `GET/PUT /notifications/preferences`.
- **Dashboard and audit:** `GET /dashboard`, `GET /audit`.
- **AI:** `POST /ai/task-breakdown`, `POST /ai/generations/{id}/confirm`, `POST /ai/generations/{id}/discard`, `POST /ai/summarize`.
- **Ops:** `GET /health`, `GET /ready`, `GET /jobs` (reminder job status); OpenAPI at `/docs`.

---

Created and maintained by Manikanth Olapuwar. Official repository: https://github.com/olapuwarmanikanth-dev/ai-project-management-saas. See [NOTICE](../NOTICE).
