import { count } from "@/lib/words"
import { Badge } from "@/components/ui/badge"

type Status = "ok" | "error" | "unknown"
type Outcome = "pass" | "fail" | "unknown"

export type Event = {
  kind: "agent" | "tool" | "model" | "message" | "retrieval" | "other"
  status: Status; label: string; parent: number | null; startMs: number | null; durationMs: number | null
}
type Runtime = {
  source: "codex" | "claude" | "otlp" | "bluefold"; status: Status
  durationMs: number | null; inputTokens: number | null; outputTokens: number | null
}
export type Snapshot = Runtime & { events: Event[]; notes: string[] }
export type TraceSummary = Runtime & {
  id: string; version: string; name: string; createdAt: string; revision: number; example: boolean
  use: "none" | "train" | "regression"; outcome: Outcome; toolErrors: number; toolCalls: number; steps: number
}
export type Trace = Snapshot & TraceSummary & {
  prompt: string; expected: string; actual: string
  review: null | { agent: string; finding: string; hypothesis: string; nextCheck: string; evidence: number[]; at: string }
}
export const sourceName = { codex: "Codex", claude: "Claude Code", otlp: "OpenTelemetry", bluefold: "Bluefold" }
export const elapsed = (ms: number | null) => ms == null ? "—" : ms < 1000 ? `${+ms.toFixed(2)} ms` : `${+(ms / 1000).toFixed(2)} s`
export const tokens = (trace: Runtime) => trace.inputTokens == null || trace.outputTokens == null ? null : trace.inputTokens + trace.outputTokens

export function StatusBadge({ value, task = false }: { value: Status | Outcome; task?: boolean }) {
  const text = { ok: "OK", error: "Error", pass: "Passed", fail: "Failed", unknown: task ? "Unscored" : "Unknown" }
  return <Badge variant={value === "error" || value === "fail" ? "danger" : value === "unknown" ? "secondary" : "success"}>{text[value]}</Badge>
}

export function Overview({ trace }: { trace: Snapshot }) {
  const tools = trace.events.filter(e => e.kind === "tool")
  const failures = tools.filter(e => e.status === "error")
  return <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xm text-muted-foreground">
    <span className="flex items-center gap-2">Runtime <StatusBadge value={trace.status} /></span>
    <span>{count(tools.length, "tool call")} · <span className={failures.length ? "text-destructive" : ""}>{count(failures.length, "error")}</span></span>
    {trace.durationMs !== null && <span>{elapsed(trace.durationMs)}</span>}
    <span>{trace.inputTokens?.toLocaleString("en") ?? "—"} in / {trace.outputTokens?.toLocaleString("en") ?? "—"} out</span>
  </div>
}
