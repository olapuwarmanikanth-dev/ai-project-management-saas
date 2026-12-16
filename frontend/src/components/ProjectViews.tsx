import { useState } from "react";
import { Link } from "react-router-dom";
import { patch, qs, request } from "../api/client";
import { STATUSES, STATUS_LABELS, type Status, type Task, type TaskPage } from "../api/types";
import { useAsync } from "../hooks/useAsync";
import { ErrorState, Loading } from "./States";
import { Due, LabelChips, PriorityPill } from "./Tasks";

/** Kanban board. Cards move by drag and drop or, for keyboard users, by the arrow buttons. */
export function Board({ projectId, canWrite, version }: { projectId: number; canWrite: boolean; version: number }) {
  const tasks = useAsync(
    () => request<TaskPage>(`/api/v1/tasks${qs({ project_id: projectId, limit: 200, sort: "position" })}`),
    [projectId, version],
  );
  const [moved, setMoved] = useState<Record<number, Status>>({});
  const [error, setError] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");

  if (tasks.error) return <ErrorState message={tasks.error} onRetry={tasks.reload} />;
  if (!tasks.data) return <Loading />;
  const statusOf = (t: Task) => moved[t.id] ?? t.status;

  async function move(t: Task, to: Status) {
    const from = statusOf(t);
    if (from === to) return;
    setMoved((m) => ({ ...m, [t.id]: to })); // optimistic
    setError(null);
    try {
      await patch(`/api/v1/tasks/${t.id}`, { status: to });
      setAnnounce(`Moved "${t.title}" to ${STATUS_LABELS[to]}.`);
    } catch (err) {
      setMoved((m) => ({ ...m, [t.id]: from }));
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      <p className="sr-only" role="status" aria-live="polite">
        {announce}
      </p>
      <div className="board">
        {STATUSES.map((s, i) => {
          const col = tasks.data!.items.filter((t) => statusOf(t) === s);
          return (
            <section
              key={s}
              className="board-col"
              aria-labelledby={`col-${s}`}
              onDragOver={(e) => canWrite && e.preventDefault()}
              onDrop={(e) => {
                const id = Number(e.dataTransfer.getData("text/plain"));
                const t = tasks.data!.items.find((x) => x.id === id);
                if (t) void move(t, s);
              }}
            >
              <h2 id={`col-${s}`}>
                {STATUS_LABELS[s]} <span className="muted">({col.length})</span>
              </h2>
              <ul className="board-list">
                {col.map((t) => (
                  <li
                    key={t.id}
                    className="board-card"
                    draggable={canWrite}
                    onDragStart={(e) => e.dataTransfer.setData("text/plain", String(t.id))}
                  >
                    <Link to={`/tasks/${t.id}`}>{t.title}</Link>
                    <div className="small">
                      <PriorityPill priority={t.priority} /> <Due task={t} />
                    </div>
                    <div className="small muted">{t.assignee_name ?? "Unassigned"}</div>
                    <LabelChips labels={t.labels} />
                    {canWrite && (
                      <div className="card-moves">
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={i === 0}
                          aria-label={`Move "${t.title}" to ${i > 0 ? STATUS_LABELS[STATUSES[i - 1]] : ""}`}
                          onClick={() => void move(t, STATUSES[i - 1])}
                        >
                          ←
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={i === STATUSES.length - 1}
                          aria-label={`Move "${t.title}" to ${i < STATUSES.length - 1 ? STATUS_LABELS[STATUSES[i + 1]] : ""}`}
                          onClick={() => void move(t, STATUSES[i + 1])}
                        >
                          →
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </>
  );
}

function monthKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

/** Month view of tasks with a due date (Monday-first weeks). */
export function Calendar({ projectId, version }: { projectId: number; version: number }) {
  const [month, setMonth] = useState(() => monthKey(new Date()));
  const tasks = useAsync(
    () => request<Task[]>(`/api/v1/tasks/calendar${qs({ month, project_id: projectId })}`),
    [month, projectId, version],
  );
  const [y, m] = month.split("-").map(Number);
  const first = new Date(y, m - 1, 1);
  const daysInMonth = new Date(y, m, 0).getDate();
  const lead = (first.getDay() + 6) % 7;
  const shift = (n: number) => setMonth(monthKey(new Date(y, m - 1 + n, 1)));
  const title = first.toLocaleDateString(undefined, { month: "long", year: "numeric" });

  return (
    <div>
      <div className="row-between">
        <button type="button" className="btn" onClick={() => shift(-1)}>
          ← Previous month
        </button>
        <h2 aria-live="polite">{title}</h2>
        <button type="button" className="btn" onClick={() => shift(1)}>
          Next month →
        </button>
      </div>
      {tasks.error ? (
        <ErrorState message={tasks.error} onRetry={tasks.reload} />
      ) : !tasks.data ? (
        <Loading />
      ) : (
        <ol className="calendar" aria-label={`Tasks due in ${title}`}>
          {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => (
            <li key={d} className="cal-head" aria-hidden="true">
              {d}
            </li>
          ))}
          {Array.from({ length: lead }, (_, i) => (
            <li key={`pad-${i}`} className="cal-pad" aria-hidden="true" />
          ))}
          {Array.from({ length: daysInMonth }, (_, i) => {
            const iso = `${month}-${String(i + 1).padStart(2, "0")}`;
            const due = tasks.data!.filter((t) => t.due_date === iso);
            return (
              <li key={iso} className="cal-day">
                <span className="cal-num">
                  <span className="sr-only">{new Date(y, m - 1, i + 1).toLocaleDateString()}</span>
                  <span aria-hidden="true">{i + 1}</span>
                </span>
                {due.length > 0 && (
                  <ul>
                    {due.map((t) => (
                      <li key={t.id} className={t.overdue ? "overdue" : t.status === "done" ? "done" : undefined}>
                        <Link to={`/tasks/${t.id}`}>{t.title}</Link>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
