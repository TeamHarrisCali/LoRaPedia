import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { api, errorText, UNAUTHORIZED } from "../lib/api";
import { useToast } from "../lib/toast";
import { Button, Field } from "./ui";

export interface AuthStatus { required: boolean; authenticated: boolean; exposed: boolean }

/** Shows the page only when there is no password or the visitor is logged in; otherwise a login form. Nothing else is fetched before that. */
export function AuthGate({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [status, setStatus] = useState<AuthStatus | null>(null);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const check = useCallback(async () => {
    try { setStatus(await api.get<AuthStatus>("/api/auth/status")); setFailed(false); } catch { setFailed(true); }
  }, []);
  useEffect(() => {
    void check();
    window.addEventListener(UNAUTHORIZED, check);
    return () => window.removeEventListener(UNAUTHORIZED, check);
  }, [check]);

  async function login(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try { await api.post("/api/auth/login", { password }); setPassword(""); await check(); }
    catch (err) { toast.error(errorText(err)); }
    finally { setBusy(false); }
  }

  if (failed && !status) return <p className="p-6 text-muted" role="status">Cannot reach the LoRaPedia server. <button className="underline" onClick={() => void check()}>Try again</button></p>;
  if (!status) return <p className="p-6 text-muted" role="status">Loading…</p>;
  if (status.required && !status.authenticated) {
    return (
      <main className="mx-auto mt-24 max-w-sm px-4">
        <h1 className="mb-1 text-xl font-semibold">LoRaPedia</h1>
        <p className="mb-4 text-sm text-muted">This node asks for a password.</p>
        <form onSubmit={(e) => void login(e)}>
          <Field label="Password" htmlFor="auth-pw">
            <input id="auth-pw" type="password" autoComplete="current-password" autoFocus className="field" value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary" disabled={busy || password === ""}>{busy ? "Checking…" : "Log in"}</Button>
        </form>
      </main>
    );
  }
  return <>{children}</>;
}
