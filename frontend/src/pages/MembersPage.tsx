import { type FormEvent, useState } from "react";
import { del, patch, post, request } from "../api/client";
import type { Invitation, Member, Role } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ADMINS } from "../api/types";
import { ErrorState, Loading, Notice } from "../components/States";
import { when } from "../format";
import { useAsync } from "../hooks/useAsync";

const ROLES: Role[] = ["owner", "admin", "member", "viewer"];

export function MembersPage() {
  const { user, can } = useAuth();
  const isAdmin = can(...ADMINS);
  const members = useAsync(() => request<Member[]>("/api/v1/organizations/current/members"), []);
  const invites = useAsync(
    () => (isAdmin ? request<Invitation[]>("/api/v1/invitations") : Promise.resolve([] as Invitation[])),
    [isAdmin],
  );
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [created, setCreated] = useState<Invitation | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      members.reload();
      invites.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function invite(e: FormEvent) {
    e.preventDefault();
    await act(async () => {
      setCreated(await post<Invitation>("/api/v1/invitations", { email, role }));
      setEmail("");
    });
  }

  // Only owners can grant or manage the owner role.
  const grantable = ROLES.filter((r) => r !== "owner" || user?.role === "owner");

  return (
    <div className="page">
      <h1>Members</h1>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {members.error ? (
        <ErrorState message={members.error} onRetry={members.reload} />
      ) : !members.data ? (
        <Loading />
      ) : (
        <div className="table-wrap card">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Email</th>
                <th scope="col">Role</th>
                <th scope="col">Joined</th>
                {isAdmin && <th scope="col">Actions</th>}
              </tr>
            </thead>
            <tbody>
              {members.data.map((m) => {
                const locked = m.role === "owner" && user?.role !== "owner";
                return (
                  <tr key={m.user_id}>
                    <td>
                      {m.full_name}
                      {m.user_id === user?.id && <span className="muted"> (you)</span>}
                    </td>
                    <td>{m.email}</td>
                    <td>
                      {isAdmin && !locked ? (
                        <select
                          aria-label={`Role for ${m.full_name}`}
                          value={m.role}
                          onChange={(e) => void act(() => patch(`/api/v1/members/${m.user_id}`, { role: e.target.value }))}
                        >
                          {grantable.map((r) => (
                            <option key={r}>{r}</option>
                          ))}
                        </select>
                      ) : (
                        m.role
                      )}
                    </td>
                    <td>{when(m.joined_at)}</td>
                    {isAdmin && (
                      <td>
                        {!locked && (
                          <button
                            type="button"
                            className="btn btn-ghost"
                            onClick={() =>
                              window.confirm(`Remove ${m.full_name} from this workspace?`) &&
                              void act(() => del(`/api/v1/members/${m.user_id}`))
                            }
                          >
                            Remove
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {isAdmin && (
        <section className="card" aria-labelledby="inv-h">
          <h2 id="inv-h">Invitations</h2>
          <form className="filters" onSubmit={(e) => void invite(e)}>
            <label htmlFor="inv-email" className="grow">
              Email
              <input id="inv-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label htmlFor="inv-role">
              Role
              <select id="inv-role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
                {(["admin", "member", "viewer"] as Role[]).map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </label>
            <button className="btn btn-primary align-end" type="submit">
              Send invitation
            </button>
          </form>
          {created?.invite_url && (
            <Notice kind="success">
              Invitation created for {created.email}. Share this single-use link (shown once; it expires{" "}
              {when(created.expires_at)}):
              <input className="copy-field" readOnly value={created.invite_url} aria-label="Invitation link" onFocus={(e) => e.target.select()} />
            </Notice>
          )}
          {invites.data && invites.data.length > 0 && (
            <div className="table-wrap">
              <table className="table compact">
                <thead>
                  <tr>
                    <th scope="col">Email</th>
                    <th scope="col">Role</th>
                    <th scope="col">Status</th>
                    <th scope="col">Expires</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {invites.data.map((i) => {
                    const status = i.accepted_at
                      ? "accepted"
                      : i.revoked_at
                        ? "revoked"
                        : new Date(i.expires_at) < new Date()
                          ? "expired"
                          : "pending";
                    return (
                      <tr key={i.id}>
                        <td>{i.email}</td>
                        <td>{i.role}</td>
                        <td>{status}</td>
                        <td>{when(i.expires_at)}</td>
                        <td>
                          {status === "pending" && (
                            <button type="button" className="btn btn-ghost" onClick={() => void act(() => del(`/api/v1/invitations/${i.id}`))}>
                              Revoke
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
