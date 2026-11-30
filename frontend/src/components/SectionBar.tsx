import { Link } from "react-router-dom";
import { SECTIONS, sectionTarget } from "../lib/nav";
import { Badge } from "./ui";

/** The top navbar: where you are in the program. Settings sits apart on the right. */
export function SectionBar({ current, updateReady }: { current: string | undefined; updateReady: boolean }) {
  const tab = (id: string, title: string, extra?: React.ReactNode) => {
    const s = SECTIONS.find((x) => x.id === id)!;
    const on = current === id;
    return (
      <li key={id} className={id === "settings" ? "ml-auto" : ""}>
        <Link to={sectionTarget(s)} aria-current={on ? "page" : undefined}
          className={`flex items-center gap-2 border-b-2 px-3 py-2 text-sm whitespace-nowrap ${on ? "border-amber font-medium text-ink" : "border-transparent text-muted hover:text-ink"}`}>
          {title}{extra}
        </Link>
      </li>
    );
  };
  return (
    <nav aria-label="Sections" className="hidden border-t border-line px-2 md:block">
      <ul className="flex items-stretch overflow-x-auto">
        {SECTIONS.map((s) => tab(s.id, s.title, s.id === "settings" && updateReady ? <Badge tone="amber">update</Badge> : undefined))}
      </ul>
    </nav>
  );
}
