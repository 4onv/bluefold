import { useState } from "react"
import { ArrowLeft, ChevronRight } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { count } from "@/lib/words"
import { at } from "@/route"
import { EditExperiment } from "./code-launch"
import { ProblemNote } from "./state"

type Group = {
  id: number; step: number; count: number; distinct: number; min: number; max: number; conflicting: boolean
}
type Audit = {
  stamp: string; format: "verl" | "normalized" | "example"; rows: number; groups: number; comparable: number
  flat: number; identical: number; singletons: number; conflicting: number; items: Group[]
}
type Source = { path: string } | { example: true }
type Detail = { prompt: string; answers: { text: string; score: number }[] }
const flat = (g: Group) => g.count > 1 && g.min === g.max
const identical = (g: Group) => g.count > 1 && g.distinct === 1
const filters = [
  { title: "All groups", matches: () => true },
  { title: "Same reward", matches: flat },
  { title: "Identical answers", matches: identical },
  { title: "Conflicting scores", matches: (g: Group) => g.conflicting },
  { title: "Single answer", matches: (g: Group) => g.count === 1 }
]

function advice(group: Group) {
  if (group.conflicting) return "The same text received different scores. Replay the scorer with fixed inputs and check tool state, judge settings and reward weights before filtering any samples."
  if (identical(group)) return "Every answer was identical. Check for cached or duplicated generations. Try changing only the sampling seed and compare distinct answers at the same budget."
  if (flat(group)) return "Different answers received the same reward. Score them independently against the rubric. Check whether they really deserve a tie before changing the reward function."
  if (group.count === 1) return "Sample more than one answer for this prompt at the same step to compare rewards."
  return "Check whether the higher reward goes to a better answer under an independent rubric. Look for shortcuts that earn points without solving the task."
}

function Answers({ source, stamp, group }: { source: Source; stamp: string; group: Group }) {
  const { data, problem } = useCall<Detail>("training_rollouts", {...source, group: group.id, stamp})
  const [shown, show] = useState(10)
  return <div className="mb-3 grid min-w-0 gap-3 border-l-2 border-chart-4 pl-3 leading-5">
    <ProblemNote problem={problem} />
    {!data && !problem && <p role="status">Checking the selected group…</p>}
    {data && <>
      <p className="max-h-48 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{data.prompt}</p>
      <ol className="grid max-h-80 min-w-0 divide-y overflow-auto rounded-md border">
        {data.answers.slice(0, shown).map((answer, i) => <li className="grid min-w-0 grid-cols-[1fr_auto] items-start gap-3 px-3 py-2" key={i}>
          <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{answer.text || <em>Empty answer</em>}</p>
          <span className="text-xs text-muted-foreground tabular-nums">Reward {answer.score}</span>
        </li>)}
      </ol>
      {shown < data.answers.length && <Button variant="outline" size="sm" className="justify-self-start" onClick={() => show(shown + 20)}>Show more answers</Button>}
      <p>{advice(group)}</p>
      <div><EditExperiment label="Edit reward code" experiment={{ workspace: "training", name: "Reward check", rollouts: true,
        instruction: ["example" in source ? "Simulated rollout review" : "Training rollout review",
          group.distinct + " distinct answers out of " + group.count + " at step " + group.step + ". Reward range " + group.min + " to " + group.max + ".",
          advice(group), "Add a deterministic check to the attached scoring code using synthetic inputs. Preserve the rubric. Recheck training rollouts and independent practice quality."].join("\n") }} /></div>
    </>}
  </div>
}

function Groups({ data, source }: { data: Audit; source: Source }) {
  const [selected, select] = useState<number>()
  const [filter, setFilter] = useState(0)
  const [limit, show] = useState(30)
  const focus = data.items.find(item => item.conflicting) ?? data.items.find(item => flat(item) && !identical(item))
    ?? data.items.find(identical) ?? data.items[0]
  const visible = [focus, ...data.items.filter(g => g !== focus)].filter(filters[filter].matches)
  const stats = data.comparable ? data.flat + " of " + data.comparable + " repeated groups had no reward spread. " +
    data.identical + " had identical answers. " + data.conflicting + " gave identical text different scores." :
    "Each group has a single answer. There is no within-group comparison yet."
  const retest = "Retest on the same training prompts and check task quality separately on fresh practice examples."
  const plan = [
    data.format === "example" ? "Simulated rollout review" : "Training rollout review",
    count(data.rows, "answer") + " across " + count(data.groups, "prompt group") + ". " + stats,
    "Start with group " + focus.id + " at step " + focus.step + ". " + advice(focus),
    retest
  ].join("\n")
  return <section className="grid min-w-0 gap-3 border-t pt-4" aria-label="Rollout audit">
    <SectionHeader title={data.format === "example" ? "Simulated rollouts" : data.format === "verl" ? "verl rollouts" : "Training rollouts"}
      description={count(data.rows, "answer") + " · " + count(data.groups, "prompt group") + " · " + count(data.singletons, "single answer")}
      actions={<CopyButton label="Copy review plan" value={plan} />} />
    <p className="leading-5">{stats}</p>
    <div className="flex flex-wrap items-start gap-2 border-l-2 border-chart-4 pl-3">
      <p className="min-w-0 flex-1 basis-64 leading-5">{selected === focus.id ? retest : advice(focus)}</p>
      <Button size="sm" variant="outline" onClick={() => {
        setFilter(0); show(30); select(focus.id)
      }}>Inspect group {focus.id}</Button>
    </div>
    <div className="flex flex-wrap gap-1" role="group" aria-label="Filter rollout groups">
      {filters.map(({title, matches}, i) => <Button variant={i === filter ? "secondary" : "ghost"} size="sm" key={title}
        aria-pressed={i === filter} onClick={() => {setFilter(i); show(30); select(undefined)}}>
        {title} · {data.items.filter(matches).length}
      </Button>)}
    </div>
    <ul className="min-w-0 divide-y border-y">
      {visible.slice(0, limit).map(g => <li key={g.id}>
        <button className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 py-2.5 text-left tabular-nums focus-ring hover:bg-control-hover"
          aria-expanded={selected === g.id} onClick={() => select(selected === g.id ? undefined : g.id)}>
          <span className="flex min-w-36 items-center gap-1"><ChevronRight aria-hidden className={selected === g.id ? "size-3.5 rotate-90" : "size-3.5"} />
            Group {g.id} · Step {g.step}</span>
          <span className="text-muted-foreground">{g.distinct}/{g.count} distinct</span>
          <span>Reward {g.min}{g.max !== g.min && " to " + g.max}</span>
          <span className={g.conflicting ? "text-warning" : "text-muted-foreground"}>
            {g.conflicting ? "Conflicting scores" : identical(g) ? "Identical answers" : flat(g) ? "Same reward" : g.count === 1 ? "Single answer" : "Mixed rewards"}
          </span>
        </button>
        {selected === g.id && <Answers source={source} stamp={data.stamp} group={g} />}
      </li>)}
    </ul>
    {!visible.length && <p>No matching groups.</p>}
    {limit < visible.length && <Button variant="outline" className="justify-self-start" onClick={() => show(limit + 30)}>Show more groups</Button>}
    <p className="text-xs leading-5 text-muted-foreground">A group shares the exact prompt and step. Filters overlap. Tied rewards can be valid. A score alone cannot establish correctness.</p>
  </section>
}

export function TrainingRollouts() {
  const [path, setPath] = useState("")
  const [report, setReport] = useState<{data: Audit; source: Source}>()
  const action = useAction()
  function inspect(source: Source) {
    setReport(undefined)
    void action.run(async () => { setReport({source, data: await call<Audit>("training_rollouts", source)}) })
  }
  return <div className="mx-auto grid w-full min-w-0 max-w-workspace grid-cols-1 gap-4 pb-6 text-xm">
    <PageHeader title="Inspect rollouts" description="Compare answers and rewards for each training prompt at the same step."
      actions={<Button asChild variant="ghost" size="sm"><a href={at("watch")}><ArrowLeft />Training logs</a></Button>} />
    <form className="grid min-w-0 gap-2" onSubmit={e => {e.preventDefault(); if (path.trim() && !action.going) inspect({path: path.trim()})}}>
      <label htmlFor="rollout-file">Training rollouts (.jsonl)</label>
      <div className="flex min-w-0 flex-wrap gap-2">
        <Input id="rollout-file" className="min-w-44 flex-1" placeholder="~/training/rollouts/42.jsonl" autoComplete="off" spellCheck={false}
          disabled={action.going} value={path} onChange={e => { setPath(e.target.value); setReport(undefined); action.clear() }} />
        <Button type="submit" disabled={action.going || !path.trim()}>Analyze file</Button>
        <Button type="button" variant="outline" disabled={action.going} onClick={() => {setPath(""); inspect({example:true})}}>Try example</Button>
      </div>
      <p className="text-xs leading-5 text-muted-foreground">Use training data only. Keep held-out prompts separate. Inspection runs locally and leaves your files unchanged.</p>
      <details className="text-xs text-muted-foreground">
        <summary className="w-fit cursor-pointer focus-ring">Supported formats</summary>
        <p className="mt-2">Use one JSON object per line with step, input, output and score (verl) or step, prompt, completion and reward. Use text answers and one numeric score. Export Parquet to JSONL first.</p>
      </details>
    </form>
    <ProblemNote problem={action.problem} />
    {action.going && <p role="status">Grouping answers by prompt and step…</p>}
    {report && <Groups {...report} />}
  </div>
}
