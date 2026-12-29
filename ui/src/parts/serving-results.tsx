import { useLayoutEffect, useRef, useState } from "react"
import { EditExperiment } from "./code-launch"
import { EvidenceNote } from "./evidence-note"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { SectionHeader } from "@/components/ui/page-header"
import { parseServingResults, servingByteLimit, servingChange, servingIssues, servingMetrics, type ServingRun } from "@/lib/serving-results"

const number = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 })
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumSignificantDigits: 3, signDisplay: "exceptZero" })
const reading = (value: number | null) => value == null ? "—" : number.format(value)

function Import({ label, choose, initial }: { label: string; choose: (run?: ServingRun) => void; initial?: ServingRun[] }) {
  const [runs, setRuns] = useState<ServingRun[]>(initial ?? [])
  const [index, select] = useState(0)
  const [error, report] = useState("")
  const [busy, loading] = useState(false)
  const sequence = useRef(0)
  useLayoutEffect(() => () => { sequence.current++ }, [])
  const selected = runs[index]
  function reset(message: string) {
    sequence.current++
    report(message)
    setRuns([])
    select(0)
    choose()
    loading(false)
  }
  async function read(file: File) {
    if (file.size > servingByteLimit) return reset("Choose a file of at most 16 MiB.")
    reset("")
    const id = sequence.current
    loading(true)
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
      if (id !== sequence.current) return
      try {
        const results = await parseServingResults(text)
        if (id !== sequence.current) return
        setRuns(results)
        choose(results[0])
        loading(false)
      } catch (e) {
        if (id === sequence.current) reset(e instanceof Error ? e.message : "Check the result format.")
      }
    } catch {
      if (id === sequence.current) reset("Choose a readable UTF-8 file.")
    }
  }
  return <div className="grid min-w-0 content-start gap-2 text-xs">
    <Dropzone inputLabel={label + " serving results"} accept=".json,.jsonl" disabled={busy}
      onFiles={([file]) => void read(file)} onReject={() => reset("Choose one JSON or JSONL file.")}
      className="min-h-0 flex-row flex-wrap justify-between gap-2 rounded-lg border-border bg-transparent p-3 text-left">
      <DropzoneHeader className="min-w-0 items-start">
        <DropzoneTitle>{label}{selected && " · " + selected.format}</DropzoneTitle>
        <span className="text-muted-foreground">{busy ? "Reading…" : selected
          ? reading(selected.metrics.completed) + " completed · " + reading(selected.metrics.duration) + " s"
          : "Drop JSON or JSONL · 16 MiB max"}</span>
      </DropzoneHeader>
      <DropzoneTrigger size="sm" aria-label={(selected ? "Replace " : "Choose ") + label.toLowerCase() + " file"}>
        {selected ? "Replace" : "Choose file"}
      </DropzoneTrigger>
    </Dropzone>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {runs.length > 1 && <select aria-label={label + " run"} className="w-full min-w-0 rounded-md border bg-background p-2 focus-ring"
      value={index} onChange={e => { const i = Number(e.target.value); select(i); choose(runs[i]) }}>
      {runs.map((run, i) => <option key={i} value={i}>Run {i + 1} · {run.format} · {reading(run.metrics.output_throughput)} output tok/s</option>)}
    </select>}
    {selected && <p className="text-muted-foreground">Offered rate {typeof selected.rate === "number"
      ? number.format(selected.rate) + " req/s" : selected.rate ?? "unknown"} · Concurrency limit {selected.concurrency ?? "unknown"}</p>}
  </div>
}

function Measurements({ baseline, candidate }: { baseline?: ServingRun; candidate?: ServingRun }) {
  const both = baseline && candidate
  const issues = baseline && candidate ? servingIssues(baseline, candidate) : (baseline ?? candidate)!.issues
  const missing = [baseline, candidate].some(run => run && run.metrics.failed == null)
  return <div className="grid min-w-0 gap-2 text-xs leading-5">
    {issues.length > 0 && <p role="status" className="text-warning">Check the workload before comparing · {issues.join(", ")}. {both && "Changes hidden."}</p>}
    {missing && <p className="text-warning">Missing failure count. Check the client log for errors.</p>}
    <p className="text-muted-foreground">Output quality is unverified. Check the same model, prompts, sampling settings and hardware before attributing a change to the server.</p>
    <div className="overflow-x-auto">
      <table aria-label="Serving measurements" className="w-full text-right tabular-nums [&_td]:py-1.5 [&_td]:pl-3">
        <thead className="text-muted-foreground"><tr>
          <th scope="col" className="text-left font-medium">Metric</th>
          {baseline && <th scope="col" className="pl-3 font-medium">Baseline</th>}
          {candidate && <th scope="col" className="pl-3 font-medium">Candidate</th>}
          {both && !issues.length && <th scope="col" className="pl-3 font-medium">Change</th>}
        </tr></thead>
        <tbody>{servingMetrics.map(([key, title]) => {
          const a = baseline?.metrics[key] ?? null, b = candidate?.metrics[key] ?? null
          if (a == null && b == null && key !== "failed") return null
          const delta = servingChange(a, b)
          return <tr key={key} className="border-t border-border">
            <th scope="row" className="text-left font-normal">{title}</th>
            {baseline && <td>{reading(a)}</td>}{candidate && <td>{reading(b)}</td>}
            {both && !issues.length && <td>{delta == null ? "—" : percent.format(delta)}</td>}
          </tr>
        })}</tbody>
      </table>
    </div>
    <p className="text-muted-foreground">TTFT measures time to the first token. TPOT averages time per token after the first in each request. ITL measures gaps between tokens. A dash means unavailable. Zero token timings may indicate missing streaming data and are omitted.</p>
    {baseline && <EvidenceNote kind="serving" baseline={baseline} candidate={candidate} />}
  </div>
}

function ServingTask({ baseline }: { baseline: ServingRun }) {
  const measured = servingMetrics.flatMap(([key, label]) => {
    const value = baseline.metrics[key]
    return value == null ? [] : [label + " = " + reading(value)]
  })
  const instruction = [
    "Review the attached serving code and configuration against this benchmark baseline.",
    ...measured,
    baseline.rate != null && "Offered rate = " + baseline.rate,
    baseline.concurrency != null && "Concurrency limit = " + baseline.concurrency,
    baseline.metrics.failed == null && "Failure count unknown. Check errors before tuning.",
    ...baseline.issues,
    "Identify one plausible bottleneck and the evidence needed to confirm it. Propose a single change without assuming which engine produced these timings.",
    "Verify output quality and failures. Repeat the benchmark with identical hardware, model, prompts, sampling, concurrency and request rate. Compare throughput and tail latency.",
  ].filter(Boolean).join("\n")
  return <EditExperiment label="Edit serving code" experiment={{ workspace: "inference", name: "Serving experiment", instruction, serving: baseline }} />
}

export function VerifyServing({ baseline }: { baseline: ServingRun }) {
  const [candidate, setCandidate] = useState<ServingRun>()
  return <section aria-label="Verify serving change" className="grid min-w-0 gap-2">
    <h3 className="text-sm font-medium">Compare against the original benchmark</h3>
    <Import label="Candidate" choose={setCandidate} />
    {candidate && <Measurements baseline={baseline} candidate={candidate} />}
  </section>
}

export function ServingResults({ initial }: { initial?: ServingRun[] }) {
  const [baseline, setBaseline] = useState<ServingRun | undefined>(initial?.[0])
  const [candidate, setCandidate] = useState<ServingRun>()
  const [generation, replace] = useState(0)
  return <section aria-label="Serving benchmarks" className="grid min-w-0 gap-3">
    <SectionHeader title="Serving benchmarks" description="Compare AIPerf, vLLM and SGLang summary exports locally. Files stay on this device."
      actions={(baseline || candidate) && <Button variant="ghost" size="sm" onClick={() => {
        setBaseline(undefined); setCandidate(undefined); replace(value => value + 1)
      }}>Clear results</Button>} />
    <div key={generation} className="grid min-w-0 gap-3 sm:grid-cols-2">
      <Import label="Baseline" choose={setBaseline} initial={generation ? undefined : initial} />
      <Import label="Candidate" choose={setCandidate} />
    </div>
    {(baseline || candidate) && <Measurements baseline={baseline} candidate={candidate} />}
    {baseline && <div><ServingTask baseline={baseline} /></div>}
    <details className="text-xs leading-5 text-muted-foreground">
      <summary className="cursor-pointer focus-ring">How to export serving results</summary>
      <p className="mt-2">Choose a single <code>profile_export_aiperf.json</code> from NVIDIA AIPerf. Add <code>--save-result</code> to <code>vllm bench serve</code> or use <code>--output-file results.jsonl</code> in SGLang’s serving benchmark. Choose one run per side. You can use the same JSONL file twice. Only aggregate fields are compared.</p>
    </details>
  </section>
}
