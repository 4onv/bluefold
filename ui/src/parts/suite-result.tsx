import { count, number } from "@/lib/words"
import { efficiencyValues, repeatedWorkflow, type SuiteResult } from "@/parts/agent-scorecard"
import { ComparisonCounts } from "@/parts/verification-evidence"
import { cycleLink } from "@/parts/cycle"
import { suiteGoalLabel, type SuiteGoal } from "@/parts/suite-goal"
import { elapsed, type TraceSummary } from "@/parts/trace"

const status = { met: "Metric target met", missed: "Suite goal missed", incomplete: "Insufficient evidence" }
const guidance = { review: "Ready for human review", blocked: "Blocked", incomplete: "Incomplete evidence" }
const why = {
  coverage: "Match and verify every case in both versions.",
  measurements: "Both versions need complete measurements and a defined metric.",
  zero: "A percentage reduction needs a positive baseline.",
  edited: "Rerun edited prompt trials before assessing the suite.",
  stale: "The plan or linked runs changed. Recheck the comparison.",
  regression: "A previously passing case failed.",
  threshold: "The result fell short of the target.",
  unresolved: "The selected case still fails.",
  met: "",
}

function Goal({ goal }: { goal: SuiteGoal }) {
  const value = goal.value
  const actual = value == null ? "" : value === 0 && goal.metric !== "correctness" ? "No change" : number(Math.abs(value)) + "% " +
    (goal.metric === "correctness" ? "passed" : value < 0 ? "increase" : "reduction")
  return <div className="grid min-w-0 gap-1">
    <p className="text-xm">
      <span className={goal.status === "missed" ? "font-medium text-destructive" : "font-medium text-foreground"}>
        {status[goal.status]}
      </span>
      {actual && <span className="text-foreground"> · {actual}</span>}
      {why[goal.reason] && <> · {why[goal.reason]}</>}
    </p>
    <p>Required · {suiteGoalLabel(goal.metric, goal.threshold)}</p>
  </div>
}

type Summary = Pick<SuiteResult, "efficiency" | "goal" | "evidence">

export function EfficiencySummary({ result, saved = false }: { result: Summary; saved?: boolean }) {
  const { efficiency, goal } = result
  if (!efficiency) return repeatedWorkflow(result) ?
    <p className="text-xs text-muted-foreground">{saved ? "No efficiency summary was saved across attempts." : "Efficiency across attempts is unavailable. Compare complete, matching runs."}</p> : null
  const before = efficiencyValues(efficiency.before)
  const after = efficiencyValues(efficiency.after)
  return <section aria-label="Efficiency across all attempts" className="grid min-w-0 gap-1 text-xs text-muted-foreground tabular-nums [overflow-wrap:anywhere]">
    <p><span className="font-medium text-foreground">All attempts</span>
      {" · "}{count(efficiency.beforeAttempts, "baseline attempt")} → {count(efficiency.afterAttempts, "candidate attempt")}
      {efficiency.regressed > 0 && <span className="text-destructive"> · {count(efficiency.regressed, "regression")}</span>}</p>
    <dl className="grid w-fit grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      <dt>Passed executions</dt><dd className="text-foreground">{[efficiency.before, efficiency.after].map(s =>
        s.pass + "/" + (s.pass + s.fail + s.unverified)).join(" → ")}</dd>
      <dt>Tokens per pass</dt><dd className="text-foreground">{before.tokens} → {after.tokens}</dd>
      <dt>Cost per pass</dt><dd className="text-foreground">{before.cost} → {after.cost}</dd>
      <dt>P95 duration</dt><dd className="text-foreground">{before.latency} → {after.latency}</dd>
    </dl>
    {goal && goal.metric !== "correctness" && <Goal goal={goal} />}
  </section>
}

export function EvidenceSummary({ evidence, saved }: { evidence: SuiteResult["evidence"]; saved: boolean }) {
  if (!evidence) return saved ? <p className="text-xs text-muted-foreground">No evidence review was saved with this decision.</p> : null
  const { status, reasons, repeats } = evidence
  const color = status === "blocked" ? "text-destructive" : status === "incomplete" ? "text-warning" : "text-foreground"
  return <div className="grid gap-1">
    <p><span className={"font-medium text-xm " + color}>{guidance[status]}</span>
      {saved && " at decision time"}
      {repeats && <> · {repeats.passed}/{repeats.total} executions passed within limits across {repeats.attempts} attempts</>}</p>
    <p>{reasons[0]}</p>
    {reasons.length > 1 && <details>
      <summary className="w-fit cursor-pointer hover:text-foreground">More review notes</summary>
      <ul className="mt-1 grid list-disc gap-1 pl-4">{reasons.slice(1).map(note => <li key={note}>{note}</li>)}</ul>
    </details>}
  </div>
}

export function SuiteSummary({ result, regressions, saved = false }: {
  result: SuiteResult; regressions: TraceSummary[]; saved?: boolean
}) {
  const { before, after, cases, goal, limits } = result
  const repeats = result.evidence?.repeats
  const repeated = repeatedWorkflow(result)
  const caps = [
    limits.deadline_ms != null && elapsed(limits.deadline_ms),
    limits.budget_usd != null && "$" + number(limits.budget_usd),
  ].filter(Boolean)
  return <div className="grid min-w-0 gap-1.5 text-xs text-muted-foreground tabular-nums [overflow-wrap:anywhere]">
    <EvidenceSummary evidence={result.evidence} saved={saved} />
    <EfficiencySummary result={result} saved={saved} />
    {saved && <ComparisonCounts result={result} />}
    {repeated && <p className="mt-1 font-medium text-foreground">Selected attempt{repeats && ` ${repeats.selected} of ${repeats.attempts}`}</p>}
    {goal && (!result.efficiency || goal.metric === "correctness") && <Goal goal={goal} />}
    <p><span className="font-medium text-foreground">{before.pass}/{cases} → {after.pass}/{cases} passed</span>
      {" · "}{result.fixed} fixed · <span className={result.regressed ? "text-destructive" : undefined}>{count(result.regressed, "regression")}</span>
      {!!result.unknown && <> · {result.unknown} unverified</>}{!!result.excluded && <> · {result.excluded} excluded</>}
      {limits.require_checks && <> · External checks required</>}</p>
    {!!caps.length && <p>Within {caps.join(" and ")} · {before.withinBudget}/{cases} → {after.withinBudget}/{cases}
      {!!(before.budgetUnknown || after.budgetUnknown) && <> · {before.budgetUnknown} → {after.budgetUnknown} unknown</>}</p>}
    {regressions.length > 0 && <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
      {regressions.map(t => <a href={cycleLink("diagnose", t.id)} key={t.id}
        className="min-w-0 text-foreground underline underline-offset-2 focus-ring">Investigate {t.name}</a>)}
    </div>}
    {saved && result.regressed > 0 && !regressions.length && <p>The linked cases changed or were removed after this decision.</p>}
    {saved && <details>
      <summary className="w-fit cursor-pointer hover:text-foreground">Saved measurements{repeated && " · Selected attempt"}</summary>
      <dl className="mt-2 grid w-fit grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt>Tokens per pass</dt><dd>{[before, after].map(s => s.tokensPerPass?.toLocaleString("en", { maximumFractionDigits: 1 }) ?? "—").join(" → ")}</dd>
        <dt>Cost per pass</dt><dd>{[before, after].map(s => s.costPerPass == null ? "—" : "$" + number(s.costPerPass)).join(" → ")}</dd>
        <dt>P95 duration</dt><dd>{[before, after].map(s => elapsed(s.p95Ms) + " (" + s.elapsedCount + "/" + cases + " timed)").join(" → ")}</dd>
      </dl>
    </details>}
  </div>
}
