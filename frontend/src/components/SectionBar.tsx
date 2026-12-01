import { Link } from "react-router-dom";
import { SECTIONS, sectionTarget } from "../lib/nav";
import { Badge } from "./ui";

function Tab({ id, title, current, extra }: { id: string; title: string; current: string | undefined; extra?: React.ReactNode }) {
  const s = SECTIONS.find((x) => x.id === id)!;
  const on = current === id;
  return (
    <Link to={sectionTarget(s)} aria-current={on ? "page" : undefined}
      className={`flex h-full items-center gap-2 border-b-2 px-3 text-sm whitespace-nowrap ${on ? "border-amber font-medium text-ink" : "border-transparent text-muted hover:text-ink"}`}>
      {title}{extra}
    </Link>
  );
}

/** The sections, in the top bar next to the logo: where you are in the program. */
export function SectionTabs({ current }: { current: string | undefined }) {
  return (
    <nav aria-label="Sections" className="hidden self-stretch md:block">
      <ul className="flex h-full items-stretch">
        {SECTIONS.filter((s) => s.id !== "settings").map((s) => <li key={s.id}><Tab id={s.id} title={s.title} current={current} /></li>)}
      </ul>
    </nav>
  );
}

/** Settings sits apart, at the right end of the bar. */
export function SettingsTab({ current, updateReady }: { current: string | undefined; updateReady: boolean }) {
  return (
    <nav aria-label="Settings" className="hidden self-stretch md:block">
      <Tab id="settings" title="Settings" current={current} extra={updateReady ? <Badge tone="amber">update</Badge> : undefined} />
    </nav>
  );
}
