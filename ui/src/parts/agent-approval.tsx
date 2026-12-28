import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import type { Choice } from "@/parts/agent-choice"
import { AgentFields, useAgentChoice } from "@/parts/agent-switcher"

type Selection = Choice & { agent: string }

// Each preview owns its approval. Changing agent, model, effort or payload requires a fresh choice.
export function Approval({ label, action, description, ready, busy, send, back }: {
  label: string; action: string; description: string; ready: boolean; busy: boolean
  back?: () => void
  send: (agent: Selection) => void
}) {
  const { active, title, names } = useAgentChoice()
  const [approved, setApproved] = useState(false)
  useEffect(() => setApproved(false), [active?.agent, active?.model, active?.effort, ready])
  return <div className="grid min-w-0 gap-3">
    <AgentFields label={label} disabled={busy} />
    <label className="flex items-start gap-2">
      <input type="checkbox" className="mt-1 shrink-0" checked={approved} disabled={!ready || !active || busy}
        onChange={e => setApproved(e.target.checked)} />
      <span>{description} {active ? [title, names.model, names.effort].filter(Boolean).join(" · ") : "the selected agent"}. My provider may charge for this.</span>
    </label>
    <div className="flex flex-wrap items-center gap-2">
      <Button disabled={!approved || !ready || !active || busy} loading={busy}
        onClick={() => { if (active && approved && ready && !busy) { setApproved(false); send({ agent: active.agent, model: active.model, effort: active.effort }) } }}>{action}</Button>
      {back && <Button variant="ghost" disabled={busy} onClick={back}>Back to editing</Button>}
    </div>
  </div>
}
