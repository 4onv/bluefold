import { useState, type ReactNode } from "react"
import { ChevronLeft, ChevronRight, Crosshair, Table2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { Bottleneck } from "./gpu-architecture"
import { EditExperiment } from "./code-launch"
import type { TrainingBaseline } from "./training-code-comparison"
import { MetricAdvisor } from "./metric-advisor"

type Track = { key: string; label: string; unit: string; points: [number, number][] }
type Point = [number, number, number | null]
type Pair = {
  primaryLabel: string; primaryUnit: string; secondaryLabel: string | null; secondaryUnit: string
  points: Point[]; correlation: number | null; at: number
}
export type Finding = Pair & {
  code: string; primary: string; secondary: string | null; title: string; detail: string
  hypothesis: string; experiment: string; guardrail: string; severity: "warning" | "info"; n: number
}
export type Analysis = {
  bottleneck?: Bottleneck; gpuReference?: string
  findings: Finding[]; tracks: Track[]; ambiguous: number; device: string | null; reset?: boolean
  packet: { message: string; stamp: string } | null
}
type Props = {
  analysis: Analysis; source: object; live?: boolean; watchable?: boolean; device?: string; locate?: (x: number) => void
  actions?: (finding: Finding) => ReactNode; baseline?: TrainingBaseline; example?: boolean
}

function display(value: number, unit: string) {
  const n = unit === "ratio" ? value * 100 : value
  const amount = n !== 0 && Math.abs(n) < 0.001 ? n.toExponential(2) : n.toLocaleString("en-US", {maximumFractionDigits: 4})
  return amount + (unit === "ratio" || unit === "%" ? "%" : unit ? " " + unit : "")
}

// Manual comparisons use the exact times in the visible numeric window. No interpolation.
function compare(first: Track, second: Track): Pair {
  const byTime = new Map(second.points)
  const points = first.points.flatMap(([x, y]): Point[] => byTime.has(x) ? [[x, y, byTime.get(x)!]] : [])
  function center(index: 1 | 2) {
    const values = points.map(p => p[index]!)
    const scale = Math.max(...values.map(Math.abs)) || 1
    const mean = values.reduce((sum, v) => sum + v / scale, 0) / values.length
    return values.map(v => v / scale - mean)
  }
  let correlation = null
  if (points.length >= 6) {
    const a = center(1), b = center(2)
    const denominator = Math.hypot(...a) * Math.hypot(...b)
    if (denominator) correlation = Math.min(1, Math.max(-1, a.reduce((sum, v, i) => sum + v * b[i], 0) / denominator))
  }
  return { primaryLabel: first.label, primaryUnit: first.unit, secondaryLabel: second.label, secondaryUnit: second.unit,
    at: points.at(-1)?.[0] ?? 0, points, correlation }
}

function Picker({ label, tracks, value, change }: {
  label: string; tracks: Track[]; value: Track; change: (key: string) => void
}) {
  return <div className="grid min-w-0 gap-1">
    <Select value={value.key} onValueChange={change}>
      <SelectTrigger aria-label={label} size="sm" className="w-full min-w-0"><SelectValue /></SelectTrigger>
      <SelectContent>{tracks.map(t => <SelectItem key={t.key} value={t.key}>{t.label}</SelectItem>)}</SelectContent>
    </Select>
    <span className="text-xs text-muted-foreground">{value.key} · {value.points.length} readings</span>
  </div>
}

function Plot({ pair, column, focus, change }: { pair: Pair; column: 1 | 2; focus: number; change: (x: number) => void }) {
  const { points } = pair
  const label = column === 1 ? pair.primaryLabel : pair.secondaryLabel
  const unit = column === 1 ? pair.primaryUnit : pair.secondaryUnit
  const validationFirst = pair.primaryLabel.startsWith("Validation") && pair.secondaryLabel?.startsWith("Training")
  const color = column === (validationFirst ? 2 : 1) ? "text-chart-4" : "text-warning"
  const values = points.map(p => p[column]!)
  const low = Math.min(...values), high = Math.max(...values)
  const scale = Math.max(Math.abs(high), Math.abs(low)) || 1
  const from = points[0][0], span = points.at(-1)![0] - from
  const x = (i: number) => span ? 100 * (points[i][0] - from) / span : 50
  const y = (i: number) => high === low ? 50 : 92 - 84 * (values[i] / scale - low / scale) / (high / scale - low / scale)
  const curve = points.map((_, i) => x(i) + "," + y(i)).join(" ")
  return <div className="grid min-w-0 grid-cols-[minmax(6rem,30%)_minmax(0,1fr)] items-center gap-4 border-b border-border/70 py-2">
    <div className="min-w-0">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={"my-0.5 text-base font-medium tabular-nums " + color}>{display(values[focus], unit)}</p>
      <p className="text-xs text-muted-foreground tabular-nums">{display(low, unit)}{low !== high && " – " + display(high, unit)}</p>
    </div>
    <div aria-hidden className={"relative mr-1 h-20 cursor-crosshair border-y border-border/60 " + color}
      onPointerMove={e => {
        if (e.pointerType === "mouse" && e.buttons === 0) return
        const rect = e.currentTarget.getBoundingClientRect()
        const at = from + (e.clientX - rect.left) / rect.width * span
        change(points.reduce((a, b) => Math.abs(a[0] - at) <= Math.abs(b[0] - at) ? a : b)[0])
      }}
      onClick={e => {
        const rect = e.currentTarget.getBoundingClientRect()
        const at = from + (e.clientX - rect.left) / rect.width * span
        change(points.reduce((a, b) => Math.abs(a[0] - at) <= Math.abs(b[0] - at) ? a : b)[0])
      }}>
      <div className="absolute inset-x-0 top-1/2 border-t border-border/50" />
      <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 100" preserveAspectRatio="none">
        <polygon points={"0,100 " + curve + " 100,100"} fill="currentColor" opacity=".055" />
        <polyline points={curve} stroke="currentColor" fill="none" strokeWidth="1.7" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      {points.length <= 32 && points.map(([step], i) => <span key={step} className="absolute size-1.5 -translate-1/2 rounded-full bg-current"
        style={{ left: x(i) + "%", top: y(i) + "%" }} />)}
      <span className="absolute inset-y-0 border-l border-muted-foreground/60" style={{left: x(focus) + "%"}} />
      <span className="absolute size-2.5 -translate-1/2 rounded-full border-2 border-background bg-current ring-1 ring-current"
        style={{ left: x(focus) + "%", top: y(focus) + "%" }} />
    </div>
  </div>
}

function Evidence({ pair, live, locate }: { pair: Pair; live: boolean; locate?: Props["locate"] }) {
  const [pick, select] = useState<number>()
  const [table, toggle] = useState(false)
  const { points, secondaryLabel, correlation } = pair
  const index = points.findIndex(p => p[0] === pick)
  const focus = index >= 0 ? index : Math.max(0, points.findIndex(p => p[0] === pair.at))
  const where = (x: number) => live ? new Date(x).toLocaleTimeString("en-GB") : "Step " + x.toLocaleString("en-US")
  if (!points.length) return <p className="text-muted-foreground">No matching {live ? "sample times" : "steps"}. Choose metrics recorded together.</p>
  return <div className="grid min-w-0 content-start gap-2">
    <div className="flex flex-wrap items-center justify-between gap-1 text-xs tabular-nums">
      <span className="font-medium">{points.length} {secondaryLabel ? "matched" : "recorded"} {live ? "samples" : "steps"}
        {correlation != null && " · Pearson r = " + (correlation > 0 ? "+" : "") + correlation.toFixed(2)}</span>
      <div className="flex items-center gap-1">
        <Button size="icon-xs" variant="ghost" aria-label="Previous reading" disabled={!focus} onClick={() => select(points[focus - 1][0])}><ChevronLeft /></Button>
        <span className="font-mono">{where(points[focus][0])}</span>
        <Button size="icon-xs" variant="ghost" aria-label="Next reading" disabled={focus === points.length - 1} onClick={() => select(points[focus + 1][0])}><ChevronRight /></Button>
      </div>
    </div>
    <div>
      <Plot pair={pair} column={1} focus={focus} change={select} />
      {secondaryLabel && <Plot pair={pair} column={2} focus={focus} change={select} />}
    </div>
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <span className="mr-auto">{where(points[0][0])} – {where(points.at(-1)![0])}</span>
      {locate && <Button variant="ghost" size="xs" onClick={() => locate(points[focus][0])}><Crosshair />Locate sample</Button>}
      <Button variant="outline" size="xs" aria-expanded={table} onClick={() => toggle(!table)}><Table2 />{table ? "Hide readings" : "Show readings"}</Button>
    </div>
    {table && <div className="max-h-56 min-w-0 overflow-auto">
      <Table aria-label="Diagnosis readings">
        <TableHeader><TableRow><TableHead>{live ? "Time" : "Step"}</TableHead>
          <TableHead className="text-right">{pair.primaryLabel}</TableHead>
          {secondaryLabel && <TableHead className="text-right">{secondaryLabel}</TableHead>}
        </TableRow></TableHeader>
        <TableBody>{points.map(([x, a, b], i) => <TableRow key={x} className={i === focus ? "bg-chart-primary-fill" : ""}>
          <TableCell><button type="button" className="cursor-pointer focus-ring hover:underline" onClick={() => select(x)}>{where(x)}</button></TableCell>
          <TableCell className="text-right tabular-nums">{display(a, pair.primaryUnit)}</TableCell>
          {b != null && <TableCell className="text-right tabular-nums">{display(b, pair.secondaryUnit)}</TableCell>}
        </TableRow>)}</TableBody>
      </Table>
    </div>}
    {secondaryLabel && <p className="text-xs leading-5 text-muted-foreground">Each plot uses its own scale. {correlation == null ?
      "Pearson r needs at least six matched readings and variation in both metrics." : "An association alone cannot show which change caused the other."}</p>}
  </div>
}

export function MetricDiagnosis({ analysis, source, live = false, watchable = false, device, locate, actions, baseline, example }: Props) {
  const { findings, tracks, packet, ambiguous } = analysis
  const [code, choose] = useState<string>()
  const [manual, toggle] = useState(false)
  const [left, setLeft] = useState<string>()
  const [right, setRight] = useState<string>()
  const current = findings.find(f => f.code === code) ?? findings[0]
  const first = tracks.find(t => t.key === left) ?? tracks[0]
  const options = tracks.filter(t => t !== first)
  const second = options.find(t => t.key === right) ?? options[0]
  const explore = manual && !!second
  const finding = explore ? undefined : current
  const pair = explore ? compare(first, second) : finding
  if (!tracks.length && !findings.length) return null
  const steps = finding ? [finding.title, finding.detail, finding.hypothesis, finding.experiment, finding.guardrail].join("\n") : ""
  const gpuSignal = analysis.bottleneck?.signals.length ? ["gpu:" + analysis.bottleneck.code] : []
  return <section aria-label="Metric diagnosis" className="@container/diagnosis grid min-w-0 gap-3 border-t border-border pt-4 text-xm">
    <SectionHeader title="Metric diagnosis" description={(device ? device + " · " : "") + tracks.length + (tracks.length === 1 ? " metric · " : " metrics · ") +
      (findings.length ? findings.length + (findings.length === 1 ? " finding" : " findings") : "Checking for changes") +
      (gpuSignal.length ? " · GPU hypothesis included" : "") +
      (ambiguous ? " · " + ambiguous + " ambiguous series excluded" : "")}
      actions={<>
        {second && <Button variant="outline" size="sm" onClick={() => toggle(!explore)}>{explore ? "Automatic findings" : "Compare metrics"}</Button>}
        <MetricAdvisor source={source} packet={packet} watchable={watchable}
          signals={gpuSignal.concat(findings.slice(0, 6 - gpuSignal.length).map(f => f.correlation != null
            ? [f.code, f.primary, f.secondary, Math.sign(f.correlation)].join(":")
            : f.code === "validation_divergence" ? f.code : f.code + ":" + f.at))} />
      </>} />
    {explore ? <div className="grid min-w-0 gap-2 @md/diagnosis:grid-cols-2">
      <Picker label="First metric" tracks={tracks} value={first} change={setLeft} />
      <Picker label="Second metric" tracks={options} value={second} change={setRight} />
    </div> : findings.length > 1 && <div className="flex min-w-0 flex-wrap gap-1" role="group" aria-label="Detected patterns">
      {findings.map((f, i) => <Button key={f.code} size="xs" variant={f === current ? "secondary" : "ghost"} aria-pressed={f === current}
        className="h-auto max-w-full whitespace-normal py-1 text-left" title={f.title} onClick={() => choose(f.code)}>
        {i + 1} · {f.primaryLabel} {f.secondaryLabel ? "× " + f.secondaryLabel : f.code.startsWith("drop") ? "drop" : "spike"}
      </Button>)}
    </div>}
    {finding && <div className="grid gap-1">
      <h3 className="font-medium">{finding.title}</h3>
      {finding.correlation == null && <p className="text-xs leading-5 text-muted-foreground">{finding.detail}</p>}
    </div>}
    {pair ? <div className={"grid min-w-0 gap-5 " + (finding ? "@3xl/diagnosis:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]" : "")}>
      <Evidence key={explore ? first.key + "/" + second.key : current.code} pair={pair} live={live} locate={locate} />
      {finding && <div className="grid min-w-0 content-start gap-2 text-xs leading-5 @3xl/diagnosis:border-l @3xl/diagnosis:border-border @3xl/diagnosis:pl-5">
        <p><strong className="font-medium">Hypothesis</strong><br />{finding.hypothesis}</p>
        <p><strong className="font-medium">Experiment</strong><br />{finding.experiment}</p>
        <p><strong className="font-medium">Verification</strong><br />{finding.guardrail}</p>
        <div className="flex flex-wrap items-center gap-2">
          {actions?.(finding)}
          {(live || baseline || example) && <EditExperiment label="Edit experiment code" experiment={live
            ? { workspace: "inference", name: finding.title, instruction:
              "Make one reversible change to the attached serving or benchmark code to test this hypothesis. Verify the same prompts and output quality.\n" + steps }
            : { workspace: "training", name: finding.title, baseline, instruction: (example ? "Simulated training example. " : "") +
              "Adapt the attached trainer to test this hypothesis with a single change. Keep the model, splits and seed fixed. Reserve the final test.\n" + steps }} />}
          <CopyButton label="Copy diagnosis and test plan" value={steps} />
        </div>
      </div>}
    </div> : <p className="text-xs leading-5 text-muted-foreground">{gpuSignal.length ? "The GPU hypothesis above uses recent medians. No additional metric association yet." :
      "No supported anomaly or association yet. Automatic checks need repeated readings and matching " + (live ? "sample times" : "training steps") + ". Missing values stay empty."}</p>}
    {explore && <p className="text-xs text-muted-foreground">Manual comparison · Up to 120 recent readings per metric. Only exact matches are plotted.</p>}
  </section>
}
