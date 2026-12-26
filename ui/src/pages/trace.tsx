import { useState } from "react"
import { ArrowLeft, ArrowRight, Bot, Check, CircleAlert, PencilLine, Trash2 } from "lucide-react"
import { call, useAction, useCall, type Agent } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { ProblemNote } from "@/parts/state"
import { Overview, sourceName, StatusBadge, type Trace } from "@/parts/trace"
import { Timeline } from "@/parts/trace-timeline"
import { useNativeWindows } from "@/platform"
import { at, go } from "@/route"

type Props = { project: string; trace: Trace; reload: () => void }
type Editor = Props & { close: () => void }

function Review({ project, trace, reload, close }: Editor) {
  const { data: preview, problem } = useCall<string>("trace_message", { project, id: trace.id })
  const { data: agents, problem: discovery } = useCall<Agent[]>("agents")
  const [selected, setSelected] = useState("")
  const [model, setModel] = useState("")
  const action = useAction()
  const available = agents?.filter(a => a.kind !== "plan" && a.installed && a.signedIn !== false && a.models?.length !== 0)
  const agent = available?.find(a => a.id === selected)
  return <>
    <DialogHeader>
      <DialogTitle>Ask an agent to investigate</DialogTitle>
      <DialogDescription>Review the message before sending. The agent can suggest a cause and cite steps. Your score stays unchanged.</DialogDescription>
    </DialogHeader>
    {preview && <pre className="max-h-52 overflow-auto rounded-lg bg-muted p-3 font-mono text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{preview}</pre>}
    <div className="grid gap-2 text-sm">
      {!agents && !discovery && <p>Looking for your agents…</p>}
      {available && (available.length > 0 ? <Select value={selected} onValueChange={v => { setSelected(v); setModel("") }}>
        <SelectTrigger aria-label="Review agent" className="w-full"><SelectValue placeholder="Choose an agent" /></SelectTrigger>
        <SelectContent>{available.map(a => <SelectItem key={a.id} value={a.id}>{a.name}{a.offline ? " · local" : ""}</SelectItem>)}</SelectContent>
      </Select> : <p>No agent is ready. Connect your own CLI or model server first.</p>)}
      {agent?.models?.length ? <Select value={model || agent.models[0]} onValueChange={setModel}>
        <SelectTrigger aria-label="Review model" className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>{agent.models.map(m => <SelectItem key={m} value={m}>{m}</SelectItem>)}</SelectContent>
      </Select> : null}
      <p className="text-xm text-muted-foreground">{agent ? (agent.offline ? "Uses your local model." : "Your program or provider may send this message outside this computer and charge for usage.") : "No request is sent until you choose an agent and confirm."} <a href={at("agents")} className="underline underline-offset-2">Manage agents</a></p>
      {trace.review && <p className="text-xm">A new review replaces the one on this trace.</p>}
    </div>
    <ProblemNote problem={problem ?? discovery ?? action.problem} />
    <DialogFooter>
      <Button variant="outline" onClick={close} disabled={action.going}>Cancel</Button>
      <Button disabled={!agent || !preview || action.going} loading={action.going} onClick={() => void action.run(async () => {
        await call("review_trace", { project, id: trace.id, revision: trace.revision, agent: agent!.id, model: model || agent?.models?.[0] || null, preview })
        reload(); close()
      })}>Send for review</Button>
    </DialogFooter>
  </>
}

const destinations = { none: "Investigation only", regression: "Regression", train: "Training examples" }

function Label({ project, trace, reload, close }: Editor) {
  const [prompt, setPrompt] = useState(trace.prompt)
  const [expected, setExpected] = useState(trace.expected)
  const [actual, setActual] = useState(trace.actual)
  const [use, setUse] = useState<Trace["use"]>(trace.use)
  const action = useAction()
  return <form className="grid gap-4" onSubmit={event => {
    event.preventDefault()
    void action.run(async () => {
      await call("label_trace", { project, id: trace.id, revision: trace.revision, prompt, expected, actual, use })
      reload(); close()
    })
  }}>
    <DialogHeader><DialogTitle>Label this task</DialogTitle>
      <DialogDescription>Enter only the text you want to keep in the project. The original log text is excluded. Missing answers stay unscored.</DialogDescription>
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
  const check = replied ? "A reply followed a failed tool call. Check whether the answer claims success without a receipt."
    : trace.toolErrors && trace.events[lastTool]?.status === "ok" ? "A tool succeeded after an error. Verify that it recovered the missing result."
    : failed.length ? "A step failed. Check its parent and the next recorded action."
    : trace.status === "error" ? "Execution failed. No specific failed step is available."
    : "No recorded step reports an error."
  const score = trace.outcome === "fail" ? "The observed answer differs from the expected answer." : trace.outcome === "pass" ? "The answers match exactly." : "Add the expected and observed answers to check the task."
  const evidence = [...new Set([...failed.slice(0, 5), ...(replied ? [lastTool, message] : [])])]
  const review = trace.review
  return <div className="grid content-start gap-4 text-sm">
    <div className="grid gap-3 rounded-xl border border-border p-4">
      <h3 className="flex items-center gap-2 font-medium">{failed.length || trace.outcome === "fail" || trace.status === "error" ? <CircleAlert className="size-4 text-warning" /> : <Check className="size-4 text-muted-foreground" />}Local checks</h3>
      <p>{check} {score}</p>
      {evidence.length > 0 && <div className="flex flex-wrap gap-1.5">{evidence.map(i => <Button variant="outline" size="xs" key={i} onClick={() => jump(i)}>Step {i + 1}</Button>)}</div>}
    </div>
    {review && <div className="grid gap-3 rounded-xl border border-border p-4 [overflow-wrap:anywhere]">
      <h3 className="flex items-center gap-2 font-medium"><Bot className="size-4" />Review · {review.agent}</h3>
      {Object.entries({ Finding: review.finding, Hypothesis: review.hypothesis, "Next check": review.nextCheck }).map(([name, text]) => <div key={name}><div className="text-xs text-muted-foreground">{name}</div><span>{text}</span></div>)}
      <div className="flex flex-wrap gap-1.5">{review.evidence.map(i => <Button key={i} variant="outline" size="xs" onClick={() => jump(i - 1)}>Step {i}</Button>)}</div>
    </div>}
  </div>
}

export function TracePage({ project, id, onChange }: { project: string; id: string; onChange: () => void }) {
  const windows = useNativeWindows()
  const { data: trace, problem, reload } = useCall<Trace>("trace", { project, id })
  const [dialog, setDialog] = useState<"label" | "agent" | "remove" | null>(null)
  const [focus, setFocus] = useState<{ index: number }>()
  const action = useAction()
  if (!trace) return <div className="grid gap-4"><a className="text-sm underline" href={at("eval")}>Back to monitor</a><ProblemNote problem={problem} /></div>
  const close = () => { setDialog(null); action.clear() }
  const editor = { project, trace, reload: () => { reload(); onChange() }, close }
  return <div className="grid min-w-0 gap-6">
    <div className="flex items-center justify-between gap-2">
      <a href={at("eval")} className="flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />All traces</a>
      <Button variant="ghost" aria-label="Delete trace" size="icon-sm" onClick={() => setDialog("remove")}><Trash2 /></Button>
    </div>
    <PageHeader title={trace.name} description={`${sourceName[trace.source]} · ${trace.version} · ${new Date(trace.createdAt).toLocaleString()}${trace.example ? " · Example" : ""}`}
      actions={<>{!windows && <Button variant="outline" onClick={() => setDialog("agent")}><Bot />Agent review</Button>}
        <Button onClick={() => setDialog("label")}><PencilLine />{trace.use === "none" ? "Label task" : "Edit labels"}</Button></>} />
    <ProblemNote problem={problem} />
    <div className="flex flex-wrap items-center gap-4 border-y border-border py-4">
      <span className="flex items-center gap-2 text-xm text-muted-foreground">Task <StatusBadge value={trace.outcome} task /></span>
      <Overview trace={trace} />
    </div>
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_17rem]">
      <Timeline trace={trace} focus={focus} />
      <Findings trace={trace} jump={index => setFocus({ index })} />
    </div>
    {trace.notes.length > 0 && <ul className="text-xm text-muted-foreground">{trace.notes.map(n => <li key={n}>{n}</li>)}</ul>}
    <section className="grid gap-4 border-t border-border pt-5">
      <SectionHeader title="Task evidence" description="Exact match after trimming surrounding whitespace." actions={<>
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
        {dialog === "label" && <Label {...editor} />}
        {dialog === "remove" && <>
          <DialogHeader><DialogTitle>Delete this trace?</DialogTitle><DialogDescription>Removes the events, labels and review from this project. Previously exported files stay in place.</DialogDescription></DialogHeader>
          <ProblemNote problem={action.problem} />
          <DialogFooter><Button variant="outline" onClick={close}>Cancel</Button><Button variant="destructive" loading={action.going} onClick={() => void action.run(async () => {
            await call("remove_trace", { project, id, revision: trace.revision }); onChange(); go("eval")
          })}>Delete</Button></DialogFooter>
        </>}
      </DialogContent>
    </Dialog>
  </div>
}
