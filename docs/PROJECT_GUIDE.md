# TaskFlow: Project Management SaaS: project guide

One page for anyone, technical or not: **what it does, how it works, every feature, and how to make your own copy for your requirements.** The technical details are in the [README](https://github.com/olapuwarmanikanth-dev/ai-project-management-saas#readme).

## In one minute

A team task manager for many companies at once, each company's data kept separate. Teams plan work as a list, a Kanban board or a calendar. An AI assistant drafts tasks from a brief and saves nothing until the user confirms.

**Who it is for:** Small teams, agencies and departments that need projects, tasks and a simple dashboard.

## How it works

1. Register, create a workspace and invite your team by email.
2. Create projects and tasks with labels, priorities, due dates and assignees.
3. Work in the list, board (drag and drop or keyboard) or calendar view.
4. Optionally paste a brief and let the AI draft tasks; review and confirm before anything is saved.
5. Follow progress on the dashboard, get reminders, and export or import CSV.

## All features

| Feature | What it means |
|---|---|
| Accounts | sign-up, sign-in, password reset, several workspaces |
| Teams | email invitations, roles, owner protection |
| Work | projects (archivable), tasks, subtasks, labels, priorities, due dates, comments, activity history |
| Views | list with filters, Kanban board, month calendar, My tasks, global search |
| Reporting | dashboard by status, priority, overdue, workload and 14-day trend; CSV export and import with dry run |
| Notifications | in-app, due-date reminders without duplicates, email when SMTP is set up |
| AI assistant | drafts tasks and summaries; cannot save, delete or change roles without the user |
| Admin | audit log and background job list |

## Try it

- **Live demo:** https://taskflow-web-5bgn.onrender.com (free hosting: the first visit after a quiet period can take 30–60 seconds).
- **Animated video guide:** [English](https://olapuwarmanikanth-dev.github.io/project-guide/?p=taskflow&lang=en) · [తెలుగు](https://olapuwarmanikanth-dev.github.io/project-guide/?p=taskflow&lang=te) · [हिन्दी](https://olapuwarmanikanth-dev.github.io/project-guide/?p=taskflow&lang=hi) · [தமிழ்](https://olapuwarmanikanth-dev.github.io/project-guide/?p=taskflow&lang=ta) · [ಕನ್ನಡ](https://olapuwarmanikanth-dev.github.io/project-guide/?p=taskflow&lang=kn)
- **Run it yourself:** follow [the README](https://github.com/olapuwarmanikanth-dev/ai-project-management-saas#run-it). All sample data is fictional.

## Make your own copy for your requirements

### Option 1: no coding (about 5 minutes)

Open the [chat customizer for this app](https://olapuwarmanikanth-dev.github.io/project-guide/customize/?project=taskflow) and describe what you need in English, Telugu, Hindi, Tamil or Kannada. It shows the plan, then builds your copy in your browser and downloads it as a ZIP. Nothing is uploaded.

It can change:

- the product name in the title, header, sign-in page and API
- the company name
- the accent colours (checked for readable contrast)
- the names of the four roles (for example viewer → "Client")
- the names of the four workflow columns (for example done → "Closed")
- extra task fields: text, number, date or a drop-down list (adds the database change, form inputs and tests)

### Option 2: with a developer (bigger changes)

1. Fork or clone https://github.com/olapuwarmanikanth-dev/ai-project-management-saas.
2. Run it locally ([README](https://github.com/olapuwarmanikanth-dev/ai-project-management-saas#run-it)) and run its tests, so you know the starting point works.
3. Change what you need:

| Requirement | Where |
|---|---|
| Email | set SMTP in the backend settings to send real emails |
| AI provider | optional; see the README section on the AI feature |
| Deploy, back up, roll back | see the README section "Deploy, migrate, back up, roll back" |
| Design | [docs/design.md](design.md) |

4. Run the tests again before you use your copy.

**Before you use real data:** the demo uses only fictional data. Put real personal or company data in it only after your own security, privacy and legal checks.

## Licence

MIT: you may copy, change and use it, including commercially, as long as you keep the copyright and licence notice. See [LICENSE](../LICENSE).

Created and maintained by **Manikanth Olapuwar**: [LinkedIn](https://www.linkedin.com/in/manikanth-olapuwar-6aa813324) · [all projects](https://github.com/olapuwarmanikanth-dev)
