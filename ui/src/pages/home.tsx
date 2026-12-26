import { BookOpen, ChartNoAxesCombined, FolderOpen, FolderPlus, Layers, Upload, type LucideIcon } from "lucide-react"
import { useCall, type Run } from "@/api"
import { ago } from "@/lib/words"
import { ProblemNote } from "@/parts/state"
import { type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Props = {
  project: string | null
  runs: Run[]
  onProject: (kind: "new" | "open") => void
  desktop: boolean
  mac: boolean
}

const row = "-mx-2.5 flex min-w-0 items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xm focus-ring hover:bg-control-hover active:bg-control-pressed"

function Launch({ icon: Icon, page, title, shortcut }: {
  icon: LucideIcon; page: string; title: string; shortcut?: string
}) {
  return <a href={at(page)} className={row}>
    <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
    <span className="flex-1">{title}</span>
    {shortcut && <kbd className="font-sans text-xs text-muted-foreground">{shortcut}</kbd>}
  </a>
}

export function HomePage({ project, runs, onProject, desktop, mac }: Props) {
  const windows = useNativeWindows()
  const { data: traces, problem } = useCall<TraceSummary[]>(project ? "traces" : null, { project })
  const recent = [
    ...(traces ?? []).map(t => ({ icon: ChartNoAxesCombined, href: at("eval", t.id), name: t.name, detail: t.version, time: t.createdAt })),
    ...runs.map(r => ({ icon: Layers, href: at("runs", r.run), name: r.run, detail: r.state, time: r.createdAt })),
  ].sort((a, b) => Date.parse(b.time) - Date.parse(a.time)).slice(0, 6)
  const shortcut = (key: number) => desktop ? (mac ? "⌘" : "Ctrl+") + key : undefined
  return <div className="mx-auto grid min-h-[calc(100dvh-var(--bar-height)-5rem)] max-w-[40rem] content-center gap-5 pb-[7vh]">
    <h1 className="text-[19px] font-semibold tracking-tight">{windows ? "Bluefold for Windows" : "Bluefold"}</h1>
    <div className="grid min-w-0 gap-6 sm:grid-cols-2 sm:gap-9">
      <section className="grid min-w-0 content-start">
        <h2 className="mb-1 text-xs font-medium text-muted-foreground">Start</h2>
        <Launch icon={ChartNoAxesCombined} page="eval" title="Evaluate an agent" shortcut={shortcut(1)} />
        <Launch icon={Layers} page="runs" title={windows ? "Prepare a training run" : "Train a model"} shortcut={shortcut(2)} />
        <Launch icon={BookOpen} page="research" title="Find research papers" shortcut={shortcut(3)} />
        {!!recent.length && <div className="mt-3 flex flex-wrap gap-x-4 border-t border-border pt-3 text-xs text-muted-foreground">
          <button className="rounded-sm py-1 focus-ring hover:text-foreground" onClick={() => onProject("new")}>New project…</button>
          <button className="rounded-sm py-1 focus-ring hover:text-foreground" onClick={() => onProject("open")}>Open folder…</button>
        </div>}
      </section>
      <section className="grid min-w-0 content-start border-t border-border pt-5 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-8">
        {recent.length ? <>
          <h2 className="mb-1 text-xs font-medium text-muted-foreground">Recent activity</h2>
          {recent.map(({ icon: Icon, href, name, detail, time }) => <a key={href} href={href} className={row}>
            <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="min-w-0 truncate">{name} <span className="ml-1 text-muted-foreground">{detail}</span></span>
            <time className="ml-auto shrink-0 text-xs text-muted-foreground" dateTime={time} title={new Date(time).toLocaleString("en")}>{ago(time)}</time>
          </a>)}
        </> : <>
          <h2 className="mb-1 text-xs font-medium text-muted-foreground">Projects</h2>
          <button className={row} onClick={() => onProject("new")}><FolderPlus className="size-4 text-muted-foreground" aria-hidden="true" />New project…</button>
          <button className={row} onClick={() => onProject("open")}><FolderOpen className="size-4 text-muted-foreground" aria-hidden="true" />Open folder…</button>
          <Launch icon={Upload} page="import" title="Import a trace…" />
        </>}
      </section>
    </div>
    <ProblemNote problem={problem} />
    {windows && <p className="text-xm text-muted-foreground">For training and agent reviews, choose Bluefold → Restart with WSL 2 in the desktop app.</p>}
  </div>
}
