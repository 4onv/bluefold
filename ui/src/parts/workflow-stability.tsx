import { useCall } from "@/api"
import { SectionHeader } from "@/components/ui/page-header"
import { ProblemNote } from "@/parts/state"
import { elapsed, StatusBadge, type TraceSummary } from "@/parts/trace"

type Stability = {
  attempts: number; eligible: number; cases: number; unstable: number; versions: string[]
  passAt1: number | null; passAtK: number | null; passAllK: number | null
  metrics: { toolCalls: number; toolErrors: number; p95Ms: number | null; tokensPerPass: number | null; costPerPass: number | null }
  rows: { name: string; outcomes: TraceSummary["outcome"][]; unstable: boolean }[]
}

const percent = (rate: number | null) => rate === null ? "—" : +(rate * 100).toFixed(1) + "%"

export function WorkflowStability({ project, version, select, sample }: { project: string; version: string; sample: boolean; select: (version: string) => void }) {
  const { data: report, problem } = useCall<Stability>("workflow_stability", { project, version })
  if (!report) return <ProblemNote problem={problem} />
  const { metrics } = report
  return <section className="grid min-w-0 grid-cols-1 gap-3 border-y border-border py-4 text-xm" aria-label="Workflow stability">
    <SectionHeader title="Workflow stability" description={report.attempts + " attempts · " + report.eligible + " of " + report.cases + " cases fully scored"} />
    <dl className="grid grid-cols-2 gap-3 tabular-nums sm:grid-cols-4">
      {[["Average pass rate", percent(report.passAt1)], ["Passed at least once", percent(report.passAtK)],
        ["Passed every time", percent(report.passAllK)], ["Inconsistent cases", report.unstable]].map(([label, value]) =>
        <div key={label}><dt className="text-muted-foreground">{label}</dt><dd className="mt-1 text-base font-medium">{value}</dd></div>)}
    </dl>
    <p className="text-muted-foreground">{sample ? "Offline simulation. Round two adds a second timeout. Look for inconsistent cases, then choose Review report to check all three rounds." :
      "Rates include only fully scored cases. These observations may be correlated. Switch attempts to compare one run with the baseline."}</p>
    <div className="flex flex-wrap gap-x-5 gap-y-1 tabular-nums">
      <span>P95 · {elapsed(metrics.p95Ms)}</span>
      <span>Tokens / pass · {metrics.tokensPerPass === null ? "—" : +metrics.tokensPerPass.toFixed(1)}</span>
      <span>USD / pass · {metrics.costPerPass === null ? "—" : +metrics.costPerPass.toPrecision(5)}</span>
      <span>Tool errors · {metrics.toolErrors} / {metrics.toolCalls}</span>
    </div>
    <details className="min-w-0" open={report.unstable > 0}>
      <summary className="w-fit cursor-pointer font-medium">Outcomes by attempt</summary>
      <div className="mt-2 min-w-0 overflow-auto">
        <table className="w-full table-fixed text-left text-xs" style={{ minWidth: 155 + 98 * report.attempts }}>
          <thead><tr><th className="py-1 font-medium">Case</th>{report.versions.map((v, i) => <th key={v}>
            <button className="rounded-sm py-1 font-normal underline underline-offset-2 focus-ring aria-pressed:font-semibold" aria-pressed={v === version}
              onClick={() => select(v)} title={v}>Attempt {i + 1}</button>
          </th>)}</tr></thead>
          <tbody>{report.rows.map(row => <tr key={row.name} className="border-t border-border">
            <td className="py-2 pr-2 [overflow-wrap:anywhere]">{row.name}{row.unstable && <span className="block text-warning">Inconsistent</span>}</td>
            {row.outcomes.map((o, i) => <td key={i}><StatusBadge value={o} task /></td>)}
          </tr>)}</tbody>
        </table>
      </div>
    </details>
  </section>
}
