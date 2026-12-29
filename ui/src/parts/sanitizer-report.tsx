import { useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { SectionHeader } from "@/components/ui/page-header"
import { parseSanitizer, sanitizerByteLimit, sanitizerPlan, type SanitizerSummary } from "@/lib/sanitizer"
import { count, number } from "@/lib/words"
import { EditExperiment } from "./code-launch"

type Workspace = "inference" | "training"

function Findings({ report, workspace }: { report: SanitizerSummary; workspace: Workspace }) {
  const { errors, race, leaks, findings } = report
  const flagged = !!(errors || race?.displayed || leaks?.allocations || leaks?.bytes || findings.length)
  return <div className="grid min-w-0 gap-2 text-xm leading-5">
    <p role="status" className="flex flex-wrap gap-x-4 gap-y-1 font-medium tabular-nums">
      <span>{count(errors, "error")} reported</span>
      {race && <><span>{count(race.displayed, "hazard")} displayed</span><span>{count(race.warnings, "warning")}</span></>}
      {leaks && <span>{count(leaks.bytes, "byte")} leaked in {count(leaks.allocations, "allocation")}</span>}
    </p>
    {findings.length > 0 && <>
      <ul aria-label="Recognized diagnostics" className="divide-y border-y">
        {findings.map(f => <li key={f.title} className="grid gap-x-4 gap-y-1 py-2 sm:grid-cols-[minmax(12rem,1fr)_2fr]">
          <div><h3 className="font-medium">{f.title}</h3>
            <p className="text-xs text-muted-foreground">{count(f.count, "message")} · First on line {number(f.firstLine)}</p>
          </div>
          <p>{f.check}</p>
        </li>)}
      </ul>
      <p className="text-xs text-muted-foreground">These counts describe recognized messages. A single report can group many hazards.</p>
    </>}
    {flagged ? <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="min-w-0 flex-1 basis-52">Inspect the original log for locations. Repeat the same check after editing and verify outputs separately.</p>
      <EditExperiment label="Edit CUDA code" experiment={{ workspace, name: "CUDA correctness", instruction: sanitizerPlan(report) }} />
    </div> : <p className="text-muted-foreground">This summary covers only the selected tool and workload. Check suppressions and compare outputs against a reference.</p>}
  </div>
}

export function SanitizerReport({ workspace, initial }: { workspace: Workspace; initial?: SanitizerSummary }) {
  const [report, setReport] = useState<SanitizerSummary | undefined>(initial)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const sequence = useRef(0)
  function reset(message = "") {
    sequence.current++
    setReport(undefined)
    setError(message)
    setBusy(false)
  }
  async function read(file: File) {
    if (file.size > sanitizerByteLimit) return reset("Choose a log of at most 8 MiB.")
    reset()
    const id = sequence.current
    setBusy(true)
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
      if (sequence.current !== id) return
      try { setReport(parseSanitizer(text)) }
      catch (e) { setError(e instanceof Error ? e.message : "Check the report format.") }
    } catch {
      if (sequence.current === id) reset("Choose a readable UTF-8 text log.")
    } finally {
      if (sequence.current === id) setBusy(false)
    }
  }
  return <section aria-label="Compute Sanitizer" className="grid min-w-0 gap-3">
    <SectionHeader title="Compute Sanitizer" description="Inspect a saved NVIDIA diagnostic log locally. Paths, stack frames and source text stay out of the editing request."
      actions={report && <Button variant="ghost" size="sm" onClick={() => reset()}>Clear log</Button>} />
    <Dropzone inputLabel="Compute Sanitizer log" accept=".txt,.log" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => reset("Choose one .txt or .log file.")}
      className="min-h-0 flex-row flex-wrap justify-between gap-2 rounded-lg border-border bg-transparent p-3 text-left">
      <DropzoneHeader className="min-w-0 items-start">
        <DropzoneTitle>{busy ? "Reading log…" : "Drop a Compute Sanitizer log"}</DropzoneTitle>
        <span className="text-xs text-muted-foreground">One run · .log or .txt · 8 MiB max</span>
      </DropzoneHeader>
      <DropzoneTrigger size="sm">{report ? "Replace log" : "Choose log"}</DropzoneTrigger>
    </Dropzone>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {report && <Findings report={report} workspace={workspace} />}
    <details className="text-xs leading-5 text-muted-foreground">
      <summary className="cursor-pointer focus-ring">How to save a sanitizer log</summary>
      <p className="mt-2">On the GPU host, replace <code>./app</code> with your executable and arguments. Use a small representative workload. Save a separate file for each tool.</p>
      <code className="[overflow-wrap:anywhere]">compute-sanitizer --tool memcheck --leak-check full --log-file memory.log ./app</code>
      <p>For shared-memory races, uninitialized reads or barriers, use <code>racecheck</code>, <code>initcheck</code> or <code>synccheck</code> without the leak flag.</p>
    </details>
  </section>
}
