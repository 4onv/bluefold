import type { ReactNode } from "react"
import { ArrowUpRight, ChevronRight } from "lucide-react"
import { useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { SectionHeader } from "@/components/ui/page-header"
import { Stat, StatLabel, StatValue } from "@/components/ui/stat"
import { count, number } from "@/lib/words"
import { cn } from "@/lib/utils"
import { ProblemNote } from "@/parts/state"
import { elapsed, type Finding, type TraceSummary } from "@/parts/trace"
import { at } from "@/route"

type Metrics = {
  pass: number; fail: number; unverified: number; runtimeErrors: number; answerOnly: number
  toolCalls: number; toolErrors: number; unknownTools: number
  elapsedCount: number; p95Ms: number | null
  tokenCount: number; totalTokens: number | null; tokensPerPass: number | null
  costCount: number; totalCostUsd: number | null; costPerPass: number | null
}
type Issue = Pick<Finding, "code" | "title"> & {
  cases: (Pick<Finding, "detail" | "nextCheck" | "steps"> & { id: string })[]
}
export type Comparison = { id: string; revision: number; code: string; detail: string; nextCheck: string }
type Open = (code: string, comparison?: Comparison) => void
type Pattern = { code: string; title: string; cases: { id: string; detail: string }[] }
type Report = { count: number; metrics: Metrics; findings: Issue[]; harness?: Pattern[] }

const usd = (v: number) => v > 0 && v < .0001 ? "<$0.0001" : v.toLocaleString("en", {
  style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 4
})

function Efficiency({ report, more }: { report: Report; more: boolean }) {
  const { metrics: m, count: n } = report
  const scored = m.pass + m.fail
  const stats = [
    ["Tasks passed", scored ? `${m.pass} / ${scored}` : "—", m.unverified ? `${m.unverified} unverified` : `${m.fail} failed`],
    ["Tool errors", m.toolCalls ? `${m.toolErrors} / ${m.toolCalls}` : "—", m.unknownTools ? `${m.unknownTools} unknown` : m.toolCalls ? count(m.toolCalls - m.toolErrors, "success", "successes") : "No calls recorded"],
    ["P95 duration", elapsed(m.p95Ms), `${m.elapsedCount} of ${n} timed`],
    ["Tokens per pass", m.tokensPerPass == null ? "—" : number(+m.tokensPerPass.toFixed(1)),
      m.totalTokens == null ? `${m.tokenCount} of ${n} reported` : `${number(m.totalTokens)} total`],
    ["Cost per pass", m.costPerPass == null ? "—" : usd(m.costPerPass),
      m.totalCostUsd == null ? `${m.costCount} of ${n} reported` : `${usd(m.totalCostUsd)} total`],
  ]
  return <section aria-label="Efficiency" className="grid min-w-0 gap-3 border-b border-border pt-1 pb-4">
    <div className="grid grid-cols-2 gap-x-3 gap-y-3 @lg:grid-cols-3 @2xl:grid-cols-5">
      {stats.map(([label, value, caption]) => <Stat key={label} className="min-w-0 gap-0.5">
        <StatLabel className="text-xs font-normal">{label}</StatLabel>
        <StatValue className="text-xl leading-7 tracking-tight [overflow-wrap:anywhere]">{value}</StatValue>
        <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{caption}</span>
      </Stat>)}
    </div>
    {more && <div className="grid gap-1.5 text-xm text-muted-foreground">
      <p>{count(n - m.answerOnly, "runtime trace")} · {count(m.runtimeErrors, "runtime error")} · {count(m.answerOnly, "answer-only record")}</p>
      <p>Passes count verified tasks only. A successful run can still fail the task. Tool errors are shown against all recorded calls. P95 uses timed records only.</p>
      <p>Per-pass figures divide usage across all selected records, including failures and unverified tasks, by verified passes. A dash means some measurements are missing or there are no passes. Costs come from reported USD amounts.</p>
      <p>High token use and long runtime require at least 5 measurements from the same source and version. Examples and answer-only records are grouped separately. The value must reach 3 times the positive median and at least 1,000 tokens or 1 second.</p>
    </div>}
  </section>
}

function Issues({ report, traces, open, onOpen }: {
  report: Report; traces: TraceSummary[]; open: string; onOpen: Open
}) {
  const byId = new Map(traces.map(t => [t.id, t]))
  const affected = new Set(report.findings.flatMap(f => f.cases.map(c => c.id)))
  return <section className="grid min-w-0 gap-1">
    <SectionHeader className="items-center" title="Needs attention" actions={
      <span className="text-xs text-muted-foreground">Local checks · {affected.size} of {report.count} flagged</span>
    } />
    {!affected.size && <p className="text-xm text-muted-foreground">No issues found in the recorded data.{report.metrics.unverified > 0 && " Label the expected and observed answers to check task success."}</p>}
    <ul className="grid min-w-0 gap-x-10 text-xm @2xl:grid-cols-2">
      {report.findings.map(({ code, title, cases }) => {
        const active = open === code
        return <li key={code} className={cn("min-w-0", active && "col-span-full")}>
          <button type="button" className="flex w-full items-center gap-2 rounded-sm py-1.5 text-left focus-ring hover:bg-muted/70"
            aria-expanded={active} onClick={() => onOpen(active ? "" : code)}>
            <ChevronRight aria-hidden className={cn("size-3.5 shrink-0 text-muted-foreground", active && "rotate-90")} />
            <span className="flex-1">{title}</span>
            <span className="text-xs text-muted-foreground tabular-nums">{count(cases.length, "trace")}</span>
          </button>
          {active && <div className="grid min-w-0 gap-1 pb-2 pl-6">
            <p className="text-muted-foreground">{cases[0].nextCheck}</p>
            {cases.map(c => {
              const t = byId.get(c.id)!
              return <a key={c.id} href={at("eval", c.id, "finding", code)}
                onClick={() => {
                  if (code === "token_outlier" || code === "duration_outlier")
                    onOpen(code, { id: t.id, revision: t.revision, code, detail: c.detail, nextCheck: c.nextCheck })
                }}
                className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 rounded-sm py-1 pr-1 focus-ring hover:bg-muted/70 @2xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)_auto]">
                <span className="truncate font-medium">{t.name} · {t.version}</span>
                <span className="row-start-2 text-muted-foreground @2xl:row-auto">{c.detail}</span>
                <span className="flex items-center gap-1 text-xs text-muted-foreground">
                  {c.steps.length ? (c.steps.length > 1 ? "Steps " : "Step ") + c.steps.map(i => i + 1).join(", ") : "View trace"}
                  <ArrowUpRight aria-hidden className="size-3.5" />
                </span>
              </a>
            })}
          </div>}
        </li>
      })}
    </ul>
  </section>
}

export function Insights({ project, traces, open, onOpen, measurements, children }: {
  project: string | null; traces: TraceSummary[]; open: string; onOpen: Open; measurements: boolean; children: ReactNode
}) {
  const selection = traces.slice(0, 100).map(({ id, revision }) => ({ id, revision }))
  const { data, problem, reload } = useCall<Report>(project && selection.length ? "monitor_insights" : null, { project, selection })
  return <>
    {problem ? <ProblemNote problem={problem}><Button variant="outline" size="sm" onClick={reload}>Retry</Button></ProblemNote>
      : data ? <>
        <Efficiency report={data} more={measurements} />
        <Issues report={data} traces={traces.slice(0, 100)} open={open} onOpen={onOpen} />
      </> : !!selection.length && <p role="status" className="text-xm text-muted-foreground">Checking traces locally…</p>}
    <section className="grid min-w-0 gap-2">
      <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3 gap-y-2">
        <h2 className="text-section font-semibold">Traces · {traces.length}</h2>
        {!!data?.harness?.length && <details className="min-w-0 text-xm open:basis-full">
          <summary className="w-fit cursor-pointer rounded-sm text-xs text-muted-foreground focus-ring hover:text-foreground">Harness diagnostics · {count(data.harness.length, "pattern")}</summary>
          <p className="mt-1 text-xs text-muted-foreground">Across the selected traces. Inspect each run before deciding whether the work was necessary.</p>
          {data.harness.map(group => <details key={group.code} className="mt-2 min-w-0">
            <summary className="w-fit cursor-pointer rounded-sm focus-ring">{group.title} · {count(group.cases.length, "trace")}</summary>
            <div className="mt-1 grid max-h-60 min-w-0 gap-1 overflow-auto">
              {group.cases.map(row => {
                const trace = selection.findIndex(item => item.id === row.id)
                if (trace < 0) return null
                return <a key={row.id} href={at("cycle", "diagnose", row.id)} className="grid min-w-0 gap-1 rounded-sm px-2 py-1.5 focus-ring hover:bg-muted">
                  <span className="truncate font-medium">{traces[trace].name} · {traces[trace].version}</span>
                  <span className="text-muted-foreground">{row.detail}</span>
                </a>
              })}
            </div>
          </details>)}
        </details>}
      </div>
      {children}
    </section>
  </>
}
