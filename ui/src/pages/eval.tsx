import { useState } from "react"
import { ArrowRight, ArrowUpRight, FilePlus2, FolderPlus, FlaskConical, Radio, Upload } from "lucide-react"
import { call, useAction, useCall, type Project, type Run } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Stat, StatLabel, StatValue } from "@/components/ui/stat"
import { count } from "@/lib/words"
import { LivePage } from "@/pages/live"
import { RegressionPage } from "@/pages/regression"
import { TracePage } from "@/pages/trace"
import { ExamplesPage, type Handoff } from "@/pages/examples"
import { ProblemNote } from "@/parts/state"
import { elapsed, Overview, sourceName, StatusBadge, tokens, type Snapshot, type TraceSummary } from "@/parts/trace"
import { Timeline } from "@/parts/trace-timeline"
import { at, go } from "@/route"

type Connection = { project: string | null; ensureProject: () => Promise<string>; onSaved: (id: string) => void }

function ImportPage({ project, ensureProject, onSaved }: Connection) {
  const [log, setLog] = useState<{ text: string; snapshot: Snapshot }>()
  const [name, setName] = useState("")
  const [version, setVersion] = useState("")
  const action = useAction()
  function open(file: File) {
    setLog(undefined)
    void action.run(async () => {
      if (file.size > 2 * 1024 * 1024) throw Error("Choose a file up to 2 MiB.")
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
      setLog({ text, snapshot: await call<Snapshot>("preview_trace", { text }) })
    })
  }
  return <div className="grid min-w-0 gap-6">
    <PageHeader title="Import a trace" description="Preview a single execution on this computer. Bluefold keeps event types, timing, status and token counts. Original messages, commands and IDs stay out of the project." />
    <Dropzone inputLabel="Runtime log" disabled={action.going} onFiles={([file]) => open(file)} className={log ? "min-h-0 flex-row justify-between gap-4 p-4 text-left" : ""}>
      {!log && <Upload className="size-5 text-muted-foreground" />}
      <DropzoneHeader>
        <DropzoneTitle>{log ? `${sourceName[log.snapshot.source]} · ${log.snapshot.events.length} steps` : "Drop a local log here"}</DropzoneTitle>
        {!log && <DropzoneDescription>Codex JSONL, Claude Code stream-json or OpenTelemetry OTLP JSON.<br />Up to 2 MiB and 5,000 lines or spans.</DropzoneDescription>}
      </DropzoneHeader>
      <DropzoneTrigger>{log ? "Change file" : "Choose file"}</DropzoneTrigger>
    </Dropzone>
    {log && <>
      <Overview trace={log.snapshot} />
      <form className="grid gap-3" onSubmit={event => {
        event.preventDefault()
        void action.run(async () => {
          const saved = await call<{ id: string }>("import_trace", { project: await ensureProject(), name, version, text: log.text })
          onSaved(saved.id)
        })
      }}>
        <div className="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,0.45fr)_auto]">
          <label className="grid gap-1.5 text-sm font-medium">Case name<Input required maxLength={80} value={name} onChange={e => setName(e.target.value)} placeholder="Refund lookup" /></label>
          <label className="grid gap-1.5 text-sm font-medium">Version<Input required maxLength={40} value={version} onChange={e => setVersion(e.target.value)} placeholder="v1" /></label>
          <Button className="h-field" type="submit" loading={action.going} disabled={!name.trim() || !version.trim()}>Save trace</Button>
        </div>
        <p className="text-xm text-muted-foreground">Use the same case name across versions to compare them. {!project && "Saving creates a new project in your Bluefold folder."}</p>
      </form>
      {log.snapshot.notes.map(n => <p key={n} className="text-sm text-muted-foreground">{n}</p>)}
    </>}
    <ProblemNote problem={action.problem} />
    {log ? <Timeline trace={log.snapshot} /> : <section className="grid gap-3 text-sm">
      <SectionHeader title="Get a log from your agent" />
      <dl className="grid gap-4 text-muted-foreground sm:grid-cols-[9rem_1fr]">
        <dt className="font-medium text-foreground">Codex</dt><dd>Save the event stream from <code>codex exec --json</code> as JSON Lines.</dd>
        <dt className="font-medium text-foreground">Claude Code</dt><dd>Use <code>claude -p --verbose --output-format stream-json</code> for a task you authorize.</dd>
        <dt className="font-medium text-foreground">OpenTelemetry</dt><dd>Export one trace with its resourceSpans, scopeSpans and spans as OTLP JSON.</dd>
      </dl>
      <p className="mt-2 text-xm text-muted-foreground">Keep source logs private. The original files can contain sensitive text.</p>
    </section>}
  </div>
}

function Metrics({ traces }: { traces: TraceSummary[] }) {
  const scored = traces.filter(t => t.outcome !== "unknown")
  const durations = traces.flatMap(t => t.durationMs == null ? [] : [t.durationMs]).sort((a, b) => a - b)
  const usage = traces.flatMap(t => tokens(t) ?? [])
  const tools = traces.reduce((n, t) => n + t.toolCalls, 0)
  const stats = [
    ["Task passes", scored.length ? `${scored.filter(t => t.outcome === "pass").length} / ${scored.length}` : "—", `${traces.length - scored.length} unscored`],
    ["Tool errors", tools ? `${traces.reduce((n, t) => n + t.toolErrors, 0)} / ${tools}` : "—", "Recorded tool calls"],
    ["P95 duration", elapsed(durations[Math.ceil(durations.length * .95) - 1]), `${durations.length} timed traces`],
    ["Total tokens", usage.length ? usage.reduce((n, x) => n + x, 0).toLocaleString("en") : "—", `${usage.length} with usage`],
  ]
  return <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-4">
    {stats.map(([label, value, caption]) => <Stat key={label} className="bg-card p-4">
      <StatLabel>{label}</StatLabel><StatValue className="text-xl">{value}</StatValue><span className="text-xs text-muted-foreground">{caption}</span>
    </Stat>)}
  </div>
}

function Monitor({ traces, sample }: { traces: TraceSummary[]; sample: () => Promise<void> }) {
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState("all")
  const [version, setVersion] = useState("")
  const [limit, setLimit] = useState(50)
  const action = useAction()
  const versions = [...new Set(traces.map(t => t.version))]
  const visible = traces.filter(t => (filter === "all" || filter === t.outcome || filter === "tools" && t.toolErrors || filter === "runtime" && t.status === "error") &&
    (!version || t.version === version) && [t.name, t.version, sourceName[t.source]].join(" ").toLowerCase().includes(search.trim().toLowerCase()))
  return <div className="grid min-w-0 gap-7">
    <PageHeader title="Agent monitor" description="Inspect runtime failures and check whether tasks succeeded." actions={<>
      <Button variant="outline" asChild><a href={at("live")}><Radio />Live trace</a></Button>
      <Button asChild><a href={at("import")}><FilePlus2 />Import trace</a></Button>
    </>} />
    {!traces.length ? <div className="grid min-w-0 gap-5">
      <section className="grid items-center gap-7 rounded-2xl border border-border bg-linear-to-br from-sky-500/5 to-indigo-500/5 p-6 sm:grid-cols-[1fr_0.8fr] sm:p-8">
        <div className="grid justify-items-start gap-3">
          <FlaskConical className="size-5 text-blue-600 dark:text-blue-400" />
          <h2 className="text-xl font-medium tracking-tight">Did the refund actually go through?</h2>
          <p className="max-w-prose text-sm text-pretty text-muted-foreground">Inspect two versions of a support agent. Find a false success after two failed lookups, then check what changed across eight cases.</p>
          <Button variant="outline" className="mt-2" loading={action.going} onClick={() => void action.run(sample)}><FolderPlus />Open sample project</Button>
          <span className="text-xs text-muted-foreground">Synthetic data · Creates a separate project</span>
          <ProblemNote problem={action.problem} />
        </div>
        <div className="rounded-xl border border-border bg-card p-5 shadow-card">
          <div className="mb-3 flex items-center justify-between text-xm font-medium">RF-018 <Badge variant="secondary">Example</Badge></div>
          {["Lookup", "Retry", "Reply"].map((step, i) => <div className="grid grid-cols-[3.5rem_1fr_3.5rem] items-center gap-2 py-2 text-xs" key={step}>
            <span>{step}</span><span className="relative h-2 rounded-sm bg-gray-alpha-100"><i className={`absolute h-full w-1/4 rounded-sm ${i === 2 ? "bg-sky-500" : "bg-red-500"}`} style={{ left: i * 37 + "%" }} /></span><span className="text-right">{i === 2 ? "Settled" : "503"}</span>
          </div>)}
          <div className="mt-2 flex items-center justify-between border-t border-border pt-3 text-xs">Task outcome <StatusBadge task value="fail" /></div>
        </div>
      </section>
      <SectionHeader title="Bring your own agent" description="Import a Codex or Claude Code event log, or one OTLP JSON trace from an instrumented agent. Preview it without a project or sign-in." />
    </div> : <>
      <Metrics traces={visible} />
      <section className="grid min-w-0 gap-3">
        <SectionHeader title={`Traces · ${visible.length}`} actions={<>
          <Input type="search" size="sm" className="w-44 max-w-full" aria-label="Search traces" placeholder="Search traces" value={search} onChange={e => setSearch(e.target.value)} />
          <Select value={version || " "} onValueChange={v => setVersion(v.trim())}>
            <SelectTrigger aria-label="Trace version" size="sm" className="max-w-40"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value=" ">All versions</SelectItem>{versions.map(v => <SelectItem key={v} value={v}>{v}</SelectItem>)}</SelectContent>
          </Select>
          <Select value={filter} onValueChange={setFilter}>
            <SelectTrigger size="sm" aria-label="Filter traces"><SelectValue /></SelectTrigger>
            <SelectContent>{Object.entries({ all: "All results", fail: "Failed tasks", unknown: "Unscored", pass: "Passed tasks", tools: "Tool errors", runtime: "Runtime errors" }).map(([k, v]) => <SelectItem value={k} key={k}>{v}</SelectItem>)}</SelectContent>
          </Select>
        </>} />
        <div className="divide-y divide-border border-y border-border">
          {visible.slice(0, limit).map(t => <a key={t.id} href={at("eval", t.id)} aria-label={`${t.name} · ${t.version} · ${t.outcome}`}
            className="grid grid-cols-[minmax(0,1fr)_5.5rem_1rem] items-center gap-x-3 gap-y-1 rounded-xs px-1 py-3 text-sm focus-ring hover:bg-muted/70 sm:grid-cols-[minmax(0,1fr)_7rem_6rem_5.5rem_1rem]">
            <div className="min-w-0">
              <div className="flex items-center gap-2"><span className="truncate font-medium">{t.name}</span>{t.example && <Badge variant="outline">Example</Badge>}</div>
              <div className="truncate text-xs text-muted-foreground">{sourceName[t.source]} · {t.version} · {new Date(t.createdAt).toLocaleString()}</div>
            </div>
            <div className="hidden text-xs sm:block"><span className={t.toolErrors ? "text-destructive" : "text-muted-foreground"}>{t.toolErrors ? count(t.toolErrors, "tool error") : count(t.steps, "step")}</span>{t.status === "error" && <div className="text-destructive">Runtime error</div>}</div>
            <span className="hidden text-xs text-muted-foreground tabular-nums sm:block">{elapsed(t.durationMs)}</span>
            <StatusBadge task value={t.outcome} /><ArrowUpRight className="size-4 text-muted-foreground" />
          </a>)}
        </div>
        {!visible.length && <p className="text-sm text-muted-foreground">No traces match these filters.</p>}
        {visible.length > limit && <Button variant="outline" onClick={() => setLimit(limit + 50)}>Show more</Button>}
      </section>
      <Button variant="outline" className="w-fit" asChild><a href={at("regression")}>Compare versions<ArrowRight /></a></Button>
    </>}
  </div>
}

export function EvalPage({ page, detail, project, runs, refresh, handoff }: {
  page: string; detail?: string; project: string | null; runs: Run[]; refresh: () => void; handoff: (data: Handoff) => void
}) {
  const { data, reload, problem } = useCall<TraceSummary[]>(project ? "traces" : null, { project }, page === "eval" && !detail ? 5000 : undefined)
  const newProject = async (name: string) => (await call<Project>("make_project", { name: `${name} ${crypto.randomUUID().slice(0, 6)}` })).folder
  const connection = { project, ensureProject: async () => project ?? await newProject("Agent eval"), onSaved: (id: string) => { refresh(); reload(); go("eval", id) } }
  if (page === "import") return <ImportPage {...connection} />
  if (page === "live") return <LivePage {...connection} />
  if (project && page === "eval" && detail) return <TracePage key={detail} project={project} id={detail} onChange={reload} />
  if (problem) return <ProblemNote problem={problem} />
  if (project && !data) return <p className="text-sm text-muted-foreground">Loading traces…</p>
  if (page === "examples") return <ExamplesPage traces={data ?? []} project={project} handoff={handoff} />
  if (page === "regression" && project) return <RegressionPage selectedRun={detail} project={project} runs={runs} traces={data ?? []} reload={reload} />
  if (page === "regression") return <PageHeader title="Regression" description="Import a trace and label its expected answer, or start with the sample project." actions={<Button asChild><a href={at("eval")}>Open monitor</a></Button>} />
  return <Monitor traces={data ?? []} sample={async () => {
    const project = await newProject("Refund example")
    await call("example_traces", { project })
    refresh(); go("eval")
  }} />
}
