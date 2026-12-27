import { Activity, ChartNoAxesColumn, CircleCheck, Fingerprint, RotateCcw, SlidersHorizontal } from "lucide-react"
import { taskOutcome, type TraceSummary } from "@/parts/trace"
import { at } from "@/route"

export const stages = [
  { id: "observe", title: "Observe", icon: Activity, topic: "agent observability", goal: "Which signals reveal failures in an agent’s tool calls?" },
  { id: "evaluate", title: "Evaluate", icon: ChartNoAxesColumn, topic: "agent evaluation", goal: "How should I compare task success, efficiency and repeatability?" },
  { id: "diagnose", title: "Diagnose", icon: Fingerprint, topic: "agent failure analysis", goal: "How can I isolate the cause of a failure from an execution trace?" },
  { id: "improve", title: "Improve", icon: SlidersHorizontal, topic: "agent optimization", goal: "What is one controlled change I can make without training a model?" },
  { id: "verify", title: "Verify", icon: CircleCheck, topic: "agent regression testing", goal: "How do I verify a gain on held-out tasks and detect regressions?" },
  { id: "repeat", title: "Repeat", icon: RotateCcw, topic: "continual evaluation", goal: "Which failure should I target next and how do I keep past fixes?" },
]
export const stageFor = (id: string | undefined) => stages.find(s => s.id === id || s.id === "verify" && id === "workflow" || s.id === "improve" && (id === "test" || id === "experiment" || id === "results")) ?? primaryStages[0]
export const cycleLink = (stage: string, trace?: string) => trace ? at("cycle", stage, trace) : at("cycle", stage)
export const primaryStages = stages.filter(s => s.id !== "observe" && s.id !== "repeat")
export const supportingStages = stages.filter(s => !primaryStages.includes(s))

// Explicit links still open the original evidence, including reviewed failures.
export function nextCase(traces: TraceSummary[]) {
  const open = traces.filter(t => !t.reviewedWith)
  return open.find(t => t.changeKind) ?? open.find(t => taskOutcome(t) === "fail") ??
    open.find(t => taskOutcome(t) === "unknown") ?? open[0]
}
