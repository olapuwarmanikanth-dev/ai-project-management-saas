import { type FormEvent, useState } from "react";
import { patch, post, put, request } from "../api/client";
import type { Token } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ADMINS, WRITERS } from "../api/types";
import { LabelManager } from "../components/LabelManager";
import { Loading, Notice } from "../components/States";
import { useAsync } from "../hooks/useAsync";

const PREF_LABELS: Record<string, string> = {
  assigned: "A task is assigned to me",
  comment: "Someone comments on my task",
  due_soon: "My task is due within a day",
};

export function SettingsPage() {
  const { user, can, applyToken } = useAuth();
  const prefs = useAsync(() => request<Record<string, boolean>>("/api/v1/notifications/preferences"), []);
  const [orgName, setOrgName] = useState(user?.organization_name ?? "");
  const [newOrg, setNewOrg] = useState("");
  const [msg, setMsg] = useState<{ kind: "success" | "warn"; text: string } | null>(null);

  async function act(fn: () => Promise<unknown>, ok: string) {
    setMsg(null);
    try {
      await fn();
      setMsg({ kind: "success", text: ok });
    } catch (err) {
      setMsg({ kind: "warn", text: err instanceof Error ? err.message : String(err) });
    }
  }

  return (
    <div className="page">
      <h1>Settings</h1>
      {msg && <Notice kind={msg.kind}>{msg.text}</Notice>}
      <section className="card" aria-labelledby="prefs-h">
        <h2 id="prefs-h">Notifications</h2>
        {!prefs.data ? (
          <Loading />
        ) : (
          <fieldset className="label-set">
            <legend>Notify me when</legend>
            {Object.entries(prefs.data).map(([k, v]) => (
              <label key={k} className="check">
                <input
                  type="checkbox"
                  checked={v}
                  onChange={(e) =>
                    void act(async () => {
                      await put("/api/v1/notifications/preferences", { [k]: e.target.checked });
                      prefs.reload();
                    }, "Preferences saved.")
                  }
                />{" "}
                {PREF_LABELS[k] ?? k}
              </label>
            ))}
          </fieldset>
        )}
      </section>

      <LabelManager canWrite={can(...WRITERS)} />

      {can(...ADMINS) && (
        <section className="card" aria-labelledby="org-h">
          <h2 id="org-h">Workspace</h2>
          <form
            className="filters"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void act(() => patch("/api/v1/organizations/current", { name: orgName }), "Workspace renamed. It shows after your next sign-in.");
            }}
          >
            <label htmlFor="org-name" className="grow">
              Workspace name
              <input id="org-name" required maxLength={120} value={orgName} onChange={(e) => setOrgName(e.target.value)} />
            </label>
            <button className="btn align-end" type="submit">
              Rename
            </button>
          </form>
        </section>
      )}

      <section className="card" aria-labelledby="new-org-h">
        <h2 id="new-org-h">Create another workspace</h2>
        <p className="small muted">You become its owner. Switch between workspaces from the top bar.</p>
        <form
          className="filters"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void act(async () => {
              await applyToken(await post<Token>("/api/v1/organizations", { name: newOrg }));
              setNewOrg("");
            }, "Workspace created and selected.");
          }}
        >
          <label htmlFor="new-org" className="grow">
            Name
            <input id="new-org" required maxLength={120} value={newOrg} onChange={(e) => setNewOrg(e.target.value)} />
          </label>
          <button className="btn align-end" type="submit">
            Create workspace
          </button>
        </form>
      </section>
    </div>
  );
}
