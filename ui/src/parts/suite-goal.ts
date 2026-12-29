import type { changeMetrics } from "@/parts/trace"

export type SuiteGoal = {
  metric: keyof typeof changeMetrics
  threshold: number
  value: number | null
  status: "met" | "missed" | "incomplete"
  reason: "met" | "threshold" | "regression" | "unresolved" | "coverage" | "measurements" | "zero" | "edited" | "stale"
}

export const reductionMeasures = {
  latency: "P95 duration",
  tokens: "tokens per pass",
  cost: "cost per pass",
}

export function suiteGoalLabel(metric: keyof typeof changeMetrics, threshold: number): string {
  if (metric === "reliability") return "Requires repeated trials"
  const goal = metric === "correctness" ? `Pass rate ≥ ${threshold}%`
    : threshold === 0 ? `No increase in ${reductionMeasures[metric]}`
    : `Reduce ${reductionMeasures[metric]} by at least ${threshold}%`
  return goal + " · No regressions"
}
