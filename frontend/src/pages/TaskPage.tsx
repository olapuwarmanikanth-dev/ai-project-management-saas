import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { del, patch, post, qs, request } from "../api/client";
import {
  type Activity,
  type Attachment,
  type Comment,
  PRIORITIES,
  type Priority,
  STATUSES,
  STATUS_LABELS,
  type Status,
  type Task,
  type TaskPage as TaskPageT,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ADMINS, WRITERS } from "../api/types";
import { Empty, ErrorState, Loading, Notice } from "../components/States";
import { NewTaskForm, TaskTable } from "../components/Tasks";
import { useLabels, useMembers } from "../hooks/useOrgData";
import { bytes, label, when } from "../format";
import { useAsync } from "../hooks/useAsync";

function errText(err: unknown) {
  return err instanceof Error ? err.message : String(err);
}

function describe(a: Activity): string {
  const d = a.details;
  if (a.verb === "updated" && d && typeof d === "object") {
    const changed = Object.entries(d)
      .map(([k, v]) => {
        const pair = v as { from?: unknown; to?: unknown } | null;
        return pair && typeof pair === "object" && "to" in pair
          ? `${label(k)}: ${String(pair.from ?? "—")} → ${String(pair.to ?? "—")}`
          : label(k);
      })
      .join(", ");
    return `updated ${changed}`;
  }
  if (a.verb === "created_from_ai_draft") return "created this task from a reviewed AI draft";
  return label(a.verb);
}

export function TaskPage() {
  const id = Number(useParams().id);
  const { user, can } = useAuth();
  const navigate = useNavigate();
  const [version, setVersion] = useState(0);
  const bump = () => setVersion((v) => v + 1);
  const task = useAsync(() => request<Task>(`/api/v1/tasks/${id}`), [id, version]);
  const subtasks = useAsync(
    () => request<TaskPageT>(`/api/v1/tasks${qs({ parent_id: id, top_level: "false", limit: 200 })}`),
    [id, version],
  );
  const comments = useAsync(() => request<Comment[]>(`/api/v1/tasks/${id}/comments`), [id, version]);
  const attachments = useAsync(() => request<Attachment[]>(`/api/v1/tasks/${id}/attachments`), [id, version]);
  const activity = useAsync(() => request<Activity[]>(`/api/v1/tasks/${id}/activity`), [id, version]);
  const members = useMembers();
  const labels = useLabels();
  const [form, setForm] = useState<{
    title: string;
    description: string;
    status: Status;
    priority: Priority;
    due_date: string;
    assignee_id: string;
    label_ids: number[];
  } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [comment, setComment] = useState("");
  const [att, setAtt] = useState({ filename: "", content_type: "application/pdf", size_bytes: "", url: "" });

  const t = task.data;
  // Reset the edit form whenever a newer version of the task arrives (adjusting state during
  // render, as React recommends, instead of in an effect).
  const [formFor, setFormFor] = useState<string | null>(null);
  const loadedKey = t ? `${t.id}:${t.updated_at}` : null;
  if (t && loadedKey !== formFor) {
    setFormFor(loadedKey);
    setForm({
        title: t.title,
        description: t.description,
        status: t.status,
        priority: t.priority,
        due_date: t.due_date ?? "",
        assignee_id: t.assignee_id ? String(t.assignee_id) : "",
      label_ids: t.labels.map((l) => l.id),
    });
  }

  if (task.error) return <ErrorState message={/not found/i.test(task.error) ? "Task not found." : task.error} onRetry={task.reload} />;
  if (!t || !form) return <Loading />;
  const canWrite = can(...WRITERS);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    setSaved(false);
    try {
      await fn();
      bump();
      return true;
    } catch (err) {
      setError(errText(err));
      return false;
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (
      await act(() =>
        patch(`/api/v1/tasks/${id}`, {
          ...form,
          due_date: form!.due_date || null,
          assignee_id: form!.assignee_id ? Number(form!.assignee_id) : null,
        }),
      )
    )
      setSaved(true);
  }

  const set = (k: "title" | "description" | "status" | "priority" | "due_date" | "assignee_id") =>
    (e: { target: { value: string } }) => setForm({ ...form!, [k]: e.target.value });

  return (
    <div className="page">
      <p className="small">
        <Link to={`/projects/${t.project_id}`}>← Back to project</Link>
        {t.parent_task_id && (
          <>
            {" "}
            · <Link to={`/tasks/${t.parent_task_id}`}>Parent task</Link>
          </>
        )}
      </p>
      <h1>{t.title}</h1>
      {t.overdue && <Notice kind="warn">This task is overdue.</Notice>}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      <div className="split">
        <div>
          <form className="card form-grid wide" onSubmit={(e) => void save(e)} aria-label="Task details">
            <label htmlFor="t-title">Title</label>
            <input id="t-title" required maxLength={300} value={form.title} onChange={set("title")} disabled={!canWrite} />
            <label htmlFor="t-desc">Description</label>
            <textarea id="t-desc" rows={5} maxLength={10000} value={form.description} onChange={set("description")} disabled={!canWrite} />
            <div className="filters">
              <label htmlFor="t-status">
                Status
                <select id="t-status" value={form.status} onChange={set("status")} disabled={!canWrite}>
                  {STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {STATUS_LABELS[s]}
                    </option>
                  ))}
                </select>
              </label>
              <label htmlFor="t-priority">
                Priority
                <select id="t-priority" value={form.priority} onChange={set("priority")} disabled={!canWrite}>
                  {PRIORITIES.map((p) => (
                    <option key={p}>{p}</option>
                  ))}
                </select>
              </label>
              <label htmlFor="t-due">
                Due date
                <input id="t-due" type="date" value={form.due_date} onChange={set("due_date")} disabled={!canWrite} />
              </label>
              <label htmlFor="t-assignee">
                Assignee
                <select id="t-assignee" value={form.assignee_id} onChange={set("assignee_id")} disabled={!canWrite}>
                  <option value="">Unassigned</option>
                  {(members.data ?? []).map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.full_name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <fieldset className="label-set" disabled={!canWrite}>
              <legend>Labels</legend>
              {(labels.data ?? []).map((l) => (
                <label key={l.id} className="check">
                  <input
                    type="checkbox"
                    checked={form.label_ids.includes(l.id)}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        label_ids: e.target.checked ? [...form.label_ids, l.id] : form.label_ids.filter((x) => x !== l.id),
                      })
                    }
                  />
                  <span className="dot" style={{ background: l.color }} aria-hidden="true" /> {l.name}
                </label>
              ))}
            </fieldset>
            {canWrite && (
              <div className="actions">
                <button className="btn btn-primary" type="submit">
                  Save changes
                </button>
                {form.status !== "done" && (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void act(() => patch(`/api/v1/tasks/${id}`, { status: "done" }))}
                  >
                    Mark complete
                  </button>
                )}
                {(can(...ADMINS) || user?.role === "member") && (
                  <button
                    type="button"
                    className="btn danger"
                    onClick={() =>
                      window.confirm("Delete this task and its subtasks?") &&
                      void act(async () => {
                        await del(`/api/v1/tasks/${id}`);
                        navigate(`/projects/${t.project_id}`);
                      })
                    }
                  >
                    Delete task
                  </button>
                )}
              </div>
            )}
            {saved && <Notice kind="success">Saved.</Notice>}
            <p className="small muted">
              Created {when(t.created_at)} · Updated {when(t.updated_at)}
              {t.completed_at && ` · Completed ${when(t.completed_at)}`}
            </p>
          </form>

          {!t.parent_task_id && (
            <section className="card" aria-labelledby="sub-h">
              <h2 id="sub-h">
                Subtasks{" "}
                <span className="muted">
                  ({t.subtasks_done}/{t.subtask_count} done)
                </span>
              </h2>
              {subtasks.data && subtasks.data.items.length > 0 ? (
                <TaskTable tasks={subtasks.data.items} />
              ) : (
                <p className="muted">No subtasks.</p>
              )}
              {canWrite && <NewTaskForm projectId={t.project_id} parentId={id} members={members.data ?? []} onCreated={bump} />}
            </section>
          )}

          <section className="card" aria-labelledby="com-h">
            <h2 id="com-h">Comments</h2>
            {comments.data && comments.data.length > 0 ? (
              <ul className="comments">
                {comments.data.map((c) => (
                  <li key={c.id}>
                    <div className="small muted">
                      <strong>{c.author_name ?? "Former member"}</strong> · {when(c.created_at)}
                      {(c.author_id === user?.id || can(...ADMINS)) && (
                        <button
                          type="button"
                          className="btn btn-ghost small"
                          aria-label={`Delete comment from ${when(c.created_at)}`}
                          onClick={() => void act(() => del(`/api/v1/comments/${c.id}`))}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                    <p className="pre">{c.body}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty title="No comments yet" />
            )}
            {canWrite && (
              <form
                className="form-grid wide"
                onSubmit={(e) => {
                  e.preventDefault();
                  void act(() => post(`/api/v1/tasks/${id}/comments`, { body: comment })).then((ok) => ok && setComment(""));
                }}
              >
                <label htmlFor="comment">Add a comment</label>
                <textarea id="comment" rows={3} required maxLength={10000} value={comment} onChange={(e) => setComment(e.target.value)} />
                <button className="btn" type="submit">
                  Post comment
                </button>
              </form>
            )}
          </section>
        </div>

        <div>
          <section className="card" aria-labelledby="att-h">
            <h2 id="att-h">Attachments</h2>
            <p className="small muted">Metadata and an optional https link only — files are not uploaded in this demo.</p>
            {attachments.data && attachments.data.length > 0 ? (
              <ul className="plain">
                {attachments.data.map((a) => (
                  <li key={a.id}>
                    {a.url ? (
                      <a href={a.url} target="_blank" rel="noopener noreferrer">
                        {a.filename}
                      </a>
                    ) : (
                      a.filename
                    )}{" "}
                    <span className="small muted">
                      {a.content_type} · {bytes(a.size_bytes)}
                    </span>
                    {canWrite && (
                      <button
                        type="button"
                        className="btn btn-ghost small"
                        aria-label={`Remove ${a.filename}`}
                        onClick={() => void act(() => del(`/api/v1/attachments/${a.id}`))}
                      >
                        Remove
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">None.</p>
            )}
            {canWrite && (
              <form
                className="form-grid"
                onSubmit={(e) => {
                  e.preventDefault();
                  void act(() =>
                    post(`/api/v1/tasks/${id}/attachments`, {
                      ...att,
                      size_bytes: Number(att.size_bytes),
                      url: att.url || null,
                    }),
                  ).then((ok) => ok && setAtt({ filename: "", content_type: "application/pdf", size_bytes: "", url: "" }));
                }}
              >
                <label htmlFor="a-name">File name</label>
                <input id="a-name" required maxLength={255} value={att.filename} onChange={(e) => setAtt({ ...att, filename: e.target.value })} />
                <label htmlFor="a-type">Type</label>
                <select id="a-type" value={att.content_type} onChange={(e) => setAtt({ ...att, content_type: e.target.value })}>
                  {["application/pdf", "image/png", "image/jpeg", "text/plain", "text/csv", "application/zip"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
                <label htmlFor="a-size">Size (bytes)</label>
                <input id="a-size" type="number" min={1} required value={att.size_bytes} onChange={(e) => setAtt({ ...att, size_bytes: e.target.value })} />
                <label htmlFor="a-url">Link (https, optional)</label>
                <input id="a-url" type="url" pattern="https://.*" value={att.url} onChange={(e) => setAtt({ ...att, url: e.target.value })} />
                <button className="btn" type="submit">
                  Add attachment
                </button>
              </form>
            )}
          </section>

          <section className="card" aria-labelledby="act-h">
            <h2 id="act-h">Activity</h2>
            {activity.data && activity.data.length > 0 ? (
              <ol className="activity">
                {activity.data.map((a) => (
                  <li key={a.id}>
                    <strong>{a.actor_name ?? "System"}</strong> {describe(a)}
                    <div className="small muted">{when(a.created_at)}</div>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="muted">No activity.</p>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
