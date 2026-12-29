import { useRef, type ReactNode } from "react"
import { Search, Trash2, X } from "lucide-react"
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { Suggestions } from "@/lib/completion"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"

// Filter the local list only. No model lookup, program launch or remote probe.
export function matchesQuery(query: string, parts: (string | undefined | null)[]) {
  if (!query.trim()) return true
  const text = parts.join(" ").toLowerCase()
  return query.trim().toLowerCase().split(/\s+/).every(word => text.includes(word))
}

export function ResourceSearch({ label, query, suggestions, search, children }: {
  label: string; query: string; search: (query: string) => void; children?: ReactNode
  suggestions: Suggestions
}) {
  const input = useRef<HTMLInputElement>(null)
  return <div className="flex min-w-0 flex-wrap items-center gap-2">
    <div className="relative min-w-0 flex-1 basis-44">
      <Search aria-hidden="true" className="pointer-events-none absolute z-10 top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
      <Input ref={input} size="sm" aria-label={label} placeholder={label} suggestions={suggestions} value={query} className="px-8 text-xm md:text-xm"
        autoComplete="off" spellCheck={false} onChange={e => search(e.target.value)}
        onKeyDown={e => { if (e.key === "Escape" && query) { e.preventDefault(); e.stopPropagation(); search("") } }} />
      {query && <Button aria-label={"Clear " + label.toLowerCase()} variant="ghost" size="icon-xs"
        className="absolute top-1/2 right-1 -translate-y-1/2" onClick={() => { search(""); input.current?.focus() }}><X /></Button>}
    </div>
    {children}
  </div>
}

export function StatusFilter({ label, options, value, change }: {
  label: string; options: [string, number][]; value: string; change: (next: string) => void
}) {
  return <SegmentedControl aria-label={label} value={value} onValueChange={change} className="h-auto min-h-control-md flex-wrap">
    {options.map(([title, n]) => <SegmentedControlItem key={title} value={title} aria-label={title} className="gap-1.5 px-2 text-xs">
      {title}<span className="text-xs font-normal text-muted-foreground tabular-nums">{n}</span>
    </SegmentedControlItem>)}
  </SegmentedControl>
}

export function NoResources({ reset }: { reset: () => void }) {
  return <div className="flex flex-wrap items-center gap-2 border-y py-3 text-xm text-muted-foreground">
    <span role="status">No matches</span><Button variant="link" size="xs" onClick={reset}>Clear filters</Button>
  </div>
}

export function ForgetResource({ name, description, disabled, loading, forget }: {
  name: string; description: string; disabled: boolean; loading: boolean; forget: () => void
}) {
  return <AlertDialog>
    <AlertDialogTrigger asChild>
      <Button size="icon-sm" variant="ghost" aria-label={"Forget " + name} title={"Forget " + name} disabled={disabled || loading} loading={loading}>
        <Trash2 aria-hidden="true" />
      </Button>
    </AlertDialogTrigger>
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle className="[overflow-wrap:anywhere]">Forget {name}?</AlertDialogTitle>
        <AlertDialogDescription>{description}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>Cancel</AlertDialogCancel>
        <AlertDialogAction variant="destructive" disabled={disabled || loading} onClick={forget}>Forget</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
}
