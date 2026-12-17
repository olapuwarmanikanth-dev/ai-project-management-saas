# Requirements Traceability Matrix — Project 5

Source: Portfolio Master Blueprint, Project 5 (AI-enabled full-stack SaaS application) and the common standards.

Status values: `DONE`, `PARTIAL`, `NOT IMPLEMENTED`, `BLOCKED`. Paths are relative to the repository root. Backend tests live in `backend/tests/`, frontend component tests in `frontend/src/test/pages.test.tsx` ("vitest"), and end-to-end tests in `frontend/e2e/taskflow.spec.ts` ("e2e").

## A. Product and user experience

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| REQ-001 | Register, sign in, sign out, password reset (documented development flow) | `backend/app/api/auth.py`. Reset links go to the email outbox (`taskflow outbox` in development). Tests: `test_register_creates_an_owned_workspace_and_rejects_duplicates`, `test_logout_revokes_every_token`, `test_password_reset_flow_through_the_outbox`, `test_expired_reset_token_is_refused`; vitest "password reset request gives the same answer for any address"; e2e "register → workspace → …" | DONE |
| REQ-002 | Organisations/workspaces, safe invite flow, roles owner/admin/member/viewer | `backend/app/api/organizations.py`: invite tokens stored only as a sha256 hash, single-use, expiring, bound to the invited email, revocable. Tests: `test_invitation_accept_is_single_use_and_bound_to_the_email`, `test_revoked_and_expired_invitations_fail`, `test_switching_organisation_requires_membership`; e2e "invitation flow and viewer is read-only" | DONE |
| REQ-003 | Projects, tasks, subtasks, labels, priorities, due dates, comments, attachment metadata, activity history | `backend/app/api/work.py`; `frontend/src/pages/TaskPage.tsx`. Tests: `test_task_lifecycle_records_activity_and_completion`, `test_subtasks_stay_one_level_and_in_the_same_project`, `test_labels_are_unique_per_organisation`, `test_attachment_metadata_is_validated_and_never_served`; vitest "saves edits from the task page" | DONE |
| REQ-004 | List, kanban and calendar views with search, sort, filter, pagination | `frontend/src/pages/ProjectPage.tsx`, `frontend/src/components/ProjectViews.tsx`; `GET /api/v1/tasks`, `GET /api/v1/tasks/calendar`. Tests: `test_filters_search_sort_and_pagination`, `test_calendar_month`; vitest "moves a card on the board with the keyboard buttons"; e2e "demo workspace …" | DONE |
| REQ-005 | Assignment, status transitions, due-date reminders, notification preferences | `backend/app/services/notify.py`, `backend/app/services/reminders.py`; Settings page. Tests: `test_comments_notify_assignee_and_creator_with_preferences`, `test_reminders_are_idempotent_and_recorded`, `test_reminders_respect_preferences`; vitest "writers can add labels; viewers cannot" (also checks the preference form) | DONE |
| REQ-006 | Responsive, keyboard-friendly, accessible labels, empty/loading/error states, confirmation for destructive actions | `frontend/src/components/States.tsx`; labelled controls, skip link, live region for board moves; `window.confirm` before deleting a project, task, label or member; mobile CSS. e2e "mobile layout @mobile". No automated accessibility audit (axe) was run, and no screen-reader testing was done | PARTIAL |

## B. AI feature

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| REQ-007 | Task breakdown from a brief; user reviews and confirms before saving | `POST /api/v1/ai/task-breakdown` stores a draft `ai_generations` row and no tasks; `POST /api/v1/ai/generations/{id}/confirm` creates the tasks. Tests: `test_breakdown_is_a_draft_until_confirmed`, `test_discard_and_ownership`, `test_due_dates_from_drafts`; vitest "is labelled, editable, and only saved on confirm"; e2e "demo workspace …" | DONE |
| REQ-008 | Summary and overdue blockers from authorised data only | `POST /api/v1/ai/summarize` (`project_snapshot`: one project, the caller's organisation); blockers with unknown task ids are dropped. Test: `test_summary_uses_only_authorised_data_and_drops_invented_blockers` | DONE |
| REQ-009 | Strict JSON schema output; AI-generated label; editable before saving | `backend/app/ai/__init__.py` (`_strict` schema, pydantic validation, refusal and max_tokens handling). Tests: `test_invalid_model_output_saves_nothing` (6 cases), `test_anthropic_adapter_over_a_fake_transport`; label shown in `ProjectTools.tsx` | DONE |
| REQ-010 | Mock AI for local demo and CI; AI cannot delete, invite or change permissions | `MockProvider` is the default; no tools are passed to the model, and the only write path is the user's confirm. Tests: `test_brief_is_escaped_as_data_in_the_prompt`, `test_ai_input_limits_flags_and_tenancy`; vitest "explains when AI is turned off" | DONE |
| REQ-011 | Optional real provider | `AnthropicProvider` (`claude-opus-5-5`, structured output, server-side fallback), tested only over a fake transport. **Not run against the live API** (no paid keys in this project) | PARTIAL |

## C. Admin, search and reporting

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| REQ-012 | Workspace settings, member management, role changes, audit trail | `backend/app/api/organizations.py`, `GET /api/v1/audit`; Members, Settings and Audit pages. Tests: `test_role_changes_respect_owner_rules_and_are_audited`, `test_removed_member_loses_access_immediately`, `test_audit_is_admin_only_and_scoped`; vitest "admins cannot grant the owner role" | DONE |
| REQ-013 | Dashboard: status, overdue, workload by assignee, completion trend | `GET /api/v1/dashboard`; `DashboardPage.tsx`. Test: `test_dashboard_matches_the_seed`; e2e checks the Completed count after completing a task | DONE |
| REQ-014 | Search across authorised projects/tasks with indexes and safe queries | `ILIKE` with escaped wildcards and bound parameters; `ix_tasks_title_trgm` (pg_trgm GIN index); search box in the top bar → `SearchPage.tsx`. Tests: `test_lists_and_search_never_include_other_organisations`; vitest "searches every project from the top bar"; e2e search step | DONE |
| REQ-015 | CSV export; import validation and duplicate handling | `backend/app/api/reports.py` (formula escaping, dry run by default, per-row errors, duplicate skipping, row cap). Tests: `test_export_is_csv_with_formula_cells_neutralised_and_audited`, `test_import_dry_run_validation_and_duplicates`, `test_export_then_import_round_trip_skips_everything`; vitest "requires a dry run before importing"; e2e export | DONE |
| REQ-016 | In-app notifications; email only when explicitly configured | `notifications` API and page; `backend/app/services/email.py` (status "held" unless `EMAIL_ENABLED` and SMTP are set). Test: `test_notifications_of_other_users_are_not_reachable`. SMTP sending has not been exercised against a real server | DONE |

## D. Operational readiness

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| REQ-017 | Migrations, seed data, backup/restore guidance, health endpoints | `backend/alembic/versions/0001_initial_schema.py`; `taskflow seed`; `/health`, `/ready`; README "Deploy, migrate, back up, roll back". CI: migration round trip, `alembic check`, seed run twice | DONE |
| REQ-018 | Rate limits, API validation, structured logs, background reminder jobs | `backend/app/core/ratelimit.py` (authentication, API, AI); pydantic models; `backend/app/core/logging.py` (JSON, request id, redaction); `ReminderScheduler` + `job_runs`. Tests: `test_login_is_rate_limited`, `test_reminders_are_idempotent_and_recorded` | DONE |
| REQ-019 | Feature flags for AI and email | `AI_ENABLED`, `AI_PROVIDER`, `EMAIL_ENABLED` (`backend/app/core/config.py`), reported by `/ready`. Test: `test_ai_input_limits_flags_and_tenancy` | DONE |
| REQ-020 | Demo accounts without real user information | `backend/app/seed.py` (fictional `@example.com` users; password from `DEMO_PASSWORD`, never hard-coded) | DONE |

## Data model, API, security

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| REQ-021 | Required tables; tenant ownership on every tenant-owned table; FKs, unique constraints, indexes, UTC timestamps | `backend/app/db/models.py`, `docs/design.md` (ER diagram). Every tenant-owned table has `organization_id`; all timestamps are `timestamptz` | DONE |
| REQ-022 | Auth and CRUD endpoints; search/filter/sort/pagination; dashboard; CSV; AI endpoints; OpenAPI; health and job status | `backend/app/api/*.py`; `/docs`; `GET /api/v1/jobs` | DONE |
| REQ-023 | Modern password hashing; short-lived token strategy | argon2 (`backend/app/core/security.py`); 30-minute JWT with `token_version` revocation. Tests: `test_tampered_or_foreign_org_token_is_rejected`, `test_login_errors_do_not_reveal_which_part_was_wrong` | DONE |
| REQ-024 | Authorisation on every object operation; IDOR and cross-tenant tests | `get_owned` returns 404 across tenants. Tests: `test_other_organisations_objects_are_404`, `test_cross_tenant_references_in_writes_are_refused`, `test_viewer_is_read_only`, `test_members_delete_only_their_own_tasks_and_comments`; e2e "other organisations' tasks are not reachable" | DONE |
| REQ-025 | CSRF (if cookies), CORS allowlist, secure headers, rate limits | Bearer tokens, not cookies, so CSRF does not apply (`docs/design.md`); CORS allowlist; CSP and related headers in `backend/app/main.py` and `frontend/nginx.conf.template` | DONE |
| REQ-026 | Validate attachment metadata and size; never serve uploads | Type allowlist, size limit, https-only links; no upload or download endpoint. Test: `test_attachment_metadata_is_validated_and_never_served` | DONE |
| REQ-027 | Audit role changes, invitations, exports, destructive operations; redact personal data from logs | `backend/app/services/audit.py`, called from the organisation, project, export and AI-confirm routes; log redaction of emails, tokens and phone numbers. Tests: `test_role_changes_respect_owner_rules_and_are_audited`, `test_project_delete_is_admin_only_and_audited`, `test_audit_is_admin_only_and_scoped` (no email address in audit details) | DONE |
| REQ-028 | Secrets only via environment; `.env.example` with placeholders | `.env.example`; production refuses the default `JWT_SECRET`; gitleaks in CI | DONE |

## Testing, delivery, documentation

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| REQ-029 | Backend unit and API tests (CRUD, validation, auth, tenancy, roles) | 60 pytest tests on PostgreSQL | DONE |
| REQ-030 | Migration tests and seed smoke test | CI backend job: `reset-db`, downgrade to base, upgrade, `alembic check`, seed twice, reminders | DONE |
| REQ-031 | Frontend component tests (forms, filters, kanban, error states) | 16 vitest tests | DONE |
| REQ-032 | Playwright: register/login → workspace → task → assign → complete → export | e2e "register → workspace → project → assign → complete → export" | DONE |
| REQ-033 | AI schema validation and mock-provider tests | `test_invalid_model_output_saves_nothing`, `test_breakdown_is_a_draft_until_confirmed`, `test_anthropic_adapter_over_a_fake_transport` | DONE |
| REQ-034 | CI: format, lint, type checks, tests, build | `.github/workflows/ci.yml`: backend, frontend, e2e, docker, secrets jobs | DONE |
| REQ-035 | Docker and deployment | `backend/Dockerfile`, `frontend/Dockerfile`, `compose.yaml`, `render.yaml`. Live: https://taskflow-web-5bgn.onrender.com (Render free plan + Neon Postgres), verified 2026-12-17: site 200, API `/ready` database ok, demo sign-in 200 | DONE |
| REQ-036 | Demo script, screenshots (dashboard, kanban, task detail, AI draft), architecture and auth trade-offs, limitations, rollback guidance | `README.md`, `docs/design.md`, `docs/case-study.md`, `docs/screenshots/` (taken by the e2e suite) | DONE |

## Summary

| Status | Count |
|---|---|
| DONE | 34 |
| PARTIAL | 2 (REQ-006 no automated accessibility audit, REQ-011 live AI provider not run) |
