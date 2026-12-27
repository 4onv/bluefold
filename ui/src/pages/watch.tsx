import { usePreferences } from "@/parts/preferences"
import { useNativeWindows } from "@/platform"
import { useEffect, useMemo, useState } from "react"
import { FolderOpen } from "lucide-react"
import { call, useAction, useCall, type Log } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { cn } from "@/lib/utils"
import { ago, count } from "@/lib/words"
import { LinesChart } from "@/parts/lines"
import { ProblemNote } from "@/parts/state"
import { at, go } from "@/route"

const COLOURS = [1, 2, 3, 4, 5].map(n => `var(--run-${n})`)
const MANY = 24
function recent(): string[] {
  try {
    const paths = JSON.parse(localStorage.getItem("bluefold-logs") ?? "[]")
    return Array.isArray(paths) ? paths.filter(path => typeof path === "string").slice(0, 6) : []
  } catch { return [] }
}
const chip = "inline-flex h-7 max-w-full items-center gap-1.5 rounded-full border px-2.5 text-xs transition-colors focus-ring"

/** Reads what any training tool writes, also while it is training. */
export function WatchPage({ project, path }: { project: string | null; path?: string }) {
  return path ? <Open key={path} project={project} path={path} /> : <Choose />
}

function Choose() {
  const windows = useNativeWindows()
  const [text, setText] = useState("")
  const { prefs } = usePreferences()
  const earlier = prefs.rememberLogs ? recent() : []
  return (
    <div className="grid grid-cols-1 gap-5">
      <PageHeader title="Watch" description="Open a training log or folder to follow progress. Bluefold only reads the logs." />
      <form className="grid max-w-2xl gap-2" onSubmit={e => { e.preventDefault(); if (text.trim()) go("watch", text.trim()) }}>
        <div className="flex gap-2"><Input autoFocus aria-label="Folder or file with logs" autoComplete="off" spellCheck={false} value={text} onChange={e => setText(e.target.value)} placeholder={windows ? "C:\\Training\\logs" : "~/verl/outputs/tensorboard"} /><Button type="submit" className="h-field" disabled={!text.trim()}><FolderOpen aria-hidden="true" />Open</Button></div>
        <details className="text-xm text-muted-foreground">
          <summary className="w-fit cursor-pointer focus-ring">Supported training logs</summary>
          <p className="mt-1">TensorBoard, MLflow, Trackio, trainer_state.json, or JSON and CSV rows with a step number. This includes logs from verl, OpenRLHF, NeMo RL, LlamaFactory, ms-swift, Axolotl and TRL.</p>
        </details>
      </form>
      {earlier.length > 0 && (
        <section className="grid gap-2">
          <SectionHeader title="Recent logs" />
          <ul className="divide-y divide-border border-y border-border">{earlier.map(p => <li key={p}><a href={at("watch", p)} className="block rounded-sm py-2.5 font-mono text-xs [overflow-wrap:anywhere] focus-ring hover:bg-gray-alpha-50">{p}</a></li>)}</ul>
        </section>
      )}
    </div>
  )
}

function Open({ project, path }: { project: string | null; path: string }) {
  const [tags, setTags] = useState<string[] | null>(null)
  // A run keeps its place, and with it its colour, while others come and go.
  const [places, setPlaces] = useState<(string | null)[] | null>(null)
  const [search, setSearch] = useState("")
  const { prefs: { logRefresh, rememberLogs } } = usePreferences()
  const { data: log, problem } = useCall<Log>("read_log", tags ? { path, tags } : { path }, logRefresh * 1000)
  const act = useAction()
  const found = log !== undefined
  useEffect(() => { if (found && rememberLogs) try { localStorage.setItem("bluefold-logs", JSON.stringify([path, ...recent().filter(p => p !== path)].slice(0, 6))) } catch { /* it is only a shortcut */ } }, [found, path, rememberLogs])

  const chosen = useMemo(() => places ?? COLOURS.map((_, i) => log?.runs[i]?.name ?? null), [places, log?.runs])
  const shown = tags ?? log?.shown ?? []
  const charts = useMemo(() => shown.map(tag => ({
    tag, runs: chosen.flatMap((name, i) => { const points = name ? log?.series[tag]?.[name] : undefined; return points ? [{ name: name!, colour: COLOURS[i], points }] : [] }),
  })).filter(c => c.runs.length), [shown, chosen, log?.series])

  if (!log) return <div className="grid gap-6"><PageHeader title="Watch" />{problem && <ProblemNote problem={problem}><a href={at("watch")} className="rounded-sm underline underline-offset-2 focus-ring">Choose another</a></ProblemNote>}</div>
  const newest = Math.max(0, ...log.runs.map(r => r.updatedAt ?? 0))
  const names = log.tags.filter(t => t.toLowerCase().includes(search.toLowerCase()))
  const full = !chosen.includes(null)

  return (
    <div className="grid gap-6">
      <div className="grid gap-2">
        <PageHeader title="Watch" actions={<Button asChild variant="outline"><a href={at("watch")}>Open another</a></Button>} />
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground"><Badge variant="secondary">{log.kind}</Badge><span className="min-w-0 font-mono text-xs [overflow-wrap:anywhere]">{log.path}</span>{newest > 0 && <span>Last number {ago(new Date(newest * 1000).toISOString())}</span>}</div>
      </div>
      <ProblemNote problem={problem ?? act.problem} />

      <section aria-label="Runs" className="grid gap-2">
        <ul className="max-h-72 divide-y divide-border overflow-y-auto border-y border-border">
          {log.runs.map(r => {
            const place = chosen.indexOf(r.name)
            return (
              <li key={r.name} className="flex min-w-0 items-center gap-3 py-1.5 text-sm">
                <button type="button" aria-pressed={place >= 0} disabled={place < 0 && full} title={place < 0 && full ? "Five runs at a time" : undefined} className="flex min-w-0 flex-1 items-center gap-2.5 rounded-sm py-1 text-left focus-ring disabled:opacity-50"
                  onClick={() => setPlaces(chosen.map((n, i) => place >= 0 ? i === place ? null : n : i === chosen.indexOf(null) ? r.name : n))}>
                  <i aria-hidden="true" className={cn("h-1 w-4 shrink-0 rounded-full", place < 0 && "bg-gray-alpha-300")} style={place >= 0 ? { background: COLOURS[place] } : undefined} />
                  <span className={cn("min-w-0 truncate", place < 0 && "text-muted-foreground")} title={r.name}>{r.name}</span>
                </button>
                <span className="shrink-0 text-xs text-muted-foreground tabular-nums">step {r.steps.toLocaleString("en")}</span>
                {project && <Button size="xs" variant="outline" disabled={act.going} onClick={() => act.run(async () => { const made = await call<{ run: string }>("keep_log", { project, path, run: r.name }); go("runs", made.run) })}>Keep as a run</Button>}
              </li>
            )
          })}
        </ul>
        <p className="text-xs text-muted-foreground">{count(log.runs.length, "run")}, up to five in the charts. {project ? "Keeping one puts its numbers next to the runs of your project." : <>To keep a run, <a href={at("runs")} className="underline underline-offset-2">open a project</a> first.</>}</p>
      </section>

      <section aria-label="Numbers" className="grid gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {log.tags.length > MANY && <Input aria-label="Find a number" value={search} onChange={e => setSearch(e.target.value)} placeholder={`Find one of ${log.tags.length}`} className="h-7 w-44 rounded-full text-xs" />}
          {[...shown, ...names.filter(t => !shown.includes(t))].slice(0, Math.max(MANY, shown.length)).map(t => (
            <button key={t} type="button" aria-pressed={shown.includes(t)} onClick={() => setTags(shown.includes(t) ? shown.filter(x => x !== t) : [...shown, t])}
              className={cn(chip, shown.includes(t) ? "border-foreground bg-foreground text-background" : "border-outline-border text-muted-foreground hover:border-outline-border-hover hover:text-foreground")}><span className="truncate">{t}</span></button>
          ))}
        </div>
        {charts.length ? <div className="grid gap-4 lg:grid-cols-2">{charts.map(c => <LinesChart key={c.tag} name={c.tag} runs={c.runs} />)}</div> : <p className="py-10 text-center text-sm text-muted-foreground">Choose a run and a number.</p>}
      </section>
    </div>
  )
}
