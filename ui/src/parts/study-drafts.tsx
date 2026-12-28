import { useState } from "react"
import { Trash2 } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { toast } from "@/components/ui/toast"
import { ago } from "@/lib/words"
import type { SearchLog, StudySource } from "@/parts/research-report"
import { ProblemNote } from "@/parts/state"

type Plan = { topic: string; scope: SearchLog["scope"]; steps: { question: string; query: string }[] }
type Draft = Plan & { sources: StudySource[]; missing: number }
type Row = { id: string; topic: string; createdAt: string }

export function Drafts({ plan, refs, disabled, resume }: {
  plan: Plan; refs: string[]; disabled: boolean; resume: (draft: Draft) => void
}) {
  const list = useCall<Row[]>("research_drafts")
  const [pending, setPending] = useState<{ id: string; remove: boolean }>()
  const action = useAction()
  const busy = disabled || action.going
  const save = () => void action.run(async () => {
    await call("save_research_draft", { ...plan, refs })
    setPending(undefined)
    list.reload()
    toast.success("Draft saved on this device")
  })
  function confirm(id: string, remove: boolean) {
    if (remove || plan.topic || refs.length || plan.steps.some(step => step.query)) setPending({ id, remove })
    else open(id)
  }
  function open(id: string) {
    void action.run(async () => {
      const draft = await call<Draft>("research_draft", { id })
      setPending(undefined)
      resume(draft)
      if (draft.missing) toast.error("Some posts changed or were removed. Review your selection.")
    })
  }
  if (!list.data?.length && !plan.topic && !list.problem) return null
  return <div className="grid min-w-0 gap-1 text-xs">
    <div className="flex flex-wrap items-center gap-x-2">
      {plan.topic && <Button variant="link" size="xs" disabled={busy} onClick={save}
        title="Save the question, plan and selected sources on this device">Save draft</Button>}
      {!!list.data?.length && <details className="min-w-0 flex-1">
        <summary className="w-fit cursor-pointer rounded-sm py-1 text-muted-foreground focus-ring">Saved drafts · {list.data.length}</summary>
        <p className="my-1 leading-5 text-muted-foreground">Open a copy with the question, plan and selected sources. Search history starts fresh. Nothing runs automatically.</p>
        <ul className="divide-y divide-border">
          {list.data.map(item => <li key={item.id} className="py-1">
            <div className="flex min-w-0 items-center gap-2">
              <button type="button" className="min-w-0 flex-1 rounded-sm py-1 text-left text-xm focus-ring hover:underline"
                disabled={busy} onClick={() => confirm(item.id, false)}>{item.topic}</button>
              <span className="text-muted-foreground">{ago(item.createdAt)}</span>
              <Button variant="ghost" size="icon-sm" aria-label={"Delete draft " + item.topic}
                disabled={busy} onClick={() => confirm(item.id, true)}><Trash2 /></Button>
            </div>
            {pending?.id === item.id && <div className="flex flex-wrap items-center gap-2">
              <span>{pending.remove ? "Delete this draft?" : "Replace the current study? Unsaved work will be lost."}</span>
              <Button variant="ghost" size="xs" disabled={busy} onClick={() => setPending(undefined)}>Cancel</Button>
              {pending.remove ? <Button size="xs" variant="destructive" disabled={busy} onClick={() => void action.run(async () => {
                await call("remove_research_draft", { id: item.id })
                list.reload()
                setPending(undefined)
              })}>Delete draft</Button> : <Button size="xs" disabled={busy} onClick={() => open(item.id)}>Open draft</Button>}
            </div>}
          </li>)}
        </ul>
      </details>}
    </div>
    <ProblemNote problem={action.problem ?? list.problem} />
  </div>
}
