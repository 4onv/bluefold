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
import { AnswerSignal, RewardStudy, type Signal, type SignalDetail } from "./training-reward-analysis"

type Group = {
  id: number; step: number; count: number; distinct: number; min: number; max: number; conflicting: boolean
  disagree?: boolean; tied?: boolean
}
type Audit = {
  stamp: string; format: "verl" | "normalized" | "example" | "trl"; rows: number; groups: number; comparable: number
  flat: number; identical: number; singletons: number; conflicting: number; items: Group[]
  signals: Signal[]
  coverage?: { total: number; skipped: number; scoredA: number; scoredB: number | null }
}
type Source = { path: string; reward?: string; compare_reward?: string } | { example: true; compare_reward?: "style" }
type Detail = { signals: SignalDetail[]; prompt: string; answers: { text: string; score: number; other?: number }[] }
const flat = (g: Group) => g.count > 1 && g.min === g.max
const identical = (g: Group) => g.count > 1 && g.distinct === 1
const filters = [
  { title: "All groups", matches: () => true },
  { title: "Same reward", matches: flat },
  { title: "Identical answers", matches: identical },
  { title: "Conflicting scores", matches: (g: Group) => g.conflicting },
  { title: "Single answer", matches: (g: Group) => g.count === 1 },
  { title: "Opposite rankings", matches: (g: Group) => g.disagree },
  { title: "Any ties", matches: (g: Group) => g.tied }
]

function advice(group: Group) {
  if (group.disagree) return "The two rewards rank at least one pair in opposite orders. Check scoring direction and review the pair against an independent rubric before changing the weights."
  if (group.conflicting) return "The same text received different scores. Replay the scorer with fixed inputs and check tool state, judge settings and reward weights before filtering any samples."
  if (identical(group)) return "Every answer was identical. Check for cached or duplicated generations. Try changing only the sampling seed and compare distinct answers at the same budget."
  if (flat(group)) return "Different answers received the same reward. Score them independently against the rubric. Check whether they really deserve a tie before changing the reward function."
  if (group.count === 1) return "Sample more than one answer for this prompt at the same step to compare rewards."
  return "Check whether the higher reward goes to a better answer under an independent rubric. Look for shortcuts that earn points without solving the task."
}

function Answers({ source, stamp, group, coverage, mix }: { source: Source; stamp: string; group: Group; coverage: string; mix: number }) {
  const { data, problem } = useCall<Detail>("training_rollouts", {...source, group: group.id, stamp, signals: true})
  const [shown, show] = useState(10)
  return <div className="mb-3 grid min-w-0 gap-3 border-l-2 border-chart-4 pl-3 leading-5">
    <ProblemNote problem={problem} />
    {!data && !problem && <p role="status">Checking the selected group…</p>}
    {data && <>
      <p className="max-h-48 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{data.prompt}</p>
      <ol className="grid max-h-80 min-w-0 divide-y overflow-auto rounded-md border">
        {data.answers.slice(0, shown).map((answer, i) => <li className="grid min-w-0 grid-cols-1 items-start gap-2 px-3 py-2 sm:grid-cols-[minmax(0,1fr)_auto]" key={i}>
          <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{answer.text || <em>Empty answer</em>}</p>
          <span className="text-xs text-muted-foreground tabular-nums [overflow-wrap:anywhere] sm:text-right">
            {answer.other == null ? "Reward " + answer.score : "A " + answer.score + " · B " + answer.other}
            <AnswerSignal choice={data.signals[mix]} index={i} mix={answer.other != null} />
          </span>
        </li>)}
      </ol>
      {shown < data.answers.length && <Button variant="outline" size="sm" className="justify-self-start" onClick={() => show(shown + 20)}>Show more answers</Button>}
      <p>{advice(group)}</p>
      <div><EditExperiment label="Edit reward code" experiment={{ workspace: "training", name: "Reward check", rollouts: true,
        instruction: ["example" in source ? "Simulated rollout review" : "Training rollout review",
          coverage + group.distinct + " distinct answers out of " + group.count + " at step " + group.step + ". Reward range " + group.min + " to " + group.max + ".",
          advice(group), "Add a deterministic check to the attached scoring code using synthetic inputs. Preserve the rubric. Recheck training rollouts and independent practice quality."].join("\n") }} /></div>
    </>}
  </div>
}

function Groups({ data, source }: { data: Audit; source: Source }) {
  const [selected, select] = useState<number>()
  const [filter, setFilter] = useState(0)
  const [limit, show] = useState(30)
  const compare = source.compare_reward
  const [mix, setMix] = useState(compare ? 2 : 0)
  const current = data.signals[mix]
  const switched = new Set(current.switched), lost = new Set(current.lost), gained = new Set(current.gained)
  const choices = compare ? [...filters,
    { title: "Changed winner", matches: (g: Group) => switched.has(g.id) },
    { title: "Lost spread", matches: (g: Group) => lost.has(g.id) },
    { title: "Gained spread", matches: (g: Group) => gained.has(g.id) },
  ] : filters.slice(0, -2)
  const c = data.coverage
  const retained = c ? data.rows + " of " + c.total + " answers retained. " + c.skipped + " skipped for missing scores. " : ""
  const focus = data.items.find(item => item.disagree) ?? data.items.find(item => item.conflicting) ?? data.items.find(item => flat(item) && !identical(item))
    ?? data.items.find(identical) ?? data.items[0]
  const visible = [focus, ...data.items.filter(g => g !== focus)].filter(choices[filter].matches)
  const stats = data.comparable ? data.flat + " of " + data.comparable + " repeated groups had no reward spread. " +
    data.identical + " had identical answers. " + data.conflicting + " gave identical text different scores." :
    "Each group has a single answer. There is no within-group comparison yet."
  const retest = "Retest on the same training prompts and check task quality separately on fresh practice examples."
  const plan = [
    data.format === "example" ? "Simulated rollout review" : "Training rollout review",
    (retained || count(data.rows, "answer") + " across ") + count(data.groups, "prompt group") + ". " + stats,
    "Start with group " + focus.id + " at step " + focus.step + ". " + advice(focus),
    retest
  ].join("\n")
  return <section className="grid min-w-0 gap-3 border-t pt-4" aria-label="Rollout audit">
    <SectionHeader title={data.format === "example" ? "Simulated rollouts" : data.format === "verl" ? "verl rollouts" : "Training rollouts"}
      description={count(data.rows, c ? "retained answer" : "answer") + " · " + count(data.groups, "prompt group") + " · " + count(data.singletons, "single answer")}
      actions={<CopyButton label="Copy review plan" value={plan} />} />
    {c && <div className="grid gap-1 border-l-2 border-chart-4 pl-3 leading-5">
      <p className="font-medium">{retained.trim()}</p>
      <p>Reward A scored {c.scoredA}/{c.total}{c.scoredB !== null && " · Reward B scored " + c.scoredB + "/" + c.total}</p>
      {c.skipped > 0 && <p>Groups and rankings use only answers scored by {compare ? "both rewards" : "the selected reward"}. Check whether missing scores favor a particular type of answer.</p>}
    </div>}
    <p className="leading-5">{stats}</p>
    {compare && <p className="leading-5 [overflow-wrap:anywhere]">A · {"path" in source ? source.reward ?? (data.format === "verl" ? "score" : "reward") : "accuracy"} / B · {compare}. Group ranges and conflicts use A. Opposite rankings require a strict reversal.</p>}
    {data.comparable > 0 && <RewardStudy signals={data.signals} selected={current} total={data.comparable} simulated={data.format === "example"} coverage={retained}
      select={index => { setMix(index); setFilter(0); show(30) }} />}
    <div className="flex flex-wrap items-start gap-2 border-l-2 border-chart-4 pl-3">
      <p className="min-w-0 flex-1 basis-64 leading-5">{selected === focus.id ? retest : advice(focus)}</p>
      <Button size="sm" variant="outline" onClick={() => {
        setFilter(0); show(30); select(focus.id)
      }}>Inspect group {focus.id}</Button>
    </div>
    <div className="flex flex-wrap gap-1" role="group" aria-label="Filter rollout groups">
      {choices.map(({title, matches}, i) => <Button variant={i === filter ? "secondary" : "ghost"} size="sm" key={title}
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
          {g.disagree && <span className="text-warning">Opposite rankings</span>}
          {g.tied && <span>Includes ties</span>}
          {switched.has(g.id) && <span className="text-warning">Mix changed winner</span>}
          {lost.has(g.id) && <span>Mix lost spread</span>}
          {gained.has(g.id) && <span>Mix gained spread</span>}
          <span className={g.conflicting ? "text-warning" : "text-muted-foreground"}>
            {g.conflicting ? "Conflicting scores" : identical(g) ? "Identical answers" : flat(g) ? "Same reward" : g.count === 1 ? "Single answer" : "Mixed rewards"}
          </span>
        </button>
        {selected === g.id && <Answers source={source} stamp={data.stamp} group={g} coverage={retained} mix={mix} />}
      </li>)}
    </ul>
    {!visible.length && <p>No matching groups.</p>}
    {limit < visible.length && <Button variant="outline" className="justify-self-start" onClick={() => show(limit + 30)}>Show more groups</Button>}
    <p className="text-xs leading-5 text-muted-foreground">A group shares the exact prompt and step. Filters overlap. Tied rewards can be valid. A score alone cannot establish correctness.</p>
  </section>
}

export function TrainingRollouts() {
  const [path, setPath] = useState("")
  const [columns, setColumns] = useState<string[]>([])
  const [reward, setReward] = useState("")
  const [other, setOther] = useState("")
  const parquet = path.trim().toLowerCase().endsWith(".parquet")
  const [report, setReport] = useState<{data: Audit; source: Source}>()
  const action = useAction()
  function reset(value: string) {
    setPath(value); setColumns([]); setReward(""); setOther(""); setReport(undefined); action.clear()
  }
  function submit() {
    if (!path.trim() || action.going) return
    if (parquet && !columns.length) {
      void action.run(async () => setColumns(await call<string[]>("training_reward_columns", {path: path.trim()})))
      return
    }
    if (!parquet || reward) inspect({path: path.trim(), reward: reward || undefined, compare_reward: other.trim() || undefined})
  }
  function inspect(source: Source) {
    setReport(undefined)
    void action.run(async () => { setReport({source, data: await call<Audit>("training_rollouts", {...source, signals: true})}) })
  }
  return <div className="mx-auto grid w-full min-w-0 max-w-workspace grid-cols-1 gap-4 pb-6 text-xm">
    <PageHeader title="Inspect rollouts" description="Compare answers and rewards for each training prompt at the same step."
      actions={<Button asChild variant="ghost" size="sm"><a href={at("watch")}><ArrowLeft />Training logs</a></Button>} />
    <form className="grid min-w-0 gap-2" onSubmit={e => {e.preventDefault(); submit()}}>
      <label htmlFor="rollout-file">Training rollouts (.jsonl) or TRL Parquet</label>
      <div className="flex min-w-0 flex-wrap gap-2">
        <Input id="rollout-file" className="min-w-44 flex-1" placeholder="~/training/rollouts/42.jsonl" autoComplete="off" spellCheck={false}
          disabled={action.going} value={path} onChange={e => reset(e.target.value)} />
        <Button type="submit" disabled={action.going || !path.trim() || (columns.length > 0 && !reward)}>{parquet && !columns.length ? "Read columns" : "Analyze file"}</Button>
        <Button type="button" variant="outline" disabled={action.going} onClick={() => {reset(""); inspect({example:true})}}>Try example</Button>
        <Button type="button" variant="outline" disabled={action.going} onClick={() => {reset(""); inspect({example:true, compare_reward:"style"})}}>Try reward mix</Button>
      </div>
      {path.trim() && !parquet && <label className="flex flex-wrap items-center gap-2">
        Second JSONL reward field (optional)
        <Input className="max-w-xs" value={other} placeholder="style_reward" autoComplete="off" spellCheck={false} disabled={action.going}
          onChange={e => { setOther(e.target.value); setReport(undefined); action.clear() }} />
      </label>}
      {columns.length > 0 && <>
        <p>Choose numeric reward fields. Extra training statistics can also appear here.</p>
        <div className="grid min-w-0 gap-3 sm:grid-cols-2">
          <label className="grid min-w-0 gap-1">Reward A
            <select className="h-field min-w-0 rounded-md border bg-background px-2 focus-ring" value={reward} disabled={action.going}
              onChange={e => {setReport(undefined); setReward(e.target.value); setOther(""); action.clear()}}>
              <option value="">Select a reward</option>
              {columns.map(col => <option key={col}>{col}</option>)}
            </select>
          </label>
          <label className="grid min-w-0 gap-1">Reward B
            <select className="h-field min-w-0 rounded-md border bg-background px-2 focus-ring" value={other} disabled={action.going || !reward}
              onChange={e => {setReport(undefined); setOther(e.target.value); action.clear()}}>
              <option value="">No comparison</option>
              {columns.filter(col => col !== reward).map(col => <option key={col}>{col}</option>)}
            </select>
          </label>
        </div>
      </>}
      <p className="text-xs leading-5 text-muted-foreground">Use training data only. Keep held-out prompts separate. Inspection runs locally and leaves your files unchanged.</p>
      <details className="text-xs text-muted-foreground">
        <summary className="w-fit cursor-pointer focus-ring">Supported formats</summary>
        <p className="mt-2">Use one JSON object per line with step, input, output and score (verl) or step, prompt, completion and reward. To test weights, supply a second top-level numeric field in the same JSONL file. For TRL completions, select a local .parquet file with step, prompt, completion and numeric rewards. Reading Parquet requires PyArrow.</p>
      </details>
    </form>
    <ProblemNote problem={action.problem} />
    {action.going && <p role="status">Grouping answers by prompt and step…</p>}
    {report && <Groups {...report} />}
  </div>
}
