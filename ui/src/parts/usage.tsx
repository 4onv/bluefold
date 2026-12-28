import { useEffect, useRef, useState } from "react"
import { ChevronLeft, ChevronRight, RotateCw } from "lucide-react"
import { useCall, type Questions, type Spent } from "@/api"
import { Button } from "@/components/ui/button"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { ago, count, moment, uses } from "@/lib/words"
import { named, PlanLimits, unread, useNow } from "@/parts/agent-choice"
import { agentLabel, readyAgent, useAgentChoice } from "@/parts/agent-switcher"
import { usd } from "@/parts/benchmark-results"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"

type Counts = { count: number; tokenCount: number; totalTokens: number | null; costCount: number; totalCostUsd: number | null }
type Overview = { cachedAgents: string[]; project: { traces: Counts; inference: Counts } | null }
const hint = "text-xs leading-4 text-muted-foreground"
const line = "flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 tabular-nums"
const format = (n: number) => n.toLocaleString("en")

/** Read only the selected local snapshot. Switching accounts here never changes the task or default. */
function Limits() {
  const { agents, discover, looking, error, readings, preference, peek, read } = useAgentChoice()
  const { data, problem } = useCall<Overview>("usage_overview", { project: null })
  const [selected, select] = useState<string>()
  const now = useNow()
  const ready = agents?.filter(a => a.kind === "program" && readyAgent(a)) ?? []
  const ids = Array.from(new Set([...(data?.cachedAgents ?? []), ...ready.map(a => a.id)]))
  const id = [selected, preference?.agent].find(v => v && ids.includes(v)) ?? ids[0]
  useEffect(() => { if (id) void peek(id) }, [id, peek])
  if (problem) return <ProblemNote problem={problem} />
  if (!data) return <Spinner />
  if (!id) return <>
    <div className={line}>
      <span className={hint}>{agents ? "No signed-in agents" : "No saved limits"}</span>
      <Button size="xs" variant="ghost" loading={looking} onClick={() => discover(true)}>Find agents</Button>
    </div>
    <ProblemNote problem={error} />
  </>
  const name = (key: string) => ready.find(a => a.id === key)?.name ?? agentLabel(key)
  const { data: choices, asking, problem: issue } = readings[id] ?? unread
  return <>
    <div className="flex min-w-0 items-center gap-1">
      {ids.length === 1 ? <span className="truncate font-medium">{name(id)}</span> :
        <Select value={id} onValueChange={select}>
          <SelectTrigger size="sm" aria-label="Usage account" className="-ml-1.5 h-6 min-w-0 border-none bg-transparent px-1.5 text-xm"><SelectValue /></SelectTrigger>
          <SelectContent>{ids.map(key => <SelectItem key={key} value={key}>{name(key)}</SelectItem>)}</SelectContent>
        </Select>}
      <span className="ml-auto truncate text-xs text-muted-foreground" title={choices?.usage?.plan ?? undefined}>{choices?.usage?.plan}</span>
      <Button size="icon-xs" variant="ghost" className="-mr-1 text-muted-foreground" aria-label={`Refresh ${name(id)} usage`}
        title="Refresh usage" loading={asking} onClick={() => void read(id, "usage")}><RotateCw aria-hidden="true" /></Button>
    </div>
    {choices && <PlanLimits choices={choices} model={preference?.earlier[id]?.model ?? null} now={now} />}
    {issue ? <p role="status" className={hint}>{issue.message}</p> :
      <p className={hint} title={choices?.usageAt ? moment(choices.usageAt) : undefined}>
        {asking ? "Updating…" : choices?.usageAt ? `Updated ${ago(choices.usageAt, now)}` : "Refresh to check account limits."}
      </p>}
  </>
}

function Total({ value, reported, total }: { value: string | null; reported: number; total: number }) {
  if (value === null) return <span className={hint}>Not reported</span>
  return <span>{value}{reported < total && <span className={hint}> · {format(reported)} of {format(total)}</span>}</span>
}

function Workload({ name, unit, data }: { name: string; unit: string; data: Counts }) {
  if (!data.count) return null
  return <section className="grid gap-1">
    <div className={line}><h3 className="font-medium">{name}</h3><span className={hint}>{count(data.count, unit)}</span></div>
    <div className={line}>Tokens<Total value={data.totalTokens === null ? null : format(data.totalTokens)} reported={data.tokenCount} total={data.count} /></div>
    <div className={line}>Cost (USD)<Total value={data.totalCostUsd === null ? null : usd(data.totalCostUsd)} reported={data.costCount} total={data.count} /></div>
  </section>
}

function ProjectUsage({ project }: { project: string | null }) {
  const { data, problem } = useCall<Overview>(project ? "usage_overview" : null, { project })
  if (!project) return <p className={hint}>Open a project to see tokens and costs.</p>
  if (problem) return <ProblemNote problem={problem} />
  if (!data) return <Spinner />
  if (!data.project?.traces.count && !data.project?.inference.count) return <p className={hint}>No measured traces or inference requests yet.</p>
  return <>
    <Workload name="Agent traces" unit="trace" data={data.project.traces} />
    <Workload name="Inference" unit="request" data={data.project.inference} />
    <p className={hint}>Excludes sample traces, prompt trials and warm-ups. Inference costs use saved rates.</p>
  </>
}

function Tokens({ spent }: { spent: Spent }) {
  const reported = spent.questions - spent.uncounted
  return <div className={line}>Tokens<Total value={reported ? format(spent.inputTokens + spent.outputTokens) : null} reported={reported} total={spent.questions} /></div>
}

function Requests() {
  const { readings } = useAgentChoice()
  const [days, setDays] = useState(30)
  const { data, problem } = useCall<Questions>("agent_questions", { days })
  const total = data?.agents.reduce((s, a) => ({
    questions: s.questions + a.questions, uncounted: s.uncounted + a.uncounted,
    inputTokens: s.inputTokens + a.inputTokens, outputTokens: s.outputTokens + a.outputTokens,
  }), { questions: 0, uncounted: 0, inputTokens: 0, outputTokens: 0 })
  return <>
    <SegmentedControl aria-label="History range" value={String(days)} onValueChange={v => setDays(Number(v))}>
      {[7, 30, 90].map(n => <SegmentedControlItem key={n} value={String(n)}>{n} days</SegmentedControlItem>)}
    </SegmentedControl>
    {problem ? <ProblemNote problem={problem} /> : !data || !total ? <Spinner /> : !total.questions ? <p className={hint}>No agent requests in the last {days} days.</p> : <>
      <div className="grid gap-1">
        <div className={line}><strong className="font-medium">{count(total.questions, "request")}</strong><span className={hint}>All projects on this device</span></div>
        <Tokens spent={total} />
      </div>
      {data.agents.map(a => <details key={a.agent} className="min-w-0 [overflow-wrap:anywhere]">
        <summary className="cursor-pointer rounded-sm focus-ring">{a.name}<span className={hint}> · {count(a.questions, "request")}</span></summary>
        {a.models.map(m => <div key={JSON.stringify(m.model)} className="mt-2 grid gap-0.5">
          <span className="font-medium">{named({ model: m.model, effort: null }, readings[a.agent]?.data?.models).model ?? "Default model"}</span>
          <div className={line}>{count(m.questions, "request")}{m.uncounted < m.questions && <span className={hint}>{format(m.inputTokens)} in · {format(m.outputTokens)} out</span>}</div>
          <Tokens spent={m} />
        </div>)}
        <p className="mt-2 text-xs text-muted-foreground">{a.uses.map(item => `${uses[item.use ?? "other"]} · ${format(item.questions)}`).join(" / ")}</p>
        <p className={hint}>Last request {ago(a.lastAt)}</p>
      </details>)}
      <p className={hint}>Only reported tokens are counted. Charges aren’t tracked.</p>
    </>}
  </>
}

const views = ["Project usage", "Request history"] as const
export default function Usage({ project }: { project: string | null }) {
  const windows = useNativeWindows()
  const [view, setView] = useState<typeof views[number]>()
  const origin = useRef<HTMLButtonElement>(null)
  useEffect(() => { if (!view) origin.current?.focus() }, [view])
  return <div className="[overflow-wrap:anywhere]">
    <div hidden={!!view}>
      <div className="grid gap-2.5 px-2.5 pt-1.5 pb-3">
        {windows ? <p className={hint}>Restart with WSL 2 to check subscription limits.</p> : <Limits />}
      </div>
      <div className="flex flex-wrap justify-between border-t border-border pt-1">
        {views.map(label => <Button key={label} variant="ghost" size="sm" className="gap-1.5" onClick={e => { origin.current = e.currentTarget; setView(label) }}>
          {label}<ChevronRight aria-hidden="true" className="size-3.5 text-muted-foreground" />
        </Button>)}
      </div>
    </div>
    {view && <>
      <Button autoFocus size="sm" variant="ghost" aria-label="Back to usage" className="sticky top-0 w-full justify-start bg-popover hover:bg-muted" onClick={() => setView(undefined)}>
        <ChevronLeft aria-hidden="true" />{view}
      </Button>
      <div className="grid gap-3 p-2.5">{view === "Project usage" ? <ProjectUsage project={project} /> : <Requests />}</div>
    </>}
  </div>
}
