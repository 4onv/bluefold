import { useNativeWindows } from "@/platform"
import { Activity, Plus } from "lucide-react"
import { useCall, type Project, type Run, type Session, type Verdict } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { PageHeader } from "@/components/ui/page-header"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ago, loss, madeWith, shortModel } from "@/lib/words"
import { WindowsTraining } from "@/pages/windows"
import { RunBadge } from "@/parts/state"
import { at, go } from "@/route"

/** Most right practice answers, then the lowest practice loss, among runs with the same data. The same rule as in improve.py. */
export function best(runs: Run[]) {
  const done = runs.filter(r => r.state === "finished" && (r.answers?.practice || r.practiceLossAfter !== null))
  return done.sort((a, b) => (b.answers?.practice?.matches ?? -1) - (a.answers?.practice?.matches ?? -1) || (a.practiceLossAfter ?? Infinity) - (b.practiceLossAfter ?? Infinity))[0]
}

export function Share({ count, className }: { count?: { matches: number; rows: number } | null; className?: string }) {
  if (!count) return <span className="text-subtle-foreground">none</span>
  return (
    <span className={"inline-flex items-center gap-2 tabular-nums " + (className ?? "")}>
      <span aria-hidden="true" className="h-1.5 w-14 overflow-hidden rounded-full bg-gray-alpha-150"><i className="block h-full rounded-full bg-foreground" style={{ width: `${count.matches / Math.max(1, count.rows) * 100}%` }} /></span>
      {count.matches} of {count.rows}
    </span>
  )
}

export function RunsPage({ project, runs }: { project: Project["folder"]; runs: Run[] }) {
  const windows = useNativeWindows()
  const { data: sessions } = useCall<Session[]>(windows ? null : "improvements", { project }, 5000)
  const { data: verdicts } = useCall<Record<string, Verdict>>(windows ? null : "verdicts", { project }, 5000)
  const top = best([...runs])
  const planner = (r: Run) => sessions?.find(s => r.tag?.startsWith(s.id))?.agentName ?? "You"
  return (
    <div className="grid gap-6">
      <PageHeader title="Runs" actions={windows ? <Button asChild><a href={at("watch")}><Activity aria-hidden="true" />Watch logs</a></Button> : <Button asChild><a href={at("new")}><Plus aria-hidden="true" />New run</a></Button>} />
      <div className="min-w-0 rounded-(--radius-panel) border border-border">
        <Table>
          <TableHeader><TableRow><TableHead className="pl-5">Run</TableHead><TableHead>State</TableHead><TableHead>Practice answers right</TableHead><TableHead className="text-right">Practice loss</TableHead><TableHead>Model and tool</TableHead><TableHead>{windows ? "Steps" : "Planned by"}</TableHead><TableHead className="pr-5 text-right">Made</TableHead></TableRow></TableHeader>
          <TableBody>
            {[...runs].reverse().map(r => (
              <TableRow key={r.run} className="cursor-pointer" onClick={event => { if (!(event.target as HTMLElement).closest("a")) go("runs", r.run) }}>
                <TableCell className="max-w-60 pl-5">
                  <span className="flex items-center gap-2"><a href={at("runs", r.run)} className="rounded-sm font-medium focus-ring">{r.run}</a>{runs.length > 1 && r === top && <Badge variant="outline">Best so far</Badge>}{verdicts?.[r.run] && <Badge variant={verdicts[r.run].verdict === "better" ? "success" : verdicts[r.run].verdict === "worse" ? "danger" : "secondary"}>{verdicts[r.run].verdict === "uncertain" ? "Still uncertain" : verdicts[r.run].verdict === "better" ? "Better" : "Worse"}</Badge>}</span>
                  {r.userNote && <span className="block truncate text-xs text-muted-foreground" title={r.userNote}>{r.userNote}</span>}
                </TableCell>
                <TableCell><RunBadge state={r.state} kept={r.tool === null} /></TableCell>
                <TableCell><Share count={r.answers?.practice} /></TableCell>
                <TableCell className="text-right tabular-nums">{r.practiceLossAfter === null ? <span className="text-subtle-foreground">none</span> : loss(r.practiceLossAfter)}</TableCell>
                <TableCell><span className="block max-w-52 truncate" title={r.model ?? undefined}>{r.model ? shortModel(r.model) : "not known"}</span><span className="text-xs text-muted-foreground">{madeWith(r)}</span></TableCell>
                <TableCell>{windows ? r.step ?? "–" : r.tool === null ? <span className="text-subtle-foreground">not known</span> : planner(r)}</TableCell>
                <TableCell className="pr-5 text-right text-muted-foreground">{ago(r.createdAt)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {windows && <WindowsTraining />}
    </div>
  )
}
