import { useState } from "react"
import { ArrowLeft, ArrowRight, BookOpen, Bot, CheckCircle2, FlaskConical } from "lucide-react"
import { call, useAction, useCall, type Project } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { count } from "@/lib/words"
import { AgentFields, useTaskAgent } from "@/parts/agent-switcher"
import { EditPlan } from "@/parts/code-launch"
import type { ExcerptInput } from "@/parts/excerpt"
import { ReadingMethod, type ReadingSource } from "@/parts/reading-source"
import { ResearchTrials } from "@/parts/research-trials"
import { ProblemNote } from "@/parts/state"
import { reductionMeasures } from "@/parts/suite-goal"
import { changeKinds, changeMetrics, taskOutcome, type Trace, type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Props = { project: string | null; excerpt: ExcerptInput; close: () => void }
type Draft = { kind: keyof typeof changeKinds; note: string; metric: keyof typeof changeMetrics; target: string }
type Preview = Draft & Omit<ReadingSource, "excerpt"> & { threshold: number | null; methodMatched: boolean }
type Review = { row: TraceSummary; preview: Preview }
const small = "text-xs leading-5 text-muted-foreground"
const field = "grid min-w-0 gap-1.5 text-xm font-medium"
const select = "h-control-md min-w-0 w-full truncate rounded-md border border-input bg-field-surface px-2 font-normal focus-ring"

function Method({ excerpt }: { excerpt: ExcerptInput }) {
  return <section aria-label="Selected method" className="grid min-w-0 gap-2">
    <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
      <BookOpen className="size-4 shrink-0" />
      <bdi title={excerpt.title} className="truncate">{excerpt.title}</bdi>
      <span className="ml-auto max-w-[42%] shrink-0 truncate">{excerpt.page ? "PDF · Page " + excerpt.page : excerpt.section}</span>
    </div>
    <blockquote dir="auto" className="max-h-28 overflow-auto border-l-2 border-action pl-3 text-sm leading-relaxed whitespace-pre-wrap">{excerpt.quote}</blockquote>
  </section>
}

function Baseline({ project, row, preview }: Review & { project: string }) {
  const [inspect, setInspect] = useState(false)
  const { data, problem } = useCall<Trace>(inspect ? "trace" : null, { project, id: row.id })
  return <div className="grid gap-1">
    <p className="text-xm font-medium">{row.name} · {preview.version}</p>
    {row.use === "train" && <p className="text-xm text-warning">Reproduce this failure on a held-out case. Keep training inputs out of regression.</p>}
    {row.use === "none" && <p className="text-xm text-warning">Label this case for regression before testing the plan.</p>}
    <details className={small} onToggle={e => setInspect(e.currentTarget.open)}>
      <summary className="w-fit cursor-pointer focus-ring">Failure details · Local only</summary>
      <ProblemNote problem={problem} />
      {data && (data.revision !== row.revision ? <p>This case changed. Choose it again to refresh the draft.</p> :
        <dl className="my-1 grid max-h-36 grid-cols-[auto_1fr] gap-x-3 overflow-auto whitespace-pre-wrap">
          <dt>Input</dt><dd className="text-foreground">{data.prompt || "No input recorded"}</dd>
          <dt>Expected</dt><dd className="text-foreground">{data.expected || "No reference"}</dd>
          <dt>Actual</dt><dd className="text-foreground">{data.actual || "No response"}</dd>
          {data.verdict && <><dt>External check</dt><dd className="text-foreground">{data.verdict}</dd></>}
        </dl>)}
    </details>
    <details className={small}>
      <summary className="w-fit cursor-pointer focus-ring">{count(preview.count, "regression case")} · {preview.passes} previously passing</summary>
      <p>Fix the selected failure on the same tasks. Keep every previous pass{preview.protected.length ? " including " + preview.protected.join(", ") : ""}.</p>
    </details>
  </div>
}

function NextSteps({ trace, project, saved, close, cases }: {
  trace: Trace; project: string; saved: boolean; close: () => void; cases: TraceSummary[]
}) {
  const windows = useNativeWindows()
  const [trials, setTrials] = useState(false)
  const regression = trace.use === "regression"
  const ready = regression && !windows && trace.changeKind === "prompt" && !trace.changeHarness
  const suite = cases.filter(row => row.version === trace.version && row.use === "regression")
  const full = suite.length <= 12 && suite.every(row => row.example === trace.example)
  return <>
    <DialogHeader>
      <DialogTitle className="flex items-center gap-2"><CheckCircle2 className="size-5" />{saved ? "Experiment saved" : "Existing plan"}</DialogTitle>
      <DialogDescription>{trace.name} · {trace.version} · {saved ? "Saved in this project. No tests have started." : "This failure already has a plan. It hasn’t been replaced."}</DialogDescription>
    </DialogHeader>
    <div className="grid min-w-0 gap-3 text-xm">
      {trace.changeReading && <ReadingMethod source={trace.changeReading} />}
      <div className="grid gap-1"><h3 className="font-medium">Proposed change</h3><p className="whitespace-pre-wrap">{trace.changeNote}</p></div>
      {trace.changeTarget && <div className="grid gap-1"><h3 className="font-medium">Target</h3><p className="whitespace-pre-wrap">{trace.changeTarget}</p></div>}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="ghost" asChild><a href={at("eval", trace.id)} onClick={close}>{regression ? "Open case" : "Review labels"}<ArrowRight /></a></Button>
        <EditPlan trace={trace} />
        {ready && (full
          ? <Button size="sm" variant="outline" aria-expanded={trials} onClick={() => setTrials(!trials)}>{trials ? "Hide trials" : "Review prompt trials"}</Button>
          : <Button size="sm" variant="outline" asChild><a href={at("cycle", "experiment", trace.id)} onClick={close}>Test this case<ArrowRight /></a></Button>)}
      </div>
      {ready && !full && <p className={small}>Full prompt trials support up to 12 cases of the same origin. You can test this case on its own.</p>}
      {trials && <ResearchTrials project={project} trace={trace} />}
    </div>
    <DialogFooter>
      <Button variant="outline" onClick={close}>Back to reading</Button>
      {regression && <Button asChild><a href={at("regression", "case-" + trace.id)} onClick={close}>Verify change<ArrowRight /></a></Button>}
    </DialogFooter>
  </>
}

function Proposal({ excerpt, project, goal, editGoal, busy, generate, back }: {
  excerpt: ExcerptInput; project: string; goal: string; editGoal: (value: string) => void; busy: boolean
  generate: (work: () => Promise<Draft>) => void; back: () => void
}) {
  const task = useTaskAgent(project)
  return <>
    <DialogHeader>
      <DialogTitle>Draft with agent</DialogTitle>
      <DialogDescription>Only the selected text and your description below go to the agent. Case details, reading notes and conversations stay here.</DialogDescription>
    </DialogHeader>
    <Method excerpt={excerpt} />
    <label className={field}>What should the agent do differently?
      <Textarea maxLength={500} value={goal} disabled={busy} onChange={e => editGoal(e.target.value)}
        className="min-h-20 font-normal" placeholder="e.g. When a lookup times out, keep the payment status unknown." />
      <span className={small + " font-normal"}>Leave out sensitive details. Review the draft before saving it.</span>
    </label>
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-1">
      <AgentFields task={task} label="Experiment" disabled={busy} />
      <span className={small}>{task.active?.local ? "Local model" : "Usage charges may apply."}</span>
    </div>
    <DialogFooter>
      <Button variant="outline" disabled={busy} onClick={back}>Back to plan</Button>
      <Button disabled={!task.active || !goal.trim() || busy} loading={busy} onClick={() =>
        generate(() => task.ask<Draft>("propose_reading_change", { quote: excerpt.quote, goal: goal.trim() }))}>Send for draft</Button>
    </DialogFooter>
  </>
}

export default function ReadingExperiment({ project, excerpt, close }: Props) {
  const windows = useNativeWindows()
  const projects = useCall<Project[]>(project ? "projects" : null)
  const projectName = projects.data?.find(p => p.folder === project)?.name
  const cases = useCall<TraceSummary[]>(project ? "traces" : null, { project })
  const failures = cases.data?.filter(t => taskOutcome(t) === "fail")
  const [review, setReview] = useState<Review>()
  const [draft, setDraft] = useState<Draft>()
  const [threshold, setThreshold] = useState("")
  const [request, setRequest] = useState(false)
  const [goal, setGoal] = useState("")
  const [previous, setPrevious] = useState<{ draft: Draft; threshold: string }>()
  const [changed, setChanged] = useState(false)
  const [discard, setDiscard] = useState<"close" | "pick">()
  const [result, setResult] = useState<{ trace: Trace; saved: boolean }>()
  const action = useAction()
  const busy = action.going
  function reset() {
    setDiscard(undefined)
    setReview(undefined)
    setDraft(undefined)
    setPrevious(undefined)
    setRequest(false)
    setGoal("")
    setChanged(false)
    action.clear()
    cases.reload()
  }
  function dismiss() {
    if (busy) return
    if (discard) setDiscard(undefined)
    else if (request) { setRequest(false); action.clear() }
    else if (!result && (changed || goal.trim())) setDiscard("close")
    else close()
  }
  function choose(row: TraceSummary) {
    if (!project || busy) return
    void action.run(async () => {
      if (row.changeKind) {
        const trace = await call<Trace>("trace", { project, id: row.id })
        if (!trace.changeKind || trace.revision !== row.revision) return reset()
        setResult({ trace, saved: false })
        return
      }
      const preview = await call<Preview>("preview_reading_experiment", { project, id: row.id, revision: row.revision, excerpt })
      setReview({ row, preview })
      setDraft({ kind: preview.kind, note: preview.note, metric: preview.metric, target: preview.target })
      setThreshold(preview.threshold?.toString() ?? "")
    })
  }
  function edit(changes: Partial<Draft>) {
    if (!draft) return
    setChanged(true)
    if (changes.metric && changes.metric !== draft.metric) setThreshold("")
    setDraft({ ...draft, ...changes })
  }
  const validGoal = threshold === "" || (Number.isFinite(Number(threshold)) && Number(threshold) >= 0 && Number(threshold) <= 100)
  const ready = !!draft?.note.trim() && !!draft.target.trim() && validGoal && !busy
  function save() {
    if (!review || !ready || !draft || !project) return
    const { row, preview } = review
    void action.run(async () => {
      const trace = await call<Trace>("save_reading_experiment", {
        project, id: row.id, revision: row.revision, excerpt, stamp: preview.stamp, ...draft,
        threshold: draft.metric === "reliability" || threshold === "" ? null : Number(threshold)
      })
      setResult({ trace, saved: true })
    })
  }
  return <Dialog open onOpenChange={open => { if (!open) dismiss() }}>
    <DialogContent showCloseButton={!busy} className="gap-4 p-4 text-xm [overflow-wrap:anywhere] sm:max-w-xl sm:p-6">
      {discard ? <>
        <DialogHeader><DialogTitle>Discard this draft?</DialogTitle><DialogDescription>Nothing has been saved to the case.</DialogDescription></DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={() => setDiscard(undefined)}>Keep editing</Button>
          <Button variant="destructive" onClick={discard === "pick" ? reset : close}>Discard</Button>
        </DialogFooter>
      </> : result && project ? <NextSteps {...result} cases={cases.data ?? []} project={project} close={close} />
        : request && project && draft ? <Proposal project={project} excerpt={excerpt} goal={goal} editGoal={setGoal} busy={busy} back={dismiss}
          generate={work => void action.run(async () => {
            edit(await work())
            setPrevious({ draft, threshold })
            setRequest(false)
          })} />
        : <>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2"><FlaskConical className="size-5" />Plan an experiment</DialogTitle>
            <DialogDescription>{review ? "Review the change and how you’ll measure it." : "Test this method against a failed case" + (projectName ? " in " + projectName : "") + "."}</DialogDescription>
          </DialogHeader>
          <Method excerpt={excerpt} />
          {!project ? <>
            <p>Open a project from the Projects menu to choose a failed case. You can save the passage in Highlights first.</p>
            <DialogFooter><Button variant="outline" onClick={close}>Back to reading</Button></DialogFooter>
          </>
            : !review || !draft ? <>
              <div className="grid gap-2">
                {!cases.data && !cases.problem && <p role="status">Loading project cases…</p>}
                {failures && (failures.length ? <>
                  <label className={field}>Failed case
                    <select aria-label="Failed case" className={select} disabled={busy} value="" onChange={event => {
                      const row = failures.find(item => item.id === event.target.value)
                      if (row) choose(row)
                    }}>
                      <option value="">Choose a failed case</option>
                      {failures.map(row => <option key={row.id} value={row.id}>{row.name} · {row.version}{row.changeKind ? " · Existing plan" : row.use !== "regression" ? " · Needs label" : ""}</option>)}
                    </select>
                  </label>
                  <p className={small}>Selecting a case prepares a local draft. Existing plans open for review.</p>
                </> : <p>No failed cases in this project. <a href={at("eval")} className="underline underline-offset-2" onClick={close}>Review tasks</a></p>)}
                <ProblemNote problem={cases.problem} />
              </div>
              <DialogFooter><Button variant="outline" disabled={busy} onClick={close}>Back to reading</Button></DialogFooter>
            </> : <>
              <div className="flex items-start justify-between gap-2 border-y py-3">
                <Baseline {...review} project={project} />
                <Button size="xs" variant="ghost" disabled={busy} onClick={() => changed || goal.trim() ? setDiscard("pick") : reset()}><ArrowLeft />Change case</Button>
              </div>
              <fieldset disabled={busy} className="grid min-w-0 gap-3">
                <div className="grid min-w-0 grid-cols-2 gap-3">
                  <label className={field}>What to change
                    <select className={select} value={draft.kind} onChange={e => edit({ kind: e.target.value as Draft["kind"] })}>
                      {Object.entries(changeKinds).map(([value, name]) => <option value={value} key={value}>{name}</option>)}
                    </select>
                  </label>
                  <label className={field}>Metric
                    <select className={select} value={draft.metric} onChange={e => edit({ metric: e.target.value as Draft["metric"] })}>
                      {Object.entries(changeMetrics).map(([value, name]) => <option value={value} key={value}>{name}</option>)}
                    </select>
                  </label>
                </div>
                <label className={field}>Proposed change
                  <Textarea aria-label="Proposed change" value={draft.note} maxLength={2000} onChange={e => edit({ note: e.target.value })}
                    className="max-h-40 min-h-16 font-normal" />
                </label>
                <label className={field}>Target
                  <Textarea aria-label="Target" value={draft.target} maxLength={500} onChange={e => edit({ target: e.target.value })}
                    className="max-h-32 min-h-16 font-normal" />
                </label>
                {draft.metric !== "reliability" && <label className="flex flex-wrap items-center justify-between gap-1">
                  {draft.metric === "correctness" ? "Minimum pass rate (%)" : "Minimum reduction in " + reductionMeasures[draft.metric] + " (%)"}
                  <Input type="number" size="sm" className="w-24" value={threshold} placeholder="Optional" min="0" max="100" step="any"
                    aria-invalid={!validGoal} onChange={e => { setChanged(true); setThreshold(e.target.value) }} />
                </label>}
                {!validGoal && <p role="alert" className="text-destructive">Enter a percentage from 0 to 100.</p>}
                <p className={small} role="status">{previous ? <>Agent draft. Check the change and target before saving.{" "}
                  <button className="text-action-ink underline underline-offset-2 focus-ring" onClick={() => {
                    setDraft(previous.draft)
                    setThreshold(previous.threshold)
                    setPrevious(undefined)
                  }}>Restore previous draft</button></> :
                  review.preview.methodMatched ? "Local draft. Saving keeps the selected passage with the plan in this project." :
                  "Local starter based on this failure. Adapt it to the passage before saving."}</p>
              </fieldset>
              <DialogFooter>
                {!windows && <Button variant="outline" className="sm:mr-auto" disabled={busy} onClick={() => { action.clear(); setRequest(true) }}><Bot />Draft with agent</Button>}
                <Button variant="ghost" disabled={busy} onClick={dismiss}>Cancel</Button>
                <Button disabled={!ready} loading={busy} onClick={save}>Save experiment</Button>
              </DialogFooter>
            </>}
        </>}
      {!discard && !result && <ProblemNote problem={action.problem}>
        {!request && <Button size="xs" variant="link" onClick={() => changed ? setDiscard("pick") : reset()}>Reload cases</Button>}
      </ProblemNote>}
    </DialogContent>
  </Dialog>
}
