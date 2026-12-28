import { useCall } from "@/api"
import { ago } from "@/lib/words"
import { cycleLink } from "@/parts/cycle"
import { decisionLabels, type Iteration } from "@/parts/iteration"
import { ProblemNote } from "@/parts/state"
import { suiteGoalLabel } from "@/parts/suite-goal"
import { SuiteSummary } from "@/parts/suite-result"
import { changeMetrics, type TraceSummary } from "@/parts/trace"
import { at } from "@/route"

type Plan = TraceSummary & { changeMetric: keyof typeof changeMetrics; changeThreshold?: number }
const link = "w-fit rounded-sm underline underline-offset-2 focus-ring"

/** Show this project's recorded outcomes separately from the agent's proposal and Markdown export. */
export function StudyExperiments({ project, reportId, embedded = false }: { project: string; reportId: string; embedded?: boolean }) {
  const { data, problem } = useCall<{ plans: Plan[]; decisions: (Iteration & { linkedRegressions: TraceSummary[] })[] }>(
    "research_experiments", { project, report_id: reportId })
  if (problem) return <ProblemNote problem={problem} />
  if (!data || (!data.plans.length && !data.decisions.length)) return embedded
    ? <p className="text-xs text-muted-foreground">{data ? "No linked experiments in this project." : "Loading experiments…"}</p> : null
  const { plans, decisions } = data
  return <section aria-label="Experiments in this project" className={embedded ? "grid min-w-0 gap-3 border-l-2 border-border pl-3" : "grid min-w-0 gap-3 border-t border-border pt-4"}>
    {!embedded && <h2 className="reading-heading">Experiments in this project</h2>}
    {plans.map(plan => <div key={plan.id} className="grid min-w-0 gap-1">
      <p className="font-medium">{plan.name} · {plan.version}{plan.example && " · Sample"}</p>
      <p className="text-muted-foreground">Planned · {plan.changeThreshold == null ? changeMetrics[plan.changeMetric]
        : suiteGoalLabel(plan.changeMetric, plan.changeThreshold)}</p>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        <a className={link} href={cycleLink("improve", plan.id)}>Open plan</a>
        {plan.use === "regression" ? <a className={link} href={at("regression", "case-" + plan.id)}>Verify change</a>
          : <a className={link} href={at("eval", plan.id)}>{plan.use === "train" ? "Review training label" : "Label for regression"}</a>}
      </div>
    </div>)}
    {decisions.map(row => <div key={row.id} className="grid min-w-0 gap-1.5">
      <p className="font-medium">{row.source.name} · {row.source.version} → {row.candidate.version}{row.source.example && " · Sample"}</p>
      <p>Decision · {decisionLabels[row.decision]} <span className="text-muted-foreground">· {ago(row.createdAt)}</span></p>
      {row.suite ? <SuiteSummary result={row.suite} regressions={row.linkedRegressions} saved /> :
        <p className="text-muted-foreground">Single case · {row.source.outcome} → {row.candidate.outcome} · No suite comparison saved</p>}
      <details>
        <summary className="w-fit cursor-pointer focus-ring">Change and decision notes</summary>
        <div className="mt-2 grid gap-1 whitespace-pre-wrap">
          <p>{row.proposal}</p>
          {row.target && <p>Target · {row.target}</p>}
          <p>Decision · {row.note}</p>
        </div>
      </details>
    </div>)}
    {!!decisions.length && <a className={link} href={cycleLink("repeat")}>View decision history</a>}
  </section>
}
