import { useMemo, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { Input } from "@/components/ui/input"
import { SectionHeader } from "@/components/ui/page-header"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableSortHead } from "@/components/ui/table"
import { parseTorchTrace, torchTraceByteLimit, type Operation, type TorchTrace } from "@/lib/torch-profile"
import { count } from "@/lib/words"
import { useNativeWindows } from "@/platform"
import { EditExperiment } from "./code-launch"

type Workspace = "inference" | "training"
const example = JSON.stringify({ traceEvents: [
  { ph: "X", cat: "cpu_op", name: "aten::linear", ts: 0, dur: 200 },
  { ph: "X", cat: "cpu_op", name: "aten::mm", ts: 12, dur: 130 },
  { ph: "X", cat: "kernel", name: "gemm_tile", ts: 50, dur: 520 },
  { ph: "X", cat: "cpu_op", name: "c10d::allreduce_", ts: 208, dur: 70 },
  { ph: "X", cat: "kernel", name: "ncclDevKernel_AllReduce", ts: 490, dur: 320 },
  { ph: "X", cat: "kernel", name: "gemm_tile", ts: 605, dur: 450 },
] })
const format = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 5 })
const time = (duration: number) => format.format(duration) + " µs"
const columns = { calls: "Calls", total: "Total (µs)", longest: "Longest (µs)" }
type Metric = keyof typeof columns

function Experiment({ op, workspace, simulated }: { op: Operation; workspace: Workspace; simulated: boolean }) {
  const windows = useNativeWindows()
  const test = op.communication ? "Check whether the collective blocks the next operation. Compare rank timelines before changing synchronization." :
    op.activity === "GPU kernels" ? "Look for redundant launches or memory traffic. Check one kernel variant at fixed shape and precision." :
    op.activity === "GPU memory" ? "Check whether a repeated copy can be avoided while preserving device placement and stream ordering." :
    op.activity === "CPU ops" ? "Inspect child operations and host synchronization before changing the CPU path." :
    "Identify what the event measures and isolate one source of overhead before changing the implementation."
  const verify = workspace === "inference" ? "Repeat with the same request mix and concurrency. Check output correctness, P95 latency and tokens per second." :
    "Keep data, seed, effective batch and step budget fixed. Compare step time, tokens per second and validation loss."
  const instruction = [
    simulated ? "Simulated profiler example" : "Chrome trace summary", op.activity + (op.communication ? " · possible communication" : ""),
    count(op.calls, "call") + " · " + time(op.total) + " summed · " + time(op.longest) + " longest. Calls may overlap.",
    "Use the attached source to propose one controlled change. Ask for missing context if the operation cannot be identified.",
    test, verify,
  ].join("\n")
  return <div className="grid min-w-0 justify-items-start gap-1 border-l-2 border-chart-4 pl-3 text-xs leading-5">
    <h3 className="max-w-full truncate font-mono font-medium" title={op.name}>{op.name}</h3>
    <p>Mean {time(op.total / op.calls)} · {op.communication ? "Possible communication · " : ""}{test}</p>
    <p className="text-muted-foreground">{verify}</p>
    {!windows && <div className="flex flex-wrap items-center gap-2">
      <EditExperiment label="Edit from trace" experiment={{ workspace, name: "Profiled operation", instruction }} />
      <span className="text-muted-foreground">Only the numeric summary and test plan go into Code. Add the operation name there if needed.</span>
    </div>}
  </div>
}

function Operations({ trace, workspace, simulated }: { trace: TorchTrace; workspace: Workspace; simulated: boolean }) {
  const [filter, setFilter] = useState("All")
  const [query, search] = useState("")
  const [sort, setSort] = useState<{ key: Metric; ascending: boolean }>({ key: "total", ascending: false })
  const [selection, select] = useState<Operation>()
  const [page, setPage] = useState(0)
  function reset() { setPage(0); select(undefined) }
  const term = query.trim().toLowerCase()
  const rows = useMemo(() => trace.operations.filter(op =>
    (filter === "All" || op.activity === filter || filter === "Communication" && op.communication) &&
    (!term || op.name.toLowerCase().includes(term))
  ).sort((a, b) => (a[sort.key] - b[sort.key]) * (sort.ascending ? 1 : -1)), [trace, sort, filter, term])
  const visible = rows.slice(page * 10, page * 10 + 10)
  const chosen = selection && visible.includes(selection) ? selection : visible[0]
  return <div className="grid min-w-0 gap-3 text-xs leading-5">
    <p role="status" className="font-medium tabular-nums">{simulated && "Simulated trace · "}{count(trace.events, "event")} · {time(trace.window)} window
      {trace.skipped > 0 && " · " + count(trace.skipped, "other event") + " skipped"}</p>
    <div role="group" aria-label="Activity coverage" className="grid min-w-0 gap-1">
      {trace.coverage.map(({ label, duration }) => <button key={label} type="button" aria-label={label} aria-description={time(duration)} aria-pressed={filter === label}
        className="grid min-w-0 grid-cols-[7rem_1fr_auto] items-center gap-2 rounded-md px-2 py-1.5 text-left tabular-nums hover:bg-control-hover aria-pressed:bg-chart-primary-fill focus-ring"
        onClick={() => { reset(); setFilter(filter === label ? "All" : label) }}>
        <span>{label}</span>
        <span className="h-2 overflow-hidden rounded-sm bg-muted">
          <span className={"block h-full " + (label === "Communication" ? "bg-warning" : "bg-chart-4")}
            style={{ width: (trace.window ? duration / trace.window * 100 : 0) + "%" }} />
        </span>
        <span className="min-w-20 text-right">{time(duration)}</span>
      </button>)}
    </div>
    <p className="text-muted-foreground">Select a bar to filter. Each bar counts overlapping intervals once across all tracks. Communication uses name and category hints and can overlap CPU and GPU work.</p>
    <div className="flex flex-wrap items-center gap-2">
      <Button size="xs" variant="outline" aria-pressed={filter === "All"} onClick={() => { reset(); setFilter("All"); search("") }}>All</Button>
      <Input size="sm" type="search" aria-label="Filter operations" placeholder="Filter operations" className="w-48" maxLength={128}
        autoComplete="off" spellCheck={false} value={query} onChange={e => { reset(); search(e.target.value) }} />
      <span className="mr-auto text-muted-foreground">{count(rows.length, "operation")}</span>
      {rows.length > 10 && <>
        <Button size="xs" variant="ghost" disabled={!page} onClick={() => setPage(page - 1)}>Previous</Button>
        <span>{page + 1} / {Math.ceil(rows.length / 10)}</span>
        <Button size="xs" variant="ghost" disabled={(page + 1) * 10 >= rows.length} onClick={() => setPage(page + 1)}>Next</Button>
      </>}
    </div>
    {chosen ? <>
      <Table aria-label="Profiled operations">
        <TableHeader><TableRow>
          <TableHead>Operation</TableHead><TableHead>Activity</TableHead>
          {(Object.keys(columns) as Metric[]).map(key => <TableSortHead key={key} align="end"
            direction={sort.key === key ? sort.ascending ? "ascending" : "descending" : undefined}
            onSort={() => { reset(); setSort({ key, ascending: key === sort.key && !sort.ascending }) }}>{columns[key]}</TableSortHead>)}
        </TableRow></TableHeader>
        <TableBody>{visible.map((op, i) => <TableRow key={i} data-state={chosen === op ? "selected" : undefined}>
          <TableCell className="max-w-72 font-mono text-xs">
            <button type="button" title={op.name} aria-pressed={chosen === op} onClick={() => select(op)}
              className="block w-full truncate rounded-sm text-left text-action-ink focus-ring hover:underline">{op.name}</button>
          </TableCell>
          <TableCell className="text-xs">{op.activity}</TableCell>
          <TableCell className="text-right tabular-nums">{op.calls}</TableCell>
          <TableCell className="text-right tabular-nums">{format.format(op.total)}</TableCell>
          <TableCell className="text-right tabular-nums">{format.format(op.longest)}</TableCell>
        </TableRow>)}</TableBody>
      </Table>
      <p className="text-muted-foreground">Totals sum inclusive durations across threads and devices. Nested or concurrent events can exceed elapsed time.</p>
      <Experiment op={chosen} workspace={workspace} simulated={simulated} />
    </> : <p>No matching operations.</p>}
  </div>
}

export function TorchProfile({ workspace, initial }: { workspace: Workspace; initial?: TorchTrace }) {
  const [data, setData] = useState<{ trace: TorchTrace; simulated: boolean; id: number } | undefined>(initial && { trace: initial, simulated: false, id: 0 })
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const request = useRef(0)
  function reset(message = "") {
    request.current++
    setData(undefined)
    setError(message)
    setBusy(false)
  }
  async function read(file: File) {
    if (file.size > torchTraceByteLimit) return reset("Choose a trace of at most 16 MiB.")
    reset()
    const id = request.current
    setBusy(true)
    try {
      const bytes = await file.arrayBuffer()
      if (request.current !== id) return
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes)
      try { setData({ trace: parseTorchTrace(text), simulated: false, id }) }
      catch (e) { setError(e instanceof Error ? e.message : "Check the trace JSON.") }
    } catch {
      if (request.current === id) reset("Choose a readable UTF-8 JSON file.")
    } finally {
      if (request.current === id) setBusy(false)
    }
  }
  return <section aria-labelledby="torch-profile-title" className="grid min-w-0 gap-3">
    <SectionHeader titleId="torch-profile-title" title="PyTorch Profiler"
      description="Find expensive CPU operations, GPU kernels and collectives in a saved trace. The file stays on this computer."
      actions={data ? <Button size="sm" variant="ghost" onClick={() => reset()}>Clear trace</Button> :
        <Button size="sm" variant="outline" disabled={busy} onClick={() => {
          reset()
          setData({ trace: parseTorchTrace(example), simulated: true, id: request.current })
        }}>Explore trace example</Button>} />
    <Dropzone inputLabel="PyTorch trace JSON" accept=".json" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => reset("Choose one trace JSON file.")}
      className="min-h-0 flex-wrap items-start gap-3 rounded-lg border bg-transparent p-4 text-left sm:flex-row sm:items-center sm:justify-between">
      <DropzoneHeader className="min-w-0 items-start sm:flex-1 sm:basis-56">
        <DropzoneTitle>{busy ? "Reading trace…" : "Drop a Chrome trace JSON here"}</DropzoneTitle>
        <DropzoneDescription>Complete events · Up to 16 MiB and 100,000 events</DropzoneDescription>
      </DropzoneHeader>
      <DropzoneTrigger size="sm">{data ? "Change trace" : "Choose trace"}</DropzoneTrigger>
    </Dropzone>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {data && <Operations key={data.id} trace={data.trace} simulated={data.simulated} workspace={workspace} />}
    <details className="text-xs leading-5 text-muted-foreground">
      <summary className="cursor-pointer focus-ring">How to export a PyTorch trace</summary>
      <p className="pt-1">After a short capture on the workload host, call <code>prof.export_chrome_trace("trace.json")</code> on the profiler. Use one rank per file. This view reads complete events (phase X) in microseconds.</p>
    </details>
  </section>
}
