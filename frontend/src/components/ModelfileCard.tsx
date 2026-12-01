import { useState } from "react";
import { api, errorText } from "../lib/api";
import { useSettings } from "../lib/settings";
import { useToast } from "../lib/toast";
import type { Settings } from "../lib/types";
import { Button, Card, SectionTitle } from "./ui";

/** A real Ollama model built from `FROM <the model chosen above>` and the prompt written here. Only the prompt is edited; the model is filled in. */
export function ModelfileCard({ draft }: { draft: Settings }) {
  const toast = useToast();
  const { settings, reload } = useSettings();
  const [text, setText] = useState(() => settings?.modelfile_prompt || settings?.system_prompt || "");
  const [busy, setBusy] = useState(false);
  const built = settings?.modelfile_model ?? "";
  const active = built !== "" && settings?.modelfile_base === settings?.llm_model && settings?.llm_backend === "openai";
  const stale = built !== "" && !active;

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    try { await action(); await reload(); toast.success(done); }
    catch (e) { toast.error(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <Card className="mb-5">
      <SectionTitle hint="Builds a real Ollama model from the model chosen on the Models tab plus this prompt. LoRaPedia then answers with it, and you can also run it yourself.">Modelfile</SectionTitle>
      <div className="mb-3 rounded-md border border-line bg-raised p-3 font-mono text-sm">
        <div className="text-muted">FROM <span className="text-fg">{draft.llm_model}</span> <span className="font-sans text-xs">(filled in from the model you chose)</span></div>
        <label className="mt-2 block text-muted" htmlFor="mf-prompt">SYSTEM</label>
        <textarea id="mf-prompt" className="field mt-1 min-h-28 font-mono text-sm" value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" busy={busy} disabled={text.trim() === "" || draft.llm_backend !== "openai"} onClick={() => void run(() => api.post("/api/model/modelfile", { prompt: text }), "Model built. LoRaPedia now answers with it.")}>
          {built ? "Rebuild and use" : "Build and use"}
        </Button>
        {built && <Button disabled={busy} onClick={() => void run(() => api.del("/api/model/modelfile"), "Back to the plain model and the system prompt above.")}>Stop using it</Button>}
      </div>
      {active && <p className="mt-3 text-sm" role="status">In use: <span className="font-mono">{built}</span>. Library answers now take their prompt from it, not from the System prompt box. In a terminal: <span className="font-mono">ollama run {built}</span></p>}
      {stale && <p className="mt-3 text-sm text-amber-text" role="status">The built model <span className="font-mono">{built}</span> was made from <span className="font-mono">{settings?.modelfile_base}</span>, which is no longer the chosen model, so it is not used. Rebuild to use the new model.</p>}
      {!built && <p className="mt-3 text-sm text-muted">Not built: answers use the System prompt box above. A short security note is always added to the prompt, whichever way it is set.</p>}
    </Card>
  );
}
