import { usePreferences } from "@/parts/preferences"
import { useState } from "react"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Assistant, type ResearchAction } from "@/parts/assistance"
import { Activity, ArrowRight, ChartNoAxesCombined, ChevronRight, Layers, ListChecks, Plug, Radio, Route, Upload, Database, type LucideIcon } from "lucide-react"
import { call, going, useAction, useCall, type Project, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { trainingStep } from "@/lib/training"
import { ago } from "@/lib/words"
import { cycleLink, nextCase } from "@/parts/cycle"
import { ProblemNote } from "@/parts/state"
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
    <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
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
  const recent = showHistory ? (traces ?? []).slice(0, 5) : []
  const next = prefs.showRecent && nextStep(traces ?? [])
  const investigate = () => sample.run(async () => {
    const { folder } = await call<Project>("make_project", { name: "Refund example " + crypto.randomUUID().slice(0, 6) })
    await call("example_traces", { project: folder })
    const examples = await call<TraceSummary[]>("traces", { project: folder })
    onSample(folder, examples.find(t => t.name === "RF-018" && t.version === "1.7")?.id)
  })
  const compact = !!recent.length || assisted
  return <div className="mx-auto grid min-h-[calc(100dvh-var(--bar-height)-5rem)] w-full max-w-[36rem] grid-cols-1 content-center gap-6 pb-[5vh]">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-xl font-semibold tracking-tight">{windows ? "Bluefold for Windows" : "Bluefold"}</h1>
      {!windows && <SegmentedControl aria-label="Work mode" value={mode} onValueChange={setMode}>
        <SegmentedControlItem value="manual">Manual</SegmentedControlItem>
        <SegmentedControlItem value="agent">Agent</SegmentedControlItem>
      </SegmentedControl>}
    </header>
    {assisted && <Assistant project={project} traces={traces ?? []} research={research} />}
    {next ? <section className="flex min-w-0 flex-wrap items-center justify-between gap-3">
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
    {!!recent.length && <section className="grid min-w-0 grid-cols-1 border-t border-border pt-4">
      <h2 className="mb-1 text-xs font-medium text-muted-foreground">Recent activity</h2>
      {recent.map(t => <a key={t.id} href={at("eval", t.id)} className={row}>
        <ChartNoAxesCombined className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{t.name}<span className="ml-1 text-muted-foreground">{t.version}</span></span>
        <span className="shrink-0 text-xs"><StatusBadge task value={taskOutcome(t)} /></span>
        <time className="w-20 shrink-0 text-right text-xs text-muted-foreground tabular-nums" dateTime={t.createdAt} title={new Date(t.createdAt).toLocaleString("en")}>{ago(t.createdAt)}</time>
      </a>)}
    </section>}
    <section className="border-t border-border pt-4" aria-label="Use your own data">
      {!compact && <h2 className="mb-1 text-xs font-medium text-muted-foreground">Use your own data</h2>}
      <div className={compact ? "flex flex-wrap gap-x-6 text-muted-foreground" : "grid gap-1"}>
        {!assisted && <Launch icon={ListChecks} page="baseline" title="Import agent results" detail={compact ? undefined : "Check a JSONL file against expected answers."} />}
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
  const visible = prefs.showRecent ? [...(runs ?? [])].reverse() : []
  const current = visible.find(r => going(r.state)) ?? visible[0]
  const action = current && trainingStep(current, visible, windows)
  const recent = visible.filter(r => r !== current).slice(0, 3)
  const target = at(windows ? "prepare" : project ? "new" : "runs")
  return <div className="mx-auto grid min-h-[calc(100dvh-var(--bar-height)-5rem)] w-full max-w-[38rem] grid-cols-1 content-center gap-5 pb-[5vh]">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h1 className="text-xl font-semibold tracking-tight">Post-training</h1>
      <Button variant={action ? "outline" : "default"} asChild><a href={target}>{windows ? "Prepare data" : project ? "New run" : "Set up training"}<ArrowRight /></a></Button>
    </header>
    {current && action ? <section className="grid min-w-0 grid-cols-1 gap-1.5 border-t border-border pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm font-medium">
          <a className="rounded-sm focus-ring hover:underline" href={at("runs", current.run)}>{current.run}</a>
          <span className="text-xs font-normal text-muted-foreground">{current.method?.toUpperCase() ?? "Imported log"} · {current.state}
            {current.answers?.practice?.matches != null && " · " + current.answers.practice.matches + "/" + current.answers.practice.rows + " on practice"}</span>
        </h2>
        <Button size="sm" asChild><a href={action.href}>{action.title}<ArrowRight /></a></Button>
      </div>
      <p className="text-xm text-muted-foreground">{action.detail}</p>
      {!!recent.length && <h2 className="mt-3 text-xs font-medium text-muted-foreground">Recent runs</h2>}
      {recent.map(run => <a key={run.run} href={at("runs", run.run)} className={row + " py-1"}>
        <Layers className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{run.run}<span className="ml-2 text-muted-foreground">{run.method?.toUpperCase() ?? "Imported log"}</span></span>
        <span className="text-xs text-muted-foreground tabular-nums">{run.answers?.practice?.matches != null ? run.answers.practice.matches + "/" + run.answers.practice.rows + " matched" : run.state}</span>
        <time className="shrink-0 text-right text-xs text-muted-foreground tabular-nums" dateTime={run.createdAt}>{ago(run.createdAt)}</time>
      </a>)}
    </section> : <div className="grid justify-items-start gap-1 text-xm">
      <p className="text-muted-foreground">Check training data, tune a model and compare its answers on the same practice questions.</p>
      <a href={at("watch", "example", "sft")} className="rounded-sm underline underline-offset-2 focus-ring">Explore an SFT example</a>
    </div>}
    <section className="grid gap-1 border-t border-border pt-4">
      <Launch icon={Activity} page="watch" title="Analyze training" detail="Inspect a log, follow live metrics or replay a sample run." />
      <Launch icon={Database} page="examples" title="Use corrected answers" detail="Turn reviewed agent labels into training examples." />
      {!windows && <Launch icon={Route} page="improve" title="Plan training runs" detail="Use your own agent or choose a fixed workflow." />}
      <Launch icon={ListChecks} page="compare" title="Compare evaluations" detail="Compare two evaluation files on the same tasks." />
    </section>
    {windows && <p className="text-xm text-muted-foreground">Use WSL 2 to run training. You can prepare data and review results here.</p>}
  </div>
}
