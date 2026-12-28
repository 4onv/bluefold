import { useEffect, useState } from "react"
import { ChevronRight, RefreshCw } from "lucide-react"
import { useCall, type Questions, type Spent } from "@/api"
import { Button } from "@/components/ui/button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { cn } from "@/lib/utils"
import { ago, count, uses } from "@/lib/words"
import { named, PlanUsage, unread } from "@/parts/agent-choice"
import { agentLabel, readyAgent, useAgentChoice } from "@/parts/agent-switcher"
import { usd } from "@/parts/benchmark-results"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Counts = { count: number; tokenCount: number; totalTokens: number | null; costCount: number; totalCostUsd: number | null }
type Overview = { cachedAgents: string[]; project: { traces: Counts; inference: Counts } | null }

const hint = "text-xs leading-5 text-muted-foreground"
const numeric = "text-right tabular-nums"
const source = "min-w-0 pl-0 whitespace-normal [overflow-wrap:anywhere]"

/** Opening Usage only reads local snapshots. Discovery and provider refresh each need an explicit action. */
function Plans({ cached }: { cached: string[] }) {
  const { agents, discover, looking, error, readings, preference, peek, read } = useAgentChoice()
  useEffect(() => { for (const id of cached) void peek(id) }, [cached, peek])
  const ready = agents?.filter(a => a.kind === "program" && readyAgent(a)) ?? []
  const ids = Array.from(new Set([...cached, ...ready.map(a => a.id)]))
  return <section className="grid min-w-0 gap-2">
    <SectionHeader title="Plan limits" inlineDescription description="Across all apps using these accounts." actions={
      <Button variant="ghost" size="sm" asChild><a href={at("agents")}>Manage agents<ChevronRight aria-hidden="true" /></a></Button>
    } />
    {!ids.length ? <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
      <p className={hint}>{agents ? "No signed-in programs found." : "No saved limits yet. Find agents by checking installed programs and configured servers."}</p>
      <Button size="sm" variant="outline" loading={looking} onClick={() => discover(true)}>Find agents</Button>
    </div> :
      <ul className={cn("grid min-w-0 gap-x-10 gap-y-4", ids.length > 1 && "md:grid-cols-2")}>
        {ids.map(id => {
          const agent = ready.find(a => a.id === id)?.name ?? agentLabel(id)
          const reading = readings[id] ?? unread
          const refresh = () => void read(id, "usage")
          return <li key={id} className="min-w-0 border-t border-border pt-2" aria-label={agent}>
            {reading.data || reading.problem || reading.asking
              ? <PlanUsage agent={agent} reading={reading} model={preference?.earlier[id]?.model ?? null} onAgain={refresh} columns={ids.length === 1} showAgent />
              : <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xm font-medium">{agent}</h3>
                <Button variant="ghost" size="sm" aria-label={`Check ${agent} usage`} onClick={refresh}><RefreshCw aria-hidden="true" />Check usage</Button>
              </div>}
          </li>
        })}
      </ul>}
    <ProblemNote problem={error} />
  </section>
}

function Total({ value, reported, total }: { value: string | null; reported: number; total: number }) {
  return value === null ? <span className={hint}>Not reported</span> : <>
    {value}
    {reported < total && <span className={cn("block", hint)}>From {reported.toLocaleString("en")} of {total.toLocaleString("en")}</span>}
  </>
}

function Workload({ name, unit, data }: { name: string; unit: string; data: Counts }) {
  return <TableRow>
    <TableCell className={source}>{name}<span className={cn("block sm:hidden", hint)}>{count(data.count, unit)}</span></TableCell>
    <TableCell className={cn("hidden sm:table-cell", numeric)}>{count(data.count, unit)}</TableCell>
    <TableCell className={numeric}><Total value={data.totalTokens?.toLocaleString("en") ?? null} reported={data.tokenCount} total={data.count} /></TableCell>
    <TableCell className={cn("pr-0", numeric)}><Total value={data.totalCostUsd === null ? null : usd(data.totalCostUsd)} reported={data.costCount} total={data.count} /></TableCell>
  </TableRow>
}

function ProjectUsage({ project }: Pick<Overview, "project">) {
  return <section className="grid min-w-0 gap-2">
    <SectionHeader title="This project" inlineDescription description="All saved records" />
    {!project ? <p className={hint}>Open a project to see trace and inference costs.</p>
      : !project.traces.count && !project.inference.count ? <p className={hint}>No measured traces or inference requests yet.</p>
      : <>
        <Table aria-label="Project usage" className="text-xm">
          <TableHeader><TableRow>
            <TableHead className="pl-0">Source</TableHead>
            <TableHead className="hidden text-right sm:table-cell">Records</TableHead>
            <TableHead className="text-right">Tokens</TableHead>
            <TableHead className="pr-0 text-right">Cost (USD)</TableHead>
          </TableRow></TableHeader>
          <TableBody>
            {!!project.traces.count && <Workload name="Agent traces" unit="trace" data={project.traces} />}
            {!!project.inference.count && <Workload name="Inference benchmarks" unit="request" data={project.inference} />}
          </TableBody>
        </Table>
        <p className={hint}>Trace totals exclude examples and prompt trials. Benchmark costs use configured rates and exclude warm-ups.</p>
      </>}
  </section>
}

function RequestTotals({ spent }: { spent: Spent }) {
  const reported = spent.questions - spent.uncounted
  return <>
    <TableCell className={numeric}>{spent.questions.toLocaleString("en")}</TableCell>
    <TableCell className={cn("pr-0", numeric)}>
      <Total value={reported ? (spent.inputTokens + spent.outputTokens).toLocaleString("en") : null} reported={reported} total={spent.questions} />
    </TableCell>
  </>
}

/** Assistant history is scoped to this device and time range, independently of the selected project. */
function Requests() {
  const { readings } = useAgentChoice()
  const [days, setDays] = useState(30)
  const { data, problem } = useCall<Questions>("agent_questions", { days })
  const total = data?.agents.reduce((s, a) => ({
    questions: s.questions + a.questions, uncounted: s.uncounted + a.uncounted,
    inputTokens: s.inputTokens + a.inputTokens, outputTokens: s.outputTokens + a.outputTokens,
  }), { questions: 0, uncounted: 0, inputTokens: 0, outputTokens: 0 })
  return <section className="grid min-w-0 gap-2">
    <SectionHeader title="Requests from Bluefold" inlineDescription description="All projects on this computer" actions={
      <SegmentedControl aria-label="Request history" value={String(days)} onValueChange={v => setDays(Number(v))}>
        {[7, 30, 90].map(n => <SegmentedControlItem key={n} value={String(n)}>{n} days</SegmentedControlItem>)}
      </SegmentedControl>
    } />
    {problem ? <ProblemNote problem={problem} /> : !data || !total ? <Spinner /> : !total.questions ? <p className={hint}>No agent requests in the last {days} days.</p> :
      <>
        <Table aria-label="Agent requests" className="text-xm">
          <TableHeader><TableRow>
            <TableHead className="pl-0">Agent</TableHead>
            <TableHead className="hidden sm:table-cell">Model</TableHead>
            <TableHead className="text-right">Requests</TableHead>
            <TableHead className="pr-0 text-right whitespace-normal">Reported tokens</TableHead>
          </TableRow></TableHeader>
          <TableBody>
            {data.agents.flatMap(a => a.models.map(m => {
              const model = named({ model: m.model, effort: null }, readings[a.agent]?.data?.models).model ?? "Default model"
              return <TableRow key={JSON.stringify([a.agent, m.model])}>
                <TableCell className={source}>{a.name}<span className={cn("block sm:hidden", hint)}>{model}</span></TableCell>
                <TableCell className="hidden whitespace-normal text-muted-foreground [overflow-wrap:anywhere] sm:table-cell">{model}</TableCell>
                <RequestTotals spent={m} />
              </TableRow>
            }))}
            {(data.agents.length > 1 || data.agents[0]?.models.length > 1) && <TableRow className="font-medium">
              <TableCell className="pl-0">Total</TableCell><TableCell className="hidden sm:table-cell" />
              <RequestTotals spent={total} />
            </TableRow>}
          </TableBody>
        </Table>
        <details className="text-xm">
          <summary className="w-fit cursor-pointer rounded-sm font-medium focus-ring">Request details</summary>
          {data.agents.map(a => <div key={a.agent} className="mt-3 grid min-w-0 gap-1 [overflow-wrap:anywhere]">
            <p className="font-medium">{a.name} <span className={cn(hint, "ml-1 font-normal")}>Last request {ago(a.lastAt)}</span></p>
            <p className={hint}>{a.uses.map(item => `${uses[item.use ?? "other"]} · ${item.questions.toLocaleString("en")}`).join(" / ")}</p>
            {a.models.map(m => <p key={JSON.stringify(m.model)} className="flex flex-wrap justify-between gap-x-3 text-xs leading-5">
              <span>{m.model ?? "Default model"}</span>
              <span className="text-muted-foreground tabular-nums">{m.uncounted === m.questions ? "Not reported" :
                `${m.inputTokens.toLocaleString("en")} in · ${m.outputTokens.toLocaleString("en")} out`}</span>
            </p>)}
          </div>)}
        </details>
        <p className={hint}>Only tokens reported by agents are included. Bluefold does not track charges for these requests.</p>
      </>}
  </section>
}

export function UsagePage({ project }: { project: string | null }) {
  const windows = useNativeWindows()
  const { data, problem } = useCall<Overview>("usage_overview", { project })
  return <div className="mx-auto grid min-w-0 max-w-workspace gap-6">
    <PageHeader title="Usage" />
    {windows ? <p className={hint}>Restart with WSL 2 to check subscription limits.</p> : <Plans cached={data?.cachedAgents ?? []} />}
    {problem ? <ProblemNote problem={problem} /> : data ? <ProjectUsage project={data.project} /> : <Spinner />}
    <Requests />
  </div>
}
