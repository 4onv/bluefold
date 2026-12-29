import { useMemo, useState, type KeyboardEvent, type PointerEvent } from "react"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { nearest, ticks, useWidth, type Point } from "@/parts/chart"

const HEIGHT = 184, TOP = 8, BOTTOM = 24, LEFT = 52, RIGHT = 10

/** 0.00002 is 2e-5, 1200000 is 1.2e6, everything between is written out. */
export const short = (n: number) => n !== 0 && (Math.abs(n) < 0.001 || Math.abs(n) >= 1e6) ? Number(n.toPrecision(3)).toExponential().replace("e+", "e") : Number(n.toPrecision(4)).toLocaleString("en", { maximumFractionDigits: 6 })

/** Round numbers around everything there is. These can be any numbers, so the axis does not have to start at zero. */
function between(low: number, high: number) {
  if (low === high) { const more = Math.abs(low) * 0.1 || 1; low -= more; high += more }
  const raw = (high - low) / 4, unit = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(n => n * unit).find(n => n >= raw)!
  const first = Math.floor(low / step + 1e-9), last = Math.ceil(high / step - 1e-9)
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toPrecision(12)))
}

/** One number, one line for each run. The runs keep their colours in every chart of the page. */
export function LinesChart({ name, runs, low: marker, exactSteps = false }: { name: string; exactSteps?: boolean; low?: { step: number; value: number; colour: string }; runs: { name: string; colour: string; points: Point[] }[] }) {
  const [box, width] = useWidth()
  const [at, setAt] = useState<number | null>(null)
  const [table, setTable] = useState(false)
  const { steps, last, up } = useMemo(() => {
    const all = runs.flatMap(r => r.points), values = all.map(p => p[1])
    return { steps: [...new Set(all.map(p => p[0]))].sort((a, b) => a - b), last: Math.max(1, ...all.map(p => p[0])), up: values.length ? between(Math.min(...values), Math.max(...values)) : [0, 1] }
  }, [runs])

  const inner = Math.max(1, width - LEFT - RIGHT), low = up[0], high = up.at(-1)!
  const x = (step: number) => LEFT + step / last * inner
  const y = (value: number) => TOP + (1 - (value - low) / (high - low)) * (HEIGHT - TOP - BOTTOM)
  const across = ticks(last, 4, true).filter(n => n <= last)

  function point(event: PointerEvent<SVGSVGElement>) {
    const step = (event.clientX - event.currentTarget.getBoundingClientRect().left - LEFT) / inner * last
    setAt(steps.length ? steps.reduce((a, b) => Math.abs(b - step) < Math.abs(a - step) ? b : a) : null)
  }
  function key(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (event.key === "Escape") setAt(null)
    if (!move || !steps.length) return
    event.preventDefault()
    setAt(steps[Math.min(steps.length - 1, Math.max(0, (at === null ? steps.length : steps.indexOf(at)) + move))])
  }
  const said = at === null ? [] : runs.flatMap(r => { const p = exactSteps ? r.points.find(([step]) => step === at) : nearest(r.points, at); return p ? [{ ...r, p }] : [] })

  return (
    <figure className="min-w-0 rounded-(--radius-panel) border border-border bg-card p-3">
      <figcaption className="mb-1 flex min-w-0 items-center justify-between gap-3 text-sm">
        <span className="min-w-0 truncate font-medium" title={name}>{name}</span>
        <span className="flex shrink-0 items-center gap-2">
          {runs.length === 1 && runs[0].points.length > 0 && <span className="tabular-nums">{short(runs[0].points.at(-1)![1])}</span>}
          <Button size="xs" variant="ghost" aria-pressed={table} aria-label={`${table ? "Chart" : "Table"} of ${name}`} onClick={() => setTable(!table)}>{table ? "Chart" : "Table"}</Button>
        </span>
      </figcaption>
      {runs.length > 1 && <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {runs.map(r => <li key={r.name} className="flex min-w-0 items-center gap-1.5">
          <span className="h-0.5 w-3 shrink-0" style={{ background: r.colour }} /><span className="truncate">{r.name}</span>
        </li>)}
      </ul>}
      {table ? (
        <div className="h-[184px] overflow-auto">
          <Table>
            <TableHeader><TableRow><TableHead>Step</TableHead>{runs.map(r => <TableHead key={r.name} className="text-right">{r.name}</TableHead>)}</TableRow></TableHeader>
            <TableBody>{steps.map(s => <TableRow key={s}><TableCell className="tabular-nums">{s.toLocaleString("en")}</TableCell>{runs.map(r => <TableCell key={r.name} className="text-right tabular-nums">{r.points.find(p => p[0] === s)?.[1].toPrecision(4) ?? ""}</TableCell>)}</TableRow>)}</TableBody>
          </Table>
        </div>
      ) : (
        <div ref={box} className="relative h-[184px] min-w-0">
          {width > 0 && (
            <svg width={width} height={HEIGHT} tabIndex={0} role="img" className="block max-w-full touch-pan-y rounded-md focus-ring" onPointerMove={point} onPointerLeave={() => setAt(null)} onKeyDown={key} onBlur={() => setAt(null)}
              aria-label={`${name} by step. ${runs.map(r => `${r.name}: ${r.points.length ? short(r.points.at(-1)![1]) : "nothing"}`).join(", ")}. Use the arrow keys to read single steps, or open the table.`}>
              {up.map(n => (
                <g key={n}>
                  <line x1={LEFT} x2={width - RIGHT} y1={y(n)} y2={y(n)} className="stroke-gray-alpha-150" strokeWidth={1} shapeRendering="crispEdges" />
                  <text x={LEFT - 8} y={y(n)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-2xs tabular-nums">{short(n)}</text>
                </g>
              ))}
              {across.map(n => <text key={n} x={x(n)} y={HEIGHT - 6} textAnchor={n === 0 ? "start" : x(n) > width - 30 ? "end" : "middle"} className="fill-muted-foreground text-2xs tabular-nums">{n === 0 ? "step 0" : n.toLocaleString("en")}</text>)}
              {at !== null && <line x1={x(at)} x2={x(at)} y1={TOP} y2={HEIGHT - BOTTOM} className="stroke-gray-alpha-400" strokeWidth={1} shapeRendering="crispEdges" />}
              {runs.map(r => r.points.length === 1
                ? <circle key={r.name} cx={x(r.points[0][0])} cy={y(r.points[0][1])} r={3.5} fill={r.colour} />
                : <path key={r.name} d={r.points.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("")} fill="none" stroke={r.colour} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />)}
              {marker && at === null && <g>
                <line x1={x(marker.step)} x2={x(marker.step)} y1={TOP} y2={y(marker.value)} stroke={marker.colour} strokeDasharray="3 4" />
                <circle cx={x(marker.step)} cy={y(marker.value)} r="4.5" className="stroke-card" strokeWidth={2} fill={marker.colour} />
                <text x={x(marker.step) + (marker.step > last / 2 ? -6 : 6)} y={TOP + 10} textAnchor={marker.step > last / 2 ? "end" : "start"} className="text-2xs fill-foreground">Low · step {marker.step}</text>
              </g>}
              {said.map(r => <circle key={r.name} cx={x(r.p[0])} cy={y(r.p[1])} r={4} fill={r.colour} className="stroke-card" strokeWidth={2} />)}
            </svg>
          )}
          {at !== null && (
            <div className="pointer-events-none absolute top-2 z-1 grid max-w-[70%] min-w-32 gap-1 rounded-lg bg-popover px-2.5 py-2 text-xs shadow-popover" style={x(at) > width / 2 ? { right: width - x(at) + 10 } : { left: x(at) + 10 }}>
              <span className="text-muted-foreground tabular-nums">Step {at.toLocaleString("en")}</span>
              {said.map(r => <span key={r.name} className="flex min-w-0 items-center justify-between gap-4"><span className="inline-flex min-w-0 items-center gap-1.5"><i className="h-0.5 w-3 shrink-0 rounded-full" style={{ background: r.colour }} /><span className="truncate">{r.name}</span></span><b className="font-medium tabular-nums">{short(r.p[1])}</b></span>)}
            </div>
          )}
        </div>
      )}
    </figure>
  )
}
