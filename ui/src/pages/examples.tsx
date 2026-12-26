import { useState } from "react"
import { ArrowRight, ArrowUpRight } from "lucide-react"
import { call, useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { PageHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { ProblemNote } from "@/parts/state"
import { StatusBadge, type TraceSummary } from "@/parts/trace"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"

export type Handoff = { project: string; name: string; path: string; rows: number; method: "sft" | "dpo" }

export function ExamplesPage({ project, traces, handoff }: { project: string | null; traces: TraceSummary[]; handoff: (data: Handoff) => void }) {
  const windows = useNativeWindows()
  const action = useAction()
  const [method, setMethod] = useState("sft")
  const [selected, setSelected] = useState<string[]>([])
  const candidates = traces.filter(t => t.use === "train")
  const eligible = candidates.filter(t => method === "sft" || t.outcome === "fail")
  const chosen = eligible.filter(t => selected.includes(t.id))
  return <div className="grid min-w-0 gap-6">
    <PageHeader title="Training examples" description="Use reviewed cases from Eval as the training file. Supply separate practice and test data in Train. Regression cases stay out." />
    {!candidates.length ? <section className="grid justify-items-start gap-3 rounded-xl border border-border p-6">
      <h2 className="text-lg font-medium">Start with a corrected answer</h2>
      <p className="max-w-prose text-sm text-muted-foreground">Open a trace in Monitor. Label its task input and expected answer, then choose Training examples. You decide which cases to send to Train.</p>
      <Button variant="outline" asChild><a href={at("eval")}>Open monitor<ArrowRight /></a></Button>
    </section> : <>
      <div className="grid gap-2">
        <SegmentedControl aria-label="Training method" value={method} onValueChange={v => { if (v) { setMethod(v); setSelected([]) } }}>
          <SegmentedControlItem value="sft">SFT</SegmentedControlItem>
          <SegmentedControlItem value="dpo">DPO</SegmentedControlItem>
        </SegmentedControl>
        <p className="text-xm text-muted-foreground">{method === "sft" ? "Learn the expected answers." : "Prefer the expected answer over a different observed answer. Confirm the preference before selecting a case."}</p>
      </div>
      <div className="divide-y divide-border border-y border-border text-sm">
        <label className="flex items-center gap-3 py-3 font-medium"><input type="checkbox" disabled={!eligible.length} checked={chosen.length > 0 && chosen.length === eligible.length} onChange={e => setSelected(e.target.checked ? eligible.map(t => t.id) : [])} />Select all eligible · {eligible.length}</label>
        {candidates.map(t => <div key={t.id} className="flex flex-wrap items-center gap-3 py-3">
          <label className="flex min-w-0 flex-1 items-center gap-3"><input type="checkbox" aria-label={`Select ${t.name} · ${t.version}`} disabled={method === "dpo" && t.outcome !== "fail"} checked={selected.includes(t.id)} onChange={e => setSelected(e.target.checked ? [...selected, t.id] : selected.filter(id => id !== t.id))} />
            <span className="min-w-0 truncate">{t.name} · {t.version}{t.example ? " · Example" : ""}</span></label>
          <StatusBadge task value={t.outcome} />
          <Button asChild size="sm" variant="ghost"><a href={at("eval", t.id)}>Review<ArrowUpRight /></a></Button>
        </div>)}
      </div>
      <div className="grid justify-items-start gap-2">
        <Button disabled={!project || !chosen.length} loading={action.going} onClick={() => void action.run(async () => {
          const data = await call<Omit<Handoff, "project">>("trace_training_data", { project, method, ids: chosen.map(({ id, revision }) => ({ id, revision })) })
          handoff({ ...data, project: project! })
        })}>{windows ? "Prepare data" : "Continue to Train"} · {chosen.length}<ArrowRight /></Button>
        <p className="text-xs text-muted-foreground">Writes a local JSONL file. Training starts only after you configure and confirm the run.</p>
        <ProblemNote problem={action.problem} />
      </div>
    </>}
  </div>
}
