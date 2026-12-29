import { useNativeWindows } from "@/platform"
import { useEffect, useState } from "react"
import { ChevronRight, Download, ExternalLink, Trash2 } from "lucide-react"
import { call, ended, exportsJobs, useAction, useCall, type Task, type Tool } from "@/api"
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { PageHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { at } from "@/route"
import { size } from "@/lib/words"
import { matchesQuery, NoResources, ResourceSearch } from "@/parts/resource-controls"
import { ProblemNote, TaskLine } from "@/parts/state"

const kinds = [
  { id: "all", title: "All" },
  { id: "train", title: "Train" },
  { id: "evaluate", title: "Evaluate" },
  { id: "watch", title: "Watch" },
  { id: "data", title: "Data" },
  { id: "serve", title: "Serve" },
]

export default function ToolsPage() {
  const windows = useNativeWindows()
  const { data: tools, problem, reload } = useCall<Tool[]>("tools")
  const { data: tasks, problem: taskProblem, reload: again } = useCall<Task[]>(windows ? null : "tasks", { kind: "install" }, all => all?.some(t => !ended(t.state)) ? 700 : undefined)
  const [removing, setRemoving] = useState<Tool | null>(null)
  const [kind, setKind] = useState("train")
  const [query, search] = useState("")
  const [installed, setInstalled] = useState(false)
  const active = tasks?.filter(t => !ended(t.state)) ?? []
  const fields = (t: Tool) => [t.name, t.label, t.what, ...t.methods, t.version, t.hardware]
  const rows = tools?.filter(t => (kind === "all" || t.kind === kind) && (!installed || t.installed) &&
    matchesQuery(query, fields(t))) ?? []
  const hiddenInstall = active.some(job => !rows.some(t => t.id === job.about.tool))
  function reset() { setKind("all"); search(""); setInstalled(false) }
  const act = useAction()
  const done = tasks?.filter(t => ended(t.state)).length ?? 0
  useEffect(() => { if (done) reload() }, [done, reload])

  const row = (t: Tool) => {
    const task = tasks?.find(x => !ended(x.state) && x.about.tool === t.id)
    const failed = tasks?.find(x => x.state === "failed" && x.about.tool === t.id && !t.installed)
    const why = !windows && t.kind === "train" && (t.installable || exportsJobs(t)) ? Object.values(t.runs).find(r => !r.canRun)?.why : null
    const hardware = (t.kind === "train" || t.kind === "serve") && !t.hardware.startsWith("not stated") ? t.hardware[0].toUpperCase() + t.hardware.slice(1) : null
    return (
      <li key={t.id} className="grid min-w-0 gap-x-4 gap-y-2 py-2.5 [overflow-wrap:anywhere] sm:grid-cols-[minmax(0,1fr)_auto]">
        <details className="group min-w-0">
          <summary className="flex cursor-pointer items-start gap-2 rounded-sm focus-ring">
            <ChevronRight aria-hidden="true" className="mt-1 size-3 shrink-0 text-muted-foreground group-open:rotate-90" />
            <span className="min-w-0">
              <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <span role="heading" aria-level={windows ? 2 : 3} className="text-sm font-medium">{t.name}</span>
                <span className="text-xs text-muted-foreground tabular-nums">{t.version}</span>
                {!windows && t.installed && <span className="text-xs text-success">Installed</span>}
                {t.methods.length > 0 && <span className="text-xs text-muted-foreground">{t.methods.map(m => m.length > 4 ? m : m.toUpperCase()).join(", ")}</span>}
              </span>
              <span className="block text-xm text-pretty text-muted-foreground">{t.what}</span>
              {why && <span className="block text-xm">{why}</span>}
              {!windows && t.kind === "watch" && t.connect && <span className="block text-xm">{t.connect}</span>}
            </span>
          </summary>
          <div className="mt-1 ml-5 grid max-w-[78ch] gap-1 text-xm text-pretty text-muted-foreground">
            {!windows && t.kind !== "watch" && t.connect && <p>{t.connect}</p>}
            {t.note && <p>{t.note}</p>}
            {t.tested && <p>Tested with {t.tested}.</p>}
            <p>{[hardware, t.license].filter(Boolean).join(" · ")} <a href={t.link} target="_blank" rel="noreferrer" aria-label={`Source of ${t.name}`} className="inline-flex items-center gap-0.5 underline underline-offset-2">Source<ExternalLink aria-hidden="true" className="size-3" /></a></p>
          </div>
        </details>
        {!windows && t.installable && !task && <div className="flex items-start gap-2 sm:justify-end">{t.installed ? <><span className="pt-1.5 text-xs text-muted-foreground tabular-nums">{size(t.size)}</span><Button size="sm" variant="outline" aria-label={`Remove ${t.name}`} onClick={() => setRemoving(t)}><Trash2 aria-hidden="true" />Remove</Button></> : <Button size="sm" variant="outline" aria-label={`Install ${t.name}, ${size(t.needs ?? 0)}`} disabled={act.going} onClick={() => act.run(async () => { await call("install", { tool: t.id }); again() })}><Download aria-hidden="true" />Install · {size(t.needs ?? 0)}</Button>}</div>}
        {task && <TaskLine task={task} onCancel={again} className="sm:col-span-2" />}
        {failed && !task && <ProblemNote problem={{ message: failed.reason, detail: failed.detail, link: failed.link }} className="sm:col-span-2" />}
      </li>
    )
  }

  return (
    <div className="mx-auto grid min-w-0 max-w-workspace gap-5">
      <PageHeader title="Tools" description={windows ? "Use Compare for evaluation results and Watch for training logs. Some tools require Linux or macOS." : "Each installed tool has its own Python environment and pinned versions."} />
      <div className="grid min-w-0 gap-2">
        <ResourceSearch label="Find tools or methods" query={query} suggestions={() => rows.flatMap(fields)} search={q => {
          if (!query && q) setKind("all")
          search(q)
        }}>
          {!windows && <Button size="sm" variant="ghost" aria-pressed={installed} onClick={() => {
            if (!installed) setKind("all")
            setInstalled(!installed)
          }}>Installed only</Button>}
          {hiddenInstall && <Button size="sm" variant="outline" onClick={reset}>View installation</Button>}
        </ResourceSearch>
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <SegmentedControl aria-label="Tool category" value={kind} onValueChange={value => { if (value) setKind(value) }} className="h-auto min-h-control-md flex-wrap">
            {kinds.map(k => <SegmentedControlItem key={k.id} value={k.id}>{k.title}</SegmentedControlItem>)}
          </SegmentedControl>
          {tools && <span role="status" className="text-xs text-muted-foreground">{rows.length} of {tools.length} tools</span>}
        </div>
      </div>
      <ProblemNote problem={problem ?? taskProblem} />
      {tools && !rows.length && <NoResources reset={reset} />}
      {kind === "evaluate" && !query && !installed && <section className="grid gap-2">
        <h2 className="text-sm font-medium">Agent evaluation</h2>
        <p className="text-xm text-muted-foreground">Check Codex, Claude Code or OpenTelemetry traces locally without signing in.</p>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline"><a href={at("import")}>Import trace</a></Button>
          <Button asChild variant="outline"><a href={at("live")}>Follow a live log</a></Button>
          {!windows && <Button asChild variant="outline"><a href={at("agents")}>Connect a reviewer</a></Button>}
          <Button asChild variant="outline"><a href={at("regression")}>Compare versions</a></Button>
        </div>
      </section>}
      <ProblemNote problem={act.problem} />
      {windows ? <ul className="divide-y divide-border border-t border-border">{rows.map(row)}</ul> : [...new Set(rows.map(t => t.label))].map(label => {
        const some = rows.filter(t => t.label === label)
        return (
          <section key={label} className="grid gap-x-8 gap-y-1 border-t border-border pt-3 lg:grid-cols-[13rem_minmax(0,1fr)]">
            <div><h2 className="text-section font-semibold">{label}</h2><p className="mt-1 max-w-[72ch] text-xm text-pretty text-muted-foreground">{some[0].how}</p></div>
            <ul className="divide-y divide-border lg:-mt-2">{some.map(row)}</ul>
          </section>
        )
      })}
      <AlertDialog open={!!removing} onOpenChange={o => { if (!o) setRemoving(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader><AlertDialogTitle>Remove {removing?.name}?</AlertDialogTitle><AlertDialogDescription>This frees {size(removing?.size ?? 0)}. Your runs stay. Reinstall this tool to query models trained with it.</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel>Keep it</AlertDialogCancel><AlertDialogAction onClick={() => { const id = removing!.id; void act.run(async () => { await call("remove", { tool: id }); reload() }) }}>Remove</AlertDialogAction></AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
