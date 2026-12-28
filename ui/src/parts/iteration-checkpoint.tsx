import { ReportLink } from "@/parts/report-link"
import { useState } from "react"
import { call, useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Textarea } from "@/components/ui/textarea"
import { repeatedWorkflow, type Pair, type Report } from "@/parts/agent-scorecard"
import { decisionLabels, formatIterationValue, type Iteration, type IterationDecision } from "@/parts/iteration"
import { ProblemNote } from "@/parts/state"
import { changeMetrics, taskOutcome, tokens, type Trace } from "@/parts/trace"
import { at } from "@/route"

type Side = NonNullable<Pair["before"]>
type Resource = "latency" | "cost" | "tokens"

const resources = {
  latency: { read: (t: Side) => t.durationMs, less: "Faster", more: "Slower" },
  cost: { read: (t: Side) => t.costUsd ?? null, less: "Lower cost", more: "Higher cost" },
  tokens: { read: tokens, less: "Fewer tokens", more: "More tokens" },
}

function ResourceChange({ metric, before, after, goal, repeated }: { metric: Resource; before: Side; after: Side; goal: boolean; repeated: boolean }) {
  const { read, less, more } = resources[metric]
  const a = read(before)
  const b = read(after)
  if (!goal && a === null && b === null) return null
  const label = a === null || b === null ? "Missing evidence" : b < a ? less : b > a ? more : "No change"
  return <span>
    {changeMetrics[metric]} {formatIterationValue(metric, a)} → {formatIterationValue(metric, b)}
    {!repeated && <>{" · "}<span className={a !== null && b !== null && b > a ? "text-destructive" : undefined}>{label}</span></>}
  </span>
}

export function IterationSaved({ entry }: { entry: Iteration }) {
  const next = entry.decision === "revert" ? entry.source : entry.candidate
  return <section aria-label="Verify change" className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y border-border py-3 text-xm [overflow-wrap:anywhere]">
    <span role="status" className="font-medium">Decision saved · {decisionLabels[entry.decision]}</span>
    <span className="mr-auto text-muted-foreground">{entry.source.name} · {entry.source.version} → {entry.candidate.version}</span>
    {entry.reportId && <ReportLink id={entry.reportId} />}
    <Button asChild variant="link" size="sm"><a href={at("cycle", "repeat")}>View history</a></Button>
    <Button asChild variant="outline" size="sm"><a href={at("cycle", "improve", next.id)}>Plan next change</a></Button>
  </section>
}

export function IterationCheckpoint({ project, plan, before, after, report, saved, note, setNote, pendingRules, refresh }: {
  project: string; plan: Trace; before: Side; after: Side; report: Report; saved: (entry: Iteration) => void
  note: string; setNote: (note: string) => void; pendingRules: boolean; refresh?: () => void
}) {
  const [confirmed, setConfirmed] = useState(false)
  // Keep a draft visible while a change of scoring rules resets confirmation.
  const [writing, setWriting] = useState(!!note)
  const [decision, setDecision] = useState<IterationDecision | "">("")
  const action = useAction()
  const goal = plan.changeMetric ?? "correctness"
  const repeated = repeatedWorkflow(report)
  if (before.example !== after.example) return <p className="text-muted-foreground">Choose two sample results or two real results to record a decision.</p>
  if (before.revision !== plan.revision) return <p className="text-muted-foreground">The plan changed. Reload this comparison before deciding.</p>
  if (after.experimentArm === "control") return <p className="text-muted-foreground">The control did not use the proposed instruction. Choose the experiment candidate to review this change.</p>
  if (after.experimentStale) return <p className="text-muted-foreground">This experiment changed. Run a new comparison before deciding.</p>
  if (after.trialSource && after.trialEdited) {
    return <p className="text-muted-foreground">This trial was edited. Test the prompt again before deciding.</p>
  }
  if (after.trialSource && (after.trialSource !== plan.id || after.trialRevision !== plan.revision)) {
    return <p className="text-muted-foreground">This trial used a different plan. Test the current prompt again.</p>
  }
  if ((before.checked ?? taskOutcome(before)) === "unknown" || (after.checked ?? taskOutcome(after)) === "unknown") {
    return <p className="text-muted-foreground">Verify both outcomes before recording a decision. Check any missing answers or external checks.</p>
  }
  const stale = action.problem?.code === "not_ready"
  const ready = confirmed && !!decision && !!note.trim() && !action.going && !pendingRules && !stale
  return <form className="mt-1 grid min-w-0 gap-2.5 border-t border-border pt-3" onSubmit={e => {
    e.preventDefault()
    if (!ready) return
    void action.run(async () => {
      saved(await call<Iteration>("record_iteration", {
        project, id: before.id, revision: before.revision, candidate_id: after.id,
        candidate_revision: after.revision, decision, note: note.trim(), stamp: report.stamp, ...report.limits
      }))
    })
  }}>
    <div className="grid gap-1.5 text-xs text-muted-foreground">
      {decision === "keep" && report.evidence?.status !== "review" &&
        <p className="text-warning">Keep records your judgment. Unresolved checks stay in the decision history.</p>}
      {goal === "reliability" && !after.workflowAttempts && <p>One attempt per version cannot establish reliability. Use Check repeatability for repeated trials.</p>}
      <div className="flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
        {repeated && <span className="font-medium">This case · Selected attempt</span>}
        {(Object.keys(resources) as Resource[]).sort((a, b) => Number(b === goal) - Number(a === goal)).map(metric =>
          <ResourceChange key={metric} metric={metric} before={before} after={after} goal={metric === goal} repeated={repeated} />)}
      </div>
      {after.budget === "fail" && after.checked === "pass" && <p className="text-destructive">The candidate passed but exceeded a selected limit.</p>}
      {after.budget === "unknown" && <p>A missing measurement prevents checking the selected limits.</p>}
    </div>
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <label className="flex items-center gap-2"><input type="checkbox" checked={confirmed} disabled={action.going}
        onChange={e => { setConfirmed(e.target.checked); setWriting(true) }} />Candidate includes this change</label>
      {writing ? <SegmentedControl aria-label="Decision" value={decision} disabled={action.going} onValueChange={value => setDecision(value as IterationDecision)}>
        {(Object.keys(decisionLabels) as IterationDecision[]).map(value =>
          <SegmentedControlItem key={value} value={value}>{decisionLabels[value]}</SegmentedControlItem>)}
      </SegmentedControl> : <span className="text-xs text-muted-foreground">Confirm to record a decision.</span>}
    </div>
    {writing && <>
      <Textarea aria-label="Reason for decision" required maxLength={2000} value={note} disabled={action.going}
        onChange={e => setNote(e.target.value)} rows={2} className="max-h-36 min-h-12 text-xm" placeholder="Reason for decision (required)" />
      <div className="flex flex-wrap items-center justify-between gap-2">
        {pendingRules ? <span className="text-xs text-warning">Apply or reset the scoring rules before saving.</span> :
          <span className="text-xs text-muted-foreground">Saves the comparison locally and closes this plan. Your agent stays unchanged.</span>}
        <Button type="submit" size="sm" disabled={!ready} loading={action.going}>Save decision</Button>
      </div>
      <ProblemNote problem={action.problem}>
        {stale && refresh && <Button type="button" size="sm" variant="outline" onClick={refresh}>Reload comparison</Button>}
      </ProblemNote>
    </>}
  </form>
}
