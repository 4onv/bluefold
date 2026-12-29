import { number } from "@/lib/words"
import type { SuiteResult } from "@/parts/agent-scorecard"
import type { ReadingSource } from "@/parts/reading-source"
import { elapsed, type changeKinds, type changeMetrics, type Trace } from "@/parts/trace"

export type IterationMetric = keyof typeof changeMetrics
export type IterationDecision = "keep" | "revise" | "revert"
export type IterationSide = {
  id: string; revision: number; name: string; version: string; example: boolean; promptTrial?: boolean; trialEdited?: boolean
  outcome: "pass" | "fail"; value: number | null
}
export type Iteration = {
  harness?: Trace["changeHarness"]
  id: string; createdAt: string; source: IterationSide; candidate: IterationSide
  kind: keyof typeof changeKinds; proposal: string; target: string; metric: IterationMetric
  reportId?: string
  reading?: Omit<ReadingSource, "protected">
  paper: { id: string; title: string } | null; decision: IterationDecision; note: string
  suite?: SuiteResult & { regressions: { id: string; revision: number }[] }
}

export const decisionLabels = { keep: "Keep", revise: "Revise", revert: "Revert" }

export function formatIterationValue(metric: IterationMetric, value: number | null) {
  if (metric === "reliability") return "Needs repeated trials"
  if (value === null) return "Not recorded"
  if (metric === "correctness") return value === 1 ? "Pass" : "Fail"
  if (metric === "latency") return elapsed(value)
  if (metric === "cost") return "$" + number(value)
  return number(value)
}
