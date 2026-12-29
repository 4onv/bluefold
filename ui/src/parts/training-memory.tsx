import { useState, type ReactNode } from "react"
import { ChevronDown, History } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { SectionHeader } from "@/components/ui/page-header"
import { number, settingNames } from "@/lib/words"
import { at, go } from "@/route"
import { cn } from "@/lib/utils"
import { ProblemNote } from "./state"

type Change = { setting: string; before: number; after: number }
type Attempt = Change & {
  run: string; reason: string; status: string; paired?: number; fixed?: number; regressed?: number; delta?: number
  readings?: { label: string; unit: string; before: number; after: number }[]
}
type HistoryReport = {
  baseline: string; attempts: Attempt[]; action: string; focus: string | null
  omitted: number; reason: string; trial: (Change & { stamp: string }) | null
}

function change(c: Change) {
  return settingNames[c.setting] + " " + number(c.before) + " → " + number(c.after)
}

export function TrainingMemory({ project, run, children, proposed }: {
  project?: string; run?: string | null; children?: ReactNode; proposed?: Change | null
}) {
  const { data, problem, reload } = useCall<HistoryReport>(project && run ? "training_optimization" : null, { project, run })
  const [all, expand] = useState(false)
  const [open, setOpen] = useState(false)
  const action = useAction()
  if (problem) return <><ProblemNote problem={problem} />{children}</>
  if (!project || !run || !data?.attempts.length) return <>{children}</>
  const { attempts, trial, focus } = data
  function draft() {
    if (!trial) return
    const from = location.hash
    void action.run(async () => {
      const result = await call<{run: string}>("draft_training_optimization", { project, run, stamp: trial.stamp, approved: true })
      if (from === location.hash) go("runs", result.run)
    })
  }
  const tried = attempts.some(a => a.setting === proposed?.setting && a.after === proposed.after)
  return <><section aria-label="Experiment memory" className="grid min-w-0 gap-3 border-t border-border pt-3">
    <SectionHeader title="Experiment memory" description={"One change from " + run + " · Matching model revision, trainer, device and data splits"}
      actions={<Button variant="ghost" size="xs" onClick={reload}><History />Refresh history</Button>} />
    <ul className="divide-y divide-border border-y border-border text-xs">
      {attempts.slice(0, all ? attempts.length : 3).map(item => <li key={item.run} className="flex flex-wrap items-center justify-between gap-2 py-2 tabular-nums">
        <div className="grid gap-0.5">
          <a className="w-fit text-action-ink hover:underline" href={item.paired ? at("training-compare", item.run, run) : at("runs", item.run)}>{item.run} · {change(item)}</a>
          <span className="text-muted-foreground">{item.reason}</span>
          {item.readings?.map(r => <span key={r.label}>{r.label} · {number(r.before)} → {number(r.after)} {r.unit}</span>)}
        </div>
        {item.paired ? <div className="grid gap-0.5 text-right">
          <span className={cn("font-medium", item.regressed ? "text-warning" : item.fixed ? "text-success" : "")}>
            {item.fixed} fixed · {item.regressed} regressed
          </span>
          <span className="text-muted-foreground">Net {item.delta! > 0 ? "+" : ""}{item.delta} of {item.paired} practice cases</span>
        </div> : <span className="capitalize text-muted-foreground">{item.status}</span>}
      </li>)}
    </ul>
    {attempts.length > 3 && <Button size="xs" variant="ghost" className="justify-self-start" aria-expanded={all} onClick={() => expand(!all)}>
      <ChevronDown className={all ? "rotate-180" : ""} />{all ? "Show recent attempts" : "Show all " + attempts.length + " attempts"}
    </Button>}
    {data.omitted > 0 && <p className="text-xs text-muted-foreground">{data.omitted} older attempts excluded from scoring. Their settings remain reserved.</p>}
    {attempts.some(r => r.readings?.length) && <p className="text-xs text-muted-foreground">Hardware summaries are descriptive. Device type alone cannot confirm the same physical GPU or workload.</p>}
    <div className="flex min-w-0 flex-wrap items-center gap-3 border-l-2 border-chart-4 pl-3">
      <div className="grid min-w-0 flex-1 basis-60 gap-1">
        {trial && <p className="font-medium">{change(trial)}</p>}
        <p className="text-xs leading-5">{data.reason}</p>
      </div>
      {trial && <Button size="sm" onClick={() => { action.clear(); setOpen(true) }}>Review next experiment</Button>}
      {focus && data.action === "verify" && <Button asChild size="sm" variant="outline">
        <a href={at("training-compare", focus, run)}>Review {focus}</a>
      </Button>}
    </div>
    {trial && <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Test one change from {run}</DialogTitle>
          <DialogDescription>Preserve model, splits, seed and all other settings. This creates a draft. Training starts separately.</DialogDescription>
        </DialogHeader>
        <p className="font-medium tabular-nums">{change(trial)}</p>
        <p className="text-xm">{data.reason}</p>
        <ProblemNote problem={action.problem} />
        <Button loading={action.going} className="justify-self-end" onClick={draft}>Create experiment draft</Button>
      </DialogContent>
    </Dialog>}
  </section>
    {!tried && data.action === "inspect" && children}
  </>
}
