import { NavLink } from "react-router-dom";
import { NAV_FOOT, NAV_GROUPS, type NavItem } from "../lib/nav";
import { Icon } from "./icons";
import { Badge } from "./ui";

/** The grouped list of pages: the sidebar on a computer, the same list in the drawer on a phone. */
export function NavList({ updateReady, setupDone, setupFinished, onNavigate }: {
  updateReady: boolean; setupDone: number | null; setupFinished: boolean; onNavigate?: () => void;
}) {
  const link = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 border-l-2 py-1 pl-2.5 pr-2 text-sm whitespace-nowrap ${isActive ? "border-amber font-medium text-ink" : "border-transparent text-muted hover:text-ink"}`;
  const item = (n: NavItem) => (
    <li key={n.to}>
      <NavLink to={n.to} end={n.end} className={link} onClick={onNavigate} title={n.hint}>
        <Icon name={n.icon} size={16} className="opacity-70" />{n.label}
        {n.to === "/settings" && updateReady && <Badge tone="amber">update</Badge>}
        {n.to === "/setup" && !setupFinished && setupDone !== null && <Badge tone="amber">{setupDone}/6</Badge>}
      </NavLink>
    </li>
  );
  return (
    <nav aria-label="Main">
      {NAV_GROUPS.map((g) => (
        <div key={g.id} className="mb-3" role="group" aria-labelledby={g.title ? `nav-${g.id}` : undefined} aria-label={g.title ? undefined : "Overview"}>
          {g.title && <p id={`nav-${g.id}`} className="pb-0.5 pl-3 pt-1 text-xs text-muted/80">{g.title}</p>}
          <ul className="space-y-0.5">{g.items.map(item)}</ul>
        </div>
      ))}
      <ul className="mt-1 space-y-0.5 border-t border-line pt-3">{NAV_FOOT.map(item)}</ul>
    </nav>
  );
}
