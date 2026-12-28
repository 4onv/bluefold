import { ChevronRight } from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { changeKinds, taskOutcome, type Finding, type Trace } from "@/parts/trace"
import { at } from "@/route"

type Props = {
  trace: Trace
  selected?: Finding
  jump?: (index: number) => void
}

// Diagnose links into the timeline. Beside the timeline, keep one check open at a time.
export function LocalChecks({ trace, selected, jump }: Props) {
  return <div className="grid min-w-0 gap-2 text-xm [overflow-wrap:anywhere]">
    {trace.answerOnly && <p className="text-muted-foreground">Answer only. Import a trace to inspect the steps.</p>}
    {!trace.findings.length && <p>{trace.answerOnly ? "No issues found in the recorded answer." : "No issues found in the recorded steps."} {taskOutcome(trace) === "unknown" && "The task is still unverified."}</p>}
    {!!trace.findings.length && <ul className={cn("min-w-0", !jump && "divide-y divide-border")}>
      {trace.findings.map((finding, index) => {
        const { code, title, detail, nextCheck, steps, kind } = finding
        const active = selected === finding
        const expandable = !jump && trace.findings.length > 1
        const plan = !jump && !trace.changeKind
        const body = <div className={cn("grid gap-1.5", expandable && "mt-2")}>
          {!expandable && <h3 className="font-medium">{title}</h3>}
          <p>{detail}</p>
          <p className="text-muted-foreground">{nextCheck}</p>
          {(!!steps.length || plan) && <div className="flex flex-wrap items-center gap-1.5">
            {steps.map(i => jump
              ? <Button variant="secondary" size="xs" key={i} title={trace.events[i]?.label} onClick={() => jump(i)}>Step {i + 1}</Button>
              : <Button variant="secondary" size="xs" key={i} asChild>
                <a title={trace.events[i]?.label} href={at("eval", trace.id, "finding", code, String(i + 1))}>Step {i + 1}</a>
              </Button>)}
            {plan && <a className="rounded-sm text-xs underline underline-offset-2 focus-ring" href={at("eval", trace.id, "plan", kind)}>Plan a change · {changeKinds[kind]}</a>}
          </div>}
        </div>
        return <li key={code} aria-current={active ? "true" : undefined} className={cn("first:pt-0 last:pb-0", jump && !active ? "py-1.5" : "py-2.5")}>
          {jump && !active
            ? <a className="flex items-center justify-between gap-2 rounded-sm text-muted-foreground focus-ring hover:text-foreground" href={at("eval", trace.id, "finding", code)}>
              {title}<ChevronRight aria-hidden className="size-3.5 shrink-0" /></a>
            : expandable ? <details open={index === 0}>
              <summary className="w-fit cursor-pointer rounded-sm font-medium focus-ring">{title}</summary>
              {body}
            </details> : body}
        </li>
      })}
    </ul>}
  </div>
}
