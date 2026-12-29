import { useState } from "react"
import { ArrowRight, ExternalLink } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { wordSuggestions } from "@/lib/completion"
import { SectionHeader } from "@/components/ui/page-header"
import { count } from "@/lib/words"
import { original, type SearchLog, type StudySource } from "@/parts/research-report"

// A work may appear in several searches, including the same query in different
// scopes. Only new results have exact search links. Saved reports lack them.
export type Candidate = StudySource & { matches: string[]; searchIndexes?: number[] }
type Suggestions = (scope: SearchLog["scope"]) => string[]
type Retry = (scope: SearchLog["scope"], terms: string[]) => void
const hint = "text-xs leading-5 text-muted-foreground"
const metadata = (s: StudySource) => [s.kind === "paper" ? "arXiv " + s.id : s.source, s.published].join(" · ")
const label = (entry: SearchLog) => (entry.scope === "library" ? "Library" : "Public") + " · " + (entry.query || "Recent saves")

function SearchHistory({ trail, limit, totals, busy, retry, suggestions }: {
  suggestions: Suggestions
  trail: SearchLog[]; limit: number; totals: Map<number, number>; busy: boolean; retry: Retry
}) {
  const [edit, setEdit] = useState<{ index: number; query: string }>()
  const failed = trail.filter(entry => entry.count === null).length
  const empty = trail.filter(entry => entry.count === 0).length
  const gaps = [...totals.values()].filter(n => !n).length
  return <details className="min-w-0">
    <summary className="w-fit cursor-pointer text-muted-foreground">
      <span>Search history · {trail.length} of {limit}</span>
      {!!failed && <span> · {failed} failed</span>}
      {!!empty && <span> · {empty} with no results</span>}
      {!!gaps && <span> · {gaps} with no selection</span>}
    </summary>
    <ul className="mt-2 divide-y divide-border">
      {trail.map((entry, i) => <li key={i} className="flex min-w-0 flex-wrap items-center gap-2 py-1.5">
        <div className="min-w-0 flex-1">
          <div>{label(entry)}</div>
          <p className={hint}>{entry.count === null ? "Search failed" : count(entry.count, "result")}
            {totals.has(i) && " · " + totals.get(i) + " selected"}
          </p>
        </div>
        {trail.length < limit && (edit?.index === i
          ? <form className="grid w-full gap-2 pb-1" onSubmit={event => {
              event.preventDefault()
              const query = edit.query.trim()
              if (busy || (!query && entry.scope === "public")) return
              setEdit(undefined)
              retry(entry.scope, [query])
            }}>
              <Input autoFocus type="search" size="sm" aria-label="Revised search terms" maxLength={180}
                suggestions={() => suggestions(entry.scope)}
                value={edit.query} disabled={busy} autoComplete="off" onChange={event => setEdit({ index: i, query: event.target.value })} />
              <div className="flex flex-wrap items-center justify-end gap-2">
                <p className={hint + " min-w-40 flex-1"}>{entry.scope === "library"
                  ? "Search only your local library. Leave blank for recent saves."
                  : "Send only these terms to arXiv or Hugging Face Papers."}</p>
                <Button size="xs" variant="ghost" type="button" onClick={() => setEdit(undefined)}>Cancel</Button>
                <Button size="xs" type="submit" disabled={busy || (entry.scope === "public" && !edit.query.trim())}>Search again</Button>
              </div>
            </form>
          : <Button size="xs" variant="ghost" aria-label={"Edit and retry search " + (i + 1)} disabled={busy}
              onClick={() => setEdit({ index: i, query: entry.query })}>Edit and retry</Button>)}
      </li>)}
    </ul>
  </details>
}

export function StudySources({ sources, selected, select, trail, limit, busy, retry, read, review, question, suggestions }: {
  suggestions: Suggestions
  sources: Candidate[]; selected: string[]; select: (items: string[]) => void
  trail: SearchLog[]; limit: number; busy: boolean; retry: Retry; read: (row: StudySource) => void
  review?: () => void; question: string
}) {
  const [filter, setFilter] = useState("")
  const [from, setFrom] = useState("")
  const [only, setOnly] = useState(false)
  const terms = filter.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const totals = new Map<number, number>()
  for (const row of sources) {
    for (const i of row.searchIndexes ?? []) {
      totals.set(i, (totals.get(i) ?? 0) + Number(selected.includes(row.ref)))
    }
  }
  const rows = sources.filter(row => {
    if (only && !selected.includes(row.ref)) return false
    if (from && !row.searchIndexes?.includes(Number(from))) return false
    if (!terms.length) return true
    const text = [row.title, row.text, row.source, row.id, row.published, ...(row.authors ?? [])].join(" ").toLowerCase()
    return terms.every(term => text.includes(term))
  })
  const hidden = selected.length - rows.filter(row => selected.includes(row.ref)).length
  const filtered = !!(terms.length || from || only)
  return <>
    {!!trail.length && <SearchHistory suggestions={suggestions} trail={trail} limit={limit} totals={totals} busy={busy} retry={retry} />}
    {!!sources.length && <section className="min-w-0 border-t border-border pt-2">
      <div className="sticky top-(--bar-height) z-10 grid gap-2 bg-background py-2">
        <SectionHeader title={(filtered ? rows.length + " of " : "") + count(sources.length, "source")}
          description={<span role="status" className={hint}>
            {selected.length} selected{hidden > 0 && " · " + hidden + " hidden by filters"} · Choose 2–8 to compare. Each paper counts once.
          </span>}
          actions={review && <Button size="sm" disabled={busy || selected.length < 2 || !question} onClick={review}>Review sources<ArrowRight /></Button>} />
        {sources.length > 1 && <div className="flex flex-wrap items-center gap-2">
          <Input type="search" size="sm" className="min-w-36 flex-1" aria-label="Filter sources" autoComplete="off"
            suggestions={() => rows.flatMap(row => [row.title, row.id, row.source, row.published, ...row.authors ?? [], ...wordSuggestions(row.text, filter)])}
            placeholder="Filter by title, author or text" value={filter} onChange={event => setFilter(event.target.value)} />
          {!!totals.size && <select aria-label="Filter by search" value={from} onChange={event => setFrom(event.target.value)}
            className="h-control-md min-w-0 max-w-full truncate rounded-md border border-input bg-background px-2 sm:max-w-52">
            <option value="">All searches</option>
            {trail.map((entry, i) => totals.has(i) && <option key={i} value={i}>{i + 1}. {label(entry)}</option>)}
          </select>}
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={only} onChange={event => setOnly(event.target.checked)} />Selected only</label>
          {filtered && <Button size="xs" variant="link" onClick={() => { setFilter(""); setFrom(""); setOnly(false) }}>Clear filters</Button>}
        </div>}
      </div>
      {!question && review && <p className={hint}>Enter a study question above to review the sources.</p>}
      {!rows.length && <p className={hint}>No sources match these filters.</p>}
      <ul className="divide-y divide-border">
        {rows.map(row => <li key={row.ref} className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-3 py-3">
          <input type="checkbox" aria-label={"Select " + row.title} className="mt-1 scroll-mt-48" checked={selected.includes(row.ref)}
            disabled={busy || selected.length >= 8 && !selected.includes(row.ref)} onChange={e => select(e.target.checked ? [...selected, row.ref] : selected.filter(r => r !== row.ref))} />
          <details>
            <summary className="cursor-pointer scroll-mt-48 font-medium">{row.title}<span className={"block font-normal " + hint}>{metadata(row)} · {row.matches.join(" / ")}</span></summary>
            <p className="reading-copy mt-2">{row.text}</p>
            {row.kind === "paper" && <Button className="mt-2" size="xs" variant="outline" disabled={busy} onClick={() => read(row)}>Read paper</Button>}
          </details>
          {original(row) && <Button size="icon-sm" variant="ghost" asChild><a aria-label={"Open original of " + row.title} href={original(row)} target="_blank" rel="noreferrer"><ExternalLink /></a></Button>}
        </li>)}
      </ul>
    </section>}
  </>
}
