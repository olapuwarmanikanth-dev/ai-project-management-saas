import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { post } from "../api/client";
import { Notice } from "../components/States";

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (token) {
        await post("/api/v1/auth/password-reset/confirm", { token, new_password: password });
        setDone("Your password was changed. Every existing session was signed out.");
      } else {
        await post("/api/v1/auth/password-reset/request", { email });
        // Same message whether or not the account exists (no account enumeration).
        setDone("If an account exists for that address, a reset link has been sent.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <form className="card login-card form-grid" onSubmit={(e) => void submit(e)}>
        <h1>{token ? "Choose a new password" : "Reset your password"}</h1>
        {done ? (
          <Notice kind="success">{done}</Notice>
        ) : token ? (
          <>
            <label htmlFor="new-password">New password</label>
            <input
              id="new-password"
              type="password"
              autoComplete="new-password"
              required
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </>
        ) : (
          <>
            <label htmlFor="reset-email">Email</label>
            <input id="reset-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </>
        )}
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        {!done && (
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {token ? "Set password" : "Send reset link"}
          </button>
        )}
        <p className="small">
          <Link to="/login">Back to sign in</Link>
        </p>
      </form>
    </div>
  );
}
