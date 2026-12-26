import { useNativeWindows } from "@/platform"
import { useEffect, useState } from "react"
import { Download, ExternalLink, Trash2 } from "lucide-react"
import { call, ended, exportsJobs, useAction, useCall, type Task, type Tool } from "@/api"
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { at } from "@/route"
import { size } from "@/lib/words"
import { ProblemNote, TaskLine } from "@/parts/state"

const kinds: { id: Tool["kind"]; title: string; text: string }[] = [
  { id: "train", title: "Train", text: "Make the model better at your examples." },
  { id: "evaluate", title: "Evaluate", text: "Ask many questions and score the answers." },
  { id: "watch", title: "Watch", text: "Follow the numbers of a run." },
  { id: "data", title: "Data", text: "Collect, check and make examples." },
  { id: "serve", title: "Serve", text: "Use the finished model." },
]

export function ToolsPage() {
  const windows = useNativeWindows()
  const { data: tools, reload } = useCall<Tool[]>("tools")
  const { data: tasks, reload: again } = useCall<Task[]>(windows ? null : "tasks", { kind: "install" }, all => all?.some(t => !ended(t.state)) ? 700 : undefined)
  const [removing, setRemoving] = useState<Tool | null>(null)
  const act = useAction()
  const done = tasks?.filter(t => ended(t.state)).length ?? 0
  useEffect(() => { if (done) reload() }, [done, reload])

  const row = (t: Tool) => {
    const task = tasks?.find(x => !ended(x.state) && x.about.tool === t.id)
    const failed = tasks?.find(x => x.state === "failed" && x.about.tool === t.id && !t.installed)
    const why = !windows && t.kind === "train" && (t.installable || exportsJobs(t)) ? Object.values(t.runs).find(r => !r.canRun)?.why : null
    const hardware = (t.kind === "train" || t.kind === "serve") && !t.hardware.startsWith("not stated") ? t.hardware[0].toUpperCase() + t.hardware.slice(1) : null
    return (
      <li key={t.id} className="grid gap-x-6 gap-y-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1"><h4 className="text-sm font-medium">{t.name}</h4><span className="text-xs text-muted-foreground tabular-nums">{t.version}</span>{t.methods.length > 0 && <span className="text-xs text-muted-foreground">{t.methods.map(m => m.length > 4 ? m : m.toUpperCase()).join(", ")}</span>}</div>
          <p className="mt-0.5 max-w-[72ch] text-sm text-pretty">{[t.what, !windows && t.connect].filter(Boolean).join(" ")}</p>
          <p className="mt-1 max-w-[84ch] text-xs text-pretty text-muted-foreground">{[hardware, t.license, why ?? t.note, t.tested && `Tested: ${t.tested}`].filter(Boolean).map(x => x!.replace(/\.$/, "")).join(". ")}. <a href={t.link} target="_blank" rel="noreferrer" aria-label={`Source of ${t.name}`} className="inline-flex items-center gap-0.5 underline underline-offset-2">Source<ExternalLink aria-hidden="true" className="size-3" /></a></p>
        </div>
        {!windows && t.installable && !task && <div className="flex items-start gap-2 sm:justify-end">{t.installed ? <><span className="pt-1.5 text-xs text-muted-foreground tabular-nums">{size(t.size)}</span><Button size="sm" variant="outline" onClick={() => setRemoving(t)}><Trash2 aria-hidden="true" />Remove</Button></> : <Button size="sm" variant="outline" disabled={act.going} onClick={() => act.run(async () => { await call("install", { tool: t.id }); again() })}><Download aria-hidden="true" />Install, {size(t.needs ?? 0)}</Button>}</div>}
        {task && <TaskLine task={task} onCancel={again} className="sm:col-span-2" />}
        {failed && !task && <ProblemNote problem={{ message: failed.reason, detail: failed.detail, link: failed.link }} className="sm:col-span-2" />}
      </li>
    )
  }

  return (
    <div className="grid gap-10">
      <PageHeader title="Tools" description={windows ? "On Windows, open evaluation results in Compare and training logs in Watch. This catalog also includes tools you can use with Bluefold on Linux or macOS." : "A tool that Bluefold installs gets an environment of its own, with fixed versions, so it cannot break another tool or your own Python. The others stay as you have them."} />
      <section className="grid gap-3">
        <SectionHeader title="Agent evaluation" description="Read Codex and Claude Code event streams or OpenTelemetry traces from other agents. Local checks work without a sign-in." />
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline"><a href={at("import")}>Import trace</a></Button>
          <Button asChild variant="outline"><a href={at("live")}>Follow a live log</a></Button>
          {!windows && <Button asChild variant="outline"><a href={at("agents")}>Connect a reviewer</a></Button>}
          <Button asChild variant="outline"><a href={at("regression")}>Compare versions</a></Button>
        </div>
      </section>
      <ProblemNote problem={act.problem} />
      {kinds.map(k => {
        const rows = tools?.filter(t => t.kind === k.id) ?? []
        return rows.length > 0 && (
          <section key={k.id} className="grid gap-4">
            <SectionHeader title={k.title} description={k.text} />
            {windows ? <ul className="divide-y divide-border border-t border-border">{rows.map(row)}</ul> : [...new Set(rows.map(t => t.label))].map(label => {
              const some = rows.filter(t => t.label === label)
              return (
                <div key={label} className="grid gap-x-8 gap-y-1 border-t border-border pt-4 lg:grid-cols-[13rem_minmax(0,1fr)]">
                  <div><h3 className="text-sm font-medium">{label}</h3><p className="mt-1 max-w-[72ch] text-sm text-pretty text-muted-foreground">{some[0].how}</p></div>
                  <ul className="divide-y divide-border lg:-mt-3">{some.map(row)}</ul>
                </div>
              )
            })}
          </section>
        )
      })}
      <AlertDialog open={!!removing} onOpenChange={o => { if (!o) setRemoving(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader><AlertDialogTitle>Remove {removing?.name}?</AlertDialogTitle><AlertDialogDescription>This frees {size(removing?.size ?? 0)}. Your runs stay. To ask a model trained with it, you have to install it again.</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel>Keep it</AlertDialogCancel><AlertDialogAction onClick={() => { const id = removing!.id; void act.run(async () => { await call("remove", { tool: id }); reload() }) }}>Remove</AlertDialogAction></AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
