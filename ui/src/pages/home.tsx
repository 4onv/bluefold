import { usePreferences } from "@/parts/preferences"
import { useState } from "react"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Assistant, type ResearchAction } from "@/parts/assistance"
import { Activity, ArrowRight, ChartNoAxesCombined, ChevronRight, Layers, ListChecks, Plug, Upload, type LucideIcon } from "lucide-react"
import { call, going, useAction, useCall, type Project, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { ago } from "@/lib/words"
import { cycleLink, nextCase } from "@/parts/cycle"
import { ProblemNote } from "@/parts/state"
import { changeKinds, StatusBadge, taskOutcome, type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Props = {
  research: ResearchAction
  project: string | null
  runs?: Run[]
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

function nextStep(traces: TraceSummary[], runs: Run[], windows: boolean) {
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
  const running = runs.find(r => going(r.state))
  if (running) return { href: at("runs", running.run), title: "Follow training", detail: running.run, action: "View run" }
  if (traces.some(t => t.use === "regression")) return {
    href: at("regression"), title: "Check for regressions", detail: "Compare answers on the same cases.", action: "Compare versions"
  }
  if (traces.some(t => t.use === "train")) return {
    href: at("examples"), title: "Review corrections", detail: "Choose examples for SFT or DPO.", action: "View examples"
  }
  if (!windows && runs.some(r => r.state === "finished" && r.practiceLossAfter != null)) return {
    href: at("improve"), title: "Plan the next run", detail: "Use a fixed plan or ask your own agent.", action: "Improve"
  }
  if (traces.length) return {
    href: at("eval", traces[0].id), title: "Inspect the latest trace", detail: traces[0].name, action: "Open trace"
  }
}

export function HomePage({ research, project, runs, onSample }: Props) {
  const windows = useNativeWindows()
  const { prefs } = usePreferences()
  const [mode, setMode] = useState<string>(prefs.homeMode)
  const { data: traces, problem } = useCall<TraceSummary[]>(project ? "traces" : null, { project, include_decisions: true })
  const sample = useAction()
  const assisted = !windows && mode === "agent"
  const empty = !project || (traces?.length === 0 && runs?.length === 0)
  const showHistory = prefs.showRecent && !assisted && !empty
  const recent = showHistory ? [
    ...(traces ?? []).map(t => ({ icon: ChartNoAxesCombined, href: at("eval", t.id), name: t.name, detail: t.version, outcome: taskOutcome(t), time: t.createdAt })),
    ...(runs ?? []).map(r => ({ icon: Layers, href: at("runs", r.run), name: r.run, detail: "", state: r.state, time: r.createdAt })),
  ].sort((a, b) => Date.parse(b.time) - Date.parse(a.time)).slice(0, 5) : []
  const next = prefs.showRecent && nextStep(traces ?? [], runs ?? [], windows)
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
      {recent.map(({ icon: Icon, href, name, detail, time, ...status }) => <a key={href} href={href} className={row}>
        <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{name} <span className="ml-1 text-muted-foreground">{detail}</span></span>
        <span className="shrink-0 text-xs text-muted-foreground">{"outcome" in status ? <StatusBadge task value={status.outcome} /> : status.state}</span>
        <time className="w-20 shrink-0 text-right text-xs text-muted-foreground tabular-nums" dateTime={time} title={new Date(time).toLocaleString("en")}>{ago(time)}</time>
      </a>)}
    </section>}
    <section className="border-t border-border pt-4" aria-label="Use your own data">
      {!compact && <h2 className="mb-1 text-xs font-medium text-muted-foreground">Use your own data</h2>}
      <div className={compact ? "flex flex-wrap gap-x-6 text-muted-foreground" : "grid gap-1"}>
        {!assisted && <Launch icon={ListChecks} page="baseline" title="Import agent results" detail={compact ? undefined : "Check a JSONL file against expected answers."} />}
        <Launch icon={Plug} page="connect" title="Connect an agent" detail={compact ? undefined : "Detect your app, receive traces or inspect coding sessions."} />
        <Launch icon={Activity} page="watch" title="Analyze training" detail={compact ? undefined : "Detect a training recipe, inspect metrics and plan a trial."} />
        <Launch icon={Upload} page="import" title="Import a trace" detail={compact ? undefined : "Review tool calls, timing and errors in a runtime log."} />
      </div>
    </section>
    {windows && <p className="text-xm text-muted-foreground">For training and agent reviews, choose Bluefold → Restart with WSL 2 in the desktop app.</p>}
  </div>
}
