import { useState } from "react"
import { call, useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { SectionHeader } from "@/components/ui/page-header"
import { parseNsight, type KernelProfile } from "@/lib/nsight"
import { ProblemNote } from "./state"
import { EditExperiment } from "./code-launch"

type Plan = { source: string; binary: string; program: string; size: number; arguments: string[]; stamp: string }
type Slice = { name: string; calls: number; totalNs: number; longestNs: number }
type Capture = { kind: "nsight"; csv: string } | { kind: "perfetto"; slices: Slice[] }
const ms = (ns: number) => (ns / 1e6).toLocaleString("en-US", { maximumFractionDigits: 6 })

function Slices({ rows, workspace }: { rows: Slice[]; workspace: "training" | "inference" }) {
  const [selected, select] = useState(0)
  const row = rows[selected]
  return <div className="grid min-w-0 gap-3 text-xs">
    <p>Up to 128 named slices by total inclusive time. Nested or concurrent slices can overlap. Names are shortened to 160 characters.</p>
    <div className="max-h-96 overflow-auto">
      <table aria-label="Perfetto slices" className="w-full text-right tabular-nums [&_td]:py-2 [&_td]:pr-2">
        <thead className="sticky top-0 bg-background"><tr><th className="text-left">Slice</th><th>Calls</th><th>Total ms</th><th>Longest ms</th></tr></thead>
        <tbody>{rows.map((item, index) => <tr key={index} className="border-t data-[selected=true]:bg-selection-tint" data-selected={index === selected}>
          <td className="max-w-64 text-left"><button className="cursor-pointer text-left font-mono text-action-ink [overflow-wrap:anywhere] focus-ring"
            aria-pressed={index === selected} onClick={() => select(index)}>{item.name}</button></td>
          <td>{item.calls}</td><td>{ms(item.totalNs)}</td><td>{ms(item.longestNs)}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <EditExperiment label="Review selected slice" experiment={{ workspace, name: "Perfetto investigation", instruction:
        "Selected Perfetto slice · " + row.calls + " calls, " + ms(row.totalNs) + " ms inclusive, " + ms(row.longestNs) +
        " ms longest. Check overlap and dependencies before attributing a bottleneck. Propose one isolated change with a correctness test and an unprofiled repeat." }} />
      Slice names stay local. Add the relevant symbol to the request if needed.
    </div>
  </div>
}

export function ProfileReader({ onProfile, workspace }: {
  onProfile?: (data: KernelProfile) => void; workspace: "inference" | "training"
}) {
  const [path, edit] = useState("")
  const [plan, preview] = useState<Plan>()
  const [slices, show] = useState<Slice[]>()
  const act = useAction()
  const hint = onProfile ? ".ncu-rep or .nsys-rep" : ".pftrace or .perfetto-trace"
  function clear() { show(undefined); preview(undefined); act.clear() }
  return <section aria-label="Native report reader" className="grid min-w-0 gap-3">
    <SectionHeader title={onProfile ? "Convert an Nsight capture" : "Perfetto Trace Processor"}
      description={"Enter the absolute path to a local " + hint + " file. Review the installed reader before it processes a temporary copy. Only open trusted captures."} />
    <form className="flex flex-wrap items-center gap-2" onSubmit={e => {
      e.preventDefault()
      if (act.going || !path.trim()) return
      clear()
      void act.run(async () => {
        const value = await call<Plan & { kind: string }>("profile_reader_preview", { path: path.trim() })
        if (value.kind !== (onProfile ? "nsight" : "perfetto")) throw new Error("Choose a " + hint + " file.")
        preview(value)
      })
    }}>
      <Input className="min-w-0 flex-1 basis-64" placeholder={onProfile ? "~/captures/run.ncu-rep" : "~/captures/run.pftrace"}
        autoComplete="off" spellCheck={false} aria-label="Capture path" disabled={act.going} value={path} onChange={e => { edit(e.target.value); clear() }} />
      <Button variant="outline" size="sm" disabled={!path.trim() || act.going}>Review reader</Button>
    </form>
    {plan && <div className="grid min-w-0 gap-2 text-xs">
      <p className="[overflow-wrap:anywhere]">{plan.source} · {plan.size.toLocaleString("en-US")} bytes · 90 second limit</p>
      <code className="whitespace-pre-wrap rounded-md bg-muted p-3 [overflow-wrap:anywhere]">{[plan.binary, ...plan.arguments].map(a => JSON.stringify(a)).join(" ")}</code>
      <p>Only proceed if you trust this local program. Some processor wrappers download binaries on first use.</p>
      <div><Button loading={act.going} size="sm" onClick={() => void act.run(async () => {
        const data = await call<Capture>("read_profile", { path: path.trim(), stamp: plan.stamp, approved: true })
        if (data.kind === "nsight") onProfile?.(parseNsight(data.csv))
        else show(data.slices)
        preview(undefined)
      })}>Run reader</Button></div>
    </div>}
    <ProblemNote problem={act.problem} />
    {slices && <Slices rows={slices} workspace={workspace} />}
  </section>
}
