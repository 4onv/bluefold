import { useState } from "react"
import { call, useAction, useCall, type Project, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Stat, StatLabel, StatValue } from "@/components/ui/stat"
import { ago, count } from "@/lib/words"
import { LivePage } from "@/pages/live"
import { RegressionPage } from "@/pages/regression"
import { TracePage } from "@/pages/trace"
import { ExamplesPage, type Handoff } from "@/pages/examples"
import { ProblemNote } from "@/parts/state"
import { changeKinds, elapsed, Overview, sourceName, StatusBadge, taskOutcome, tokens, type Snapshot, type TraceSummary } from "@/parts/trace"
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
  return <div className="mx-auto grid min-w-0 w-full max-w-3xl gap-5">
    <PageHeader title="Import a trace" description="Preview one run locally. Bluefold saves event types, timing, status and token counts. It leaves out messages, commands and original IDs." />
    <Dropzone inputLabel="Runtime log" disabled={action.going} onFiles={([file]) => open(file)}
      className="min-h-0 items-start gap-3 rounded-lg border border-border bg-transparent p-4 text-left sm:flex-row sm:items-center sm:justify-between">
      <DropzoneHeader className="items-start">
        <DropzoneTitle>{log ? `${sourceName[log.snapshot.source]} · ${count(log.snapshot.events.length, "step")}` : "Drop a local log here"}</DropzoneTitle>
        {!log && <DropzoneDescription className="text-xm">Codex JSONL, Claude Code stream-json or OpenTelemetry OTLP JSON.<br />Up to 2 MiB and 5,000 lines or spans.</DropzoneDescription>}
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
          <label className="grid min-w-0 gap-1.5 text-xm font-medium">Case name<Input required maxLength={80} value={name} onChange={e => setName(e.target.value)} placeholder="Refund lookup" /></label>
          <label className="grid min-w-0 gap-1.5 text-xm font-medium">Version<Input required maxLength={40} value={version} onChange={e => setVersion(e.target.value)} placeholder="v1" /></label>
          <Button className="h-field" type="submit" loading={action.going} disabled={!name.trim() || !version.trim()}>Save trace</Button>
        </div>
        <p className="text-xm text-muted-foreground">Use the same case name across versions to compare them. {!project && "Saving creates a new project in your Bluefold folder."}</p>
      </form>
      {log.snapshot.notes.map(n => <p key={n} className="text-sm text-muted-foreground">{n}</p>)}
    </>}
    <ProblemNote problem={action.problem} />
    {log ? <Timeline trace={log.snapshot} /> : <section className="grid gap-3 text-xm">
      <h2 className="text-sm font-medium">Get a log from your agent</h2>
      <dl className="grid gap-x-4 gap-y-1 text-muted-foreground [overflow-wrap:anywhere] sm:grid-cols-[7rem_1fr] sm:gap-y-3 max-sm:[&_dd]:mb-2">
        <dt className="font-medium text-foreground">Codex</dt><dd>Save the event stream from <code>codex exec --json</code> as JSON Lines.</dd>
        <dt className="font-medium text-foreground">Claude Code</dt><dd>Use <code>claude -p --verbose --output-format stream-json</code> for a task you authorize.</dd>
        <dt className="font-medium text-foreground">OpenTelemetry</dt><dd>Export one trace with its resourceSpans, scopeSpans and spans as OTLP JSON.</dd>
      </dl>
      <p className="border-t border-border pt-3 text-muted-foreground">Keep source logs private. The original files can contain sensitive text.</p>
    </section>}
  </div>
}

function Metrics({ traces }: { traces: TraceSummary[] }) {
  const scored = traces.filter(t => taskOutcome(t) !== "unknown")
  const durations = traces.flatMap(t => t.durationMs == null ? [] : [t.durationMs]).sort((a, b) => a - b)
  const usage = traces.flatMap(t => tokens(t) ?? [])
  const tools = traces.reduce((n, t) => n + t.toolCalls, 0)
  const stats = [
    ["Tasks passed", traces.length ? `${scored.filter(t => taskOutcome(t) === "pass").length} / ${traces.length}` : "—", scored.length < traces.length ? `${traces.length - scored.length} unverified` : ""],
    ["Tool errors", tools ? `${traces.reduce((n, t) => n + t.toolErrors, 0)} / ${tools}` : "—", ""],
    ["P95 duration", elapsed(durations[Math.ceil(durations.length * .95) - 1]), durations.length < traces.length ? count(durations.length, "timed trace") : ""],
    ["Total tokens", usage.length ? usage.reduce((n, x) => n + x, 0).toLocaleString("en") : "—", usage.length < traces.length ? `${usage.length} with usage` : ""],
  ]
  return <div className="grid grid-cols-2 gap-x-4 gap-y-3 border-y border-border py-3 @lg:grid-cols-4">
    {stats.map(([label, value, caption]) => <Stat key={label} className="min-w-0 gap-0.5">
      <StatLabel className="font-normal">{label}</StatLabel>
      <StatValue className="text-sm [overflow-wrap:anywhere]">{value}</StatValue>
      {caption && <span className="text-xm text-muted-foreground">{caption}</span>}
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
  const visible = traces.filter(t => (filter === "all" || filter === taskOutcome(t) || filter === "tools" && t.toolErrors ||
    filter === "runtime" && t.status === "error" || filter === "planned" && t.changeKind) &&
    (!version || t.version === version) && [t.name, t.version, sourceName[t.source]].join(" ").toLowerCase().includes(search.trim().toLowerCase()))
  const examplesOnly = traces.length > 0 && traces.every(t => t.example)
  return <div className="@container grid min-w-0 w-full gap-5">
    <PageHeader title="Agent monitor" className="items-center" description={examplesOnly ? "Sample data from a simulated refund agent" : undefined} actions={<>
      {traces.length > 0 && <Button variant="ghost" asChild><a href={at("regression")}>Compare versions</a></Button>}
      <Button variant="ghost" asChild><a href={at("live")}>Live trace</a></Button>
      <Button variant="ghost" asChild><a href={at("import")}>Import trace</a></Button>
      <Button asChild><a href={at("connect")}>Connect an agent</a></Button>
    </>} />
    {!traces.length ? <section className="grid justify-items-start gap-2 border-t border-border pt-5">
      <h2 className="text-sm font-medium">No traces yet</h2>
      <p className="max-w-prose text-sm text-pretty text-muted-foreground">Connect to local Codex or Claude Code sessions, or import a trace file. You can preview the steps before creating a project.</p>
      <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xm">
        <Button variant="link" loading={action.going} onClick={() => void action.run(sample)}>Open sample project</Button>
        <span className="text-muted-foreground">Creates a separate project with eight simulated refund cases.</span>
      </div>
      <ProblemNote problem={action.problem} />
    </section> : <>
      <Metrics traces={visible} />
      <section className="grid min-w-0 gap-3">
        <SectionHeader className="items-center" title={`Traces · ${visible.length}`} actions={<>
          <Input type="search" size="sm" className="w-40 max-w-full" aria-label="Search traces" placeholder="Search traces" value={search} onChange={e => setSearch(e.target.value)} />
          <Select value={version || " "} onValueChange={v => setVersion(v.trim())}>
            <SelectTrigger aria-label="Trace version" size="sm" className="max-w-40"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value=" ">All versions</SelectItem>{versions.map(v => <SelectItem key={v} value={v}>{v}</SelectItem>)}</SelectContent>
          </Select>
          <Select value={filter} onValueChange={setFilter}>
            <SelectTrigger size="sm" aria-label="Filter traces"><SelectValue /></SelectTrigger>
            <SelectContent>{Object.entries({ all: "All results", fail: "Failed tasks", unknown: "Unverified", pass: "Passed tasks", tools: "Tool errors", runtime: "Runtime errors", planned: "Planned changes" }).map(([k, v]) => <SelectItem value={k} key={k}>{v}</SelectItem>)}</SelectContent>
          </Select>
        </>} />
        <div className="divide-y divide-border border-y border-border text-xm text-muted-foreground [--columns:minmax(0,1fr)_5rem_7rem_5.5rem_5rem]">
          <div className="hidden grid-cols-(--columns) gap-3 px-1 py-2 @xl:grid">
            <span>Case</span><span>Version</span><span>Activity</span><span className="text-right">Duration</span><span className="text-right">Result</span>
          </div>
          {visible.slice(0, limit).map(t => <a key={t.id} href={at("eval", t.id)} aria-label={`${t.name} · ${t.version} · ${taskOutcome(t)}`}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 px-1 py-2 focus-ring hover:bg-muted/70 @xl:grid-cols-(--columns)">
            <div className="min-w-0">
              <div className="flex gap-2">
                <span className="truncate font-medium text-foreground" title={t.name}>{t.name}</span>
                {t.example && !examplesOnly && <span>Example</span>}
                <span className="max-w-1/2 truncate @xl:hidden">{t.version}</span>
              </div>
              <div className="truncate">{t.changeKind && changeKinds[t.changeKind] + " change · "}{sourceName[t.source]} · <time dateTime={t.createdAt} title={new Date(t.createdAt).toLocaleString("en")}>{ago(t.createdAt)}</time></div>
            </div>
            <span className="hidden truncate tabular-nums @xl:block" title={t.version}>{t.version}</span>
            <div className="flex flex-wrap gap-x-2 @xl:flex-col">
              <span className={t.toolErrors ? "text-destructive" : undefined}>{t.toolErrors ? count(t.toolErrors, "tool error") : count(t.steps, "step")}</span>
              {t.status === "error" && <span className="text-destructive">Runtime error</span>}
            </div>
            <span className="text-right tabular-nums">{elapsed(t.durationMs)}</span>
            <span className="col-start-2 row-start-1 justify-self-end @xl:col-auto @xl:row-auto"><StatusBadge task value={taskOutcome(t)} /></span>
          </a>)}
        </div>
        {!visible.length && <p className="text-sm text-muted-foreground">No traces match these filters.</p>}
        {visible.length > limit && <Button variant="outline" onClick={() => setLimit(limit + 50)}>Show more</Button>}
      </section>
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
  if (page === "regression" && project) {
    const changeId = detail?.startsWith("case-") ? detail.slice(5) : undefined
    return <RegressionPage key={detail} changeId={changeId} selectedRun={changeId ? undefined : detail} project={project} runs={runs} traces={data ?? []} reload={reload} />
  }
  if (page === "regression") return <PageHeader title="Regression" description="Import a trace and label its expected answer, or start with the sample project." actions={<Button asChild><a href={at("eval")}>Open monitor</a></Button>} />
  return <Monitor traces={data ?? []} sample={async () => {
    const project = await newProject("Refund example")
    await call("example_traces", { project })
    refresh(); go("eval")
  }} />
}
