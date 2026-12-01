import { createContext, MouseEvent as ReactMouseEvent, ReactNode, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

export type MenuItem = { label: string; onSelect: () => void; disabled?: boolean; danger?: boolean; hint?: string } | "separator";

interface Ctx { show: (e: ReactMouseEvent | MouseEvent, items: MenuItem[]) => void }
const MenuCtx = createContext<Ctx>({ show: () => {} });

/** Open a right-click menu from an `onContextMenu` handler: `const { show } = useContextMenu(); <tr onContextMenu={(e) => show(e, [...])}>`. */
export const useContextMenu = () => useContext(MenuCtx);

/**
 * One right-click menu for the whole app. It opens where the pointer is (or where the keyboard's Menu key / Shift+F10 asks for it), moves with the arrow keys, Home and End,
 * runs the focused item on Enter or Space, and closes on Escape, a click elsewhere, a scroll or a resize, returning focus to where it was. With text selected, the browser's
 * own menu is left alone so Copy keeps working.
 */
export function ContextMenuProvider({ children }: { children: ReactNode }) {
  const [menu, setMenu] = useState<{ x: number; y: number; items: MenuItem[] } | null>(null);
  const back = useRef<HTMLElement | null>(null);

  const show = useCallback((e: ReactMouseEvent | MouseEvent, items: MenuItem[]) => {
    if (window.getSelection()?.toString()) return;  // the person is selecting text: let the browser's menu copy it
    e.preventDefault();
    e.stopPropagation();
    back.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setMenu({ x: e.clientX, y: e.clientY, items });
  }, []);
  const close = useCallback((restore = true) => {
    setMenu(null);
    if (restore) back.current?.focus?.();
  }, []);
  const value = useMemo(() => ({ show }), [show]);

  return (
    <MenuCtx.Provider value={value}>
      {children}
      {menu && createPortal(<Menu {...menu} onClose={close} />, document.body)}
    </MenuCtx.Provider>
  );
}

function Menu({ x, y, items, onClose }: { x: number; y: number; items: MenuItem[]; onClose: (restore?: boolean) => void }) {
  const ref = useRef<HTMLUListElement>(null);
  const [pos, setPos] = useState({ left: x, top: y });

  useLayoutEffect(() => {  // keep the whole menu on screen
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    setPos({ left: Math.max(4, Math.min(x, window.innerWidth - r.width - 4)), top: Math.max(4, Math.min(y, window.innerHeight - r.height - 4)) });
    el.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus();
  }, [x, y]);

  useEffect(() => {
    const away = (e: Event) => { if (!ref.current?.contains(e.target as Node)) onClose(false); };
    const gone = () => onClose(false);
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("contextmenu", away, true);
    window.addEventListener("scroll", gone, true);
    window.addEventListener("resize", gone);
    window.addEventListener("blur", gone);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("contextmenu", away, true);
      window.removeEventListener("scroll", gone, true);
      window.removeEventListener("resize", gone);
      window.removeEventListener("blur", gone);
    };
  }, [onClose]);

  function onKeyDown(e: React.KeyboardEvent) {
    const buttons = Array.from(ref.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? []);
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
    const go = (i: number) => { e.preventDefault(); buttons[(i + buttons.length) % buttons.length]?.focus(); };
    if (e.key === "ArrowDown") go(at + 1);
    else if (e.key === "ArrowUp") go(at <= 0 ? buttons.length - 1 : at - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(buttons.length - 1);
    else if (e.key === "Escape") { e.preventDefault(); onClose(true); }
    else if (e.key === "Tab") { e.preventDefault(); onClose(true); }
  }

  return (
    <ul ref={ref} role="menu" aria-label="Actions" onKeyDown={onKeyDown} onContextMenu={(e) => e.preventDefault()}
      style={{ left: pos.left, top: pos.top }} className="fixed z-50 min-w-[13rem] max-w-[20rem] rounded-md border border-line bg-surface py-1 text-sm shadow-lg">
      {items.map((item, i) => item === "separator" ? (
        <li key={i} role="separator" className="my-1 border-t border-line" />
      ) : (
        <li key={i} role="none">
          <button type="button" role="menuitem" tabIndex={-1} disabled={item.disabled}
            onClick={() => { onClose(false); item.onSelect(); }}
            className={`flex w-full items-center justify-between gap-4 px-3 py-1.5 text-left hover:bg-raised focus:bg-raised focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${item.danger ? "text-danger" : ""}`}>
            <span>{item.label}</span>{item.hint && <span className="text-xs text-muted">{item.hint}</span>}
          </button>
        </li>
      ))}
    </ul>
  );
}
