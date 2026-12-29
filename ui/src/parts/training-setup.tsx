import type { Split, Tool } from "@/api"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import type { Picked } from "@/parts/file"

export const datasetTypes = ".jsonl,.json,.csv,.tsv,.ndjson"
export type DatasetDraft = { project: string; method: string; single?: { source: Picked; split: Split } }

/** The tool to start with: one that is here already, otherwise the one that needs less space. */
export const firstTool = (tools: Tool[] | undefined) => tools?.filter(t => t.runs.sft?.canRun).sort((a, b) => Number(b.installed) - Number(a.installed) || (a.needs ?? 0) - (b.needs ?? 0))[0]

export const methodHint = (method: string) => method === "dpo"
  ? "Direct preference optimization uses a preferred and a rejected answer for each prompt."
  : "Supervised fine-tuning uses one target answer per prompt."

export function TrainingMethod({ method, change, busy }: {
  method: string; change: (value: string) => void; busy: boolean
}) {
  return <SegmentedControl aria-label="Training method" value={method} disabled={busy} onValueChange={change}>
    <SegmentedControlItem value="sft">SFT</SegmentedControlItem>
    <SegmentedControlItem value="dpo">DPO</SegmentedControlItem>
  </SegmentedControl>
}
