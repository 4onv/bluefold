import { useState } from "react"
import { EditExperiment } from "./code-launch"
import { CopyButton } from "@/components/ui/copy-button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { bandwidth, boundaries, roofline, type Boundary, type Kernel } from "@/lib/nsight"
import { cn } from "@/lib/utils"

const format = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 4 })
function show(v: number | undefined | null, unit = "") {
  if (v == null) return "—"
  return (v && (v < .001 || v >= 1e7) ? v.toExponential(2) : format.format(v)) + unit
}

function volume(v: number | undefined | null) {
  if (v == null) return "—"
  if (v >= 1e9) return show(v / 1e9, " GB")
  if (v >= 1e6) return show(v / 1e6, " MB")
  if (v >= 1e3) return show(v / 1e3, " kB")
  return show(v, " B")
}

type Point = NonNullable<ReturnType<typeof roofline>>
type Limit = NonNullable<Point["limit"]>
function Chart({ point, limit, level }: { point: Point; limit: Limit; level: Boundary }) {
  // Build both axes in log space. Display the ridge and the observation even above the supplied ceiling.
  const ridge = Math.log10(limit.ridge), peak = Math.log10(limit.peakTF)
  const x = Math.log10(point.intensity), y = Math.log10(point.achieved)
  const left = Math.floor(Math.min(x, ridge) - .5), right = Math.ceil(Math.max(x, ridge) + .5)
  const low = Math.floor(Math.min(y - .25, peak - ridge + left)), high = Math.ceil(Math.max(y, peak) + .2)
  const X = (v: number) => 62 + 356 * (v - left) / (right - left)
  const Y = (v: number) => 166 - 140 * (v - low) / (high - low)
  const ticks = (min: number, max: number) => Array.from({ length: 1 + Math.min(4, max - min) },
    (_, i) => min + Math.round(i * (max - min) / Math.min(4, max - min)))
  const tick = (n: number) => n > 3 || n < -2 ? "1e" + n : String(10 ** n)
  return <svg viewBox="0 0 452 212" className="w-full text-[11px] text-muted-foreground" role="img"
    aria-label={level + " roofline, " + show(point.intensity) + " FLOP per byte at " + show(point.achieved) + " TFLOP per second"}>
    <g fill="currentColor">
      <text x="62" y="13">TFLOP/s</text>
      {ticks(low, high).map(n => <g key={n}>
        <path d={"M62 " + Y(n) + "h356"} stroke="currentColor" strokeOpacity=".18" />
        <text x="54" y={Y(n) + 4} textAnchor="end">{tick(n)}</text>
      </g>)}
      {ticks(left, right).map(n => <g key={n}>
        <path d={"M" + X(n) + " 26v140"} stroke="currentColor" strokeOpacity=".18" />
        <text x={X(n)} y="182" textAnchor="middle">{tick(n)}</text>
      </g>)}
      <text x="240" y="206" textAnchor="middle">Arithmetic intensity · FLOP/byte · log scales</text>
    </g>
    <path d={"M" + X(ridge) + " " + Y(peak) + "V166"} stroke="currentColor" strokeDasharray="3 3" strokeOpacity=".6" />
    <path d={"M62 " + Y(peak - ridge + left) + "L" + X(ridge) + " " + Y(peak)} className="stroke-chart-4" strokeWidth="2.5" />
    <path d={"M" + X(ridge) + " " + Y(peak) + "H418"} className="stroke-success" strokeWidth="2.5" />
    <circle cx={X(x)} cy={Y(y)} r="5.5" className="fill-foreground stroke-background" strokeWidth="2" />
  </svg>
}

function proposal(level: Boundary, point: Point | null) {
  const limit = point?.limit
  if (!point || !limit) return null
  if (limit.fraction > 1) return ["Check the reference", "The launch exceeds the supplied roof. Check units, clock state, operation path and traffic boundary before comparing kernels."]
  if (limit.fraction < .7) return ["Below the modeled roof", "Inspect scheduler stalls and spills. Test one alternative block size at fixed inputs and compare launch time, achieved occupancy and registers per thread."]
  if (point.intensity >= limit.ridge) return ["Near the compute ceiling", "Test one alternate compute tile size. Hold precision and shape fixed. Compare throughput on the same operation path and check for register spills."]
  const experiment = {
    "L1/TEX": "Change the thread-to-element mapping to coalesce adjacent accesses. Compare L1/TEX sectors and kernel time.",
    L2: "Change the traversal order of adjacent tiles to reuse data. Compare L2 traffic, hit rate and kernel time.",
    DRAM: "Test one tile size with more on-chip reuse. Compare DRAM bytes per output and kernel time at fixed shape.",
  }
  return ["Near the " + level + " bandwidth ceiling", experiment[level]]
}

function Reading({ label, children }: { label: string; children: string }) {
  return <div><dt className="text-muted-foreground">{label}</dt><dd className="font-medium tabular-nums">{children}</dd></div>
}

export function KernelRoofline({ kernel, example }: { kernel: Kernel; example: boolean }) {
  const [boundary, choose] = useState<Boundary>("DRAM")
  const [selected, select] = useState<string>()
  const [band, setBand] = useState<Partial<Record<Boundary, string>>>(example ? { DRAM: "1500", L2: "4000", "L1/TEX": "8000" } : {})
  const [compute, setCompute] = useState<Record<string, string>>(example ? { FP32: "20", "Tensor BF16 → FP32": "180" } : {})
  const info = kernel.counters
  const flops = info?.flops ?? {}
  const paths = Object.keys(flops).filter(k => flops[k] > 0).sort((a, b) => flops[b] - flops[a])
  const path = paths.find(p => p === selected) ?? paths[0]
  const bytes = info?.memory[boundary].bytes
  const peak = compute[path] ?? "", rate = band[boundary] ?? ""
  const point = roofline(kernel, boundary, path, Number(peak), Number(rate))
  const limit = point?.limit
  const suggestion = proposal(boundary, point)
  const guard = "Repeat with the same workload, GPU and profiler settings. Check output correctness and end-to-end latency outside the profiler."
  // Keep the imported symbol local. The user chooses which kernel source to attach.
  const instruction = [
    example ? "Simulated Nsight Compute launch" : "Nsight Compute launch",
    kernel.durationNs != null && "Duration " + show(kernel.durationNs / 1000, " µs"),
    kernel.occupancy != null && "Achieved occupancy " + show(kernel.occupancy, "%"),
    info?.threads != null && "Threads per block " + info.threads,
    info?.registers != null && "Registers per thread " + info.registers,
    bytes != null && boundary + " traffic " + volume(bytes),
    point && path + " · " + show(point.intensity, " FLOP/B") + " · " + show(point.achieved, " TFLOP/s"),
    limit && "Share of modeled roof " + show(limit.fraction * 100, "%"),
    ...(suggestion ?? []),
    limit && limit.fraction > 1 ? "Only add a measurement check until the reference is corrected." :
      "Propose one controlled CUDA or Triton change in the attached code. Preserve shape, precision and synchronization. Include a reference check for tail elements.",
    guard,
  ].filter(Boolean).join("\n")
  const values = <dl className="flex flex-wrap gap-x-6 gap-y-1">
    <Reading label="Grid">{show(info?.grid, " blocks")}</Reading>
    <Reading label="Block">{show(info?.threads, " threads")}</Reading>
    <Reading label="Registers">{show(info?.registers, " / thread")}</Reading>
    <Reading label="Duration">{show(kernel.durationNs != null ? kernel.durationNs / 1000 : null, " µs")}</Reading>
  </dl>
  return <section aria-label="Kernel analysis" className="@container/kernel grid min-w-0 gap-3 border-t border-border pt-3 text-xs leading-5">
    <div className="flex flex-wrap items-center justify-between gap-1">
      <h3 className="truncate font-mono text-sm" title={kernel.name}>{kernel.name}</h3>
      {example && <span className="text-muted-foreground">Simulated measurements</span>}
    </div>
    {values}
    <div className="flex flex-wrap items-center gap-2">
      <EditExperiment label="Edit kernel" experiment={{ workspace: "inference", name: example ? "Simulated kernel" : "Kernel experiment",
        instruction, kernel: example ? undefined : kernel }} />
      <span className="text-muted-foreground">Start with this launch and the selected memory level. Attach source in Code.</span>
    </div>
    <div className="grid min-w-0 items-start gap-5 @3xl/kernel:grid-cols-[.92fr_1.08fr]">
      <section className="grid min-w-0 gap-2" aria-label="Memory hierarchy">
        <h4 className="text-sm font-medium">Memory hierarchy</h4>
        {boundaries.map(level => {
          const m = info?.memory[level]
          return <button key={level} type="button" aria-label={level + " traffic"} aria-pressed={boundary === level} onClick={() => choose(level)}
            className={cn("grid grid-cols-[auto_1fr] items-center gap-x-3 rounded-md border px-3 py-2 text-left focus-ring hover:border-muted-foreground",
              boundary === level && "border-chart-4 bg-chart-primary-fill")}>
            <strong className="font-medium">{level}</strong>
            <span className="text-right tabular-nums">{show(bandwidth(kernel, level), " GB/s")}</span>
            <span className="text-muted-foreground tabular-nums" title={m?.bytes == null ? undefined : m.bytes.toLocaleString("en-US") + " bytes"}>{volume(m?.bytes)}</span>
            {level !== "DRAM" && <span className="text-right text-muted-foreground tabular-nums">{show(m?.hit, "%")} hit rate</span>}
          </button>
        })}
        <p className="text-muted-foreground">Select a traffic boundary. Cache sectors count 32 bytes each. A dash means unavailable.</p>
        {point && limit && <dl className="flex flex-wrap gap-x-6 gap-y-1 border-t border-border pt-2">
          <Reading label="Ridge point">{show(limit.ridge, " FLOP/B")}</Reading>
          <Reading label="Roof at this intensity">{show(limit.roof, " TFLOP/s")}</Reading>
        </dl>}
      </section>
      <section className="grid min-w-0 gap-2" aria-label="Kernel roofline">
        <div className="flex flex-wrap items-center justify-between gap-1">
          <h4 className="text-sm font-medium">Roofline · {boundary}</h4>
          {paths.length > 1 ? <Select value={path} onValueChange={select}>
            <SelectTrigger size="sm" aria-label="Operation path"><SelectValue /></SelectTrigger>
            <SelectContent>{paths.map(k => <SelectItem value={k} key={k}>{k}</SelectItem>)}</SelectContent>
          </Select> : <span>{path}</span>}
        </div>
        {point ? <>
          <div className="grid grid-cols-2 gap-3">
            <label className="grid min-w-0 gap-1"><span><span className="text-success">━</span> Compute · TFLOP/s</span>
              <Input type="number" size="sm" aria-label="Compute ceiling in TFLOP per second" min="0" step="any" placeholder="Peak rate" value={peak}
                onChange={e => setCompute({ ...compute, [path]: e.target.value })} /></label>
            <label className="grid min-w-0 gap-1"><span><span className="text-chart-4">━</span> {boundary} · GB/s</span>
              <Input type="number" size="sm" aria-label={boundary + " ceiling in GB per second"} min="0" step="any" placeholder="Peak bandwidth" value={rate}
                onChange={e => setBand({ ...band, [boundary]: e.target.value })} /></label>
          </div>
          {limit ? <Chart point={point} limit={limit} level={boundary} /> :
            <p className="text-muted-foreground">Enter positive ceilings for this GPU, operation path and memory level to draw the roofline.</p>}
          <dl className="flex flex-wrap justify-between gap-2">
            <Reading label="Intensity">{show(point.intensity, " FLOP/B")}</Reading>
            <Reading label="Achieved">{show(point.achieved, " TFLOP/s")}</Reading>
            {limit && <Reading label="Share of roof">{show(limit.fraction * 100, "%")}</Reading>}
          </dl>
          <p className="text-muted-foreground">This point uses {show(flops[path])} FLOPs from the selected path and all {boundary} traffic. Recheck ceilings when changing devices.</p>
        </> : <p className="text-muted-foreground">This point needs {[
          !kernel.durationNs && "a positive duration",
          !path && "positive tensor operations or complete scalar ADD, MUL and FMA counters",
          !bytes && "positive " + boundary + " traffic",
        ].filter(Boolean).join(" and ")}. See the export instructions below.</p>}
      </section>
    </div>
    {suggestion && point && <div className="grid gap-1 border-l-2 border-chart-4 pl-3">
      <div className="flex items-center gap-2">
        <h4 className="font-medium">{suggestion[0]}</h4>
        <CopyButton label="Copy kernel test plan" value={[example ? "Simulated kernel" : kernel.name,
          path + " · " + boundary + " · " + show(point.intensity, " FLOP/B") + " · " + show(point.achieved, " TFLOP/s"),
          ...suggestion, guard].join("\n")} />
      </div>
      <p>{suggestion[1]}</p>
      <p className="text-muted-foreground">{guard} The 70% screen is a heuristic. Proximity alone cannot prove a bottleneck.</p>
    </div>}
  </section>
}
