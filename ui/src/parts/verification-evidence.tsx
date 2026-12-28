import { count } from "@/lib/words"
import type { Pair } from "@/parts/agent-scorecard"
import type { TraceSummary } from "@/parts/trace"

export const issues = {
  check_changed: ["Check changed", "Run both versions with the same check ID, logic and expected result."],
  check_unknown: ["Check identity missing", "Supply the same check ID and fingerprint with both verdicts."],
  state_conflict: ["Conflicting verdicts", "The same recorded state received different verdicts. Check the rule and read back each result again."],
  state_missing: ["State evidence missing", "Read back the result of each run and supply its source and fingerprint."],
  state_reused: ["Run ID reused", "Repeat the task with a fresh target and record a distinct run ID on each side."],
  run_unconfirmed: ["Run ID missing", "Include a distinct run ID with each state observation."],
  replay: ["Replay evidence", "Compare fresh live runs. Replaying a recorded session can produce a different result."],
  simulation: ["Simulated evidence", "Run both versions live to verify this change."],
  source_changed: ["Evidence source changed", "Record both versions in the same environment using live checks."],
  attempt_mismatch: ["Attempts not comparable", "Review missing or inconsistent attempts. Repeat the full run with the same check."],
}

export type PairEvidence = {
  checkComparison?: "same" | "changed" | "unknown" | "none"
  stateComparison?: "same" | "different" | "unknown" | "none"
  evidenceReason?: keyof typeof issues | null
  gradeChange?: "fixed" | "regressed" | "same" | "unknown"
}

export type EvidenceCounts = { checkChanges?: number; evidenceGaps?: number; replayCases?: number }

export function ComparisonCounts({ result }: { result: EvidenceCounts }) {
  if (!result.evidenceGaps) return null
  return <p className="text-xs text-muted-foreground tabular-nums [overflow-wrap:anywhere]">
    <span className="font-medium text-warning">{count(result.evidenceGaps, "case")} without comparable evidence</span>
    {!!result.checkChanges && <> · {count(result.checkChanges, "changed check")}</>}
    {!!result.replayCases && <> · {count(result.replayCases, "replay case")}</>}
  </p>
}

const checks = { same: "Same check", changed: "Check changed", unknown: "Check unverified", none: "" }
const states = { same: "Same state", different: "Different state", unknown: "State unverified", none: "" }
const sources = { live: "Live", replay: "Replay", simulation: "Simulation" }

export function CheckOrigin({ trace }: { trace: TraceSummary }) {
  const kind = trace.checkKind
  if (!kind) return trace.verdict ? <span className="text-xs text-muted-foreground">Check identity missing</span> : null
  return <span className="text-xs text-muted-foreground">
    {kind === "state" ? "State check" : kind === "reply" ? "Reply check" : "Check identity supplied"}
    {trace.stateSource && " · " + sources[trace.stateSource] + " state"}
  </span>
}

export function ComparisonEvidence({ pair, expanded = false }: { pair: Pair; expanded?: boolean }) {
  const issue = pair.evidenceReason && issues[pair.evidenceReason]
  const check = checks[pair.checkComparison ?? "none"]
  const state = states[pair.stateComparison ?? "none"]
  if (!issue && !check && !state) return null
  const origin = (trace: Pair["before"]) => trace?.stateSource ? sources[trace.stateSource] : "Unknown"
  const facts = [check !== issue?.[0] && check, state, (pair.before?.stateSource || pair.after?.stateSource) &&
    `${origin(pair.before)} → ${origin(pair.after)}`].filter(Boolean).join(" · ")
  if (!issue || expanded) return <div className="mt-1 grid gap-1 text-xs text-muted-foreground">
    {facts && <p>{facts}</p>}
    {issue && <p><span className="text-warning">{issue[0]}.</span> {issue[1]}</p>}
  </div>
  return <details className="mt-1 text-xs text-muted-foreground">
    <summary className="w-fit cursor-pointer rounded-sm text-warning focus-ring hover:text-foreground">{issue[0]}</summary>
    {facts && <p className="mt-1">{facts}</p>}
    <p className="mt-1">{issue[1]}</p>
  </details>
}

export function CheckGuide() {
  return <div className="mt-3 grid gap-1.5 [overflow-wrap:anywhere]">
    <p className="font-medium text-foreground">Compare external checks</p>
    <p>A verdict alone cannot confirm a fix. On both versions, include the same check ID and a fingerprint of the rule, settings and expected result. The display name can change.</p>
    <code className="block rounded-md bg-muted p-2 text-xs whitespace-pre-wrap">{JSON.stringify({
      verdict: "pass", check: { id: "save@1", fingerprint: "read-back-v1", kind: "state" },
      state: { source: "live", fingerprint: "result-101", runId: "run-101" },
    })}</code>
    <p>Merge these fields into each result. For state checks, read back the actual result and supply an opaque fingerprint, never the raw record. Use a fresh run ID for each execution and mark the source as live, replay or simulation.</p>
  </div>
}
