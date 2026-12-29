import { useState } from "react"
import { BarChart3, Bot } from "lucide-react"
import { useAction, type Files } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { count } from "@/lib/words"
import { useNativeWindows } from "@/platform"
import { Approval } from "./agent-approval"
import { useAgentChoice } from "./agent-switcher"
import { ProblemNote } from "./state"

type Lengths = { count: number; median: number; p95: number; longest: number; bands: number[] }
type Preference = { longer: number; equal: number; shorter: number; checked: number; similar: number; rows: number[] }
type Profile = { prompt: Lengths; answer: Lengths; rejected?: Lengths; preference?: Preference }
type Key = "prompt" | "answer" | "rejected"
export type Distribution = { train: Profile; practice: Profile; edges: number[]; gaps: Record<Key, number> }
export type DataReview = { message: string; stamp: string }
const share = (n: number) => (100 * n).toFixed(1) + "%"

function Direction({ label, stats }: { label: string; stats: Preference }) {
  const total = stats.longer + stats.equal + stats.shorter
  return <div className="grid min-w-0 gap-1">
    <p className="font-medium">{label} · {count(total, "pair")}</p>
    <p>Chosen longer {share(stats.longer / total)} · Shorter {share(stats.shorter / total)} · Equal {share(stats.equal / total)}</p>
    <p>{stats.similar} high-overlap pairs among {stats.checked} checked.{stats.rows.length > 0 && " Review rows " + stats.rows.join(", ") + "."}</p>
  </div>
}

export function DistributionView({ profile, packet, project, files, method }: {
  profile: Distribution; packet: DataReview; project: string; files: Partial<Files>; method: string
}) {
  const [key, setKey] = useState<Key>("prompt")
  const [show, setShow] = useState(false)
  const [advice, setAdvice] = useState<Record<string, string>>()
  const action = useAction()
  const windows = useNativeWindows()
  const { ask } = useAgentChoice()
  const a = profile.train[key]!, b = profile.practice[key]!
  const axes = [...profile.edges.map((edge, i) => (i === 0 ? "≤ " : (profile.edges[i - 1] + 1) + "–") + edge), "> " + profile.edges.at(-1)]
  return <Dialog>
    <DialogTrigger asChild><Button size="sm" variant="outline" className="justify-self-start"><BarChart3 />Compare data distributions</Button></DialogTrigger>
    <DialogContent className="grid-cols-[minmax(0,1fr)] sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>Training and practice data</DialogTitle>
        <DialogDescription>Lengths in characters across all valid examples. Token counts depend on the tokenizer and chat template.</DialogDescription>
      </DialogHeader>
      <SegmentedControl aria-label="Measure length" value={key} onValueChange={value => setKey(value as Key)}>
        <SegmentedControlItem value="prompt">Prompt</SegmentedControlItem>
        <SegmentedControlItem value="answer">{method === "dpo" ? "Chosen" : "Answer"}</SegmentedControlItem>
        {method === "dpo" && <SegmentedControlItem value="rejected">Rejected</SegmentedControlItem>}
      </SegmentedControl>
      <table className="w-full table-fixed text-left text-xs tabular-nums" aria-label="Character length comparison">
        <thead><tr><th className="w-20 pb-2 font-medium">Characters</th><th className="pb-2 font-medium">Training</th><th className="pb-2 font-medium">Practice</th></tr></thead>
        <tbody>{axes.map((label, i) => <tr key={i}>
          <th className="py-1 font-normal text-muted-foreground">{label}</th>
          {[a, b].map((column, j) => <td key={j} className="pr-2">
            <div className="flex items-center gap-1.5"><div className="h-2 min-w-0 flex-1 overflow-hidden rounded-sm bg-muted">
              <div className={j ? "h-full bg-chart-2" : "h-full bg-chart-1"} style={{ width: share(column.bands[i] / column.count) }} />
            </div><span className="w-12 text-right">{share(column.bands[i] / column.count)}</span></div>
          </td>)}
        </tr>)}
        {(["median", "p95", "longest"] as const).map((metric, i) => <tr className="border-t border-border" key={metric}>
          <th className="py-1.5 font-normal text-muted-foreground">{["Median", "P95", "Longest"][i]}</th>
          <td>{a[metric].toLocaleString("en")}</td><td>{b[metric].toLocaleString("en")}</td>
        </tr>)}</tbody>
      </table>
      <p className="text-xm">Distribution gap · {share(profile.gaps[key])}
        <span className="block text-xs text-muted-foreground">Total variation across these bands ranges from 0% for matching shares to 100% for disjoint bands. Small samples can move this value.</span>
      </p>
      {profile.train.preference && profile.practice.preference && <section className="grid gap-3 border-t border-border pt-3 text-xm" aria-label="Preference checks">
        <Direction label="Training" stats={profile.train.preference} />
        <Direction label="Practice" stats={profile.practice.preference} />
        <p className="text-xs text-muted-foreground">High overlap means at least 90% Jaccard similarity on normalized character trigrams. Review polarity, numbers and names before changing labels. Similarity checks cover up to 4 million characters per split and skip answers over 4,096 characters.</p>
      </section>}
      {advice ? <>
        <dl className="grid gap-2 text-xm [overflow-wrap:anywhere]">{Object.entries(advice).map(([k, v]) => <div key={k}>
          <dt className="font-medium capitalize">{k}</dt><dd>{v}</dd>
        </div>)}</dl>
        <CopyButton label="Copy data review" value={Object.values(advice).join("\n")} />
      </> : !windows && (show ? <>
        <p className="text-xs text-muted-foreground">Only these aggregates go to the selected agent. Examples, paths, row numbers and test results stay private.</p>
        <pre className="max-h-44 overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{packet.message}</pre>
        <Approval label="Data review" ready busy={action.going} action="Review distributions" description="Send these statistics to"
          back={() => { action.clear(); setShow(false) }} send={choice => void action.run(async () =>
            setAdvice(await ask<Record<string, string>>("review_training_data", {
              project, ...files, method, stamp: packet.stamp, approved: true,
            }, choice)))} />
        <ProblemNote problem={action.problem} />
      </> : <Button variant="outline" className="justify-self-start" size="sm" onClick={() => setShow(true)}><Bot />Ask about data</Button>)}
    </DialogContent>
  </Dialog>
}
