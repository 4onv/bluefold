import { useEffect, useState, type RefObject } from "react"
import { CircleAlert, ExternalLink, RefreshCw } from "lucide-react"
import type { Problem } from "@/api"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import type { useTaskAgent } from "@/parts/agent-switcher"
import { at } from "@/route"

// Keep recovery beside the passage. Changing the recipient never sends the draft.
export function ReadingProblem({ problem, task, picker, retry, clear }: {
  problem: Problem
  task: ReturnType<typeof useTaskAgent>
  picker: RefObject<HTMLButtonElement | null>
  retry?: () => void
  clear: () => void
}) {
  const { code, message, detail } = problem
  const { preference, busy } = task
  const recipient = JSON.stringify([preference?.agent, preference?.model, preference?.effort])
  const [original] = useState(recipient)
  useEffect(() => { if (recipient !== original) clear() }, [recipient, original, clear])

  if (code === "cancelled") return <p role="status" className="mt-3 text-xm text-muted-foreground">Request stopped.</p>
  const setup = ["agent_signed_out", "agent_auth_unknown", "agent_auth_error", "agent_missing"].includes(code)
  const retryable = ["agent_network", "agent_reply", "agent_failed", "tool_failed", "gone"].includes(code)
  const legacy = /could not answer \(exit code -?\d+\)/.test(message)
  const showDetails = detail && !legacy && ["agent_incompatible", "agent_failed"].includes(code)
  return <Alert role="alert" className="mt-4">
    <CircleAlert aria-hidden className="text-warning!" />
    <AlertTitle className="text-xm leading-5">{legacy ? task.title + " stopped before returning an answer." : message}</AlertTitle>
    <AlertDescription className="min-w-0">
      <div className="-ml-1.5 mt-2 flex flex-wrap items-center gap-1">
        {retryable && retry && <Button size="sm" variant="outline" disabled={busy} onClick={retry}><RefreshCw />Try again</Button>}
        {setup && <Button size="sm" variant="outline" disabled={busy} onClick={() => { task.discover(true); clear() }}>Refresh agents</Button>}
        <Button size="sm" variant={retryable || setup ? "ghost" : "outline"} disabled={busy} onClick={() => picker.current?.click()}>Change agent</Button>
        {code === "agent_incompatible" && problem.link && <Button size="sm" variant="ghost" asChild>
          <a href={problem.link} target="_blank" rel="noreferrer">How to update<ExternalLink aria-hidden /></a>
        </Button>}
        {(setup || code === "agent_failed" || code === "agent_plan") && <Button size="sm" variant="ghost" asChild><a href={at("agents")}>Manage agents</a></Button>}
      </div>
      {showDetails && <details className="mt-1 text-xs">
        <summary className="w-fit cursor-pointer rounded-sm focus-ring">Technical details</summary>
        <pre className="mt-1 max-h-20 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{detail}</pre>
      </details>}
    </AlertDescription>
  </Alert>
}
