import { NavLink } from "react-router-dom";
import type { Section } from "../lib/nav";
import { Icon } from "./icons";
import { Badge } from "./ui";

/** The pages of the current section, beside the page. It changes when the section in the top navbar does. */
export function SideNav({ section, setupDone, setupFinished }: { section: Section; setupDone: number | null; setupFinished: boolean }) {
  return (
    <nav aria-label={`${section.title} pages`}>
      <ul className="space-y-0.5">
        {section.items.map((n) => (
          <li key={n.to}>
            <NavLink to={n.to} end={n.end} title={n.hint}
              className={({ isActive }) => `flex items-center gap-3 border-l-2 py-1.5 pl-3 pr-2 text-sm whitespace-nowrap ${isActive ? "border-amber font-medium text-ink" : "border-transparent text-muted hover:text-ink"}`}>
              <Icon name={n.icon} size={16} className="opacity-70" />{n.label}
              {n.to === "/setup" && !setupFinished && setupDone !== null && <Badge tone="amber">{setupDone}/6</Badge>}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
