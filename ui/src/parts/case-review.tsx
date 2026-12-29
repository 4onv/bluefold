import { useState } from "react"
import { ArrowLeft, ArrowRight, ArrowUpRight, ChevronLeft, ChevronRight, Search } from "lucide-react"
import { useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { count } from "@/lib/words"
import { cn } from "@/lib/utils"
import { ProblemNote } from "@/parts/state"
import { changeKinds, elapsed, sourceName, StatusBadge, taskOutcome, traceSearchFields, tokens, type Trace, type TraceSummary } from "@/parts/trace"
import { at, go } from "@/route"

type RecordRef = TraceSummary & { checked?: TraceSummary["outcome"] }

function Evidence({ project, row, label }: { project: string; row: RecordRef | null; label: string }) {
  const { data, problem } = useCall<Trace>(row ? "trace" : null, { project, id: row?.id })
  if (!row) return <p className="text-muted-foreground">{label} missing</p>
  const usage = tokens(row)
  return <section aria-label={label} className="grid min-w-0 content-start gap-4 text-xm [overflow-wrap:anywhere]">
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="mr-auto font-medium">{label} · {row.version}</h3>
      <StatusBadge task value={row.checked ?? taskOutcome(row)} />
    </div>
    <div className="flex flex-wrap gap-x-3 gap-y-1 border-y py-2 text-xs text-muted-foreground tabular-nums">
      <span>{sourceName[row.source]}</span>
      {row.durationMs != null && <span>{elapsed(row.durationMs)}</span>}
      {usage != null && <span>{count(usage, "token")}</span>}
      {row.costUsd != null && <span>${row.costUsd}</span>}
      {row.example && <span>Simulated</span>}
    </div>
    <ProblemNote problem={problem} />
    {!problem && (!data ? <p role="status">Reading evidence…</p> : data.revision !== row.revision ?
      <p role="status">This trace changed. Open the current trace to review it.</p> : <>
      <dl className="grid min-w-0 gap-3">
        {[["Task input", data.prompt], ["Expected", data.expected], ["Observed", data.actual]].map(([name, value]) =>
          <div key={name}><dt className="mb-1 text-xs text-muted-foreground">{name}</dt>
            <dd className="max-h-44 overflow-auto whitespace-pre-wrap">{value || "Not recorded"}</dd></div>)}
      </dl>
      {!!data.findings.length && <ul className="grid min-w-0 gap-1 border-t pt-2">
        {data.findings.map(f => <li key={f.code}>
          <a href={at("eval", row.id, "finding", f.code)} className="inline-flex items-center gap-1 rounded-sm py-1 focus-ring hover:underline">
            {f.title}<ArrowUpRight className="size-3.5 shrink-0" /></a>
        </li>)}
      </ul>}
      {data.changeKind && <p className="whitespace-pre-wrap"><strong className="font-medium">{changeKinds[data.changeKind]} change · </strong>{data.changeNote}</p>}
    </>)}
    <div className="flex flex-wrap gap-1">
      <Button size="sm" variant="outline" asChild><a href={at("eval", row.id)}>Open trace<ArrowUpRight /></a></Button>
      <Button size="sm" variant="ghost" asChild><a href={at("cycle", row.changeKind ? "verify" : "diagnose", row.id)}>{row.changeKind ? "Verify" : "Diagnose"}</a></Button>
    </div>
  </section>
}

type Item = { id: string; name: string; before: RecordRef | null; after?: RecordRef | null; status?: string }

// Inspect the current filtered set in place. Only the active row loads its private evidence.
export function CaseReview({ project, items, id, select }: {
  project: string; items: Item[]; id: string; select: (id: string) => void
}) {
  const index = items.findIndex(item => item.id === id)
  const row = items[index]
  if (!row) return null
  const paired = row.after !== undefined
  function move(by: number) {
    const next = items[index + by]
    if (next) select(next.id)
  }
  return <Sheet open onOpenChange={open => { if (!open) select("") }}>
    <SheetContent className={cn("gap-0 overflow-hidden p-0", paired && "w-[min(46rem,100%)]")} onKeyDown={e => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault()
        move(e.key === "ArrowRight" ? 1 : -1)
      }
    }}>
      <SheetHeader className="border-b px-5 py-4 pr-14">
        <SheetTitle className="truncate text-base" title={row.name}>{row.name}</SheetTitle>
        <SheetDescription className="text-xs">{row.status ?? "Trace preview"} · {index + 1} of {items.length}</SheetDescription>
      </SheetHeader>
      <div key={row.id} className={cn("grid min-h-0 flex-1 content-start gap-5 overflow-auto p-5", paired && "sm:grid-cols-2")}>
        <Evidence project={project} label={paired ? "Baseline" : "Trace"} row={row.before} />
        {row.after !== undefined && <Evidence project={project} label="Candidate" row={row.after} />}
      </div>
      <div className="flex items-center justify-between gap-2 border-t p-3">
        <Button size="sm" variant="ghost" disabled={!index} onClick={() => move(-1)}><ArrowLeft />Previous</Button>
        <Button size="sm" variant="ghost" disabled={index >= items.length - 1} onClick={() => move(1)}>Next<ArrowRight /></Button>
      </div>
    </SheetContent>
  </Sheet>
}

export function CaseQueue({ rows, current, stage }: { rows: TraceSummary[]; current: string; stage: string }) {
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState("all")
  const index = rows.findIndex(t => t.id === current)
  const matches = rows.filter(t => (filter === "all" || (filter === "plan" ? t.changeKind : taskOutcome(t) === filter))
    && traceSearchFields(t).join(" ").toLowerCase().includes(query.trim().toLowerCase()))
  const [limit, setLimit] = useState(50)
  const [open, setOpen] = useState(false)
  const choose = (id: string) => { setOpen(false); go("cycle", stage, id) }
  return <div className="flex gap-0.5">
    <Button size="icon-sm" variant="ghost" disabled={index <= 0} aria-label="Previous case" title="Previous case" onClick={() => choose(rows[index - 1].id)}><ChevronLeft /></Button>
    <Button size="icon-sm" variant="ghost" disabled={index + 1 >= rows.length} aria-label="Next case" title="Next case" onClick={() => choose(rows[index + 1].id)}><ChevronRight /></Button>
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild><Button size="icon-sm" variant="ghost" aria-label="Browse cases" title="Browse cases"><Search /></Button></SheetTrigger>
      <SheetContent className="gap-3 overflow-hidden px-4">
        <SheetHeader><SheetTitle>Working cases</SheetTitle><SheetDescription className="text-xs">Stay in this stage as you change cases.</SheetDescription></SheetHeader>
        <Input autoFocus size="sm" type="search" placeholder="Case, version or source" aria-label="Search working cases"
          suggestions={() => matches.flatMap(traceSearchFields)} value={query} onChange={e => { setQuery(e.target.value); setLimit(50) }}
          onKeyDown={e => { if (e.key === "Enter" && !e.nativeEvent.isComposing && matches.length) choose(matches[0].id) }} />
        <div className="flex flex-wrap gap-1">
          {Object.entries({ all: "All", fail: "Failed", unknown: "Unverified", plan: "Planned" }).map(([key, name]) =>
            <Button key={key} size="xs" variant="ghost" aria-pressed={key === filter} onClick={() => { setFilter(key); setLimit(50) }}>{name}</Button>)}
        </div>
        <ul key={filter + query} className="min-h-0 divide-y overflow-y-auto">
          {matches.slice(0, limit).map(t => <li key={t.id}>
            <button type="button" className="flex w-full min-w-0 items-center gap-2 rounded-md p-2 text-left text-xm focus-ring-inset hover:bg-muted aria-current:bg-(--selection-tint)"
              aria-current={t.id === current || undefined} onClick={() => choose(t.id)}>
              <span className="min-w-0 flex-1 truncate">{t.name} · {t.version}</span><StatusBadge value={taskOutcome(t)} task />
            </button>
          </li>)}
          {!matches.length && <li className="py-2 text-xm text-muted-foreground" role="status">No matching cases</li>}
          {matches.length > limit && <li><Button variant="ghost" size="sm" onClick={() => setLimit(n => n + 50)}>Show more cases</Button></li>}
        </ul>
      </SheetContent>
    </Sheet>
  </div>
}
