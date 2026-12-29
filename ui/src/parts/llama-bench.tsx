import { useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { SectionHeader } from "@/components/ui/page-header"
import { llamaByteLimit, llamaChange, llamaPlan, parseLlamaBench, type LlamaRun } from "@/lib/llama-bench"
import { count } from "@/lib/words"
import { EditExperiment } from "./code-launch"

const speed = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 })
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumSignificantDigits: 3, signDisplay: "exceptZero" })
const pageSize = 10

function Sweep({ runs }: { runs: LlamaRun[] }) {
  const [selected, select] = useState(runs[0])
  const [phase, filter] = useState("All")
  const [page, show] = useState(0)
  const visible = phase === "All" ? runs : runs.filter(run => run.phase === phase)
  const start = page * pageSize
  return <div className="grid min-w-0 gap-3 text-xs leading-5">
    <div className="flex flex-wrap items-center gap-2">
      <select className="rounded-md border bg-background px-2 py-1 focus-ring" aria-label="Benchmark phase" value={phase}
        onChange={e => {
          const next = e.target.value
          filter(next)
          show(0)
          if (next !== "All" && selected.phase !== next) select(runs.find(run => run.phase === next)!)
        }}>
        <option value="All">All phases</option>
        {[...new Set(runs.map(run => run.phase))].map(key => <option key={key}>{key}</option>)}
      </select>
      <span className="mr-auto">{count(visible.length, "run")}</span>
      {visible.length > pageSize && <>
        <Button size="xs" variant="ghost" disabled={!page} onClick={() => show(page - 1)}>Previous</Button>
        <span>{page + 1} / {Math.ceil(visible.length / pageSize)}</span>
        <Button size="xs" variant="ghost" disabled={start + pageSize >= visible.length} onClick={() => show(page + 1)}>Next</Button>
      </>}
    </div>
    <div className="min-w-0 overflow-x-auto">
      <table aria-label="llama-bench runs" className="w-full text-right whitespace-nowrap tabular-nums [&_td]:py-1 [&_td]:pr-3 [&_th]:pr-3">
        <thead className="text-muted-foreground"><tr>
          {["Run", "Phase", "Mean tok/s", "SD tok/s", "Change", "Model", "Prompt", "Generated", "Depth", "Threads", "Batch", "Microbatch", "GPU layers"]
            .map(title => <th className="font-medium" scope="col" key={title}>{title}</th>)}
        </tr></thead>
        <tbody>{visible.slice(start, start + pageSize).map(run => {
          const change = llamaChange(selected, run)
          return <tr key={run.id} className="border-t data-[selected=true]:bg-(--selection-tint)" data-selected={run === selected}>
            <th scope="row"><Button size="xs" variant={run === selected ? "secondary" : "ghost"} aria-label={"Select run " + run.id}
              aria-pressed={run === selected} onClick={() => select(run)}>{run.id}</Button></th>
            <td>{run.phase}</td><td>{speed.format(run.speed)}</td><td>{run.spread == null ? "—" : speed.format(run.spread)}</td>
            <td>{run === selected ? "Base" : change != null ? percent.format(change) : "—"}</td>
            {[run.model, run.prompt, run.generation, run.depth, run.threads, run.batch, run.microbatch, run.gpuLayers].map((n, i) => <td key={i}>{n ?? "—"}</td>)}
          </tr>
        })}</tbody>
      </table>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-2 border-l-2 border-chart-4 pl-3">
      <div className="min-w-0 flex-1 basis-56">
        <p className="font-medium">Selected run {selected.id} · {selected.phase} · {speed.format(selected.speed)} tok/s</p>
        <p>Prompt {selected.prompt} · Generated {selected.generation} · Threads {selected.threads ?? "—"} · GPU layers {selected.gpuLayers ?? "—"}</p>
      </div>
      <EditExperiment label="Edit inference code" experiment={{ workspace: "inference", name: "llama.cpp experiment", instruction: llamaPlan(selected) }} />
    </div>
    <p className="text-muted-foreground">Select a run number to set the baseline. Change requires the same model filename, prompt length, generation length and known depth. Model numbers are local to this file. Check the hardware, build and quantization separately.</p>
    <p className="text-muted-foreground">SD is the reported standard deviation. A dash means unavailable. Combined speed includes both prompt and generated tokens. GPU layers shows the requested setting, including −1. Check actual offload and output quality independently.</p>
  </div>
}

export function LlamaBench({ initial }: { initial?: ReturnType<typeof parseLlamaBench> }) {
  const [runs, setRuns] = useState(initial)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const sequence = useRef(0)
  function reset(message = "") {
    sequence.current++
    setRuns(undefined)
    setError(message)
    setBusy(false)
  }
  async function read(file: File) {
    if (file.size > llamaByteLimit) return reset("Choose a llama-bench export of at most 8 MiB.")
    reset()
    const id = sequence.current
    setBusy(true)
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
      if (sequence.current !== id) return
      try { setRuns(parseLlamaBench(text)) }
      catch (e) { setError(e instanceof Error ? e.message : "Check the sweep format.") }
    } catch {
      if (sequence.current === id) reset("Choose a readable UTF-8 file.")
    } finally {
      if (sequence.current === id) setBusy(false)
    }
  }
  return <section aria-label="llama.cpp benchmarks" className="grid min-w-0 gap-3">
    <SectionHeader title="llama.cpp benchmarks" description="Inspect a local llama-bench sweep from a Mac, CPU or GPU host. Files stay on this device."
      actions={runs && <Button size="sm" variant="ghost" onClick={() => reset()}>Clear sweep</Button>} />
    <Dropzone inputLabel="llama-bench results" accept=".json,.jsonl" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => reset("Choose one JSON or JSONL file.")}
      className="min-h-0 flex-row flex-wrap justify-between gap-2 rounded-lg border-border bg-transparent p-3 text-left">
      <DropzoneHeader className="min-w-0 items-start">
        <DropzoneTitle>{busy ? "Reading sweep…" : "Drop llama-bench results"}</DropzoneTitle>
        <span className="text-xs text-muted-foreground">JSON or JSONL · Up to 8 MiB and 2,048 runs</span>
      </DropzoneHeader>
      <DropzoneTrigger size="sm">{runs ? "Replace sweep" : "Choose sweep"}</DropzoneTrigger>
    </Dropzone>
    {!!runs?.length && <Sweep key={sequence.current} runs={runs} />}
    {error && <p role="alert" className="text-destructive">{error}</p>}
    <details className="text-xs leading-5 text-muted-foreground">
      <summary className="cursor-pointer focus-ring">How to export a llama-bench sweep</summary>
      <p className="mt-2">Replace the example model path. This CPU example varies the thread count for prompt processing and generation.</p>
      <code className="[overflow-wrap:anywhere]">llama-bench -m model.gguf -ngl 0 -t 4,8 -p 512 -n 128 -o json &gt; sweep.json</code>
    </details>
  </section>
}
