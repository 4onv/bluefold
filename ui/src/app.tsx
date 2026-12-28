import { Activity as RetainedView, lazy, Suspense, useEffect, useState } from "react"
import { Activity as Watching, BookOpen, Bot, ChartNoAxesCombined, Check, ClipboardCheck, Database, Radio, ChevronDown, ChevronRight, House, SunMoon, FileText, FolderOpen, FolderPlus, GitCompareArrows, HardDrive, Package, Route, Rows3, Server } from "lucide-react"
import { over, going, useAction, useCall, call, type Project, type Run, type Task, ended } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import { Sidebar, SidebarFooter, SidebarGroup, SidebarItem, SidebarNav, SidebarProvider, SidebarTrigger, useSidebar } from "@/components/ui/sidebar"
import { Toaster } from "@/components/ui/toast"
import { TooltipProvider } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"
import { count } from "@/lib/words"
import { CyclePage } from "@/pages/cycle"
import { cycleLink, primaryStages, stageFor, supportingStages } from "@/parts/cycle"
import type { ResearchAction, ResearchLaunch } from "@/parts/assistance"
import { ConnectPage } from "@/pages/connect"
import { EvalPage } from "@/pages/eval"
import type { Handoff } from "@/pages/examples"
import { HomePage } from "@/pages/home"
import { ComparePage, CompareStart } from "@/pages/compare"
import { ComputersPage } from "@/pages/computers"
import { ModelsPage } from "@/pages/models"
import { RunsPage } from "@/pages/runs"
import { StartPage } from "@/pages/start"
import { WatchPage } from "@/pages/watch"
import { WindowsStart } from "@/pages/windows"
import { NativeWindows, type Platform, useNativeWindows } from "@/platform"
import { AgentProvider, AgentSwitcher } from "@/parts/agent-switcher"
import { amount, ProblemNote } from "@/parts/state"
import { colorThemes, usePreferences, type Preferences } from "@/parts/preferences"
import { UpdatePill, UpdateProvider } from "@/parts/updates"
import { SettingsButton } from "@/parts/settings"
import { at, go, useRoute } from "@/route"

const RunPage = lazy(() => import("@/pages/run"))
const NewRunPage = lazy(() => import("@/pages/new-run"))
const ImprovePage = lazy(() => import("@/pages/improve"))
const ResearchPage = lazy(() => import("@/pages/research"))
const AgentsPage = lazy(() => import("@/pages/agents"))
const ToolsPage = lazy(() => import("@/pages/tools"))

const desktop = navigator.userAgent.includes("BluefoldDesktop/")
const macWindow = desktop && navigator.userAgent.includes("Macintosh")

function Theme() {
  const { prefs, update } = usePreferences()
  return <DropdownMenu>
    <DropdownMenuTrigger asChild>
      <Button variant="ghost" size="icon" aria-label="Appearance" title="Appearance" className="text-muted-foreground"><SunMoon aria-hidden="true" /></Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="min-w-40">
      <DropdownMenuLabel>Mode</DropdownMenuLabel>
      <DropdownMenuRadioGroup value={prefs.theme} onValueChange={theme => update({ theme: theme as Preferences["theme"] })}>
        <DropdownMenuRadioItem value="system">System</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="light">Light</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="dark">Dark</DropdownMenuRadioItem>
      </DropdownMenuRadioGroup>
      <DropdownMenuSeparator />
      <DropdownMenuLabel>Color theme</DropdownMenuLabel>
      <DropdownMenuRadioGroup value={prefs.colorTheme} onValueChange={colorTheme => update({ colorTheme: colorTheme as Preferences["colorTheme"] })}>
        {colorThemes.map(([value, label]) => <DropdownMenuRadioItem key={value} value={value}>{label}</DropdownMenuRadioItem>)}
      </DropdownMenuRadioGroup>
    </DropdownMenuContent>
  </DropdownMenu>
}

function NavigationToggle() {
  const { mobile, open, setOpen, collapsed, setCollapsed } = useSidebar()
  useEffect(() => {
    if (!desktop) return
    function navigate(target: string) {
      if (open && target === "sidebar") {
        setOpen(false)
        return true
      }
      if (document.querySelector('[role="dialog"], [role="menu"], [role="listbox"]')) return false
      if (target === "sidebar") {
        if (mobile) setOpen(true)
        else setCollapsed(!collapsed)
      } else if (["eval", "runs", "research", "home"].includes(target)) {
        go(target)
      } else return false
      return true
    }
    function shortcut(event: KeyboardEvent) {
      if (event.defaultPrevented || event.repeat || event.shiftKey || event.altKey || !(macWindow ? event.metaKey : event.ctrlKey)) return
      const commands: Record<string, string> = { "\\": "sidebar", "1": "eval", "2": "runs", "3": "research", "4": "home" }
      if (navigate(commands[event.key])) event.preventDefault()
    }
    const command = (event: Event) => navigate((event as CustomEvent).detail)
    if (!navigator.userAgent.includes("BluefoldNativeMenu/")) window.addEventListener("keydown", shortcut)
    window.addEventListener("bluefold-navigation", command)
    return () => {
      window.removeEventListener("keydown", shortcut)
      window.removeEventListener("bluefold-navigation", command)
    }
  }, [mobile, open, setOpen, collapsed, setCollapsed])
  return <SidebarTrigger />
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
            <DialogDescription>{fresh ? "Bluefold saves traces, labels and runs in a local project under your home folder." : "Choose an existing project or an empty folder."}</DialogDescription>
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
          <button type="button" title="Switch project" className="flex h-8 min-w-0 items-center gap-1.5 rounded-lg px-2 text-left text-sm font-semibold focus-ring hover:bg-control-hover data-[state=open]:bg-control-hover">
            <span className="max-w-64 truncate">{current?.name ?? "Projects"}</span>
            <ChevronDown aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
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
  const look = "grid gap-1.5 border-t border-border px-2 pt-3 group-data-collapsed/sidebar:hidden"
  return training ? <a href={at("runs", training.run)} className={look + " focus-ring hover:text-foreground"}>{inner}</a> : <div className={look}>{inner}</div>
}

const evalPages = ["connect", "eval", "baseline", "live", "import", "regression", "examples"]
const pages: Record<string, string> = { home: "Home", baseline: "Import agent results", connect: "Connect an agent", research: "Research", eval: "Monitor", live: "Live trace", import: "Import trace", regression: "Regression", examples: "Training examples", runs: "Runs", prepare: "Prepare data", new: "New run", improve: "Plan runs", cycle: "Improvement", compare: "Compare", watch: "Watch", tools: "Tools", models: "Models", agents: "Agents", computers: "Computers" }

export function App() {
  const route = useRoute()
  const { prefs, update } = usePreferences()
  const collapsed = prefs.sidebarCollapsed
  const [startPage] = useState(prefs.startPage)
  const { data: platform, problem: platformProblem } = useCall<Platform>("platform")
  const windows = platform === "windows"
  const [dialog, setDialog] = useState<"new" | "open" | null>(null)
  const [researchIntent, setResearchIntent] = useState<{ project: string | null; intent: ResearchLaunch }>()
  const [visitedResearch, setVisitedResearch] = useState(false)
  const [handoff, setHandoff] = useState<Handoff | null>(null)
  const [pending, setPending] = useState<{ folder: string; id?: string; from: string } | null>(null)
  const requested = route[0] ?? startPage
  const page = windows && ![...evalPages, "cycle", "home", "research", "runs", "watch", "compare", "tools", "prepare"].includes(requested) ? "runs" : requested
  const detail = page === requested ? route[1] : undefined
  const next = page === "cycle" ? "home" : evalPages.includes(page) ? "eval"
    : ["home", "research", "compare", "prepare", "new", "improve"].includes(page) ? page : "runs"
  const { data: projects, problem, reload } = useCall<Project[]>("projects")
  const project = projects?.[0]?.folder ?? null
  const research: ResearchAction = intent => {
    setResearchIntent({ project, intent })
    go("research")
  }
  const cycleFocus = page === "cycle" ? route[2] : page === "eval" ? detail : page === "regression" && detail?.startsWith("case-") ? detail.slice(5) : page === "runs" && detail ? "run:" + detail : undefined
  const fromEval = detail === "eval" && handoff?.project === project ? handoff : undefined
  const { data: runs, reload: reloadRuns } = useCall<Run[]>(project ? "runs" : null, { project }, rows => rows?.some(r => !over(r.state) && r.state !== "ready") ? 1500 : 5000)

  useEffect(() => { if (page === "research") setVisitedResearch(true) }, [page])
  useEffect(() => { if (!fromEval) setHandoff(null) }, [fromEval])
  useEffect(() => {
    if (!pending) return
    if (page !== pending.from) setPending(null)
    else if (project === pending.folder) {
      setPending(null)
      go("eval", ...(pending.id ? [pending.id] : []))
    }
  }, [pending, project, page])
  const openTraces = (folder: string, id?: string) => {
    setPending({ folder, id, from: page })
    reload()
  }
  const breadcrumb = page === "cycle" ? (detail === "workflow" ? "Workflow verification" : detail === "test" ? "Test prompt" : detail === "experiment" ? "Prompt experiment" : detail === "results" ? "Experiment results" : stageFor(detail).title) : page === "regression" && detail?.startsWith("case-") ? "Verify change" : page === "eval" && detail ? "Trace" : fromEval ? "From Eval" : detail
  useEffect(() => { document.title = `${breadcrumb ?? pages[page] ?? "Bluefold"} · Bluefold` }, [page, route])
  useEffect(() => { window.scrollTo(0, 0) }, [page, route[1], route[2]])

  if (platformProblem || (problem && !projects)) return <main className="mx-auto grid min-h-dvh max-w-lg place-items-center p-6"><ProblemNote problem={platformProblem ?? problem} className="w-full" /></main>
  if (!projects || !platform) return null

  const item = (id: string, label: string, icon: React.ReactNode, badge?: number) => <SidebarItem label={label} icon={icon} href={at(id)} active={page === id || id === "runs" && page === "new" || id === "eval" && (page === "import" || page === "connect" || page === "baseline")} badge={badge || undefined} />
  const shared = project ? { project, runs: runs ?? [] } : null
  const stage = page === "cycle" ? stageFor(detail).id : undefined

  return (
    <NativeWindows value={windows}>
      <AgentProvider>
      <TooltipProvider><SidebarProvider collapsed={collapsed} onCollapsedChange={sidebarCollapsed => update({ sidebarCollapsed })}>
        <UpdateProvider training={!!runs?.some(run => going(run.state) && !run.computer && run.origin === "made here")}>
        <header className="workspace-bar sticky top-0 z-30 flex items-center gap-1 pr-2.5" data-mac={macWindow || undefined} data-compact={collapsed || undefined}>
          <div className="sidebar-cap"><NavigationToggle /></div>
          <ProjectMenu projects={projects} onChange={reload} onProject={setDialog} next={next} />
          {(detail || page === "new") && <nav aria-label="Where you are" className="hidden min-w-0 items-center gap-1 text-xm text-muted-foreground sm:flex">
            <ChevronRight aria-hidden="true" className="size-3 shrink-0" />
            <a href={at(page === "new" ? "runs" : page)} className="shrink-0 rounded-sm px-1 py-1.5 font-medium focus-ring hover:text-foreground">{pages[page === "new" ? "runs" : page]}</a>
            <ChevronRight aria-hidden="true" className="hidden size-3 shrink-0 sm:block" />
            <span aria-current="page" className="hidden truncate px-1 sm:block">{breadcrumb ?? "New run"}</span>
          </nav>}
          <div className="min-w-2 flex-1" />
          <AgentSwitcher />
          <UpdatePill toolbar />
          <Theme />
          <SettingsButton />
        </header>
        <div className="workspace flex min-h-[calc(100dvh-var(--bar-height))]">
          <Sidebar label="Bluefold" className="sticky top-(--bar-height) h-[calc(100dvh-var(--bar-height))] w-(--sidebar-size) p-2 data-collapsed:w-[49px]">
            <SidebarNav aria-label="Workspace" className="-mx-2 gap-1 px-2 pt-0">
              <SidebarGroup>
                {item("home", "Home", <House aria-hidden="true" />)}
                {item("eval", "Monitor", <ChartNoAxesCombined aria-hidden="true" />)}
                {item("research", "Research", <BookOpen aria-hidden="true" />)}
              </SidebarGroup>
              <SidebarGroup label="Improvement">
                {primaryStages.map(({ id, title, icon: Icon }) =>
                  <SidebarItem key={id} label={title} icon={<Icon aria-hidden="true" />} href={cycleLink(id, cycleFocus)} active={stage === id} />)}
              </SidebarGroup>
              <SidebarGroup label="Evidence" secondary>
                {supportingStages.map(({ id, title, icon: Icon }) =>
                  <SidebarItem key={id} label={title} icon={<Icon aria-hidden="true" />} href={cycleLink(id, cycleFocus)} active={stage === id} />)}
                {item("live", "Live trace", <Radio aria-hidden="true" />)}
                {item("regression", "Regression", <ClipboardCheck aria-hidden="true" />)}
                {item("compare", "Compare", <GitCompareArrows aria-hidden="true" />)}
              </SidebarGroup>
              <SidebarGroup label="Train" secondary>
                {item("runs", "Runs", <Rows3 aria-hidden="true" />, runs?.length)}
                {windows ? item("prepare", "Prepare data", <FileText aria-hidden="true" />) : item("improve", "Plan runs", <Route aria-hidden="true" />)}
                {item("examples", "Training examples", <Database aria-hidden="true" />)}
                {item("watch", "Watch", <Watching aria-hidden="true" />)}
              </SidebarGroup>
              <SidebarGroup label="Workspace" secondary>
                {item("tools", "Tools", <Package aria-hidden="true" />)}
                {!windows && item("models", "Models", <HardDrive aria-hidden="true" />)}
                {!windows && item("agents", "Agents", <Bot aria-hidden="true" />)}
                {!windows && item("computers", "Computers", <Server aria-hidden="true" />)}
              </SidebarGroup>
            </SidebarNav>
            {!windows && <SidebarFooter><Activity runs={runs ?? []} /></SidebarFooter>}
            <UpdatePill />
          </Sidebar>
          <div className="workspace-pane min-w-0 flex-1 bg-background">
            {/* A PDF takes the whole pane. Research stays in the page when it is hidden, so only its own page may ask for that. */}
            <main className={cn("mx-auto w-full max-w-5xl px-4 py-5 sm:px-7", page === "research" && "has-data-[pane=full]:max-w-none has-data-[pane=full]:p-0")}>
              <Suspense fallback={<p role="status" className="text-xm text-muted-foreground">Loading…</p>}>
                {(visitedResearch || page === "research") && <RetainedView mode={page === "research" ? "visible" : "hidden"}>
                  <ResearchPage project={project} intent={researchIntent?.project === project ? researchIntent.intent : undefined} />
                </RetainedView>}
                {page === "research" ? null
                  : page === "cycle" ? <CyclePage key={JSON.stringify([project, detail, route[2], route[3]])} stage={detail === "workflow" || detail === "test" || detail === "experiment" || detail === "results" ? detail : stageFor(detail).id} focus={route[2]} project={project} runs={runs ?? []} research={research} />
                  : page === "home" ? <HomePage research={research} key={project} project={project} runs={runs} onSample={openTraces} />
                  : page === "connect" ? <ConnectPage project={projects[0]} onSaved={openTraces} onCreated={reload} />
                  : evalPages.includes(page) ? <EvalPage key={project} project={project} page={page} detail={detail} runs={runs ?? []} refresh={reload} handoff={data => { setHandoff(data); go(windows ? "prepare" : "new", "eval") }} />
                  : page === "tools" ? <ToolsPage />
                  : page === "models" ? <ModelsPage />
                  : page === "agents" ? <AgentsPage />
                  : page === "computers" ? <ComputersPage />
                  : page === "watch" ? <WatchPage project={project} path={detail} example={detail === "example" && route[2] === "sft"} />
                  : (page === "new" || windows && page === "prepare") && shared ? <NewRunPage key={project + (fromEval?.name ?? "")} {...shared} fromEval={fromEval} onChange={reloadRuns} />
                  : page === "compare" ? shared ? <ComparePage key={project} project={shared.project} /> : <CompareStart onProject={setDialog} />
                  : page === "improve" ? <ImprovePage key={project} project={project} runs={runs ?? []} open={detail === "from" ? undefined : detail} from={detail === "from" ? route[2] : undefined} onChange={reloadRuns} />
                  : !shared || page === "runs" && !detail && runs?.length === 0 ? windows
                    ? <WindowsStart ready={!!shared} page={page} onProject={setDialog} />
                    : <StartPage project={project} onChange={() => { reload(); reloadRuns() }} />
                  : !runs ? null
                  : detail ? <RunPage key={project + detail} {...shared} name={detail} onChange={reloadRuns} />
                  : <RunsPage {...shared} />}
              </Suspense>
            </main>
          </div>
        </div>
        <Toaster />
        <ProjectDialog kind={dialog} next={next} onDone={() => { setDialog(null); reload() }} />
        </UpdateProvider>
      </SidebarProvider></TooltipProvider>
      </AgentProvider>
    </NativeWindows>
  )
}
