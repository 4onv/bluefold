import { useState } from "react"
import { ChevronRight } from "lucide-react"
import { useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { SectionHeader } from "@/components/ui/page-header"
import { cn } from "@/lib/utils"
import { count } from "@/lib/words"
import { ProblemNote } from "@/parts/state"
import { InferenceMetrics, type Distributions } from "@/parts/inference-metrics"

export type Measurements = {
  distributions?: Distributions
  inputTokens?: number | null; outputTokens?: number | null
  inputTokensPerSecond?: number | null; totalTokensPerSecond?: number | null
  p50TtftMs?: number | null; p95TtftMs?: number | null; p95TpotMs?: number | null; ttftCount?: number; activeSeconds?: number; hourlyPrice?: number | null
  serverQueueCount?: number; serverTtftCount?: number; p95ServerQueueMs?: number | null; p95ServerTtftMs?: number | null
  goodputPerSecond?: number | null; inBudgetPasses?: number | null; latePasses?: number | null
  missedLatency?: number | null; missedTtft?: number | null; missedTpot?: number | null; p95MaxTextGapMs?: number | null; gapCount?: number
  count: number; passed: number; failed: number; capped: number; error: number; ungraded: number
  p50Ms: number | null; p95Ms: number | null; requestsPerSecond: number | null; outputTokensPerSecond: number | null
  totalTokens: number | null; tokensPerPass: number | null; totalCostUsd: number | null; costPerPass: number | null
}
type Pair = { case: number; paired: number; before: number; after: number; regressed: number; fixed: number; unstable: boolean; firstRegression: number | null }
export type Summary = {
  status: "attention" | "incomplete" | "review"; nextStep: string; notes: string[]; expected: number; paired: number
  fixed: number; regressed: number; unstable: number; before: Measurements; after: Measurements; cases: Pair[]
}
type Answer = {
  serverQueueMs?: number | null; serverTtftMs?: number | null
  textChunks?: number; lastTextMs?: number | null; maxTextGapMs?: number | null
  response: string; ttftMs?: number | null; error: string | null; status: string; elapsedMs: number
  inputTokens: number | null; outputTokens: number | null; costUsd: number | null
}
type Detail = { prompt: string | null; expected: string | null; before: Answer | null; after: Answer | null }
type Source = { project: string; id: string; repeats: number; level?: number; refined?: boolean }
const states = { review: "Ready to review", attention: "Needs attention", incomplete: "Incomplete comparison" }

export function number(n: number) {
  return n.toLocaleString("en", n > 0 && n < 1 ? { maximumSignificantDigits: 3 } : { maximumFractionDigits: 2 })
}
export function usd(n: number) {
  return "$" + n.toLocaleString("en", { maximumSignificantDigits: 5 })
}
export function latency(n: number) {
  return n >= 1000 ? number(n / 1000) + " s" : number(n) + " ms"
}

function MeasurementsTable({ summary, before, after }: { summary: Summary; before: string; after: string }) {
  const { before: a, after: b, expected, paired } = summary
  function row(label: string, key: Exclude<keyof Measurements, "distributions">, format: (n: number, side: Measurements) => string = number, absolute = false) {
    const left = a[key], right = b[key]
    let change = "—"
    if (paired === expected && left != null && right != null && (absolute || left > 0)) {
      const delta = absolute ? right - left : (right / left - 1) * 100
      change = (delta > 0 ? "+" : delta < 0 ? "−" : "") + number(Math.abs(delta)) + (absolute ? "" : "%")
    }
    return <tr className="hover:bg-muted/50">
      <th scope="row" className="py-1.5 text-left font-normal">{label}</th>
      <td>{left == null ? "—" : format(left, a)}</td>
      <td>{right == null ? "—" : format(right, b)}</td>
      <td className="text-muted-foreground">{change}</td>
    </tr>
  }
  function passed(n: number, side: Measurements) {
    const graded = side.passed + side.failed
    return graded ? number(n) + " / " + graded : "—"
  }
  return <section>
    <table aria-label="Benchmark measurements" className="w-full table-fixed text-right text-xs tabular-nums sm:text-xm">
      <thead className="text-muted-foreground"><tr className="border-b border-border align-top [&>th]:pb-2 [&>th]:font-medium">
        <th scope="col" className="w-[32%] text-left">Metric</th>
        <th scope="col">Baseline<span className="block truncate text-xs font-normal" title={before}>{before}</span></th>
        <th scope="col">Candidate<span className="block truncate text-xs font-normal" title={after}>{after}</span></th>
        <th scope="col" className="w-[19%]">Change</th>
      </tr></thead>
      <tbody className="border-b border-border">
        {row("Passed", "passed", passed, true)}
        {row("Failed", "failed", number, true)}
        {(a.error > 0 || b.error > 0) && row("Request errors", "error")}
        {(a.capped > 0 || b.capped > 0) && row("Token limit hit", "capped")}
        {(a.ungraded > 0 || b.ungraded > 0) && row("Ungraded", "ungraded")}
        {(a.count !== expected || b.count !== expected) && row("Recorded", "count")}
        {!!(a.ttftCount || b.ttftCount) && <>
          {row("P50 first token", "p50TtftMs", latency)}
          {row("P95 first token", "p95TtftMs", latency)}
          {(a.p95TpotMs != null || b.p95TpotMs != null) && row("P95 time per output token", "p95TpotMs", latency)}
        </>}
        {!!(a.serverQueueCount || b.serverQueueCount) && <>
          {row("Server queue readings", "serverQueueCount", n => n + " / " + expected, true)}
          {row("P95 server queue", "p95ServerQueueMs", latency)}
        </>}
        {!!(a.serverTtftCount || b.serverTtftCount) && <>
          {row("Server TTFT readings", "serverTtftCount", n => n + " / " + expected, true)}
          {row("P95 server TTFT", "p95ServerTtftMs", latency)}
        </>}
        {row("P50 latency", "p50Ms", latency)}
        {row("P95 latency", "p95Ms", latency)}
        {row("Requests / s", "requestsPerSecond")}
        {(a.goodputPerSecond != null || b.goodputPerSecond != null) && row("Goodput / s", "goodputPerSecond")}
        {!!(a.gapCount || b.gapCount) && <>
          {row("Streams with gaps", "gapCount", n => n + " / " + expected, true)}
          {row("P95 longest pause", "p95MaxTextGapMs", latency)}
        </>}
        {(a.inputTokensPerSecond != null || b.inputTokensPerSecond != null) && row("Input tokens / s", "inputTokensPerSecond")}
        {row("Output tokens / s", "outputTokensPerSecond")}
        {(a.totalTokensPerSecond != null || b.totalTokensPerSecond != null) && row("Total tokens / s", "totalTokensPerSecond")}
        {(a.inputTokens != null || b.inputTokens != null) && row("Input tokens", "inputTokens")}
        {(a.outputTokens != null || b.outputTokens != null) && row("Output tokens", "outputTokens")}
        {row("Total tokens", "totalTokens")}
        {row("Tokens per pass", "tokensPerPass")}
        {row("Estimated cost", "totalCostUsd", usd)}
        {row("Cost per pass", "costPerPass", usd)}
      </tbody>
    </table>
    {!!(a.serverQueueCount || b.serverQueueCount || a.serverTtftCount || b.serverTtftCount) &&
      <p className="mt-2 text-xs text-muted-foreground">Server timings come from the endpoint. Client first-token timing includes the network and waits for visible text. Server percentiles require a reading for every request.</p>}
    {!!(a.gapCount || b.gapCount) && <p className="mt-2 text-xs text-muted-foreground">A pause is the gap between visible chunks. P95 uses the longest pause per request and requires at least two chunks in every reply.</p>}
    {paired < expected && <p className="mt-2 text-xs text-muted-foreground">Pass counts use graded replies only. Changes require every planned pair to be graded.</p>}
    <p className="mt-2 text-xs leading-relaxed text-muted-foreground">Latency and throughput include network time. {a.hourlyPrice || b.hourlyPrice ? "Hourly estimates use active batch time and exclude idle time. Token estimates use reported usage." : "Costs use reported tokens and your prices."} Warmups are excluded. A dash means unavailable.</p>
    {summary.notes.length > 0 && <details className="mt-2 text-xs">
      <summary className="w-fit cursor-pointer rounded-sm focus-ring">Measurement notes ({summary.notes.length})</summary>
      <ul className="mt-2 grid list-disc gap-1 pl-5 text-muted-foreground">{summary.notes.map(note => <li key={note}>{note}</li>)}</ul>
    </details>}
  </section>
}

function Reply({ title, answer }: { title: string; answer: Answer | null }) {
  const text = answer?.response
  return <div className="min-w-0">
    <h4 className="font-medium">{title} · {answer?.status ?? "No request recorded"}</h4>
    {answer && <>
      <p className="mt-1 text-xs text-muted-foreground tabular-nums">
        {answer.ttftMs != null && "First token " + latency(answer.ttftMs) + " · "}
        {latency(answer.elapsedMs)} · {answer.inputTokens ?? "—"} in / {answer.outputTokens ?? "—"} out
        {answer.costUsd != null && " · " + usd(answer.costUsd)}
      </p>
      {(answer.serverQueueMs != null || answer.serverTtftMs != null) && <p className="mt-1 text-xs text-muted-foreground tabular-nums">
        {[answer.serverQueueMs != null && "Server queue " + latency(answer.serverQueueMs),
          answer.serverTtftMs != null && "Server TTFT " + latency(answer.serverTtftMs)].filter(Boolean).join(" · ")}
      </p>}
      {!!answer.textChunks && <p className="mt-1 text-xs text-muted-foreground tabular-nums">
        {count(answer.textChunks, "text chunk")}
        {answer.lastTextMs != null && " · Last text at " + latency(answer.lastTextMs)}
        {answer.maxTextGapMs != null && " · Longest pause " + latency(answer.maxTextGapMs)}
      </p>}
      {answer.error && <p className="mt-2 text-destructive">{answer.error}</p>}
      {(text || !answer.error) && <p className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap">{text || "Empty reply"}</p>}
    </>}
  </div>
}

function Inspect({ project, id, repeats, row, level, refined }: Source & { row: Pair }) {
  const [attempt, select] = useState(row.firstRegression ?? 0)
  const args = { case: row.case, attempt, level }
  const { data, problem } = useCall<Detail>(id === "example" ? "benchmark_example" : "benchmark_case",
    id === "example" ? { ...args, refine: refined } : { ...args, project, id })
  return <div className="grid min-w-0 grid-cols-1 gap-3 bg-muted/40 p-3">
    {repeats > 1 && <div className="flex flex-wrap gap-1">{Array.from({ length: repeats }, (_, i) =>
      <Button key={i} size="xs" variant={i === attempt ? "secondary" : "ghost"} aria-pressed={i === attempt} onClick={() => select(i)}>Attempt {i + 1}</Button>)}
    </div>}
    {problem ? <ProblemNote problem={problem} /> : !data ? <p role="status">Loading replies…</p> : <>
      {data.prompt == null ? <p className="text-muted-foreground">The original input and reference are unavailable.</p> : <>
        <div><h4 className="text-xs text-muted-foreground">Prompt</h4><p className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap">{data.prompt}</p></div>
        <div><h4 className="text-xs text-muted-foreground">Expected</h4><p className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap">{data.expected ?? "No reference"}</p></div>
      </>}
      <div className="grid grid-cols-1 gap-4 border-t border-border pt-3 sm:grid-cols-2">
        <Reply title="Baseline" answer={data.before} />
        <Reply title="Candidate" answer={data.after} />
      </div>
    </>}
  </div>
}

function priority(row: Pair, repeats: number) {
  return row.regressed ? 0 : row.paired < repeats ? 1 : row.unstable ? 2 : row.after < repeats ? 3 : row.fixed ? 4 : 5
}
const outcomes = ["Regression", "Incomplete", "Unstable", "Failed", "Fixed", "Passed"]

export function BenchmarkResults({ summary, names, before, after, ...source }: Source & {
  summary: Summary; names: string[]; before: string; after: string
}) {
  const [open, expand] = useState<number | null>(null)
  const [all, showAll] = useState(false)
  const rows = [...summary.cases].sort((a, b) => priority(a, source.repeats) - priority(b, source.repeats))
  return <>
    <section className="grid gap-2 border-t border-border pt-4">
      <SectionHeader title={states[summary.status]} description={summary.nextStep} actions={
        <InferenceMetrics expected={summary.expected} samples={[
          { name: "Baseline", measurements: summary.before.distributions ?? {} },
          { name: "Candidate", measurements: summary.after.distributions ?? {} },
        ]} />
      } />
      <p className="flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
        <span>{summary.paired} of {summary.expected} attempts paired</span>
        <span className={cn(summary.regressed > 0 && "font-medium text-destructive")}>{count(summary.regressed, "regression")}</span>
        <span>{summary.fixed} fixed</span>
        <span>{count(summary.unstable, "unstable case")}</span>
      </p>
    </section>
    <MeasurementsTable summary={summary} before={before} after={after} />
    <section className="min-w-0">
      <SectionHeader title="Cases" inlineDescription description="Paired passes, baseline → candidate. Select a case to inspect replies." />
      <div className="mt-2 divide-y divide-border border-y border-border">
        {(all ? rows : rows.slice(0, 8)).map(row => {
          const active = open === row.case
          const rank = priority(row, source.repeats)
          const name = names[row.case]
          return <div key={row.case}>
            <button type="button" aria-expanded={active} aria-label={"Case " + (row.case + 1) + " · " + name + " · " + outcomes[rank]}
              className="flex w-full min-w-0 items-center gap-2 rounded-sm py-2 text-left focus-ring hover:bg-muted"
              onClick={() => expand(active ? null : row.case)}>
              <ChevronRight aria-hidden="true" className={cn("size-3.5 shrink-0 text-muted-foreground", active && "rotate-90")} />
              <span className="min-w-0 flex-1 truncate" title={name}>{name}</span>
              <span className={cn("text-xs", rank === 0 && "text-destructive")}>{outcomes[rank]}</span>
              <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{row.paired ? row.before + "/" + row.paired + " → " + row.after + "/" + row.paired : "No pair"}</span>
            </button>
            {active && <Inspect {...source} row={row} />}
          </div>
        })}
      </div>
      {!all && rows.length > 8 && <Button size="sm" variant="ghost" className="mt-2" onClick={() => showAll(true)}>Show all {rows.length} cases</Button>}
    </section>
  </>
}
