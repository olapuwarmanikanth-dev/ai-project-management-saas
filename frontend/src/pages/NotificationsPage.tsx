import { Link } from "react-router-dom";
import { post, request } from "../api/client";
import type { Notification } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/States";
import { label, when } from "../format";
import { useAsync } from "../hooks/useAsync";

export function NotificationsPage() {
  const list = useAsync(() => request<{ items: Notification[]; unread: number }>("/api/v1/notifications"), []);
  const read = (id: number) => void post(`/api/v1/notifications/${id}/read`).then(list.reload);

  return (
    <div className="page">
      <div className="row-between">
        <h1>Notifications</h1>
        <button
          type="button"
          className="btn"
          disabled={!list.data?.unread}
          onClick={() => void post("/api/v1/notifications/read-all").then(list.reload)}
        >
          Mark all as read
        </button>
      </div>
      <p className="small muted">
        Choose which events notify you in <Link to="/settings">Settings</Link>. Email delivery is held in an outbox unless
        SMTP is configured.
      </p>
      {list.error ? (
        <ErrorState message={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <Loading />
      ) : list.data.items.length === 0 ? (
        <Empty title="No notifications" />
      ) : (
        <ul className="notifications">
          {list.data.items.map((n) => (
            <li key={n.id} className={n.read ? "read" : "unread"}>
              <span className="badge">{label(n.kind)}</span> {n.message}
              {!n.read && <span className="sr-only"> (unread)</span>}
              <div className="small muted">
                {when(n.created_at)}
                {n.task_id && (
                  <>
                    {" "}
                    · <Link to={`/tasks/${n.task_id}`}>Open task</Link>
                  </>
                )}
                {!n.read && (
                  <button type="button" className="btn btn-ghost small" onClick={() => read(n.id)}>
                    Mark as read
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
