import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ComparisonCounts, type EvidenceCounts, type PairEvidence } from "@/parts/verification-evidence"
import type { SuiteGoal } from "@/parts/suite-goal"
import { elapsed, type TraceSummary } from "@/parts/trace"

type Checked = TraceSummary & { checked?: TraceSummary["outcome"]; budget?: TraceSummary["outcome"] }
export type Pair = PairEvidence & {
  name: string; before: Checked | null; after: Checked | null; change: "regressed" | "fixed" | "same" | "changed" | "missing" | "unknown"
  harnessComparison?: Partial<Record<"afterSuccess" | "retries" | "failedRetries" | "peakInput" | "childTokens", [number, number]>>
}
type Metrics = {
  pass: number; fail: number; unverified: number; externalChecks: number
  elapsedCount: number; tokenCount: number; costCount: number
  p95Ms: number | null; totalTokens: number | null; tokensPerPass: number | null
  totalCostUsd: number | null; costPerPass: number | null; withinBudget: number; budgetUnknown: number
}
type Efficiency = { before: Metrics; after: Metrics; beforeAttempts: number; afterAttempts: number; regressed: number }
export type Report = EvidenceCounts & {
  before: Metrics; after: Metrics; cases: number; excluded: number; unknown: number
  fixed: number; regressed: number; unchanged: number; rows: Pair[]
  stamp: string; limits: Limits; goal?: SuiteGoal
  efficiency?: Efficiency
  checkGaps?: number
  evidence?: {
    status: "blocked" | "incomplete" | "review"
    reasons: string[]
    repeats?: { attempts: number; selected: number; passed: number; total: number }
  }
}
type SavedMetrics = Pick<Metrics, "pass" | "withinBudget" | "budgetUnknown" | "tokensPerPass" | "costPerPass" | "p95Ms" | "elapsedCount">
export type SuiteResult = EvidenceCounts & Pick<Report, "cases" | "excluded" | "unknown" | "fixed" | "regressed" | "limits" | "goal" | "checkGaps" | "evidence" | "efficiency"> & {
  before: SavedMetrics; after: SavedMetrics
}
export type Limits = { deadline_ms: number | null; budget_usd: number | null; require_checks: boolean }
export const noLimits: Limits = { deadline_ms: null, budget_usd: null, require_checks: false }

export function ScoringRules({ limits, onApply, changed, setChanged }: {
  limits: Limits; onApply: (limits: Limits) => void; changed: boolean; setChanged: (value: boolean) => void
}) {
  const active = [
    limits.deadline_ms != null && elapsed(limits.deadline_ms),
    limits.budget_usd != null && "$" + limits.budget_usd,
    limits.require_checks && "External checks required",
  ].filter(Boolean)
  return <details className="min-w-0 text-xm">
    <summary className="w-fit cursor-pointer rounded-sm text-muted-foreground focus-ring hover:text-foreground">
      <span>Scoring rules</span>
      {!!active.length && <span className="text-foreground"> · {active.join(" · ")}</span>}
      {changed && <span className="text-warning"> · Unapplied edits</span>}
    </summary>
    <form className="mt-3 flex flex-wrap items-end gap-x-5 gap-y-3" onChange={() => setChanged(true)}
      onReset={() => { onApply(noLimits); setChanged(false) }} onSubmit={e => {
        e.preventDefault()
        const fields = new FormData(e.currentTarget)
        const seconds = fields.get("seconds")
        const usd = fields.get("usd")
        onApply({ deadline_ms: seconds ? Number(seconds) * 1000 : null, budget_usd: usd ? Number(usd) : null, require_checks: fields.has("checks") })
        setChanged(false)
      }}>
      <label className="grid gap-1.5">Deadline (s)
        <Input name="seconds" type="number" min="0" step="any" max="9007199254740" placeholder="No limit" className="w-28" size="sm" />
      </label>
      <label className="grid gap-1.5">Cost cap (USD)
        <Input name="usd" type="number" min="0" step="any" max="9007199254740991" placeholder="No limit" className="w-28" size="sm" />
      </label>
      <label className="flex h-control-md items-center gap-2"><input name="checks" type="checkbox" />Require external checks</label>
      <div className="flex gap-2">
        <Button type="submit" variant="outline" disabled={!changed}>Apply</Button>
        {(changed || !!active.length) &&
          <Button type="reset" variant="ghost">Reset</Button>}
      </div>
    </form>
  </details>
}

const usd = (n: number | null) => n == null ? "—" : n > 0 && n < .000001 ? "<$0.000001" :
  n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 6 })
const amount = (n: number | null) => n == null ? "—" : n.toLocaleString("en", { maximumFractionDigits: 1 })

export function repeatedWorkflow(report: Pick<SuiteResult, "efficiency" | "evidence"> & { rows?: Pair[] }) {
  return !!(report.efficiency || report.evidence?.repeats ||
    report.rows?.some(p => (p.before?.workflowAttempts ?? 1) > 1 || (p.after?.workflowAttempts ?? 1) > 1))
}

export function efficiencyValues(s: Metrics) {
  const total = s.pass + s.fail + s.unverified
  const complete = total > 0 && !s.unverified
  return {
    tokens: amount(complete && s.pass && s.tokenCount === total ? s.tokensPerPass : null),
    cost: usd(complete && s.pass && s.costCount === total ? s.costPerPass : null),
    latency: elapsed(complete && s.elapsedCount === total ? s.p95Ms : null),
  }
}

export function Scorecard({ report, limits }: { report: Report; limits: Limits }) {
  const { cases: n, excluded, fixed, regressed, before, after } = report
  const repeated = repeatedWorkflow(report)
  const caps = [limits.deadline_ms != null && elapsed(limits.deadline_ms), limits.budget_usd != null && usd(limits.budget_usd)].filter(Boolean)
  const fraction = (x: number) => n ? `${x} / ${n}` : "—"
  const stat = (name: string, value: (s: Metrics) => string) => (
    <tr key={name} className="border-b border-border">
      <th scope="row" className="py-2 pr-2 text-left font-normal">{name}</th>
      <td className="py-2 pl-1">{value(before)}</td><td className="py-2 pl-1">{value(after)}</td>
    </tr>
  )
  return <section aria-label="Comparable cases" className="grid min-w-0 gap-3">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h2 className="text-lg font-medium tracking-tight">Agent scorecard{repeated && " · Selected attempt"}</h2>
      <p className="text-xm text-muted-foreground" role="status">{n} matched · {fixed} fixed · <span className={regressed ? "text-destructive" : ""}>{regressed} regressed</span>
        {report.unknown > 0 && ` · ${report.unknown} unresolved`}</p>
    </div>
    {excluded > 0 && <p className="text-sm text-warning">Partial comparison. {excluded} of {report.rows.length} cases are missing or changed and excluded from both columns.</p>}
    {!!report.checkGaps && <p className="text-sm text-warning">Missing external checks on {report.checkGaps} of {n} matched cases. Rerun the checks used on the baseline or another attempt.</p>}
    {!!report.evidenceGaps && <div className="grid gap-1">
      <ComparisonCounts result={report} />
      <p className="text-xs text-muted-foreground">Each column shows that version’s grades. Only comparable results count as fixes or regressions. Expand a warning in Cases to see what to rerun.</p>
    </div>}
    {n > 0 && <>
      <table aria-label="Agent metrics" className="w-full table-fixed text-right text-sm tabular-nums [overflow-wrap:anywhere]">
        <thead><tr className="border-b border-border text-xs text-muted-foreground">
          <th className="w-[46%] pb-2 text-left font-normal">Matched cases</th><th className="pb-2 font-normal">Baseline</th><th className="pb-2 font-normal">Candidate</th>
        </tr></thead>
        <tbody>
          {stat("Passed", s => fraction(s.pass))}
          {stat("Failed", s => amount(s.fail))}
          {stat("Unverified grade", s => amount(s.unverified))}
          {caps.length > 0 && stat(`Passed within ${caps.join(" and ")}`, s => fraction(s.withinBudget))}
          {caps.length > 0 && !!(before.budgetUnknown || after.budgetUnknown) && stat("Limit result unknown", s => amount(s.budgetUnknown))}
          {stat("Tokens per pass", s => repeated ? efficiencyValues(s).tokens : amount(s.tokensPerPass))}
          {stat("Cost per pass", s => repeated ? efficiencyValues(s).cost : usd(s.costPerPass))}
          {stat("P95 duration", s => repeated ? efficiencyValues(s).latency : elapsed(s.p95Ms))}
        </tbody>
      </table>
      <p className="text-xs leading-relaxed text-muted-foreground">
        {limits.require_checks ? "A pass requires both an exact match and an external pass." : "A pass requires an exact match and any external checks used for that case."}
        {" "}Unverified cases stay in the denominator.
        {caps.length > 0 && " Limits apply to recorded results."}
      </p>
      <details className="text-xm">
        <summary className="w-fit cursor-pointer text-muted-foreground hover:text-foreground">Evidence and usage</summary>
        <table aria-label="Evidence coverage" className="mt-2 w-full table-fixed text-right tabular-nums [overflow-wrap:anywhere]">
          <thead><tr className="text-xs text-muted-foreground"><th className="w-[46%] text-left font-normal">Coverage</th><th className="font-normal">Baseline</th><th className="font-normal">Candidate</th></tr></thead>
          <tbody>
            {stat("Decided outcomes", s => fraction(s.pass + s.fail))}
            {stat("External pass or fail", s => fraction(s.externalChecks))}
            {stat("Known durations", s => fraction(s.elapsedCount))}
            {stat("Known token counts", s => fraction(s.tokenCount))}
            {stat("Known costs", s => fraction(s.costCount))}
            {stat("Total tokens", s => amount(s.totalTokens))}
            {stat("Total cost", s => usd(s.totalCostUsd))}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-muted-foreground">{repeated ? "This table covers the selected attempt. Missing measurements or unverified outcomes show a dash." : "P95 uses timed cases."} Costs and tokens include failed attempts. Missing totals or zero passes show a dash. External checks and prices come from imported results. Subscription charges are never estimated.</p>
      </details>
    </>}
  </section>
}
