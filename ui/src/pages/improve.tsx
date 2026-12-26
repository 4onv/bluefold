import { useEffect, useState } from "react"
import { Check, CircleDot, Eye, Flag, Play, Route, WifiOff, X } from "lucide-react"
import { call, ended, over, useAction, useCall, type Agent, type Run, type Session, type Task } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { NumberField } from "@/components/ui/number-field"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { RadioCard, RadioGroup } from "@/components/ui/radio-group"
import { Spinner } from "@/components/ui/spinner"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { Timeline, TimelineItem } from "@/components/ui/timeline"
import { ago, count, loss, number, settingNames } from "@/lib/words"
import { best, Share } from "@/pages/runs"
import { ProblemNote, RunBadge, TaskLine } from "@/parts/state"
import { at, go } from "@/route"

const live = (sessions?: Session[]) => sessions?.find(s => !ended(s.state))

export function ImprovePage({ project, runs, open, onChange }: { project: string; runs: Run[]; open?: string; onChange: () => void }) {
  const { data: sessions, reload } = useCall<Session[]>("improvements", { project }, all => live(all) ? 1500 : 5000)
  const current = open ? sessions?.find(s => s.id === open) : undefined
  if (!sessions) return null
  if (open) return current ? <SessionView project={project} session={current} runs={runs} onChange={() => { reload(); onChange() }} /> : <ProblemNote problem={{ message: "This improvement is not in this project", detail: null, link: null }} />
  const going = live(sessions)
  return (
    <div className="grid gap-10">
      <PageHeader title="Improve" description="Let someone plan the next runs for you: a fixed plan without AI, your own coding agent, or a model on this computer. It reads the numbers of the last run, changes the settings, and says why. Bluefold trains each proposal and asks the practice questions." />
      {going ? (
        <section className="grid gap-3 rounded-(--radius-panel) border border-border p-panel">
          <p className="text-sm">{going.agentName} is planning runs from {going.startingRun}.</p>
          <Button asChild size="sm" className="w-fit"><a href={at("improve", going.id)}>Follow it</a></Button>
        </section>
      ) : <NewSession project={project} runs={runs} onStart={id => { reload(); go("improve", id) }} />}
      {sessions.length > 0 && (
        <section className="grid gap-3">
          <SectionHeader title="Earlier" />
          <ul className="divide-y divide-border border-y border-border">
            {sessions.filter(s => s !== going).map(s => (
              <li key={s.id}><a href={at("improve", s.id)} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 rounded-sm py-3 text-sm focus-ring hover:bg-gray-alpha-50">
                <span className="min-w-0 flex-1 basis-80"><span className="font-medium">{s.agentName}, from {s.startingRun}</span><span className="block text-pretty text-muted-foreground">{s.sentence ?? (s.code === "interrupted" ? "Interrupted. You can carry on" : s.reason)}</span></span>
                <span className="text-xs whitespace-nowrap text-muted-foreground">{count(s.rounds.filter(r => r.run).length, "run")}, {ago(s.createdAt)}</span>
              </a></li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function NewSession({ project, runs, onStart }: { project: string; runs: Run[]; onStart: (id: string) => void }) {
  const { data: agents } = useCall<Agent[]>("agents")
  const able = runs.filter(r => r.origin === "made here" && over(r.state) && !r.exported)
  const [from, setFrom] = useState<string | null>(null)
  const start = able.find(r => r.run === from) ?? best(able) ?? able.at(-1)
  const [who, setWho] = useState("fixed")
  const agent = agents?.find(a => a.id === who)
  const [many, setMany] = useState<number | null>(3)
  const [minutes, setMinutes] = useState<number | null>(60)
  const [goal, setGoal] = useState("")
  const [examples, setExamples] = useState<number | null>(0)
  const [model, setModel] = useState("")
  const [reading, setReading] = useState(false)
  const [text, setText] = useState<string | null>(null)
  const act = useAction()
  const extra = who === "fixed" ? {} : { goal, examples: examples ?? 0 }
  if (!start) return <p className="max-w-[72ch] text-sm text-pretty text-muted-foreground">Train one run first. The next ones are planned from its numbers. <a href={at("new")} className="underline underline-offset-2">New run</a></p>

  const here = agents?.filter(a => a.installed && a.signedIn !== false) ?? []
  const away = agents?.filter(a => !here.includes(a)) ?? []
  const what = (a: Agent) => a.kind === "plan" ? "No AI. Changes one setting at a time, always from the best run so far." : a.kind === "server" ? `A model on this computer. ${a.models?.length ? count(a.models.length, "model") + " here." : ""}` : `Your own sign-in: ${a.account ?? a.plans}.`
  return (
    <form noValidate className="grid gap-8" onSubmit={e => { e.preventDefault(); void act.run(async () => onStart((await call<Task>("improve", { project, run: start.run, agent: who, runs: many ?? 3, minutes: minutes ?? 60, model: model || null, ...extra })).id)) }}>
      <fieldset className="grid gap-3">
        <legend className="mb-3 text-base font-medium">Who plans</legend>
        <RadioGroup aria-label="Who plans" value={who} onValueChange={v => { setWho(v); setModel("") }} className="grid gap-3 sm:grid-cols-2">
          {here.map(a => <RadioCard key={a.id} value={a.id} label={<span className="flex flex-wrap items-center gap-2">{a.name}{a.offline && <Badge variant="outline"><WifiOff aria-hidden="true" />Works offline</Badge>}</span>} description={what(a)} />)}
        </RadioGroup>
        {!agents && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner />Looking for agents and models on this computer</p>}
        {away.length > 0 && <p className="text-sm text-muted-foreground">Also possible: {away.map(a => a.name).join(", ")}. <a href={at("agents")} className="underline underline-offset-2">Connect them</a></p>}
      </fieldset>

      <div className="grid gap-5 sm:grid-cols-3">
        <Field><FieldLabel htmlFor="from">Start from</FieldLabel><Select value={start.run} onValueChange={setFrom}><SelectTrigger id="from" className="w-full"><SelectValue /></SelectTrigger><SelectContent>{[...able].reverse().map(r => <SelectItem key={r.run} value={r.run}>{r.run}{r === best(able) && able.length > 1 ? " (best so far)" : ""}</SelectItem>)}</SelectContent></Select></Field>
        <Field><FieldLabel htmlFor="many">Runs at most</FieldLabel><NumberField id="many" min={1} max={20} value={many} onValueChange={setMany} /></Field>
        <Field><FieldLabel htmlFor="minutes">Minutes at most</FieldLabel><NumberField id="minutes" min={5} max={100000} step={5} value={minutes} onValueChange={setMinutes} /></Field>
      </div>

      {agent && who !== "fixed" && (
        <div className="grid gap-5">
          {agent.kind === "server" && agent.models && agent.models.length > 0 && <Field><FieldLabel htmlFor="model">Model</FieldLabel><Select value={model || agent.models[0]} onValueChange={setModel}><SelectTrigger id="model" className="w-full sm:w-80"><SelectValue /></SelectTrigger><SelectContent>{agent.models.map(m => <SelectItem key={m} value={m}>{m}</SelectItem>)}</SelectContent></Select></Field>}
          {agent.kind === "program" && <Field><FieldLabel htmlFor="model">Model</FieldLabel><Input id="model" className="sm:w-80" autoComplete="off" spellCheck={false} value={model} onChange={e => setModel(e.target.value)} placeholder={`What ${agent.name} uses by default`} /></Field>}
          <Field><FieldLabel htmlFor="goal">What matters to you</FieldLabel><Textarea id="goal" rows={2} value={goal} onChange={e => setGoal(e.target.value)} placeholder="It mixes up billing and account questions" /><FieldDescription>Optional. Sent as you write it.</FieldDescription></Field>
          <Field><FieldLabel htmlFor="examples">Practice questions it may read</FieldLabel><NumberField id="examples" className="w-40" min={0} max={30} value={examples} onValueChange={setExamples} /><FieldDescription className="max-w-[72ch] text-pretty">{agent.offline ? "With them it sees what goes wrong, and not only how often." : `With 0, ${agent.name} gets settings, numbers and what you typed above, and nothing from your files. With more, it also gets that many questions, the right answers, the model’s answers and your system prompt. All of it goes to ${agent.maker}.`} Test questions are never sent to anyone.</FieldDescription></Field>
          <div><Button type="button" variant="outline" size="sm" onClick={() => { setReading(true); setText(null); void act.run(async () => setText(await call<string>("message_to_agent", { project, run: start.run, runs: many ?? 3, minutes: minutes ?? 60, goal, examples: examples ?? 0 }))) }}><Eye aria-hidden="true" />Read what it will be sent</Button></div>
        </div>
      )}
      <ProblemNote problem={act.problem} />
      <Button type="submit" size="lg" className="w-fit" loading={act.going && !reading}><Route aria-hidden="true" />Plan and train</Button>
      <Dialog open={reading} onOpenChange={setReading}>
        <DialogContent className="sm:max-w-3xl"><DialogHeader><DialogTitle>The first message to {agent?.name}</DialogTitle><DialogDescription>Word for word{start.answers?.practice && start.answers["practice-before"] ? "" : `, except that ${start.run} answers the practice questions first and what comes out is added`}. Later messages add the runs in between, and every one of them is kept in your project.</DialogDescription></DialogHeader>{text && <CodeBlock title="Message" label="Message" wrap code={text} className="[--code-height:55vh]" />}</DialogContent>
      </Dialog>
    </form>
  )
}

function SessionView({ project, session, runs, onChange }: { project: string; session: Session; runs: Run[]; onChange: () => void }) {
  const going = !ended(session.state)
  const { data: task } = useCall<Task>(going ? "task" : null, { id: session.id }, 1000)
  const [shown, setShown] = useState<number | null>(null)
  const act = useAction()
  const { data: sent, problem } = useCall<{ sent: string; answer: unknown }>(shown === null ? null : "sent_to_agent", { project, id: session.id, round: shown })
  useEffect(onChange, [session.rounds.length, session.state]) // eslint-disable-line react-hooks/exhaustive-deps
  const find = (name: string | null) => runs.find(r => r.run === name)
  const first = find(session.startingRun)
  const result = (r?: Run) => r && <span className="mt-1.5 flex flex-wrap items-center gap-x-5 gap-y-1 text-foreground"><RunBadge state={r.state} />{r.answers?.practice && <Share count={r.answers.practice} />}{r.practiceLossAfter !== null && <span className="tabular-nums">Practice loss {loss(r.practiceLossAfter)}</span>}</span>

  return (
    <div className="grid gap-8">
      <PageHeader title={`${session.agentName}, from ${session.startingRun}`} description={`Up to ${count(session.runs, "run")} and ${count(session.minutes, "minute")}. ${session.agent === "fixed" ? "No AI, nothing is sent anywhere." : session.examples ? `It gets settings, numbers, your system prompt and up to ${count(session.examples, "practice question")} with answers.` : `It gets settings${session.goal ? ", numbers and your goal" : " and numbers"}, and nothing from your files.`}`} />
      {going && task && <TaskLine task={task} onCancel={onChange} className="rounded-(--radius-panel) border border-border p-panel" />}
      {(session.state === "failed" || session.state === "cancelled") && !session.sentence && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-(--radius-panel) border border-border p-panel text-sm">
          <span className="min-w-0 flex-1 basis-72 text-pretty">{session.code === "interrupted" ? "It was interrupted, for example by a restart." : session.state === "cancelled" ? "You stopped it." : `${session.reason}.`} The runs so far are kept.</span>
          <Button size="sm" loading={act.going} onClick={() => act.run(async () => { await call("carry_on", { project, id: session.id }); onChange() })}><Play aria-hidden="true" />Carry on</Button>
        </div>
      )}
      <ProblemNote problem={act.problem} />
      {session.goal && <p className="max-w-[72ch] border-l-2 border-gray-alpha-300 pl-3 text-sm text-pretty">{session.goal}</p>}
      <Timeline aria-label="Rounds">
        <TimelineItem title={<>Started from <a href={at("runs", session.startingRun)} className="underline underline-offset-2">{session.startingRun}</a></>} time={ago(session.createdAt)} icon={<Flag />}>{result(first)}</TimelineItem>
        {session.rounds.map(r => {
          const run = find(r.run)
          return (
            <TimelineItem key={r.n} time={ago(r.at)} tone={r.run && r.run === session.best ? "success" : run?.state === "failed" ? "danger" : "default"} icon={r.run && r.run === session.best ? <Check /> : run?.state === "failed" ? <X /> : <CircleDot />}
              title={r.run ? <span className="inline-flex flex-wrap items-center gap-2"><a href={at("runs", r.run)} className="underline underline-offset-2">{r.run}</a>{r.run === session.best && <Badge variant="success">Best</Badge>}</span> : r.stopped ? "Stopped here" : "Planning"}>
              <p className="max-w-[72ch] text-pretty">{r.reason}</p>
              {r.changed && Object.keys(r.changed).length > 0 && <ul className="mt-2 flex flex-wrap gap-1.5">{Object.entries(r.changed).map(([k, v]) => <li key={k}><Badge variant="outline" size="lg">{settingNames[k] ?? k} {number(v)}</Badge></li>)}</ul>}
              {result(run)}
              {session.agent !== "fixed" && <button type="button" className="mt-2 rounded-sm text-xs underline underline-offset-2 focus-ring" onClick={() => setShown(r.n)}>What was sent, and the answer</button>}
            </TimelineItem>
          )
        })}
      </Timeline>
      {session.outcome && (
        <section className="grid gap-3 rounded-(--radius-panel) border border-border p-panel">
          <p className="max-w-[72ch] text-sm text-pretty">{session.outcome}</p>
          <Button asChild size="sm" className="w-fit"><a href={at("runs", session.best ?? session.startingRun)}>Open {session.best ?? session.startingRun}</a></Button>
        </section>
      )}
      <Dialog open={shown !== null} onOpenChange={open => { if (!open) setShown(null) }}>
        <DialogContent className="sm:max-w-3xl"><DialogHeader><DialogTitle>Round {shown}</DialogTitle><DialogDescription>Everything {session.agentName} was sent, word for word, and what came back.</DialogDescription></DialogHeader><ProblemNote problem={problem} />{sent && <div className="grid gap-4"><CodeBlock title="Sent" label="Sent" wrap code={sent.sent} className="[--code-height:40vh]" /><CodeBlock title="Answer" label="Answer" wrap code={JSON.stringify(sent.answer, null, 2)} className="[--code-height:14rem]" /></div>}</DialogContent>
      </Dialog>
    </div>
  )
}
