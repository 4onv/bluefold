import { useNativeWindows } from "@/platform"
import { useEffect, useState } from "react"
import { ChevronDown, ChevronRight, Download, ExternalLink, Trash2 } from "lucide-react"
import { call, ended, exportsJobs, useAction, useCall, type Task, type Tool } from "@/api"
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { PageHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { at } from "@/route"
import { moreReports, primaryReports, reports, reportRoute } from "@/lib/tool-reports"
import { OpenReport, type OpenedReport } from "@/parts/open-report"
import { LlamaBench } from "@/parts/llama-bench"
import { CudaProfile } from "@/parts/cuda-profile"
import { TorchProfile } from "@/parts/torch-profile"
import { NcclResults } from "@/parts/nccl-results"
import { SanitizerReport } from "@/parts/sanitizer-report"
import { TestReports, FlightRecorder } from "@/parts/diagnostic-reports"
import { OptunaTrials, McpSetup } from "@/parts/lab-tools"
import { ProfileReader } from "@/parts/profile-reader"
import { TrainingAdapter } from "@/parts/training-adapter"
import { TrainingTrackers } from "@/parts/training-trackers"
import { RemoteJobs } from "@/parts/remote-jobs"
import { ZoteroReader } from "@/parts/zotero-reader"
import { PrometheusRange } from "@/parts/prometheus-range"
import { ServingResults } from "@/parts/serving-results"
import { Detection, EnvironmentCheck, markers, ToolActions, type Integration, type Inventory, type ToolSupport } from "@/parts/tool-integrations"
import type { Workspace } from "@/parts/workspaces"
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
  { id: "profile", title: "Profile" },
  { id: "code", title: "Code" },
  { id: "agent", title: "Agent" },
]

type Context = { workspace: Workspace; project: string | null }

export default function ToolsPage({ detail, workspace, project }: Context & { detail?: string }) {
  const windows = useNativeWindows()
  const report = reports.find(r => r.id === detail)
  const scope = workspace === "training" ? "training" : "inference"
  const [opened, setOpened] = useState<OpenedReport>()
  // Each viewer takes ownership on mount, so clearing it or navigating away releases the data.
  useEffect(() => { if (report) setOpened(undefined) }, [report])
  return <div className="mx-auto grid min-w-0 max-w-workspace grid-cols-1 gap-4">
    <PageHeader title="Tools" description={report ? undefined : windows ? "Inspect reports and training logs locally. Some workflows require Linux or macOS." :
      "Find a tool, check an environment or open a saved report. Managed installs use isolated Python environments."}
      actions={!report ? <OpenReport open={result => {
        setOpened(result)
        location.hash = reportRoute(reports.find(r => r.id === result.id)!, scope)
      }} /> : !windows && report.shared && <>
        <span className="text-xs text-muted-foreground">Edit in</span>
        <SegmentedControl aria-label="Code workspace" value={scope} onValueChange={value => { if (value) location.hash = reportRoute(report, value) }}>
          <SegmentedControlItem value="inference">Inference</SegmentedControlItem>
          <SegmentedControlItem value="training">Post-training</SegmentedControlItem>
        </SegmentedControl>
      </>} />
    <nav aria-label="Tool views" className="flex flex-wrap gap-x-4 gap-y-1 border-b">
      {[{ id: "", title: "Catalog", href: at("tools") }, ...primaryReports.map(r => ({ ...r, href: reportRoute(r, scope) }))].map(view =>
        <a key={view.id} href={view.href} aria-current={view.id === (report?.id ?? "") ? "page" : undefined}
          className="-mb-px border-b-2 border-transparent py-2 text-xm font-medium text-muted-foreground hover:text-foreground focus-ring aria-[current=page]:border-foreground aria-[current=page]:text-foreground">{view.title}</a>)}
      <div className="relative my-1 max-w-full self-center">
        <ChevronDown aria-hidden="true" className="pointer-events-none absolute top-1/2 right-2 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <select className="settings-select max-w-full truncate text-xs focus-ring" aria-label="More tools"
          value={moreReports.find(r => r === report)?.id ?? ""} onChange={event => {
            const tool = reports.find(r => r.id === event.target.value)
            if (tool) location.hash = reportRoute(tool, scope)
          }}>
          <option value="" disabled>More tools</option>
          {moreReports.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}
        </select>
      </div>
    </nav>
    {report?.id === "torch" ? <TorchProfile workspace={scope} initial={opened?.id === "torch" ? opened.data : undefined} /> :
      report?.id === "optuna" ? <OptunaTrials initial={opened?.id === "optuna" ? opened.data : undefined} /> :
      report?.id === "mcp" ? <McpSetup project={project} key={project} /> :
      report?.id === "tests" ? <TestReports initial={opened?.id === "tests" ? opened.data : undefined} /> :
      report?.id === "flight" ? <FlightRecorder workspace={scope} initial={opened?.id === "flight" ? opened.data : undefined} /> :
      report?.id === "perfetto" ? <ProfileReader workspace={scope} /> :
      report?.id === "prometheus" ? <PrometheusRange /> :
      report?.id === "jobs" ? <RemoteJobs /> :
      report?.id === "zotero" ? <ZoteroReader /> :
      report?.id === "adapter" ? <TrainingAdapter /> :
      report?.id === "trackers" ? <TrainingTrackers /> :
      report?.id === "nccl" ? <NcclResults workspace={scope} initial={opened?.id === "nccl" ? opened.data : undefined} /> :
      report?.id === "sanitizer" ? <SanitizerReport workspace={scope} initial={opened?.id === "sanitizer" ? opened.data : undefined} /> :
      report?.id === "nsight" ? <CudaProfile monitoring={false} initial={opened?.id === "nsight" ? opened.data : undefined} /> :
      report?.id === "llama" ? <LlamaBench initial={opened?.id === "llama" ? opened.data : undefined} /> :
      report?.id === "serving" ? <ServingResults initial={opened?.id === "serving" ? opened.data : undefined} /> : <Catalog workspace={workspace} project={project} />}
  </div>
}

function Catalog({ workspace, project }: Context) {
  const windows = useNativeWindows()
  const { data: tools, problem, reload } = useCall<Tool[]>("tools")
  const { data: tasks, problem: taskProblem, reload: again } = useCall<Task[]>(windows ? null : "tasks", { kind: "install" }, all => all?.some(t => !ended(t.state)) ? 700 : undefined)
  const [removing, setRemoving] = useState<Tool | null>(null)
  const { data: support, problem: supportProblem } = useCall<ToolSupport>("tool_support")
  const [inventory, setInventory] = useState<Inventory | null>(null)
  const [detected, setDetected] = useState(false)
  const [kind, setKind] = useState("all")
  const [query, search] = useState("")
  const [installed, setInstalled] = useState(false)
  const active = tasks?.filter(t => !ended(t.state)) ?? []
  function fields(t: Tool | Integration) {
    const check = support?.checks[t.id]
    const details = "methods" in t ? [t.label, ...t.methods, t.version, t.hardware] : []
    return [t.name, ...details, t.what, t.id, ...(check?.commands ?? []), ...(check?.packages ?? [])]
  }
  function matches(t: Tool | Integration) {
    return (kind === "all" || t.kind === kind) && (!detected || markers(support?.checks[t.id], inventory).length > 0) &&
      matchesQuery(query, fields(t))
  }
  const rows = tools?.filter(t => (!installed || t.installed) && matches(t)) ?? []
  const extra = support?.extra ?? []
  const integrations = installed ? [] : extra.filter(matches)
  const total = rows.length + integrations.length
  const hiddenInstall = active.some(job => !rows.some(t => t.id === job.about.tool))
  function reset() { setKind("all"); search(""); setInstalled(false); setDetected(false) }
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
        <div className="grid min-w-0 gap-1">
          <details className="group min-w-0">
            <summary className="flex cursor-pointer items-start gap-2 rounded-sm focus-ring">
              <ChevronRight aria-hidden="true" className="mt-1 size-3 shrink-0 text-muted-foreground group-open:rotate-90" />
              <span className="min-w-0">
                <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                  <span role="heading" aria-level={windows ? 2 : 3} className="text-sm font-medium">{t.name}</span>
                  <span className="text-xs text-muted-foreground tabular-nums">{t.version}</span>
                  {!windows && t.installed && <span className="text-xs text-success">Installed</span>}
                  <Detection check={support?.checks[t.id]} inventory={inventory} />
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
          <div className="ml-5 flex flex-wrap items-center gap-x-3 gap-y-1 empty:hidden"><ToolActions tool={t} workspace={workspace} project={project} /></div>
        </div>
        {!windows && t.installable && !task && <div className="flex items-start gap-2 sm:justify-end">{t.installed ? <><span className="pt-1.5 text-xs text-muted-foreground tabular-nums">{size(t.size)}</span><Button size="sm" variant="outline" aria-label={`Remove ${t.name}`} onClick={() => setRemoving(t)}><Trash2 aria-hidden="true" />Remove</Button></> : <Button size="sm" variant="outline" aria-label={`Install ${t.name}, ${size(t.needs ?? 0)}`} disabled={act.going} onClick={() => act.run(async () => { await call("install", { tool: t.id }); again() })}><Download aria-hidden="true" />Install · {size(t.needs ?? 0)}</Button>}</div>}
        {task && <TaskLine task={task} onCancel={again} className="sm:col-span-2" />}
        {failed && !task && <ProblemNote problem={{ message: failed.reason, detail: failed.detail, link: failed.link }} className="sm:col-span-2" />}
      </li>
    )
  }

  return (
    <>
      {support && <EnvironmentCheck inventory={inventory} change={result => { setInventory(result); setDetected(false) }} />}
      <div className="grid min-w-0 gap-2">
        <ResourceSearch label="Find tools or methods" query={query} suggestions={() => [...rows, ...integrations].flatMap(fields)} search={q => {
          if (!query && q) setKind("all")
          search(q)
        }}>
          {inventory && <Button size="sm" variant="ghost" aria-pressed={detected} onClick={() => {
            if (!detected) { setKind("all"); setInstalled(false) }
            setDetected(!detected)
          }}>Detected only</Button>}
          {!windows && <Button size="sm" variant="ghost" aria-pressed={installed} onClick={() => {
            if (!installed) { setKind("all"); setDetected(false) }
            setInstalled(!installed)
          }}>Installed only</Button>}
          {hiddenInstall && <Button size="sm" variant="outline" onClick={reset}>View installation</Button>}
        </ResourceSearch>
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <SegmentedControl aria-label="Tool category" value={kind} onValueChange={value => { if (value) setKind(value) }} className="h-auto min-h-control-md flex-wrap">
            {kinds.map(k => <SegmentedControlItem key={k.id} value={k.id}>{k.title}</SegmentedControlItem>)}
          </SegmentedControl>
          {tools && <span role="status" className="text-xs text-muted-foreground">{total} of {tools.length + extra.length} tools</span>}
        </div>
      </div>
      <ProblemNote problem={problem ?? taskProblem ?? supportProblem} />
      {tools && (support || supportProblem) && !total && <NoResources reset={reset} />}
      {kind === "evaluate" && !query && !installed && !detected && <section className="grid gap-2">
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
      {kinds.map(category => {
        const group = integrations.filter(t => t.kind === category.id)
        return !!group.length && <section key={category.id} className="grid min-w-0 gap-x-8 gap-y-1 border-t pt-3 lg:grid-cols-[13rem_minmax(0,1fr)]">
          <h2 className="text-section font-semibold">{category.title} integrations</h2>
          <ul className="divide-y divide-border lg:-mt-2">{group.map(t =>
            <li key={t.id} className="flex min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 [overflow-wrap:anywhere]">
              <div className="min-w-0 flex-1 basis-64">
                <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                  <h3 className="text-sm font-medium">{t.name}</h3>
                  <Detection check={support?.checks[t.id]} inventory={inventory} />
                </div>
                <p className="text-xm text-pretty text-muted-foreground">{t.what}</p>
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 empty:hidden"><ToolActions tool={t} workspace={workspace} project={project} /></div>
            </li>)}</ul>
        </section>
      })}
      <AlertDialog open={!!removing} onOpenChange={o => { if (!o) setRemoving(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader><AlertDialogTitle>Remove {removing?.name}?</AlertDialogTitle><AlertDialogDescription>This frees {size(removing?.size ?? 0)}. Your runs stay. Reinstall this tool to query models trained with it.</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel>Keep it</AlertDialogCancel><AlertDialogAction onClick={() => { const id = removing!.id; void act.run(async () => { await call("remove", { tool: id }); reload() }) }}>Remove</AlertDialogAction></AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
