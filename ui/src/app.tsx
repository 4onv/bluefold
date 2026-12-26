import { useEffect, useState } from "react"
import { Activity as Watching, Bot, ChartNoAxesCombined, Check, ClipboardCheck, Database, Radio, ChevronsUpDown, FileText, FolderOpen, FolderPlus, GitCompareArrows, HardDrive, Moon, Package, Route, Rows3, Server, Sun } from "lucide-react"
import { over, going, useAction, useCall, call, type Project, type Run, type Task, ended } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import { Sidebar, SidebarFooter, SidebarGroup, SidebarHeader, SidebarItem, SidebarNav, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar"
import { Toaster } from "@/components/ui/toast"
import { TooltipProvider } from "@/components/ui/tooltip"
import { count } from "@/lib/words"
import { AgentsPage } from "@/pages/agents"
import { EvalPage } from "@/pages/eval"
import type { Handoff } from "@/pages/examples"
import { HomePage } from "@/pages/home"
import { ComparePage } from "@/pages/compare"
import { ComputersPage } from "@/pages/computers"
import { ImprovePage } from "@/pages/improve"
import { ModelsPage } from "@/pages/models"
import { NewRunPage } from "@/pages/new-run"
import { RunPage } from "@/pages/run"
import { RunsPage } from "@/pages/runs"
import { StartPage } from "@/pages/start"
import { ToolsPage } from "@/pages/tools"
import { WatchPage } from "@/pages/watch"
import { WindowsStart } from "@/pages/windows"
import { NativeWindows, type Platform, useNativeWindows } from "@/platform"
import { amount, ProblemNote } from "@/parts/state"
import { at, go, useRoute } from "@/route"

/** Two ridgelines folded into a single sheet. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={className}>
      <path fill="#61C2E8" d="M1 20 9.5 4 13 10.5 8 20Z" />
      <path fill="#2351C9" d="M9.5 4 18 20H8Z" />
      <path fill="#3598F4" d="M6 20 16.5 8 23 20Z" />
      <path fill="#2655D5" d="M16.5 8 23 20H15Z" />
    </svg>
  )
}

function Theme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"))
  function change() {
    document.documentElement.classList.toggle("dark", !dark)
    try { localStorage.setItem("bluefold-theme", dark ? "light" : "dark") } catch { /* it then holds for this window only */ }
    setDark(!dark)
  }
  return <Button variant="ghost" size="icon" aria-label={dark ? "Use light colours" : "Use dark colours"} className="text-muted-foreground" onClick={change}>{dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}</Button>
}

function ProjectDialog({ kind, onDone, next }: { kind: "new" | "open" | null; onDone: () => void; next: string }) {
  const windows = useNativeWindows()
  const [text, setText] = useState("")
  const { going, problem, run, clear } = useAction()
  useEffect(() => { setText(""); clear() }, [kind, clear])
  const fresh = kind === "new"
  return (
    <Dialog open={kind !== null} onOpenChange={open => { if (!open) onDone() }}>
      <DialogContent>
        <form className="grid gap-5" onSubmit={event => { event.preventDefault(); void run(async () => { await call(fresh ? "make_project" : "open_project", fresh ? { name: text } : { folder: text }); onDone(); go(next) }) }}>
          <DialogHeader>
            <DialogTitle>{fresh ? "New project" : "Open a folder"}</DialogTitle>
            <DialogDescription>{fresh ? "A folder in Bluefold, in your home folder. Traces, labels, runs and answers are kept there." : "A folder that holds a project already, or a new one."}</DialogDescription>
          </DialogHeader>
          <Field>
            <FieldLabel htmlFor="project">{fresh ? "Name" : "Folder"}</FieldLabel>
            <Input id="project" autoFocus autoComplete="off" spellCheck={false} value={text} onChange={e => setText(e.target.value)} placeholder={fresh ? "Support mail" : windows ? "C:\\Projects\\Support" : "~/work/support-mail"} />
            {!fresh && <FieldDescription>The full path, or one that starts with ~</FieldDescription>}
          </Field>
          <ProblemNote problem={problem} />
          <DialogFooter><Button type="button" variant="outline" onClick={onDone}>Cancel</Button><Button type="submit" loading={going} disabled={!text.trim()}>{fresh ? "Create" : "Open"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function ProjectMenu({ projects, onChange, onProject, next }: { projects: Project[]; onChange: () => void; onProject: (kind: "new" | "open") => void; next: string }) {
  const current = projects[0]
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className="mb-4 flex h-9 w-full min-w-0 items-center gap-2 rounded-(--radius-control) border border-outline-border bg-background px-2 text-left text-sm font-medium focus-ring transition-colors hover:border-outline-border-hover group-data-collapsed/sidebar:px-[7px]">
            <FolderOpen aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate group-data-collapsed/sidebar:sr-only">{current?.name ?? "No project"}</span>
            <ChevronsUpDown aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground group-data-collapsed/sidebar:hidden" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          {projects.length > 0 && <DropdownMenuLabel>Projects</DropdownMenuLabel>}
          {projects.slice(0, 8).map(p => (
            <DropdownMenuItem key={p.folder} onSelect={() => { void call("open_project", { folder: p.folder }).then(() => { onChange(); go(next) }) }}>
              <span className="min-w-0 flex-1 truncate" title={p.folder}>{p.name}</span>{p === current && <Check aria-label="Open now" className="ml-auto" />}
            </DropdownMenuItem>
          ))}
          {projects.length > 0 && <DropdownMenuSeparator />}
          <DropdownMenuItem onSelect={() => onProject("new")}><FolderPlus aria-hidden="true" />New project</DropdownMenuItem>
          <DropdownMenuItem onSelect={() => onProject("open")}><FolderOpen aria-hidden="true" />Open a folder</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  )
}

/** What the computer is busy with, always in the same corner. */
function Activity({ runs }: { runs: Run[] }) {
  const { data: tasks } = useCall<Task[]>("tasks", {}, 2000)
  const training = runs.find(r => going(r.state))
  const task = tasks?.find(t => !ended(t.state) && t.kind !== "ask" && t.kind !== "count")
  if (!training && !task) return null
  const what = training ? `${training.state === "waiting" ? "Waiting" : "Training"} ${training.run}` : task!.reason
  const done = training ? training.step : task!.done, total = training ? training.totalSteps : task!.total
  const far = training ? training.step !== null && training.totalSteps ? `${training.step} of ${count(training.totalSteps, "step")}` : "Loading the model" : amount(task!)
  const inner = (
    <>
      <span className="flex items-baseline justify-between gap-2 text-xm font-medium"><span className="truncate">{what}</span></span>
      <Progress aria-label={what} value={done !== null && total ? done : undefined} max={total ?? undefined} />
      {far && <span className="truncate text-xs text-muted-foreground tabular-nums">{far}</span>}
    </>
  )
  const look = "grid gap-1.5 rounded-xl border border-border bg-background p-3 group-data-collapsed/sidebar:hidden"
  return training ? <a href={at("runs", training.run)} className={look + " focus-ring transition-shadow hover:shadow-raised"}>{inner}</a> : <div className={look}>{inner}</div>
}

const evalPages = ["eval", "live", "import", "regression", "examples"]
const pages: Record<string, string> = { home: "Home", eval: "Monitor", live: "Live trace", import: "Import trace", regression: "Regression", examples: "Training examples", runs: "Runs", prepare: "Prepare data", new: "New run", improve: "Improve", compare: "Compare", watch: "Watch", tools: "Tools", models: "Models", agents: "Agents", computers: "Computers" }

export function App() {
  const route = useRoute()
  const { data: platform, problem: platformProblem } = useCall<Platform>("platform")
  const windows = platform === "windows"
  const [dialog, setDialog] = useState<"new" | "open" | null>(null)
  const [handoff, setHandoff] = useState<Handoff | null>(null)
  const requested = route[0] ?? "home"
  const page = windows && ![...evalPages, "home", "runs", "watch", "compare", "tools", "prepare"].includes(requested) ? "runs" : requested
  const detail = page === requested ? route[1] : undefined
  const next = evalPages.includes(page) ? "eval" : windows && (page === "compare" || page === "prepare") ? page : "runs"
  const { data: projects, problem, reload } = useCall<Project[]>("projects")
  const project = projects?.[0]?.folder ?? null
  const fromEval = detail === "eval" && handoff?.project === project ? handoff : undefined
  const { data: runs, reload: reloadRuns } = useCall<Run[]>(project ? "runs" : null, { project }, rows => rows?.some(r => !over(r.state) && r.state !== "ready") ? 1500 : 5000)

  useEffect(() => { if (!fromEval) setHandoff(null) }, [fromEval])
  const breadcrumb = page === "eval" && detail ? "Trace" : fromEval ? "From Eval" : detail
  useEffect(() => { document.title = `${breadcrumb ?? pages[page] ?? "Bluefold"} · Bluefold` }, [page, route])
  useEffect(() => { window.scrollTo(0, 0) }, [page, route[1]])

  if (platformProblem || (problem && !projects)) return <main className="mx-auto grid min-h-dvh max-w-lg place-items-center p-6"><ProblemNote problem={platformProblem ?? problem} className="w-full" /></main>
  if (!projects || !platform) return null

  const item = (id: string, label: string, icon: React.ReactNode, badge?: number) => <SidebarItem label={label} icon={icon} href={at(id)} active={page === id || id === "runs" && page === "new" || id === "eval" && page === "import"} badge={badge || undefined} />
  const shared = project ? { project, runs: runs ?? [] } : null

  return (
    <NativeWindows value={windows}>
      <TooltipProvider><SidebarProvider>
        <div className="flex min-h-dvh">
          <Sidebar label="Bluefold" className="sticky top-0 h-dvh">
            <SidebarHeader className="mb-3 text-foreground"><a href={at("home")} className="flex items-center gap-2 rounded-sm focus-ring" aria-label="Bluefold home"><Mark className="size-5 shrink-0" /><span className="text-base font-semibold tracking-tight group-data-collapsed/sidebar:sr-only">Bluefold</span></a></SidebarHeader>
            <ProjectMenu projects={projects} onChange={reload} onProject={setDialog} next={next} />
            <SidebarNav>
              <SidebarGroup label="Eval">
                {item("eval", "Monitor", <ChartNoAxesCombined aria-hidden="true" />)}
                {item("live", "Live trace", <Radio aria-hidden="true" />)}
                {item("regression", "Regression", <ClipboardCheck aria-hidden="true" />)}
                {item("compare", "Compare", <GitCompareArrows aria-hidden="true" />)}
              </SidebarGroup>
              <SidebarGroup label="Train">
                {item("runs", "Runs", <Rows3 aria-hidden="true" />, runs?.length)}
                {windows ? item("prepare", "Prepare data", <FileText aria-hidden="true" />) : item("improve", "Improve", <Route aria-hidden="true" />)}
                {item("examples", "Training examples", <Database aria-hidden="true" />)}
                {item("watch", "Watch", <Watching aria-hidden="true" />)}
              </SidebarGroup>
              <SidebarGroup label="On this computer">
                {item("tools", "Tools", <Package aria-hidden="true" />)}
                {!windows && item("models", "Models", <HardDrive aria-hidden="true" />)}
              </SidebarGroup>
              {!windows && <SidebarGroup label="Connected by you">
                {item("agents", "Agents", <Bot aria-hidden="true" />)}
                {item("computers", "Computers", <Server aria-hidden="true" />)}
              </SidebarGroup>}
            </SidebarNav>
            {!windows && <SidebarFooter><Activity runs={runs ?? []} /></SidebarFooter>}
          </Sidebar>
          <div className="min-w-0 flex-1">
            <header className="sticky top-0 z-10 flex h-13 items-center gap-1 border-b border-border bg-background/90 px-3 backdrop-blur-md sm:px-5">
              <SidebarTrigger />
              <nav aria-label="Where you are" className="flex min-w-0 flex-1 items-center gap-2 text-sm">
                <a href={at(page === "new" ? "runs" : page)} className="rounded-sm px-1 font-medium focus-ring">{pages[page === "new" ? "runs" : page] ?? "Bluefold"}</a>
                {(detail || page === "new") && <><span aria-hidden="true" className="text-subtle-foreground">/</span><span aria-current="page" className="truncate text-muted-foreground">{breadcrumb ?? "New run"}</span></>}
              </nav>
              <Theme />
            </header>
            <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-8">
              {page === "home" ? <HomePage />
                : evalPages.includes(page) ? <EvalPage key={project} project={project} page={page} detail={detail} runs={runs ?? []} refresh={reload} handoff={data => { setHandoff(data); go(windows ? "prepare" : "new", "eval") }} />
                : page === "tools" ? <ToolsPage />
                : page === "models" ? <ModelsPage />
                : page === "agents" ? <AgentsPage />
                : page === "computers" ? <ComputersPage />
                : page === "watch" ? <WatchPage project={project} path={detail} />
                : (page === "new" || windows && page === "prepare") && shared ? <NewRunPage key={project + (fromEval?.name ?? "")} {...shared} fromEval={fromEval} onChange={reloadRuns} />
                : page === "compare" && shared ? <ComparePage key={project} project={shared.project} />
                : !shared || page === "runs" && !detail && runs?.length === 0 ? windows
                  ? <WindowsStart ready={!!shared} page={page} onProject={setDialog} />
                  : <StartPage project={project} onChange={() => { reload(); reloadRuns() }} />
                : !runs ? null
                : page === "improve" ? <ImprovePage key={project} {...shared} open={detail} onChange={reloadRuns} />
                : detail ? <RunPage key={project + detail} {...shared} name={detail} onChange={reloadRuns} />
                : <RunsPage {...shared} />}
            </main>
          </div>
        </div>
        <Toaster />
        <ProjectDialog kind={dialog} next={next} onDone={() => { setDialog(null); reload() }} />
      </SidebarProvider></TooltipProvider>
    </NativeWindows>
  )
}
