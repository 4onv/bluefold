import { Download, ExternalLink } from "lucide-react"
import { Button } from "@/components/ui/button"
import { SectionHeader } from "@/components/ui/page-header"
import { count } from "@/lib/words"
import { changeKinds, changeMetrics } from "@/parts/trace"

export type StudySource = {
  id: string; ref: string; title: string; published: string; text: string; source: string; kind: "paper" | "post"; url: string; authors?: string[]
}
export type SearchLog = { query: string; scope: "public" | "library"; count: number | null }
export type ResearchReport = {
  id: string; topic: string; agent: string; model: string | null; createdAt: string
  sources: StudySource[]; trail: SearchLog[]
  findings: { claim: string; evidence: { id: string; quote: string }[] }[]
  limitations: string[]; followUp: string
  experiment: { kind: keyof typeof changeKinds; metric: keyof typeof changeMetrics; note: string; target: string; sourceId: string }
}

const basis = "A matching excerpt shows where the words came from. Check the original before relying on the interpretation."
const metadata = (source: StudySource) =>
  [source.kind === "paper" ? "Abstract" : "Blog summary", source.source, source.published].filter(Boolean).join(" · ")
const historyEntry = (row: SearchLog) =>
  [row.scope === "library" ? "Library" : "Public", row.query, row.count === null ? "Search failed" : count(row.count, "result")].join(" · ")

// Use only the stored source URL. The agent's prose and excerpts stay plain text.
export function original(source: StudySource) {
  try {
    const url = new URL(source.url)
    if (url.protocol === "https:" && !url.username && !url.password) return url.href
  } catch { /* Keep the snapshot readable even if its external link is invalid. */ }
}

function Source({ source, number, quote, read }: { source: StudySource; number: number; quote?: string; read: (s: StudySource) => void }) {
  const href = original(source)
  const start = quote ? source.text.indexOf(quote) : -1
  return <details className="min-w-0 text-xm">
    <summary className="w-fit cursor-pointer rounded-sm py-0.5 text-muted-foreground focus-ring hover:text-foreground">
      Source {number} · {source.title}
    </summary>
    <div className="my-2 grid min-w-0 gap-2 border-l-2 border-border pl-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="text-muted-foreground">{metadata(source)}</span>
        {source.kind === "paper" && <button type="button" className="rounded-sm underline underline-offset-2 focus-ring" onClick={() => read(source)}>Read paper</button>}
        {href && <a href={href} target="_blank" rel="noreferrer" aria-label={`Open original source ${number}`}
          className="inline-flex items-center gap-1 rounded-sm underline underline-offset-2 focus-ring">
          Open original <ExternalLink className="size-3" aria-hidden="true" />
        </a>}
      </div>
      {quote && start < 0 && <p className="text-destructive">No exact match for this excerpt in the saved text.</p>}
      <blockquote className="whitespace-pre-wrap leading-6">{quote && start >= 0 ? <>
        {source.text.slice(0, start)}<mark className="bg-amber-200/70 text-foreground dark:bg-amber-700/50">{quote}</mark>
        {source.text.slice(start + quote.length)}
      </> : source.text}</blockquote>
    </div>
  </details>
}

// Keep each untrusted field on one line and escape Markdown links, HTML and formatting.
function plain(value: string) {
  return value.replace(/\s+/g, " ").trim().replace(/[\\`*_[\]!#|~$@]|:(?=\/\/)/g, "\\$&")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replace(/\b(www)\./gi, "$1\\.").replace(/^[-+=]/, "\\$&").replace(/^(\d+)([.)]) /, "$1\\$2 ")
}

function download(report: ResearchReport) {
  const { sources, experiment } = report
  const reference = (id: string) => {
    const index = sources.findIndex(source => source.id === id)
    return index < 0 ? "Source unavailable" : "Source " + (index + 1)
  }
  const lines = [
    "# " + plain(report.topic), "",
    plain([report.agent, report.model, report.createdAt].filter(Boolean).join(" · ")),
    "", "## Findings", "", basis, "",
  ]
  for (const finding of report.findings) {
    lines.push(plain(finding.claim), "")
    for (const { id, quote } of finding.evidence) lines.push(`> ${reference(id)} · “${plain(quote)}”`, "")
  }
  if (report.limitations.length) lines.push("## Limitations", "", ...report.limitations.map(item => "- " + plain(item)), "")
  lines.push("## Proposed experiment", "", changeKinds[experiment.kind] + " · " + reference(experiment.sourceId),
    "", plain(experiment.note), "", changeMetrics[experiment.metric] + " · " + plain(experiment.target), "")
  if (report.followUp) lines.push("## Follow-up search", "", plain(report.followUp), "")
  lines.push("## Sources", "")
  sources.forEach((source, i) => {
    const url = original(source)
    lines.push(`- Source ${i + 1} · ${plain(source.title)} · ${plain(metadata(source))}${url ? " · <" + url + ">" : ""}`)
  })
  if (report.trail.length) lines.push("", "## Search history", "", ...report.trail.map(row => "- " + plain(historyEntry(row))))
  const url = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/markdown;charset=utf-8" }))
  const link = document.createElement("a")
  link.href = url
  link.download = "bluefold-research.md"
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

export function ReportView({ report, read, onFollowUp, onPlan }: {
  report: ResearchReport; read: (s: StudySource) => void; onFollowUp: (query: string) => void; onPlan?: () => void
}) {
  const { sources, findings, limitations, experiment, followUp, trail } = report
  const cited = new Set(findings.flatMap(f => f.evidence.map(e => e.id)))
  const basisIndex = sources.findIndex(source => source.id === experiment.sourceId)
  const basisUrl = basisIndex >= 0 && original(sources[basisIndex])
  const remaining = sources.filter(source => !cited.has(source.id))
  function citation(id: string, quote?: string) {
    const index = sources.findIndex(source => source.id === id)
    return index < 0 ? <span className="text-xs text-destructive">Source unavailable</span>
      : <Source source={sources[index]} number={index + 1} quote={quote} read={read} />
  }
  return <article key={report.id} aria-label="Research report" className="grid min-w-0 grid-cols-1 gap-5 text-xm leading-5 [overflow-wrap:anywhere]">
    <section className="grid gap-3">
      <SectionHeader title="Findings" description={
        [report.agent, report.model, new Date(report.createdAt).toLocaleDateString("en", { dateStyle: "medium" }),
          `${sources.length - remaining.length} of ${count(sources.length, "source")} cited`].filter(Boolean).join(" · ")
      } actions={<Button type="button" size="sm" variant="outline" onClick={() => download(report)}><Download />Save Markdown</Button>} />
      {findings.map(({ claim, evidence }, i) => <div key={i} className="grid min-w-0 gap-0.5">
        <p className="mb-1 whitespace-pre-wrap text-sm leading-6">{claim}</p>
        {evidence.map(({ id, quote }, j) => <div key={j}>{citation(id, quote)}</div>)}
      </div>)}
      <p className="text-xs text-muted-foreground">{basis}</p>
    </section>
    {!!limitations.length && <section className="grid gap-1.5">
      <SectionHeader title="Limitations" />
      <ul className="grid list-disc gap-1 pl-4 marker:text-muted-foreground">{limitations.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </section>}
    <section className="grid gap-2 border-t border-border pt-4">
      <SectionHeader title="Proposed experiment" description={<>{changeKinds[experiment.kind]}
        {basisUrl && <> · <a className="inline-flex items-center gap-1 rounded-sm underline underline-offset-2 focus-ring"
          href={basisUrl} target="_blank" rel="noreferrer" title={sources[basisIndex].title}>Based on source {basisIndex + 1}
          <ExternalLink className="size-3" aria-hidden="true" /></a></>}
      </>}
        actions={onPlan && <Button type="button" size="sm" onClick={onPlan}>Review change</Button>} />
      {experiment.kind === "prompt" && <p className="text-xs text-muted-foreground">Review this instruction before testing it as the candidate prompt.</p>}
      <p className="whitespace-pre-wrap">{experiment.note}</p>
      <p><span className="font-medium">{changeMetrics[experiment.metric]}</span> · {experiment.target}</p>
      {!onPlan && <p className="text-xs text-muted-foreground">To review this change for a case, select the case in Evaluate and open Research from there.</p>}
    </section>
    {followUp && <section className="flex flex-wrap items-center justify-between gap-2">
      <div className="min-w-0 flex-1 basis-52"><h3 className="text-xs text-muted-foreground">Suggested search</h3><p>{followUp}</p></div>
      <Button type="button" size="sm" variant="outline" onClick={() => onFollowUp(followUp)}>Review follow-up</Button>
    </section>}
    {(!!trail.length || !!remaining.length) && <details className="border-t border-border pt-3">
      <summary className="w-fit cursor-pointer rounded-sm py-1 text-muted-foreground focus-ring">Search history</summary>
      <ol className="my-2 grid gap-1">{trail.map((row, i) => <li key={i}>{historyEntry(row)}</li>)}</ol>
      {!!remaining.length && <h3 className="mt-3 mb-1 font-medium">Uncited sources</h3>}
      {remaining.map(source => <div key={source.id}>{citation(source.id)}</div>)}
    </details>}
  </article>
}
