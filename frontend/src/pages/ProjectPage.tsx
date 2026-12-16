import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, del, download, patch, qs, request } from "../api/client";
import { PRIORITIES, type Project, STATUSES, STATUS_LABELS, type TaskPage } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ADMINS, WRITERS } from "../api/types";
import { AIBreakdown, AISummary, ImportPanel } from "../components/ProjectTools";
import { Board, Calendar } from "../components/ProjectViews";
import { Empty, ErrorState, Loading, Notice } from "../components/States";
import { NewTaskForm, TaskTable } from "../components/Tasks";
import { useLabels, useMembers } from "../hooks/useOrgData";
import { useAsync } from "../hooks/useAsync";

type View = "list" | "board" | "calendar";
type Tool = "none" | "ai" | "summary" | "import";
const PAGE = 50;

export function ProjectPage() {
  const id = Number(useParams().id);
  const { can } = useAuth();
  const navigate = useNavigate();
  const project = useAsync(() => request<Project>(`/api/v1/projects/${id}`), [id]);
  const members = useMembers();
  const labels = useLabels();
  const [view, setView] = useState<View>("list");
  const [tool, setTool] = useState<Tool>("none");
  const [version, setVersion] = useState(0);
  const [f, setF] = useState({ q: "", status: "", priority: "", assignee_id: "", label_id: "", overdue: false, sort: "position" });
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const bump = () => setVersion((v) => v + 1);

  const filterQs = qs({
    project_id: id,
    q: f.q,
    status: f.status,
    priority: f.priority,
    assignee_id: f.assignee_id === "none" ? null : f.assignee_id,
    unassigned: f.assignee_id === "none" ? "true" : null,
    label_id: f.label_id,
    overdue: f.overdue ? "true" : null,
    sort: f.sort,
    order: f.sort === "priority" || f.sort === "updated" ? "desc" : "asc",
    limit: PAGE,
    offset,
  });
  const tasks = useAsync(() => request<TaskPage>(`/api/v1/tasks${filterQs}`), [filterQs, version]);
  const setFilter = (k: keyof typeof f) => (e: { target: { value: string; checked?: boolean; type?: string } }) => {
    setOffset(0);
    setF({ ...f, [k]: e.target.type === "checkbox" ? Boolean(e.target.checked) : e.target.value });
  };

  if (project.error)
    return <ErrorState message={/not found/i.test(project.error) ? "Project not found." : project.error} onRetry={project.reload} />;
  if (!project.data) return <Loading />;
  const p = project.data;
  const canWrite = can(...WRITERS) && !p.archived;

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="page">
      <div className="row-between">
        <div>
          <h1>
            {p.name}
            {p.archived && <span className="badge st-skipped">archived</span>}
          </h1>
          <p className="muted">{p.description}</p>
        </div>
        <div className="actions">
          <button
            type="button"
            className="btn"
            onClick={() => void run(() => download(`/api/v1/projects/${id}/export.csv`, `project-${id}-tasks.csv`))}
          >
            Export CSV
          </button>
          {canWrite && (
            <>
              <button type="button" className="btn" aria-pressed={tool === "import"} onClick={() => setTool(tool === "import" ? "none" : "import")}>
                Import CSV
              </button>
              <button type="button" className="btn" aria-pressed={tool === "ai"} onClick={() => setTool(tool === "ai" ? "none" : "ai")}>
                AI task breakdown
              </button>
            </>
          )}
          <button type="button" className="btn" aria-pressed={tool === "summary"} onClick={() => setTool(tool === "summary" ? "none" : "summary")}>
            AI project summary
          </button>
          {can(...WRITERS) && (
            <button
              type="button"
              className="btn"
              onClick={() => void run(async () => (await patch(`/api/v1/projects/${id}`, { archived: !p.archived }), project.reload()))}
            >
              {p.archived ? "Unarchive" : "Archive"}
            </button>
          )}
          {can(...ADMINS) && (
            <button
              type="button"
              className="btn danger"
              onClick={() =>
                window.confirm(`Delete "${p.name}" and all of its tasks? This cannot be undone.`) &&
                void run(async () => (await del(`/api/v1/projects/${id}`), navigate("/projects")))
              }
            >
              Delete project
            </button>
          )}
        </div>
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {p.archived && <Notice kind="warn">This project is archived and read-only. Unarchive it to make changes.</Notice>}
      {tool === "ai" && <AIBreakdown projectId={id} onSaved={() => (bump(), setTool("none"))} />}
      {tool === "summary" && <AISummary projectId={id} />}
      {tool === "import" && <ImportPanel projectId={id} onImported={bump} />}
      {canWrite && <NewTaskForm projectId={id} members={members.data ?? []} onCreated={bump} />}

      <div className="tabs" role="group" aria-label="View">
        {(["list", "board", "calendar"] as View[]).map((v) => (
          <button key={v} type="button" className="btn" aria-pressed={view === v} onClick={() => setView(v)}>
            {v[0].toUpperCase() + v.slice(1)}
          </button>
        ))}
      </div>

      {view === "board" && <Board projectId={id} canWrite={canWrite} version={version} />}
      {view === "calendar" && <Calendar projectId={id} version={version} />}
      {view === "list" && (
        <>
          <div className="filters" role="search">
            <label htmlFor="f-q">
              Search
              <input id="f-q" type="search" value={f.q} onChange={setFilter("q")} />
            </label>
            <label htmlFor="f-status">
              Status
              <select id="f-status" value={f.status} onChange={setFilter("status")}>
                <option value="">Any</option>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {STATUS_LABELS[s]}
                  </option>
                ))}
              </select>
            </label>
            <label htmlFor="f-priority">
              Priority
              <select id="f-priority" value={f.priority} onChange={setFilter("priority")}>
                <option value="">Any</option>
                {PRIORITIES.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <label htmlFor="f-assignee">
              Assignee
              <select id="f-assignee" value={f.assignee_id} onChange={setFilter("assignee_id")}>
                <option value="">Anyone</option>
                <option value="none">Unassigned</option>
                {(members.data ?? []).map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.full_name}
                  </option>
                ))}
              </select>
            </label>
            <label htmlFor="f-label">
              Label
              <select id="f-label" value={f.label_id} onChange={setFilter("label_id")}>
                <option value="">Any</option>
                {(labels.data ?? []).map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </select>
            </label>
            <label htmlFor="f-sort">
              Sort by
              <select id="f-sort" value={f.sort} onChange={setFilter("sort")}>
                <option value="position">Manual order</option>
                <option value="due">Due date</option>
                <option value="priority">Priority</option>
                <option value="updated">Recently updated</option>
                <option value="title">Title</option>
              </select>
            </label>
            <label className="check align-end">
              <input type="checkbox" checked={f.overdue} onChange={setFilter("overdue")} /> Overdue only
            </label>
          </div>
          {tasks.error ? (
            <ErrorState message={tasks.error} onRetry={tasks.reload} />
          ) : !tasks.data ? (
            <Loading />
          ) : tasks.data.items.length === 0 ? (
            <Empty title="No tasks match">Change the filters or add a task.</Empty>
          ) : (
            <>
              <TaskTable tasks={tasks.data.items} />
              <div className="pager">
                <button type="button" className="btn" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
                  Previous
                </button>
                <span className="muted">
                  {offset + 1}–{offset + tasks.data.items.length} of {tasks.data.total}
                </span>
                <button
                  type="button"
                  className="btn"
                  disabled={offset + PAGE >= tasks.data.total}
                  onClick={() => setOffset(offset + PAGE)}
                >
                  Next
                </button>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
