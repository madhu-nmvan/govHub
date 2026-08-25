import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ElevanceFullLogo } from "@/shared/theme/ElevanceBrand";
import { signIn, takeSessionNotice } from "@/features/review/api";
import { signInUnified } from "@/shared/api/session";
import { HeroHeadlineRotator } from "@/features/home/HeroHeadlineRotator";

/** One-to-one port of the shared authentication page from the main demo. */
export function Login() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  // Why they were sent here, if they were sent. Read once on mount so it
  // survives the redirect but does not reappear on a later visit — landing on
  // a clean login screen and being told your session expired is its own small
  // confusion.
  const [notice, setNotice] = useState(() => takeSessionNotice());
  const [error, setError] = useState("");

  async function login(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const user = await signInUnified(username.trim().toLowerCase(), password);
      signIn(user.workspaceId);
      navigate("/home", { replace: true });
    } catch (value) {
      setError(value instanceof Error ? value.message : "Sign in failed.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="auth-shell">
      <section className="auth-story">
        <div className="auth-brand"><ElevanceFullLogo /></div>
        <div className="auth-message">
          <span>Agentic governance</span>
          <HeroHeadlineRotator description="GovHub asks only what matters, sends each answer to the right experts, and keeps the request moving toward a decision." />
        </div>
        <img className="auth-masthead" src="/brand/elevance-homepage-masthead.png" alt="" aria-hidden="true" />
      </section>
      <section className="auth-panel">
        <form className="auth-card" onSubmit={login}>
          <h2>Sign in</h2>
          <label>
            <span>Username</span>
            <input aria-label="Username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} />
          </label>
          <label>
            <span>Password</span>
            <input aria-label="Password" autoComplete="current-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
          </label>
          {notice && !error && <div className="auth-notice">{notice}</div>}
          {error && <div className="auth-error">{error}</div>}
          <button className="auth-submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </section>
    </main>;
}
