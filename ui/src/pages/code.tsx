import { Activity, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { ArrowRight, Bot, Bug, Check, ChevronDown, CodeXml, Files, FolderOpen, GitCompareArrows, LockKeyhole, MessageSquare, PanelRight, Plus, RotateCcw, TestTube2, X } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { count } from "@/lib/words"
import { Approval } from "@/parts/agent-approval"
import { profileName, useAgentChoice } from "@/parts/agent-switcher"
import { LiveTurn, TurnInput } from "@/parts/turn-input"
import { CodeComposer, requestText, type Feedback } from "@/parts/code-composer"
import { CodeDiff, type Change } from "@/parts/code-diff"
import { CodeExplorer } from "@/parts/code-explorer"
import type { CodeIntent } from "@/parts/code-launch"
import { CodePanes, LocalSource, ReviewRequest, type Preview } from "@/parts/code-panes"
import { DraftChecks } from "@/parts/draft-checks"
import { ProblemNote } from "@/parts/state"
import { at } from "@/route"

type Folder = { root: string; files: string[]; truncated: boolean }
type Draft = { id: string; changes: Change[]; summary: string; agent: string; steers?: string[] }
type Turn = { request: string; reply: Draft }
type Task = CodeIntent & { id: number; folder?: Folder; title?: string; waiting?: boolean }
const discard = (id: string) => call("discard_code", { id })
const basename = (path: string) => path.split("/").pop() || path

function Start({ initial, instruction, change, open, action }: {
  initial: string; instruction: string; change: (value: string) => void; open: (folder: Folder) => void; action: ReturnType<typeof useAction>
}) {
  const [path, setPath] = useState(initial)
  const pick = window.bluefoldChooseAgentFolder
  const load = async (path: string) => open(await call<Folder>("code_project", { path: path.trim() }))
  return <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-5">
    <form className="mx-auto my-auto grid w-full max-w-xl gap-4 pt-6 pb-[10vh]" onSubmit={event => {
      event.preventDefault()
      if (path.trim() && !action.going) void action.run(() => load(path))
    }}>
      <div className="flex items-center gap-2.5">
        <CodeXml className="size-6 text-muted-foreground" /><h1 className="text-xl font-semibold tracking-tight">What would you like to change?</h1>
      </div>
      <div className="overflow-hidden rounded-2xl border border-outline-border bg-field-surface shadow-sm focus-within:border-input-focus">
        <Textarea aria-label="Describe a change" value={instruction} onChange={e => change(e.target.value)} maxLength={8000}
          className="max-h-[26dvh] min-h-28 resize-none rounded-none border-0 bg-transparent p-4 text-sm focus-visible:ring-0"
          placeholder="Describe a bug, a refactor, or a test you want to add…" />
        <div className="flex min-w-0 flex-wrap items-center gap-1.5 border-t bg-muted/30 p-2.5">
          <div className="relative min-w-40 flex-1">
            <FolderOpen className="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input size="sm" aria-label="Source folder" className="pl-8 text-xm md:text-xm" value={path} disabled={action.going}
              autoComplete="off" spellCheck={false} placeholder="~/work/my-agent" onChange={e => { action.clear(); setPath(e.target.value) }} />
          </div>
          {pick && <Button type="button" variant="ghost" size="sm" disabled={action.going} onClick={() => void action.run(async () => {
            const chosen = await pick()
            if (chosen) { setPath(chosen); await load(chosen) }
          })}>Choose folder</Button>}
          <Button type="submit" size="sm" loading={action.going} disabled={!path.trim()}>Open folder<ArrowRight /></Button>
        </div>
      </div>
      <p className="flex items-start gap-2 text-xs leading-5 text-muted-foreground"><LockKeyhole className="mt-0.5 size-3.5 shrink-0" />
        Files stay local until you choose what to send. Review the diff before applying changes.</p>
    </form>
  </div>
}

function Conversation({ turns, pending, undo, reveal, suggest, attached }: {
  turns: Turn[]; pending?: string; undo?: string; reveal: () => void; suggest: (value: string) => void; attached: number
}) {
  const log = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (log.current && (turns.length || pending)) log.current.scrollTop = log.current.scrollHeight
  }, [turns.length, pending, undo])
  if (!turns.length && !pending) return <div className="flex min-h-0 flex-1 overflow-auto p-4">
    <div className="m-auto grid max-w-sm justify-items-center gap-2 text-center">
      <CodeXml className="mb-1 size-7 text-muted-foreground" />
      <h2 className="text-base font-semibold tracking-tight">Start a code task</h2>
      <p className="max-w-72 leading-5 text-muted-foreground">{attached
        ? "Describe the result you want. You’ll see the exact request before sending."
        : "Attach files from the tree or type @ in your message. Click a filename to read it first."}</p>
      <div className="mt-2 flex flex-wrap justify-center gap-1.5">
        <Button size="sm" variant="outline" onClick={() => suggest("Fix the bug where ")}><Bug />Fix a bug</Button>
        <Button size="sm" variant="outline" onClick={() => suggest("Add regression tests for ")}><TestTube2 />Add tests</Button>
        <Button size="sm" variant="outline" onClick={() => suggest("Refactor the selected code without changing its behavior. Focus on ")}><CodeXml />Refactor</Button>
      </div>
    </div>
  </div>
  const message = (text: string) => <p className="ml-auto w-fit max-w-[94%] rounded-2xl rounded-br-md bg-muted px-3.5 py-2.5 whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</p>
  return <div ref={log} className="min-h-0 flex-1 overflow-auto overscroll-contain">
    <div className="mx-auto grid max-w-3xl gap-6 px-5 py-6 leading-relaxed">
      {turns.map(({ request, reply }, i) => <div key={reply.id} className="grid min-w-0 gap-3">
        {message(request)}
        {reply.steers?.map((text, j) => <div key={j}>{message(text)}</div>)}
        <div className="flex items-center gap-2 pt-2 font-medium"><Bot className="size-4 shrink-0 text-muted-foreground" /><span className="min-w-0 [overflow-wrap:anywhere]">{reply.agent}</span></div>
        <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{reply.summary}</p>
        {!reply.changes.length ? <p role="status" className="text-muted-foreground">No changes proposed.</p> :
          i === turns.length - 1 && !pending && <button onClick={reveal} className="flex min-w-0 flex-wrap items-center gap-2 rounded-lg border px-3 py-2 text-xs focus-ring hover:bg-control-hover">
            <GitCompareArrows className="size-4 text-muted-foreground" />
            <span className="mr-auto font-medium">{undo ? "Applied" : "Review"} · {count(reply.changes.length, "file")}</span>
            <span className="font-mono text-success">+{reply.changes.reduce((sum, f) => sum + f.added, 0)}</span>
            <span className="font-mono text-destructive">−{reply.changes.reduce((sum, f) => sum + f.removed, 0)}</span>
            <ArrowRight className="size-3.5 text-muted-foreground" />
          </button>}
      </div>)}
      {pending && message(pending)}
    </div>
  </div>
}

function Workspace({ task, project, tabs, update, start, close }: {
  task: Task; project: string | null; tabs: ReactNode; update: (patch: Partial<Task>) => void
  start: (next: CodeIntent) => void; close: () => void
}) {
  const { folder, plan } = task
  const [instruction, setInstruction] = useState(plan?.instruction ?? "")
  const [selected, select] = useState<string[]>([])
  const [feedback, setFeedback] = useState<Feedback[]>([])
  const [preview, setPreview] = useState<Preview>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [undo, setUndo] = useState<string>()
  const [note, setNote] = useState("")
  const [confirm, setConfirm] = useState(false)
  const [visible, show] = useState(true)
  const [pane, setPane] = useState<"files" | "source" | "diff">("files")
  const [source, setSource] = useState("")
  const [active, setActive] = useState("")
  const input = useRef<HTMLTextAreaElement>(null)
  const { ask, agents } = useAgentChoice()
  const [live, setLive] = useState<LiveTurn>()
  const action = useAction()
  const busy = action.going
  const draft = turns.at(-1)?.reply
  const request = requestText(instruction, feedback)
  const verify = plan?.regression ? at("regression", "case-" + plan.id) : at("cycle", "verify")
  const { data, problem } = useCall<Folder>(task.source && !folder ? "code_project" : null, { path: task.source })
  useEffect(() => { if (data && !folder) update({ folder: data }) }, [data, folder])
  function reveal(next: typeof pane) { setPane(next); show(true) }
  function view(path: string) { setSource(path); reveal("source") }
  function toggle(path: string) {
    action.clear()
    select(paths => paths.includes(path) ? paths.filter(p => p !== path) : paths.length < 8 ? [...paths, path] : paths)
  }
  function reset(message: string) {
    update({ title: undefined })
    setInstruction("")
    setFeedback([])
    setTurns([])
    setUndo(undefined)
    setNote(message)
    setSource("")
    reveal("files")
  }
  function prepare() {
    if (!folder || busy || !request || !selected.length || request.length > 8000) return
    void action.run(async () => {
      setNote("")
      if (!draft) update({ title: request.split("\n")[0].slice(0, 64) })
      setPreview(await call<Preview>("code_preview", { root: folder.root, files: selected, instruction: request, revision: draft?.id }))
      show(true)
    })
  }
  const header = <div className="flex h-11 shrink-0 items-center gap-1 border-y px-2">
    {folder && <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="ghost" className="max-w-[38%] shrink" title={folder.root} aria-label="Change folder">
          <FolderOpen className="text-muted-foreground" /><span className="truncate">{basename(folder.root)}</span><ChevronDown className="size-3 text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="max-w-[min(22rem,90vw)]">
        <DropdownMenuLabel className="break-all whitespace-normal">{folder.root}</DropdownMenuLabel>
        <DropdownMenuItem onSelect={() => start({ source: folder.root })}><Plus />New task in this folder</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => start({})}><FolderOpen />Open another folder</DropdownMenuItem>
        {plan && <DropdownMenuItem onSelect={() => start({ plan })}><GitCompareArrows />Use plan in another folder</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>}
    {tabs ?? <div className="min-w-0 flex-1 truncate pl-1 text-xs text-muted-foreground">{folder ? task.title || "New task" : "Code"}</div>}
    {folder && <Button size="icon-sm" variant="ghost" title="New task" aria-label="New task" onClick={() => start({ source: folder.root })}><Plus /></Button>}
    {plan && <Button size="xs" variant="outline" asChild className="max-w-[23%]"><a href={at("cycle", "improve", plan.id)}><span className="truncate">Plan · {plan.name}</span></a></Button>}
    {folder && !preview && <Button size="icon-sm" variant="ghost" title={visible ? "Hide panel" : "Show panel"} aria-label="Toggle code panel" aria-expanded={visible} onClick={() => show(!visible)}><PanelRight /></Button>}
    {(folder || tabs) && <Button size="icon-sm" variant="ghost" aria-label="Close task" title="Close task" disabled={busy} onClick={() => {
      if (instruction.trim() || selected.length || draft || preview) setConfirm(true)
      else close()
    }}><X /></Button>}
  </div>
  const review = draft && <div className="flex min-h-0 min-w-0 flex-1 flex-col">
    {!!draft.changes.length && <CodeDiff key={draft.id} changes={draft.changes} active={active} onActive={setActive}
      comment={undo ? undefined : (path, line, side, text) => {
        setFeedback(current => [...current, { path, line, side, text }])
        input.current?.focus({ preventScroll: true })
      }} />}
    {!undo && <div className="flex max-h-[54%] shrink-0 flex-col border-t bg-background">
      {!!draft.changes.length && <div className="min-h-0 overflow-auto overscroll-contain px-3 pt-3">
        <DraftChecks key={draft.id} id={draft.id} action={action} />
      </div>}
      <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 p-3">
        <span className="mr-auto text-xs text-muted-foreground">Nothing written yet</span>
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => void action.run(async () => {
          await discard(draft.id)
          reset("Draft discarded. Your files are unchanged.")
          setInstruction(turns[0].request)
        })}>Discard</Button>
        {!!draft.changes.length && <Button size="sm" disabled={busy} onClick={() => void action.run(async () => {
          const saved = await call<{ undo: string }>("apply_code", { id: draft.id, approved: true })
          setUndo(saved.undo)
        })}><Check />Apply changes</Button>}
      </div>
    </div>}
  </div>
  const panel = folder && <>
    {preview && <ReviewRequest key={preview.id} preview={preview} />}
    <Activity mode={preview ? "hidden" : "visible"}>
      <div className="flex shrink-0 items-center gap-1 border-b px-2 py-1.5">
        <Button size="sm" variant="ghost" aria-pressed={pane !== "diff"} onClick={() => reveal("files")}><Files />Files</Button>
        {draft && <Button size="sm" variant="ghost" aria-pressed={pane === "diff"} onClick={() => reveal("diff")}>
          <GitCompareArrows />{undo ? "Applied changes" : "Changes"} · {draft.changes.length}
        </Button>}
      </div>
      <Activity mode={pane === "files" ? "visible" : "hidden"}>
        <CodeExplorer files={folder.files} selected={selected} active={source} open={view} toggle={toggle}
          truncated={folder.truncated} disabled={busy} locked={!!draft} refresh={() => void action.run(async () => {
            const refreshed = await call<Folder>("code_project", { path: folder.root })
            update({ folder: refreshed })
            if (!draft && selected.some(path => !refreshed.files.includes(path))) {
              select(selected.filter(path => refreshed.files.includes(path)))
              setNote("Some attached files are no longer listed. Check your selection.")
            }
          })} />
      </Activity>
      {pane === "source" && <LocalSource key={source} root={folder.root} path={source} attached={selected.includes(source)}
        toggle={draft ? undefined : () => toggle(source)} disabled={busy || (!selected.includes(source) && selected.length >= 8)}
        back={() => reveal("files")} />}
      {draft && <Activity mode={pane === "diff" ? "visible" : "hidden"}>{review}</Activity>}
    </Activity>
  </>
  const conversation = folder && <>
    <Conversation turns={turns} pending={preview && request} undo={undo} attached={selected.length} reveal={() => reveal("diff")}
      suggest={prefix => {
        setInstruction(value => value ? value + "\n" + prefix : prefix)
        input.current?.focus()
      }} />
    <div className={cn("mx-auto w-full max-w-3xl shrink-0 px-3 pt-2 pb-4 sm:px-4", (preview || undo) && "max-h-[78%] overflow-y-auto")}>
      {preview ? live ? <div className="grid min-w-0 gap-3">
        <div className="flex items-center gap-2" role="status"><Spinner /><span>Waiting for the agent…</span>
          <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground" title={live.by}>{live.by}</span>
        </div>
        <TurnInput turn={live} limit={8000} stop={() => discard(preview.id)} />
      </div> : <div className="grid min-w-0 gap-3 border-t pt-3">
        <Approval key={preview.id} label="Code" action="Send to agent" ready busy={busy}
          back={() => void action.run(async () => { await discard(preview.id); setPreview(undefined) })}
          description="Send these instructions and file contents to" send={agent => void action.run(async () => {
            update({ waiting: true })
            const target = agents?.find(a => a.id === agent.agent)
            const who = [target?.name ?? agent.agent, profileName(target), agent.model, agent.effort].filter(Boolean).join(" · ")
            const turn = new LiveTurn(["claude", "codex"].includes(agent.agent), who)
            setLive(turn)
            try {
              const result = await ask<Draft>("draft_code", { id: preview.id, approved: true, request_id: turn.id }, agent)
              setTurns([...turns, { request, reply: { ...result, agent: who } }])
              setActive(result.changes[0]?.path ?? "")
              reveal("diff")
              setInstruction(turn.remaining(result.steers))
              setFeedback([])
              setNote("")
            } catch (error) {
              setInstruction([instruction, ...turn.snapshot().delivered, turn.remaining()].filter(Boolean).join("\n\n"))
              throw error
            } finally {
              setLive(undefined)
              update({ waiting: false })
              setPreview(undefined)
            }
          })} />
      </div> : undo ? <div className="space-y-3 rounded-xl border p-3">
        <p role="status" className="flex items-start gap-2"><Check className="mt-0.5 size-4 shrink-0 text-success" />Changes saved. Run the same cases to check for regressions.</p>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" asChild><a href={verify}>Verify change<ArrowRight /></a></Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void action.run(async () => {
            await call("undo_code", { id: undo, approved: true })
            reset("Changes undone.")
          })}><RotateCcw />Undo changes</Button>
          <Button size="sm" variant="ghost" onClick={() => start({ source: folder.root })}>New request</Button>
        </div>
      </div> : <>
        <CodeComposer files={folder.files} selected={selected} toggle={toggle} view={view} input={input}
          instruction={instruction} change={value => { setInstruction(value); action.clear(); setNote("") }}
          feedback={feedback} edit={(index, text) => setFeedback(feedback.map((item, i) => i === index ? { ...item, text } : item))}
          remove={index => setFeedback(feedback.filter((_, i) => i !== index))}
          revision={!!draft} busy={busy} prepare={prepare} />
        <p className="mt-2 flex items-start gap-1.5 px-1 text-xs text-muted-foreground">
          <LockKeyhole className="mt-px size-3 shrink-0" />
          {draft ? "Revisions use the same files with the proposed changes." : "Only attached files go to the agent, after approval."}
        </p>
      </>}
    </div>
  </>
  return <div className="flex h-[calc(100dvh-var(--bar-height))] min-w-0 flex-col text-xm">
    {header}
    {folder ? <CodePanes conversation={conversation} panel={panel} wide={!!preview || pane !== "files"} visible={visible} /> :
      task.source && !problem ? <p role="status" className="p-6">Listing files…</p> :
        <Start initial={task.source ?? project ?? ""} instruction={instruction} change={setInstruction} action={action} open={opened => update({ folder: opened })} />}
    {note && <p role="status" className="border-t px-4 py-2 text-muted-foreground">{note}</p>}
    {(problem || action.problem) && <div className="max-h-[30%] shrink-0 overflow-auto px-3 pb-2"><ProblemNote problem={action.problem ?? problem} /></div>}
    {confirm && <Dialog open onOpenChange={setConfirm}>
      <DialogContent>
        <DialogHeader><DialogTitle>Close this task?</DialogTitle>
          <DialogDescription>{undo ? "Your changes will stay on disk. Closing removes this conversation and its undo action."
            : "This will discard the conversation, attachments and any unsaved draft. Files on disk will stay unchanged."}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => setConfirm(false)}>Cancel</Button>
          <Button variant="destructive" loading={busy} onClick={() => void action.run(async () => {
            if (preview) await discard(preview.id)
            const token = undo ?? draft?.id
            if (token) await discard(token)
            close()
          }).finally(() => setConfirm(false))}>Close task</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>}
  </div>
}

export default function CodePage({ project, intent, session }: { project: string | null; intent: CodeIntent; session: number }) {
  const [tasks, setTasks] = useState<Task[]>([{ id: 0, ...intent }])
  const [current, setCurrent] = useState(0)
  const sequence = useRef(0)
  const last = useRef(session)
  const tab = useRef<HTMLButtonElement>(null)
  const task = tasks.find(t => t.id === current)!
  function start(next: CodeIntent) {
    const id = ++sequence.current
    setTasks(all => [...all, { ...next, id }])
    setCurrent(id)
  }
  useEffect(() => {
    if (session === last.current) return
    last.current = session
    const existing = [task, ...tasks].find(t => intent.plan ? t.plan?.id === intent.plan.id && t.plan.instruction === intent.plan.instruction :
      !t.plan && intent.source && (t.folder?.root === intent.source || t.source === intent.source))
    if (existing) setCurrent(existing.id)
    else start({ source: task.folder?.root, ...intent })
  }, [session, intent, task, tasks])
  useLayoutEffect(() => { tab.current?.scrollIntoView({ block: "nearest", inline: "nearest" }) }, [current, tasks.length])
  const tabs = tasks.length > 1 ? <div role="group" aria-label="Code tasks" className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
    {tasks.map(t => {
      const name = t.plan?.name || t.title || "Task " + (t.id + 1)
      return <button key={t.id} ref={t.id === current ? tab : undefined} aria-pressed={t.id === current}
        title={[name, t.folder?.root].filter(Boolean).join(" · ")} onClick={() => setCurrent(t.id)}
        className={cn("flex max-w-44 shrink-0 items-center gap-1.5 rounded-md px-2 py-1.5 text-xs hover:bg-control-hover focus-ring-inset",
          t.id === current ? "bg-muted font-medium" : "text-muted-foreground")}>
        {t.waiting ? <Spinner aria-label="Waiting for agent" /> : <MessageSquare className="size-3.5 shrink-0" />}<span className="truncate">{name}</span>
      </button>
    })}
  </div> : null
  return tasks.map(t => <Activity key={t.id} mode={t.id === current ? "visible" : "hidden"}>
    <Workspace task={t} project={project} tabs={t.id === current ? tabs : null}
      update={patch => setTasks(all => all.map(row => row.id === t.id ? { ...row, ...patch } : row))}
      start={start} close={() => {
        const next = tasks.filter(row => row.id !== t.id).at(-1) ?? { id: ++sequence.current }
        setTasks(all => all.length > 1 ? all.filter(row => row.id !== t.id) : [next])
        setCurrent(id => id === t.id ? next.id : id)
      }} />
  </Activity>)
}
