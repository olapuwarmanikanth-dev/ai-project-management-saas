import { useState } from "react";
import { qs, request } from "../api/client";
import type { AuditEvent, JobRun } from "../api/types";
import { ErrorState, Json, Loading, StatusBadge } from "../components/States";
import { when } from "../format";
import { useAsync } from "../hooks/useAsync";

export function AuditPage() {
  const [action, setAction] = useState("");
  const audit = useAsync(() => request<AuditEvent[]>(`/api/v1/audit${qs({ action, limit: 200 })}`), [action]);
  const jobs = useAsync(() => request<JobRun[]>("/api/v1/jobs"), []);

  return (
    <div className="page">
      <h1>Audit log &amp; jobs</h1>
      <section className="card" aria-labelledby="jobs-h">
        <h2 id="jobs-h">Background jobs</h2>
        {jobs.error ? (
          <ErrorState message={jobs.error} onRetry={jobs.reload} />
        ) : !jobs.data ? (
          <Loading />
        ) : jobs.data.length === 0 ? (
          <p className="muted">No job runs yet. Run reminders with “taskflow reminders” or enable the scheduler.</p>
        ) : (
          <table className="table compact">
            <thead>
              <tr>
                <th scope="col">Job</th>
                <th scope="col">Status</th>
                <th scope="col">Started</th>
                <th scope="col">Finished</th>
                <th scope="col">Items</th>
                <th scope="col">Error</th>
              </tr>
            </thead>
            <tbody>
              {jobs.data.map((j, i) => (
                <tr key={i}>
                  <td>{j.job}</td>
                  <td>
                    <StatusBadge status={j.status} />
                  </td>
                  <td>{when(j.started_at)}</td>
                  <td>{when(j.finished_at)}</td>
                  <td>{j.items}</td>
                  <td>{j.error ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section className="card" aria-labelledby="audit-h">
        <div className="row-between">
          <h2 id="audit-h">Audit log</h2>
          <label htmlFor="a-action" className="inline">
            Action{" "}
            <input id="a-action" placeholder="e.g. member.role" value={action} onChange={(e) => setAction(e.target.value)} />
          </label>
        </div>
        {audit.error ? (
          <ErrorState message={audit.error} onRetry={audit.reload} />
        ) : !audit.data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
            <table className="table compact">
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Who</th>
                  <th scope="col">Action</th>
                  <th scope="col">Target</th>
                  <th scope="col">Details</th>
                </tr>
              </thead>
              <tbody>
                {audit.data.map((a) => (
                  <tr key={a.id}>
                    <td>{when(a.created_at)}</td>
                    <td>{a.actor_name ?? "—"}</td>
                    <td>{a.action}</td>
                    <td>
                      {a.entity_type} {a.entity_id}
                    </td>
                    <td>{Object.keys(a.details).length > 0 && <Json value={a.details} label={`Details of ${a.action}`} />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
