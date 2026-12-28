import { useState } from "react"
import { RefreshCw } from "lucide-react"
import { useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { SectionHeader } from "@/components/ui/page-header"
import { count } from "@/lib/words"
import { ChangePlan } from "@/parts/change-plan"
import { cycleLink } from "@/parts/cycle"
import { Reproduce } from "@/parts/reproduction"
import { ProblemNote } from "@/parts/state"
import type { HarnessFinding, Trace, TraceSummary } from "@/parts/trace"
import { issues } from "@/parts/verification-evidence"
import { at, go } from "@/route"

type Peers = {
  checked: number; partial: boolean; matched: number; passed: number; failed: number
  passingId: string | null; failingId: string | null
}
type Diagnosis = {
  title: string; observations: string[]; steps: number[]; hypothesis: string | null; nextCheck: string
  patternLabel: string | null; peers: Peers | null
  recorded: { id: string; sameAnswer: boolean; difference: string | null } | null
  comparisonGap: { id: string; reason: keyof typeof issues } | null
  retests: {
    status: string; title: string; detail: string; nextCheck: string | null; difference: string | null
    count: number; stale: number
  }
  action: "inspect" | "plan" | "reproduce" | "verify" | "improve"
  proposal: HarnessFinding["proposal"]; stamp: string
}

type Props = { project: string; trace: Trace; rows: TraceSummary[] }
const link = "rounded-sm underline underline-offset-2 focus-ring"
const label = "text-xs leading-5 text-muted-foreground"

function OtherCases({ peers, pattern, rows, version }: { peers: Peers; pattern: string; rows: TraceSummary[]; version: string }) {
  function outcome(id: string | null, total: number, result: string) {
    if (!total) return null
    const peer = rows.find(t => t.id === id)
    const example = peer && <a className={link} href={at("eval", peer.id)}>{peer.name}</a>
    return <> {total === 1 && example ? example : total} {result}{total > 1 && example && <>, including {example}</>}.</>
  }
  return <>
    <dt className={label}>Other cases</dt>
    <dd>{peers.checked ? <>{peers.matched} of {count(peers.checked, "other case")} checked in {version} {pattern}.</>
      : <>No other graded traces with comparable evidence in {version}.</>}
      {outcome(peers.passingId, peers.passed, "passed")}
      {outcome(peers.failingId, peers.failed, "failed")}
      {peers.partial && <span className="text-muted-foreground"> Only the latest {peers.checked} eligible cases were checked.</span>}
    </dd>
  </>
}

function Answers({ trace }: { trace: Trace }) {
  if (!trace.expected) return null
  const matched = trace.expected === trace.actual
  const answers = matched ? [["Expected and observed", trace.expected]] : [["Expected", trace.expected], ["Observed", trace.actual]]
  return <dl className="flex min-w-0 flex-wrap gap-x-12 gap-y-2 [overflow-wrap:anywhere]">
    {answers.map(([name, answer], i) => <div key={name} className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-3">
      <dt className={label}>{name}</dt>
      <dd className={"max-h-40 overflow-auto whitespace-pre-wrap text-section font-medium" +
        (i === 1 && trace.outcome === "fail" && !trace.capped ? " text-destructive" : "")}>{answer || "No answer"}</dd>
    </div>)}
  </dl>
}

export function AutomaticDiagnosis({ project, trace, rows }: Props) {
  const { data, problem, reload } = useCall<Diagnosis>("automatic_diagnosis", { project, id: trace.id, revision: trace.revision })
  const [planning, plan] = useState(false)
  if (problem || !data) return <>
    {problem ? <ProblemNote problem={problem}><Button size="sm" variant="outline" onClick={reload}>Retry diagnosis</Button></ProblemNote>
      : <p role="status" className="text-xm text-muted-foreground">Checking local evidence…</p>}
    <Answers trace={trace} />
  </>
  const { peers, patternLabel, recorded, comparisonGap, retests, proposal, action } = data
  const match = rows.find(t => t.id === (recorded ?? comparisonGap)?.id)
  return <section aria-label="Automatic diagnosis" className="grid min-w-0 gap-4 border-t border-border pt-4 text-xm [overflow-wrap:anywhere]">
    <SectionHeader title={data.title} className="items-center gap-y-1 [&_h2]:text-base" actions={<>
      <span className="text-xs text-muted-foreground">Automatic diagnosis · Local</span>
      <Button size="icon-xs" variant="ghost" aria-label="Refresh diagnosis" title="Refresh diagnosis" onClick={reload}><RefreshCw /></Button>
    </>} />
    <Answers trace={trace} />
    <dl className="grid min-w-0 gap-x-5 gap-y-1 leading-5 sm:grid-cols-[auto_minmax(0,1fr)] sm:gap-y-2.5 max-sm:[&>dt:not(:first-child)]:mt-1.5">
      <dt className={label}>Evidence</dt>
      <dd>{data.observations.join(" ")}
        {!!data.steps.length && <div className="mt-1 flex flex-wrap gap-x-3 text-xs">
          {data.steps.map(i => <a key={i} className={link} title={trace.events[i]?.label}
            href={at("eval", trace.id, "step", String(i + 1), String(trace.revision))}>Step {i + 1}</a>)}
        </div>}
      </dd>
      {peers && patternLabel && <OtherCases peers={peers} pattern={patternLabel} rows={rows} version={trace.version} />}
      {recorded && match && <>
        <dt className={label}>Saved run</dt>
        <dd>The same task passed in <a className={link} href={at("eval", match.id)}>{match.version}</a>{recorded.sameAnswer && " with the same reply"}. {recorded.difference}</dd>
      </>}
      {comparisonGap && <>
        <dt className={label}>Excluded run</dt>
        <dd><span className="font-medium text-warning">{issues[comparisonGap.reason][0]}.</span>{" "}
          {match && <>The passing grade in <a className={link} href={at("eval", match.id)}>{match.version}</a> cannot confirm a fix.</>}
        </dd>
      </>}
      {retests.status !== "none" && <>
        <dt className={label}>Retests</dt>
        <dd><span className="font-medium">{retests.title}</span> · {retests.detail} {retests.difference}
          {!!retests.count && !!retests.stale && <span className="text-muted-foreground"> Excluded {count(retests.stale, "earlier test")} from previous revisions.</span>}
        </dd>
      </>}
      {data.hypothesis && <><dt className={label}>Hypothesis</dt><dd>{data.hypothesis}</dd></>}
      <dt className={label}>Next check</dt>
      <dd>{retests.nextCheck ?? data.nextCheck}
        {trace.use === "regression" && <div className="mt-4 flex flex-wrap items-center gap-2">
          {proposal && <Button size="sm" onClick={() => plan(true)}>Review suggested change</Button>}
          {action === "verify" && <Button size="sm" asChild><a href={at("regression", "case-" + trace.id)}>Verify full suite</a></Button>}
          {action === "improve" && <Button size="sm" variant="outline" asChild><a href={cycleLink("improve", trace.id)}>Review saved change</a></Button>}
          <Reproduce project={project} trace={trace} preferred={match?.id} onChange={reload}
            initialPage={retests.count ? "Run history" : action === "reproduce" ? "Run again" : undefined} />
        </div>}
      </dd>
    </dl>
    {planning && proposal && <ChangePlan project={project} trace={trace} suggestion={{ ...proposal, diagnosisStamp: data.stamp }}
      close={() => plan(false)} reload={() => go("cycle", "improve", trace.id)} />}
  </section>
}
