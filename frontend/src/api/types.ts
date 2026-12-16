export type Role = "owner" | "admin" | "member" | "viewer";
export type Status = "todo" | "in_progress" | "in_review" | "done";
export type Priority = "low" | "medium" | "high" | "urgent";

/** Roles allowed to create and edit work. Viewers are read-only. */
export const WRITERS: Role[] = ["owner", "admin", "member"];
export const ADMINS: Role[] = ["owner", "admin"];

export const STATUSES: Status[] = ["todo", "in_progress", "in_review", "done"];
export const PRIORITIES: Priority[] = ["low", "medium", "high", "urgent"];
export const STATUS_LABELS: Record<Status, string> = {
  todo: "To do",
  in_progress: "In progress",
  in_review: "In review",
  done: "Done",
};

export interface Token {
  access_token: string;
  token_type: string;
  expires_in: number;
  organization_id: number;
  role: Role;
}

export interface OrgMembership {
  organization_id: number;
  organization_name: string;
  role: Role;
}

export interface Me {
  id: number;
  email: string;
  full_name: string;
  organization_id: number;
  organization_name: string;
  role: Role;
  memberships: OrgMembership[];
}

export interface Member {
  user_id: number;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
}

export interface Invitation {
  id: number;
  email: string;
  role: Role;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  invite_url?: string;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  archived: boolean;
  created_at: string;
  task_counts: Partial<Record<Status, number>>;
}

export interface Label {
  id: number;
  name: string;
  color: string;
}

export interface Task {
  id: number;
  project_id: number;
  parent_task_id: number | null;
  title: string;
  description: string;
  status: Status;
  priority: Priority;
  due_date: string | null;
  assignee_id: number | null;
  assignee_name: string | null;
  position: number;
  labels: Label[];
  subtask_count: number;
  subtasks_done: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  overdue: boolean;
}

export interface TaskPage {
  items: Task[];
  total: number;
  limit: number;
  offset: number;
}

export interface Comment {
  id: number;
  task_id: number;
  author_id: number | null;
  author_name: string | null;
  body: string;
  created_at: string;
}

export interface Attachment {
  id: number;
  task_id: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  url: string | null;
  created_at: string;
}

export interface Activity {
  id: number;
  task_id: number | null;
  actor_id: number | null;
  actor_name: string | null;
  verb: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface Dashboard {
  by_status: Partial<Record<Status, number>>;
  by_priority: Partial<Record<Priority, number>>;
  overdue: number;
  due_this_week: number;
  workload: { user_id: number | null; name: string; open: number; overdue: number }[];
  trend: { day: string; completed: number; created: number }[];
  projects: number;
}

export interface ImportResult {
  dry_run: boolean;
  created: number;
  skipped: number;
  errors: number;
  rows: { row: number; title: string; outcome: string; message: string | null; task_id: number | null }[];
}

export interface Notification {
  id: number;
  kind: string;
  message: string;
  task_id: number | null;
  read: boolean;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  actor_id: number | null;
  actor_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface JobRun {
  job: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  items: number;
  error: string | null;
}

export interface DraftTask {
  title: string;
  description: string;
  priority: Priority;
  due_in_days: number | null;
  subtasks: string[];
}

export interface Breakdown {
  generation_id: number;
  provider: string;
  model: string;
  label: string;
  draft: { summary: string; tasks: DraftTask[] };
}

export interface SummaryResult {
  generation_id: number;
  provider: string;
  model: string;
  label: string;
  result: { summary: string; highlights: string[]; blockers: { task_id: number; reason: string }[] };
}
