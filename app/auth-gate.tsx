"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";

type User = { id: string; username: string; role: "admin" | "analyst" | "reviewer" };
type ManagedUser = { id: string; username: string; email: string; email_verified: boolean; role: string; active: boolean; created_at: string };
type ApiError = Error & { status?: number };
const API_BASE = (import.meta.env.VITE_REDTRACES_API_URL || "http://localhost:8200").replace(/\/$/, "");
const TAB_KEY = "redtraces-authenticated-tab";

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 12_000);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: controller.signal,
      credentials: "include",
      headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
    const body = await response.json().catch(() => ({})) as { detail?: string };
    if (!response.ok) {
      const error = new Error(body.detail || `Request failed (${response.status})`) as ApiError;
      error.status = response.status;
      throw error;
    }
    return body as T;
  } catch (reason) {
    if (controller.signal.aborted) {
      throw new Error(`RedTraces API did not respond within 12 seconds at ${API_BASE}. Start the API service, then try again.`);
    }
    if (reason instanceof TypeError) {
      throw new Error(`Cannot reach the RedTraces API at ${API_BASE}. Check that the API service is running and reachable.`);
    }
    throw reason;
  } finally {
    window.clearTimeout(timeout);
  }
}

export default function AuthGate({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [otpStep, setOtpStep] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [activeTab, setActiveTab] = useState<"workspace" | "users">("workspace");
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"analyst" | "reviewer">("analyst");
  const [createdNotice, setCreatedNotice] = useState("");

  const loadUsers = async () => {
    const result = await api<{ items: ManagedUser[] }>("/api/intelligence/apt/users");
    setUsers(result.items);
  };

  useEffect(() => {
    let active = true;
    if (sessionStorage.getItem(TAB_KEY) !== "1") {
      setChecking(false);
      return () => { active = false; };
    }
    void api<User>("/api/intelligence/apt/auth/me")
      .then((profile) => { if (active) setUser(profile); })
      .catch(() => { sessionStorage.removeItem(TAB_KEY); if (active) setUser(null); })
      .finally(() => { if (active) setChecking(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (user?.role === "admin" && activeTab === "users") {
      void loadUsers().catch((reason) => setError(reason instanceof Error ? reason.message : "Could not load users"));
    }
  }, [user, activeTab]);

  const startSignIn = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ status: string; message: string }>("/api/intelligence/apt/auth/login", {
        method: "POST", body: JSON.stringify({ username, password }),
      });
      setOtpStep(true); setNotice(result.message); setCode("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not start sign-in"); }
    finally { setBusy(false); }
  };

  const verifyCode = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const profile = await api<User>("/api/intelligence/apt/auth/verify", {
        method: "POST", body: JSON.stringify({ username, code: code.trim() }),
      });
      sessionStorage.setItem(TAB_KEY, "1");
      setUser(profile); setPassword(""); setCode(""); setOtpStep(false); setNotice("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Verification failed"); }
    finally { setBusy(false); }
  };

  const signOut = async () => {
    try { await api("/api/intelligence/apt/auth/logout", { method: "POST", body: "{}" }); }
    catch { /* Clear the local gate even when an expired session cannot be revoked. */ }
    sessionStorage.removeItem(TAB_KEY); setUser(null); setActiveTab("workspace"); setOtpStep(false);
  };

  const createUser = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError(""); setCreatedNotice("");
    try {
      const result = await api<{ username: string; email: string }>("/api/intelligence/apt/users", {
        method: "POST", body: JSON.stringify({ username: newUsername.trim(), email: newEmail.trim(), password: newPassword, role: newRole }),
      });
      setCreatedNotice(`Account created for ${result.username}. Give the user their username and temporary password through a separate secure channel.`);
      setNewUsername(""); setNewEmail(""); setNewPassword(""); setNewRole("analyst");
      await loadUsers();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create user"); }
    finally { setBusy(false); }
  };

  if (checking) return <main className="rt-auth-shell"><section className="rt-auth-card" role="status">Checking your RedTraces session…</section></main>;
  if (!user) return <main className="rt-auth-shell"><section className="rt-auth-card">
    <span className="rt-auth-kicker">RedTraces AI · Secure workspace</span>
    <h1>{otpStep ? "Verify your sign-in" : "Sign in to RedTraces"}</h1>
    <p>{otpStep ? "If your credentials are valid, a verification code was sent to the email on file. The email address is intentionally not displayed here." : "Enter the account credentials provided by your administrator. Verification is required before dashboard access."}</p>
    {notice && <div className="rt-auth-notice" role="status">{notice}</div>}
    {error && <div className="rt-auth-error" role="alert">{error}</div>}
    {!otpStep ? <form onSubmit={startSignIn} className="rt-auth-form">
      <label>Username<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required /></label>
      <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
      <button type="submit" disabled={busy}>{busy ? "Checking…" : "Continue"}</button>
    </form> : <form onSubmit={verifyCode} className="rt-auth-form">
      <label>6-digit verification code<input autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))} required /></label>
      <button type="submit" disabled={busy || code.length !== 6}>{busy ? "Verifying…" : "Verify and open dashboard"}</button>
      <button type="button" className="rt-auth-secondary" onClick={() => { setOtpStep(false); setError(""); setNotice(""); }}>Back to credentials</button>
    </form>}
    <small className="rt-auth-footnote">Your session is limited to this browser tab and expires after 30 minutes.</small>
  </section></main>;

  return <div className="rt-authenticated-app">
    <header className="rt-auth-bar"><div><strong>RedTraces <span>AI</span></strong><small>Threat intelligence workspace</small></div>
      <nav aria-label="Account workspace tabs"><button type="button" className={activeTab === "workspace" ? "is-active" : ""} onClick={() => { setActiveTab("workspace"); setError(""); }}>Dashboard</button>{user.role === "admin" && <button type="button" className={activeTab === "users" ? "is-active" : ""} onClick={() => { setActiveTab("users"); setError(""); }}>User management</button>}</nav>
      <div className="rt-auth-account"><span>{user.username} · {user.role}</span><button type="button" onClick={() => void signOut()}>Sign out</button></div>
    </header>
    {user.role === "admin" && activeTab === "users" ? <main className="rt-admin-users">
      <div className="rt-admin-heading"><span className="rt-auth-kicker">Administrator access</span><h1>User management</h1><p>Create analyst and reviewer accounts. The assigned email is used only for one-time verification; users are not shown the address during sign-in.</p></div>
      {error && <div className="rt-auth-error" role="alert">{error}</div>}{createdNotice && <div className="rt-auth-notice" role="status">{createdNotice}</div>}
      <section className="rt-admin-panel"><h2>Create account</h2><form className="rt-admin-form" onSubmit={createUser}>
        <label>Username<input autoComplete="off" minLength={3} maxLength={128} value={newUsername} onChange={(event) => setNewUsername(event.target.value)} required /></label>
        <label>Email for verification<input type="email" autoComplete="off" value={newEmail} onChange={(event) => setNewEmail(event.target.value)} required /></label>
        <label>Temporary password<input type="password" autoComplete="new-password" minLength={14} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /><small>At least 14 characters; share it separately with the user.</small></label>
        <label>Workspace role<select value={newRole} onChange={(event) => setNewRole(event.target.value as "analyst" | "reviewer")}><option value="analyst">Analyst</option><option value="reviewer">Reviewer</option></select></label>
        <button type="submit" disabled={busy}>{busy ? "Creating…" : "Create user"}</button>
      </form></section>
      <section className="rt-admin-panel"><h2>Accounts</h2>{users.length ? <div className="rt-admin-list">{users.map((item) => <article key={item.id}><span><b>{item.username}</b><small>{item.email} · {item.role} · {item.email_verified ? "email verified" : "verification pending"}</small></span><span className={item.active ? "rt-admin-active" : "rt-admin-inactive"}>{item.active ? "Active" : "Disabled"}</span></article>)}</div> : <p>Loading account list…</p>}</section>
    </main> : <div className="rt-auth-workspace">{children}</div>}
  </div>;
}
