import { useWorkspaceField } from "@/parts/workspace-memory"
import { matching, NoMatches, RecordSearch } from "@/parts/model-review"
import { useState } from "react"
import { ArrowLeftRight, Scale } from "lucide-react"
import { call, useAction, useCall, type Comparison, type Result, type Results } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Field, FieldLabel } from "@/components/ui/field"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { cn } from "@/lib/utils"
import { ago, count } from "@/lib/words"
import { FilePick } from "@/parts/file"
import { at } from "@/route"
import { ProblemNote } from "@/parts/state"

const words = { better: "Better", worse: "Worse", uncertain: "Still uncertain" }
const file = (path: string) => path.split(/[\\/]/).at(-1)!
// lm-eval names the folder after the model. A dropped file has lost that folder, and lies in one of ours.
const nameOf = (r: Result) => [/^[0-9a-f]{8}$/.test(r.model) ? "" : r.model, r.task, r.metric].filter(Boolean).join(", ")
const share = (value: number | null, kind: Result["kind"]) => value === null ? "none" : kind === "right_wrong" ? `${(value * 100).toFixed(1)}%` : value.toLocaleString("en", { maximumFractionDigits: 3 })

function Side({ title, project, found, chosen, onFound, onChoose }: { title: string; project: string; found: Results | null; chosen: number; onFound: (r: Results | null) => void; onChoose: (n: number) => void }) {
  const act = useAction()
  const r = found?.results[chosen]
  return (
    <div className="grid min-w-0 content-start gap-3">
      <FilePick project={project} label={`${title} results`} going={act.going} title={title} text="Drop a results file"
        chosen={found && <span className="min-w-0"><span className="block text-xs text-muted-foreground">{title}, from {found.tool === "table" ? "a table" : found.tool}</span><span className="block truncate" title={file(found.file)}>{file(found.file)}</span></span>}
        onPick={pick => void act.run(async () => { onFound(null); onFound(await call<Results>("read_results", { file: (await pick()).path })) })} />
      <ProblemNote problem={act.problem} />
      {found && found.results.length > 1 && <Field><FieldLabel htmlFor={title}>What to compare</FieldLabel><Select value={String(chosen)} onValueChange={v => onChoose(Number(v))}><SelectTrigger id={title} className="w-full"><SelectValue /></SelectTrigger><SelectContent>{found.results.map((x, i) => <SelectItem key={i} value={String(i)}>{nameOf(x)}</SelectItem>)}</SelectContent></Select></Field>}
      {r && <p className="text-sm text-muted-foreground tabular-nums">{nameOf(r)}: {share(r.average, r.kind)} of {count(r.scored, "question")}</p>}
    </div>
  )
}

/** Better to the right, worse to the left, on one scale, so the difference is what the eye measures. */
function Change({ c }: { c: Comparison }) {
  const most = Math.max(c.better, c.worse, 1)
  return (
    <div className="grid gap-1.5 text-sm" role="img" aria-label={`Better on ${c.better}, worse on ${c.worse}, the same on ${c.same}`}>
      {([["Better", c.better, "bg-chart-success"], ["Worse", c.worse, "bg-chart-error"]] as const).map(([name, n, look]) => (
        <div key={name} className="grid grid-cols-[4rem_minmax(0,1fr)_3rem] items-center gap-3"><span className="text-muted-foreground">{name}</span><span className="h-3"><i className={cn("block h-full rounded-r-[4px]", look)} style={{ width: `${n / most * 100}%`, minWidth: n ? 3 : 0 }} /></span><span className="text-right font-medium tabular-nums">{n}</span></div>
      ))}
      <p className="text-xs text-muted-foreground">The same on {count(c.same, c.counted.replace(/s$/, ""))}</p>
    </div>
  )
}

export function Verdict({ c }: { c: Comparison }) {
  return (
    <article className="grid gap-5 rounded-(--radius-panel) border border-border p-panel">
      <div>
        <p className={cn("font-display text-3xl", c.verdict === "better" ? "text-success" : c.verdict === "worse" ? "text-destructive" : "")}>{words[c.verdict]}</p>
        <p className="mt-1 max-w-[72ch] text-sm text-pretty">{c.sentence}</p>
      </div>
      <div className="grid items-start gap-6 sm:grid-cols-2">
        <Change c={c} />
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm"><dt className="text-muted-foreground">Before</dt><dd className="tabular-nums">{share(c.before, c.kind)} <span className="block text-xs [overflow-wrap:anywhere] text-muted-foreground">{file(c.old.file)}</span></dd><dt className="text-muted-foreground">After</dt><dd className="tabular-nums">{share(c.after, c.kind)} <span className="block text-xs [overflow-wrap:anywhere] text-muted-foreground">{file(c.new.file)}</span></dd></dl>
      </div>
      <ul className="grid max-w-[72ch] gap-1 border-t border-border pt-4 text-sm text-pretty text-muted-foreground">
        <li>{c.cannotKnow}</li>
        {c.notes.map(n => <li key={n}>{n}{/[.!?]$/.test(n) ? "" : "."}</li>)}
        {c.better + c.worse > 0 && <li className="flex flex-wrap items-center gap-x-1">Every question that changed is in <span className="font-mono text-xs [overflow-wrap:anywhere]">{c.changedFile}</span><CopyButton value={c.changedFile} label="Copy the path" size="icon-xs" /></li>}
      </ul>
    </article>
  )
}

export function CompareStart({ onProject }: { onProject: (kind: "new" | "open") => void }) {
  return <PageHeader title="Compare" description="Choose a local project to save your results, then add a before and after file."
    actions={<>
      <Button onClick={() => onProject("new")}>New project</Button>
      <Button variant="ghost" onClick={() => onProject("open")}>Open a folder</Button>
    </>} />
}

export function ComparePage({ project, training = false }: { project: string; training?: boolean }) {
  const [query, setQuery] = useWorkspaceField("comparisons.query", "")
  const { data: earlier, reload, problem } = useCall<Comparison[]>("comparisons", { project })
  const [old, setOld] = useState<Results | null>(null)
  const [fresh, setFresh] = useState<Results | null>(null)
  const [i, setI] = useState(0)
  const [j, setJ] = useState(0)
  const [lower, setLower] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const act = useAction()
  const a = old?.results[i], b = fresh?.results[j]
  const unsure = a && b && a.higherIsBetter === null && b.higherIsBetter === null && a.kind === "score"
  const shown = earlier?.find(c => c.id === open)
  const fields = (c: Comparison) => [file(c.old.file), file(c.new.file), c.new.metric, c.old.metric,
    c.old.task, c.new.task, c.old.model, c.new.model, words[c.verdict]]
  const matches = matching(query)
  const visible = earlier?.filter(c => matches(fields(c))).reverse() ?? []

  function found(r: Results | null) {
    setFresh(r)
    setLower(false)
    setOpen(null)
    // The same metric as on the other side, if it is there.
    const same = r?.results.findIndex(x => x.metric === a?.metric && x.task === a?.task) ?? -1
    setJ(Math.max(0, same))
  }
  return (
    <div className="grid min-w-0 grid-cols-1 gap-5">
      <PageHeader title="Compare" description="Use results from the same questions to check what changed and whether the difference could be due to chance."
        actions={training && <Button asChild variant="outline"><a href={at("training-compare")}>Compare runs</a></Button>} />
      <section className="grid grid-cols-1 gap-4">
        <div className="grid gap-5 sm:grid-cols-2">
          <Side title="Before" project={project} found={old} chosen={i} onFound={r => { setOld(r); setI(0); setLower(false); setOpen(null) }} onChoose={n => { setI(n); setLower(false); setOpen(null) }} />
          <Side title="After" project={project} found={fresh} chosen={j} onFound={found} onChoose={n => { setJ(n); setLower(false); setOpen(null) }} />
        </div>
        {(!old || !fresh) && <details className="text-xm text-muted-foreground">
          <summary className="w-fit cursor-pointer focus-ring">Supported result files</summary>
          <p className="mt-1">lm-eval, Inspect, promptfoo, EvalScope, DeepEval, NeMo Gym or a table with an ID and a score.</p>
        </details>}
        {unsure && <Field orientation="horizontal"><Switch id="lower" checked={lower} onCheckedChange={setLower} /><FieldLabel htmlFor="lower">A lower score is better</FieldLabel></Field>}
        <ProblemNote problem={act.problem} />
        <div className="flex flex-wrap items-center gap-2">
        <Button className="w-fit" disabled={!a || !b} loading={act.going} onClick={() => act.run(async () => {
          const c = await call<Comparison>("compare", { project, old: old!.file, new: fresh!.file, metric: a!.metric, task: a!.task, model: a!.model, new_metric: b!.metric, new_task: b!.task, new_model: b!.model, lower_is_better: unsure ? lower : null })
          reload()
          setQuery("")
          setOpen(c.id)
        })}><Scale aria-hidden="true" />Compare</Button>
          {a && b && <Button variant="ghost" disabled={act.going} onClick={() => {
            setFresh(old); setOld(fresh); setI(j); setJ(i); setOpen(null); act.clear()
          }}><ArrowLeftRight />Swap files</Button>}
        </div>
      </section>
      <ProblemNote problem={problem} />
      {(earlier?.length ?? 0) > 0 && (
        <section className="grid gap-3">
          <SectionHeader title="Previous comparisons" />
          {(earlier!.length > 1 || query) && <RecordSearch label="Search files, models and metrics" query={query} change={setQuery}
            suggestions={() => visible.flatMap(fields)} found={visible.length} total={earlier!.length} />}
          {!visible.length && <NoMatches reset={() => setQuery("")} />}
          <ul className="divide-y divide-border border-y border-border">
            {visible.map(c => (
              <li key={c.id}><button type="button" aria-expanded={c.id === open} onClick={() => setOpen(c.id === open ? null : c.id)} className="flex w-full flex-wrap items-baseline justify-between gap-x-6 gap-y-1 rounded-sm py-3 text-left text-sm focus-ring hover:bg-gray-alpha-50">
                <span className="flex min-w-0 flex-1 basis-80 flex-wrap items-center gap-2"><Badge variant={c.verdict === "better" ? "success" : c.verdict === "worse" ? "danger" : "secondary"}>{words[c.verdict]}</Badge><span className="min-w-0 [overflow-wrap:anywhere]">{file(c.old.file)} and {file(c.new.file)}</span></span>
                <span className="text-xs whitespace-nowrap text-muted-foreground">{c.new.metric}, {ago(c.createdAt)}</span>
              </button>
              {shown?.id === c.id && <div className="pb-3"><Verdict c={c} /></div>}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
