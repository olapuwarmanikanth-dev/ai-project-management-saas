import { Link, useSearchParams } from "react-router-dom";
import { qs, request } from "../api/client";
import type { Project, TaskPage } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/States";
import { TaskTable } from "../components/Tasks";
import { useAsync } from "../hooks/useAsync";

/** Searches every project the signed-in member can see (the API scopes results to the organisation). */
export function SearchPage() {
  const [params] = useSearchParams();
  const q = (params.get("q") ?? "").trim();
  const tasks = useAsync(
    () => (q ? request<TaskPage>(`/api/v1/tasks${qs({ q, top_level: "false", sort: "updated", order: "desc", limit: 100 })}`) : Promise.resolve(null)),
    [q],
  );
  const projects = useAsync(() => request<Project[]>("/api/v1/projects?include_archived=true"), []);
  const names = Object.fromEntries((projects.data ?? []).map((p) => [p.id, p.name]));
  const matchingProjects = (projects.data ?? []).filter((p) => q && p.name.toLowerCase().includes(q.toLowerCase()));

  return (
    <div className="page">
      <h1>Search results{q && ` for “${q}”`}</h1>
      {!q ? (
        <Empty title="Type in the search box to find tasks and projects." />
      ) : tasks.error ? (
        <ErrorState message={tasks.error} onRetry={tasks.reload} />
      ) : !tasks.data ? (
        <Loading />
      ) : (
        <>
          {matchingProjects.length > 0 && (
            <section className="card" aria-labelledby="sr-projects">
              <h2 id="sr-projects">Projects</h2>
              <ul className="plain">
                {matchingProjects.map((p) => (
                  <li key={p.id}>
                    <Link to={`/projects/${p.id}`}>{p.name}</Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <h2>
            Tasks <span className="muted">({tasks.data.total})</span>
          </h2>
          {tasks.data.items.length === 0 ? (
            <Empty title="No tasks match" />
          ) : (
            <TaskTable tasks={tasks.data.items} projectNames={names} />
          )}
        </>
      )}
    </div>
  );
}
