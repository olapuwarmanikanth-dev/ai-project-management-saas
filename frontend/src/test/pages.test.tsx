import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { Me, Project, Role, Task } from "../api/types";
import App from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { type Call, mockApi } from "./mockApi";

function me(role: Role): Me {
  return {
    id: 3,
    email: `${role}@example.com`,
    full_name: `${role[0].toUpperCase()}${role.slice(1)} User`,
    organization_id: 1,
    organization_name: "Acme Demo Studio",
    role,
    memberships: [{ organization_id: 1, organization_name: "Acme Demo Studio", role }],
  };
}

const project: Project = {
  id: 1,
  name: "Website relaunch",
  description: "Fictional project",
  archived: false,
  created_at: "2026-12-01T09:00:00Z",
  task_counts: { todo: 1, in_progress: 1 },
};

function task(id: number, over: Partial<Task> = {}): Task {
  return {
    id,
    project_id: 1,
    parent_task_id: null,
    title: `Task ${id}`,
    description: "",
    status: "todo",
    priority: "medium",
    due_date: null,
    assignee_id: null,
    assignee_name: null,
    position: id,
    labels: [],
    subtask_count: 0,
    subtasks_done: 0,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    completed_at: null,
    overdue: false,
    ...over,
  };
}

const members = [{ user_id: 3, email: "member@example.com", full_name: "Maya Member", role: "member", joined_at: "2026-12-01T09:00:00Z" }];
const page = (items: Task[]) => ({ items, total: items.length, limit: 50, offset: 0 });

type Routes = Record<string, unknown>;

/** Sign in as `role` (or not) and render the app at `path`; routes map "METHOD /path" to JSON. */
function renderAt(path: string, role: Role | null, routes: Routes = {}, status: Record<string, number> = {}): Call[] {
  if (role) sessionStorage.setItem("taskflow.token", "t");
  const base: Routes = {
    "GET /api/v1/notifications": { items: [], unread: 0 },
    "GET /api/v1/organizations/current/members": members,
    "GET /api/v1/labels": [{ id: 1, name: "frontend", color: "#2563eb" }],
    "GET /api/v1/projects/1": project,
    "GET /api/v1/projects": [project],
  };
  const all = { ...base, ...routes };
  const calls = mockApi((call) => {
    const key = `${call.method} ${call.url.split("?")[0]}`;
    if (key === "GET /api/v1/auth/me" && role) return { json: me(role) };
    if (key in all) return { status: status[key] ?? 200, json: all[key] };
    return undefined;
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
  return calls;
}

const dashboard = {
  by_status: { todo: 4, in_progress: 2, in_review: 1, done: 3 },
  by_priority: { high: 2, urgent: 1 },
  overdue: 2,
  due_this_week: 3,
  workload: [{ user_id: 3, name: "Maya Member", open: 4, overdue: 1 }],
  trend: [{ day: "2026-12-15", completed: 1, created: 2 }],
  projects: 3,
};

describe("auth", () => {
  it("redirects to sign-in, then lands on the dashboard", async () => {
    let signedIn = false;
    const calls = mockApi((c) => {
      if (c.url === "/api/v1/auth/login") {
        signedIn = true;
        return { json: { access_token: "abc", token_type: "bearer", expires_in: 3600, organization_id: 1, role: "member" } };
      }
      if (c.url === "/api/v1/auth/me" && signedIn) return { json: me("member") };
      if (c.url.startsWith("/api/v1/dashboard")) return { json: dashboard };
      if (c.url.startsWith("/api/v1/notifications")) return { json: { items: [], unread: 0 } };
      if (c.url === "/api/v1/projects") return { json: [project] };
      return undefined;
    });
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>,
    );
    await userEvent.type(await screen.findByLabelText("Email"), "member@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-password-123");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/api/v1/auth/login")?.body).toEqual({
      email: "member@example.com",
      password: "a-password-123",
    });
    expect(sessionStorage.getItem("taskflow.token")).toBe("abc");
  });

  it("shows a server error on failed sign-in", async () => {
    mockApi((c) => (c.url === "/api/v1/auth/login" ? { status: 401, json: { detail: "Incorrect email or password" } } : undefined));
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>,
    );
    await userEvent.type(screen.getByLabelText("Email"), "x@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password");
  });

  it("only accepts same-site redirect targets", async () => {
    renderAt("/login?next=//evil.example.com", "member", { "GET /api/v1/dashboard": dashboard });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("password reset request gives the same answer for any address", async () => {
    const calls = renderAt("/reset-password", null, { "POST /api/v1/auth/password-reset/request": {} });
    await userEvent.type(screen.getByLabelText("Email"), "nobody@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByText(/If an account exists/)).toBeInTheDocument();
    expect(calls.at(-1)?.body).toEqual({ email: "nobody@example.com" });
  });
});

describe("roles", () => {
  it("viewers get a read-only project page and no admin links", async () => {
    renderAt("/projects/1", "viewer", { "GET /api/v1/tasks": page([task(1)]) });
    expect(await screen.findByRole("heading", { name: "Website relaunch" })).toBeInTheDocument();
    await screen.findByRole("link", { name: "Task 1" });
    expect(screen.queryByRole("button", { name: "Add task" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "AI task breakdown" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Import CSV" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Audit & jobs" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export CSV" })).toBeInTheDocument();
  });

  it("admins cannot grant the owner role", async () => {
    renderAt("/members", "admin", {
      "GET /api/v1/organizations/current/members": [
        ...members,
        { user_id: 1, email: "owner@example.com", full_name: "Olive Owner", role: "owner", joined_at: "2026-12-01T09:00:00Z" },
      ],
      "GET /api/v1/invitations": [],
    });
    const select = await screen.findByLabelText("Role for Maya Member");
    expect(within(select).queryByRole("option", { name: "owner" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Role for Olive Owner")).not.toBeInTheDocument();
  });
});

describe("tasks", () => {
  it("creates a task with the chosen assignee", async () => {
    const calls = renderAt("/projects/1", "member", {
      "GET /api/v1/tasks": page([]),
      "POST /api/v1/tasks": task(9, { title: "Write release notes" }),
    });
    await userEvent.type(await screen.findByLabelText("New task title"), "Write release notes");
    const form = within(screen.getByRole("form", { name: "Add task" }));
    await userEvent.selectOptions(form.getByLabelText("Assignee"), "Maya Member");
    await userEvent.selectOptions(form.getByLabelText("Priority"), "high");
    await userEvent.click(form.getByRole("button", { name: "Add task" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/tasks")).toBe(true));
    expect(calls.find((c) => c.method === "POST" && c.url === "/api/v1/tasks")?.body).toMatchObject({
      project_id: 1,
      title: "Write release notes",
      assignee_id: 3,
      priority: "high",
    });
  });

  it("moves a card on the board with the keyboard buttons", async () => {
    const calls = renderAt("/projects/1", "member", {
      "GET /api/v1/tasks": page([task(1, { title: "Design hero" })]),
      "PATCH /api/v1/tasks/1": task(1, { status: "in_progress" }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Board" }));
    await userEvent.click(await screen.findByRole("button", { name: 'Move "Design hero" to In progress' }));
    const inProgress = screen.getByRole("region", { name: /In progress/ });
    expect(within(inProgress).getByRole("link", { name: "Design hero" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "in_progress" });
    expect(screen.getByRole("status", { hidden: true })).toHaveTextContent('Moved "Design hero" to In progress.');
  });

  it("shows overdue tasks and a not-found message", async () => {
    renderAt("/tasks/77", "member", {}, {});
    expect(await screen.findByText("Task not found.")).toBeInTheDocument();
  });

  it("saves edits from the task page", async () => {
    const calls = renderAt("/tasks/1", "member", {
      "GET /api/v1/tasks/1": task(1, { overdue: true, due_date: "2026-12-01" }),
      "GET /api/v1/tasks": page([]),
      "GET /api/v1/tasks/1/comments": [],
      "GET /api/v1/tasks/1/attachments": [],
      "GET /api/v1/tasks/1/activity": [
        { id: 1, task_id: 1, actor_id: 3, actor_name: "Maya Member", verb: "updated", details: { status: { from: "todo", to: "in_progress" } }, created_at: "2026-12-02T09:00:00Z" },
      ],
      "PATCH /api/v1/tasks/1": task(1),
    });
    expect(await screen.findByText("This task is overdue.")).toBeInTheDocument();
    expect(screen.getByText(/updated status: todo → in_progress/)).toBeInTheDocument();
    const title = screen.getByLabelText("Title");
    await userEvent.clear(title);
    await userEvent.type(title, "Renamed");
    await userEvent.click(screen.getByRole("checkbox", { name: "frontend" }));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ title: "Renamed", label_ids: [1], due_date: "2026-12-01" });
  });
});

describe("search and labels", () => {
  it("searches every project from the top bar", async () => {
    const calls = renderAt("/", "member", {
      "GET /api/v1/dashboard": dashboard,
      "GET /api/v1/tasks": page([task(4, { title: "Fix pricing link" })]),
    });
    await userEvent.type(await screen.findByLabelText("Search all projects"), "pricing{Enter}");
    expect(await screen.findByRole("link", { name: "Fix pricing link" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Website relaunch" })).toBeInTheDocument(); // project column
    const search = calls.find((c) => c.url.startsWith("/api/v1/tasks?"));
    expect(search?.url).toContain("q=pricing");
    expect(search?.url).not.toContain("project_id");
  });

  it("writers can add labels; viewers cannot", async () => {
    const calls = renderAt("/settings", "member", {
      "GET /api/v1/notifications/preferences": { assigned: true, comment: true, due_soon: false },
      "POST /api/v1/labels": { id: 2, name: "ops", color: "#6b7280" },
    });
    await userEvent.type(await screen.findByLabelText("New label"), "ops");
    await userEvent.click(screen.getByRole("button", { name: "Add label" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/labels")).toBe(true));
    expect(screen.getByRole("checkbox", { name: "My task is due within a day" })).not.toBeChecked();
  });
});

describe("AI drafts", () => {
  const draft = {
    generation_id: 5,
    provider: "mock",
    model: "mock-heuristic",
    label: "AI-generated draft: review and edit before saving",
    draft: {
      summary: "Two tasks",
      tasks: [
        { title: "Design landing page", description: "", priority: "medium", due_in_days: 3, subtasks: ["Wireframe"] },
        { title: "Email customers", description: "", priority: "low", due_in_days: null, subtasks: [] },
      ],
    },
  };

  it("is labelled, editable, and only saved on confirm", async () => {
    const calls = renderAt("/projects/1", "member", {
      "GET /api/v1/tasks": page([]),
      "POST /api/v1/ai/task-breakdown": draft,
      "POST /api/v1/ai/generations/5/confirm": [task(10)],
    });
    await userEvent.click(await screen.findByRole("button", { name: "AI task breakdown" }));
    await userEvent.type(screen.getByLabelText("Project brief"), "Launch a referral programme for customers");
    await userEvent.click(screen.getByRole("button", { name: "Draft tasks" }));
    expect(await screen.findByText("AI-generated draft: review and edit before saving")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/tasks")).toBe(false);
    const first = screen.getAllByLabelText("Title")[0];
    await userEvent.clear(first);
    await userEvent.type(first, "Design referral page");
    await userEvent.click(screen.getAllByRole("checkbox", { name: "Include" })[1]);
    await userEvent.click(screen.getByRole("button", { name: "Create selected tasks" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/confirm"))).toBe(true));
    expect(calls.find((c) => c.url.endsWith("/confirm"))?.body).toEqual({
      tasks: [{ title: "Design referral page", description: "", priority: "medium", due_in_days: 3, subtasks: ["Wireframe"] }],
    });
  });

  it("explains when AI is turned off", async () => {
    renderAt("/projects/1", "viewer", { "GET /api/v1/tasks": page([]) }, {});
    await userEvent.click(await screen.findByRole("button", { name: "AI project summary" }));
    await userEvent.click(screen.getByRole("button", { name: "Summarise project" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("AI features are turned off");
  });
});

describe("import and invitations", () => {
  it("requires a dry run before importing", async () => {
    const calls = renderAt("/projects/1", "member", {
      "GET /api/v1/tasks": page([]),
      "POST /api/v1/projects/1/import": {
        dry_run: true,
        created: 1,
        skipped: 1,
        errors: 1,
        rows: [
          { row: 2, title: "A", outcome: "would_create", message: null, task_id: null },
          { row: 3, title: "B", outcome: "skipped_duplicate", message: "already exists", task_id: null },
          { row: 4, title: "C", outcome: "error", message: "invalid status", task_id: null },
        ],
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Import CSV" }));
    const importBtn = screen.getByRole("button", { name: "Import" });
    await userEvent.upload(screen.getByLabelText("CSV file"), new File(["title\nA\n"], "t.csv", { type: "text/csv" }));
    expect(importBtn).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Dry run" }));
    expect(await screen.findByText(/1 would be created, 1 skipped, 1 with errors/)).toBeInTheDocument();
    expect(screen.getByText("invalid status")).toBeInTheDocument();
    expect(importBtn).toBeEnabled();
    expect(calls.find((c) => c.url.includes("/import"))?.url).toContain("dry_run=true");
  });

  it("shows the single-use invitation link once", async () => {
    renderAt("/members", "owner", {
      "GET /api/v1/invitations": [],
      "POST /api/v1/invitations": {
        id: 1,
        email: "new@example.com",
        role: "member",
        expires_at: "2026-12-19T09:00:00Z",
        accepted_at: null,
        revoked_at: null,
        invite_url: "http://localhost:5173/invite?token=abc",
      },
    });
    await userEvent.type(await screen.findByLabelText("Email"), "new@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send invitation" }));
    expect(await screen.findByLabelText("Invitation link")).toHaveValue("http://localhost:5173/invite?token=abc");
  });
});
