import { useState } from "react"
import { ChevronRight } from "lucide-react"
import { useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { count } from "@/lib/words"
import type { Report } from "@/parts/agent-scorecard"
import { ChangePlan } from "@/parts/change-plan"
import { cycleLink } from "@/parts/cycle"
import { ProblemNote } from "@/parts/state"
import { elapsed, StatusBadge, type Trace, type TraceSummary } from "@/parts/trace"
import { go } from "@/route"

type Proposal = {
  id: string; kind: "tools" | "context" | "prompt" | "workflow"
  metric: "cost" | "tokens" | "latency" | "correctness"; note: string; target: string
}
type Case = Pick<TraceSummary, "id" | "name" | "outcome" | "durationMs"> & {
  tokens: number | null; costUsd: number | null; toolCalls: number | null; toolErrors: number | null
}
const by = { tokens: "tokens", cost: "cost", duration: "duration", calls: "tool calls" }
export type EfficiencyReport = {
  cases: number; metrics: Omit<Report["before"], "withinBudget" | "budgetUnknown">
  failedTokens: number | null; failedTokenShare: number | null
  toolTraces: number; toolCalls: number; toolErrors: number | null; errorTraces: number
  rankedBy: keyof typeof by | null; top: Case[]; experiment: Proposal | null
}

function measurement(row: Case, metric: keyof typeof by) {
  if (metric === "tokens") return count(row.tokens!, "token")
  if (metric === "duration") return elapsed(row.durationMs)
  if (metric === "calls") return count(row.toolCalls!, "call")
  return row.costUsd! > 0 && row.costUsd! < .000001 ? "<$0.000001" :
    row.costUsd!.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 6 })
}

function Draft({ project, source, idea }: { project: string; source: TraceSummary; idea: Proposal }) {
  const [open, setOpen] = useState(false)
  const { data, problem } = useCall<Trace>(open ? "trace" : null, { project, id: source.id })
  const changed = data && (data.revision !== source.revision || data.changeKind || data.use !== "regression")
  return <div className="grid min-w-0 gap-2 [overflow-wrap:anywhere]">
    <p><span className="font-medium">Experiment for {source.name}</span> · {idea.note}</p>
    <Button className="justify-self-start" size="sm" variant="outline" loading={open && !data && !problem}
      onClick={() => setOpen(true)}>Review experiment</Button>
    <ProblemNote problem={problem} />
    {changed && <p role="status">This case changed. Reopen Evaluate before planning an experiment.</p>}
    {open && data && !changed && <ChangePlan project={project} trace={data} suggestion={{ ...idea, requestGoal: idea.metric !== "correctness" }}
      close={() => setOpen(false)} reload={() => go("cycle", "improve", source.id)} />}
  </div>
}

export function Efficiency({ project, rows, report }: { project: string; rows: TraceSummary[]; report: EfficiencyReport }) {
  const { metrics, failedTokens, failedTokenShare, toolCalls, toolErrors, errorTraces, rankedBy, top, experiment } = report
  const source = experiment && rows.find(row => row.id === experiment.id && !row.reviewedWith)
  if (!rankedBy) return null
  return <section aria-label="Efficiency" className="grid min-w-0 gap-2 text-xm">
    {(metrics.fail > 0 || toolCalls > 0) && <p className="text-muted-foreground leading-relaxed">
      {failedTokenShare != null && failedTokens != null && metrics.fail > 0 &&
        <>Failed tasks used <strong className="font-medium text-foreground">{failedTokens.toLocaleString("en")} of {metrics.totalTokens!.toLocaleString("en")} tokens ({(failedTokenShare * 100).toFixed(1)}%)</strong>. </>}
      {metrics.fail > 0 && failedTokenShare == null && metrics.tokenCount < report.cases && <>Token usage is incomplete. </>}
      {toolCalls > 0 && <>{count(toolCalls, "recorded tool call")} · {toolErrors == null ? "Error counts incomplete" :
        <>{count(toolErrors, "error")}{errorTraces > 0 && " across " + count(errorTraces, "task")}</>}. </>}
    </p>}
    <details className="group min-w-0">
      <summary className="flex w-fit cursor-pointer items-center gap-1 rounded-sm font-medium focus-ring">
        <ChevronRight aria-hidden className="size-3.5 group-open:rotate-90" />Highest usage by {by[rankedBy]}
      </summary>
      <div className="mt-2 grid min-w-0 gap-3">
        <p className="text-xs text-muted-foreground">Up to five measured tasks. Per-pass totals include failed attempts and require complete usage data and at least one pass.</p>
        <div className="divide-y divide-border border-y border-border">
          {top.map(row => <a key={row.id} href={cycleLink("diagnose", row.id)}
            className="flex min-w-0 items-center gap-3 px-1 py-2 tabular-nums focus-ring hover:bg-muted">
            <span className="min-w-0 flex-1 truncate">{row.name}</span>
            {!!row.toolErrors && <span className="hidden text-muted-foreground sm:block">{count(row.toolErrors, "tool error")}</span>}
            <span>{measurement(row, rankedBy)}</span>
            <span className="w-20"><StatusBadge value={row.outcome} task /></span>
          </a>)}
        </div>
        {source && experiment && <Draft key={source.id} project={project} source={source} idea={experiment} />}
      </div>
    </details>
  </section>
}
