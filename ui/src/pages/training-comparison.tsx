import { useEffect, useState } from "react"
import { ArrowLeftRight, ChevronRight, RefreshCw } from "lucide-react"
import { call, useAction, useCall, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { count, loss, shortModel } from "@/lib/words"
import { ProblemNote } from "@/parts/state"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"

const outcomes = {
  regressed: "Regressed", fixed: "Fixed", failing: "Still failing", retained: "Stayed correct",
  capped: "Capped", unverified: "Unverified"
}
const order = Object.keys(outcomes) as (keyof typeof outcomes)[]
const decisions = { advance: "Advance to held-out", revise: "Revise", keep_baseline: "Keep baseline" }
const heldOut = "The built-in held-out check compares the candidate with its own base model."
type Outcome = keyof typeof outcomes
type Setting = string | number | boolean | null
type Comparison = {
  example?: boolean; candidate: string; baseline: string | null; stamp: string; reviewId?: string; comparable: boolean
  reasons: string[]; notes: string[]; nextStep: string
  changes: { key: string; label: string; before: Setting; after: Setting }[]
  loss: { before: number; after: number; delta: number } | null
  practice: Record<Outcome, number> & { total: number; paired: number; before: number | null; after: number | null }
  cases: { id: string; outcome: Outcome }[]
}
type Review = { id: string; decision: keyof typeof decisions; note: string; created: string; comparison: Comparison; stale: boolean }
type Case = { question: string; right: string; before: string; after: string }
type Props = { project: string | null; runs: Run[]; candidate?: string; baseline?: string; reviewId?: string }

const route = (candidate: string, baseline?: string | null) => baseline ? ["training-compare", candidate, baseline] : ["training-compare", candidate]
const pair = ({ candidate, baseline, stamp }: Comparison) => ({ candidate, baseline, stamp })

function PracticeCase({ project, data, id }: { project: string | null; data: Comparison; id: string }) {
  const { data: row, problem } = useCall<Case>(data.example ? "training_comparison_example" : "training_comparison_case", data.example ? { id } : { project, ...pair(data), id })
  if (problem) return <ProblemNote problem={problem} />
  if (!row) return <p role="status">Checking saved answers…</p>
  return <dl className="grid min-w-0 gap-3 py-2 pl-5 sm:grid-cols-2 [&_dd]:mt-1 [&_dd]:max-h-40 [&_dd]:overflow-auto [&_dd]:whitespace-pre-wrap [&_dt]:text-xs [&_dt]:text-muted-foreground">
    <div className="sm:col-span-2"><dt>Question</dt><dd>{row.question}</dd></div>
    <div className="sm:col-span-2"><dt>Expected answer</dt><dd>{row.right}</dd></div>
    <div><dt>Baseline answer</dt><dd>{row.before || "Empty answer"}</dd></div>
    <div><dt>Candidate answer</dt><dd>{row.after || "Empty answer"}</dd></div>
  </dl>
}

function Cases({ project, data }: { project: string | null; data: Comparison }) {
  const [filter, choose] = useState<Outcome | "all">("all")
  const [open, expand] = useState<string>()
  const [shown, show] = useState(6)
  const rows = filter === "all" ? order.flatMap(key => data.cases.filter(c => c.outcome === key))
    : data.cases.filter(c => c.outcome === filter)
  function select(value: typeof filter) {
    choose(value)
    expand(undefined)
    show(6)
  }
  return <section aria-label="Practice cases" className="grid min-w-0 gap-2">
    <div role="group" aria-label="Filter cases" className="flex flex-wrap gap-1 tabular-nums">
      <Button variant="ghost" size="sm" aria-pressed={filter === "all"} onClick={() => select("all")}>All cases</Button>
      {order.map(key => data.practice[key] > 0 &&
        <Button key={key} variant="ghost" size="sm" aria-pressed={filter === key} onClick={() => select(key)}
          className={key === "regressed" ? "text-destructive" : undefined}>{outcomes[key]}</Button>)}
    </div>
    <ul className="min-w-0 divide-y divide-border border-y border-border">
      {rows.slice(0, shown).map(({ id, outcome }) => <li key={id}>
        <button type="button" aria-label={"Case " + id + " · " + outcomes[outcome]} aria-expanded={id === open}
          onClick={() => expand(id === open ? undefined : id)}
          className="flex w-full items-center gap-2 rounded-sm py-1.5 text-left focus-ring hover:bg-muted">
          <ChevronRight aria-hidden className={cn("size-3.5 shrink-0 text-muted-foreground", id === open && "rotate-90")} />
          <span className="min-w-0 flex-1 truncate" title={id}>{id}</span>
          <span className={cn("text-muted-foreground", outcome === "regressed" && "text-destructive", outcome === "fixed" && "text-success")}>
            {outcomes[outcome]}
          </span>
        </button>
        {id === open && <PracticeCase project={project} data={data} id={id} />}
      </li>)}
    </ul>
    {rows.length > shown && <Button variant="ghost" size="sm" className="justify-self-start" onClick={() => show(shown + 30)}>Show more cases</Button>}
  </section>
}

function setting(value: Setting) {
  if (value === null) return "—"
  if (typeof value === "boolean") return value ? "On" : "Off"
  if (typeof value === "string" && /^[a-f0-9]{40,64}$/.test(value)) {
    return <span className="font-mono text-xs" title={value}>{value.slice(0, 10)}…</span>
  }
  return value
}

function Results({ data, review }: { data: Comparison; review?: Review }) {
  const windows = useNativeWindows()
  const p = data.practice
  const delta = data.loss?.delta
  return <section aria-label="Practice results" className="grid min-w-0 gap-2 border-t border-border pt-4">
    <SectionHeader title="Practice results" actions={!data.example && !review?.stale && <>
      {data.baseline && <Button asChild variant="ghost" size="sm"><a href={at("runs", data.baseline)}>Open baseline</a></Button>}
      <Button asChild variant="outline" size="sm"><a href={at("runs", data.candidate)}>Open candidate</a></Button>
    </>} />
    <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1 tabular-nums">
      {p.paired > 0 && <span className="font-medium">Exact matches {p.before} → {p.after} of {p.paired}</span>}
      <span>{p.paired} of {p.total} paired</span>
      {data.loss && <span>Practice loss {loss(data.loss.before)} → {loss(data.loss.after)}
        {delta != null && delta !== 0 && " (" + (delta > 0 ? "+" : "−") + loss(Math.abs(delta)) + ")"}
      </span>}
    </div>
    {p.paired > 0 && <p className="tabular-nums">
      <span className={p.regressed ? "text-destructive" : undefined}>{count(p.regressed, "regression")}</span> · {p.fixed} fixed · {p.failing} still failing · {p.retained} stayed correct
    </p>}
    {(p.capped > 0 || p.unverified > 0) && <p className="text-warning">
      {[p.capped > 0 && p.capped + " capped", p.unverified > 0 && p.unverified + " unverified"].filter(Boolean).join(" · ")}
    </p>}
    {data.changes.length > 0 && <details>
      <summary className="w-fit cursor-pointer rounded-sm font-medium focus-ring">{count(data.changes.length, "difference")} between runs</summary>
      <table className="mt-2 w-full table-fixed text-left tabular-nums">
        <thead className="text-xs text-muted-foreground"><tr><th>Setting</th><th>Baseline</th><th>Candidate</th></tr></thead>
        <tbody>{data.changes.map(c => <tr key={c.key} className="border-t border-border align-top [&>*]:py-1.5 [&>*]:pr-2">
          <th scope="row" className="font-normal">{c.label}</th><td>{setting(c.before)}</td><td>{setting(c.after)}</td>
        </tr>)}</tbody>
      </table>
    </details>}
    {data.reasons.map(reason => <p key={reason} className="text-warning">{reason}</p>)}
    {data.notes.map(note => <p key={note} className="text-xs text-muted-foreground">{note}</p>)}
    {!review && !data.reasons.includes(data.nextStep) && <p>{data.nextStep}</p>}
    {review && !review.stale && review.decision === "advance" && <p>{heldOut} Use fresh test questions.</p>}
    {review && !review.stale && review.decision === "revise" && <p>{windows
      ? "Use WSL 2 to plan a new trial."
      : "Open the candidate and choose Plan a trial or Review trial on supported local runs. Change one setting and repeat."}</p>}
  </section>
}

function Decision({ project, data, refresh }: { project: string; data: Comparison; refresh: () => void }) {
  const [decision, choose] = useState("")
  const [note, write] = useState("")
  const action = useAction()
  const canAdvance = data.comparable && data.practice.fixed > 0 && !data.practice.regressed
  function save() {
    const from = location.hash
    void action.run(async () => {
      const { id } = await call<{ id: string }>("record_training_review", { project, ...pair(data), decision, note })
      if (from === location.hash) go("training-review", id)
    })
  }
  if (data.reviewId) return <Button variant="outline" className="justify-self-start" asChild>
    <a href={at("training-review", data.reviewId)}>View saved review</a>
  </Button>
  if (!data.practice.paired) return null
  return <section className="grid min-w-0 gap-3">
    <SectionHeader title="Decision" description={canAdvance ? data.baseline && heldOut :
      "Advancing requires a complete comparison with at least one fix and no regressions."} />
    <RadioGroup aria-label="Decision" className="flex flex-wrap gap-x-5 gap-y-2" value={decision} onValueChange={choose} disabled={action.going}>
      {Object.entries(decisions).map(([value, label]) => {
        const blocked = value === "advance" && !canAdvance
        return <label key={value} className={cn("flex items-center gap-2", blocked ? "text-muted-foreground" : "cursor-pointer")}>
          <RadioGroupItem value={value} aria-label={label} disabled={blocked || action.going} />{label}
        </label>
      })}
    </RadioGroup>
    <Textarea aria-label="Note (optional)" maxLength={2000} placeholder="Note (optional)" className="min-h-12"
      value={note} onChange={e => write(e.target.value)} disabled={action.going} />
    <ProblemNote problem={action.problem}>
      <Button variant="outline" size="sm" onClick={() => { action.clear(); refresh() }}>Reload results</Button>
    </ProblemNote>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="text-xs text-muted-foreground">Saves this decision locally. The held-out test stays untouched.</p>
      <Button size="sm" loading={action.going} disabled={!decision} onClick={save}>Save review</Button>
    </div>
  </section>
}

function RunChoice({ label, runs, selected, choose }: { label: string; runs: Run[]; selected?: string; choose: (run: string) => void }) {
  return <div className="grid min-w-0 gap-1.5">
    <span className="text-xs text-muted-foreground">{label}</span>
    <Select value={selected || "base"} onValueChange={choose}>
      <SelectTrigger aria-label={label} className="w-full min-w-0"><SelectValue /></SelectTrigger>
      <SelectContent position="popper" className="max-w-[min(26rem,85vw)]">
        {label === "Baseline" && <SelectItem value="base">Base model</SelectItem>}
        {runs.map(run => <SelectItem key={run.run} value={run.run}>
          <span className="truncate">{run.run} · {shortModel(run.model)} · {run.method?.toUpperCase()}</span>
        </SelectItem>)}
      </SelectContent>
    </Select>
  </div>
}

function Live({ project, runs, candidate, baseline }: { project: string; runs: Run[]; candidate: string; baseline?: string }) {
  const { data, problem, reload } = useCall<Comparison>("training_comparison", { project, candidate, baseline })
  const other = runs.filter(r => r.run !== candidate)
  return <>
    <div className="grid min-w-0 items-end gap-2 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
      <RunChoice label="Baseline" runs={other} selected={baseline} choose={run => go(...route(candidate, run === "base" ? null : run))} />
      <Button variant="ghost" size="icon-sm" className="hidden sm:inline-flex" disabled={!baseline} aria-label="Swap runs"
        onClick={() => { if (baseline) go("training-compare", baseline, candidate) }}><ArrowLeftRight /></Button>
      <RunChoice label="Candidate" runs={runs} selected={candidate} choose={run => go(...route(run, run === baseline ? candidate : baseline))} />
    </div>
    <ProblemNote problem={problem} />
    {!data && !problem && <p role="status">Checking practice answers…</p>}
    {data && <>
      <Results data={data} />
      {data.cases.length > 0 && <Cases key={data.stamp} data={data} project={project} />}
      <Decision key={data.stamp} data={data} project={project} refresh={reload} />
    </>}
    <Button size="sm" variant="ghost" className="justify-self-start" onClick={reload}>
      <RefreshCw aria-hidden />Refresh comparison
    </Button>
  </>
}

function Saved({ project, id }: { project: string; id: string }) {
  const { data, problem } = useCall<Review>("training_review", { project, id })
  if (problem) return <ProblemNote problem={problem} />
  if (!data) return <p role="status">Checking saved review…</p>
  const { comparison, stale } = data
  return <>
    <section className="grid min-w-0 gap-2">
      <SectionHeader title={decisions[data.decision]}
        description={(comparison.baseline ?? "Base model") + " → " + comparison.candidate + " · " + new Date(data.created).toLocaleString("en")}
        actions={<Button variant="outline" size="sm" asChild><a href={at(...route(comparison.candidate, comparison.baseline))}>Compare again</a></Button>} />
      {data.note && <p className="whitespace-pre-wrap">{data.note}</p>}
      {stale ? <p className="text-warning">The original evidence changed or is unavailable. These figures describe the saved review. Compare again to inspect current answers.</p>
        : <p className="text-muted-foreground">This review records a practice decision only. Held-out results are separate.</p>}
    </section>
    <Results data={comparison} review={data} />
    {!stale && comparison.cases.length > 0 && <Cases key={id} data={comparison} project={project} />}
  </>
}

function Walkthrough() {
  const { data, problem } = useCall<Comparison>("training_comparison_example")
  return <>
    <PageHeader title="Receipt assistant" description="Simulated SFT · 120 steps compared with 60 steps. This example stays out of your experiments."
      actions={<Button variant="outline" size="sm" asChild><a href={at("watch", "example", "sft")}>View training log</a></Button>} />
    <ProblemNote problem={problem} />
    {data && <>
      <Results data={data} />
      <Cases data={data} project={null} />
      <div className="grid justify-items-start gap-2 border-t border-border pt-4">
        <h2 className="font-medium">What would you change?</h2>
        <p>Keep the original run for now. Add more pending payments to training and check the same practice receipts again.</p>
        <Button asChild size="sm"><a href={at("runs")}>Open your runs</a></Button>
      </div>
    </>}
  </>
}

export default function TrainingComparisonPage({ project, runs, candidate, baseline, reviewId }: Props) {
  const windows = useNativeWindows()
  const options = runs.filter(r => r.origin === "made here" && r.state === "finished").reverse()
  // Keep an open review on its original candidate when a newer run finishes.
  const latest = options[0]?.run
  const [initial, remember] = useState<string | undefined>(latest)
  useEffect(() => { if (!initial && latest) remember(latest) }, [initial, latest])
  const selected = candidate ?? initial ?? latest
  const available = options.some(r => r.run === selected) && (!baseline || baseline !== selected && options.some(r => r.run === baseline))
  return <div className="mx-auto grid w-full min-w-0 max-w-workspace grid-cols-1 gap-5 pb-6 text-xm [overflow-wrap:anywhere]">
    {candidate === "example" && !reviewId ? <Walkthrough /> : <>
    <PageHeader title={reviewId ? "Training review" : "Compare runs"}
      description={reviewId ? undefined : "Compare saved practice answers against the base model or another finished run."}
      actions={<Button variant="ghost" size="sm" asChild><a href={at("experiments", "training")}>All experiments</a></Button>} />
    {!project ? <p>Open a project in <Button variant="link" asChild><a href={at("home", "training")}>Post-training</a></Button> to review runs.</p>
      : reviewId ? <Saved project={project} id={reviewId} />
      : selected && available ? <Live key={project} project={project} runs={options} candidate={selected} baseline={baseline} />
      : <section className="grid gap-3 border-t border-border pt-4">
        <SectionHeader title={options.length ? "Choose a different comparison" : "Start with a finished run"}
          description={options.length ? "This pair is unavailable. Select a finished run and a different baseline." :
            "Finish a run in Bluefold and ask the practice questions before and after training."} />
        <div className="flex flex-wrap items-center gap-2">
          {options.length > 0 && <Button variant="outline" asChild><a href={at("training-compare", options[0].run)}>Choose runs</a></Button>}
          <Button variant="outline" asChild><a href={at("runs")}>View runs</a></Button>
          <Button variant="ghost" asChild><a href={at("compare")}>Compare eval files</a></Button>
        </div>
        {windows && <p className="text-muted-foreground">Use WSL 2 to train or score models on Windows.</p>}
      </section>}
    </>}
  </div>
}
