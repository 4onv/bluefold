import { useEffect, useRef, useState } from "react"
import { Bot } from "lucide-react"
import { useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useNativeWindows } from "@/platform"
import { Approval } from "./agent-approval"
import { useAgentChoice } from "./agent-switcher"
import { ProblemNote } from "./state"

type Packet = { message: string; stamp: string }
type Selection = { agent: string; model: string | null; effort: string | null }
type Props = { source: object; packet: Packet | null; signals: string[]; watchable: boolean }
type Watch = { choice: Selection; account?: string; initial: Set<string>; expires: number }
const labels = {
  observation: "Observed pattern",
  hypothesis: "Possible explanation",
  alternative: "Competing explanation",
  experiment: "One change to test",
  verification: "Verification criteria",
}
type Field = keyof typeof labels
type Advice = Record<Field, string> & { evidence: number[] }
type Snapshot = { source: object; packet: Packet; advice?: Advice }

function Review({ advice }: { advice: Advice }) {
  const fields = Object.keys(labels) as Field[]
  const citations = "Evidence · " + advice.evidence.map(n => "Row " + n).join(", ")
  const copy = () => [citations, ...fields.map(field => labels[field] + "\n" + advice[field])].join("\n\n")
  return <div className="grid min-w-0 gap-3">
    <div className="flex items-center justify-between gap-2">
      <span className="text-xs text-muted-foreground">{citations}</span>
      <CopyButton value={copy} label="Copy agent review" />
    </div>
    <dl className="grid gap-3 text-sm">{fields.map(field => <div key={field}>
      <dt className="font-medium">{labels[field]}</dt>
      <dd className="whitespace-pre-line text-muted-foreground [overflow-wrap:anywhere]">{advice[field]}</dd>
    </div>)}</dl>
  </div>
}

function Investigation({ source, packet, signals, watchable }: Props) {
  const { ask, agents } = useAgentChoice()
  const accountFor = (choice: Selection) => agents?.find(a => a.id === choice.agent)?.profile?.id
  const action = useAction()
  // A live poll must never replace the evidence under an approval checkbox.
  const [snapshot, setSnapshot] = useState<Snapshot>()
  const [last, setLast] = useState<Snapshot>()
  const [open, setOpen] = useState(false)
  const [configure, setConfigure] = useState(false)
  const [watch, setWatch] = useState<Watch>()
  const fired = useRef<Watch | undefined>(undefined)
  const [notice, setNotice] = useState("")
  function investigate(selected: Snapshot, choice: Selection, automatic = false) {
    setNotice("")
    void action.run(async () => {
      const advice = await ask<Advice>("review_metric_diagnosis", {
        source: selected.source, stamp: selected.packet.stamp, preview: selected.packet.message, approved: true,
      }, choice)
      const result = { ...selected, advice }
      setLast(result)
      if (automatic) setNotice("Agent review ready")
      else setSnapshot(result)
    })
  }
  useEffect(() => {
    if (!watch) return
    const expire = () => { setWatch(undefined); setNotice("Agent watch ended") }
    const remaining = watch.expires - Date.now()
    if (!watchable || remaining <= 0) return expire()
    const timer = setTimeout(expire, remaining)
    return () => clearTimeout(timer)
  }, [watch, watchable])
  useEffect(() => {
    if (!watchable || !watch || watch.expires <= Date.now() || watch === fired.current) return
    // Approval belongs to the account shown when arming, even if the CLI rotates on a usage limit.
    if (accountFor(watch.choice) !== watch.account) {
      setWatch(undefined)
      setNotice("Agent watch cancelled because the account changed")
      return
    }
    if (!packet) return
    if (signals.some(signal => !watch.initial.has(signal))) {
      // Consume before the async call, including a failed call or a double effect in development.
      fired.current = watch
      setWatch(undefined)
      investigate({ source, packet }, watch.choice, true)
    }
  })
  function show(selected: Snapshot) {
    action.clear()
    setSnapshot(selected)
    setOpen(true)
  }
  if (!watchable && !packet && !last && !action.going && !open && !notice) return null
  const preview = snapshot && <pre className="max-h-64 min-w-0 overflow-y-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{snapshot.packet.message}</pre>
  return <>
    {notice && <span role="status" className="text-xs text-muted-foreground">{notice}</span>}
    {!open && action.problem && <ProblemNote problem={action.problem} />}
    {watchable && (watch ? <Button size="sm" variant="secondary" onClick={() => { setWatch(undefined); setNotice("Agent watch cancelled") }}>Cancel agent watch</Button> :
      <Button size="sm" variant="ghost" disabled={action.going} onClick={() => setConfigure(true)}>Watch with agent</Button>)}
    {configure && watchable && <Dialog open onOpenChange={setConfigure}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Investigate the next finding</DialogTitle>
          <DialogDescription>For the next 15 minutes in this view, send one summary automatically when a new pattern or anomaly appears. Leaving the view cancels the watch.</DialogDescription>
        </DialogHeader>
        <p className="text-xm">That single request includes up to six findings with metric names, units, sample positions, selected values, counts and correlations. A GPU finding may include recent medians, a hypothesis code and numeric board limits. It excludes prompts, timestamps, file paths, host names and model IDs. No jobs will run.</p>
        <Approval label="Metric watch" action="Watch for one finding" description="Automatically send the next new metric summary once to"
          ready busy={false} send={choice => {
            action.clear()
            setNotice("Watching for one new finding")
            setWatch({ choice, account: accountFor(choice), initial: new Set(signals), expires: Date.now() + 15 * 60_000 })
            setConfigure(false)
          }} />
      </DialogContent>
    </Dialog>}
    {last && <Button size="sm" variant="ghost" disabled={action.going} onClick={() => show(last)}>View last review</Button>}
    {!watch && (packet || action.going) && <Button size="sm" variant="outline" loading={action.going} disabled={!packet}
      onClick={() => packet && show({ source, packet })}><Bot />Ask my agent to investigate</Button>}
    {snapshot && <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{snapshot.advice ? "Agent review" : "Review the metric evidence"}</DialogTitle>
          <DialogDescription>{snapshot.advice
            ? "These hypotheses need a controlled test. No settings changed and no experiment started."
            : "Your agent receives the summary below. Sample positions replace timestamps. Names, paths, prompts and raw tags stay out of the summary."}</DialogDescription>
        </DialogHeader>
        {snapshot.packet.stamp !== packet?.stamp && <p className="text-xs text-warning">This review refers to an earlier snapshot.</p>}
        {snapshot.advice ? <>
          <Review advice={snapshot.advice} />
          <details className="grid min-w-0 gap-2">
            <summary className="cursor-pointer text-sm">Reviewed evidence</summary>
            {preview}
          </details>
        </> : <>
          {preview}
          <Approval key={snapshot.packet.stamp} label="Metric diagnosis" action="Investigate findings" description="Send this metric summary to"
            ready busy={action.going} send={choice => investigate(snapshot, choice)} />
          <ProblemNote problem={action.problem} />
        </>}
      </DialogContent>
    </Dialog>}
  </>
}

export function MetricAdvisor(props: Props) {
  const windows = useNativeWindows()
  if (windows) return null
  return <Investigation key={JSON.stringify({ ...props.source, stamp: undefined })} {...props} />
}
