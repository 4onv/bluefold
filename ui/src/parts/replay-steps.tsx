import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { ArrowDown, ArrowLeftRight, ArrowUp, ChevronLeft, ChevronRight, Minus, Pause, Play, Plus } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import type { Event } from "@/parts/trace"
import { eventIcons, StepStatus } from "@/parts/trace-timeline"

type Pair = { before: number | null; after: number | null; change: "same" | "changed" | "added" | "removed"; fields: string[] }
export type StepComparison = { status: "available" | "unavailable"; reason: string | null; firstDifference: number | null; rows: Pair[] }
type Props = { comparison: StepComparison; before: Event[]; after: Event[]; beforeLabel?: string; afterLabel?: string }

const markers = { changed: ArrowLeftRight, added: Plus, removed: Minus }
const changes = { same: "No recorded difference", added: "Added", removed: "Removed", changed: "Changed" }
const columns = "grid grid-cols-[minmax(0,1fr)_1.5rem_minmax(0,1fr)] items-center @[540px]:grid-cols-[minmax(0,1fr)_3rem_minmax(0,1fr)]"

function Step({ events, index, label, selected }: { events: Event[]; index: number | null; label: string; selected: boolean }) {
  const event = index === null ? null : events[index]
  if (!event || index === null) return <span className="text-center text-muted-foreground"><span className="sr-only">{label} has no step</span>—</span>
  const Icon = eventIcons[event.kind]
  return <span className="grid min-w-0 grid-cols-[auto_1fr] items-center gap-x-1.5 gap-y-1 @[540px]:grid-cols-[auto_minmax(0,1fr)_auto]">
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <span className="sr-only">{label} step</span>{index + 1}
      <Icon aria-hidden className="size-3.5" /><span className="sr-only">{event.kind}</span>
    </span>
    <span title={event.label} className={cn("col-span-2 row-start-2 min-w-0 @[540px]:col-span-1 @[540px]:col-start-2 @[540px]:row-start-1",
      selected ? "[overflow-wrap:anywhere]" : "truncate")}>{event.label}</span>
    <span className="inline-flex justify-end"><StepStatus event={event} /></span>
    {selected && <span className="col-span-full text-xs text-muted-foreground first-letter:uppercase">
      {event.kind}{event.parent != null && ` · Parent #${event.parent + 1}`}
    </span>}
  </span>
}

export function ReplaySteps(props: Props) {
  const { status, rows, reason } = props.comparison
  return <section aria-label="Step comparison" className="@container grid min-w-0 gap-2 text-xm tabular-nums">
    {status === "available" && rows.length ? <Playback {...props} /> :
      <p className="text-muted-foreground">{reason || "No recorded steps to compare."}</p>}
  </section>
}

function Playback({ comparison, before, after, beforeLabel = "Original", afterLabel = "Comparison" }: Props) {
  const { firstDifference, rows } = comparison
  const list = useId()
  const active = useRef<HTMLDivElement>(null)
  const [position, setPosition] = useState(firstDifference ?? 0)
  const [playing, setPlaying] = useState(false)
  const end = rows.length - 1
  const index = Math.min(position, end)
  const row = rows[index]
  const differences = useMemo(() => rows.flatMap((r, i) => r.change === "same" ? [] : [i]), [rows])
  const previous = differences.filter(i => i < index).at(-1)
  const next = differences.find(i => i > index)
  // Retain context at page boundaries without mounting thousands of events.
  const page = Math.floor(index / 100) * 100
  const start = Math.max(0, page - 3)

  function select(at: number) {
    setPlaying(false)
    setPosition(Math.max(0, Math.min(at, end)))
  }
  function toggle() {
    if (!end) return
    if (index === end) setPosition(0)
    setPlaying(!playing)
  }
  function move(event: KeyboardEvent) {
    const target = { Home: 0, End: end, PageUp: index - 100, PageDown: index + 100,
      ArrowLeft: index - 1, ArrowUp: index - 1, ArrowRight: index + 1, ArrowDown: index + 1 }[event.key]
    if (target !== undefined) select(target)
    else if (event.key === " ") toggle()
    else return
    event.preventDefault()
  }
  useEffect(() => {
    if (!playing) return
    if (index === end) { setPlaying(false); return }
    const timer = setTimeout(() => setPosition(index + 1), 1000)
    return () => clearTimeout(timer)
  }, [playing, index, end])
  useLayoutEffect(() => {
    const el = active.current
    if (!el?.parentElement) return
    const box = el.parentElement
    if (el.offsetTop < box.scrollTop || el.offsetTop + el.offsetHeight > box.scrollTop + box.clientHeight) {
      box.scrollTop = el.offsetTop - Math.max(0, (box.clientHeight - el.offsetHeight) / 2)
    }
  }, [index, rows])

  return <>
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
      {firstDifference === null ? <span className="text-muted-foreground">No recorded step differences</span> :
        <div className="flex flex-wrap items-center gap-1">
          <Button type="button" variant="link" size="sm" onClick={() => select(firstDifference)}>First difference · Step {firstDifference + 1}</Button>
          <Button type="button" size="icon-sm" variant="ghost" title="Previous difference" aria-label="Previous difference"
            disabled={previous === undefined} onClick={() => select(previous ?? index)}><ArrowUp /></Button>
          <Button type="button" size="icon-sm" variant="ghost" title="Next difference" aria-label="Next difference"
            disabled={next === undefined} onClick={() => select(next ?? index)}><ArrowDown /></Button>
        </div>}
      <div className="flex items-center gap-1">
        <Button type="button" size="icon-sm" variant="ghost" aria-label="Previous paired step" disabled={!index} onClick={() => select(index - 1)}><ChevronLeft /></Button>
        <Button type="button" size="sm" variant="ghost" disabled={!end} onClick={toggle}>
          {playing ? <><Pause />Pause both</> : <><Play />Play both</>}
        </Button>
        <Button type="button" size="icon-sm" variant="ghost" aria-label="Next paired step" disabled={index === end} onClick={() => select(index + 1)}><ChevronRight /></Button>
      </div>
    </div>
    <div className="min-w-0">
      <div className={cn(columns, "px-2 pb-2 text-xs text-muted-foreground [overflow-wrap:anywhere]")}>
        <span>{beforeLabel}</span><span /><span>{afterLabel}</span>
      </div>
      <div role="listbox" aria-label="Paired steps" tabIndex={0} aria-activedescendant={`${list}-${index}`} onKeyDown={move}
        className="relative max-h-60 divide-y divide-border overflow-y-auto overscroll-contain border-y border-border focus-ring-inset">
        {rows.slice(start, page + 103).map((pair, offset) => {
          const i = start + offset
          const selected = i === index
          const Marker = pair.change === "same" ? null : markers[pair.change]
          return <div role="option" key={i} id={`${list}-${i}`} aria-selected={selected} aria-posinset={i + 1} aria-setsize={rows.length}
            ref={selected ? active : undefined} onClick={() => select(i)}
            className={cn(columns, "cursor-pointer px-2 py-2 hover:bg-muted", selected && "bg-muted shadow-[inset_2px_0_0_var(--muted-foreground)]")}>
            <Step events={before} index={pair.before} label={beforeLabel} selected={selected} />
            <span className="justify-self-center text-warning" title={changes[pair.change]}>
              {Marker && <Marker className="size-3.5" aria-hidden />}<span className="sr-only">{changes[pair.change]}</span>
            </span>
            <Step events={after} index={pair.after} label={afterLabel} selected={selected} />
          </div>
        })}
      </div>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
      <span aria-live={playing ? "off" : "polite"}><b className="font-medium">Step {index + 1} of {rows.length}</b> · {changes[row.change]}
        {row.fields.length > 0 && ` · ${row.fields.join(", ")}`}</span>
      {rows.length > 100 && <div className="flex gap-1">
        <Button type="button" size="xs" variant="ghost" disabled={!page} onClick={() => select(page - 100)}>Previous 100</Button>
        <Button type="button" size="xs" variant="ghost" disabled={page + 100 > end} onClick={() => select(page + 100)}>Next 100</Button>
      </div>}
    </div>
    <p className="text-xs text-muted-foreground">Playback compares step types, labels, statuses and parent links. It never runs tools or verifies their effects.</p>
  </>
}
