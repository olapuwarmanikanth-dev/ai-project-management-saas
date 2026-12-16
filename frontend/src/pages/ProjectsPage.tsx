import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { post, request } from "../api/client";
import { type Project, STATUSES, STATUS_LABELS } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { WRITERS } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/States";
import { useAsync } from "../hooks/useAsync";

export function ProjectsPage() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [archived, setArchived] = useState(false);
  const projects = useAsync(() => request<Project[]>(`/api/v1/projects?include_archived=${archived}`), [archived]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const p = await post<Project>("/api/v1/projects", { name, description });
      navigate(`/projects/${p.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="page">
      <div className="row-between">
        <h1>Projects</h1>
        <label className="check">
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived
        </label>
      </div>
      {can(...WRITERS) && (
        <form className="card filters" onSubmit={(e) => void create(e)} aria-label="New project">
          <label htmlFor="p-name" className="grow">
            Project name
            <input id="p-name" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label htmlFor="p-desc" className="grow">
            Description
            <input id="p-desc" maxLength={10000} value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
          <button className="btn btn-primary align-end" type="submit">
            Create project
          </button>
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
        </form>
      )}
      {projects.error ? (
        <ErrorState message={projects.error} onRetry={projects.reload} />
      ) : !projects.data ? (
        <Loading />
      ) : projects.data.length === 0 ? (
        <Empty title="No projects yet">Create one to start adding tasks.</Empty>
      ) : (
        <div className="grid-2">
          {projects.data.map((p) => (
            <article key={p.id} className="card" aria-labelledby={`proj-${p.id}`}>
              <h2 id={`proj-${p.id}`}>
                <Link to={`/projects/${p.id}`}>{p.name}</Link>
                {p.archived && <span className="badge st-skipped">archived</span>}
              </h2>
              <p className="muted">{p.description || "No description."}</p>
              <p className="small">
                {STATUSES.map((s) => `${STATUS_LABELS[s]}: ${p.task_counts[s] ?? 0}`).join(" · ")}
              </p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
