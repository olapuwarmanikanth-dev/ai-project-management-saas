import { expect, type Page, test } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { DEMO_PASSWORD } from "../playwright.config";

// The README screenshots are produced by this suite, not edited by hand.
const shots = path.resolve(import.meta.dirname, "../../docs/screenshots");
mkdirSync(shots, { recursive: true });
const shot = (page: Page, name: string) => page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
const unique = Date.now().toString(36);

async function login(page: Page, email: string, password = DEMO_PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

async function logout(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Email")).toBeVisible();
}

test("register → workspace → project → assign → complete → export", async ({ page }) => {
  const email = `e2e-${unique}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Erin Example");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("a-long-e2e-password");
  await page.getByLabel("Workspace name (optional)").fill("Erin's Studio");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByText("Erin's Studio")).toBeVisible();
  await expect(page.getByText(/owner/).first()).toBeVisible();

  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByLabel("Project name").fill("Launch plan");
  await page.getByLabel("Description").fill("End-to-end test project");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name: "Launch plan" })).toBeVisible();

  const add = page.getByRole("form", { name: "Add task" });
  await add.getByLabel("New task title").fill("Write launch announcement");
  await add.getByLabel("Assignee").selectOption({ label: "Erin Example" });
  await add.getByLabel("Priority").selectOption("high");
  await add.getByRole("button", { name: "Add task" }).click();
  await page.getByRole("link", { name: "Write launch announcement" }).click();

  await expect(page.locator("#t-assignee")).toHaveValue(/\d+/);
  await page.getByRole("button", { name: "Mark complete" }).click();
  await expect(page.locator("#t-status")).toHaveValue("done");
  await expect(page.getByText(/updated status: todo → done/)).toBeVisible();

  await page.getByRole("link", { name: "← Back to project" }).click();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export CSV" }).click();
  const csv = readFileSync(await (await downloadPromise).path(), "utf8");
  expect(csv.split(/\r?\n/)[0]).toContain("title");
  expect(csv).toContain("Write launch announcement");
  expect(csv).toContain(email);

  await page.getByRole("link", { name: "Dashboard" }).click();
  const completed = page.locator(".stat", { hasText: "Completed" });
  await expect(completed.locator(".stat-value")).toHaveText("1");
});

test("demo workspace: dashboard, board, calendar, AI draft confirm", async ({ page }) => {
  await login(page, "owner@example.com");
  await expect(page.locator(".stat", { hasText: "Overdue" }).locator(".stat-value")).not.toHaveText("0");
  await shot(page, "dashboard");

  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("link", { name: "Website relaunch" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  await shot(page, "project-list");

  await page.getByRole("button", { name: "Board", exact: true }).click();
  const todo = page.getByRole("region", { name: /To do/ });
  const firstCard = todo.locator(".board-card").first();
  const title = (await firstCard.getByRole("link").textContent()) ?? "";
  await firstCard.getByRole("button", { name: `Move "${title}" to In progress` }).click();
  await expect(page.getByRole("region", { name: /In progress/ }).getByRole("link", { name: title })).toBeVisible();
  await shot(page, "board");

  await page.getByRole("button", { name: "Calendar" }).click();
  await expect(page.getByRole("list", { name: /Tasks due in/ })).toBeVisible();
  await shot(page, "calendar");

  await page.getByRole("button", { name: "AI task breakdown" }).click();
  await page
    .getByLabel("Project brief")
    .fill("Plan the pricing page refresh.\n- Audit current pricing copy\n- Design new pricing table\n- Ship A/B test");
  await page.getByRole("button", { name: "Draft tasks" }).click();
  await expect(page.getByText("AI-generated draft: review and edit before saving")).toBeVisible();
  const firstTitle = page.getByLabel("Title").first();
  await firstTitle.fill("Audit pricing copy (reviewed)");
  await shot(page, "ai-draft");
  await page.getByRole("button", { name: "Create selected tasks" }).click();
  await expect(page.getByRole("button", { name: "Draft tasks" })).toBeHidden();
  await page.getByRole("button", { name: "List" }).click();
  await page.getByRole("searchbox", { name: "Search", exact: true }).fill("reviewed");
  await page.getByRole("link", { name: "Audit pricing copy (reviewed)" }).click();
  await expect(page.getByText(/created this task from a reviewed AI draft/)).toBeVisible();
  await shot(page, "task-detail");

  await page.getByLabel("Search all projects").fill("pricing");
  await page.getByLabel("Search all projects").press("Enter");
  await expect(page.getByRole("heading", { name: /Search results/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "Fix broken pricing link" })).toBeVisible();

  await page.getByRole("link", { name: "Audit & jobs" }).click();
  await expect(page.getByRole("cell", { name: "ai.confirm" }).first()).toBeVisible();
});

test("invitation flow and viewer is read-only", async ({ page }) => {
  await login(page, "admin@example.com");
  await page.getByRole("link", { name: "Members" }).click();
  const invitee = `invitee-${unique}@example.com`;
  await page.getByLabel("Email").fill(invitee);
  await page.locator("#inv-role").selectOption("viewer");
  await page.getByRole("button", { name: "Send invitation" }).click();
  const link = await page.getByLabel("Invitation link").inputValue();
  expect(link).toContain("/invite?token=");
  await shot(page, "members");
  await logout(page);

  await page.goto(link.replace("http://localhost:5173", ""));
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Full name").fill("Ivy Invitee");
  await page.getByLabel("Email").fill(invitee);
  await page.getByLabel("Password", { exact: true }).fill("another-e2e-password");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "Accept invitation" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByLabel("Organization")).toContainText("Acme Demo Studio (viewer)");

  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("link", { name: "Website relaunch" }).click();
  await expect(page.getByRole("button", { name: "Export CSV" })).toBeVisible();
  await expect(page.getByRole("button", { name: "AI task breakdown" })).toHaveCount(0);
  await expect(page.getByRole("form", { name: "Add task" })).toHaveCount(0);
});

test("other organisations' tasks are not reachable", async ({ page }) => {
  await login(page, "other@example.com");
  await page.goto("/projects/1");
  await expect(page.getByText("Project not found.")).toBeVisible();
});

test("mobile layout @mobile", async ({ page }) => {
  await login(page, "member@example.com");
  await page.getByRole("button", { name: "Menu" }).click();
  await page.getByRole("link", { name: "My tasks" }).click();
  await expect(page.getByRole("heading", { name: "My tasks" })).toBeVisible();
  await shot(page, "mobile-my-tasks");
});
