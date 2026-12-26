import { useEffect, useRef, useState } from "react"
import { ArrowLeftRight, ArrowUpRight, Play } from "lucide-react"
import { call, ended, Problem, type Run, type Task, useAction, useCall } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Stat, StatLabel, StatValue } from "@/components/ui/stat"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { cn } from "@/lib/utils"
import { count, shortModel } from "@/lib/words"
import { Panel, ProblemNote, TaskLine } from "@/parts/state"
import type { TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

type Pair = { name: string; before: TraceSummary | null; after: TraceSummary | null; change: "regressed" | "fixed" | "same" | "changed" | "missing" | "unknown" }
type Suite = { stamp: string; inputs: { id: string; prompt: string }[] }
type Answer = { id: string; response: string }
type Score = { version: string; scored: number; missing: number }
type Props = { selectedRun?: string; project: string; runs: Run[]; traces: TraceSummary[]; reload: () => void }

const changes = { regressed: "Regressed", fixed: "Fixed", changed: "Case changed", missing: "Missing", unknown: "Unscored", same: "Unchanged" }
const order = Object.keys(changes) as Pair["change"][]
const outcomes = { pass: "Pass", fail: "Fail", unknown: "Unscored" }

function ResultLink({ trace }: { trace: TraceSummary | null }) {
  if (!trace) return <span className="text-muted-foreground">Missing</span>
  return (
    <a href={at("eval", trace.id)} aria-label={`${trace.name} in ${trace.version}, ${outcomes[trace.outcome]}`}
      className={cn("inline-flex items-center gap-1 rounded-sm underline-offset-4 focus-ring hover:underline",
        trace.outcome === "pass" ? "text-success" : trace.outcome === "fail" ? "text-destructive" : "text-muted-foreground")}>
      {outcomes[trace.outcome]}<ArrowUpRight className="size-3.5" aria-hidden="true" />
    </a>
  )
}

function Change({ change }: { change: Pair["change"] }) {
  const variant = change === "regressed" ? "danger" : change === "fixed" ? "success" : change === "same" ? "secondary" : "warning"
  return <Badge variant={variant}>{changes[change]}</Badge>
}

function Comparison({ rows }: { rows: Pair[] }) {
  const [filter, setFilter] = useState("all")
  const [query, setQuery] = useState("")
  const [limit, setLimit] = useState(50)
  const comparable = rows.filter(p => ["same", "fixed", "regressed"].includes(p.change))
  const omitted = rows.length - comparable.length
  const passed = (side: "before" | "after") => comparable.length ? `${comparable.filter(p => p[side]?.outcome === "pass").length} / ${comparable.length}` : "–"
  const total = (change: Pair["change"]) => rows.filter(p => p.change === change).length
  const visible = rows.filter(p => (filter === "all" || p.change === filter) && p.name.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => order.indexOf(a.change) - order.indexOf(b.change))

  return (
    <div className="grid min-w-0 gap-6">
      <section aria-label="Comparable cases" className="grid gap-2">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-(--radius-panel) border border-border bg-border lg:grid-cols-4">
          <Stat className="bg-card p-4"><StatLabel>Baseline passed</StatLabel><StatValue>{passed("before")}</StatValue></Stat>
          <Stat className="bg-card p-4"><StatLabel>Candidate passed</StatLabel><StatValue>{passed("after")}</StatValue></Stat>
          <Stat className="bg-card p-4"><StatLabel>Regressed</StatLabel><StatValue className={total("regressed") ? "text-destructive" : ""}>{total("regressed")}</StatValue></Stat>
          <Stat className="bg-card p-4"><StatLabel>Fixed</StatLabel><StatValue className={total("fixed") ? "text-success" : ""}>{total("fixed")}</StatValue></Stat>
        </div>
        <p className="text-xs text-muted-foreground">
          {omitted > 0 ? `Excluded ${count(omitted, "case")} from both scores. A case was missing, changed or unscored.` : "Both scores cover the same inputs and expected answers."}
        </p>
      </section>
      <section className="grid min-w-0 gap-3">
        <SectionHeader title="Cases" actions={<>
          <Input size="sm" type="search" aria-label="Find a case" placeholder="Find a case" className="w-40 max-w-full" value={query} onChange={e => { setQuery(e.target.value); setLimit(50) }} />
          <Select value={filter} onValueChange={value => { setFilter(value); setLimit(50) }}>
            <SelectTrigger size="sm" aria-label="Filter changes"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All changes · {rows.length}</SelectItem>
              {order.map(change => <SelectItem value={change} key={change}>{changes[change]} · {total(change)}</SelectItem>)}
            </SelectContent>
          </Select>
        </>} />
        {!visible.length ? <p role="status" className="text-sm text-muted-foreground">No cases match these filters.</p> : <>
          <Table aria-label="Cases by version">
            <TableHeader><TableRow>
              <TableHead className="w-2/5 pl-0">Case</TableHead><TableHead>Baseline</TableHead><TableHead>Candidate</TableHead><TableHead className="pr-0 max-sm:hidden">Change</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {visible.slice(0, limit).map(p => <TableRow key={p.name}>
                <TableCell className="min-w-24 pl-0 whitespace-normal [overflow-wrap:anywhere]">
                  <a className="rounded-sm font-medium underline-offset-4 focus-ring hover:underline" href={at("eval", (p.after ?? p.before)!.id)}>{p.name}</a>
                  <span className="mt-1 block sm:hidden"><Change change={p.change} /></span>
                </TableCell>
                <TableCell><ResultLink trace={p.before} /></TableCell>
                <TableCell><ResultLink trace={p.after} /></TableCell>
                <TableCell className="pr-0 max-sm:hidden"><Change change={p.change} /></TableCell>
              </TableRow>)}
            </TableBody>
          </Table>
          {visible.length > limit && <Button variant="outline" className="w-fit" onClick={() => setLimit(n => n + 50)}>Show more cases</Button>}
        </>}
      </section>
    </div>
  )
}

/** Read only the two columns needed for scoring. Never copy an answer file into project uploads. */
async function readAnswers(file: File): Promise<Answer[]> {
  if (file.size > 8 * 1024 * 1024) throw new Error("Choose an answers file of at most 8 MiB.")
  const bytes = await file.arrayBuffer()
  let text: string
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes) } catch { throw new Error("Save the answers as UTF-8 JSONL and try again.") }
  const answers: Answer[] = []
  for (const [i, line] of text.split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    let row: { id?: unknown; response?: unknown } | null
    try { row = JSON.parse(line) } catch { throw new Error(`Check the JSON on line ${i + 1}.`) }
    if (typeof row?.id !== "string" || typeof row.response !== "string") throw new Error(`Line ${i + 1} needs an id and a response, both as text.`)
    if (answers.length >= 5000) throw new Error("Use at most 5,000 answers at once.")
    answers.push({ id: row.id, response: row.response })
  }
  if (!answers.length) throw new Error("The file has no answers.")
  return answers
}

function NewVersion({ project, selectedRun, baseline, versions, runs, onClose, onScore }: {
  project: string; selectedRun?: string; baseline: string; versions: string[]; runs: Run[]; onClose: () => void; onScore: (score: Score) => void
}) {
  const windows = useNativeWindows()
  const available = runs.filter(r => r.state === "finished" && r.origin === "made here" && !r.computer).reverse()
  const [version, setVersion] = useState("")
  const initial = available.find(r => r.run === selectedRun)?.run
  const [mode, setMode] = useState(!windows && initial ? "local" : "file")
  const [base, setBase] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [run, setRun] = useState(initial ?? "")
  const [suite, setSuite] = useState<Suite | null>(null)
  const [task, setTask] = useState<Task | null>(null)
  const { run: load, problem: loadProblem } = useAction()
  const act = useAction()
  const duplicate = versions.includes(version.trim())
  const local = mode === "local"

  // Pin the inputs and their stamp together for the entire dialog, even if another window edits a case.
  useEffect(() => {
    void load(async () => setSuite(await call<Suite>("regression_suite", { project, version: baseline })))
  }, [load, project, baseline])

  async function ask(inputs: Suite["inputs"]) {
    const pending = await call<Task>("ask", { project, run, base, questions: inputs })
    setTask(pending)
    for (;;) {
      const state = await call<Task<{ answers: Answer[] }>>("task", { id: pending.id, wait: 2 })
      setTask(state)
      if (state.state === "done") return state.result!.answers.map(({ id, response }) => ({ id, response }))
      if (ended(state.state)) throw new Problem(state.reason, state.code ?? "tool_failed", state.detail, state.link)
    }
  }

  const ready = suite && version.trim() && !duplicate && (local ? available.some(r => r.run === run) : !!file)
  return (
    <Dialog open onOpenChange={open => { if (!open && !act.going) onClose() }}>
      <DialogContent className="sm:max-w-2xl" showCloseButton={!act.going}>
        <DialogHeader>
          <DialogTitle>Score a new version</DialogTitle>
          <DialogDescription className="[overflow-wrap:anywhere]">
            Compare answers against {baseline} by exact match, ignoring outer whitespace. Bluefold saves responses as labels in this project. It does not upload raw logs or replay tool calls.
          </DialogDescription>
        </DialogHeader>
        <ProblemNote problem={loadProblem} />
        {!suite && !loadProblem && <p className="text-sm text-muted-foreground" role="status">Loading cases…</p>}
        {suite && <>
          <CodeBlock title={`${count(suite.inputs.length, "input")} · JSONL`} label="Inputs as JSONL" code={suite.inputs.map(q => JSON.stringify(q)).join("\n")} wrap className="[--code-height:9rem]" />
          <Field>
            <FieldLabel htmlFor="score-version">New version</FieldLabel>
            <Input id="score-version" value={version} maxLength={40} placeholder="Version or run name" disabled={act.going} aria-invalid={duplicate} onChange={e => setVersion(e.target.value)} />
            {duplicate && <FieldError>This version already has results. Choose a new name.</FieldError>}
          </Field>
          {!windows && <SegmentedControl aria-label="Answer source" value={mode} disabled={act.going} onValueChange={v => { setMode(v); act.clear(); setFile(null) }}>
            <SegmentedControlItem value="file">Import answers</SegmentedControlItem>
            <SegmentedControlItem value="local">Local run</SegmentedControlItem>
          </SegmentedControl>}
          {local ? <Field>
            <FieldLabel htmlFor="score-run">Trained model</FieldLabel>
            <Select value={run} onValueChange={setRun} disabled={act.going || !available.length}>
              <SelectTrigger id="score-run"><SelectValue placeholder={available.length ? "Choose a finished run" : "No finished local runs"} /></SelectTrigger>
              <SelectContent>{available.map(r => <SelectItem key={r.run} value={r.run}>{r.run} · {shortModel(r.model)}</SelectItem>)}</SelectContent>
            </Select>
            <SegmentedControl aria-label="Weights" value={base ? "base" : "trained"} onValueChange={v => setBase(v === "base")} disabled={act.going}>
              <SegmentedControlItem value="base">Base model</SegmentedControlItem>
              <SegmentedControlItem value="trained">After training</SegmentedControlItem>
            </SegmentedControl>
            <FieldDescription>Asking loads the selected model on this computer for up to five idle minutes. It answers the inputs directly, without the original agent or its tools.</FieldDescription>
          </Field> : <Field>
            <FieldLabel htmlFor="score-file">Answers file</FieldLabel>
            <FieldDescription>Copy the inputs above to your test environment. Return one JSON object per line with the same id and a response, both as text. Missing cases stay out of both scores.</FieldDescription>
            <code className="text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{JSON.stringify({ id: suite.inputs[0].id, response: "..." })}</code>
            <Input id="score-file" type="file" accept=".jsonl,.ndjson" disabled={act.going} onChange={e => { setFile(e.target.files?.[0] ?? null); act.clear() }} />
            {windows && <FieldDescription>To test a locally trained model, open Bluefold in WSL2.</FieldDescription>}
          </Field>}
        </>}
        {task && act.going && !ended(task.state) && <TaskLine task={task} onCancel={() => setTask(null)} />}
        <ProblemNote problem={act.problem} />
        <DialogFooter>
          <Button variant="outline" disabled={act.going} onClick={onClose}>Cancel</Button>
          <Button loading={act.going} disabled={!ready} onClick={() => void act.run(async () => {
            if (!ready || !suite) return
            setTask(null)
            const answers = local ? await ask(suite.inputs) : await readAnswers(file!)
            onScore(await call<Score>("score_traces", { project, baseline, version: version.trim(), stamp: suite.stamp, answers }))
          })}>{local ? "Ask and score" : "Score answers"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Version({ label, version, versions, onChange }: { label: string; version: string; versions: string[]; onChange: (version: string) => void }) {
  return (
    <Field>
      <FieldLabel htmlFor={label}>{label}</FieldLabel>
      <Select value={version} onValueChange={onChange}>
        <SelectTrigger id={label}><SelectValue /></SelectTrigger>
        <SelectContent>{versions.map(v => <SelectItem key={v} value={v}>{v}</SelectItem>)}</SelectContent>
      </Select>
    </Field>
  )
}

export function RegressionPage({ project, selectedRun, runs, traces, reload }: Props) {
  const cases = traces.filter(t => t.use === "regression")
  const versions = [...new Set(cases.map(t => t.version))]
  const [selection, setSelection] = useState<string[]>([])
  const [baseline, setBaseline] = useState("")
  const [score, setScore] = useState<Score | null>(null)
  const before = versions.includes(selection[0]) ? selection[0] : versions[1] ?? versions[0]
  const after = versions.includes(selection[1]) && selection[1] !== before ? selection[1] : versions.find(v => v !== before)
  const comparison = useCall<Pair[]>(after ? "compare_traces" : null, { project, before, after })
  const revision = cases.filter(t => t.version === before || t.version === after).map(t => t.id + "-" + t.revision).join()
  const refresh = comparison.reload
  const last = useRef({ before, after, revision })
  useEffect(() => {
    // useCall already fetches on a version change. Recheck the same pair when a label changes.
    if (before === last.current.before && after === last.current.after && revision !== last.current.revision) refresh()
    last.current = { before, after, revision }
  }, [before, after, refresh, revision])

  function select(left: string, right: string) {
    setSelection([left, right])
    setScore(null)
  }

  return (
    <div className="grid min-w-0 gap-6">
      <PageHeader title="Regression" description="Check the same cases across versions. Open either answer to inspect the recorded steps."
        actions={before && <Button onClick={() => setBaseline(before)}><Play aria-hidden="true" />Score a new version</Button>} />
      {!before ? (
        <Panel title="Start with one labelled case" description="Open a trace, enter its input and expected answer, and save it for regression. You can then score another version on the same inputs.">
          <Button variant="outline" asChild><a href={at("eval")}>Open monitor</a></Button>
        </Panel>
      ) : <>
        {cases.some(t => t.example && (t.version === before || t.version === after)) && <Badge variant="secondary">Includes example cases</Badge>}
        {score && <p role="status" className="text-sm [overflow-wrap:anywhere]">Saved {count(score.scored, "answer")} for {score.version}. {score.missing > 0 && `${count(score.missing, "case")} missing.`}</p>}
        {after ? <>
          <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-end gap-2 sm:gap-4">
            <Version label="Baseline" version={before} versions={versions} onChange={v => select(v, v === after ? before : after)} />
            <Button size="icon" variant="ghost" className="h-field" aria-label="Swap versions" onClick={() => select(after, before)}><ArrowLeftRight aria-hidden="true" /></Button>
            <Version label="Candidate" version={after} versions={versions} onChange={v => select(v === before ? after : before, v)} />
          </div>
          <ProblemNote problem={comparison.problem} />
          {comparison.data ? <Comparison key={JSON.stringify([before, after])} rows={comparison.data} /> : !comparison.problem && <p role="status" className="text-sm text-muted-foreground">Comparing cases…</p>}
        </> : <Panel title={<span className="[overflow-wrap:anywhere]">Baseline · {before}</span>} description="Score a new version or add a trace with the same case name, input and expected answer under another version.">
          <ul className="divide-y divide-border">{cases.map(t => <li key={t.id} className="flex justify-between gap-4 py-3 text-sm"><span className="min-w-0 [overflow-wrap:anywhere]">{t.name}</span><ResultLink trace={t} /></li>)}</ul>
        </Panel>}
      </>}
      {baseline && <NewVersion selectedRun={selectedRun} project={project} baseline={baseline} versions={versions} runs={runs} onClose={() => setBaseline("")}
        onScore={result => { setBaseline(""); setSelection([baseline, result.version]); setScore(result); reload() }} />}
    </div>
  )
}
