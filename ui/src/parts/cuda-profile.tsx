import { useMemo, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { SectionHeader } from "@/components/ui/page-header"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableSortHead } from "@/components/ui/table"
import { parseNsight, profileByteLimit, type KernelProfile } from "@/lib/nsight"

const metrics = {
  durationNs: "Duration", occupancy: "Achieved occupancy", sm: "SM throughput", dram: "DRAM throughput", instances: "Launches",
}
type Metric = keyof typeof metrics
const format = new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 })

function reading(key: Metric, value: number | null) {
  if (value === null) return "—"
  if (key === "instances") return format.format(value)
  if (key !== "durationNs") return format.format(value) + "%"
  if (value >= 1e6) return format.format(value / 1e6) + " ms"
  if (value >= 1e3) return format.format(value / 1e3) + " µs"
  return format.format(value) + " ns"
}

function Kernels({ profile }: { profile: KernelProfile }) {
  const { kernels, source } = profile
  const compute = source === "compute"
  const columns = useMemo(() => (Object.keys(metrics) as Metric[])
    .filter(column => kernels.some(row => row[column] !== null)), [kernels])
  const [sort, setSort] = useState({ key: columns[0], ascending: false })
  const top = useMemo(() => [...kernels].sort((a, b) => {
    const x = a[sort.key], y = b[sort.key]
    if (x === null || y === null) return Number(x === null) - Number(y === null)
    return sort.ascending ? x - y : y - x
  }).slice(0, 10), [kernels, sort])

  return <div className="grid min-w-0 gap-2">
    <p role="status" className="text-sm font-medium">
      {compute ? "Nsight Compute · Individual launches" : "Nsight Systems · Kernel totals"} · Showing {top.length} of {kernels.length.toLocaleString("en-US")}
    </p>
    <Table aria-label="Profiled CUDA kernels">
      <TableHeader><TableRow>
        <TableHead>Kernel</TableHead>
        {columns.map(key => <TableSortHead key={key} align="end"
          direction={sort.key === key ? sort.ascending ? "ascending" : "descending" : undefined}
          onSort={() => setSort({ key, ascending: sort.key === key && !sort.ascending })}>
          {!compute && key === "durationNs" ? "Total GPU time" : metrics[key]}
        </TableSortHead>)}
      </TableRow></TableHeader>
      <TableBody>
        {top.map((row, index) => <TableRow key={index}>
          <TableCell className="max-w-72 truncate font-mono text-xs" title={row.name}>{row.name}</TableCell>
          {columns.map(key => <TableCell key={key} className="text-right tabular-nums">{reading(key, row[key])}</TableCell>)}
        </TableRow>)}
      </TableBody>
    </Table>
    <p className="text-xs text-muted-foreground">
      {compute
        ? "Occupancy measures active warps relative to capacity. SM and DRAM throughput are percentages of sustained peak. A dash means the metric was unavailable."
        : "Total GPU time sums all launches of each kernel. Launches can overlap. This summary has no occupancy or throughput counters."}
    </p>
  </div>
}

export function CudaProfile() {
  const [profile, setProfile] = useState<KernelProfile & { request: number }>()
  const [problem, setProblem] = useState("")
  const [busy, setBusy] = useState(false)
  const current = useRef(0)

  function reset(message = "") {
    current.current++
    setProfile(undefined)
    setProblem(message)
    setBusy(false)
  }

  async function read(file: File) {
    if (file.size > profileByteLimit) return reset("Choose a CSV file of at most 16 MiB.")
    reset()
    const request = current.current
    setBusy(true)
    try {
      const bytes = await file.arrayBuffer()
      if (current.current !== request) return
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes)
      try { setProfile({ ...parseNsight(text), request }) }
      catch (e) { setProblem(e instanceof Error ? e.message : "Check the profile CSV.") }
    } catch {
      if (current.current === request) setProblem("Choose a readable UTF-8 CSV file.")
    } finally {
      if (current.current === request) setBusy(false)
    }
  }

  return <section className="grid min-w-0 gap-3" aria-labelledby="cuda-profile-title">
    <SectionHeader titleId="cuda-profile-title" title="CUDA kernel profile"
      description="Inspect a saved capture from a local or remote GPU. The file stays in this view, separate from live samples."
      actions={profile && <Button size="sm" variant="ghost" onClick={() => reset()}>Clear profile</Button>} />
    <Dropzone inputLabel="Nsight profile CSV" accept=".csv" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => reset("Choose one Nsight CSV file.")}
      className="min-h-0 flex-wrap items-start gap-3 rounded-lg border bg-transparent p-4 text-left sm:flex-row sm:items-center sm:justify-between">
      <DropzoneHeader className="min-w-0 items-start sm:flex-1 sm:basis-56">
        <DropzoneTitle>{busy ? "Reading profile…" : "Drop an Nsight CSV here"}</DropzoneTitle>
        <DropzoneDescription>Compute raw metrics or Systems kernel summary · Up to 16 MiB</DropzoneDescription>
      </DropzoneHeader>
      <DropzoneTrigger size="sm">{profile ? "Change file" : "Choose file"}</DropzoneTrigger>
    </Dropzone>
    {problem && <p role="alert" className="text-destructive">{problem}</p>}
    {profile && <Kernels profile={profile} key={profile.request} />}
    <details className="min-w-0 text-xs text-muted-foreground">
      <summary className="cursor-pointer">How to export an Nsight CSV</summary>
      <div className="mt-2 grid min-w-0 gap-2 [overflow-wrap:anywhere]">
        <p>On the GPU host, replace the example filename with your saved report. For achieved occupancy, capture the Occupancy section in Nsight Compute.</p>
        <code>ncu --import run.ncu-rep --page raw --csv --print-units base &gt; kernels.csv</code>
        <code>nsys stats --report cuda_gpu_kern_sum --format csv --output . run.nsys-rep</code>
        <p>Profiling can affect timing. Compare captures made with the same profiler and settings.</p>
      </div>
    </details>
  </section>
}
