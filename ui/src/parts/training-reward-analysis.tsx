import { CopyButton } from "@/components/ui/copy-button"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { count } from "@/lib/words"
import { EditExperiment } from "./code-launch"
import { LinesChart, short } from "./lines"

export type Signal = {
  weightB: number; active: number; ties: number; lost: number[]; gained: number[]; switched: number[]
  longer: number; shorter: number; equal: number; stepCount: number
  history: { step: number; groups: number; active: number }[]
}
export type SignalDetail = { weightB: number; scores: number[]; centered: number[]; standardized: number[] | null }

export function AnswerSignal({ choice, index, mix }: { choice: SignalDetail; index: number; mix: boolean }) {
  return <span className="mt-1 block text-xs text-muted-foreground tabular-nums">
    {mix && "Mix " + short(choice.scores[index]) + " · "}Centered {short(choice.centered[index])}
    {" · Group z " + (choice.standardized ? short(choice.standardized[index]) : "—")}
  </span>
}

function trend(s: Signal) {
  return s.history.map(p => [p.step, 100 * p.active / p.groups] as [number, number])
}

export function RewardStudy({ signals, selected, select, total, simulated, coverage }: {
  signals: Signal[]; selected: Signal; select: (index: number) => void; total: number; simulated: boolean; coverage: string
}) {
  const { weightB, active, switched, gained, lost, longer, shorter, equal } = selected
  const pair = signals.length > 1
  const title = pair ? "Reward sensitivity" : "Group reward signal"
  const weights = "A " + (100 - weightB) + "% · B " + weightB + "%"
  const trendName = "Groups with reward spread (%)"
  const byLength = active ? "The top answers were longer in " + longer + " groups, shorter in " + shorter + " and the same length in " + equal + "." : ""
  const next = switched.length
    ? "Review changed winners against a separate correctness rubric before testing these weights."
    : lost.length
    ? "Inspect groups that lost spread. The rewards may cancel even when each one distinguishes answers."
    : gained.length
    ? "Review groups that gained spread. Check whether the extra distinction improves correctness or only changes style."
    : active < total
    ? "Check flat groups for repeated generations, a permissive rubric or inconsistent scoring."
    : "Check whether higher scores agree with an independent task rubric."
  const instruction = [
    simulated ? "Simulated reward replay" : "Offline reward replay",
    coverage.trim(),
    pair ? "Compare reward A alone with a raw linear mix, " + weights + ". Verify the field mapping and directions in the supplied scorer first." : "",
    active + " of " + total + " repeated groups had different scores.",
    pair ? switched.length + " groups switched winners. " + lost.length + " lost spread and " + gained.length + " gained spread." : "",
    byLength, next,
    "Add a deterministic offline check to the attached scorer with synthetic examples, including ties and equal-quality answers of different lengths.",
    "Do not change live weights or start training. Replay on fixed training samples, then compare task quality on fresh practice cases.",
  ].filter(Boolean).join("\n")
  const stats = [
    ["With spread", active + " / " + total], ["Tied at the top", selected.ties],
    ...(pair ? [["Changed winner", switched.length], ["Lost spread", lost.length], ["Gained spread", gained.length]]
      : [["Top answer longer", longer], ["Top answer shorter", shorter]]),
  ] as const
  return <section aria-label={title} className="grid min-w-0 gap-3 border-y py-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-medium">{title}</h3>
      {pair && <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">Weight of B</span>
        <SegmentedControl aria-label="Weight of reward B" value={String(weightB)}
          onValueChange={value => select(signals.findIndex(s => s.weightB === Number(value)))}>
          {signals.map(s => <SegmentedControlItem value={String(s.weightB)} key={s.weightB} className="px-2 text-xs">{s.weightB}%</SegmentedControlItem>)}
        </SegmentedControl>
      </div>}
    </div>
    {pair && <p className="text-xs leading-5 text-muted-foreground">
      {weights} · Replay on the same answers with both scores, compared with A alone. Larger raw values earn more reward. Different scales affect the result.
    </p>}
    <dl aria-live="polite" className={"grid grid-cols-2 gap-3 text-xs " + (pair ? "sm:grid-cols-5" : "sm:grid-cols-4")}>
      {stats.map(([label, n]) => <div key={label}>
        <dt className="text-muted-foreground">{label}</dt>
        <dd className="mt-1 text-sm font-medium tabular-nums">{n}</dd>
      </div>)}
    </dl>
    {selected.stepCount > 1 && <details>
      <summary className="w-fit cursor-pointer focus-ring">Spread by training step · {count(selected.stepCount, "step")}</summary>
      <div className="mt-2 grid min-w-0 gap-2">
        <LinesChart exactSteps name={trendName} runs={[
          { name: pair ? "A alone" : "Reward", colour: "var(--chart-4)", points: trend(signals[0]) },
          ...(weightB ? [{ name: weights, colour: "var(--run-2)", points: trend(selected) }] : []),
        ]} />
        <p className="text-xs text-muted-foreground">Each step uses only its repeated prompt groups. Prompt mix and group sizes can change.
          {selected.stepCount > selected.history.length && " Showing " + selected.history.length + " sampled steps. Totals use all steps."}</p>
      </div>
    </details>}
    <p className="leading-5">{byLength} {next}</p>
    <div className="flex flex-wrap items-center gap-2">
      <EditExperiment label="Draft scorer check" experiment={{ workspace: "training", name: title, rollouts: true, instruction }} />
      <CopyButton label="Copy scorer check" value={instruction} />
      <details className="min-w-0 basis-full text-xs leading-5 text-muted-foreground">
        <summary className="w-fit cursor-pointer focus-ring">How this replay works</summary>
        <p>Only groups with at least two retained answers count. Spread means at least two different scores. A tie at the top includes flat groups.
          {pair && " A winner changes only if none of the top answers under A remain on top after mixing. Lost or gained spread compares the mix with A alone."}</p>
        <p>Length compares average character counts of the highest and lowest scoring answers per non-flat group. Structured exports can include formatting. Length differences alone cannot establish bias.</p>
        <p>Centered = score minus group mean. Group z divides by sample standard deviation and is unavailable for flat groups or single answers. These diagnostics cannot reconstruct training gradients or predict model quality.</p>
      </details>
    </div>
  </section>
}
