import { useRef, useSyncExternalStore } from "react"
import { CornerDownRight, Pencil, Square, X } from "lucide-react"
import { call, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"

type Status = { state: "starting" | "running" | "closed"; canSteer: boolean }
type Input = { text: string; queued: string[]; delivered: string[]; pending?: number; error?: string; stopping?: boolean }

// Belongs to the original request even if the reader panel closes or the user changes tasks.
export class LiveTurn {
  readonly id?: string
  private state: Input = { text: "", queued: [], delivered: [] }
  private listeners = new Set<() => void>()
  constructor(enabled: boolean, readonly by?: string) {
    if (enabled) this.id = crypto.randomUUID()
  }
  snapshot = () => this.state
  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => { this.listeners.delete(listener) }
  }
  change(patch: Partial<Input>) {
    this.state = { ...this.state, ...patch }
    this.listeners.forEach(listener => listener())
  }
  // The answer may arrive before the HTTP acknowledgement of the last steer.
  remaining(accepted: string[] = []) {
    const { queued, text, delivered, pending } = this.state
    const received = accepted.length > delivered.length && pending !== undefined &&
      accepted[delivered.length] === (pending === -1 ? text.trim() : queued[pending])
    return [...queued.filter((_, i) => !received || i !== pending), received && pending === -1 ? "" : text].filter(Boolean).join("\n\n")
  }
  async steer(index = -1) {
    const { text, queued, pending, delivered, stopping } = this.state
    const instruction = index < 0 ? text.trim() : queued[index]
    if (!this.id || pending !== undefined || stopping || !instruction) return
    this.change({ pending: index, error: undefined })
    try {
      await call("steer_agent", { request_id: this.id, text: instruction })
      this.change({ ...(index < 0 ? { text: "" } : { queued: queued.filter((_, i) => i !== index) }),
        delivered: [...delivered, instruction], pending: undefined })
    } catch (e) {
      this.change({ pending: undefined, error: (e as Error).message })
    }
  }
}

export function TurnInput({ turn, stop, limit, steerLimit }: { turn: LiveTurn; stop?: () => Promise<unknown>; limit: number; steerLimit?: number }) {
  const input = useRef<HTMLTextAreaElement>(null)
  const { text, queued, delivered, error, pending, stopping } = useSyncExternalStore(turn.subscribe, turn.snapshot)
  const { data } = useCall<Status>(turn.id ? "steering_status" : null, { request_id: turn.id }, 750)
  const locked = pending !== undefined || stopping
  const budget = steerLimit === undefined ? Infinity : steerLimit - delivered.reduce((n, s) => n + s.length + 2, 0)
  const available = !locked && data?.canSteer
  const steer = available && text.trim().length + 2 <= budget
  const remaining = limit - queued.reduce((n, s) => n + s.length + 2, 0)
  function queue() {
    if (locked || !text.trim()) return
    turn.change({ queued: [...queued, text.trim()], text: "", error: undefined })
    input.current?.focus()
  }
  async function cancel() {
    turn.change({ stopping: true, error: undefined })
    try {
      if (stop) await stop()
      else if (!(await call<{ cancelled: boolean }>("stop_agent_turn", { request_id: turn.id })).cancelled) {
        turn.change({ stopping: false, error: "This turn has already ended." })
      }
    } catch (e) {
      turn.change({ stopping: false, error: (e as Error).message })
    }
  }
  return <div className="grid min-w-0 gap-2 text-xm">
    {(delivered.length > 0 || queued.length > 0) && <div className="grid max-h-[20vh] min-w-0 gap-2 overflow-y-auto" aria-live="polite">
      {delivered.map((s, i) => <p key={i} className="whitespace-pre-wrap [overflow-wrap:anywhere]" dir="auto"><span className="text-muted-foreground">Steered · </span>{s}</p>)}
      {queued.map((s, i) => <div key={i} className="grid min-w-0 gap-1 rounded-lg border px-2 py-1.5">
        <p dir="auto" className="whitespace-pre-wrap [overflow-wrap:anywhere]">{s}</p>
        <div className="flex items-center gap-1">
          <span className="mr-auto text-xs text-muted-foreground">Queued</span>
          {turn.id && <Button size="xs" variant="ghost" aria-label="Steer queued message" disabled={!available || s.length + 2 > budget} loading={pending === i} onClick={() => void turn.steer(i)}>Steer</Button>}
          <Button size="icon-xs" variant="ghost" aria-label="Edit queued message" disabled={locked || !!text} onClick={() => {
            turn.change({ queued: queued.filter((_, j) => j !== i), text: s, error: undefined })
            input.current?.focus()
          }}><Pencil /></Button>
          <Button size="icon-xs" variant="ghost" aria-label="Remove queued message" disabled={locked}
            onClick={() => turn.change({ queued: queued.filter((_, j) => j !== i) })}><X /></Button>
        </div>
      </div>)}
    </div>}
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {turn.id && text.trim().length + 2 > budget && <p className="text-muted-foreground">This would exceed the 1,500 character question limit. Queue it for later.</p>}
    <div className="rounded-xl border border-outline-border bg-field-surface focus-within:border-input-focus">
      <Textarea ref={input} aria-label="Follow-up message" dir="auto" placeholder="Add a follow-up…" value={text}
        className="max-h-32 min-h-14 resize-none border-0 bg-transparent shadow-none focus-visible:ring-0"
        maxLength={Math.max(0, Math.min(4000, remaining))} readOnly={pending === -1 || stopping}
        onChange={e => turn.change({ text: e.target.value, error: undefined })} onKeyDown={e => {
          if (e.key !== "Enter" || e.nativeEvent.isComposing || e.shiftKey || e.altKey) return
          e.preventDefault()
          if (e.repeat) return
          if (e.metaKey || e.ctrlKey) {
            if (text.trim() && steer) void turn.steer()
            else if (!text.trim() && available && queued[0] && queued[0].length + 2 <= budget) void turn.steer(0)
          } else queue()
        }} />
      <div className="flex flex-wrap items-center justify-end gap-1 p-1.5">
        {(stop || data?.state === "running" || data?.state === "starting") &&
          <Button size="sm" variant="ghost" className="mr-auto" loading={stopping} onClick={cancel}><Square />Stop</Button>}
        <Button size="sm" variant="outline" title="Add to the next draft (Enter)" disabled={locked || !text.trim()} onClick={queue}>Queue</Button>
        {turn.id && <Button size="sm" disabled={!steer || !text.trim()} loading={pending === -1}
          title={steer ? "Send to the running turn (⌘/Ctrl + Enter)" : "Waiting for the agent to accept live input"}
          onClick={() => void turn.steer()}><CornerDownRight />Steer</Button>}
      </div>
    </div>
    <p className="text-xs leading-4 text-muted-foreground">{turn.id && "Steer updates this turn. "}Queued messages go to your next draft for review.</p>
  </div>
}
