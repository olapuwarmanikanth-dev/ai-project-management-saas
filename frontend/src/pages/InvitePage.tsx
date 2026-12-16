import { useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { post } from "../api/client";
import type { Token } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Loading, Notice } from "../components/States";

export function InvitePage() {
  const { user, loading, applyToken } = useAuth();
  const [params] = useSearchParams();
  const loc = useLocation();
  const navigate = useNavigate();
  const token = params.get("token") ?? "";
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const here = encodeURIComponent(loc.pathname + loc.search);

  if (loading) return <Loading />;

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      await applyToken(await post<Token>("/api/v1/invitations/accept", { token }));
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="card login-card form-grid">
        <h1>Join a workspace</h1>
        {!token ? (
          <Notice kind="warn">This invitation link is incomplete.</Notice>
        ) : !user ? (
          <>
            <p>Sign in, or create an account with the email address the invitation was sent to.</p>
            <Link className="btn btn-primary" to={`/login?next=${here}`}>
              Sign in
            </Link>
            <Link className="btn" to={`/register?next=${here}`}>
              Create an account
            </Link>
          </>
        ) : (
          <>
            <p>
              Signed in as <strong>{user.email}</strong>. The invitation must have been sent to this address.
            </p>
            {error && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
            <button type="button" className="btn btn-primary" onClick={() => void accept()} disabled={busy}>
              Accept invitation
            </button>
          </>
        )}
      </div>
    </div>
  );
}
