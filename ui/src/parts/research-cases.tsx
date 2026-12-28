import { useRef, useState } from "react"
import { ArrowRight, Link2, Unlink } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { count } from "@/lib/words"
import { ChangePlan } from "@/parts/change-plan"
import { EditPlan } from "@/parts/code-launch"
import type { QuestionSummary } from "@/parts/research-questions"
import { ResearchTrials } from "@/parts/research-trials"
import { ProblemNote } from "@/parts/state"
import { StatusBadge, taskOutcome, type Trace, type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

const hint = "text-xs leading-5 text-muted-foreground"
const select = "h-control-md min-w-0 max-w-full truncate rounded-md border border-input bg-background px-2 text-xm"
type Case = Pick<TraceSummary, "id" | "name" | "revision" | "version" | "use" | "example" | "outcome"> & { protected: string[]; count: number; plan?: string }

export function CaseQuestion({ project, source, initial, questions, close, done }: {
  project: string; source: string; initial: string; questions: QuestionSummary[]; close: () => void; done: (id: string) => void
}) {
  const trace = useCall<Trace>("trace", { project, id: source })
  const [topic, setTopic] = useState(initial)
  const [existing, setExisting] = useState("")
  const created = useRef<string>(undefined)
  const action = useAction()
  const row = trace.data
  return <Dialog open onOpenChange={open => { if (!open && !action.going) close() }}>
    <DialogContent showCloseButton={!action.going}>
      <DialogHeader>
        <DialogTitle>Research this case</DialogTitle>
        <DialogDescription>Only the question is shared across projects on this device. Case details and results stay in this project.</DialogDescription>
      </DialogHeader>
      {row && <p className="text-xm font-medium">{row.name} · {row.version} · <StatusBadge task value={taskOutcome(row)} /></p>}
      {!!questions.length && <label className="grid gap-1 text-xm">Link to
        <select className={select} disabled={action.going || !!created.current} value={existing} onChange={e => setExisting(e.target.value)}>
          <option value="">New question</option>
          {questions.map(q => <option key={q.id} value={q.id}>{q.topic}</option>)}
        </select>
      </label>}
      {!existing && <label className="grid gap-2 text-xm">Research question
        <Textarea value={topic} maxLength={500} disabled={action.going || !!created.current} onChange={e => setTopic(e.target.value)} />
        <span className={hint}>Leave private details out of this question. No search or agent request will run.</span></label>}
      <ProblemNote problem={trace.problem ?? action.problem}>
        <Button variant="link" size="xs" onClick={() => { action.clear(); trace.reload() }}>Reload case</Button>
      </ProblemNote>
      <DialogFooter>
        <Button size="sm" variant="outline" disabled={action.going} onClick={close}>Cancel</Button>
        <Button size="sm" loading={action.going} disabled={!row || action.going || !(existing || topic.trim())} onClick={() => void action.run(async () => {
          if (!row) return
          if (!existing && !created.current) created.current = (await call<QuestionSummary>("save_research_question", { topic: topic.trim() })).id
          const id = existing || created.current!
          await call("link_research_case", { project, question_id: id, id: row.id, revision: row.revision })
          done(id)
        })}>{existing ? "Link case" : "Create and link"}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
}

function LinkedCase({ row, project, unlink, reload }: { row: Case; project: string; unlink: () => void; reload: () => void }) {
  const [planning, plan] = useState(false)
  const [running, run] = useState(false)
  const windows = useNativeWindows()
  const { data, problem } = useCall<Trace>(planning || row.plan ? "trace" : null, { project, id: row.id })
  const trace = data?.revision === row.revision ? data : undefined
  const ready = trace?.changeKind === "prompt" && !trace.changeHarness && trace.use === "regression" && !windows
  return <div className="grid min-w-0 gap-2 border-l-2 border-border pl-3">
    <div className="flex flex-wrap items-center gap-x-2">
      <a href={at("eval", row.id)} className="font-medium underline underline-offset-2 focus-ring">{row.name} · {row.version}</a>
      <StatusBadge task value={row.outcome} />{row.example && <span className={hint}>Sample</span>}
      <Button size="icon-sm" className="ml-auto" variant="ghost" aria-label={"Unlink case " + row.name} disabled={running} onClick={unlink}><Unlink /></Button>
    </div>
    {row.use === "regression" ? <details className={hint}>
      <summary className="w-fit cursor-pointer focus-ring">{count(row.count, "regression case")} · {row.protected.length} previously passing</summary>
      <p>Protect all previous passes{row.protected.length ? " including " + row.protected.join(", ") : ""}.</p>
    </details> : <p className={hint}>Label this case for regression before testing a change.</p>}
    <ProblemNote problem={problem} />
    {data && !trace && <Button size="sm" variant="link" onClick={reload}>Case changed. Reload the baseline</Button>}
    {trace?.changeNote && <p className="whitespace-pre-wrap">{trace.changeNote}</p>}
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="outline" disabled={running} onClick={() => plan(true)}>{row.plan ? "Edit plan" : "Plan a change"}</Button>
      {trace && <EditPlan trace={trace} />}
      {ready && <Button size="sm" variant={running ? "outline" : "default"} onClick={() => run(!running)}>{running ? "Hide experiments" : "Run experiments"}</Button>}
      <Button size="sm" variant="link" asChild>{row.use === "regression" ? <a href={at("regression", "case-" + row.id)}>Verify change<ArrowRight /></a>
        : <a href={at("eval", row.id)}>Review labels</a>}</Button>
    </div>
    {planning && trace && <ChangePlan project={project} trace={trace} initialKind="prompt" close={() => plan(false)} reload={reload} />}
    {running && ready && <ResearchTrials project={project} trace={trace} />}
  </div>
}

export function ResearchCases({ project, id }: { project: string; id: string }) {
  const [linking, link] = useState(false)
  const [source, pick] = useState("")
  const rows = useCall<Case[]>("research_cases", { project, question_id: id })
  const traces = useCall<TraceSummary[]>(linking ? "traces" : null, { project })
  const action = useAction()
  const available = traces.data?.filter(t => taskOutcome(t) === "fail" && !rows.data?.some(r => r.id === t.id))
  function connect(row: Case | TraceSummary, linked: boolean) {
    void action.run(async () => {
      await call("link_research_case", { project, question_id: id, id: row.id, revision: row.revision, linked })
      pick(""); link(false); rows.reload()
    })
  }
  return <section aria-label="Project cases" className="grid min-w-0 gap-3 border-t border-border pt-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-semibold">Project cases</h3>
      <Button size="xs" variant="outline" onClick={() => link(!linking)}><Link2 />{linking ? "Cancel" : "Link failure"}</Button>
    </div>
    <ProblemNote problem={rows.problem ?? action.problem ?? traces.problem} />
    {linking && available && (available.length ? <div className="flex flex-wrap gap-2">
      <select aria-label="Failed case" className={select + " flex-1"} value={source} onChange={e => pick(e.target.value)}>
        <option value="">Choose a failed case</option>
        {available.map(t => <option key={t.id} value={t.id}>{t.name} · {t.version}</option>)}
      </select>
      <Button size="sm" disabled={!source || action.going} onClick={() => { const row = available.find(t => t.id === source); if (row) connect(row, true) }}>Link case</Button>
    </div> : <p className={hint}>No more failed cases in this project.</p>)}
    {rows.data?.map(row => <LinkedCase key={row.id + row.revision} row={row} project={project} reload={rows.reload} unlink={() => connect(row, false)} />)}
  </section>
}
