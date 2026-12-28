import { useLayoutEffect, useMemo, useRef, useState } from "react"
import { GitBranch, Network, Timer } from "lucide-react"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { cn } from "@/lib/utils"
import { elapsed, type Snapshot } from "@/parts/trace"
import { StepStatus, Timeline } from "@/parts/trace-timeline"

type View = "calls" | "workflow" | "timing"
type Point = { x: number; y: number }
type Node = Point & { id: string; label: string; visits: number[]; columns: number }
type Edge = { from: string; to: string }

const column = 196, columnGap = 16, rowHeight = 96, halfHeight = 30

// Use the recorded parent, never neighboring timestamps, to connect operations.
// A workflow has its own edges and a node can have zero, one or many visits.
function diagram(trace: Snapshot, workflow: boolean, start: number) {
  const nodes = new Map<string, Node>()
  const edges: Edge[] = []
  const graph = workflow && trace.workflow
  if (graph) {
    for (const { id, label } of graph.nodes) nodes.set(id, { id, label, visits: [], x: 0, y: 0, columns: 1 })
    trace.events.forEach((_, i) => nodes.get(graph.steps[i])?.visits.push(i))
    for (const edge of graph.edges) if (nodes.has(edge.from) && nodes.has(edge.to)) edges.push(edge)
  } else {
    trace.events.slice(start, start + 100).forEach((event, offset) => {
      const i = start + offset, id = String(i)
      nodes.set(id, { id, label: event.alias || event.label, visits: [i], x: 0, y: 0, columns: 1 })
      if (event.parent != null && event.parent >= start && event.parent < start + 100 && trace.events[event.parent]) {
        edges.push({ from: String(event.parent), to: id })
      }
    })
  }

  // Layer by distance from an entry. Mark each vertex once, including on cycles.
  const targets = new Set(edges.map(e => e.to))
  const outgoing = new Map<string, Node[]>()
  for (const { from, to } of edges) {
    if (!outgoing.has(from)) outgoing.set(from, [])
    outgoing.get(from)!.push(nodes.get(to)!)
  }
  const ordered = [...nodes.values()]
  const queue = ordered.filter(n => !targets.has(n.id))
  const seen = new Set(queue)
  const ranks: Node[][] = []
  for (let i = 0; i < ordered.length; i++) {
    if (i === queue.length) {
      const seed = ordered.find(node => !seen.has(node))!
      seen.add(seed)
      queue.push(seed)
    }
    const node = queue[i]
    const row = ranks[node.y] ??= []
    row.push(node)
    for (const next of outgoing.get(node.id) ?? []) {
      if (seen.has(next)) continue
      next.y = node.y + 1
      queue.push(next)
      seen.add(next)
    }
  }
  const width = Math.max(1, ...ranks.map(row => row.length)) * column
  ranks.forEach(row => row.forEach((n, col) => {
    n.columns = row.length
    n.x = (col + 0.5) * width / row.length
    n.y = (n.y + 0.5) * rowHeight
  }))
  return { nodes, edges, width, height: ranks.length * rowHeight }
}

function connector(a: Node, b: Node) {
  const x = a.x, y = a.y, u = b.x, v = b.y
  const tip = v - halfHeight - 4
  const arrow = " m-4,-4 l4,4 4,-4"
  if (v > y) {
    const mid = (y + v) / 2
    return `M${x},${y + halfHeight} C${x},${mid} ${u},${mid} ${u},${tip}${arrow}`
  }
  // Leave the side of the node for back edges, same-level edges and loops.
  return `M${x},${y} h${column / 2 - 2} V${tip - 8} H${u} V${tip}${arrow}`
}

type ChartProps = {
  trace: Snapshot; workflow: boolean; index: number; select: (n: number) => void
}
function Chart({ trace, workflow, index, select }: ChartProps) {
  const start = workflow ? 0 : Math.floor(index / 100) * 100
  const { nodes, edges, width, height } = useMemo(() => diagram(trace, workflow, start), [trace, workflow, start])
  const viewport = useRef<HTMLDivElement>(null)
  // A model or tool can be nested within a compiled node. Highlight that
  // invocation without pretending the nested span was a separate graph node.
  let visit = index
  if (workflow) {
    while (!trace.workflow?.steps[visit] && trace.events[visit]?.parent != null) visit = trace.events[visit].parent!
  }
  const selected = workflow ? trace.workflow?.steps[visit] : String(index)
  useLayoutEffect(() => {
    const box = viewport.current
    const el = box?.querySelector<HTMLElement>('[aria-pressed="true"]')
    if (!box || !el) return
    const reveal = () => {
      const bounds = box.getBoundingClientRect(), target = el.getBoundingClientRect()
      if (target.left < bounds.left || target.right > bounds.right) box.scrollLeft += (target.left + target.right - bounds.left - bounds.right) / 2
      if (target.top < bounds.top || target.bottom > bounds.bottom) box.scrollTop += (target.top + target.bottom - bounds.top - bounds.bottom) / 2
    }
    reveal()
    const observer = new ResizeObserver(reveal)
    observer.observe(box)
    return () => observer.disconnect()
  }, [selected, width, height, workflow])
  return <div ref={viewport} className="max-h-96 min-w-0 overflow-auto">
    <div className="relative mx-auto max-w-full" style={{ width: width / 16 + "rem", minWidth: width / column * 9 + "rem", height: height / 16 + "rem" }}>
      <svg className="absolute inset-0 size-full text-muted-foreground" aria-hidden preserveAspectRatio="none" viewBox={`0 0 ${width} ${height}`}>
        {edges.map(({ from, to }, i) => {
          const a = nodes.get(from)!, b = nodes.get(to)!
          const active = selected === to || selected === from
          return <path key={i} d={connector(a, b)} fill="none" stroke="currentColor" strokeWidth={active ? 1.8 : 1.25}
            className={active ? "text-chart-4" : "opacity-60"} strokeDasharray={workflow && (!a.visits.length || !b.visits.length) ? "4 3" : undefined} />
        })}
      </svg>
      {[...nodes.values()].map(node => {
        const { id, label, visits } = node
        const active = selected === id
        const step = active ? visit : visits.at(-1)
        const e = step == null ? undefined : trace.events[step]
        // Put HTTP failures on the status line so a long operation name never hides the code.
        const http = e?.status === "error" && label.match(/^(.+) · HTTP (\d{3})$/)
        // Workflows can have lateral edges. A call tree can use extra space on sparse rows.
        const nodeWidth = (column - columnGap) / (workflow ? width : column * node.columns)
        const next = step === index ? visits[(visits.indexOf(index) + 1) % visits.length] : step
        return <button key={id} type="button" disabled={!e} aria-pressed={active}
          title={visits.length > 1 ? label + " · Click to cycle through visits" : label}
          onClick={() => { if (next != null) select(next) }}
          style={{ top: (node.y - halfHeight) / 16 + "rem", height: halfHeight / 8 + "rem",
            left: node.x / width * 100 + "%", width: nodeWidth * 100 + "%", maxWidth: "11rem" }}
          className={cn("absolute grid -translate-x-1/2 content-center gap-1 rounded-md border border-outline-border bg-background px-1.5 text-left text-xm focus-ring transition-colors enabled:hover:border-outline-border-hover",
            !e && "border-dashed bg-surface text-muted-foreground",
            e?.status === "error" && "border-destructive/25 bg-[color-mix(in_srgb,var(--destructive)_4%,var(--background))]",
            e?.running && "border-chart-4 bg-chart-primary-fill",
            active && "border-action-ink bg-[color-mix(in_srgb,var(--action-ink)_5%,var(--background))] enabled:hover:border-action-ink")}>
          <span className="flex min-w-0 items-center gap-0.5 font-medium">
            <span className="truncate">{http ? http[1] : label}</span>
            {step != null && <span className="ml-auto font-mono text-2xs text-muted-foreground">#{step + 1}</span>}
          </span>
          <span className="flex min-w-0 items-center justify-between gap-1 text-xs text-muted-foreground tabular-nums">
            {e ? <>
              {http && !e.running ? <span className="shrink-0 font-medium text-destructive"><span className="sr-only">Error </span>HTTP {http[2]}</span> : <StepStatus event={e} />}
              <span className="truncate">{visits.length > 1 ? visits.length + " visits" : elapsed(e.durationMs)}</span>
            </> : label === "Start" || label === "End" ? "Boundary" : "Not observed"}
          </span>
        </button>
      })}
    </div>
  </div>
}

/** The diagram, timing rows and evidence links share one execution cursor. */
export function AgentMap({ trace, live = false, focus }: { trace: Snapshot; live?: boolean; focus?: { index: number } }) {
  const [choice, setChoice] = useState<View>()
  const linked = trace.events.some(e => e.parent != null)
  const graph = trace.workflow
  const available = graph && graph.nodes.length > 0
  const view = choice === "workflow" && !available ? "calls" : choice ?? (linked || available || live ? "calls" : "timing")
  const modes = <SegmentedControl aria-label="Trace view" value={view} onValueChange={v => setChoice(v as View)}>
    <SegmentedControlItem className="px-2" value="calls"><Network />Calls</SegmentedControlItem>
    {available && <SegmentedControlItem className="px-2" value="workflow"><GitBranch />Workflow</SegmentedControlItem>}
    <SegmentedControlItem className="px-2" value="timing"><Timer />Timing</SegmentedControlItem>
  </SegmentedControl>
  const description = view === "workflow" ? "Possible paths. Recorded visits appear on the nodes." :
    view === "timing" ? undefined : !linked ? "No parent links recorded. Steps are shown separately." :
    trace.events.length > 100 ? "Parent links within each group of 100 steps." : undefined
  return <Timeline trace={trace} live={live} focus={focus} modes={modes} description={description}
    chart={view === "timing" ? undefined : (index, select) =>
      <Chart key={view} trace={trace} workflow={view === "workflow"} index={index} select={select} />} />
}
