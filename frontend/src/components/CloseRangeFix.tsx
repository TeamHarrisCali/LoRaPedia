import { useState } from "react";
import { Link } from "react-router-dom";
import { api, errorText } from "../lib/api";
import { useToast } from "../lib/toast";
import { usePoll } from "../lib/usePoll";
import { Button } from "./ui";

interface CloseRange { failures: number; tx_power: number | null; rx_boosted_gain: boolean | null; suggested_tx_power: number; connected: boolean; writable: boolean }

/**
 * Shown only when replies to a nearby device keep getting lost: a radio transmitting at full power a few feet from another one overloads that radio's receiver,
 * so it hears nothing (while the other radio's weaker signal still reaches us). One click lowers the transmit power, through the same confirmed,
 * copied-first radio settings change as everything else on the Radio settings page.
 */
export function CloseRangeFix() {
  const toast = useToast();
  const d = usePoll(() => api.get<CloseRange>("/api/radio/close-range"), 30000);
  const [busy, setBusy] = useState(false);
  const c = d.data;
  if (!c || !c.connected || c.failures === 0 || (c.tx_power !== null && c.tx_power <= c.suggested_tx_power)) return null;

  async function lower() {
    if (!c) return;
    setBusy(true);
    try {
      await api.put("/api/radio/config", { changes: { lora: { tx_power: c.suggested_tx_power } } });
      toast.success(`Transmit power set to ${c.suggested_tx_power} dBm. The radio restarts for a few seconds.`);
      await d.reload();
    } catch (e) { toast.error(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <div role="status" className="mb-5 rounded-md border border-amber/60 bg-amber/10 p-4">
      <p className="font-semibold">Replies to nearby devices are being lost</p>
      <p className="mt-1 text-sm">
        {c.failures} {c.failures === 1 ? "reply" : "replies"} in the last day got no acknowledgement from a device that was heard at a very strong signal. This radio transmits at{" "}
        {c.tx_power === null ? "a high power" : `${c.tx_power} dBm`}, and a few feet away that overloads the other radio's receiver, so it never hears the reply even though its own messages reach us.
        Lowering the transmit power to {c.suggested_tx_power} dBm fixes it while radios are this close. Raise it again before using the node at a distance
        (Radio settings → LoRa → Transmit power; a copy of the old settings is kept).
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button variant="primary" busy={busy} disabled={!c.writable} onClick={() => void lower()}>Lower transmit power to {c.suggested_tx_power} dBm</Button>
        {!c.writable && <span className="text-sm">Editing the radio is off: turn it on in <Link className="underline" to="/settings">Settings</Link> (Mesh and radio) first.</span>}
        <span className="text-sm text-muted">Or move the radios 2–3 metres apart.</span>
      </div>
    </div>
  );
}
