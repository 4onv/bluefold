import { useState, type ReactNode } from "react"
import { CircleAlert, ExternalLink } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { call, ended, type Problem, type RunState, type Task } from "@/api"
import { cn } from "@/lib/utils"
import { count, size } from "@/lib/words"

const states: Record<RunState, { text: string; look: "secondary" | "success" | "warning" | "danger"; dot: string }> = {
  ready: { text: "Not started", look: "secondary", dot: "bg-gray-alpha-450" },
  waiting: { text: "Waiting", look: "secondary", dot: "bg-gray-alpha-450" },
  running: { text: "Training", look: "secondary", dot: "bg-chart-primary motion-safe:animate-pulse" },
  stalled: { text: "Stalled", look: "warning", dot: "bg-warning" },
  finished: { text: "Finished", look: "success", dot: "bg-success" },
  failed: { text: "Failed", look: "danger", dot: "bg-destructive" },
  stopped: { text: "Stopped", look: "secondary", dot: "bg-gray-alpha-450" },
  unknown: { text: "Unknown", look: "secondary", dot: "bg-gray-alpha-450" },
}

/** `kept`: only its numbers are here, brought from the log of another tool. */
export function RunBadge({ state, kept }: { state: RunState; kept?: boolean }) {
  const s = kept ? { ...states.unknown, text: "Kept" } : states[state]
  return <Badge variant={s.look}><span aria-hidden="true" className={cn("size-1.5 rounded-full", s.dot)} />{s.text}</Badge>
}

/** What went wrong, in one sentence. The tool's own words are one click away. */
export function ProblemNote({ problem, className, children }: { problem: Pick<Problem, "message" | "detail" | "link"> | null; className?: string; children?: ReactNode }) {
  const [open, setOpen] = useState(false)
  if (!problem) return null
  return (
    <Alert variant="destructive" className={className}>
      <CircleAlert aria-hidden="true" />
      <AlertTitle>{problem.message}</AlertTitle>
      {(problem.detail || problem.link || children) && (
        <AlertDescription className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-1">
          {children}
          {problem.detail && <button type="button" className="rounded-sm underline underline-offset-2 focus-ring" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide the details" : "Show the details"}</button>}
          {problem.link && <a href={problem.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-sm underline underline-offset-2 focus-ring">Its page<ExternalLink aria-hidden="true" className="size-3.5" /></a>}
          {open && <pre className="max-h-60 w-full overflow-auto font-mono text-xs whitespace-pre-wrap">{problem.detail}</pre>}
        </AlertDescription>
      )}
    </Alert>
  )
}

export function amount(task: Pick<Task, "done" | "total" | "unit">) {
  if (task.done === null || !task.total) return null
  return task.unit === "bytes" ? `${size(task.done)} of ${size(task.total)}` : `${task.done.toLocaleString("en")} of ${count(task.total, task.unit?.replace(/s$/, "") ?? "step")}`
}

/** One thing that is going on, with how far it is and a way to stop it. */
export function TaskLine({ task, onCancel, className }: { task: Task; onCancel?: () => void; className?: string }) {
  const [stopping, setStopping] = useState(false)
  const far = amount(task)
  return (
    <div className={cn("grid gap-2", className)}>
      <div className="flex min-w-0 items-center justify-between gap-3 text-sm">
        <span className="min-w-0 truncate" role="status">{stopping ? "Stopping" : task.reason}</span>
        <span className="flex shrink-0 items-center gap-3">
          {far && <span className="text-xs text-muted-foreground tabular-nums">{far}</span>}
          {onCancel && !ended(task.state) && (
            <Button size="xs" variant="outline" loading={stopping} onClick={() => { setStopping(true); void call("cancel", { id: task.id }).then(onCancel).finally(() => setStopping(false)) }}>Stop</Button>
          )}
        </span>
      </div>
      <Progress aria-label={task.reason} value={task.done !== null && task.total ? task.done : undefined} max={task.total ?? undefined} />
    </div>
  )
}

export function Panel({ title, description, action, children, className }: { title: ReactNode; description?: ReactNode; action?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <section className={cn("min-w-0 rounded-(--radius-panel) border border-border bg-card p-panel", className)}>
      <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-60">
          <h2 className="text-sm font-medium">{title}</h2>
          {description && <p className="mt-0.5 max-w-[72ch] text-sm text-pretty text-muted-foreground">{description}</p>}
        </div>
        {action && <div className="flex flex-wrap items-center gap-2">{action}</div>}
      </div>
      {children && <div className="mt-4 min-w-0 empty:hidden">{children}</div>}
    </section>
  )
}
