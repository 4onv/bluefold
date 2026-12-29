import { useLayoutEffect, useRef, useState } from "react"
import { FileUp } from "lucide-react"
import { Dropzone, DropzoneTrigger } from "@/components/ui/dropzone"
import { parseLlamaBench } from "@/lib/llama-bench"
import { studyTrials } from "@/lib/optuna"
import { parseNccl } from "@/lib/nccl"
import { parseNsight } from "@/lib/nsight"
import { parseSanitizer } from "@/lib/sanitizer"
import { parseServingResults } from "@/lib/serving-results"
import { flight, junit } from "@/lib/diagnostic-reports"
import { parseTorchTrace, readTorchTrace } from "@/lib/torch-profile"

// Identify the likely export by its fields, then let its normal parser validate the whole file.
// Only parsed data crosses into the report view. File names and raw text never enter routing.
async function recognize(file: File) {
  if (file.size > 16 * 1024 * 1024) throw new Error("Choose a report of at most 16 MiB.")
  if (/\.json\.gz$/i.test(file.name)) return { id: "torch", data: await readTorchTrace(file) } as const
  const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()).trim()
  if (file.size > 8 * 1024 * 1024 && (/\.xml$/i.test(file.name) || /"collective_seq_id"\s*:/.test(text)))
    throw new Error("JUnit and Flight Recorder reports must fit within 8 MiB.")
  if (text.startsWith("[") && /"params"\s*:/.test(text) && /"state"\s*:/.test(text) && /"number"\s*:/.test(text)) {
    if (file.size > 8 * 1024 * 1024) throw new Error("Choose a study of at most 8 MiB.")
    return { id: "optuna", data: studyTrials(text) } as const
  }
  if (/\.xml$/i.test(file.name)) return { id: "tests", data: junit(text) } as const
  if (/"entries"\s*:/.test(text) && /"collective_seq_id"\s*:/.test(text)) return { id: "flight", data: flight(text) } as const
  if (text.startsWith("{") || text.startsWith("[")) {
    if (/"traceEvents"\s*:/.test(text) || text.startsWith("[") && /"ph"\s*:/.test(text)) {
      return { id: "torch", data: parseTorchTrace(text) } as const
    }
    if (/"avg_ts"\s*:/.test(text)) return { id: "llama", data: parseLlamaBench(text) } as const
    if (/"request_throughput"\s*:/.test(text)) return { id: "serving", data: await parseServingResults(text) } as const
  }
  if (/^=========\s+(?:COMPUTE-SANITIZER|(?:ERROR|RACECHECK) SUMMARY)/m.test(text)) {
    return { id: "sanitizer", data: parseSanitizer(text) } as const
  }
  if (/^#\s+size\s+count\s+type\s+redop/m.test(text)) return { id: "nccl", data: parseNccl(text) } as const
  if (file.name.toLowerCase().endsWith(".csv")) return { id: "nsight", data: parseNsight(text) } as const
  throw new Error("Unrecognized report. Choose a benchmark, trace or GPU report. For training logs, open Watch.")
}

export type OpenedReport = Awaited<ReturnType<typeof recognize>>

export function OpenReport({ open }: { open: (report: OpenedReport) => void }) {
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const request = useRef(0)
  useLayoutEffect(() => () => { request.current++ }, [])
  async function read(file: File) {
    const id = ++request.current
    setBusy(true)
    setError("")
    try {
      const result = await recognize(file)
      if (id === request.current) open(result)
    } catch (error) {
      if (id === request.current) setError(error instanceof Error && error.constructor === Error ? error.message : "Choose a readable UTF-8 report.")
    } finally {
      if (id === request.current) setBusy(false)
    }
  }
  return <div className="grid max-w-full gap-1 sm:max-w-xs">
    <Dropzone inputLabel="Detect report type" accept=".json,.jsonl,.log,.txt,.csv,.xml,.json.gz" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => { request.current++; setBusy(false); setError("Choose one JSON, JSON.GZ, JSONL, XML, CSV, LOG or TXT file.") }}
      className="min-h-0 w-fit flex-row gap-1.5 rounded-lg border-border bg-transparent p-1">
      <DropzoneTrigger size="sm" disabled={busy}><FileUp />{busy ? "Reading…" : "Open report"}</DropzoneTrigger>
      <span className="pr-1.5 text-xs text-muted-foreground">Auto-detect</span>
    </Dropzone>
    {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
  </div>
}
