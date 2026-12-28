import { useRef, useState } from "react"
import { ArrowLeft, ArrowRight, Bot, ChevronRight, ExternalLink, Plus, Search, Trash2, X } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { SectionHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { toast } from "@/components/ui/toast"
import { Textarea } from "@/components/ui/textarea"
import { ago, count } from "@/lib/words"
import { AgentFields, useAgentChoice } from "@/parts/agent-switcher"
import { ReadingOptions } from "@/parts/reading-tools"
import { ChangePlan } from "@/parts/change-plan"
import type { Paper } from "@/parts/research"
import { ReportView, original, type ResearchReport, type SearchLog, type StudySource } from "@/parts/research-report"
import { ProblemNote } from "@/parts/state"
import type { Trace, TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"

type Step = { question: string; query: string }
type Candidate = StudySource & { matches: string[] }
type History = Pick<ResearchReport, "id" | "topic" | "createdAt" | "agent">
type Props = {
  project: string | null; caseId?: string; question: string; keywords: string
  papers: Paper[]; refresh: () => void; openPaper: (paper: Paper) => void
}
const blank = { question: "", query: "" }
const work = (s: StudySource) => s.kind === "paper" ? s.id.replace(/v\d+$/, "") : s.id
const metadata = (s: StudySource) => [s.kind === "paper" ? "arXiv " + s.id : s.source, s.published].join(" · ")
const hint = "text-xs leading-5 text-muted-foreground"
const limit = 24
const differs = (paper: Paper, source: StudySource) => paper.title !== source.title || paper.abstract !== source.text
const conflict = "The library has a different title or abstract for this ID. Check the original before citing it."

// Keep the reviewed version when the same work turns up under a second query or index.
function merge(old: Candidate[], batch: StudySource[], query: string) {
  const found = new Map(old.map(row => [work(row), row]))
  for (const row of batch) {
    const previous = found.get(work(row))
    const matches = [...new Set([...(previous?.matches ?? []), query])]
    found.set(work(row), { ...(previous ?? row), matches })
  }
  return Array.from(found.values())
}

function Handoff({ report, project, caseId, papers, refresh, close }: Props & { report: ResearchReport; close: () => void }) {
  const [id, setId] = useState(caseId ?? "")
  const cases = useCall<TraceSummary[]>(project ? "traces" : null, { project })
  const trace = useCall<Trace>(project && id ? "trace" : null, { project, id })
  const experiment = report.experiment
  const paper = report.sources.find(row => row.id === experiment.sourceId && row.kind === "paper")
  const saved = paper && papers.find(p => p.id === paper.id)
  const mismatch = !!(paper && saved && differs(saved, paper))
  const [attach, setAttach] = useState(!!saved && !mismatch)
  const [ready, setReady] = useState(false)
  const action = useAction()
  const active = trace.data
  if (ready && project && active && !active.changeKind) {
    return <ChangePlan project={project} trace={active} close={close} reload={() => { close(); go("eval", active.id) }}
      suggestion={{ ...experiment, paper: attach && paper && !mismatch ? { id: paper.id, title: paper.title } : undefined }} />
  }
  return <section className="grid min-w-0 gap-2 border-t border-border pt-3 text-xm" aria-label="Review experiment">
    <label htmlFor="study-case" className="font-medium">Which case should test this change?</label>
    <select className="h-8 min-w-0 max-w-full rounded-md border border-border bg-background px-2" id="study-case" disabled={action.going}
      value={id} onChange={e => setId(e.target.value)}>
      <option value="">Choose a case</option>
      {cases.data?.map(row => <option key={row.id} value={row.id}>{row.name} · {row.version}</option>)}
    </select>
    {!cases.data?.length && cases.data && <a className="underline" href={at("eval")}>Open Monitor to import a trace first.</a>}
    {active?.changeKind && <p>This case already has a plan. <a className="underline" href={at("eval", active.id, "plan")}>Review the existing plan</a> or choose another case.</p>}
    {mismatch && <p className={hint}>{conflict} This source cannot be attached.</p>}
    {paper && !mismatch && <label className="flex items-start gap-2"><input className="mt-1" type="checkbox" checked={attach} disabled={action.going} onChange={e => setAttach(e.target.checked)} />
      {saved ? "Attach the saved paper" : "Save the paper to Library and attach it"} · {paper.title}</label>}
    <p className={hint}>Review and edit the proposal before saving. Bluefold sends no case data in this step and does not run the experiment.</p>
    <ProblemNote problem={action.problem ?? cases.problem ?? trace.problem} />
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="outline" disabled={!active || !!active.changeKind || action.going} onClick={() => void action.run(async () => {
        if (attach && paper && !mismatch) {
          if (!saved) {
            await call("save_papers", { refs: [paper.ref] })
            refresh()
          }
          // Another window may have saved a different abstract under the same ID.
          const current = (await call<Paper[]>("paper_library")).find(p => p.id === paper.id)
          if (!current || differs(current, paper)) {
            refresh()
            throw new Error(current ? conflict : "This paper was removed. Try again.")
          }
        }
        setReady(true)
      })}>Open change plan</Button>
      <Button size="sm" variant="ghost" disabled={action.going} onClick={close}>Cancel</Button>
    </div>
  </section>
}

export default function DeepResearch(props: Props) {
  const windows = useNativeWindows()
  const { active, ask, title, preference, agents, discover, looking, error } = useAgentChoice()
  const read = (source: StudySource) => {
    const saved = props.papers.find(p => p.id === source.id)
    if (saved && differs(saved, source)) {
      toast.error(conflict)
      return
    }
    props.openPaper({
      id: source.id, ref: source.ref, title: source.title, published: source.published, source: source.source,
      authors: source.authors ?? [], abstract: source.text,
    })
  }
  const history = useCall<History[]>("research_reports")
  const [topic, setTopic] = useState(props.question)
  const [steps, setSteps] = useState<Step[]>([{ question: "", query: props.keywords }])
  const [scope, setScope] = useState<SearchLog["scope"]>("public")
  const [sources, setSources] = useState<Candidate[]>([])
  const [selected, select] = useState<string[]>([])
  const [trail, setTrail] = useState<SearchLog[]>([])
  const [failures, setFailures] = useState<string[]>([])
  const [review, setReview] = useState(false)
  const [report, setReport] = useState<ResearchReport>()
  const [confirm, setConfirm] = useState(false)
  const [handoff, setHandoff] = useState(false)
  const [status, setStatus] = useState("")
  const [stopping, setStopping] = useState(false)
  const searching = useRef(false)
  const action = useAction()
  const busy = action.going
  const chosen = sources.filter(s => selected.includes(s.ref))
  const queries = [...new Set(steps.map(step => step.query.trim()).filter(Boolean))]
  const local = scope === "library"
  const question = topic.trim()
  const available = limit - trail.length
  const change = (index: number, query: string) => setSteps(steps.map((step, i) => i === index ? { ...step, query } : step))
  const start = (message: string, fn: () => Promise<void>) => {
    setStatus(message)
    void action.run(fn)
  }
  const back = () => {
    setReport(undefined)
    setConfirm(false)
    setHandoff(false)
    setReview(false)
    action.clear()
    window.scrollTo(0, 0)
  }
  const reset = () => {
    back()
    setTopic("")
    setSteps([blank])
    setSources([])
    select([])
    setTrail([])
    setFailures([])
  }
  function search() {
    const terms = queries.length ? queries : [""]
    setFailures([])
    setStopping(false)
    searching.current = true
    start("Searching…", async () => {
      for (const [i, query] of terms.entries()) {
        if (!searching.current) break
        setStatus("Searching " + (i + 1) + " of " + terms.length + " · " + (query || "Library"))
        let total = null
        try {
          const batch = await call<StudySource[]>("research_sources", { scope, query })
          total = batch.length
          setSources(old => merge(old, batch, query || "Library"))
        } catch (e) {
          setFailures(old => [...old, (query || "Library") + " · " + (e instanceof Error ? e.message : "Search failed")])
        }
        setTrail(old => [...old, { query, scope, count: total }])
      }
      searching.current = false
      setStopping(false)
    })
  }
  const progress = <>
    {busy && <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
      <span role="status">{status}</span>
      {(searching.current || stopping) && <Button size="xs" variant="outline" disabled={stopping} onClick={() => {
        searching.current = false
        setStopping(true)
      }}>{stopping ? "Stopping…" : "Stop after this search"}</Button>}
    </div>}
    <ProblemNote problem={action.problem ?? history.problem} />
  </>

  if (report) return <div className="reading-surface mx-auto grid min-w-0 max-w-[43rem] gap-5 text-xm [overflow-wrap:anywhere]">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Button size="sm" variant="ghost" disabled={busy} onClick={back}><ArrowLeft />Back to research</Button>
      <div className="flex items-center gap-1">
        <ReadingOptions />
        <Button size="sm" variant="outline" disabled={busy} onClick={reset}>New study</Button>
        <Button size="icon-sm" variant="ghost" aria-label="Delete report" title="Delete report" disabled={busy} onClick={() => setConfirm(true)}><Trash2 /></Button>
      </div>
    </div>
    {confirm && <div className="flex flex-wrap items-center gap-2 border-y border-border py-3">
      <p className="min-w-40 flex-1">Delete this local report and its excerpts? Your library and saved changes will stay.</p>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirm(false)}>Cancel</Button>
      <Button size="sm" variant="destructive" disabled={busy} onClick={() => start("Deleting…", async () => {
        await call("remove_research_report", { id: report.id })
        history.reload()
        back()
      })}>Delete</Button>
    </div>}
    {progress}
    <header className="grid gap-2">
      <h1 className="reading-title">{report.topic}</h1>
      <p className={hint}>Saved locally · {ago(report.createdAt)}</p>
    </header>
    <ReportView report={report} read={read} onFollowUp={query => {
      if (busy) return
      back()
      setTopic(report.topic)
      setTrail(report.trail)
      setScope(report.trail.at(-1)?.scope ?? "library")
      setSources(report.sources.map(s => ({ ...s, matches: ["Previous report"] })))
      select(report.sources.map(s => s.ref))
      setFailures([])
      setSteps([{ question: "Review these terms before searching for more evidence.", query }])
    }} onPlan={props.project ? () => { setHandoff(true); setConfirm(false) } : undefined} />
    {handoff && <div ref={element => { if (element) element.scrollIntoView({ block: "nearest" }) }}>
      <Handoff {...props} report={report} close={() => setHandoff(false)} />
    </div>}
  </div>

  if (review) return <div className="grid min-w-0 gap-4 text-xm [overflow-wrap:anywhere]">
    <Button variant="ghost" size="sm" className="justify-self-start" disabled={busy} onClick={() => { setReview(false); action.clear() }}><ArrowLeft />Back to sources</Button>
    <SectionHeader title="Review sources" description={question} />
    <p>Creating a report sends the question and these {chosen.length} public records to your agent. Expand each to check the fields. The request excludes notes, project files and full articles. Use a program you trust.</p>
    <ul className="divide-y divide-border">
      {chosen.map(row => <li key={row.ref} className="py-2"><details>
        <summary className="cursor-pointer font-medium">{row.title}</summary>
        <p className={hint}>{row.kind} · {row.id} · {row.published}</p>
        <p className="reading-copy mt-2">{row.text}</p>
      </details></li>)}
    </ul>
    {!windows && (agents ? <AgentFields label="Report" disabled={busy} /> : <div className="flex flex-wrap items-center gap-3">
      <Button size="sm" variant="outline" disabled={busy || looking} onClick={() => discover(true)}><Bot />{looking ? "Checking agents…" : "Choose an agent"}</Button>
      <span className={hint}>Check configured providers without sending the study.</span>
      <ProblemNote problem={error} />
    </div>)}
    <p className={hint}>One agent request. Your provider may charge for it. The report, question, search history and selected summaries will be saved locally across projects.</p>
    {progress}
    <Button className="justify-self-start" disabled={busy || !active || windows} onClick={() => start("Comparing sources and checking excerpts…", async () => {
      const output = await ask<ResearchReport>("research_brief", { topic: question, refs: chosen.map(row => row.ref), trail })
      setReport(output)
      setReview(false)
      history.reload()
      window.scrollTo(0, 0)
    })}>Create report<ArrowRight /></Button>
  </div>

  return <div className="grid min-w-0 gap-5 text-xm [overflow-wrap:anywhere]">
    <section className="grid min-w-0 gap-2">
      <div className="flex items-center justify-between gap-2">
        <label className="font-medium" htmlFor="study-question">Study question</label>
        {(!!trail.length || steps.length > 1) && <Button size="xs" variant="ghost" disabled={busy} onClick={reset}>New study</Button>}
      </div>
      <Textarea id="study-question" rows={2} maxLength={500} className="min-h-16" value={topic} disabled={busy}
        placeholder="Can we reduce retries without losing successful tasks?" onChange={e => setTopic(e.target.value)} />
      {!windows ? <div className="flex flex-wrap items-center gap-3">
        {preference && !agents ? <>
          <Button size="sm" variant="outline" disabled={busy || looking} onClick={() => discover(true)}><Bot />{looking ? "Checking agents…" : "Use " + title}</Button>
          <p className={hint + " min-w-40 flex-1"}>Check configured providers to plan searches, or enter terms yourself.</p>
          <ProblemNote problem={error} />
        </> : <>
        <Button size="sm" variant="outline" disabled={busy || !question || !active} onClick={() => start("Planning searches…", async () => {
          setSteps(await ask<Step[]>("research_plan", { topic: question }))
        })}><Bot />Plan searches</Button>
        <p className={hint + " min-w-40 flex-1"}>{active ? "Sends only your question to " + title + ". Review the terms before searching." : "Choose an agent in the toolbar to plan searches, or enter terms yourself."}</p>
        </>}
      </div> : <p className={hint}>Search and read saved reports here. Restart with WSL 2 for agent planning and synthesis.</p>}
    </section>
    <section className="grid min-w-0 gap-3 border-t border-border pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-medium">Search plan</h2>
        <SegmentedControl aria-label="Search scope" value={scope} onValueChange={value => { if (!busy) setScope(value === "library" ? "library" : "public") }}>
          <SegmentedControlItem value="public">Public papers</SegmentedControlItem>
          <SegmentedControlItem value="library">My library</SegmentedControlItem>
        </SegmentedControl>
      </div>
      {steps.map(({ question, query }, i) => <div className="grid min-w-0 gap-1" key={i}>
        {question && <label htmlFor={"search-" + i}>{question}</label>}
        <div className="flex items-center gap-1">
          <Input className="min-w-0 flex-1" id={"search-" + i} size="sm" aria-label={"Search terms " + (i + 1)} value={query} maxLength={180} autoComplete="off" disabled={busy}
            placeholder={local ? "Keywords or leave blank for recent saves" : "Keywords or arXiv ID"} onChange={e => change(i, e.target.value)} />
          {steps.length > 1 && <Button variant="ghost" size="icon-sm" disabled={busy} aria-label={"Remove search " + (i + 1)} onClick={() => setSteps(steps.filter((_, j) => j !== i))}><X /></Button>}
        </div>
      </div>)}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button size="sm" variant="ghost" disabled={busy || steps.length >= 4} onClick={() => setSteps([...steps, blank])}><Plus />Add search</Button>
        <Button size="sm" disabled={busy || !local && !queries.length || Math.max(1, queries.length) > available} onClick={search}><Search />{local ? "Search library" : "Search papers"}</Button>
      </div>
      <p className={hint}>{local ? "Search saved abstracts and blog summaries on this device. Up to 48 results per query." : "Only the terms above go to arXiv or, if unavailable, Hugging Face Papers. Up to 12 papers per query."} {available < 4 && (available ? available + " searches left." : "Start a new study to search again.")}</p>
      {progress}
      {!!failures.length && <div role="alert" className="text-destructive">{failures.map(text => <p key={text}>{text}</p>)}</div>}
      {!!trail.length && <details>
        <summary className="w-fit cursor-pointer text-muted-foreground">Search history · {trail.length} of {limit}</summary>
        {trail.map((entry, i) => <p key={i} className={hint}>{entry.scope === "library" ? "Library" : "Public"} · {entry.query || "Recent saves"} · {entry.count == null ? "Failed" : count(entry.count, "result")}</p>)}
      </details>}
    </section>
    {(!!trail.length || !!sources.length) && <section className="grid min-w-0 gap-2 border-t border-border pt-4">
      <SectionHeader title={count(sources.length, "source")} description={<span className={hint}>{chosen.length} selected · Choose 2–8 to compare. Each paper counts once.</span>}
        actions={!windows && <Button size="sm" disabled={busy || chosen.length < 2 || !question} onClick={() => {
          setReview(true); action.clear(); window.scrollTo(0, 0)
        }}>Review sources<ArrowRight /></Button>} />
      {!question && !!sources.length && <p className={hint}>Enter a study question above to review the sources.</p>}
      {!sources.length && !busy && !failures.length && <p>No matches. Try fewer terms or change the search scope.</p>}
      <ul className="divide-y divide-border">
        {sources.map(row => <li key={row.ref} className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-3 py-3">
          <input type="checkbox" aria-label={"Select " + row.title} className="mt-1" checked={selected.includes(row.ref)}
            disabled={busy || chosen.length >= 8 && !selected.includes(row.ref)} onChange={e => select(e.target.checked ? [...selected, row.ref] : selected.filter(r => r !== row.ref))} />
          <details>
            <summary className="cursor-pointer font-medium">{row.title}<span className={"block font-normal " + hint}>{metadata(row)} · {row.matches.join(" / ")}</span></summary>
            <p className="reading-copy mt-2">{row.text}</p>
            {row.kind === "paper" && <Button className="mt-2" size="xs" variant="outline" disabled={busy} onClick={() => read(row)}>Read paper</Button>}
          </details>
          {original(row) && <Button size="icon-sm" variant="ghost" asChild><a aria-label={"Open original of " + row.title} href={original(row)} target="_blank" rel="noreferrer"><ExternalLink /></a></Button>}
        </li>)}
      </ul>
    </section>}
    {!!history.data?.length && <section className="grid min-w-0 gap-2 border-t border-border pt-4">
      <SectionHeader title="Saved reports" description={<span className={hint}>Available offline across projects</span>} />
      <ul className="divide-y divide-border">
        {history.data.map(item => <li key={item.id}>
          <button className="group flex w-full min-w-0 items-center gap-3 rounded-md py-2 text-left focus-ring" disabled={busy}
            onClick={() => start("Opening report…", async () => {
              setReport(await call<ResearchReport>("research_report", { id: item.id }))
              window.scrollTo(0, 0)
            })}>
            <span className="min-w-0 flex-1"><span className="font-medium group-hover:underline">{item.topic}</span>
              <span className={"block " + hint}>{item.agent} · {ago(item.createdAt)}</span></span><ChevronRight className="size-4" />
          </button>
        </li>)}
      </ul>
    </section>}
  </div>
}
