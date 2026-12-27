import { useState } from "react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { PatchDetails } from "@/parts/harness-patch"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Approval } from "@/parts/agent-approval"
import { useAgentChoice } from "@/parts/agent-switcher"
import { ProblemNote } from "@/parts/state"
import { suiteGoalLabel } from "@/parts/suite-goal"
import { changeMetrics, type HarnessPatch, type Trace } from "@/parts/trace"
import { useNativeWindows } from "@/platform"

type Metric = Exclude<keyof typeof changeMetrics, "reliability">
type Options = { metric: Metric; choices: { patch: HarnessPatch; guard: string; bounds: [number, number] | null }[] }
type Evidence = { project: string; id: string; revision: number; finding: string }
type Draft = { patch: HarnessPatch; rationale: string }
type Preview = {
  stamp: string; patch: HarnessPatch; instruction: string; count: number
  successfulRetries: number; recoveryCases: { id: string; name: string }[]
}
type Props = { project: string; trace: Trace; finding: string; close: () => void; reload: () => void }
const operations = {
  reuse_read_only: "Reuse successful reads",
  limit_retries: "Limit retries",
  limit_history: "Trim optional history",
  limit_delegations: "Limit optional delegations",
  append_instruction: "Append an instruction",
}
const amounts = {
  limit_retries: "Additional retries",
  limit_history: "Recent optional messages",
  limit_delegations: "Optional launches per task",
}
const field = "grid min-w-0 content-start gap-1.5 font-medium"
const select = "h-7 min-w-0 w-full rounded-md border border-border bg-background px-2 font-normal"
const code = "max-h-36 overflow-auto rounded-md bg-muted p-2.5 text-xs leading-5 whitespace-pre-wrap [overflow-wrap:anywhere]"

function Edit({ trace, evidence, options, action, done, close }: {
  trace: Trace; evidence: Evidence; options: Options; action: ReturnType<typeof useAction>; done: () => void; close: () => void
}) {
  const windows = useNativeWindows()
  const { ask } = useAgentChoice()
  const saved = trace.changeHarness?.patch
  const [op, setOp] = useState(saved?.op ?? options.choices[0].patch.op)
  const choice = options.choices.find(c => c.patch.op === op)!
  const [edits, setEdits] = useState<Record<string, string>>(saved ? { [saved.op]: String(saved.value) } : {})
  const value = edits[op] ?? String(choice.patch.value)
  const enter = (text: string) => setEdits({ ...edits, [op]: text })
  const [metric, setMetric] = useState<Metric>(trace.changeMetric && trace.changeMetric !== "reliability" ? trace.changeMetric : options.metric)
  const [goals, setGoals] = useState<Record<string, string>>(trace.changeThreshold == null ? {} : { [metric]: String(trace.changeThreshold) })
  const threshold = goals[metric] ?? (metric === "correctness" ? "100" : "10")
  const [preview, setPreview] = useState<Preview>()
  const [packet, setPacket] = useState<{ message: string; stamp: string }>()
  const [draft, setDraft] = useState<Draft>()
  const [remove, setRemove] = useState(false)
  const busy = action.going
  const valid = value.trim() && (!choice.bounds || Number.isInteger(+value) && +value >= choice.bounds[0] && +value <= choice.bounds[1])
    && threshold.trim() && +threshold >= 0 && +threshold <= 100
  const patch = { schema: 1, op, value: op === "append_instruction" ? value : op === "reuse_read_only" ? true : +value }
  const args = { ...evidence, metric, threshold: +threshold }
  function back() {
    action.clear()
    setDraft(undefined)
    setPacket(undefined)
    setPreview(undefined)
    setRemove(false)
  }
  const edit = <Button variant="ghost" size="sm" disabled={busy} onClick={back}>Back to settings</Button>
  if (remove) return <>
    <p>Remove this patch and its goal? Saved runs stay in the project. They cannot verify a new plan.</p>
    <DialogFooter>{edit}<Button disabled={busy} onClick={() => void action.run(async () => {
      await call("plan_trace_change", { project: evidence.project, id: trace.id, revision: trace.revision, kind: "", note: "" })
      done()
    })}>Confirm removal</Button></DialogFooter>
  </>
  if (packet) return <>
    {draft ? <>
      <h3 className="font-medium">Suggested change</h3>
      <p className="whitespace-pre-wrap">{draft.rationale}</p>
      <PatchDetails patch={draft.patch} />
      <p className="text-muted-foreground">Review the suggestion before testing. It has not been applied.</p>
      <DialogFooter>{edit}<Button onClick={() => { enter(String(draft.patch.value)); back() }}>Use suggestion</Button></DialogFooter>
    </> : <>
      <p>Only the message below goes to your agent. Task text, case names, answers and draft settings stay local.</p>
      <pre className={code} tabIndex={0}>{packet.message}</pre>
      <Approval label="Optimization" action="Suggest a value" description="Send this request once to" ready busy={busy}
        send={agent => void action.run(async () => setDraft(await ask<Draft>("draft_harness", {
          ...evidence, op, stamp: packet.stamp, preview: packet.message
        }, agent)))} />
      <DialogFooter>{edit}</DialogFooter>
    </>}
  </>
  if (preview) return <>
    <p className="whitespace-pre-wrap">{preview.instruction}</p>
    {preview.successfulRetries > 0 && <div role="note" className="border-l-2 border-warning pl-3">
      <p className="font-medium">Successful retries in this baseline · {preview.successfulRetries}</p>
      <p>Check {preview.recoveryCases.map(t => t.name).join(", ")}. A lower limit could lose a recovery.</p>
    </div>}
    <PatchDetails patch={preview.patch} />
    <div className="grid gap-1">
      <p className="font-medium">Regression suite · {preview.count} {preview.count === 1 ? "case" : "cases"}</p>
      <p>{suiteGoalLabel(metric, +threshold)}</p>
      <p className="text-muted-foreground">{preview.count > 12 || windows
        ? "Copy the patch for your test program and import its results. Local workflows require up to 12 cases on macOS, Linux or WSL 2."
        : "Saving creates a local plan. Review the inputs and approve a compatible workflow separately to run it."}</p>
    </div>
    <DialogFooter>{edit}
      <Button loading={busy} disabled={busy} onClick={() => void action.run(async () => {
        await call("save_harness_optimization", { ...args, patch: preview.patch, stamp: preview.stamp })
        done()
      })}>Save optimization</Button>
    </DialogFooter>
  </>
  return <>
    <fieldset disabled={busy} className="grid min-w-0 gap-3">
      <div className="grid min-w-0 gap-3 sm:grid-cols-2">
        <label className={field}>Change
          <select className={select} value={op} onChange={e => { action.clear(); setOp(e.target.value as HarnessPatch["op"]) }}>
            {options.choices.map(({ patch: p }) => <option key={p.op} value={p.op}>{operations[p.op]}</option>)}
          </select>
        </label>
        {op !== "append_instruction" && op !== "reuse_read_only" && <label className={field}>{amounts[op]}
          <Input type="number" size="sm" min={choice.bounds![0]} max={choice.bounds![1]} step={1} value={value} onChange={e => enter(e.target.value)} />
        </label>}
      </div>
      {op === "append_instruction" && <label className={field}>Instruction to append
        <Textarea className="max-h-44 min-h-24 font-normal" maxLength={1000} value={value} onChange={e => enter(e.target.value)} />
      </label>}
      <p className="text-muted-foreground">{choice.guard}</p>
      {!windows && <Button size="xs" variant="outline" className="justify-self-start" disabled={busy}
        onClick={() => void action.run(async () => setPacket(await call("harness_draft_preview", { ...evidence, op })))}>Preview agent request</Button>}
      <div className="grid min-w-0 gap-3 border-t border-border pt-3 sm:grid-cols-2">
        <label className={field}>Suite goal
          <select className={select} value={metric} onChange={e => setMetric(e.target.value as Metric)}>
            {(["correctness", "tokens", "cost", "latency"] as const).map(m => <option key={m} value={m}>{changeMetrics[m]}</option>)}
          </select>
        </label>
        <label className={field}>{metric === "correctness" ? "Minimum pass rate (%)" : "Minimum reduction (%)"}
          <Input size="sm" type="number" step="any" min={0} max={100} value={threshold} onChange={e => setGoals({ ...goals, [metric]: e.target.value })} />
        </label>
      </div>
      <p className="text-muted-foreground">{valid ? suiteGoalLabel(metric, +threshold) :
        "Enter a percentage from 0 to 100" + (choice.bounds ? " and a whole number from " + choice.bounds.join(" to ") + "." : " and a valid setting.")}</p>
    </fieldset>
    <DialogFooter>
      {saved && <Button variant="ghost" className="sm:mr-auto" disabled={busy} onClick={() => setRemove(true)}>Remove optimization</Button>}
      <Button variant="ghost" disabled={busy} onClick={close}>Cancel</Button>
      <Button disabled={!valid || busy} loading={busy} onClick={() => void action.run(async () =>
        setPreview(await call<Preview>("harness_optimization_preview", { ...args, patch })))}>Preview change</Button>
    </DialogFooter>
  </>
}

export default function HarnessOptimization({ project, trace, finding, close, reload }: Props) {
  const evidence = { project, id: trace.id, revision: trace.revision, finding }
  const { data, problem } = useCall<Options>("harness_optimization_options", evidence)
  const item = trace.harnessDiagnostics?.findings.find(f => f.code === finding)
  const action = useAction()
  return <Dialog open onOpenChange={open => { if (!open && !action.going) close() }}>
    <DialogContent className="gap-4 text-xm [overflow-wrap:anywhere] sm:max-w-[34rem]" showCloseButton={!action.going}>
      <DialogHeader>
        <DialogTitle>Harness optimization</DialogTitle>
        <DialogDescription>{trace.name} · {trace.version} · {item?.title}</DialogDescription>
      </DialogHeader>
      {item && <p className="border-b border-border pb-3 text-muted-foreground">{item.detail} {item.steps.map(i => "Step " + (i + 1)).join(" · ")}</p>}
      <ProblemNote problem={problem ?? action.problem} />
      {data && <Edit key={trace.revision} options={data} trace={trace} evidence={evidence} action={action} close={close} done={() => { close(); reload() }} />}
    </DialogContent>
  </Dialog>
}
