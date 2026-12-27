import { usePreferences } from "@/parts/preferences"
import { useState } from "react"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Assistant, type ResearchAction } from "@/parts/assistance"
import { ArrowUpRight, BookOpen, ChartNoAxesCombined, FolderOpen, FolderPlus, Layers, Plug, Upload, type LucideIcon } from "lucide-react"
import { call, going, useAction, useCall, type Project, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { ago } from "@/lib/words"
import { useAgentChoice } from "@/parts/agent-switcher"
import { ProblemNote } from "@/parts/state"
import { changeKinds, taskOutcome, type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Props = {
  research: ResearchAction
  project: string | null
  runs: Run[]
  onProject: (kind: "new" | "open") => void
  onSample: (folder: string, id?: string) => void
  desktop: boolean
  mac: boolean
}

const row = "-mx-2.5 flex min-w-0 items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xm focus-ring hover:bg-control-hover active:bg-control-pressed"

function Launch({ icon: Icon, page, title, detail, shortcut }: {
  icon: LucideIcon; page: string; title: string; detail?: string; shortcut?: string
}) {
  return <a href={at(page)} className={row}>
    <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
    <span className="grid flex-1 gap-0.5">{title}
      {detail && <span className="text-xs leading-4 text-muted-foreground">{detail}</span>}
    </span>
    {shortcut && <kbd className="font-sans text-xs text-muted-foreground">{shortcut}</kbd>}
  </a>
}

function nextStep(traces: TraceSummary[], runs: Run[], windows: boolean) {
  const running = runs.find(r => going(r.state))
  if (running) return { href: at("runs", running.run), title: "Follow training", detail: running.run, action: "View run" }
  const plan = traces.find(t => t.changeKind)
  if (plan?.changeKind) {
    const ready = plan.use === "regression"
    return {
      href: ready ? at("regression", "case-" + plan.id) : at("eval", plan.id),
      title: "Planned change · " + changeKinds[plan.changeKind],
      detail: plan.name + " · " + plan.version,
      action: ready ? "Verify change" : "Review change"
    }
  }
  const failure = traces.find(t => !t.answerOnly && taskOutcome(t) === "fail")
  if (failure) return {
    href: at("eval", failure.id), title: "Investigate a failed answer",
    detail: failure.name + " · " + failure.version, action: "Review trace"
  }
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

export function HomePage({ research, project, runs, onProject, onSample, desktop, mac }: Props) {
  const windows = useNativeWindows()
  const agent = useAgentChoice()
  const { prefs } = usePreferences()
  const [mode, setMode] = useState<string>(prefs.homeMode)
  const { data: traces, problem } = useCall<TraceSummary[]>(project ? "traces" : null, { project })
  const sample = useAction()
  const recent = [
    ...(traces ?? []).map(t => ({ icon: ChartNoAxesCombined, href: at("eval", t.id), name: t.name, detail: t.version, time: t.createdAt })),
    ...runs.map(r => ({ icon: Layers, href: at("runs", r.run), name: r.run, detail: r.state, time: r.createdAt })),
  ].sort((a, b) => Date.parse(b.time) - Date.parse(a.time)).slice(0, 5)
  const next = nextStep(traces ?? [], runs, windows)
  const shortcut = (key: number) => desktop ? (mac ? "⌘" : "Ctrl+") + key : undefined
  const investigate = () => sample.run(async () => {
    const { folder } = await call<Project>("make_project", { name: "Refund example " + crypto.randomUUID().slice(0, 6) })
    await call("example_traces", { project: folder })
    const examples = await call<TraceSummary[]>("traces", { project: folder })
    onSample(folder, examples.find(t => t.name === "RF-018" && t.version === "1.7")?.id)
  })
  return <div className="mx-auto grid min-h-[calc(100dvh-var(--bar-height)-5rem)] max-w-[46rem] content-center gap-5 pb-[5vh]">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="grid gap-1"><h1 className="text-[19px] font-semibold tracking-tight">{windows ? "Bluefold for Windows" : "Bluefold"}</h1>
      <p className="text-sm text-muted-foreground">An agent for AI engineers and researchers.</p></div>
      {!windows && <SegmentedControl aria-label="Work mode" value={mode} onValueChange={setMode}>
        <SegmentedControlItem value="manual">Manual</SegmentedControlItem>
        <SegmentedControlItem value="agent">Agent</SegmentedControlItem>
      </SegmentedControl>}
    </div>
    {mode === "agent" && !windows ? <>
      <div className="border-t border-border pt-2">
        <Launch icon={Plug} page="connect" title="Connect an agent" detail="Bring in local Codex or Claude Code sessions for review." />
      </div>
      <Assistant project={project} traces={traces ?? []} research={research} />
    </> :
    <div className="grid min-w-0 gap-6 border-t border-border pt-5 sm:grid-cols-2 sm:gap-9">
      <section className="grid min-w-0 content-start">
        <h2 className="mb-1 text-xs font-medium text-muted-foreground">Start</h2>
        <Launch icon={Plug} page="connect" title="Connect an agent" detail="Explore local Codex or Claude Code sessions." />
        <Launch icon={ChartNoAxesCombined} page="eval" title="Evaluate an agent" detail="Compare versions on the same cases." shortcut={shortcut(1)} />
        <Launch icon={Layers} page="runs" title={windows ? "Prepare a training run" : "Train a model"} detail={windows ? "Prepare data and compare results." : "Fine-tune and test on held-out cases."} shortcut={shortcut(2)} />
        <Launch icon={BookOpen} page="research" title="Find research papers" detail="Read papers and plan an experiment." shortcut={shortcut(3)} />
      </section>
      <section className="grid min-w-0 content-start border-t border-border pt-4 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-8">
        {prefs.showRecent && recent.length ? <>
          <h2 className="mb-1 text-xs font-medium text-muted-foreground">Recent activity</h2>
          {recent.map(({ icon: Icon, href, name, detail, time }) => <a key={href} href={href} className={row}>
            <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="min-w-0 truncate">{name} <span className="ml-1 text-muted-foreground">{detail}</span></span>
            <time className="ml-auto shrink-0 text-xs text-muted-foreground tabular-nums" dateTime={time} title={new Date(time).toLocaleString("en")}>{ago(time)}</time>
          </a>)}
          <div className="mt-2 flex flex-wrap gap-x-4 text-xs text-muted-foreground">
            <button className="rounded-sm py-1 focus-ring hover:text-foreground" onClick={() => onProject("new")}>New project…</button>
            <button className="rounded-sm py-1 focus-ring hover:text-foreground" onClick={() => onProject("open")}>Open folder…</button>
          </div>
        </> : <>
          <h2 className="mb-1 text-xs font-medium text-muted-foreground">Projects</h2>
          <button className={row} onClick={() => onProject("new")}><FolderPlus className="size-4 text-muted-foreground" aria-hidden="true" />New project…</button>
          <button className={row} onClick={() => onProject("open")}><FolderOpen className="size-4 text-muted-foreground" aria-hidden="true" />Open folder…</button>
          <Launch icon={Upload} page="import" title="Import a trace…" />
          {!windows && <p className="mt-3 break-words text-xs leading-5 text-muted-foreground">
            {agent.preference && !agent.stale ? "Work manually or ask " + agent.title + " to review abstracts, diagnose failures or plan training." :
              <>Work manually or <a href={at("agents")} className="underline underline-offset-2 focus-ring">choose an assistant</a> to review abstracts, diagnose failures or plan training.</>}
          </p>}
        </>}
      </section>
    </div>
    }
    <ProblemNote problem={problem ?? sample.problem} />
    {((prefs.showRecent && next) || (!recent.length && !problem && (!project || traces))) && <section className="flex min-w-0 flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
      <div className="min-w-0 flex-1 basis-52">
        <h2 className="text-xm font-medium">{next?.title ?? "Why did the refund agent fail?"}</h2>
        <p className="mt-0.5 text-xs leading-5 break-words text-muted-foreground">{next?.detail ?? "Open the sample, then choose Try a fix to test eight cases offline."}</p>
      </div>
      {next ? <Button variant="outline" size="sm" asChild><a href={next.href}>{next.action}<ArrowUpRight aria-hidden="true" /></a></Button>
        : <Button size="sm" variant="outline" loading={sample.going} onClick={investigate}>Open sample project</Button>}
    </section>}
    {windows && <p className="text-xm text-muted-foreground">For training and agent reviews, choose Bluefold → Restart with WSL 2 in the desktop app.</p>}
  </div>
}
