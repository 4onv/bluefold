import type { ReactNode } from "react"
import { ChevronLeft, ChevronRight, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { Suggestions } from "@/lib/completion"

// Searches stay local. All words must match, but they can occur in different columns.
export function matching(query: string) {
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
  return (fields: (string | null | undefined)[]) => {
    if (!terms.length) return true
    const text = fields.join(" ").toLowerCase()
    return terms.every(term => text.includes(term))
  }
}

export function RecordSearch({ label, query, suggestions, change, total, found, children }: {
  label: string; query: string; change: (query: string) => void; found: number; total: number; children?: ReactNode
  suggestions: Suggestions
}) {
  return <div className="flex min-w-0 flex-wrap items-center gap-2">
    <div className="relative min-w-0 flex-1 basis-40">
      <Search aria-hidden className="pointer-events-none absolute z-10 top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
      <Input size="sm" type="search" aria-label={label} autoComplete="off" spellCheck={false} placeholder={label} suggestions={suggestions}
        className="pl-8 text-xm md:text-xm" value={query} onChange={e => change(e.target.value)}
        onKeyDown={e => {
          if (e.key === "Escape" && query) { e.preventDefault(); e.stopPropagation(); change("") }
          if (e.key === "Enter") e.preventDefault()
        }} />
    </div>
    {children}
    <span role="status" className="text-xs text-muted-foreground tabular-nums">{found} of {total}</span>
  </div>
}

export function NoMatches({ reset }: { reset: () => void }) {
  return <div className="flex min-w-0 flex-wrap items-center gap-2 py-3 text-xm text-muted-foreground">
    No matches. <Button type="button" size="xs" variant="link" onClick={reset}>Clear filters</Button>
  </div>
}

export function PageButtons({ start, size, total, change }: {
  start: number; size: number; total: number; change: (start: number) => void
}) {
  if (total <= size) return null
  return <div className="flex items-center gap-1 text-xs text-muted-foreground tabular-nums">
    <span>{start + 1}–{Math.min(total, start + size)}</span>
    <Button type="button" variant="ghost" size="icon-xs" aria-label="Previous page" disabled={!start}
      onClick={() => change(start - size)}><ChevronLeft /></Button>
    <Button type="button" variant="ghost" size="icon-xs" aria-label="Next page" disabled={start + size >= total}
      onClick={() => change(start + size)}><ChevronRight /></Button>
  </div>
}
