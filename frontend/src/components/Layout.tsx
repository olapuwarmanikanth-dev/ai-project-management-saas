import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { request } from "../api/client";
import type { Notification, Role } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ADMINS } from "../api/types";
import { useAsync } from "../hooks/useAsync";

const LINKS: { to: string; label: string; roles?: Role[] }[] = [
  { to: "/", label: "Dashboard" },
  { to: "/projects", label: "Projects" },
  { to: "/my-tasks", label: "My tasks" },
  { to: "/notifications", label: "Notifications" },
  { to: "/members", label: "Members" },
  { to: "/settings", label: "Settings" },
  { to: "/audit", label: "Audit & jobs", roles: ADMINS },
];

export function Layout() {
  const { user, logout, can, switchOrganization } = useAuth();
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  // Re-checked on every navigation; cheap (one indexed count).
  const unread = useAsync(
    () => request<{ items: Notification[]; unread: number }>("/api/v1/notifications?unread_only=true"),
    [pathname, user?.organization_id],
  );
  const count = unread.data?.unread ?? 0;
  return (
    <div className="app">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className="topbar">
        <button
          type="button"
          className="btn menu-btn"
          aria-expanded={open}
          aria-controls="sidenav"
          onClick={() => setOpen((o) => !o)}
        >
          Menu
        </button>
        <span className="brand">TaskFlow</span>
        <span className="topbar-user">
          {user && user.memberships.length > 1 ? (
            <select
              value={user.organization_id}
              onChange={(e) => void switchOrganization(Number(e.target.value))}
              aria-label="Organization"
            >
              {user.memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name} ({m.role})
                </option>
              ))}
            </select>
          ) : (
            <span className="muted">{user?.organization_name}</span>
          )}
          <span className="muted">
            {user?.email} · <strong>{user?.role}</strong>
          </span>
          <button type="button" className="btn btn-ghost" onClick={() => void logout()}>
            Sign out
          </button>
        </span>
      </header>
      <nav id="sidenav" className={`sidenav ${open ? "open" : ""}`} aria-label="Main">
        {LINKS.filter((l) => !l.roles || can(...l.roles)).map((l) => (
          <NavLink key={l.to} to={l.to} end={l.to === "/"} onClick={() => setOpen(false)}>
            {l.label}
            {l.to === "/notifications" && count > 0 && (
              <span className="badge count" aria-label={`${count} unread`}>
                {count}
              </span>
            )}
          </NavLink>
        ))}
        <p className="nav-note">Portfolio demo · fictional sample data · AI drafts are never saved without review</p>
      </nav>
      <main id="main" className="content" tabIndex={-1}>
        <Outlet key={user?.organization_id} />
      </main>
    </div>
  );
}
