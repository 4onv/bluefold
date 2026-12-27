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
    {trace.answerOnly && <p className="text-muted-foreground">Only the answer is available. Import a trace to inspect the steps.</p>}
    {!trace.findings.length && <p>No issues found in the recorded steps. {taskOutcome(trace) === "unknown" && "The task is still unverified."}</p>}
    {!!trace.findings.length && <ul className="min-w-0 divide-y divide-border">
      {trace.findings.map(finding => {
        const { code, title, detail, nextCheck, steps, kind } = finding
        const active = selected === finding
        return <li key={code} aria-current={active ? "true" : undefined} className="py-2.5 first:pt-0 last:pb-0">
          {jump && !active
            ? <a className="flex items-center justify-between gap-2 rounded-sm text-muted-foreground focus-ring hover:text-foreground" href={at("eval", trace.id, "finding", code)}>
              {title}<ChevronRight aria-hidden className="size-3.5 shrink-0" /></a>
            : <div className={cn("grid gap-1.5", active && "border-l-2 border-muted-foreground pl-2.5")}>
              <h3 className="font-medium">{title}</h3>
              <p>{detail}</p>
              <p className="text-muted-foreground">{nextCheck}</p>
              {!!steps.length && <div className="flex flex-wrap gap-1.5">
                {steps.map(i => jump
                  ? <Button variant="secondary" size="xs" key={i} title={trace.events[i]?.label} onClick={() => jump(i)}>Step {i + 1}</Button>
                  : <Button variant="secondary" size="xs" key={i} asChild>
                    <a title={trace.events[i]?.label} href={at("eval", trace.id, "finding", code, String(i + 1))}>Step {i + 1}</a>
                  </Button>)}
              </div>}
              {!jump && !trace.changeKind && <a className="w-fit rounded-sm text-xs underline underline-offset-2 focus-ring" href={at("eval", trace.id, "plan", kind)}>Plan a change · {changeKinds[kind]}</a>}
            </div>}
        </li>
      })}
    </ul>}
  </div>
}
