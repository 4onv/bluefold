import { useState } from "react"
import { ArrowRight, Bot, Check, CircleAlert, PencilLine, Trash2 } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { AgentFields, useAgentChoice } from "@/parts/agent-switcher"
import { ProblemNote } from "@/parts/state"
import { changeKinds, Overview, sourceName, StatusBadge, taskOutcome, type Trace } from "@/parts/trace"
import { Timeline } from "@/parts/trace-timeline"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"

type Props = { project: string; trace: Trace; reload: () => void }
type Editor = Props & { close: () => void }

function Review({ project, trace, reload, close }: Editor) {
  const { data: preview, problem } = useCall<string>("trace_message", { project, id: trace.id })
  const { active: agent } = useAgentChoice()
  const action = useAction()
  return <>
    <DialogHeader>
      <DialogTitle>Ask an agent to investigate</DialogTitle>
      <DialogDescription>Review the message before sending. The agent can suggest a cause and cite steps. Your score stays unchanged.</DialogDescription>
    </DialogHeader>
    {preview && <pre className="max-h-52 overflow-auto rounded-lg bg-muted p-3 font-mono text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{preview}</pre>}
    <div className="grid gap-2 text-sm">
      <AgentFields label="Review" disabled={action.going} />
      <p className="text-xm text-muted-foreground">{agent ? (agent.local ? "Uses your local model." : "Your program or provider may send this message outside this computer and charge for usage.") : "No request is sent until you choose an agent and confirm."}</p>
      {trace.review && <p className="text-xm">A new review replaces the one on this trace.</p>}
    </div>
    <ProblemNote problem={problem ?? action.problem} />
    <DialogFooter>
      <Button variant="outline" onClick={close} disabled={action.going}>Cancel</Button>
      <Button disabled={!agent || !preview || action.going} loading={action.going} onClick={() => void action.run(async () => {
        await call("review_trace", { project, id: trace.id, revision: trace.revision, agent: agent!.agent, model: agent!.model, preview })
        reload(); close()
      })}>Send for review</Button>
    </DialogFooter>
  </>
}

const destinations = { none: "Investigation only", regression: "Regression", train: "Training examples" }

const examples: Record<keyof typeof changeKinds, string> = {
  prompt: "Require a receipt before reporting success.",
  tools: "Add a fallback lookup when the primary tool times out.",
  context: "Include the most recent tool result in the final answer step.",
  workflow: "Stop after two failed retries and ask for help.",
  model: "Test a different model with the same prompt and tools.",
  other: "Describe a single change you can test."
}

function Plan({ project, trace, reload, close }: Editor) {
  const [kind, setKind] = useState<keyof typeof changeKinds>(trace.changeKind ?? (trace.toolErrors ? "tools" : "prompt"))
  const [note, setNote] = useState(trace.changeNote ?? "")
  const [removing, setRemoving] = useState(false)
  const action = useAction()
  return <form className="grid gap-4" onSubmit={event => {
    event.preventDefault()
    void action.run(async () => {
      await call("plan_trace_change", { project, id: trace.id, revision: trace.revision, kind: removing ? "" : kind, note: removing ? "" : note })
      reload(); close()
    })
  }}>
    <DialogHeader>
      <DialogTitle>{removing ? "Remove this change?" : trace.changeKind ? "Edit change" : "Plan a change"}</DialogTitle>
      <DialogDescription>{removing ? "This clears the plan only. Labels, reviews and results stay in place."
        : "Record one change to try in your agent. Bluefold keeps this note in the project and leaves your agent and scores unchanged."}</DialogDescription>
    </DialogHeader>
    {!removing && <>
      <div className="grid gap-1.5 text-sm font-medium">
        <label htmlFor="change-kind">What to change</label>
        <Select value={kind} onValueChange={v => setKind(v as typeof kind)}>
          <SelectTrigger id="change-kind"><SelectValue /></SelectTrigger>
          <SelectContent>{Object.entries(changeKinds).map(([key, name]) => <SelectItem key={key} value={key}>{name}</SelectItem>)}</SelectContent>
        </Select>
      </div>
      <label className="grid gap-1.5 text-sm font-medium">Proposed change
        <Textarea className="max-h-52 min-h-24 font-normal" placeholder={examples[kind]} required maxLength={2000} value={note} onChange={e => setNote(e.target.value)} />
      </label>
      {trace.review?.nextCheck && !note && <Button className="w-fit" type="button" variant="link" onClick={() => setNote(trace.review!.nextCheck)}>Use the review’s next check</Button>}
    </>}
    <ProblemNote problem={action.problem} />
    <DialogFooter>
      {trace.changeKind && !removing && <Button className="mr-auto" type="button" variant="ghost" onClick={() => setRemoving(true)} disabled={action.going}>Remove change…</Button>}
      <Button type="button" variant="outline" onClick={() => removing ? setRemoving(false) : close()} disabled={action.going}>Cancel</Button>
      <Button type="submit" variant={removing ? "destructive" : "default"} loading={action.going} disabled={!removing && !note.trim()}>{removing ? "Remove change" : "Save change"}</Button>
    </DialogFooter>
  </form>
}

function Label({ project, trace, reload, close, forRegression }: Editor & { forRegression?: boolean }) {
  const [prompt, setPrompt] = useState(trace.prompt)
  const [expected, setExpected] = useState(trace.expected)
  const [actual, setActual] = useState(trace.actual)
  const [use, setUse] = useState<Trace["use"]>(forRegression ? "regression" : trace.use)
  const action = useAction()
  return <form className="grid gap-4" onSubmit={event => {
    event.preventDefault()
    void action.run(async () => {
      await call("label_trace", { project, id: trace.id, revision: trace.revision, prompt, expected, actual, use })
      reload(); close()
    })
  }}>
    <DialogHeader><DialogTitle>Label this task</DialogTitle>
      <DialogDescription>Enter only the text you want to keep in the project. The original log text is excluded. Missing answers stay unscored. {trace.answerOnly && "Changing the input or response clears reported measurements. Changing the input or either answer invalidates the external check."}</DialogDescription>
    </DialogHeader>
    <label className="grid gap-1.5 text-sm font-medium">Task input<Textarea maxLength={16000} required={use !== "none"} value={prompt} onChange={e => setPrompt(e.target.value)} /></label>
    <label className="grid gap-1.5 text-sm font-medium">Expected answer<Textarea maxLength={16000} required={use !== "none"} value={expected} onChange={e => setExpected(e.target.value)} /></label>
    <label className="grid gap-1.5 text-sm font-medium">Observed answer<Textarea maxLength={16000} value={actual} onChange={e => setActual(e.target.value)} /></label>
    <div className="grid gap-2 text-sm">
      <span className="font-medium">Save to</span>
      <Select value={use} onValueChange={v => setUse(v as Trace["use"])}>
        <SelectTrigger aria-label="Save to" className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>{Object.entries(destinations).map(([key, name]) => <SelectItem key={key} value={key}>{name}</SelectItem>)}</SelectContent>
      </Select>
      <p className="text-xm text-muted-foreground">{use === "regression" ? "Only compare the same task across versions. Keep these inputs out of training." : use === "train" ? "Confirm the expected answer is correct. SFT learns it directly. DPO also uses the observed answer as the rejected response." : "Score by exact match, ignoring surrounding whitespace."} {trace.review && "Saving labels clears the previous agent review."}</p>
    </div>
    <ProblemNote problem={action.problem} />
    <DialogFooter><Button variant="outline" type="button" onClick={close}>Cancel</Button><Button type="submit" loading={action.going} disabled={use !== "none" && (!prompt.trim() || !expected.trim())}>Save labels</Button></DialogFooter>
  </form>
}

function Findings({ trace, jump }: { trace: Trace; jump: (index: number) => void }) {
  const failed = trace.events.flatMap((e, i) => e.status === "error" ? [i] : [])
  const message = trace.events.map(e => e.kind).lastIndexOf("message")
  const lastTool = trace.events.map(e => e.kind).lastIndexOf("tool")
  const replied = lastTool >= 0 && trace.events[lastTool].status === "error" && lastTool < message
  const check = trace.answerOnly ? "This result contains an answer without an execution log." : replied ? "A reply followed a failed tool call. Check whether the answer claims success without a receipt."
    : trace.toolErrors && trace.events[lastTool]?.status === "ok" ? "A tool succeeded after an error. Verify that it recovered the missing result."
    : failed.length ? "A step failed. Check its parent and the next recorded action."
    : trace.status === "error" ? "Execution failed. No specific failed step is available."
    : "No recorded step reports an error."
  const score = trace.outcome === "fail" ? "The observed answer differs from the expected answer." : trace.outcome === "pass" ? "The answers match exactly." : "Add the expected and observed answers to check the task."
  const evidence = [...new Set([...failed.slice(0, 5), ...(replied ? [lastTool, message] : [])])]
  const review = trace.review
  return <div className="grid content-start gap-5 text-xm">
    <div className="grid gap-2.5">
      <h3 className="flex items-center gap-2 text-sm font-medium">{failed.length || trace.outcome === "fail" || trace.status === "error" ? <CircleAlert className="size-4 text-warning" /> : <Check className="size-4 text-muted-foreground" />}Local checks</h3>
      <p>{check} {score}</p>
      {evidence.length > 0 && <div className="flex flex-wrap gap-1.5">{evidence.map(i => <Button variant="secondary" size="xs" key={i} onClick={() => jump(i)}>Step {i + 1}</Button>)}</div>}
    </div>
    {review && <div className="grid gap-2.5 border-t border-border pt-4 [overflow-wrap:anywhere]">
      <h3 className="flex items-center gap-2 text-sm font-medium"><Bot className="size-4" />Review · {review.agent}</h3>
      {Object.entries({ Finding: review.finding, Hypothesis: review.hypothesis, "Next check": review.nextCheck }).map(([name, text]) => <div key={name}><div className="text-xs text-muted-foreground">{name}</div><span>{text}</span></div>)}
      <div className="flex flex-wrap gap-1.5">{review.evidence.map(i => <Button key={i} variant="secondary" size="xs" onClick={() => jump(i - 1)}>Step {i}</Button>)}</div>
    </div>}
  </div>
}

export function TracePage({ project, id, onChange }: { project: string; id: string; onChange: () => void }) {
  const windows = useNativeWindows()
  const { data: trace, problem, reload } = useCall<Trace>("trace", { project, id })
  const [dialog, setDialog] = useState<"label" | "agent" | "remove" | "plan" | "regression" | null>(null)
  const [focus, setFocus] = useState<{ index: number }>()
  const action = useAction()
  if (!trace) return <div className="grid gap-4"><a className="text-sm underline" href={at("eval")}>Back to monitor</a><ProblemNote problem={problem} /></div>
  const close = () => { setDialog(null); action.clear() }
  const editor = { project, trace, reload: () => { reload(); onChange() }, close }
  return <div className="@container grid min-w-0 gap-5">
    <PageHeader title={trace.name} description={`${sourceName[trace.source]} · ${trace.version} · ${new Date(trace.createdAt).toLocaleString()}${trace.example ? " · Example" : ""}`}
      actions={<>
        <Button variant="ghost" className="text-muted-foreground" aria-label="Delete trace" title="Delete trace" size="icon-sm" onClick={() => setDialog("remove")}><Trash2 /></Button>
        {!windows && <Button variant="ghost" onClick={() => setDialog("agent")}><Bot />Agent review</Button>}
        <Button onClick={() => setDialog("label")}><PencilLine />{trace.use === "none" ? "Label task" : "Edit labels"}</Button></>} />
    <ProblemNote problem={problem} />
    <div className="flex flex-wrap items-center gap-4 border-y border-border py-3">
      <span className="flex items-center gap-2 text-xm text-muted-foreground">Task <StatusBadge value={taskOutcome(trace)} task /></span>
      <Overview trace={trace} />
      {trace.verdict && <span className="text-xm">External check · {trace.verdict === "unknown" ? "unverified" : trace.verdict}</span>}
      {trace.costUsd != null && <span className="text-xm">Reported cost · ${trace.costUsd}</span>}
    </div>
    <div className={trace.answerOnly ? "grid" : "grid gap-6 @min-[52rem]:grid-cols-[minmax(0,1fr)_15rem]"}>
      {!trace.answerOnly && <Timeline trace={trace} focus={focus} />}
      <div className="grid min-w-0 content-start justify-items-start gap-3">
        <Findings trace={trace} jump={index => setFocus({ index })} />
        {!trace.changeKind && <Button variant="outline" size="sm" onClick={() => setDialog("plan")}>Plan a change</Button>}
      </div>
    </div>
    {trace.notes.length > 0 && <ul className="text-xm text-muted-foreground">{trace.notes.map(n => <li key={n}>{n}</li>)}</ul>}
    {trace.changeKind && <section className="grid min-w-0 gap-2 border-t border-border pt-4">
      <SectionHeader title={`Planned change · ${changeKinds[trace.changeKind]}`} actions={<>
        <Button variant="ghost" size="sm" onClick={() => setDialog("plan")}>Edit change</Button>
        {trace.use === "regression" && <Button asChild variant="outline" size="sm"><a href={at("regression", "case-" + trace.id)}>Verify change<ArrowRight /></a></Button>}
        {trace.use === "none" && <Button variant="outline" size="sm" onClick={() => setDialog("regression")}>Label for regression</Button>}
      </>} />
      <p className="max-h-44 overflow-auto text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{trace.changeNote}</p>
      <p className="text-xm text-muted-foreground">{trace.use === "regression" ? "Apply the change in your agent, then compare the same case across versions."
        : trace.use === "train" ? "Keep training inputs out of regression. Verify your change on a separate case."
        : "Save the task input and expected answer to Regression to compare versions."}</p>
    </section>}
    <section className="grid gap-4 border-t border-border pt-5">
      <SectionHeader title="Task evidence" description="Exact match ignores outer whitespace. Imported external checks also affect task status." actions={<>
        {trace.use === "none" ? <Badge variant="outline">Investigation only</Badge>
          : <Button asChild variant="outline" size="sm"><a href={at(trace.use === "train" ? "examples" : "regression")}>{destinations[trace.use]}<ArrowRight /></a></Button>}
      </>} />
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        {Object.entries({ "Task input": trace.prompt, "Expected answer": trace.expected, "Observed answer": trace.actual }).map(([key, value], i) =>
          <div key={key} className={i === 0 ? "sm:col-span-2" : ""}><dt className="text-xs text-muted-foreground">{key}</dt><dd className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{value || "Not recorded"}</dd></div>)}
      </dl>
      {windows && <p className="text-xm text-muted-foreground">Use WSL 2 for agent review. Local checks work on Windows.</p>}
    </section>
    <Dialog open={!!dialog} onOpenChange={open => { if (!open) close() }}>
      <DialogContent>
        {dialog === "agent" && <Review {...editor} />}
        {(dialog === "label" || dialog === "regression") && <Label {...editor} forRegression={dialog === "regression"} />}
        {dialog === "plan" && <Plan {...editor} />}
        {dialog === "remove" && <>
          <DialogHeader><DialogTitle>Delete this trace?</DialogTitle><DialogDescription>Removes the events, labels, planned change and review from this project. Previously exported files stay in place.</DialogDescription></DialogHeader>
          <ProblemNote problem={action.problem} />
          <DialogFooter><Button variant="outline" onClick={close}>Cancel</Button><Button variant="destructive" loading={action.going} onClick={() => void action.run(async () => {
            await call("remove_trace", { project, id, revision: trace.revision }); onChange(); go("eval")
          })}>Delete</Button></DialogFooter>
        </>}
      </DialogContent>
    </Dialog>
  </div>
}
