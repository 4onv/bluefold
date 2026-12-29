import { useState, type ReactNode } from "react"
import { ArrowRight, ChevronDown, Cpu, ExternalLink } from "lucide-react"
import { useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { EditExperiment } from "./code-launch"
import { CopyButton } from "@/components/ui/copy-button"
import { SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { cn } from "@/lib/utils"
import { ProblemNote } from "./state"

type Profile = {
  id: string; vendor: string; name: string; architecture: string; computeTarget: string
  unit: string; units: number; cores: number; matrixName: string; matrixUnits: number
  sharedKB: number; registers: number; warps: number; l2MB: number
  memoryType: string; memoryGB: number; bandwidthGBs: number; busBits: number | null
  link: string; pcie: string; powerW: number; sources: string[]
}
const missing = {
  capacity: "The device capacity is missing or inconsistent with the catalog. Check the partition and device variant.",
  unknown: "No unambiguous match in the catalog. The map shows measured fields only.",
  partition: "Partition detected. Parent board readings cannot describe the resources assigned to a slice.",
  matched: "",
}
export type GpuDevice = {
  index: string; uuid: string; name: string; driver: string | null
  usedMemoryMiB: number | null; totalMemoryMiB: number | null; utilization: number | null
  memoryBusy: number | null; powerWatts: number | null; temperatureC: number | null
  smClockMHz: number | null; memoryClockMHz: number | null
  smOccupancy: number | null; smActive: number | null; tensorActive: number | null; dramActive: number | null
  architecture: { provider: string; profile: Profile | null; status: keyof typeof missing }
}
type Part = "scheduler" | "compute" | "matrix" | "local" | "cache" | "memory" | "link" | "power"
type Reading = [string, number | string | null | undefined, string?]
type Block = { title: string; specs: Reading[]; readings: Reading[]; hint: string }
export type Bottleneck = {
  code: string; title: string; component: Part | null; observation: string; alternative: string
  experiment: string; verification: string; n: number; test: "concurrency" | "collect" | "isolate"
  signals: {key: string; label: string; unit: string; before: number; after: number}[]
}
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 })
function show(v: Reading[1], unit = "") {
  return v == null ? "—" : typeof v === "string" ? v : number.format(v) + (unit && unit !== "%" ? " " : "") + unit
}

function blocks(p?: Profile | null, gpu?: GpuDevice, engine?: Record<string, number | null>): Record<Part, Block> {
  const unit = p?.unit ?? "SM"
  return {
    scheduler: {
      title: "Request scheduler", specs: [],
      readings: [["Waiting", engine?.waiting], ["Running", engine?.running], ["Queue P95", engine?.queueP95Ms, "ms"],
        ["First token P95", engine?.ttftP95Ms, "ms"], ["Prefill P95", engine?.prefillP95Ms, "ms"],
        ["Per output token P95", engine?.tpotP95Ms, "ms"], ["KV cache", engine?.kvCachePct, "%"]],
      hint: "Separate time in the queue from prompt processing. Compare a fixed prompt set at lower concurrency.",
    },
    compute: {
      title: p ? p.units + " " + unit + "s" : "Compute array",
      specs: [["Compute target", p?.computeTarget], [unit + " count", p?.units], ["FP32 cores", p?.cores],
        ["Resident warps / " + unit, p?.warps]],
      readings: [["GPU busy", gpu?.utilization, "%"], ["SM occupancy", gpu?.smOccupancy, "%"], ["SM active", gpu?.smActive, "%"],
        ["SM clock", gpu?.smClockMHz, "MHz"]],
      hint: "Occupancy measures resident warps. Check grid size, spills and kernel time before changing block size.",
    },
    matrix: {
      title: p?.matrixName ?? "Matrix units",
      specs: [["Total engines", p?.matrixUnits], ["Engines / " + unit, p && p.matrixUnits / p.units]],
      readings: [["Tensor active", gpu?.tensorActive, "%"]],
      hint: "Check matrix instruction mix, precision and input shapes in a kernel profile. Activity alone cannot establish achieved FLOP/s.",
    },
    local: {
      title: "Registers & shared memory",
      specs: [["32-bit registers / " + unit, p?.registers], ["Max shared / " + unit, p?.sharedKB, "KB"]],
      readings: [], hint: "A board sample cannot report per-thread register use or per-block shared bytes. Inspect the launch in Nsight Compute for occupancy limits.",
    },
    cache: {
      title: "L2 cache", specs: [["Capacity", p?.l2MB, "MB"]], readings: [],
      hint: "L2 stores device data. The engine’s KV cache is a separate allocation. Check L2 hit rate and bytes per token in a matched kernel capture.",
    },
    memory: {
      title: p?.memoryType ?? "Device memory",
      specs: [["Capacity", p?.memoryGB, "GB"], ["Peak bandwidth", p?.bandwidthGBs, "GB/s"], ["Bus width", p?.busBits, "bits"]],
      readings: [["VRAM used", gpu?.usedMemoryMiB, "MiB"], ["Visible capacity", gpu?.totalMemoryMiB, "MiB"],
        ["Memory busy", gpu?.memoryBusy, "%"], ["DRAM active", gpu?.dramActive, "%"], ["Memory clock", gpu?.memoryClockMHz, "MHz"]],
      hint: "Busy cycles do not establish bandwidth saturation. Compare actual DRAM bytes per generated token and decode latency at matched context lengths.",
    },
    link: {
      title: p ? "PCIe " + p.pcie : "Host & peer links", specs: [["Host interface", p?.pcie], ["Peer capability", p?.link]],
      readings: [], hint: "The board specification cannot establish the negotiated link speed or active transfer path. Check transfer time and overlap in a trace.",
    },
    power: {
      title: "Power & clocks", specs: [["Board rating", p?.powerW, "W"]],
      readings: [["Power", gpu?.powerWatts, "W"], ["Temperature", gpu?.temperatureC, "°C"], ["SM clock", gpu?.smClockMHz, "MHz"]],
      hint: "Check throttle flags and configured power limits at similar loads. A falling clock alone cannot identify thermal throttling.",
    },
  }
}

function List({ rows, label }: { rows: Reading[]; label: string }) {
  return rows.length > 0 && <div>
    <h4 className="mb-1 font-medium">{label}</h4>
    <dl className="divide-y divide-border/70">{rows.map(([k, value, unit]) =>
      <div key={k} className="flex flex-wrap justify-between gap-x-3 py-1">
        <dt className="text-muted-foreground">{k}</dt><dd className="tabular-nums">{show(value, unit)}</dd>
      </div>)}</dl>
  </div>
}

type MapProps = {
  profile?: Profile | null; gpu?: GpuDevice; engine?: Record<string, number | null>
  highlight?: Part | null; DCGM?: boolean
}
function ComponentMap({ profile: p, gpu, engine, highlight, DCGM }: MapProps) {
  const [selection, select] = useState<Part>()
  const selected = selection ?? highlight ?? "memory"
  const all = blocks(p, gpu, engine)
  const current = all[selected]
  const meter = (n?: number | null) => n != null && <div aria-hidden className="h-1 overflow-hidden rounded-xs bg-muted">
    <div className="h-full rounded-xs bg-chart-4" style={{ width: Math.min(n, 100) + "%" }} /></div>
  const chip = (key: Part, detail?: string, body?: ReactNode) => {
    const b = all[key]
    return <button key={key} type="button" aria-pressed={selected === key} onClick={() => select(key)}
      className={cn("grid min-w-0 content-center gap-1.5 rounded-md border bg-background px-3 py-2 text-left focus-ring hover:border-muted-foreground",
        selected === key && "border-chart-4 bg-chart-primary-fill", highlight === key && "ring-1 ring-warning/60")}>
      <span className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <span className="font-medium">{b.title}{highlight === key && <span className="ml-1 text-warning">· Check</span>}</span>
        {detail && <span className="text-muted-foreground tabular-nums">{detail}</span>}
      </span>
      {body}
    </button>
  }
  const vram = gpu?.usedMemoryMiB != null && gpu.totalMemoryMiB ? gpu.usedMemoryMiB * 100 / gpu.totalMemoryMiB : undefined
  const connector = <div className="mx-auto h-2.5 w-2/5 border-x border-muted-foreground/45" />
  return <div className="grid min-w-0 items-start gap-4 text-xs @3xl/gpu:grid-cols-[1.28fr_1fr]">
    <div className="grid min-w-0 gap-2">
      <div role="group" aria-label="GPU components" className="grid min-w-0 grid-cols-1 rounded-lg border border-border bg-muted/35 p-3">
        {engine && <>{chip("scheduler", show(engine.waiting) + " waiting · " + show(engine.ttftP95Ms, "ms") + " TTFT P95")}{connector}</>}
        {chip("compute", gpu ? show(gpu.utilization, "%") + " busy · " + show(gpu.smOccupancy, "%") + " occupancy" : p?.computeTarget,
          p ? <span aria-hidden className="grid gap-0.5" style={{gridTemplateColumns: "repeat(" + Math.ceil(p.units / 4) + ", minmax(0,1fr))"}}>
            {Array.from({length: p.units}, (_, i) => <span key={i} className="h-1.5 rounded-[1px] bg-chart-4/40" />)}
          </span> : meter(gpu?.utilization))}
        {connector}
        <div className="grid grid-cols-2 gap-2">
          {chip("matrix", gpu ? show(gpu.tensorActive, "%") + " active" : show(p?.matrixUnits), meter(gpu?.tensorActive))}
          {chip("local", p ? show(p.sharedKB, "KB") + " / " + p.unit : "Unknown limits")}
        </div>
        {connector}
        {chip("cache", p ? show(p.l2MB, "MB") + " capacity" : "No counter")}
        {connector}
        {chip("memory", gpu ? show(vram, "%") + " VRAM · " + show(gpu.dramActive, "%") + " DRAM active" :
          show(p?.memoryGB, "GB") + " · " + show(p?.bandwidthGBs, "GB/s") + " peak", meter(vram))}
        {connector}
        <div className="grid grid-cols-2 gap-2">
          {chip("link", p?.link)}
          {chip("power", gpu ? show(gpu.powerWatts, "W") + " · " + show(gpu.temperatureC, "°C") : show(p?.powerW, "W") + " rating")}
        </div>
      </div>
      <p className="text-muted-foreground">Logical view{p && " · One tile per " + p.unit + ", grouped for display"}. {gpu && "A dash means unavailable."}</p>
    </div>
    <section aria-label="Component details" className="grid min-w-0 gap-3 leading-5">
      <div className="flex flex-wrap items-center justify-between gap-1"><h3 className="text-sm font-medium">{current.title}</h3>
        {selection && highlight && selection !== highlight && <Button variant="ghost" size="xs" onClick={() => select(undefined)}>Show suspected bottleneck</Button>}</div>
      {gpu && <List rows={current.readings} label={selected === "scheduler" ? "Engine readings" : "Device readings"} />}
      {gpu && !current.readings.length && <p className="text-muted-foreground">No live counter for this component.</p>}
      {p && <List rows={current.specs} label="Published limits · full board" />}
      <p className="text-muted-foreground">{current.hint}</p>
      {gpu && !DCGM && ["compute", "matrix", "memory"].includes(selected) &&
        <p className="text-muted-foreground">Enable DCGM profiling on a new connection for supported activity counters.</p>}
      {!!p && <div className="flex flex-wrap gap-x-3 gap-y-1">
        {p.sources.map((url, i) => <a key={url} href={url} target="_blank" rel="noreferrer"
          className="inline-flex items-center gap-1 rounded-sm text-action-ink focus-ring hover:underline">{["Specifications", "Architecture", "Tuning guide", "Compute target"][i] ?? "Source"}<ExternalLink size={11} /></a>)}
      </div>}
    </section>
  </div>
}

function Catalog() {
  const {data, problem} = useCall<Profile[]>("gpu_architectures")
  const [id, pick] = useState("")
  const profile = data?.find(p => p.id === id) ?? data?.[0]
  if (!profile) return problem ? <ProblemNote problem={problem} /> : <p>Loading specifications…</p>
  return <div className="@container/gpu grid min-w-0 gap-3 text-xs">
    <div className="flex flex-wrap items-center gap-3">
      <Select value={profile.id} onValueChange={pick}>
        <SelectTrigger aria-label="Reference GPU" className="max-w-full" size="sm"><SelectValue /></SelectTrigger>
        <SelectContent>{data?.map(p => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectContent>
      </Select>
      <p className="text-muted-foreground">{profile.architecture} · Published specifications · No device access</p>
    </div>
    <ComponentMap key={profile.id} profile={profile} />
  </div>
}

export function GpuCatalog() {
  const [open, toggle] = useState(false)
  return <section className="grid min-w-0 gap-3 border-t border-border pt-3">
    <Button size="sm" className="justify-self-start" variant="ghost" aria-expanded={open} onClick={() => toggle(!open)}>
      <Cpu />Explore GPU architectures<ChevronDown className={open ? "rotate-180" : ""} />
    </Button>
    {open && <Catalog />}
  </section>
}

function Investigation({ item, plan }: { item: Bottleneck; plan?: () => void }) {
  const { signals, n, title, observation, experiment, alternative, verification } = item
  const steps = [title, observation, alternative,
    ...signals.map(s => s.label + " " + show(s.before, s.unit) + " → " + show(s.after, s.unit)), experiment, verification].join("\n")
  return <div className="grid min-w-0 gap-3 border-t border-border pt-3 text-xs leading-5 @3xl/gpu:grid-cols-2">
    <div className="grid min-w-0 content-start gap-1">
      <h3 className="text-sm font-medium">{title}</h3>
      <p>{observation}</p>
      {signals.length > 0 && <>
        <p className="mt-1 text-muted-foreground">Earlier → recent median · {n / 2} polls each</p>
        {signals.map(s => <div key={s.key} className="flex flex-wrap justify-between gap-1 border-t border-border/70 py-1">
          <span>{s.label}</span><span className="tabular-nums">{show(s.before, s.unit)} → {show(s.after, s.unit)}</span>
        </div>)}
      </>}
      <p className="text-muted-foreground">{alternative}</p>
    </div>
    <div className="grid min-w-0 content-start gap-2">
      <p><strong className="font-medium">What to try</strong><br />{experiment}</p>
      <p><strong className="font-medium">How to verify</strong><br />{verification}</p>
      <div className="flex flex-wrap items-center gap-2">
        {item.test === "concurrency" && plan && <Button size="sm" onClick={plan}>Test GPU hypothesis <ArrowRight /></Button>}
        {!!signals.length && <>
          <EditExperiment label="Edit benchmark" experiment={{ workspace: "inference", name: title,
            instruction: "Adapt the attached benchmark to test this GPU hypothesis. Keep the workload fixed and report reference output checks.\n" + steps }} />
          <CopyButton label="Copy GPU test plan" value={steps} />
        </>}
      </div>
    </div>
  </div>
}

export function GpuArchitecture({ gpu, engine, diagnosis, plan, historical, time, dcgm }: {
  gpu: GpuDevice; engine?: Record<string, number | null>; diagnosis?: Bottleneck; plan?: () => void
  historical: boolean; time: string; dcgm: boolean
}) {
  const {profile, status} = gpu.architecture
  return <section className="@container/gpu grid min-w-0 gap-3 border-t border-border pt-4" aria-label="GPU architecture">
    <SectionHeader title="GPU architecture" description={"GPU " + gpu.index + " · " + (profile ? profile.name + " · " + profile.architecture : gpu.name) + " · " + time} />
    {status !== "matched" && <p className="text-xs text-warning">{missing[status]}</p>}
    <ComponentMap gpu={gpu} profile={profile} engine={engine} highlight={historical ? null : diagnosis?.component} DCGM={dcgm} />
    <p className="text-xs text-muted-foreground">Device-wide readings include other processes. Worker placement is unverified.
      {historical ? " Return to the latest sample for a diagnosis." : !diagnosis ? " Automatic GPU triage requires one visible GPU and a single-device serving configuration." : ""}</p>
    {!historical && diagnosis && <Investigation item={diagnosis} plan={plan} />}
  </section>
}
