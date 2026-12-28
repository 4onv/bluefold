import { useState } from "react"
import { ArrowRight, Bot, CheckCheck, ChevronRight, Database, FlaskConical, Gauge, SlidersHorizontal, TriangleAlert, Activity } from "lucide-react"
import { call, useAction, useCall, type Run } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { SectionHeader } from "@/components/ui/page-header"
import { cn } from "@/lib/utils"
import { count, number, settingNames } from "@/lib/words"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"
import { Approval } from "./agent-approval"
import { useAgentChoice } from "./agent-switcher"
import { ProblemNote } from "./state"

const stages = [
  ["data", "Data", Database], ["recipe", "Recipe", SlidersHorizontal], ["train", "Train", Activity],
  ["validate", "Validate", Gauge], ["verify", "Verify", CheckCheck]
] as const
type Stage = typeof stages[number][0]
type Summary = { key: string; label: string; count: number; first: number; last: number; firstStep: number; lastStep: number; best: number | null; bestStep: number | null }
type Finding = { stage: Stage; code: string; level: "critical" | "warning" | "info"; title: string; detail: string; action: string; change: Record<string, number> | null }
type Change = { setting: string; before: number; after: number }
type TrialOptions = { values: Record<string, number>; stamp: string }
type Score = { rows?: number; matches?: number; practiceLossAfter?: number }
type Packet = { message: string; stamp: string }
type Source = { project?: string; run: string | null; path?: string }
export type TrainingReport = {
  trialOptions?: TrialOptions | null
  projectHint?: string
  recipe: { framework: string | null; method: string | null; tuning: string | null; signals: string[]; notes: string[]; settings: Record<string, number> }
  data: { train?: number; practice?: number }; practice: Record<string, Score>; metrics: Summary[]
  step: number | null; findings: Finding[]; trial: Change & { stamp: string } | null; remote: boolean
  comparison: Change & { run: string; scores: [Score, Score] } | null; review: Packet | null
}

function changeText(c: Change) {
  return (settingNames[c.setting] ?? c.setting) + " " + number(c.before) + " → " + number(c.after)
}

function scoreText(score?: Score) {
  return score && score.matches != null && score.rows ? score.matches + " of " + score.rows + " right" : "No score"
}

function Coach({ source, packet, close }: { source: Source; packet: Packet; close: () => void }) {
  const { ask } = useAgentChoice()
  const action = useAction()
  const [advice, setAdvice] = useState<Record<string, string>>()
  return <Dialog open onOpenChange={open => { if (!open) close() }}>
    <DialogContent className="sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>{advice ? "Your agent’s proposed experiment" : "Review the training summary"}</DialogTitle>
        <DialogDescription>{advice ? "A suggestion for this snapshot. No settings changed." :
          "Only the text below goes to your agent. It excludes source files, examples, paths, model names and final test results."}</DialogDescription>
      </DialogHeader>
      {advice ? <dl className="grid gap-3 text-sm">{Object.entries(advice).map(([key, value]) => <div key={key}>
        <dt className="font-medium capitalize">{key}</dt><dd className="whitespace-pre-line text-muted-foreground [overflow-wrap:anywhere]">{value}</dd>
      </div>)}</dl> : <>
        <pre className="max-h-56 overflow-y-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{packet.message}</pre>
        <Approval label="Training" description="Send this summary to" action="Suggest an experiment" busy={action.going} ready
          send={choice => void action.run(async () => setAdvice(await ask<Record<string, string>>("review_training", {
            ...source, stamp: packet.stamp, approved: true
          }, choice)))} />
        <ProblemNote problem={action.problem} />
      </>}
    </DialogContent>
  </Dialog>
}

function NewTrial({ source, trial, options }: { source: Source; trial: TrainingReport["trial"]; options: TrialOptions }) {
  const [open, setOpen] = useState(false)
  const [key, pick] = useState(trial?.setting ?? "maxSteps")
  const [text, edit] = useState(trial ? String(trial.after) : "")
  const action = useAction()
  const before = options.values[key], after = Number(text)
  const suggested = trial && key === trial.setting && after === trial.after
  const valid = Number.isFinite(after) && after > 0 && after !== before && (key === "learningRate" || Number.isInteger(after))
  const create = () => action.run(async () => {
    const proposal = trial && suggested ? { stamp: trial.stamp } : { stamp: options.stamp, change: { [key]: after } }
    const made = await call<{run: string}>("draft_training_trial", { ...source, ...proposal, approved: true })
    go("runs", made.run)
  })
  return <>
    <Button size="sm" variant={trial ? "default" : "outline"} onClick={() => { action.clear(); setOpen(true) }}>
      <FlaskConical />{trial ? "Review trial" : "Plan a trial"}
    </Button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader><DialogTitle>Draft one change from {source.run}</DialogTitle>
          <DialogDescription>Keep the base model, data splits, seed and all other settings. Start training separately after you review the draft.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-2 gap-3 text-xm">
          <label className="grid gap-1.5">Setting
            <Select value={key} onValueChange={v => { pick(v); edit(trial?.setting === v ? String(trial.after) : ""); action.clear() }} disabled={action.going}>
              <SelectTrigger aria-label="Trial setting" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{Object.keys(options.values).map(k => <SelectItem key={k} value={k}>{settingNames[k] ?? k}</SelectItem>)}</SelectContent>
            </Select>
          </label>
          <label className="grid gap-1.5">New value
            <Input value={text} inputMode={key === "learningRate" ? "decimal" : "numeric"} placeholder={String(before)}
              disabled={action.going} onChange={e => { edit(e.target.value); action.clear() }} />
          </label>
        </div>
        <p aria-live="polite" className="text-sm font-medium tabular-nums">{valid
          ? changeText({setting: key, before, after})
          : "Current value " + before + ". Enter a different positive " + (key === "learningRate" ? "number." : "whole number.")}</p>
        <p className="text-xm text-muted-foreground">{key === "batch" ? "The step limit stays fixed. Changing the batch size changes the number of examples seen." :
          key === "maxSteps" ? "A new schedule can produce different weights at the same step." : "Compare both runs on the same practice questions before using the final test."}</p>
        <ProblemNote problem={action.problem} />
        <Button className="justify-self-end" loading={action.going} disabled={!valid} onClick={() => void create()}>Create draft</Button>
      </DialogContent>
    </Dialog>
  </>
}

function Measurements({ metrics }: { metrics: Summary[] }) {
  return <dl className="grid min-w-0 divide-y divide-border text-xs tabular-nums">
    {metrics.map(m => <div key={m.key} className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-5 gap-y-1 py-1.5">
      <dt className="font-medium">{m.label}</dt>
      <dd className="flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
        <span>{m.count > 1 && number(m.first) + " → "}<b className="font-medium text-foreground">{number(m.last)}</b> · step {m.lastStep}</span>
        {m.best != null && m.count > 1 && <span>{["loss", "evalLoss"].includes(m.key) ? "Low" : "High"} {number(m.best)} · step {m.bestStep}</span>}
      </dd>
    </div>)}
  </dl>
}

function StageDetail({ stage, report }: { stage: Stage; report: TrainingReport }) {
  const { data, recipe, practice, metrics } = report
  if (stage === "data") return <p>{data.train ? number(data.train) + " training rows · " + (data.practice ?? 0) + " practice rows." :
    "Split sizes are unknown. Check that validation examples stay out of training."} This view uses aggregate counts and metrics only.</p>
  if (stage === "recipe") return <div className="grid gap-2">
    <p>{recipe.signals.join(" · ") || "No recognized recipe alongside these measurements."}</p>
    <dl className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs">{Object.entries(recipe.settings).map(([key, value]) =>
      <div key={key} className="flex gap-1.5"><dt className="text-muted-foreground">{key === "batch" && !report.data.train ? "Per-device batch" : settingNames[key] ?? key}</dt><dd>{number(value)}</dd></div>)}</dl>
    {recipe.notes.map(note => <p className="text-muted-foreground" key={note}>{note}</p>)}
  </div>
  if (stage === "verify") return <div className="grid gap-1">
    <p>Before training · {scoreText(practice["practice-before"])} &nbsp; After training · {scoreText(practice.practice)}</p>
    <p className="text-muted-foreground">Compare answers on the same practice set. Reserve final test results for a separate check.</p>
  </div>
  const selected = metrics.filter(m => (m.key === "evalLoss") === (stage === "validate"))
  return selected.length ? <Measurements metrics={selected} /> : <p className="text-muted-foreground">{stage === "train" ?
    "Waiting for training metrics. A recipe alone cannot confirm that a run started." : "No validation loss recorded. Check a fixed validation split at regular steps."}</p>
}

export function TrainingWorkflow({ report, source, example = false }: { report: TrainingReport; source: Source; example?: boolean }) {
  const windows = useNativeWindows()
  const [selected, setSelected] = useState<Stage>()
  const [request, setRequest] = useState<Packet>()
  const { recipe, metrics, step, findings, trial, comparison } = report
  const validation = metrics.find(m => m.key === "evalLoss")
  const active = selected ?? findings[0]?.stage ?? (step == null ? "recipe" : "train")
  const labels = {
    data: report.data.train ? count(report.data.train, "row") : "Unknown",
    recipe: [recipe.method, recipe.tuning].filter(Boolean).join(" · ") || recipe.framework || (recipe.signals.length ? "Detected" : "Unknown"),
    train: step == null ? "No steps" : "Step " + number(step),
    validate: validation ? count(validation.count, "check") : "No loss",
    verify: scoreText(report.practice.practice)
  }
  const plan = findings.flatMap(f => [f.title, f.detail, f.action, ...Object.entries(f.change ?? {}).map(([key, n]) => key + " = " + n)])
  const summary = [recipe.framework, recipe.method, recipe.tuning, report.remote && "Remote mirror"].filter(Boolean).join(" · ")
  const instruction = [example ? "Simulated post-training example" : "Post-training experiment", summary, ...plan, "Keep the model, splits and seed fixed. Compare the same practice examples before using the final test."].join("\n")
  return <section aria-label="Post-training workflow" className="@container grid min-w-0 gap-3 rounded-(--radius-panel) border border-border bg-card p-panel text-xm">
    <SectionHeader title="Post-training workflow" description={summary || "Only observed signals are shown. Select a stage to inspect the evidence."} actions={<>
      {plan.length > 0 && <CopyButton value={instruction} label="Copy experiment plan" />}
      {!windows && report.review && <Button variant="outline" size="sm" onClick={() => setRequest(report.review ?? undefined)}><Bot />Ask my agent</Button>}
      {!windows && report.trialOptions && <NewTrial key={report.trialOptions.stamp + trial?.stamp} source={source} trial={trial} options={report.trialOptions} />}
    </>} />
    {report.projectHint && <p className="text-xs text-muted-foreground">Project hint · {report.projectHint}. The recipe could not be linked to this run. Its settings are excluded.</p>}
    <div role="group" aria-label="Training stages" className="flex min-w-0 flex-col gap-1 @2xl:flex-row @2xl:items-center">
      {stages.map(([key, name, Icon], index) => {
        const warning = findings.some(f => f.stage === key && f.level !== "info")
        return <div key={key} className="flex min-w-0 items-center gap-1 @2xl:contents">
          {index !== 0 && <ChevronRight aria-hidden className="hidden size-3.5 shrink-0 text-subtle-foreground @2xl:block" />}
          <button type="button" aria-pressed={active === key} onClick={() => setSelected(key)}
            className={cn("focus-ring flex min-w-0 flex-1 items-center justify-between gap-1.5 rounded-lg border border-border bg-background px-3 py-2 text-left transition-colors hover:bg-control-hover @2xl:grid",
              active === key && "border-chart-4 bg-chart-primary-fill ring-1 ring-chart-4/15")}>
            <span className="flex items-center gap-1.5 font-medium"><Icon aria-hidden className="size-3.5 shrink-0" />{name}
              {warning && <TriangleAlert aria-label="Needs review" className="size-3.5 text-warning" />}</span>
            <span className="min-w-0 truncate text-xs text-muted-foreground tabular-nums">{labels[key]}</span>
          </button>
        </div>
      })}
    </div>
    <div className="min-w-0 leading-5"><StageDetail report={report} stage={active} /></div>
    {example && report.step === 120 && <a className="w-fit rounded-sm font-medium underline underline-offset-2 focus-ring" href={at("training-compare", "example")}>Compare example answers</a>}
    {comparison && <div className="grid gap-1 border-t border-border pt-3">
      <h3 className="font-medium">Compared with <a className="underline" href={at("runs", comparison.run)}>{comparison.run}</a> · {changeText(comparison)}</h3>
      <p>Practice answers · {comparison.scores.map(s => scoreText(s)).join(" → ")}</p>
      <p>Practice loss · {comparison.scores.map(s => s.practiceLossAfter != null ? number(s.practiceLossAfter) : "Missing").join(" → ")}</p>
    </div>}
    {findings.map(f => <div className="grid min-w-0 gap-1 border-t border-border pt-3 leading-5" key={f.code}>
      <h3 className="flex items-center gap-2 font-medium">{f.level !== "info" && <TriangleAlert aria-hidden className={cn("size-4 shrink-0", f.level === "critical" ? "text-destructive" : "text-warning")} />}{f.title}</h3>
      <p className="text-muted-foreground">{f.detail}</p>
      <p>{f.action}</p>
      {Object.entries(f.change ?? {}).map(([key, value]) => <p key={key} className="mt-1 flex flex-wrap items-center gap-2 text-xs tabular-nums">
        <FlaskConical className="size-3.5" />Trial setting · {settingNames[key] ?? key} {number(recipe.settings[key])} <ArrowRight className="size-3" /> {number(value)}
        {!trial && <span className="text-muted-foreground">{example ? "Simulated example" : "Suggestion only"}</span>}
      </p>)}
    </div>)}
    {request && <Coach source={source} packet={request} close={() => setRequest(undefined)} />}
  </section>
}

export function RunWorkflow({ project, run }: { project: string; run: Run }) {
  const source = { project, run: run.run }
  const { data, problem } = useCall<TrainingReport>("training_workflow", source, ["running","waiting","stalled"].includes(run.state) ? 2000 : undefined)
  return data ? <TrainingWorkflow report={data} source={source} /> : <ProblemNote problem={problem} />
}
