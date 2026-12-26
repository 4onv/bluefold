import { count, number } from "@/lib/words"
import type { SuiteResult } from "@/parts/agent-scorecard"
import { cycleLink } from "@/parts/cycle"
import { suiteGoalLabel, type SuiteGoal } from "@/parts/suite-goal"
import { elapsed, type TraceSummary } from "@/parts/trace"

const status = { met: "Suite goal met", missed: "Suite goal missed", incomplete: "Insufficient evidence" }
const why = {
  coverage: "Match and verify every case in both versions.",
  measurements: "Both versions need complete measurements and a defined metric.",
  zero: "A percentage reduction needs a positive baseline.",
  edited: "Rerun edited prompt trials before assessing the suite.",
  stale: "These results came from a different plan.",
  regression: "A previously passing case failed.",
  threshold: "The result fell short of the target.",
  met: "",
}

function Goal({ goal }: { goal: SuiteGoal }) {
  const value = goal.value
  const actual = value == null ? "" : number(Math.abs(value)) + "% " +
    (goal.metric === "correctness" ? "passed" : value < 0 ? "increase" : "reduction")
  return <div className="grid min-w-0 gap-1">
    <p className="text-xm">
      <span className={goal.status === "met" ? "font-medium text-success" : goal.status === "missed" ? "font-medium text-destructive" : "font-medium text-foreground"}>
        {status[goal.status]}
      </span>
      {actual && <span className="text-foreground"> · {actual}</span>}
      {why[goal.reason] && <> · {why[goal.reason]}</>}
    </p>
    <p>Required · {suiteGoalLabel(goal.metric, goal.threshold)}</p>
  </div>
}

export function SuiteSummary({ result, regressions, saved = false }: {
  result: SuiteResult; regressions: TraceSummary[]; saved?: boolean
}) {
  const { before, after, cases, goal, limits } = result
  const caps = [
    limits.deadline_ms != null && elapsed(limits.deadline_ms),
    limits.budget_usd != null && "$" + number(limits.budget_usd),
  ].filter(Boolean)
  return <div className="grid min-w-0 gap-1.5 text-xs text-muted-foreground tabular-nums [overflow-wrap:anywhere]">
    {goal && <Goal goal={goal} />}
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
      <summary className="w-fit cursor-pointer hover:text-foreground">Saved measurements</summary>
      <dl className="mt-2 grid w-fit grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt>Tokens per pass</dt><dd>{[before, after].map(s => s.tokensPerPass?.toLocaleString("en", { maximumFractionDigits: 1 }) ?? "—").join(" → ")}</dd>
        <dt>Cost per pass</dt><dd>{[before, after].map(s => s.costPerPass == null ? "—" : "$" + number(s.costPerPass)).join(" → ")}</dd>
        <dt>P95 duration</dt><dd>{[before, after].map(s => elapsed(s.p95Ms) + " (" + s.elapsedCount + "/" + cases + " timed)").join(" → ")}</dd>
      </dl>
    </details>}
  </div>
}
