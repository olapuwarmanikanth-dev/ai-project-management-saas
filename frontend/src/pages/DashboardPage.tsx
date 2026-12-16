import { useState } from "react";
import { qs, request } from "../api/client";
import { type Dashboard, PRIORITIES, type Project, STATUSES, STATUS_LABELS } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorState, Loading } from "../components/States";
import { day } from "../format";
import { useAsync } from "../hooks/useAsync";

function BarList({ rows, label }: { rows: { name: string; value: number }[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="barlist" aria-label={label}>
      {rows.map((r) => (
        <li key={r.name}>
          <span className="barlist-label">{r.name}</span>
          <span className="barlist-track" aria-hidden="true">
            <span className="barlist-bar" style={{ width: `${(r.value / max) * 100}%` }} />
          </span>
          <span className="barlist-value">{r.value}</span>
        </li>
      ))}
    </ul>
  );
}

export function DashboardPage() {
  const { user } = useAuth();
  const [projectId, setProjectId] = useState("");
  const projects = useAsync(() => request<Project[]>("/api/v1/projects"), []);
  const dash = useAsync(() => request<Dashboard>(`/api/v1/dashboard${qs({ project_id: projectId })}`), [projectId]);
  const d = dash.data;
  const open = d ? STATUSES.filter((s) => s !== "done").reduce((n, s) => n + (d.by_status[s] ?? 0), 0) : 0;
  const maxTrend = d ? Math.max(1, ...d.trend.map((p) => Math.max(p.completed, p.created))) : 1;

  return (
    <div className="page">
      <div className="row-between">
        <h1>Dashboard</h1>
        <label htmlFor="dash-project" className="inline">
          Project{" "}
          <select id="dash-project" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">All projects</option>
            {(projects.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="muted">Welcome back, {user?.full_name}.</p>
      {dash.error ? (
        <ErrorState message={dash.error} onRetry={dash.reload} />
      ) : !d ? (
        <Loading />
      ) : (
        <>
          <dl className="stats">
            <div className="card stat">
              <dt className="stat-label">Open tasks</dt>
              <dd className="stat-value">{open}</dd>
            </div>
            <div className="card stat">
              <dt className="stat-label">Overdue</dt>
              <dd className={`stat-value ${d.overdue ? "overdue" : ""}`}>{d.overdue}</dd>
            </div>
            <div className="card stat">
              <dt className="stat-label">Due in the next 7 days</dt>
              <dd className="stat-value">{d.due_this_week}</dd>
            </div>
            <div className="card stat">
              <dt className="stat-label">Completed</dt>
              <dd className="stat-value">{d.by_status.done ?? 0}</dd>
            </div>
            <div className="card stat">
              <dt className="stat-label">Active projects</dt>
              <dd className="stat-value">{d.projects}</dd>
            </div>
          </dl>
          <div className="grid-2">
            <section className="card" aria-labelledby="h-status">
              <h2 id="h-status">Tasks by status</h2>
              <BarList label="Tasks by status" rows={STATUSES.map((s) => ({ name: STATUS_LABELS[s], value: d.by_status[s] ?? 0 }))} />
            </section>
            <section className="card" aria-labelledby="h-priority">
              <h2 id="h-priority">Open tasks by priority</h2>
              <BarList label="Open tasks by priority" rows={PRIORITIES.map((p) => ({ name: p, value: d.by_priority[p] ?? 0 }))} />
            </section>
            <section className="card" aria-labelledby="h-workload">
              <h2 id="h-workload">Workload (open tasks)</h2>
              <div className="table-wrap">
                <table className="table compact">
                  <thead>
                    <tr>
                      <th scope="col">Person</th>
                      <th scope="col">Open</th>
                      <th scope="col">Overdue</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.workload.map((w) => (
                      <tr key={w.user_id ?? "none"}>
                        <td>{w.name}</td>
                        <td>{w.open}</td>
                        <td className={w.overdue ? "overdue" : undefined}>{w.overdue}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section className="card" aria-labelledby="h-trend">
              <h2 id="h-trend">Last {d.trend.length} days</h2>
              <div className="trend" aria-hidden="true">
                {d.trend.map((p) => (
                  <div key={p.day} className="trend-day" title={`${day(p.day)}: ${p.created} created, ${p.completed} completed`}>
                    <span className="trend-bar created" style={{ height: `${(p.created / maxTrend) * 100}%` }} />
                    <span className="trend-bar completed" style={{ height: `${(p.completed / maxTrend) * 100}%` }} />
                  </div>
                ))}
              </div>
              <p className="small muted">
                <span className="key created" /> created · <span className="key completed" /> completed
              </p>
              <details>
                <summary>Show as table</summary>
                <table className="table compact">
                  <thead>
                    <tr>
                      <th scope="col">Day</th>
                      <th scope="col">Created</th>
                      <th scope="col">Completed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.trend.map((p) => (
                      <tr key={p.day}>
                        <td>{day(p.day)}</td>
                        <td>{p.created}</td>
                        <td>{p.completed}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
