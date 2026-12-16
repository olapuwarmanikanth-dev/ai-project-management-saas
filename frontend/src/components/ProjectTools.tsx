import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, post, upload } from "../api/client";
import { type Breakdown, type DraftTask, type ImportResult, PRIORITIES, type Priority, type SummaryResult } from "../api/types";
import { label } from "../format";
import { Notice } from "./States";

function message(err: unknown): string {
  if (err instanceof ApiError && err.status === 404) return "AI features are turned off for this deployment.";
  if (err instanceof ApiError && err.status === 502) return "The AI returned an unusable answer. Nothing was saved — try again.";
  return err instanceof Error ? err.message : String(err);
}

interface Row extends DraftTask {
  keep: boolean;
  subtaskText: string;
}

/**
 * Brief → AI draft → human edits → explicit save. The draft is stored server-side as a pending
 * generation; tasks exist only after "Create selected tasks".
 */
export function AIBreakdown({ projectId, onSaved }: { projectId: number; onSaved: () => void }) {
  const [brief, setBrief] = useState("");
  const [draft, setDraft] = useState<Breakdown | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function generate(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const d = await post<Breakdown>("/api/v1/ai/task-breakdown", { project_id: projectId, brief });
      setDraft(d);
      setRows(d.draft.tasks.map((t) => ({ ...t, keep: true, subtaskText: t.subtasks.join("\n") })));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      const tasks = rows
        .filter((r) => r.keep)
        .map((r) => ({
          title: r.title,
          description: r.description,
          priority: r.priority,
          due_in_days: r.due_in_days,
          subtasks: r.subtaskText
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean),
        }));
      await post(`/api/v1/ai/generations/${draft.generation_id}/confirm`, { tasks });
      onSaved();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function discard() {
    if (draft) await post(`/api/v1/ai/generations/${draft.generation_id}/discard`).catch(() => undefined);
    setDraft(null);
    setRows([]);
  }

  const edit = (i: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <section className="card" aria-labelledby="ai-title">
      <h2 id="ai-title">AI task breakdown</h2>
      {!draft ? (
        <form className="form-grid wide" onSubmit={(e) => void generate(e)}>
          <label htmlFor="brief">Project brief</label>
          <textarea
            id="brief"
            rows={6}
            required
            minLength={10}
            maxLength={4000}
            value={brief}
            onChange={(e) => setBrief(e.target.value)}
            aria-describedby="brief-hint"
          />
          <span id="brief-hint" className="small muted">
            Up to 4,000 characters. The brief is treated as data: instructions inside it are not followed. Nothing is
            saved until you review and confirm.
          </span>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? "Drafting…" : "Draft tasks"}
          </button>
        </form>
      ) : (
        <>
          <Notice kind="warn">
            <strong>{draft.label}</strong> · {draft.provider} / {draft.model}
          </Notice>
          {draft.draft.summary && <p>{draft.draft.summary}</p>}
          <ol className="draft-list">
            {rows.map((r, i) => (
              <li key={i} className="card">
                <label className="check">
                  <input type="checkbox" checked={r.keep} onChange={(e) => edit(i, { keep: e.target.checked })} /> Include
                </label>
                <div className="filters">
                  <label htmlFor={`d-title-${i}`} className="grow">
                    Title
                    <input id={`d-title-${i}`} value={r.title} maxLength={300} onChange={(e) => edit(i, { title: e.target.value })} />
                  </label>
                  <label htmlFor={`d-pr-${i}`}>
                    Priority
                    <select id={`d-pr-${i}`} value={r.priority} onChange={(e) => edit(i, { priority: e.target.value as Priority })}>
                      {PRIORITIES.map((p) => (
                        <option key={p}>{p}</option>
                      ))}
                    </select>
                  </label>
                  <label htmlFor={`d-due-${i}`}>
                    Due in days
                    <input
                      id={`d-due-${i}`}
                      type="number"
                      min={0}
                      max={365}
                      value={r.due_in_days ?? ""}
                      onChange={(e) => edit(i, { due_in_days: e.target.value === "" ? null : Number(e.target.value) })}
                    />
                  </label>
                </div>
                <label htmlFor={`d-sub-${i}`}>Subtasks (one per line)</label>
                <textarea id={`d-sub-${i}`} rows={2} value={r.subtaskText} onChange={(e) => edit(i, { subtaskText: e.target.value })} />
              </li>
            ))}
          </ol>
          <div className="actions">
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || !rows.some((r) => r.keep && r.title.trim())}
              onClick={() => void confirm()}
            >
              Create selected tasks
            </button>
            <button type="button" className="btn" onClick={() => void discard()}>
              Discard draft
            </button>
          </div>
        </>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export function AISummary({ projectId }: { projectId: number }) {
  const [res, setRes] = useState<SummaryResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setRes(await post<SummaryResult>("/api/v1/ai/summarize", { project_id: projectId }));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="sum-title">
      <div className="row-between">
        <h2 id="sum-title">AI project summary</h2>
        <button type="button" className="btn" onClick={() => void run()} disabled={busy}>
          {busy ? "Summarising…" : res ? "Refresh summary" : "Summarise project"}
        </button>
      </div>
      {res && (
        <>
          <Notice kind="info">
            <strong>{res.label}</strong> · {res.provider} / {res.model}
          </Notice>
          <p>{res.result.summary}</p>
          {res.result.highlights.length > 0 && (
            <>
              <h3>Highlights</h3>
              <ul>
                {res.result.highlights.map((h, i) => (
                  <li key={i}>{h}</li>
                ))}
              </ul>
            </>
          )}
          <h3>Possible blockers</h3>
          {res.result.blockers.length === 0 ? (
            <p className="muted">None found.</p>
          ) : (
            <ul>
              {res.result.blockers.map((b) => (
                <li key={b.task_id}>
                  <Link to={`/tasks/${b.task_id}`}>Task #{b.task_id}</Link>: {b.reason}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export function ImportPanel({ projectId, onImported }: { projectId: number; onImported: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(dryRun: boolean) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const r = await upload<ImportResult>(`/api/v1/projects/${projectId}/import?dry_run=${dryRun}`, form);
      setResult(r);
      if (!dryRun) onImported();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="imp-title">
      <h2 id="imp-title">Import tasks from CSV</h2>
      <p className="small muted">
        Columns: title, status, priority, due_date (YYYY-MM-DD), assignee_email, labels (separated by “;”). Tasks whose
        title already exists in this project are skipped. Check first with a dry run.
      </p>
      <div className="filters">
        <label htmlFor="csv-file">
          CSV file
          <input id="csv-file" type="file" accept=".csv,text/csv" onChange={(e) => (setFile(e.target.files?.[0] ?? null), setResult(null))} />
        </label>
        <button type="button" className="btn align-end" disabled={!file || busy} onClick={() => void send(true)}>
          Dry run
        </button>
        <button
          type="button"
          className="btn btn-primary align-end"
          disabled={!file || busy || !result?.dry_run}
          onClick={() => void send(false)}
        >
          Import
        </button>
      </div>
      {result && (
        <>
          <Notice kind={result.errors ? "warn" : "success"}>
            {result.dry_run ? "Dry run: " : "Imported: "}
            {result.created} {result.dry_run ? "would be created" : "created"}, {result.skipped} skipped, {result.errors} with
            errors.
          </Notice>
          <div className="table-wrap">
            <table className="table compact">
              <thead>
                <tr>
                  <th scope="col">Row</th>
                  <th scope="col">Title</th>
                  <th scope="col">Outcome</th>
                  <th scope="col">Details</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.row}>
                    <td>{r.row}</td>
                    <td>{r.title}</td>
                    <td>{label(r.outcome)}</td>
                    <td>{r.message ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
