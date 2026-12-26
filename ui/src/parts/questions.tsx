import { useMemo, useState } from "react"
import type { Answer } from "@/api"
import { cn } from "@/lib/utils"

export const asText = (value: unknown): string => typeof value === "string" ? value : Array.isArray(value) ? value.map(m => m?.content ?? "").join("\n") : JSON.stringify(value)

type Kind = "fixed" | "right" | "wrong" | "broken"
const kinds: Record<Kind, { text: string; cell: string }> = {
  fixed: { text: "now right", cell: "bg-chart-success" },
  right: { text: "right both times", cell: "bg-gray-alpha-400" },
  wrong: { text: "wrong both times", cell: "border border-gray-alpha-300" },
  broken: { text: "now wrong", cell: "bg-chart-error [clip-path:polygon(20%_0,50%_30%,80%_0,100%_20%,70%_50%,100%_80%,80%_100%,50%_70%,20%_100%,0_80%,30%_50%,0_20%)]" },
}
const order: Kind[] = ["fixed", "right", "wrong", "broken"]

/** Every question once: what the training fixed, what it broke, and what stayed the same. */
export function QuestionGrid({ before, after }: { before: Answer[]; after: Answer[] }) {
  const [over, setOver] = useState<number | null>(null)
  const cells = useMemo(() => {
    const old = new Map(before.map(a => [a.id, a]))
    return after.flatMap(a => {
      const b = old.get(a.id)
      return b ? [{ id: a.id, question: asText(a.question), before: b.response, after: a.response, kind: (a.matches ? b.matches ? "right" : "fixed" : b.matches ? "broken" : "wrong") as Kind }] : []
    }).sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
  }, [before, after])
  const counts = Object.fromEntries(order.map(k => [k, cells.filter(c => c.kind === k).length])) as Record<Kind, number>
  const small = cells.length > 300
  const shown = over === null ? null : cells[over]

  return (
    <div>
      <div role="img" aria-label={order.map(k => `${counts[k]} ${kinds[k].text}`).join(", ")} className={cn("flex flex-wrap", small ? "gap-0.5" : "gap-1")} onPointerLeave={() => setOver(null)}>
        {cells.map((c, i) => <i key={c.id} onPointerEnter={() => setOver(i)} className={cn("block", small ? "size-2 rounded-[2px]" : "size-4 rounded-[4px]", kinds[c.kind].cell, over === i && "outline-[1.5px] outline-offset-1 outline-foreground")} />)}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs">
        {order.map(k => <li key={k} className={cn("inline-flex items-center gap-1.5", !counts[k] && "text-muted-foreground")}><i aria-hidden="true" className={cn("size-2.5 rounded-[3px]", kinds[k].cell)} /><b className="font-medium tabular-nums">{counts[k]}</b> {kinds[k].text}</li>)}
      </ul>
      <p aria-hidden="true" className="mt-2 min-h-8 text-xs text-muted-foreground">
        {!shown && <span className="pointer-coarse:hidden">Point at a square to read its question.</span>}
        {shown && <><span className="line-clamp-1">{shown.question}</span><span className="line-clamp-1">Before: {shown.before || "nothing"}. After: {shown.after || "nothing"}.</span></>}
      </p>
    </div>
  )
}
