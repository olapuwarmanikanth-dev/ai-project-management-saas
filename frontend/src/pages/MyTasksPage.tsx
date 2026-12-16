import { useSearchParams } from "react-router-dom";
import { qs, request } from "../api/client";
import type { Project, TaskPage } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorState, Loading } from "../components/States";
import { TaskTable } from "../components/Tasks";
import { useAsync } from "../hooks/useAsync";

export function MyTasksPage() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const overdue = params.get("overdue") === "1";
  const open = params.get("all") !== "1";
  const tasks = useAsync(
    () =>
      request<TaskPage>(
        `/api/v1/tasks${qs({
          assignee_id: user?.id,
          overdue: overdue ? "true" : null,
          top_level: "false",
          sort: "due",
          limit: 200,
        })}${open ? "&status=todo&status=in_progress&status=in_review" : ""}`,
      ),
    [user?.id, overdue, open],
  );
  const projects = useAsync(() => request<Project[]>("/api/v1/projects?include_archived=true"), []);
  const names = Object.fromEntries((projects.data ?? []).map((p) => [p.id, p.name]));
  const toggle = (k: string, on: boolean) => {
    const p = new URLSearchParams(params);
    if (on) p.set(k, "1");
    else p.delete(k);
    setParams(p);
  };

  return (
    <div className="page">
      <h1>My tasks</h1>
      <div className="filters">
        <label className="check">
          <input type="checkbox" checked={overdue} onChange={(e) => toggle("overdue", e.target.checked)} /> Overdue only
        </label>
        <label className="check">
          <input type="checkbox" checked={!open} onChange={(e) => toggle("all", e.target.checked)} /> Include completed
        </label>
      </div>
      {tasks.error ? (
        <ErrorState message={tasks.error} onRetry={tasks.reload} />
      ) : !tasks.data ? (
        <Loading />
      ) : tasks.data.items.length === 0 ? (
        <Empty title="Nothing here">No tasks assigned to you match.</Empty>
      ) : (
        <TaskTable tasks={tasks.data.items} projectNames={names} />
      )}
    </div>
  );
}
