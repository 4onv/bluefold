import { CircleCheck, RefreshCw, TriangleAlert } from "lucide-react"
import type { DataReview, Distribution } from "./training-distribution"
import type { Part } from "@/api"
import { Button } from "@/components/ui/button"
import { count } from "@/lib/words"

type Stats = { valid: number; unique: number; duplicates: number; promptP95: number; answerP95: number; topAnswerShare: number | null }
type Issue = { split: Part; code: string; severity: "error" | "warning"; message: string; count: number; rows: number[] }
export type DataAudit = {
  ready: boolean; stamp: string | null; method: "sft" | "dpo" | null; rows: Record<Part, number>
  distribution?: Distribution; dataReview?: DataReview
  stats: Record<"train" | "practice", Stats>; issues: Issue[]
}

const labels = { train: "Training", practice: "Practice", test: "Test" }

export function TrainingAudit({ data, refresh }: { data: DataAudit; refresh: () => void }) {
  const errors = data.issues.filter(i => i.severity === "error").length
  const warnings = data.issues.length - errors
  return <section className="grid min-w-0 gap-2 border-t border-border pt-3 text-xm" aria-label="Data check">
    <div className="flex flex-wrap items-center justify-between gap-1">
      <h3 className="flex items-center gap-1.5 font-medium" role="status">
        {data.ready ? <CircleCheck className="size-3.5" /> : <TriangleAlert className="size-3.5 text-destructive" />}
        {data.ready ? "Data ready" : count(errors, "issue") + " to fix"}
        {warnings > 0 && <span className="font-normal text-muted-foreground">· {count(warnings, "warning")}</span>}
      </h3>
      <Button variant="ghost" size="xs" onClick={refresh}><RefreshCw />Check again</Button>
    </div>
    {data.issues.length > 0 && <ul className="grid gap-1.5 text-pretty">
      {data.issues.map(issue => <li className={issue.severity === "error" ? "text-destructive" : "text-muted-foreground"} key={issue.split + issue.code}>
        <span className="font-medium">{labels[issue.split]}{issue.rows.length > 0 && " · Row" + (issue.rows.length > 1 ? "s " : " ") + issue.rows.join(", ") + (issue.count > issue.rows.length ? "… (" + issue.count + " total)" : "")}</span>
        {" · "}{issue.message}
      </li>)}
    </ul>}
    <details className="text-xs text-muted-foreground">
      <summary className="w-fit cursor-pointer rounded-sm text-foreground focus-ring">Prompt and answer statistics</summary>
      {(["train", "practice"] as const).map(part => {
        const s = data.stats[part]
        return <div className="mt-2 grid gap-0.5 tabular-nums" key={part}>
          <p><b className="font-medium text-foreground">{labels[part]}</b> · {s.unique} unique prompts · {count(s.duplicates, "repeat")}</p>
          {s.valid > 0 && <p>95th percentile · Prompt {s.promptP95} chars · {data.method === "dpo" ? "Chosen" : "Answer"} {s.answerP95} chars
            {s.topAnswerShare != null && " · Most common answer " + (100 * s.topAnswerShare).toFixed(1) + "%"}</p>}
        </div>
      })}
      <p className="mt-2">Lengths use characters. Token counts depend on the model. Test answers stay hidden.</p>
    </details>
  </section>
}
