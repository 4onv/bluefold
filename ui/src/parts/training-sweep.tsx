import { useState } from "react"
import { Bot, SlidersHorizontal } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { count, settingNames } from "@/lib/words"
import { at } from "@/route"
import { Approval } from "./agent-approval"
import { useAgentChoice } from "./agent-switcher"
import { ProblemNote } from "./state"

type Source = { project: string; run: string }
type Config = Source & { goal: string; setting: string; values: number[] | null }
type Point = { choice: number; setting: string; before: number; after: number; steps: number; batch: number }
type Review = { choice: number; observation: string; hypothesis: string; check: string; stop: string }
type Plan = { candidates: Point[]; excluded: { setting: string; value: number; run: string }[]; stamp: string; attempts: number; goal: string; message: string }
type Result = { drafts: { run: string; choice: number }[]; error?: string }
const goals = { quality: "Practice accuracy", stability: "Stability", memory: "GPU memory", speed: "Token throughput" }
const settings = { auto: "Suggested changes", learningRate: "Learning rate", maxSteps: "Steps", batch: "Rows per step" }
const label = (point: Point) => settingNames[point.setting] + " " + point.before + " → " + point.after

function Selector({ label, items, value, set }: { label: string; items: Record<string, string>; value: string; set: (v: string) => void }) {
  return <div className="grid min-w-0 gap-1 text-xs">
    {label}
    <Select value={value} onValueChange={set}>
      <SelectTrigger aria-label={label} className="w-full"><SelectValue /></SelectTrigger>
      <SelectContent>{Object.entries(items).map(([k, name]) => <SelectItem key={k} value={k}>{name}</SelectItem>)}</SelectContent>
    </Select>
  </div>
}

function Candidates({ plan, config, close, busy, setBusy, refresh }: {
  plan: Plan; config: Config; close: () => void; busy: boolean; setBusy: (value: boolean) => void; refresh: () => void
}) {
  const [checks, setChecks] = useState<number[]>([])
  const [review, setReview] = useState<Review>()
  const [result, setResult] = useState<Result>()
  const [agent, showAgent] = useState(false)
  const { ask } = useAgentChoice()
  const action = useAction()
  const selected = plan.candidates.filter(p => checks.includes(p.choice))
  const args = { ...config, stamp: plan.stamp, approved: true }
  async function perform(fn: () => Promise<void>) {
    setBusy(true)
    try { await action.run(fn) } finally { setBusy(false) }
  }
  const pick = (id: number) => setChecks(current => current.includes(id) ? current.filter(n => n !== id) : [...current, id])
  const card = plan.candidates.find(p => p.choice === review?.choice)
  const summary = [plan.goal, ...selected.map(label), ...(review ? [review.observation, review.hypothesis, review.check, review.stop] : [])].join("\n")
  if (result) return <div role="status" className="grid gap-2 text-sm">
    <h3 className="font-medium">{count(result.drafts.length, "draft")} ready for review</h3>
    {result.drafts.map(d => <a href={at("runs", d.run)} key={d.run} onClick={close} className="w-fit text-action-ink underline underline-offset-2">
      {d.run} · {label(plan.candidates[d.choice - 1])}
    </a>)}
    {result.error && <p className="text-destructive">Stopped early. {result.error}</p>}
    <p className="text-xm text-muted-foreground">Open each draft to start it. Compare paired practice answers against {config.run} before using the final test.</p>
  </div>
  return <>
    <p className="text-xm text-muted-foreground">{plan.goal}{plan.attempts > 0 && " Excluded " + count(plan.attempts, "prior setting") + "."}</p>
    {plan.excluded.length > 0 && <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
      Already covered
      {plan.excluded.map(e => <a key={e.setting + e.value} className="underline underline-offset-2" href={at("runs", e.run)} onClick={close}>
        {settingNames[e.setting]} {e.value} · {e.run}
      </a>)}
    </div>}
    {plan.candidates.length ? <>
      <div className="grid divide-y divide-border border-y border-border text-xm tabular-nums">
        {plan.candidates.map(p => <label key={p.choice} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
          <input type="checkbox" aria-label={"Include " + label(p)} checked={checks.includes(p.choice)} disabled={busy} onChange={() => pick(p.choice)} />
          <span className="min-w-0 flex-1 basis-44 [overflow-wrap:anywhere]">{label(p)}
            {p.choice === review?.choice && <span className="ml-2 text-xs text-action-ink">Agent pick</span>}
          </span>
          <span className="text-xs text-muted-foreground">{p.steps.toLocaleString("en")} steps × {p.batch} rows</span>
        </label>)}
      </div>
      <p className="text-xs text-muted-foreground">Each draft changes one value. The model, data splits and seed stay fixed. Adjusting batch or steps changes how many rows the model sees.</p>
      {review ? <section className="grid min-w-0 gap-2 text-xm [overflow-wrap:anywhere]" aria-label="Agent recommendation">
        <h3 className="font-medium">{card ? label(card) : "Collect more evidence first"}</h3>
        {(["observation", "hypothesis", "check", "stop"] as const).map((k, i) =>
          <p key={k}><span className="font-medium">{["Observation", "Hypothesis", "Verify", "Reject if"][i]} · </span>{review[k]}</p>)}
        {card && <Button className="justify-self-start" variant="outline" size="sm" onClick={() => setChecks([card.choice])}>Select agent pick</Button>}
      </section> : agent ? <div className="grid min-w-0 gap-3">
        <p className="text-xs text-muted-foreground">Only this summary goes to your agent. It omits examples, file paths, run names and final test results.</p>
        <pre className="max-h-48 overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{plan.message}</pre>
        <Approval label="Experiment" ready busy={busy} description="Send this experiment summary to" action="Recommend one trial" back={() => showAgent(false)}
          send={choice => void perform(async () => setReview(await ask<Review>("recommend_training_trial", args, choice)))} />
      </div> : <Button variant="outline" size="sm" className="justify-self-start" disabled={busy} onClick={() => showAgent(true)}><Bot />Ask agent to choose</Button>}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
        <div className="text-xm tabular-nums">{count(checks.length, "trial")} · {count(selected.reduce((sum, p) => sum + p.steps, 0), "planned step")}</div>
        <div className="flex flex-wrap items-center gap-2">
          {checks.length > 0 && <CopyButton value={summary} label="Copy sweep plan" />}
          <Button disabled={!checks.length || busy} onClick={() => void perform(async () => setResult(await call<Result>("draft_training_sweep", { ...args, choices: checks })))}>Create selected drafts</Button>
        </div>
      </div>
    </> : <p role="status" className="text-sm">No untried values. Choose another setting or enter a different range.</p>}
    <ProblemNote problem={action.problem}><Button variant="outline" size="sm" onClick={refresh}>Refresh plan</Button></ProblemNote>
  </>
}

function Preview({ config, ...props }: { config: Config; close: () => void; busy: boolean; setBusy: (v: boolean) => void; refresh: () => void }) {
  const { data, problem } = useCall<Plan>("training_sweep", config)
  if (problem) return <ProblemNote problem={problem} />
  if (!data) return <p role="status" className="text-sm">Checking previous trials…</p>
  return <Candidates key={data.stamp} plan={data} config={config} {...props} />
}

export function TrainingSweep({ project, run }: Source) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [setting, setSetting] = useState("auto")
  const [goal, setGoal] = useState("quality")
  const [input, setInput] = useState("")
  const [version, reset] = useState(0)
  const values = input.trim() ? input.trim().split(/[,\s]+/).map(Number) : null
  const [config, setConfig] = useState<Config>({ project, run, goal, setting, values: null })
  function preview() {
    setConfig({ project, run, setting, goal, values })
    reset(v => v + 1)
  }
  const valid = !values || (values.length <= 8 && values.every(n => Number.isFinite(n) && n > 0))
  const fresh = valid && setting === config.setting && goal === config.goal && JSON.stringify(values) === JSON.stringify(config.values)
  return <>
    <Button size="sm" variant="outline" onClick={() => { setOpen(true); preview() }}><SlidersHorizontal />Plan sweep</Button>
    <Dialog open={open} onOpenChange={v => { if (!busy) setOpen(v) }}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader><DialogTitle>Plan experiments from {run}</DialogTitle>
          <DialogDescription>Choose candidates to draft. This step never starts training.</DialogDescription>
        </DialogHeader>
        <div className="grid min-w-0 gap-3 sm:grid-cols-2">
          <Selector label="Optimization goal" items={goals} value={goal} set={v => { if (!busy) setGoal(v) }} />
          <Selector label="Sweep parameter" items={settings} value={setting} set={v => { if (!busy) { setSetting(v); setInput("") } }} />
        </div>
        {setting !== "auto" && <label className="grid min-w-0 gap-1 text-xs">Values
          <Input aria-label="Sweep values" value={input} disabled={busy} onChange={e => setInput(e.target.value)} placeholder="Suggested values" />
          <span className="text-muted-foreground">Enter up to eight values separated by commas or spaces. Leave blank for suggestions.</span>
        </label>}
        {!fresh ? <Button className="justify-self-start" size="sm" disabled={!valid || busy} onClick={preview}>Preview sweep</Button> :
          <Preview key={version} busy={busy} setBusy={setBusy} config={config} close={() => setOpen(false)} refresh={preview} />}
      </DialogContent>
    </Dialog>
  </>
}
