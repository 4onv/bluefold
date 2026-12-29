import { useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { SectionHeader } from "@/components/ui/page-header"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ncclByteLimit, parseNccl, relativeChange, type NcclReading, type NcclReport, type NcclRow } from "@/lib/nccl"
import { count } from "@/lib/words"
import { EditExperiment } from "./code-launch"

type Workspace = "inference" | "training"
const example = [
  "# out-of-place in-place",
  "# size count type redop root time algbw busbw #wrong time algbw busbw #wrong",
  "# (B) (elements) (us) (GB/s) (GB/s) (us) (GB/s) (GB/s)",
  "65536 16384 float sum -1 10 6.55 9.83 0 11 5.96 8.94 0",
  "1048576 262144 float sum -1 50 20.97 31.46 0 40 26.21 39.32 0",
  "4194304 1048576 float sum -1 80 52.43 78.64 0 77 54.47 81.71 0",
  "8388608 2097152 float sum -1 130 64.53 96.79 0 133 63.07 94.61 0",
].join("\n")
const format = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 })
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumSignificantDigits: 3, signDisplay: "exceptZero" })
const metrics = { time: "Time (µs)", algbw: "Algorithm (GB/s)", busbw: "Bus (GB/s)" }
function wrong(reading: NcclReading) {
  return reading.wrong == null ? <span className="text-muted-foreground">Unchecked</span> :
    <span className={reading.wrong ? "text-destructive" : ""}>{reading.wrong} wrong</span>
}
function status(row: NcclRow) {
  if (row.out.wrong || row.inPlace.wrong) return "Mismatch"
  if (row.out.wrong == null || row.inPlace.wrong == null) return "Unchecked"
  return "0 wrong"
}

function Details({ row, workspace, simulated, failure }: { row: NcclRow; workspace: Workspace; simulated: boolean; failure: boolean }) {
  const check = failure || status(row) !== "0 wrong"
  const plan = check ? "Reproduce with validation enabled and resolve any mismatches or run failures before tuning." :
    "Match the workload’s collective, message size, rank placement and buffer semantics. Check exposed communication time in a trace before tuning."
  const summary = (r: NcclReading) => [r.time + " µs", r.algbw + " GB/s algorithm", r.busbw + " GB/s bus",
    r.wrong == null ? "unchecked" : r.wrong + " wrong"].join(" · ")
  const instruction = [
    simulated ? "Simulated NCCL Tests example" : "NCCL Tests measurement",
    row.bytes + " bytes · " + row.count + " elements", "Out-of-place · " + summary(row.out), "In-place · " + summary(row.inPlace),
    failure && "The run reported a warning or failure.", plan,
    "Propose one controlled change in the attached code. Preserve collective ordering and buffer lifetime.",
    workspace === "inference" ? "Check output correctness, P95 latency and tokens per second at fixed load." :
      "Check gradient correctness, training step time and validation loss at fixed effective batch.",
  ].filter(Boolean).join("\n")
  return <section aria-label="Placement comparison" className="grid min-w-0 gap-2">
    <h3 className="font-medium tabular-nums">{row.bytes.toLocaleString("en-US")} bytes · {row.count.toLocaleString("en-US")} elements · {row.type} · {row.reduction} · Root {row.root}</h3>
    <Table aria-label="Placement measurements" className="text-xs tabular-nums">
      <TableHeader><TableRow>
        <TableHead>Metric</TableHead><TableHead className="text-right">Out-of-place</TableHead>
        <TableHead className="text-right">In-place</TableHead><TableHead className="text-right">Change</TableHead>
      </TableRow></TableHeader>
      <TableBody>
        {(Object.keys(metrics) as (keyof typeof metrics)[]).map(key => {
          const out = row.out[key], inside = row.inPlace[key], delta = relativeChange(out, inside)
          return <TableRow key={key}>
            <TableCell>{metrics[key]}</TableCell>
            <TableCell className="text-right">{format.format(out)}</TableCell>
            <TableCell className="text-right">{format.format(inside)}</TableCell>
            <TableCell className="text-right">{delta == null ? "—" : percent.format(delta)}</TableCell>
          </TableRow>
        })}
        <TableRow>
          <TableCell>Validation</TableCell>
          <TableCell className="text-right">{wrong(row.out)}</TableCell>
          <TableCell className="text-right">{wrong(row.inPlace)}</TableCell>
          <TableCell className="text-right">—</TableCell>
        </TableRow>
      </TableBody>
    </Table>
    <p className="text-xs leading-5 text-muted-foreground">Change is relative to out-of-place. Zero baselines have no percentage. Bus bandwidth uses the collective’s traffic factor. It cannot identify the physical link.</p>
    <div className="flex flex-wrap items-center gap-2 border-l-2 border-chart-4 pl-3">
      <p className="min-w-0 flex-1 basis-64 text-xs leading-5">{plan}</p>
      <EditExperiment label="Edit collective test" experiment={{ name: "Collective validation", workspace, instruction }} />
    </div>
  </section>
}

function Measurements({ report, workspace, simulated }: { report: NcclReport; workspace: Workspace; simulated: boolean }) {
  const [selected, select] = useState(0)
  const { rows, failure } = report
  const errors = rows.filter(row => status(row) === "Mismatch").length
  const page = Math.floor(selected / 10)
  return <div className="grid min-w-0 gap-3 text-xm">
    {failure && <p role="alert" className="text-warning">This log contains a warning or failure. Measurements may be incomplete. Inspect the original log.</p>}
    <div className="flex flex-wrap items-center gap-2">
      <p className="mr-auto font-medium" role="status">{simulated && "Simulated results · "}{count(rows.length, "row")} · {errors} with mismatches</p>
      {rows.length > 10 && <>
        <Button size="xs" variant="ghost" disabled={!page} onClick={() => select((page - 1) * 10)}>Previous</Button>
        <span>{page + 1} / {Math.ceil(rows.length / 10)}</span>
        <Button size="xs" variant="ghost" disabled={(page + 1) * 10 >= rows.length} onClick={() => select((page + 1) * 10)}>Next</Button>
      </>}
    </div>
    <Table aria-label="NCCL measurements" className="text-xm tabular-nums">
      <TableHeader><TableRow>
        <TableHead>Message (B)</TableHead><TableHead className="text-right">Out bus (GB/s)</TableHead>
        <TableHead className="text-right">In bus (GB/s)</TableHead><TableHead className="text-right">Validation</TableHead>
      </TableRow></TableHeader>
      <TableBody>{rows.slice(10 * page, 10 * page + 10).map((row, i) => {
        const index = page * 10 + i
        return <TableRow key={index} data-state={index === selected ? "selected" : undefined}>
          <TableCell>
            <button type="button" aria-label={"Inspect row " + (index + 1)} aria-description={row.bytes + " bytes"}
              aria-pressed={index === selected} onClick={() => select(index)}
              className="rounded-sm text-action-ink hover:underline focus-ring">{row.bytes.toLocaleString("en-US")}</button>
          </TableCell>
          <TableCell className="text-right">{format.format(row.out.busbw)}</TableCell>
          <TableCell className="text-right">{format.format(row.inPlace.busbw)}</TableCell>
          <TableCell className={"text-right " + (status(row) === "Mismatch" ? "text-destructive" : "")}>{status(row)}</TableCell>
        </TableRow>
      })}</TableBody>
    </Table>
    <Details row={rows[selected]} simulated={simulated} failure={failure} workspace={workspace} />
  </div>
}

export function NcclResults({ workspace, initial }: { workspace: Workspace; initial?: NcclReport }) {
  const [data, setData] = useState<{ report: NcclReport; simulated: boolean; id: number } | undefined>(initial && { report: initial, simulated: false, id: 0 })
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
    if (file.size > ncclByteLimit) return reset("Choose NCCL Tests output of at most 2 MiB.")
    reset()
    const id = request.current
    setBusy(true)
    try {
      const bytes = await file.arrayBuffer()
      if (request.current !== id) return
      const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes)
      try { setData({ report: parseNccl(text), simulated: false, id }) }
      catch (e) { setError(e instanceof Error ? e.message : "Check the NCCL Tests report.") }
    } catch {
      if (request.current === id) reset("Choose a readable UTF-8 log file.")
    } finally {
      if (request.current === id) setBusy(false)
    }
  }
  return <section aria-labelledby="nccl-title" className="grid min-w-0 gap-3">
    <SectionHeader titleId="nccl-title" title="NCCL Tests"
      description="Select a message size to compare time, bandwidth and validation across buffer placements. The report stays local."
      actions={data ? <Button size="sm" variant="ghost" onClick={() => reset()}>Clear results</Button> :
        <Button size="sm" variant="outline" disabled={busy} onClick={() => {
          reset()
          setData({ report: parseNccl(example), simulated: true, id: request.current })
        }}>Explore NCCL example</Button>} />
    <Dropzone inputLabel="NCCL Tests output" accept=".txt,.log" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => reset("Choose one text log.")}
      className="min-h-0 flex-wrap items-start gap-3 rounded-lg border bg-transparent p-4 text-left sm:flex-row sm:items-center sm:justify-between">
      <DropzoneHeader className="min-w-0 items-start sm:flex-1 sm:basis-56">
        <DropzoneTitle>{busy ? "Reading results…" : "Drop NCCL Tests output here"}</DropzoneTitle>
        <DropzoneDescription>Standard table with headers · .txt or .log · Up to 2 MiB</DropzoneDescription>
      </DropzoneHeader>
      <DropzoneTrigger size="sm">{data ? "Change report" : "Choose report"}</DropzoneTrigger>
    </Dropzone>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {data && <Measurements key={data.id} report={data.report} workspace={workspace} simulated={data.simulated} />}
  </section>
}
