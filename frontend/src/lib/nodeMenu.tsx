import { MouseEvent as ReactMouseEvent, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import type { MenuItem } from "../components/ContextMenu";
import { useContextMenu } from "../components/ContextMenu";
import { useSettings } from "./settings";
import { useToast } from "./toast";

const NODE_ID = /^![0-9a-f]{8}$/;

/** Copy text for the person, saying so (or saying it could not). */
export function useCopy() {
  const toast = useToast();
  return useCallback(async (text: string, what: string) => {
    try { await navigator.clipboard.writeText(text); toast.success(`Copied ${what}.`); }
    catch { toast.error("The browser would not let this page copy. Select the text and copy it yourself."); }
  }, [toast]);
}

/**
 * The right-click menu of a node, for any place a node appears: `const nodeMenu = useNodeMenu(); <tr onContextMenu={(e) => nodeMenu(e, { id, name })}>`.
 * `extra` adds items that only make sense on that page; `onBlock` replaces the default (an immediate change of the block list) when the page has its own Save button.
 */
export function useNodeMenu() {
  const { show } = useContextMenu();
  const nav = useNavigate();
  const toast = useToast();
  const copy = useCopy();
  const { settings, save } = useSettings();

  return useCallback((e: ReactMouseEvent | MouseEvent, node: { id: string; name?: string | null }, opts: { extra?: MenuItem[]; onBlock?: (block: boolean) => void } = {}) => {
    const id = node.id;
    const name = node.name && node.name !== id ? node.name : null;
    const label = name ?? id;
    const real = NODE_ID.test(id);
    const to = (path: string) => () => nav(`${path}${encodeURIComponent(id)}`);
    const blocked = !!settings?.blocklist.includes(id);
    const toggleBlock = () => {
      if (opts.onBlock) { opts.onBlock(!blocked); return; }
      if (!settings) return;
      const blocklist = blocked ? settings.blocklist.filter((b) => b !== id) : [...settings.blocklist, id];
      void save({ ...settings, blocklist }).then((ok) => { if (ok) toast.success(blocked ? `Unblocked ${label}.` : `Blocked ${label}: it will not be answered.`); });
    };
    const items: MenuItem[] = [
      { label: "Open node page", onSelect: to("/nodes/") },
      { label: "Send a message…", onSelect: to("/messages/"), disabled: !real },
      { label: "Show on the map", onSelect: () => nav(`/map?node=${encodeURIComponent(id)}`) },
      { label: "Trace the route…", onSelect: () => nav(`/traceroute?node=${encodeURIComponent(id)}`), disabled: !real },
      "separator",
      { label: "Copy node id", onSelect: () => void copy(id, "the node id"), hint: id.length > 12 ? undefined : id },
      ...(name ? [{ label: "Copy name", onSelect: () => void copy(name, "the name") } as MenuItem] : []),
      "separator",
      { label: "Limits for this node…", onSelect: () => nav(`/limits?node=${encodeURIComponent(id)}`), disabled: !real },
      { label: blocked ? "Unblock this node" : opts.onBlock ? "Block this node (then Save)" : "Block this node", danger: !blocked, onSelect: toggleBlock, disabled: !real },
      ...(opts.extra?.length ? (["separator", ...opts.extra] as MenuItem[]) : []),
    ];
    show(e, items);
  }, [show, nav, toast, copy, settings, save]);
}
