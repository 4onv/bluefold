import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { Metric } from "@/api"
import { loss, time } from "@/lib/words"

export type Point = [step: number, value: number]
const HEIGHT = 264, TOP = 10, BOTTOM = 26, LEFT = 40, RIGHT = 12

/** Round numbers for an axis that starts at zero. */
export function ticks(most: number, about: number, whole = false) {
  if (!(most > 0)) return [0, 1]
  const raw = most / about, unit = 10 ** Math.floor(Math.log10(raw))
  let step = [1, 2, 2.5, 5, 10].map(n => n * unit).find(n => n >= raw)!
  if (whole) step = Math.max(1, Math.round(step))
  const result = []
  for (let n = 0; n <= Math.ceil(most / step - 1e-9); n++) result.push(Number((n * step).toPrecision(12)))
  return result
}

export function useWidth() {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!box.current) return
    const look = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    look.observe(box.current)
    return () => look.disconnect()
  }, [])
  return [box, width] as const
}

export const nearest = (points: Point[], step: number) => points.reduce<Point | null>((best, p) => !best || Math.abs(p[0] - step) < Math.abs(best[0] - step) ? p : best, null)

/** Training loss at every step and practice loss at every check, on one axis. Steps still to come stay empty. */
export function LossChart({ rows, total }: { rows: Metric[]; total: number | null }) {
  const [box, width] = useWidth()
  const [at, setAt] = useState<number | null>(null)
  const [table, setTable] = useState(false)
  const { training, practice, steps, lowest } = useMemo(() => {
    const training = rows.flatMap<Point>(r => r.loss === undefined ? [] : [[r.step, r.loss]])
    const practice = rows.flatMap<Point>(r => r.evalLoss === undefined ? [] : [[r.step, r.evalLoss]])
    const lowest = practice.length > 1 ? practice.reduce((a, b) => b[1] < a[1] ? b : a) : null
    return { training, practice, lowest, steps: [...new Set([...training, ...practice].map(p => p[0]))].sort((a, b) => a - b) }
  }, [rows])

  const lastStep = Math.max(total ?? 0, steps.at(-1) ?? 0, 1)
  const across = ticks(lastStep, width < 480 ? 4 : 8, true).filter(n => n <= lastStep)
  const up = ticks(Math.max(0, ...training.map(p => p[1]), ...practice.map(p => p[1])), 4)
  const inner = Math.max(1, width - LEFT - RIGHT)
  const x = (step: number) => LEFT + step / lastStep * inner
  const y = (value: number) => TOP + (1 - value / up.at(-1)!) * (HEIGHT - TOP - BOTTOM)
  const line = (points: Point[]) => points.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("")

  function point(event: PointerEvent<SVGSVGElement>) {
    const left = event.currentTarget.getBoundingClientRect().left
    const step = (event.clientX - left - LEFT) / inner * lastStep
    setAt(steps.length ? steps.reduce((a, b) => Math.abs(b - step) < Math.abs(a - step) ? b : a) : null)
  }
  function key(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (event.key === "Escape") setAt(null)
    if (!move || !steps.length) return
    event.preventDefault()
    const now = at === null ? steps.length : steps.indexOf(at)
    setAt(steps[Math.min(steps.length - 1, Math.max(0, now + move))])
  }

  const row = at === null ? null : rows.find(r => r.step === at)
  const shownLoss = at === null ? null : nearest(training, at)
  const check = at === null ? null : practice.find(p => p[0] === at) ?? null
  const latest = { training: training.at(-1)?.[1], practice: practice.at(-1)?.[1] }

  return (
    <figure className="min-w-0">
      <figcaption className="mb-2 flex flex-wrap items-center justify-between gap-x-5 gap-y-1 text-xs">
        <span className="flex flex-wrap items-center gap-x-5 gap-y-1">
          <span className="inline-flex items-center gap-1.5"><i aria-hidden="true" className="h-0.5 w-4 rounded-full bg-chart-primary" />Training loss<b className="font-medium tabular-nums">{loss(latest.training)}</b></span>
          <span className="inline-flex items-center gap-1.5"><i aria-hidden="true" className="relative h-0.5 w-4 rounded-full bg-chart-practice"><i className="absolute top-1/2 left-1/2 size-1.5 -translate-1/2 rounded-full bg-chart-practice" /></i>Practice loss<b className="font-medium tabular-nums">{loss(latest.practice)}</b></span>
          {lowest && <span className="text-muted-foreground">Lowest {loss(lowest[1])} at step {lowest[0]}</span>}
        </span>
        <Button size="xs" variant="ghost" aria-pressed={table} onClick={() => setTable(!table)}>{table ? "Chart" : "Table"}</Button>
      </figcaption>
      {table ? (
        <div className="max-h-[264px] overflow-auto">
          <Table>
            <TableHeader><TableRow><TableHead>Step</TableHead><TableHead className="text-right">Training loss</TableHead><TableHead className="text-right">Practice loss</TableHead><TableHead className="text-right">After</TableHead></TableRow></TableHeader>
            <TableBody>{rows.map(r => (
              <TableRow key={r.step}><TableCell className="tabular-nums">{r.step}</TableCell><TableCell className="text-right tabular-nums">{r.loss?.toPrecision(4) ?? ""}</TableCell><TableCell className="text-right tabular-nums">{r.evalLoss?.toPrecision(4) ?? ""}</TableCell><TableCell className="text-right tabular-nums">{r.seconds === undefined ? "" : time(r.seconds)}</TableCell></TableRow>
            ))}</TableBody>
          </Table>
        </div>
      ) : (
        <div ref={box} className="relative h-[264px] min-w-0">
          {width > 0 && (
            <svg
              width={width} height={HEIGHT} tabIndex={0} role="img" className="block touch-pan-y rounded-md focus-ring"
              aria-label={`Loss by step. Training loss is now ${loss(latest.training)}, practice loss ${loss(latest.practice)}. Use the arrow keys to read single steps, or open the table.`}
              onPointerMove={point} onPointerLeave={() => setAt(null)} onKeyDown={key} onBlur={() => setAt(null)}
            >
              {up.map(n => (
                <g key={n}>
                  <line x1={LEFT} x2={width - RIGHT} y1={y(n)} y2={y(n)} className="stroke-gray-alpha-150" strokeWidth={1} shapeRendering="crispEdges" />
                  <text x={LEFT - 8} y={y(n)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-2xs tabular-nums">{n}</text>
                </g>
              ))}
              {across.map(n => <text key={n} x={x(n)} y={HEIGHT - 8} textAnchor={n === 0 ? "start" : x(n) > width - 30 ? "end" : "middle"} className="fill-muted-foreground text-2xs tabular-nums">{n === 0 ? "step 0" : n.toLocaleString("en")}</text>)}
              {at !== null && <line x1={x(at)} x2={x(at)} y1={TOP} y2={HEIGHT - BOTTOM} className="stroke-gray-alpha-400" strokeWidth={1} shapeRendering="crispEdges" />}
              <path d={line(training)} fill="none" className="stroke-chart-primary" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              <path d={line(practice)} fill="none" className="stroke-chart-practice" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              {practice.length < 40 && practice.map(p => <circle key={p[0]} cx={x(p[0])} cy={y(p[1])} r={3.5} className="fill-chart-practice stroke-card" strokeWidth={1.5} />)}
              {shownLoss && shownLoss[0] === at && <circle cx={x(shownLoss[0])} cy={y(shownLoss[1])} r={4.5} className="fill-chart-primary stroke-card" strokeWidth={2} />}
              {check && <circle cx={x(check[0])} cy={y(check[1])} r={5} className="fill-chart-practice stroke-card" strokeWidth={2} />}
            </svg>
          )}
          {at !== null && (
            <div className="pointer-events-none absolute top-3 z-1 grid min-w-36 gap-1 rounded-lg bg-popover px-2.5 py-2 text-xs shadow-popover" style={x(at) > width / 2 ? { right: width - x(at) + 10 } : { left: x(at) + 10 }}>
              <span className="text-muted-foreground tabular-nums">Step {at}{row?.seconds !== undefined && `, after ${time(row.seconds)}`}</span>
              {shownLoss?.[0] === at && <span className="flex items-center justify-between gap-4"><span className="inline-flex items-center gap-1.5"><i className="h-0.5 w-3 rounded-full bg-chart-primary" />Training</span><b className="font-medium tabular-nums">{loss(shownLoss[1])}</b></span>}
              {check && <span className="flex items-center justify-between gap-4"><span className="inline-flex items-center gap-1.5"><i className="h-0.5 w-3 rounded-full bg-chart-practice" />Practice</span><b className="font-medium tabular-nums">{loss(check[1])}</b></span>}
            </div>
          )}
        </div>
      )}
    </figure>
  )
}
