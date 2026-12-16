import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { post } from "../api/client";
import { type Label, type Member, PRIORITIES, type Priority, STATUS_LABELS, type Task } from "../api/types";
import { day } from "../format";

export function StatusPill({ status }: { status: Task["status"] }) {
  return <span className={`badge st-${status}`}>{STATUS_LABELS[status]}</span>;
}

export function PriorityPill({ priority }: { priority: Priority }) {
  return <span className={`badge pr-${priority}`}>{priority}</span>;
}

export function LabelChips({ labels }: { labels: Label[] }) {
  return (
    <>
      {labels.map((l) => (
        <span key={l.id} className="chip" style={{ borderColor: l.color }}>
          <span className="dot" style={{ background: l.color }} aria-hidden="true" />
          {l.name}
        </span>
      ))}
    </>
  );
}

export function Due({ task }: { task: Task }) {
  if (!task.due_date) return <span className="muted">—</span>;
  return (
    <span className={task.overdue ? "overdue" : undefined}>
      {day(task.due_date)}
      {task.overdue && <span className="sr-only"> (overdue)</span>}
      {task.overdue && <span className="badge st-failed">overdue</span>}
    </span>
  );
}

/** Pass projectNames to add a Project column (cross-project lists). */
export function TaskTable({ tasks, projectNames }: { tasks: Task[]; projectNames?: Record<number, string> }) {
  const showProject = projectNames !== undefined;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Task</th>
            <th scope="col">Status</th>
            <th scope="col">Priority</th>
            <th scope="col">Due</th>
            <th scope="col">Assignee</th>
            {showProject && <th scope="col">Project</th>}
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => (
            <tr key={t.id}>
              <td>
                <Link to={`/tasks/${t.id}`}>{t.title}</Link>{" "}
                {t.subtask_count > 0 && (
                  <span className="small muted">
                    ({t.subtasks_done}/{t.subtask_count} subtasks)
                  </span>
                )}
                <div>
                  <LabelChips labels={t.labels} />
                </div>
              </td>
              <td>
                <StatusPill status={t.status} />
              </td>
              <td>
                <PriorityPill priority={t.priority} />
              </td>
              <td>
                <Due task={t} />
              </td>
              <td>{t.assignee_name ?? <span className="muted">Unassigned</span>}</td>
              {showProject && (
                <td>
                  <Link to={`/projects/${t.project_id}`}>{projectNames?.[t.project_id] ?? `Project #${t.project_id}`}</Link>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Quick-add form. Used for top-level tasks and (with parentId) subtasks. */
export function NewTaskForm({
  projectId,
  parentId,
  members,
  onCreated,
}: {
  projectId: number;
  parentId?: number;
  members: Member[];
  onCreated: (t: Task) => void;
}) {
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState<Priority>("medium");
  const [due, setDue] = useState("");
  const [assignee, setAssignee] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const prefix = parentId ? `sub-${parentId}` : `new-${projectId}`;
  // Subtask fields get distinct names: the task page also has the parent's own fields.
  const name = (field: string) => (parentId ? `Subtask ${field.toLowerCase()}` : field);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const t = await post<Task>("/api/v1/tasks", {
        project_id: projectId,
        parent_task_id: parentId ?? null,
        title,
        priority,
        due_date: due || null,
        assignee_id: assignee ? Number(assignee) : null,
      });
      setTitle("");
      setDue("");
      setAssignee("");
      onCreated(t);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="filters" onSubmit={(e) => void submit(e)} aria-label={parentId ? "Add subtask" : "Add task"}>
      <label htmlFor={`${prefix}-title`} className="grow">
        {parentId ? "Subtask title" : "New task title"}
        <input id={`${prefix}-title`} required maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label htmlFor={`${prefix}-priority`}>
        {name("Priority")}
        <select id={`${prefix}-priority`} value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
          {PRIORITIES.map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
      </label>
      <label htmlFor={`${prefix}-due`}>
        {name("Due date")}
        <input id={`${prefix}-due`} type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </label>
      <label htmlFor={`${prefix}-assignee`}>
        {name("Assignee")}
        <select id={`${prefix}-assignee`} value={assignee} onChange={(e) => setAssignee(e.target.value)}>
          <option value="">Unassigned</option>
          {members.map((m) => (
            <option key={m.user_id} value={m.user_id}>
              {m.full_name}
            </option>
          ))}
        </select>
      </label>
      <button className="btn btn-primary align-end" type="submit" disabled={busy}>
        {parentId ? "Add subtask" : "Add task"}
      </button>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
