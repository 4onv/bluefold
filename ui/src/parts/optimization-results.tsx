import { useState } from "react"
import { Check, ChevronDown } from "lucide-react"
import { SectionHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { cn } from "@/lib/utils"
import { at } from "@/route"
import { count } from "@/lib/words"
import { BenchmarkResults, latency, number, usd, type Measurements, type Summary } from "@/parts/benchmark-results"
import { call, useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { ProblemNote } from "@/parts/state"
import { invalidLimit, OptimizationSetup, type Plan } from "@/parts/optimization-setup"

type Samples = {
  samples: number; note: string
  devices: { index: string; name: string; peakMemoryMiB: number; totalMemoryMiB: number; meanUtilization: number; peakUtilization: number }[]
}
type Point = Measurements & {
  reasons: string[]; quantization: string; gpu: Samples | null
  lost: { case: number; attempt: number }[]
}
type Level = { level: number; summary: Summary & { before: Point; after: Point } }
const labels = { before: "Baseline", after: "Candidate" }
const sides = ["before", "after"] as const
type Side = typeof sides[number]
export type Optimization = {
  settings: Plan; complete: boolean; levels: Level[]; reason: string
  recommendation: { level: number; side: Side } | null
  refinement?: { level: number; lower: number; upper: number; side: Side }
}
export type OptimizationView = { review?: Optimization; level?: number }
type Props = {
  view: OptimizationView; setView: (next: OptimizationView) => void
  project: string; id: string; data: Optimization; names: string[]; repeats: number; before: string; after: string; stale: boolean
  reviewSweep?: (plan: Plan, refine?: boolean) => void; busy: boolean; warmup: number
}
type Sample = { reference: number | null; selected: number | null; passed: number; expected: number }
export type Verification = {
  status: "confirmed" | "regressed" | "changed" | "inconclusive"; reason: string
  choice?: NonNullable<Optimization["recommendation"]>; goal?: Plan["goal"]
  original?: Sample; repeat?: Sample; lost?: Point["lost"]; missingSource?: boolean
}

const metrics = {
  throughput: { title: "Throughput", field: "requestsPerSecond", format: (n: number) => number(n) + " req/s" },
  latency: { title: "P95", field: "p95Ms", format: latency },
  first: { title: "TTFT", field: "p95TtftMs", format: latency },
  cost: { title: "Cost / pass", field: "costPerPass", format: usd },
} as const
type Metric = keyof typeof metrics

export function VerificationResults({ check, source, names, reference }: {
  check: Verification; source: string; names: string[]; reference: number
}) {
  const { status, reason, choice, goal, original, repeat, lost } = check
  const verdict = { confirmed: "Confirmed", regressed: "Regressed", changed: "Ranking changed", inconclusive: "Inconclusive" }
  const metric = goal && metrics[goal]
  const isReference = choice?.side === "before" && choice.level === reference
  const format = (n: number | null) => n == null ? "—" : metric?.format(n)
  return <section className="grid min-w-0 gap-2 border-b border-border pb-4">
    <SectionHeader title="Recommendation check" actions={!check.missingSource &&
      <Button asChild size="sm" variant="outline"><a href={at("benchmark", source)}>Original sweep</a></Button>
    } />
    <p><strong className={cn("font-medium", status === "confirmed" ? "text-success" :
      status === "regressed" ? "text-destructive" : "text-warning")}>{verdict[status]}</strong> · {reason}</p>
    {choice && metric && original && repeat && <div className="overflow-x-auto">
      <table aria-label="Recommendation comparison" className="w-full text-right text-xs tabular-nums">
        <thead className="text-muted-foreground"><tr className="[&>th]:py-1 [&>th]:font-medium">
          <th scope="col" className="text-left">{metric.title}</th>
          {!isReference && <th scope="col">Baseline · {reference}</th>}
          <th scope="col">{labels[choice.side]} · {choice.level}</th>
          <th scope="col">Recommended setting passes</th>
        </tr></thead>
        <tbody>{[original, repeat].map((sample, i) =>
          <tr key={i} className="border-t border-border [&>td]:py-1.5">
            <th scope="row" className="text-left font-normal">{i ? "Verification" : "Original"}</th>
            {!isReference && <td>{format(sample.reference)}</td>}<td>{format(sample.selected)}</td>
            <td>{sample.passed} / {sample.expected}</td>
          </tr>)}</tbody>
      </table>
    </div>}
    {!!lost?.length && <details className="text-xs">
      <summary className="cursor-pointer">Lost {count(lost.length, "pass", "passes")}</summary>
      <p className="pt-1">{lost.map(item => names[item.case] + " #" + (item.attempt + 1)).join(", ")}</p>
    </details>}
    {choice && <p className="text-xs text-muted-foreground">Both sweeps use the reviewed goal and limits. Server traffic, caches and model weights may differ.</p>}
  </section>
}

function Curve({ data, current, select }: { data: Optimization; current: number; select: (n: number) => void }) {
  const [metric, choose] = useState<Metric>(data.settings.goal)
  const { levels, settings } = data
  const { field, format } = metrics[metric]
  const values = levels.flatMap(row => sides.map(side => row.summary[side][field])).filter((n): n is number => n != null)
  const peak = Math.max(0, ...values)
  const low = levels[0].level
  const high = levels[levels.length - 1].level
  const x = (n: number) => high === low ? 50 : 100 * (n - low) / (high - low)
  const y = (n: number) => peak === 0 ? 100 : 100 * (1 - n / peak)
  return <section aria-label="Load curve" className="grid min-w-0 gap-2 border-t border-border pt-3">
    <SectionHeader title="Concurrency" actions={
      <SegmentedControl aria-label="Curve metric" value={metric} onValueChange={v => choose(v as Metric)}>
        {(Object.keys(metrics) as Metric[]).map(k => (k !== "first" || settings.stream) &&
          <SegmentedControlItem className="px-2 text-xs" key={k} value={k}>{metrics[k].title}</SegmentedControlItem>)}
      </SegmentedControl>
    } />
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs tabular-nums">
      {sides.map(key => {
        const value = levels.find(row => row.level === current)!.summary[key][field]
        return <span key={key} className="inline-flex items-center gap-1.5">
          <span aria-hidden className={cn("h-0 w-4 border-t-2", key === "before" ? "border-dashed border-muted-foreground" : "border-chart-4")} />
          {labels[key]} · {value == null ? "—" : format(value)}
        </span>
      })}
      {metric === "first" && <span className="text-muted-foreground">P95 time to first text</span>}
    </div>
    {!values.length ? <p className="py-3 text-muted-foreground">No complete measurements for this metric.</p> :
      <div className="relative mt-3 mb-7 ml-24 mr-5 h-32 text-xs tabular-nums">
        {(peak ? [0, 50, 100] : [100]).map(t =>
          <div key={t} className="absolute inset-x-0 border-t border-border" style={{ top: t + "%" }}>
            <span className="absolute right-full -top-px mr-3 -translate-y-1/2 whitespace-nowrap text-muted-foreground">{format(peak * (1 - t / 100))}</span>
          </div>)}
        <div className="absolute inset-y-0 border-l border-foreground/40" style={{ left: x(current) + "%" }} />
        <svg aria-hidden="true" className="absolute inset-0 size-full overflow-visible" viewBox="0 0 100 100" preserveAspectRatio="none">
          {sides.map(key => levels.slice(1).map((row, i) => {
            const previous = levels[i], a = previous.summary[key][field], b = row.summary[key][field]
            return a != null && b != null && <line key={key + i} x1={x(previous.level)} x2={x(row.level)} y1={y(a)} y2={y(b)}
              vectorEffect="non-scaling-stroke" strokeWidth={1.6} strokeDasharray={key === "before" ? "4 4" : undefined}
              className={key === "before" ? "stroke-muted-foreground" : "stroke-chart-4"} />
          }))}
        </svg>
        {levels.map(({ level, summary }) =>
          <button key={level} className="absolute inset-y-0 w-6 -translate-x-1/2 rounded-sm focus-ring" type="button"
            style={{ left: x(level) + "%" }} aria-pressed={current === level} onClick={() => select(level)}
            aria-label={"Show concurrency " + level + ", " + sides.map(key => {
              const v = summary[key][field]
              return labels[key] + " " + (v == null ? "unavailable" : format(v))
            }).join(", ")}>
            {sides.map(key => {
              const value = summary[key][field]
              return value != null && <span aria-hidden key={key} style={{ top: y(value) + "%" }}
                className={cn("absolute left-1/2 -translate-x-1/2 -translate-y-1/2",
                  key === "before" ? "size-2.5 rounded-full border-2 border-muted-foreground bg-background" : "size-1.5 bg-chart-4")} />
            })}
            <span className={cn("absolute inset-x-0 top-full pt-2", current === level ? "font-semibold text-foreground" : "text-muted-foreground")}>{level}</span>
          </button>)}
      </div>}
  </section>
}

function GpuReadings({ point }: { point: Level }) {
  const note = point.summary.before.gpu?.note
  const sharedNote = note && note === point.summary.after.gpu?.note
  return <section className="grid gap-3 border-t border-border pt-4">
    <SectionHeader title="GPU samples" inlineDescription description="Observed during active batches on each host." />
    <div className="grid gap-4 sm:grid-cols-2">
      {sides.map(side => {
        const samples = point.summary[side].gpu
        return <div key={side} className="min-w-0 text-xs">
          <h4 className="font-medium">{labels[side]}{samples && samples.samples > 0 ? " · " + count(samples.samples, "sample") : ""}</h4>
          {samples?.devices.map(gpu => <div key={gpu.index} className="mt-2 tabular-nums">
            <p>GPU {gpu.index} · {gpu.name}</p>
            <p>Peak VRAM {number(gpu.peakMemoryMiB)} / {number(gpu.totalMemoryMiB)} MiB</p>
            <p>Utilization {number(gpu.meanUtilization)}% mean · {number(gpu.peakUtilization)}% peak</p>
          </div>)}
          {!sharedNote && <p className="mt-1 text-muted-foreground">{samples?.note ?? "No access to this host through the model API."}</p>}
        </div>
      })}
    </div>
    {sharedNote && <p className="text-xs text-muted-foreground">{note}</p>}
  </section>
}

function candidateLosses(levels: Level[], names: string[]) {
  const affected = levels.filter(row => row.summary.after.lost.length)
  if (!affected.length) return null
  const cases = new Set(affected.flatMap(row => row.summary.after.lost.map(loss => loss.case)))
  const subject = cases.size === 1 ? names[affected[0].summary.after.lost[0].case] : count(cases.size, "case")
  return "Candidate lost " + subject + " across " + affected.length + " of " + count(levels.length, "load")
}

function outcome(row: Point, names: string[]) {
  const losses = row.lost.map(item => names[item.case] + " #" + (item.attempt + 1))
  return row.reasons.map(reason => reason === "Lost baseline passes" ?
    "Lost " + losses.slice(0, 2).join(", ") + (losses.length > 2 ? " +" + (losses.length - 2) : "") : reason).join(" · ")
}

function ReviewLimits({ plan, project, id, apply, close }: {
  plan: Plan; project: string; id: string; apply: (data: Optimization) => void; close: () => void
}) {
  const [draft, edit] = useState(plan)
  const action = useAction()
  const { goal, minPassRate, maxP95Ms, maxTtftMs, minRequestsPerSecond } = draft
  return <form className="grid gap-3 border-t border-border pt-3" onSubmit={event => {
    event.preventDefault()
    void action.run(async () => {
      const limits = { goal, minPassRate, maxP95Ms, maxTtftMs, minRequestsPerSecond }
      apply(await call<Optimization>("review_optimization", { project, id, limits }))
    })
  }}>
    <p className="text-xs text-muted-foreground">Use the saved measurements. No new requests or changes to the original run.</p>
    <OptimizationSetup reviewOnly plan={draft} update={edit} hosts={[]} />
    <ProblemNote problem={action.problem} />
    <div className="flex gap-2">
      <Button type="submit" size="sm" disabled={invalidLimit(draft)} loading={action.going}>Recalculate</Button>
      <Button type="button" variant="ghost" size="sm" disabled={action.going} onClick={close}>Cancel</Button>
    </div>
  </form>
}

export function OptimizationResults({ data: original, names, stale, reviewSweep, busy, warmup, view, setView, ...props }: Props) {
  const { review } = view
  const [editing, edit] = useState(false)
  const data = review ?? original
  const { levels, settings } = data
  const best = stale ? null : data.recommendation
  const probe = best && data.refinement
  const next = probe ? [...new Set([settings.levels[0], probe.lower, probe.level, probe.upper])] : []
  const requests = next.length * 2 * (names.length * props.repeats + warmup)
  const level = view.level ?? best?.level ?? levels[0]?.level
  const select = (level: number) => setView({ review, level })
  const point = levels.find(row => row.level === level)
  function apply(next?: Optimization) {
    edit(false)
    const winner = (next ?? original).recommendation
    setView({ review: next, level: winner?.level ?? level })
  }
  const selection = best && levels.find(row => row.level === best.level)?.summary[best.side]
  const score = selection?.[metrics[settings.goal].field]
  const losses = candidateLosses(levels, names)
  const reference = levels[0]?.level
  const limits = ["At least " + settings.minPassRate + "% correct",
    settings.maxP95Ms != null && "P95 ≤ " + latency(settings.maxP95Ms),
    settings.maxTtftMs != null && "P95 first token ≤ " + latency(settings.maxTtftMs),
    settings.minRequestsPerSecond != null && "≥ " + settings.minRequestsPerSecond + " req/s",
  ].filter(Boolean).join(" · ")
  return <>
    <section className="grid min-w-0 gap-1.5">
      <SectionHeader className="[&_h2]:text-base" title={best && selection ?
        labels[best.side] + " at concurrency " + best.level : "No recommendation"}
        actions={data.complete && !stale && !editing && <>
          {review && <Button variant="ghost" size="sm" disabled={busy} onClick={() => apply()}>Restore original</Button>}
          <Button size="sm" variant="outline" disabled={busy} onClick={() => edit(true)}>Adjust limits</Button>
          {best && reviewSweep && <Button size="sm" disabled={busy} onClick={() => reviewSweep(settings)}>Verify recommendation</Button>}
        </>}
        description={stale ? "The source changed. Run again before choosing a configuration." : <>
          {score != null && <span className="text-foreground tabular-nums">{metrics[settings.goal].format(score)}{settings.goal === "cost" && " per pass"} · </span>}
          {data.reason}
        </>} />
      <p className="text-xs text-muted-foreground">{limits} · Retain all baseline passes at concurrency {settings.levels[0]}.</p>
      {probe && !editing && reviewSweep && requests <= 500 && <div className="mt-1 flex flex-wrap items-center gap-2 border-l-2 border-chart-4 pl-3 text-xm">
        <p className="min-w-0 flex-1 basis-72">{labels[probe.side]} met the limits at {probe.lower} concurrent requests but exceeded a latency limit at {probe.upper}.
          Try {probe.level} to check whether throughput can improve within budget.</p>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => reviewSweep({...settings, levels: next}, true)}>Test concurrency {probe.level}</Button>
        <span className="text-xs text-muted-foreground">{count(requests, "request")}</span>
      </div>}
      {review && <p className="text-xs text-muted-foreground">Recalculated locally · The saved limits are unchanged.</p>}
      {editing && <ReviewLimits project={props.project} id={props.id} plan={settings} apply={apply} close={() => edit(false)} />}
      {(names.length < 30 || props.repeats === 1) && <p className="text-xs text-warning">Limited evidence. Retest on representative traffic before deployment.</p>}
    </section>
    {point && <>
      <Curve key={data.settings.goal} data={data} current={point.level} select={select} />
      <section className="grid min-w-0 grid-cols-1 gap-2">
        <SectionHeader title="Tested configurations" inlineDescription description="Select a load to compare replies."
          actions={losses && <span className="text-xs text-destructive">{losses}</span>} />
        <div className="overflow-x-auto">
          <table aria-label="Tested configurations" className="w-full min-w-[38rem] text-right text-xs tabular-nums">
            <thead className="text-muted-foreground"><tr className="border-b border-border [&>th]:pb-2 [&>th]:font-medium">
              <th scope="col" className="text-left">Endpoint · Load</th>
              <th scope="col">Passed</th><th scope="col">P95</th>{settings.stream && <th scope="col">P95 TTFT</th>}
              <th scope="col">Req/s</th><th scope="col">Cost / pass</th>
              <th scope="col" className="w-1/4 pl-3 text-left">Limits</th>
            </tr></thead>
            <tbody>{levels.flatMap(row => sides.map(side => {
              const m = row.summary[side]
              const chosen = best?.level === row.level && best.side === side
              const graded = m.passed + m.failed
              const reason = outcome(m, names)
              return <tr key={side + row.level} onClick={() => select(row.level)}
                className={cn("h-8.5 cursor-pointer hover:bg-muted [&>td]:py-1", side === "after" && "border-b border-border",
                  chosen ? "bg-success/5" : level === row.level && "bg-muted/60")}>
                <th scope="row" className="py-1 pr-2 text-left font-normal">
                  <div className="flex flex-wrap items-center gap-x-2">
                    <button type="button" aria-label={"Inspect " + labels[side] + " at concurrency " + row.level}
                      aria-pressed={level === row.level} className="inline-flex min-h-6 items-center gap-1 rounded-sm text-left focus-ring">
                      {labels[side]} · {row.level}
                      {level === row.level && <ChevronDown className="size-3.5" aria-hidden />}
                    </button>
                    {m.quantization && <span className="max-w-32 truncate text-muted-foreground" title={m.quantization}>{m.quantization}</span>}
                  </div>
                </th>
                <td>{graded ? m.passed + "/" + graded : "—"}</td>
                <td>{m.p95Ms == null ? "—" : latency(m.p95Ms)}</td>
                {settings.stream && <td>{m.p95TtftMs == null ? "—" : latency(m.p95TtftMs)}</td>}
                <td>{m.requestsPerSecond == null ? "—" : number(m.requestsPerSecond)}</td>
                <td>{m.costPerPass == null ? "—" : usd(m.costPerPass)}</td>
                <td className={cn("pl-3 text-left", reason && "text-warning")}>
                  {chosen ? <span className="inline-flex items-center gap-1 font-medium text-success"><Check className="size-3.5" aria-hidden />Recommended</span> : reason || "Meets limits"}
                </td>
              </tr>
            }))}</tbody>
          </table>
        </div>
        <p className="text-xs text-muted-foreground">Only graded attempts count. Lost passes refer to the baseline at concurrency {reference}. The comparison below uses the selected load.</p>
      </section>
      <SectionHeader title={"Concurrency " + level + " · Paired results"} />
      {settings.gpu && <GpuReadings point={point} />}
      <BenchmarkResults key={level} level={level} names={names} summary={point.summary} {...props} />
    </>}
  </>
}
