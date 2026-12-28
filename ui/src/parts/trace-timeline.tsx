import { useEffect, useRef, useState, type ReactNode } from "react"
import { Bot, ChevronLeft, ChevronRight, CircleDot, Cpu, Database, MessageSquare, Pause, Play, Wrench } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { elapsed, StatusBadge, type Event, type Snapshot } from "@/parts/trace"

export const eventIcons = { agent: Bot, tool: Wrench, model: Cpu, retrieval: Database, message: MessageSquare, other: CircleDot }

export function StepStatus({ event }: { event: Event }) {
  return event.running ? <span className="inline-flex items-center gap-1.5 text-xs text-foreground">
    <span className="size-1.5 rounded-full bg-chart-4 motion-safe:animate-pulse" />Running
  </span> : <StatusBadge value={event.status} />
}

type Props = {
  trace: Snapshot
  focus?: { index: number }
  live?: boolean
  description?: string
  modes?: ReactNode
  chart?: (index: number, select: (index: number) => void) => ReactNode
}

/** Playback moves the selection. It never calls a tool. Use ordinals when the log has no timestamps. */
export function Timeline({ trace, focus, live = false, description, modes, chart }: Props) {
  const { events, durationMs } = trace
  const [position, setPosition] = useState<number>()
  const automatic = live ? events.length - 1 : events.findIndex(e => e.status === "error")
  const currentRow = useRef<HTMLButtonElement>(null)
  const [playing, setPlaying] = useState(false)
  const [raw, setRaw] = useState(false)
  const index = Math.max(0, Math.min(position ?? automatic, events.length - 1))
  const selected = events[index]
  // The collector compares complete inputs within the same parent. Never
  // infer a retry from matching display names, overlap or adjacency.
  const retries = trace.harness?.repeats?.filter(link => link.ordered && events[link.previous]?.status === "error"
    && events[link.step] && (link.previous === index || link.step === index))
  const extent = durationMs ?? (live ? events.reduce((end, e) => Math.max(end, (e.startMs ?? 0) + (e.durationMs ?? 0)), 0) : 0)
  const timed = extent > 0 && events.every(e => e.startMs !== null && (e.durationMs !== null || e.running))
  const scale = !timed ? "Recorded order · timing unavailable" : durationMs == null
    ? "Time from the first event. A tick marks the start of an open step."
    : `Time from the first event · ${elapsed(durationMs)} total`
  const group = Math.floor(index / 100) * 100
  const select = (n: number) => { setPosition(n); setPlaying(false) }
  useEffect(() => { if (focus) select(focus.index) }, [focus])
  useEffect(() => {
    if (!playing) return
    if (live) { setPlaying(false); return }
    if (index >= events.length - 1) { setPlaying(false); return }
    const timer = setTimeout(() => setPosition(index + 1), 900)
    return () => clearTimeout(timer)
  }, [playing, index, events.length, live])
  useEffect(() => {
    const el = currentRow.current
    if (!el?.parentElement) return
    const box = el.parentElement
    const top = el.offsetTop
    if (top < box.scrollTop || top + el.offsetHeight > box.scrollTop + box.clientHeight)
      box.scrollTop = Math.max(0, top - box.clientHeight / 2)
  }, [index, !!chart])
  if (!selected) return <p className="text-sm text-muted-foreground">Waiting for the first step.</p>
  return <section className="grid min-w-0 gap-3">
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <div className="flex min-w-0 flex-wrap items-center gap-x-3.5 gap-y-2">
        <h2 className="text-section font-semibold">Execution trace</h2>
        {modes}
      </div>
      <div data-slot="header-actions" className="flex items-center gap-1">
        {live ? <Button size="sm" variant="ghost" aria-pressed={position == null} onClick={() => setPosition(position == null ? index : undefined)}>Follow latest</Button> : <>
          <Button size="icon-sm" variant="ghost" aria-label="Previous step" onClick={() => select(index - 1)} disabled={!index}><ChevronLeft /></Button>
          <Button size="sm" variant="ghost" onClick={() => { if (index === events.length - 1) setPosition(0); setPlaying(!playing) }} disabled={events.length < 2}>{playing ? <><Pause />Pause replay</> : <><Play />Replay steps</>}</Button>
          <Button size="icon-sm" variant="ghost" aria-label="Next step" onClick={() => select(index + 1)} disabled={index >= events.length - 1}><ChevronRight /></Button>
        </>}
      </div>
    </div>
    {(!chart || description) && <p className="text-xs text-muted-foreground">{description ?? scale}</p>}
    <div className="min-w-0 overflow-hidden border-y border-border">
      {chart ? chart(index, select) : <div className="relative max-h-96 divide-y divide-border overflow-auto">
        {events.slice(group, group + 100).map((e, i) => {
          const n = group + i, Icon = eventIcons[e.kind]
          const start = timed ? e.startMs! / extent : n / events.length
          const width = timed ? (e.durationMs ?? 0) / extent : 1 / events.length
          return <button key={n} ref={index === n ? currentRow : undefined} type="button" aria-pressed={index === n} onClick={() => select(n)}
            className={cn("grid w-full grid-cols-[1.5rem_minmax(0,1fr)_5rem] items-center gap-2 px-2 py-2.5 text-left text-xm tabular-nums focus-ring hover:bg-muted sm:grid-cols-[1.5rem_minmax(0,1.2fr)_minmax(0,1fr)_4.5rem_5rem]", index === n && "bg-muted shadow-[inset_2px_0_0_var(--muted-foreground)]")}>
            <span className="font-mono text-xs text-muted-foreground">{n + 1}</span>
            <span className={cn("flex min-w-0 items-center gap-2", e.parent !== null && "sm:pl-3")}><Icon aria-hidden className="size-4 shrink-0 text-muted-foreground" /><span className="truncate" title={e.alias || e.label}>{e.alias || e.label}</span></span>
            <span aria-hidden className="relative hidden h-1.5 overflow-hidden rounded-sm bg-gray-alpha-100 sm:block">
              <i className={cn("absolute inset-y-0 min-w-0.5 rounded-sm", e.status === "error" ? "bg-destructive/75" : "bg-slate-500 dark:bg-slate-400")} style={{ left: `min(${start * 100}%, 100% - 2px)`, width: width * 100 + "%" }} />
            </span>
            <span className="hidden text-right text-xs text-muted-foreground sm:block">{elapsed(e.durationMs)}</span>
            <span className="flex justify-end"><StepStatus event={e} /></span>
          </button>
        })}
      </div>}
      <div className="border-t border-border px-2 py-2 text-xm">
        <div className="flex flex-wrap items-center gap-2">
          <b className="font-medium">Step {index + 1} of {events.length}</b>
          <span className="min-w-0 [overflow-wrap:anywhere]">{selected.label}</span>
          {selected.parent !== null && <Button variant="link" size="xs" onClick={() => select(selected.parent!)}>Parent #{selected.parent + 1}</Button>}
          {retries?.map(({ previous, step }) => <Button variant="link" size="xs" key={step}
            title="Same tool and input after a failed call" onClick={() => select(previous === index ? step : previous)}>
            {previous === index ? "Retried at #" + (step + 1) : "Retry of #" + (previous + 1)}
          </Button>)}
          <Button variant="ghost" size="xs" className="ml-auto" onClick={() => setRaw(!raw)}>{raw ? "Hide event" : "View event"}</Button>
        </div>
        {modes && <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground tabular-nums">
          <StepStatus event={selected} />
          {selected.alias && <span className="[overflow-wrap:anywhere]">{selected.alias}</span>}
          {selected.definition && <span>Name match · line {selected.definition}</span>}
          {selected.startMs != null && <span>Start {elapsed(selected.startMs)}</span>}
          {selected.durationMs != null && <span>Duration {elapsed(selected.durationMs)}</span>}
          {selected.inputTokens != null && <span>{selected.inputTokens.toLocaleString("en")} tokens in</span>}
          {selected.outputTokens != null && <span>{selected.outputTokens.toLocaleString("en")} tokens out</span>}
        </div>}
        {raw && <pre className="mt-2 whitespace-pre-wrap font-mono text-xs [overflow-wrap:anywhere]">{JSON.stringify({ ...selected, parent: selected.parent === null ? null : selected.parent + 1 }, null, 2)}</pre>}
        {events.length > 100 && <div className="mt-2 flex gap-2">
          <Button variant="ghost" size="xs" disabled={!group} onClick={() => select(group - 100)}>Previous 100</Button>
          <Button variant="ghost" size="xs" disabled={group + 100 >= events.length} onClick={() => select(group + 100)}>Next 100</Button>
        </div>}
      </div>
    </div>
  </section>
}
