import { useState, type ReactNode } from "react"
import { ChartNoAxesCombined } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { cn } from "@/lib/utils"
import { count } from "@/lib/words"

type Choice = {
  key: string
  label: string
  group: string
  source?: string
  phase?: "train" | "validate"
  value?: string
}

type Props<T extends Choice> = {
  title: string
  description: string
  items: T[]
  children: (item: T) => ReactNode
}

const phases = { all: "All", train: "Training", validate: "Validation" }

function Browse<T extends Choice>({ items, children }: Pick<Props<T>, "items" | "children">) {
  const [text, setText] = useState("")
  const [phase, setPhase] = useState("all")
  const [key, select] = useState<string>()
  const query = text.trim().toLowerCase()
  const matches = items.filter(m => (phase === "all" || m.phase === phase) &&
    [m.label, m.group, m.source, m.key].some(s => s?.toLowerCase().includes(query)))
  const current = matches.find(m => m.key === key) ?? matches[0]
  const groups = [...new Set(matches.map(m => m.group))]
  return <div className="grid min-w-0 grid-cols-1 gap-4 text-xm md:grid-cols-[16rem_minmax(0,1fr)] md:gap-6">
    <div className="grid min-w-0 content-start gap-2.5">
      <Input type="search" aria-label="Find a metric" placeholder="Find a metric or log field" size="sm" value={text} onChange={e => setText(e.target.value)} />
      {items.some(m => m.phase) && <SegmentedControl aria-label="Metric phase" value={phase} onValueChange={setPhase} className="w-full">
        {Object.entries(phases).map(([id, name]) => <SegmentedControlItem key={id} value={id}
          disabled={id !== "all" && !items.some(m => m.phase === id)} className="flex-1 px-1.5 text-xs">{name}</SegmentedControlItem>)}
      </SegmentedControl>}
      <div aria-label="Available metrics" role="group" className="max-h-40 min-w-0 overflow-y-auto overscroll-contain pb-1 pr-1 md:h-80 md:max-h-80">
        {groups.map(group => <div key={group} className="mb-2 grid min-w-0 gap-0.5 last:mb-0">
          <div className="bg-background px-2 py-1 text-xs font-medium text-muted-foreground">{group}</div>
          {matches.filter(m => m.group === group).map(m => <button type="button" key={m.key}
            aria-label={(m.phase ? phases[m.phase] + " · " : "") + m.label} aria-pressed={m === current}
            onClick={event => { select(m.key); event.currentTarget.scrollIntoView({ block: "nearest" }) }} title={m.source}
            className={cn("flex min-w-0 scroll-my-3 items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left focus-ring hover:bg-control-hover",
              m === current && "bg-chart-primary-fill font-medium text-action-ink")}>
            <span className="min-w-0 [overflow-wrap:anywhere]">{m.label}
              {m.phase && <span className="block text-xs font-normal text-muted-foreground">{phases[m.phase]}</span>}
            </span>
            {m.value != null && <span className="shrink-0 text-xs tabular-nums">{m.value}</span>}
          </button>)}
        </div>)}
      </div>
    </div>
    <div className="grid min-w-0 content-start gap-3">
      {current ? children(current) : <div role="status" className="grid gap-3 py-4 text-muted-foreground">
        No matching metrics.
        <Button size="sm" variant="outline" className="justify-self-start" onClick={() => { setText(""); setPhase("all") }}>Clear filters</Button>
      </div>}
    </div>
  </div>
}

export function MetricExplorer<T extends Choice>({ title, description, items, children }: Props<T>) {
  if (!items.length) return null
  return <Dialog>
    <DialogTrigger asChild>
      <Button size="sm" variant="outline"><ChartNoAxesCombined />Explore metrics</Button>
    </DialogTrigger>
    <DialogContent className="gap-4 p-4 sm:max-w-4xl sm:p-6">
      <DialogHeader className="min-w-0 pr-6">
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{count(items.length, "metric")} · {description}</DialogDescription>
      </DialogHeader>
      <Browse items={items}>{children}</Browse>
    </DialogContent>
  </Dialog>
}
