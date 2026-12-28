import { useWorkspaceField } from "@/parts/workspace-memory"
import { matching, NoMatches, RecordSearch } from "@/parts/model-review"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useNativeWindows } from "@/platform"
import { Activity, Plus } from "lucide-react"
import { going, useCall, type Project, type Run, type Session, type Verdict } from "@/api"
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
  const [query, setQuery] = useWorkspaceField("runs.query", "")
  const [filter, setFilter] = useWorkspaceField("runs.filter", "all")
  const [sort, setSort] = useWorkspaceField("runs.sort", "newest")
  const top = best(runs)
  const planner = (r: Run) => sessions?.find(s => r.tag?.startsWith(s.id))?.agentName ?? "you"
  const matches = matching(query)
  const visible = runs.filter(r => (filter === "all" || (filter === "active" ? going(r.state) :
    filter === "issues" ? ["failed", "stopped"].includes(r.state) : r.state === filter)) &&
    matches(r.run, r.tool, r.model, r.method, r.userNote, r.computer, planner(r))).reverse()
  if (sort === "loss") visible.sort((a, b) => (a.practiceLossAfter ?? Infinity) - (b.practiceLossAfter ?? Infinity))
  if (sort === "score") {
    const accuracy = (r: Run) => r.answers?.practice?.rows ? r.answers.practice.matches / r.answers.practice.rows : -1
    visible.sort((a, b) => accuracy(b) - accuracy(a))
  }
  return (
    <div className="grid min-w-0 grid-cols-1 gap-4">
      <PageHeader title="Runs" actions={windows ? <Button asChild><a href={at("watch")}><Activity aria-hidden="true" />Watch logs</a></Button> : <Button asChild><a href={at("new")}><Plus aria-hidden="true" />New run</a></Button>} />
      <RecordSearch label="Search runs, models and notes" query={query} change={setQuery} found={visible.length} total={runs.length}>
        <Select value={filter} onValueChange={setFilter}>
          <SelectTrigger size="sm" aria-label="Run status"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All states</SelectItem>
            <SelectItem value="active">Active</SelectItem>
            <SelectItem value="ready">Not started</SelectItem>
            <SelectItem value="finished">Finished</SelectItem>
            <SelectItem value="issues">Failed or stopped</SelectItem>
          </SelectContent>
        </Select>
        <Select value={sort} onValueChange={setSort}>
          <SelectTrigger size="sm" aria-label="Sort runs"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="newest">Newest first</SelectItem>
            <SelectItem value="score">Highest accuracy</SelectItem>
            <SelectItem value="loss">Lowest loss</SelectItem>
          </SelectContent>
        </Select>
      </RecordSearch>
      {!visible.length ? <NoMatches reset={() => { setQuery(""); setFilter("all") }} /> :
      <div className="@container/runs min-w-0 border-y border-border">
        <Table className="@max-[46rem]/runs:block">
          <TableHeader className="@max-[46rem]/runs:sr-only"><TableRow><TableHead>Run</TableHead><TableHead>State</TableHead><TableHead>Practice score</TableHead><TableHead className="text-right">Practice loss</TableHead><TableHead>Model and tool</TableHead><TableHead className="text-right">Created</TableHead></TableRow></TableHeader>
          <TableBody className="@max-[46rem]/runs:block">
            {visible.map(r => (
              <TableRow key={r.run} className="cursor-pointer @max-[46rem]/runs:grid @max-[46rem]/runs:grid-cols-[minmax(0,1fr)_auto] @max-[46rem]/runs:items-start @max-[46rem]/runs:gap-x-2 @max-[46rem]/runs:gap-y-1.5 @max-[46rem]/runs:py-3 @max-[46rem]/runs:*:min-w-0 @max-[46rem]/runs:*:p-0" onClick={event => { if (!(event.target as HTMLElement).closest("a")) go("runs", r.run) }}>
                <TableCell className="max-w-60">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1"><a href={at("runs", r.run)} className="truncate rounded-sm font-medium focus-ring" title={r.run}>{r.run}</a>{runs.length > 1 && r === top && <Badge variant="outline">Best on practice</Badge>}{verdicts?.[r.run] && <Badge variant={verdicts[r.run].verdict === "better" ? "success" : verdicts[r.run].verdict === "worse" ? "danger" : "secondary"}>{verdicts[r.run].verdict === "uncertain" ? "Still uncertain" : verdicts[r.run].verdict === "better" ? "Better" : "Worse"}</Badge>}</span>
                  {r.userNote && <span className="block truncate text-xs text-muted-foreground" title={r.userNote}>{r.userNote}</span>}
                </TableCell>
                <TableCell className="@max-[46rem]/runs:text-right"><RunBadge state={r.state} kept={r.tool === null} />{windows && r.step != null && <span className="block text-xs text-muted-foreground">Step {r.step}</span>}</TableCell>
                <TableCell className="@max-[46rem]/runs:flex @max-[46rem]/runs:items-center @max-[46rem]/runs:gap-2 @max-[46rem]/runs:text-xs">
                  <span className="text-muted-foreground @min-[46rem]/runs:hidden">Practice</span>
                  <Share count={r.answers?.practice} className="@max-[46rem]/runs:[&>span]:hidden" />
                </TableCell>
                <TableCell className="text-right tabular-nums @max-[46rem]/runs:text-xs">
                  <span className="mr-2 text-muted-foreground @min-[46rem]/runs:hidden">Loss</span>
                  {r.practiceLossAfter === null ? <span className="text-subtle-foreground">none</span> : loss(r.practiceLossAfter)}</TableCell>
                <TableCell className="@max-[46rem]/runs:text-xs"><span className="block max-w-52 truncate" title={r.model ?? undefined}>{r.model ? shortModel(r.model) : "not known"}</span><span className="block truncate text-xs text-muted-foreground">{madeWith(r)}</span></TableCell>
                <TableCell className="text-right text-muted-foreground @max-[46rem]/runs:max-w-36 @max-[46rem]/runs:text-xs @max-[46rem]/runs:whitespace-normal @max-[46rem]/runs:[overflow-wrap:anywhere]">{ago(r.createdAt)}{!windows && r.tool !== null && <span className="block text-xs">Planned by {planner(r)}</span>}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>}
      {windows && <WindowsTraining />}
    </div>
  )
}
