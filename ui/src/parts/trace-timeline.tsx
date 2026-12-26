import { useEffect, useState } from "react"
import { Bot, ChevronLeft, ChevronRight, CircleDot, Cpu, Database, MessageSquare, Pause, Play, Wrench } from "lucide-react"
import { Button } from "@/components/ui/button"
import { SectionHeader } from "@/components/ui/page-header"
import { cn } from "@/lib/utils"
import { elapsed, StatusBadge, type Snapshot } from "@/parts/trace"

const icons = { agent: Bot, tool: Wrench, model: Cpu, retrieval: Database, message: MessageSquare, other: CircleDot }
const colors = { agent: "bg-sky-500", tool: "bg-teal-500", model: "bg-indigo-500", retrieval: "bg-amber-500", message: "bg-blue-500", other: "bg-gray-alpha-450" }

/** Playback moves the selection. It never calls a tool. Use ordinals when the log has no timestamps. */
export function Timeline({ trace, focus }: { trace: Snapshot; focus?: { index: number } }) {
  const { events, durationMs } = trace
  const [position, setPosition] = useState(Math.max(0, events.findIndex(e => e.status === "error")))
  const [playing, setPlaying] = useState(false)
  const [raw, setRaw] = useState(false)
  const index = Math.max(0, Math.min(position, events.length - 1))
  const selected = events[index]
  const timed = durationMs != null && durationMs > 0 && events.every(e => e.startMs !== null && e.durationMs !== null)
  const group = Math.floor(index / 100) * 100
  const select = (n: number) => { setPosition(n); setPlaying(false) }
  useEffect(() => { if (focus) select(focus.index) }, [focus])
  useEffect(() => {
    if (!playing) return
    if (index >= events.length - 1) { setPlaying(false); return }
    const timer = setTimeout(() => setPosition(index + 1), 900)
    return () => clearTimeout(timer)
  }, [playing, index, events.length])
  useEffect(() => {
    const el = document.getElementById("trace-event-" + index)
    if (!el?.parentElement) return
    const box = el.parentElement
    const top = el.offsetTop
    if (top < box.scrollTop || top + el.offsetHeight > box.scrollTop + box.clientHeight)
      box.scrollTop = Math.max(0, top - box.clientHeight / 2)
  }, [index])
  if (!selected) return <p className="text-sm text-muted-foreground">Waiting for the first step.</p>
  return <section className="grid min-w-0 gap-3">
    <SectionHeader title="Execution trace" description={timed ? `Time from the first event · ${elapsed(durationMs)} total` : "Recorded order · timing unavailable"} actions={<>
      <Button size="icon-sm" variant="outline" aria-label="Previous step" onClick={() => select(index - 1)} disabled={!index}><ChevronLeft /></Button>
      <Button size="sm" variant="outline" onClick={() => { if (index === events.length - 1) setPosition(0); setPlaying(!playing) }} disabled={events.length < 2}>{playing ? <><Pause />Pause replay</> : <><Play />Replay steps</>}</Button>
      <Button size="icon-sm" variant="outline" aria-label="Next step" onClick={() => select(index + 1)} disabled={index >= events.length - 1}><ChevronRight /></Button>
    </>} />
    <div className="min-w-0 overflow-hidden rounded-xl border border-border">
      <div className="relative max-h-96 divide-y divide-border overflow-auto">
        {events.slice(group, group + 100).map((e, i) => {
          const n = group + i, Icon = icons[e.kind]
          const start = timed ? e.startMs! / durationMs : n / events.length
          const width = timed ? e.durationMs! / durationMs : 1 / events.length
          return <button key={n} id={"trace-event-" + n} type="button" aria-pressed={index === n} onClick={() => select(n)}
            className={cn("grid w-full grid-cols-[1.5rem_minmax(0,1fr)_5rem] items-center gap-2 px-3 py-3 text-left text-xm tabular-nums focus-ring hover:bg-muted sm:grid-cols-[1.5rem_minmax(0,1.2fr)_minmax(0,1fr)_4.5rem_5rem]", index === n && "bg-blue-500/8 ring-1 ring-inset ring-blue-500/40")}>
            <span className="font-mono text-xs text-muted-foreground">{n + 1}</span>
            <span className={cn("flex min-w-0 items-center gap-2", e.parent !== null && "sm:pl-3")}><Icon aria-hidden className="size-4 shrink-0 text-muted-foreground" /><span className="truncate" title={e.label}>{e.label}</span></span>
            <span aria-hidden className="relative hidden h-2 overflow-hidden rounded-sm bg-gray-alpha-100 sm:block">
              <i className={cn("absolute inset-y-0 min-w-0.5 rounded-sm", e.status === "error" ? "bg-red-500" : colors[e.kind])} style={{ left: start * 100 + "%", width: width * 100 + "%" }} />
            </span>
            <span className="hidden text-right text-xs text-muted-foreground sm:block">{elapsed(e.durationMs)}</span>
            <span className="flex justify-end"><StatusBadge value={e.status} /></span>
          </button>
        })}
      </div>
      <div className="border-t border-border bg-muted/40 px-4 py-3 text-xm">
        <div className="flex flex-wrap items-center gap-2">
          <b className="font-medium">Step {index + 1} of {events.length}</b>
          <span>{selected.label}</span>
          {selected.parent !== null && <Button variant="link" size="xs" onClick={() => select(selected.parent!)}>Parent #{selected.parent + 1}</Button>}
          <Button variant="ghost" size="xs" className="ml-auto" onClick={() => setRaw(!raw)}>{raw ? "Hide event" : "View event"}</Button>
        </div>
        {raw && <pre className="mt-2 whitespace-pre-wrap font-mono text-xs">{JSON.stringify({ ...selected, parent: selected.parent === null ? null : selected.parent + 1 }, null, 2)}</pre>}
        {events.length > 100 && <div className="mt-2 flex gap-2">
          <Button variant="outline" size="xs" disabled={!group} onClick={() => select(group - 100)}>Previous 100</Button>
          <Button variant="outline" size="xs" disabled={group + 100 >= events.length} onClick={() => select(group + 100)}>Next 100</Button>
        </div>}
      </div>
    </div>
  </section>
}
