import { usePreferences } from "@/parts/preferences"
import { useWorkspaceField } from "@/parts/workspace-memory"
import { useState } from "react"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Assistant, type ResearchAction } from "@/parts/assistance"
import { Activity, ArrowRight, ChartNoAxesCombined, ChevronRight, CodeXml, Layers, ListChecks, Plug, Radio, Route, Upload, Database, type LucideIcon } from "lucide-react"
import { call, going, useAction, useCall, type Project, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { ago } from "@/lib/words"
import { cycleLink, nextCase } from "@/parts/cycle"
import { ProblemNote, RunBadge } from "@/parts/state"
import { changeKinds, StatusBadge, taskOutcome, type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Props = {
  research: ResearchAction
  project: string | null
  onSample: (folder: string, id?: string) => void
}

const row = "-mx-2.5 flex min-w-0 items-center gap-3 rounded-md px-2.5 py-2 text-left text-xm focus-ring hover:bg-control-hover active:bg-control-pressed"

function Launch({ icon: Icon, page, title, detail }: {
  icon: LucideIcon; page: string; title: string; detail?: string
}) {
  return <a href={at(page)} className={row}>
    <Icon aria-hidden="true" className={detail ? "size-4 shrink-0 text-(--action) dark:text-(--ring)" : "size-4 shrink-0 text-muted-foreground"} />
    <span className="grid min-w-0 flex-1 gap-0.5">
      <span className={detail ? "font-medium" : undefined}>{title}</span>
      {detail && <span className="text-xs leading-4 text-muted-foreground">{detail}</span>}
    </span>
    {detail && <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />}
  </a>
}

function nextStep(traces: TraceSummary[]) {
  const plan = traces.find(t => t.changeKind && !t.reviewedWith)
  if (plan?.changeKind) {
    const ready = plan.use === "regression"
    return {
      href: ready ? at("regression", "case-" + plan.id) : at("eval", plan.id),
      title: "Planned change · " + changeKinds[plan.changeKind],
      detail: plan.name + " · " + plan.version,
      action: ready ? "Verify change" : "Review change"
    }
  }
  const current = nextCase(traces)
  if (current && taskOutcome(current) === "fail") return {
    href: cycleLink("diagnose", current.id), title: "Investigate a failed answer",
    detail: current.name + " · " + current.version, action: "Diagnose failure"
  }
  if (current && taskOutcome(current) === "unknown") return {
    href: at("eval", current.id), title: "Check an unverified task",
    detail: current.name + " · " + current.version, action: "Review evidence"
  }
  if (traces.some(t => t.use === "regression")) return {
    href: at("regression"), title: "Check for regressions", detail: "Compare answers on the same cases.", action: "Compare versions"
  }
  if (traces.some(t => t.use === "train")) return {
    href: at("examples"), title: "Review corrections", detail: "Choose examples for SFT or DPO.", action: "View examples"
  }
  if (traces.length) return {
    href: at("eval", traces[0].id), title: "Inspect the latest trace", detail: traces[0].name, action: "Open trace"
  }
}

export function HomePage({ research, project, onSample }: Props) {
  const windows = useNativeWindows()
  const { prefs } = usePreferences()
  const [mode, setMode] = useState<string>(prefs.homeMode)
  const { data: traces, problem } = useCall<TraceSummary[]>(project ? "traces" : null, { project, include_decisions: true })
  const sample = useAction()
  const assisted = !windows && mode === "agent"
  const empty = !project || traces?.length === 0
  const showHistory = prefs.showRecent && !assisted && !empty
  const [filter, setFilter] = useWorkspaceField("home.taskFilter", "All")
  const [expanded, setExpanded] = useState(false)
  const history = showHistory ? traces ?? [] : []
  const queues = {
    All: history,
    Failed: history.filter(t => taskOutcome(t) === "fail"),
    Unverified: history.filter(t => taskOutcome(t) === "unknown"),
    Planned: history.filter(t => t.changeKind && !t.reviewedWith),
  }
  const matching = queues[filter as keyof typeof queues]
  const recent = matching.slice(0, expanded ? 20 : 5)
  const next = prefs.showRecent && nextStep(traces ?? [])
  const investigate = () => sample.run(async () => {
    const { folder } = await call<Project>("make_project", { name: "Refund example " + crypto.randomUUID().slice(0, 6) })
    await call("example_traces", { project: folder })
    const examples = await call<TraceSummary[]>("traces", { project: folder })
    onSample(folder, examples.find(t => t.name === "RF-018" && t.version === "1.7")?.id)
  })
  const compact = !!history.length || assisted
  return <div className="mx-auto grid min-h-[calc(100dvh-var(--bar-height)-5rem)] w-full max-w-[42rem] grid-cols-1 content-center gap-5 pb-[5vh]">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-xl font-semibold tracking-tight">{windows ? "Bluefold for Windows" : "Bluefold"}</h1>
      {!windows && <SegmentedControl aria-label="Work mode" value={mode} onValueChange={setMode}>
        <SegmentedControlItem value="manual">Manual</SegmentedControlItem>
        <SegmentedControlItem value="agent">Agent</SegmentedControlItem>
      </SegmentedControl>}
    </header>
    {assisted && <Assistant project={project} traces={traces ?? []} research={research} />}
    {next ? <section aria-label="Next step" className="flex min-w-0 flex-wrap items-center justify-between gap-3 rounded-lg border bg-muted/25 px-4 py-3">
      <div className="min-w-0 flex-1 basis-52">
        <h2 className="text-sm font-medium">{next.title}</h2>
        <p className="mt-1 text-xm break-words text-muted-foreground">{next.detail}</p>
      </div>
      <Button variant={assisted ? "outline" : "default"} asChild><a href={next.href}>{next.action}<ArrowRight aria-hidden="true" /></a></Button>
    </section> : empty && !problem && <section className="flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0 flex-1 basis-64">
        <h2 className="text-sm font-medium">Investigate a failed agent run</h2>
        <p className="mt-1 text-xm leading-5 text-pretty text-muted-foreground">Find a refund error and test a fix on 8 cases offline.</p>
      </div>
      <Button variant={assisted ? "outline" : "default"} loading={sample.going} onClick={investigate}>Open sample project</Button>
    </section>}
    <ProblemNote problem={problem ?? sample.problem} />
    {!!history.length && <section aria-label="Recent activity" className="grid min-w-0 grid-cols-1">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <h2 className="text-xm font-medium">Recent activity</h2>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Filter recent cases">
          {Object.entries(queues).map(([name, rows]) => <Button key={name} size="xs" variant="ghost"
            aria-pressed={filter === name} onClick={() => { setFilter(name); setExpanded(false) }}>
            {name}<span className="text-muted-foreground tabular-nums">{rows.length}</span>
          </Button>)}
        </div>
      </div>
      {!recent.length && <p role="status" className="py-3 text-xm text-muted-foreground">No {filter.toLowerCase()} cases in this project.</p>}
      {recent.map(t => <a key={t.id} href={at("eval", t.id)} className={row}>
        <ChartNoAxesCombined className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{t.name}<span className="ml-1 text-muted-foreground">{t.version}</span></span>
        <span className="shrink-0 text-xs"><StatusBadge task value={taskOutcome(t)} /></span>
        <time className="w-20 shrink-0 text-right text-xs text-muted-foreground tabular-nums" dateTime={t.createdAt} title={new Date(t.createdAt).toLocaleString("en")}>{ago(t.createdAt)}</time>
      </a>)}
      {matching.length > 5 && <div className="mt-2 flex items-center justify-between gap-2">
        <Button size="xs" variant="ghost" onClick={() => setExpanded(!expanded)}>{expanded ? "Show fewer" : "Show more cases"}</Button>
        <Button asChild size="xs" variant="ghost"><a href={at("eval")}>Open monitor<ArrowRight /></a></Button>
      </div>}
    </section>}
    <section className="border-t border-border pt-4" aria-label="Use your own data">
      {!compact && <h2 className="mb-1 text-xs font-medium text-muted-foreground">Use your own data</h2>}
      <div className={compact ? "flex flex-wrap gap-x-6 text-muted-foreground" : "grid gap-x-7 gap-y-1 sm:grid-cols-2"}>
        {!assisted && <Launch icon={ListChecks} page="baseline" title="Import agent results" detail={compact ? undefined : "Check a JSONL file against expected answers."} />}
        {!windows && <Launch icon={CodeXml} page="code" title="Edit code with an agent" detail={compact ? undefined : "Open a source folder and review changes before writing them."} />}
        <Launch icon={Plug} page="connect" title="Connect an agent" detail={compact ? undefined : "Detect your app, receive traces or inspect coding sessions."} />
        <Launch icon={Radio} page="live" title="Follow a live log" detail={compact ? undefined : "Watch steps and tool calls as they happen."} />
        <Launch icon={Upload} page="import" title="Import a trace" detail={compact ? undefined : "Review tool calls, timing and errors in a runtime log."} />
      </div>
    </section>
    {windows && <p className="text-xm text-muted-foreground">For training and agent reviews, choose Bluefold → Restart with WSL 2 in the desktop app.</p>}
  </div>
}

export function TrainingHome({ project, runs }: { project: string | null; runs?: Run[] }) {
  const windows = useNativeWindows()
  const { prefs } = usePreferences()
  const [filter, setFilter] = useWorkspaceField("training.homeFilter", "Recent")
  const all = prefs.showRecent ? [...(runs ?? [])].reverse() : []
  const running = all.filter(r => going(r.state))
  const active = running[0]
  const recent = (filter === "In progress" ? running : all).slice(0, 5)
  const target = active ? at("runs", active.run) : at(windows ? "prepare" : project ? "new" : "runs")
  return <div className="mx-auto grid min-h-[calc(100dvh-var(--bar-height)-5rem)] w-full max-w-[42rem] grid-cols-1 content-center gap-5 pb-[5vh]">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h1 className="text-xl font-semibold tracking-tight">Post-training</h1>
      <Button asChild><a href={target}>{active ? "Follow run" : windows ? "Prepare data" : project ? "New run" : "Set up training"}<ArrowRight /></a></Button>
    </header>
    {!!all.length && <section className="grid min-w-0 grid-cols-1">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <h2 className="text-xm font-medium">Recent runs</h2>
        <SegmentedControl aria-label="Run activity" value={filter} onValueChange={setFilter}>
          <SegmentedControlItem value="Recent">Recent</SegmentedControlItem>
          <SegmentedControlItem value="In progress">In progress · {running.length}</SegmentedControlItem>
        </SegmentedControl>
      </div>
      {!recent.length && <p role="status" className="py-3 text-xm text-muted-foreground">No runs in progress.</p>}
      {recent.map(run => <a key={run.run} href={at("runs", run.run)} className={row}>
        <Layers className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{run.run}<span className="ml-2 text-muted-foreground">{run.method?.toUpperCase() ?? "Imported log"}</span></span>
        <RunBadge state={run.state} />
        <time className="shrink-0 text-right text-xs text-muted-foreground tabular-nums" dateTime={run.createdAt}>{ago(run.createdAt)}</time>
      </a>)}
    </section>}
    <section className="grid gap-1 border-t border-border pt-4">
      <Launch icon={Activity} page="watch" title="Analyze training" detail="Inspect a log, follow live metrics or replay a sample run." />
      <Launch icon={Database} page="examples" title="Use corrected answers" detail="Turn reviewed agent labels into training examples." />
      {!windows && <Launch icon={Route} page="improve" title="Plan training runs" detail="Use your own agent or choose a fixed workflow." />}
      <Launch icon={ListChecks} page="compare" title="Compare evaluations" detail="Check the same tasks before and after training." />
    </section>
    {windows && <p className="text-xm text-muted-foreground">Use WSL 2 to run training. You can prepare data and review results here.</p>}
  </div>
}
