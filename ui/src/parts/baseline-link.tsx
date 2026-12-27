import { useState } from "react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { ProblemNote } from "@/parts/state"
import { taskOutcome, type Trace, type TraceSummary } from "@/parts/trace"
import { go } from "@/route"

export function useBaseline(project: string | undefined, version: string, trace?: Trace) {
  const [id, setId] = useState("")
  const [observed, setObserved] = useState("")
  const [confirmed, setConfirmed] = useState(false)
  const list = useCall<TraceSummary[]>(project ? "traces" : null, { project })
  const cases = list.data?.filter(t => t.use === "regression" && !t.example && t.id !== trace?.id)
  const { data: source, problem } = useCall<Trace>(project && id ? "trace" : null, { project, id })
  function select(next: string) {
    setId(next)
    setObserved("")
    setConfirmed(false)
  }
  const issue = trace?.use === "regression" && cases?.some(t => t.name === trace.name)
    ? "This trace already shares a case with another version."
    : !source ? null
    : source.use !== "regression" || source.example ? "This baseline is no longer available."
    : source.version === version.trim() ? "Give the candidate a different version from the baseline."
    : cases?.some(t => t.name === source.name && t.version === version.trim()) ? "This case already has a result for this version."
    : trace && (trace.prompt && trace.prompt !== source.prompt || trace.expected && trace.expected !== source.expected)
      ? "The saved input or expected answer differs. Check the labels before linking." : null
  const payload = source && !issue && confirmed && version.trim()
    ? { baseline: { id: source.id, revision: source.revision }, observed, version: version.trim() } : null
  return { id, cases, select, source, problem: problem ?? list.problem, issue, observed, setObserved, confirmed, setConfirmed, payload }
}

export function BaselineFields({ link, disabled, trace }: {
  link: ReturnType<typeof useBaseline>; disabled: boolean; trace?: Trace
}) {
  const { cases, source, issue } = link
  if (!cases?.length && !link.id) return <>
    <ProblemNote problem={link.problem} />
    {trace && cases && <p className="text-xm text-muted-foreground">Save another real trace to Regression first. Example cases stay separate.</p>}
  </>
  return <div className="grid min-w-0 gap-3 text-xm">
    <div className="grid min-w-0 gap-1.5">
      <span>Baseline case</span>
      <Select value={link.id || (trace ? "" : "new")} disabled={disabled} onValueChange={v => link.select(v === "new" ? "" : v)}>
        <SelectTrigger aria-label="Baseline case" className="w-full min-w-0"><SelectValue placeholder="Choose a regression case" /></SelectTrigger>
        <SelectContent>
          {!trace && <SelectItem value="new">No baseline · Import separately</SelectItem>}
          {cases?.map(c => <SelectItem key={c.id} value={c.id}>{c.name} · {c.version}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
    <ProblemNote problem={link.problem} />
    {source && <>
      <dl className="grid min-w-0 gap-2 sm:grid-cols-2">
        {Object.entries({ "Task input": source.prompt, "Expected answer": source.expected }).map(([label, text]) =>
          <div key={label} className="min-w-0"><dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</dd></div>)}
      </dl>
      <label className="grid min-w-0 gap-1.5">Observed answer for this run
        <Textarea maxLength={16000} disabled={disabled} readOnly={!!trace?.actual} value={trace?.actual || link.observed}
          onChange={e => link.setObserved(e.target.value)} placeholder="Leave blank to keep this run unverified" />
      </label>
      {taskOutcome(source) === "unknown" && <p className="text-xs text-muted-foreground">The baseline is unverified. Label its result before judging the change.</p>}
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-0.5 size-3.5 shrink-0 accent-foreground focus-ring" disabled={disabled}
          checked={link.confirmed} onChange={e => link.setConfirmed(e.target.checked)} />
        This run used the same input. Reuse the case name and expected answer in Regression.
      </label>
    </>}
    {issue && <p role="status" className="text-xs text-destructive">{issue}</p>}
  </div>
}

export function LinkBaseline({ project, trace, close }: { project: string; trace: Trace; close: () => void }) {
  const [version, setVersion] = useState(trace.version)
  const action = useAction()
  const link = useBaseline(project, version, trace)
  return <>
    <DialogHeader><DialogTitle>Link to baseline</DialogTitle>
      <DialogDescription>Match this run to a regression case. Its runtime evidence and any recorded answer stay with this run.</DialogDescription>
    </DialogHeader>
    <label className="grid gap-1.5 text-xm">Candidate version
      <Input maxLength={40} value={version} disabled={action.going} onChange={e => setVersion(e.target.value)} />
    </label>
    <BaselineFields link={link} disabled={action.going} trace={trace} />
    <ProblemNote problem={action.problem} />
    <DialogFooter>
      <Button variant="outline" disabled={action.going} onClick={close}>Cancel</Button>
      <Button loading={action.going} disabled={!link.payload || action.going} onClick={() => void action.run(async () => {
        if (!link.payload) return
        await call("link_trace", { project, id: trace.id, revision: trace.revision, ...link.payload })
        close()
        go("regression", "case-" + link.id, link.payload.version)
      })}>Link and compare</Button>
    </DialogFooter>
  </>
}
