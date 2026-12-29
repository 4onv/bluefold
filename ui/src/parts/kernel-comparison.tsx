import { useRef, useState } from "react"
import { Dropzone, DropzoneTrigger } from "@/components/ui/dropzone"
import { parseNsight, profileByteLimit, type Kernel } from "@/lib/nsight"

const number = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 })
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumSignificantDigits: 4, signDisplay: "exceptZero" })

function Reading({ label, before, after }: { label: string; before?: number | null; after?: number | null }) {
  if (before == null || after == null) return null
  return <tr className="border-t border-border">
    <th scope="row" className="py-1 text-left font-normal">{label}</th>
    <td>{number.format(before)}</td><td>{number.format(after)}</td>
  </tr>
}

export function KernelComparison({ baseline }: { baseline: Kernel }) {
  const [candidate, setCandidate] = useState<Kernel>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const request = useRef(0)
  const before = baseline.durationNs
  if (!before) return <p className="text-xs text-muted-foreground">Capture a positive duration for the baseline to compare kernel time.</p>

  function reset(message: string) {
    request.current++
    setError(message)
    setCandidate(undefined)
    setBusy(false)
  }
  async function read(file: File) {
    if (file.size > profileByteLimit) return reset("Choose a CSV file of at most 16 MiB.")
    reset("")
    const id = request.current
    setBusy(true)
    try {
      const bytes = await file.arrayBuffer()
      if (id !== request.current) return
      const profile = parseNsight(new TextDecoder("utf-8", { fatal: true }).decode(bytes))
      if (profile.source !== "compute") return reset("Use an Nsight Compute raw CSV with individual launches.")
      const matches = profile.kernels.filter(k => k.name === baseline.name)
      if (!matches.length) return reset("No matching kernel. Check the full kernel name in both captures.")
      if (matches.length > 1) return reset("Multiple matching launches. Export just the corresponding launch.")
      if (!matches[0].durationNs) return reset("Include a positive duration for the matching launch.")
      setCandidate(matches[0])
      setBusy(false)
    } catch {
      if (id === request.current) reset("Choose a valid UTF-8 Nsight Compute raw CSV with base units.")
    }
  }
  const after = candidate?.durationNs
  const change = after && (after - before) / before
  return <section aria-label="Kernel comparison" className="grid min-w-0 gap-2 border-t border-border pt-3 text-xs leading-5">
    <h3 className="font-medium">Compare kernel time</h3>
    <code className="truncate" title={baseline.name}>{baseline.name}</code>
    <Dropzone inputLabel="Candidate Nsight CSV" accept=".csv" disabled={busy} onFiles={([file]) => void read(file)}
      onReject={() => reset("Choose one Nsight Compute CSV file.")}
      className="min-h-0 flex-row flex-wrap justify-between gap-2 rounded-lg border-border bg-transparent p-2 text-left">
      <span className="text-muted-foreground">Nsight Compute · 16 MiB max · Local only</span>
      <DropzoneTrigger size="sm">{busy ? "Reading…" : candidate ? "Replace CSV" : "Choose candidate CSV"}</DropzoneTrigger>
    </Dropzone>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {candidate && after != null && change != null && <>
      <p role="status" className="font-medium tabular-nums">Duration change {Number.isFinite(change) ? percent.format(change) : "unavailable"}</p>
      <div className="max-h-52 overflow-auto">
        <table aria-label="Kernel measurements" className="w-full text-right tabular-nums [&_td]:pl-3">
          <thead className="sticky top-0 bg-background text-muted-foreground"><tr>
            <th scope="col" className="text-left font-normal">Metric</th>
            <th scope="col" className="pl-3 font-normal">Baseline</th>
            <th scope="col" className="pl-3 font-normal">Candidate</th>
          </tr></thead>
          <tbody>
            <Reading label="Duration (µs)" before={before / 1000} after={after / 1000} />
            <Reading label="Occupancy (%)" before={baseline.occupancy} after={candidate.occupancy} />
            <Reading label="Grid (blocks)" before={baseline.counters?.grid} after={candidate.counters?.grid} />
            <Reading label="Block (threads)" before={baseline.counters?.threads} after={candidate.counters?.threads} />
            <Reading label="Registers / thread" before={baseline.counters?.registers} after={candidate.counters?.registers} />
            <Reading label="L1/TEX bytes" before={baseline.counters?.memory["L1/TEX"].bytes} after={candidate.counters?.memory["L1/TEX"].bytes} />
            <Reading label="L1/TEX hit (%)" before={baseline.counters?.memory["L1/TEX"].hit} after={candidate.counters?.memory["L1/TEX"].hit} />
            <Reading label="L2 bytes" before={baseline.counters?.memory.L2.bytes} after={candidate.counters?.memory.L2.bytes} />
            <Reading label="L2 hit (%)" before={baseline.counters?.memory.L2.hit} after={candidate.counters?.memory.L2.hit} />
            <Reading label="DRAM bytes" before={baseline.counters?.memory.DRAM.bytes} after={candidate.counters?.memory.DRAM.bytes} />
          </tbody>
        </table>
      </div>
    </>}
    <p className="text-muted-foreground">Match the same launch, GPU, inputs and profiler settings. Check output correctness and end-to-end latency separately.</p>
  </section>
}
