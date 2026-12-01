import { useState } from "react";
import { api, errorText, UNAUTHORIZED } from "../lib/api";
import type { Settings } from "../lib/types";
import { useToast } from "../lib/toast";
import { usePoll } from "../lib/usePoll";
import { Button, Card, Field, SectionTitle } from "./ui";
import type { AuthStatus } from "./AuthGate";

/** The optional web password, and the names this page may be opened by. */
export function SecurityCard({ draft, set }: { draft: Settings; set: (patch: Partial<Settings>) => void }) {
  const toast = useToast();
  const status = usePoll(() => api.get<AuthStatus>("/api/auth/status"), 60000);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const required = status.data?.required ?? false;
  const mismatch = again !== "" && again !== next;
  const tooShort = next !== "" && next.length < 8;

  async function change(newPassword: string) {
    setBusy(true);
    try {
      await api.put("/api/auth/password", { current, new: newPassword });
      setCurrent(""); setNext(""); setAgain("");
      toast.success(newPassword ? "Password saved. Other devices are logged out." : "Password removed. Anyone who can open this page can use it.");
      await status.reload();
    } catch (e) { toast.error(errorText(e)); }
    finally { setBusy(false); }
  }
  async function logout() {
    try { await api.post("/api/auth/logout"); window.dispatchEvent(new Event(UNAUTHORIZED)); } catch (e) { toast.error(errorText(e)); }
  }

  return (
    <Card className="mb-5">
      <SectionTitle hint="Off by default: LoRaPedia listens on this computer only. Set a password if other people or devices can reach the page.">Web password</SectionTitle>
      {!required && status.data?.exposed && (
        <p className="mb-3 text-sm text-amber-text" role="status">This page was opened from another device or name and has no password: anyone on the network can use it. Set one below, or keep it on localhost.</p>
      )}
      <div className="grid gap-x-6 sm:grid-cols-3">
        {required && <Field label="Current password" htmlFor="pw-cur"><input id="pw-cur" type="password" autoComplete="current-password" className="field" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>}
        <Field label={required ? "New password" : "Password"} htmlFor="pw-new" help="At least 8 characters.">
          <input id="pw-new" type="password" autoComplete="new-password" className="field" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <Field label="Again" htmlFor="pw-again" help={mismatch ? "The two do not match." : undefined}>
          <input id="pw-again" type="password" autoComplete="new-password" className="field" value={again} onChange={(e) => setAgain(e.target.value)} />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" busy={busy} disabled={next === "" || tooShort || mismatch || (required && current === "")} onClick={() => void change(next)}>{required ? "Change password" : "Set password"}</Button>
        {required && <Button disabled={busy || current === ""} onClick={() => void change("")}>Remove password</Button>}
        {required && <Button onClick={() => void logout()}>Log out</Button>}
      </div>
      <p className="mt-3 text-sm text-muted">The password is stored only as a salted hash. It is not encrypted on the way: over plain http on a shared network it can be read, so use https (a reverse proxy) or a VPN for anything beyond your own home network.</p>

      <div className="mt-5 max-w-xl">
        <Field label="Other names this page may be opened by" htmlFor="allowed-hosts"
          help="Comma-separated, e.g. node.example.org. Addresses, localhost, single-word names and .local/.lan names always work; any other name is refused, which blocks DNS-rebinding attacks.">
          <input id="allowed-hosts" className="field" value={draft.allowed_hosts.join(", ")} placeholder="none"
            onChange={(e) => set({ allowed_hosts: e.target.value.split(",").map((h) => h.trim().toLowerCase()).filter(Boolean) })} />
        </Field>
      </div>
    </Card>
  );
}
