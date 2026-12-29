import { useState } from "react"
import { CopyButton } from "@/components/ui/copy-button"
import { SectionHeader } from "@/components/ui/page-header"
import { cn } from "@/lib/utils"
import { EditExperiment } from "./code-launch"
import type { TrainingBaseline } from "./training-code-comparison"
import { LinesChart, short } from "./lines"

type Reading = { key: string; label: string; unit: string }
type Metric = Reading & {
  count: number; min: number; max: number; last: number; lastStep: number
  points: [number, number][]
}
export type Hardware = {
  metrics: Metric[]; ambiguous: number
  diagnosis: {
    code: string; title: string; observation: string; alternative: string
    experiment: string; check: string; firstStep: number; lastStep: number; n: number
    signals: (Reading & { before: number; after: number })[]
  } | null
}

function value(n: number, unit: string) {
  return short(n) + (unit === "%" ? "" : " ") + unit
}

function HowToLog() {
  return <details className="text-xs leading-5 text-muted-foreground">
    <summary className="cursor-pointer focus-ring">How to record training hardware</summary>
    <p className="pt-1">Log one record per training step. Use percentages from 0 to 100. Report memory in GiB
      and durations in seconds. Capture the same device and workload throughout the run.</p>
    <code className="mt-2 block whitespace-pre-wrap [overflow-wrap:anywhere]">{JSON.stringify({
      step: 1, "gpu/utilization_pct": 77, "gpu/memory_gib": 13, "gpu/memory_total_gib": 24,
      step_time: 0.5, "timing_s/communication": 0.08, tokens_per_second: 3072,
    })}</code>
  </details>
}

export function TrainingHardware({ data, linked, baseline, example }: { data: Hardware; linked: boolean; baseline?: TrainingBaseline; example: boolean }) {
  const [key, select] = useState<string>()
  const { metrics, diagnosis: d, ambiguous } = data
  const active = metrics.find(m => m.key === key) ?? metrics.find(m => m.key === d?.signals[0].key) ?? metrics[0]
  const missing = !metrics.some(m => /^(gpu|memory|power|peak|smClock|temperature)/.test(m.key))
  return <section aria-label="Training hardware" className="@container/hardware grid min-w-0 gap-3 border-t border-border pt-3 text-xs">
    <SectionHeader title="Training hardware" description={missing ? "No GPU readings in this log." :
      "Reported values by training step. Device-wide counters may include other jobs."} />
    {ambiguous > 0 && <p className="text-warning">{ambiguous} overlapping or conflicting metrics excluded. Review the raw tags in Explore metrics.</p>}
    {active && <div className="grid min-w-0 items-start gap-3 @2xl/hardware:grid-cols-[minmax(0,1fr)_minmax(0,1.45fr)]">
      <div role="group" aria-label="Hardware readings" className="grid min-w-0 gap-0.5 p-0.5">
        {metrics.map(m => <button type="button" key={m.key} aria-pressed={active === m} onClick={() => select(m.key)}
          className={cn("focus-ring flex min-w-0 flex-wrap items-baseline justify-between gap-1 rounded-sm px-2 py-1.5 text-left hover:bg-control-hover",
            active === m && "bg-chart-primary-fill text-action-ink")}>
          <span>{m.label}</span>
          <span className="tabular-nums">{value(m.last, m.unit)} <span className="text-muted-foreground">· step {m.lastStep}</span></span>
        </button>)}
      </div>
      <div className="grid min-w-0 gap-1.5">
        {active.count > 1 && <LinesChart key={active.key} name={active.label + " (" + active.unit + ")"} exactSteps
          runs={[{ name: active.label, colour: "var(--chart-4)", points: active.points }]} />}
        <p className="text-muted-foreground tabular-nums">{active.count === 1 ? "One reading" :
          active.count + " readings · Range " + value(active.min, active.unit) + " to " + value(active.max, active.unit)}
          {active.points.length < active.count && " · Chart sampled to " + active.points.length + " points"}</p>
        {active.key.endsWith("Seconds") && active.key !== "stepSeconds" && active.key !== "sampleAgeSeconds" &&
          <p className="text-muted-foreground">Timers can overlap. Avoid adding them to estimate total time.</p>}
      </div>
    </div>}
    {d ? <div className="grid min-w-0 gap-3 leading-5 @2xl/hardware:grid-cols-2">
      <div className="grid content-start gap-1">
        <h3 className="text-xm font-medium">{d.title}</h3>
        <p>{d.observation}</p>
        <p className="text-muted-foreground">Steps {d.firstStep}–{d.lastStep} · Earlier → recent median · {d.n / 2} readings each</p>
        {d.signals.map(s => <div key={s.key} className="flex flex-wrap justify-between gap-1 border-t border-border py-1">
          <span>{s.label}</span><span className="tabular-nums">{value(s.before, s.unit)} → {value(s.after, s.unit)}</span>
        </div>)}
        <p className="text-muted-foreground">{d.alternative}</p>
      </div>
      <div className="grid content-start justify-items-start gap-1">
        <p className="font-medium">Controlled test</p>
        <p>{d.experiment}</p>
        <p className="mt-1 font-medium">How to verify</p>
        <p>{d.check}</p>
        {!linked && <div className="flex flex-wrap items-center gap-2">
          {(baseline || example) && <EditExperiment label="Edit training loop" experiment={{ workspace: "training", name: d.title, baseline,
            instruction: [example ? "Simulated training example" : "Training hardware experiment",
              "Adapt the attached training code for this one test. Preserve prior runs and checkpoints.", d.title, d.observation,
              ...d.signals.map(s => s.label + " median " + value(s.before, s.unit) + " → " + value(s.after, s.unit)),
              d.alternative, d.experiment, d.check].join("\n") }} />}
          <CopyButton label="Copy training hardware test" value={[d.title, d.observation, d.alternative, d.experiment, d.check].join("\n")} />
        </div>}
      </div>
    </div> : active && <p className="leading-5 text-muted-foreground">No sustained hardware signal yet. Checks need at least six aligned readings, including the latest training step.</p>}
    {(missing || !d) && <HowToLog />}
  </section>
}
