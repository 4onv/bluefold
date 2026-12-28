import { useState } from "react"
import { ArrowRight, Bot, Check, ChevronDown, FileCode2, FolderOpen, GitCompareArrows, RotateCcw, Search, Square, X } from "lucide-react"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { count } from "@/lib/words"
import { Approval } from "@/parts/agent-approval"
import { useAgentChoice } from "@/parts/agent-switcher"
import type { CodeIntent } from "@/parts/code-launch"
import { DraftChecks } from "@/parts/draft-checks"
import { ProblemNote } from "@/parts/state"
import { at } from "@/route"

type Folder = { root: string; files: string[]; truncated: boolean }
type Preview = { id: string; role: string; prompt: string }
type Change = { path: string; diff: string[]; added: number; removed: number }
type Draft = { id: string; changes: Change[]; summary: string; agent: string }
type Turn = { request: string; reply: Draft }
type Plan = CodeIntent["plan"]
const discard = (id: string) => call("discard_code", { id })

function OpenFolder({ initial, open }: { initial: string; open: (folder: Folder) => void }) {
  const [path, setPath] = useState(initial)
  const action = useAction()
  const pick = window.bluefoldChooseAgentFolder
  const load = async (path: string) => open(await call<Folder>("code_project", { path: path.trim() }))
  return <form className="grid min-w-0 gap-2" onSubmit={event => {
    event.preventDefault()
    if (path.trim() && !action.going) void action.run(() => load(path))
  }}>
    <label htmlFor="code-root" className="font-medium">Source folder</label>
    <div className="flex flex-wrap items-center gap-2">
      <Input id="code-root" className="min-w-44 flex-1" autoComplete="off" spellCheck={false} value={path} disabled={action.going}
        onChange={e => { action.clear(); setPath(e.target.value) }} placeholder="~/work/refund-agent" />
      {pick && <Button type="button" variant="outline" disabled={action.going} onClick={() => void action.run(async () => {
        const chosen = await pick()
        if (chosen) { setPath(chosen); await load(chosen) }
      })}><FolderOpen />Choose folder</Button>}
      <Button type="submit" loading={action.going} disabled={!path.trim()}>Open folder</Button>
    </div>
    <p className="text-xs leading-5 text-muted-foreground">Opening a folder lists files locally. You choose what to send to the agent.</p>
    <ProblemNote problem={action.problem} />
  </form>
}

function Files({ folder, selected, select }: { folder: Folder; selected: string[]; select: (files: string[]) => void }) {
  const [filter, setFilter] = useState("")
  const matches = folder.files.filter(name => name.toLowerCase().includes(filter.trim().toLowerCase()))
  return <section className="grid min-w-0 content-start gap-2">
    <SectionHeader title="Files" actions={<span className="text-xs text-muted-foreground">{selected.length} of 8 selected</span>} />
    <div className="relative">
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
      <Input type="search" size="sm" aria-label="Find a file" placeholder="Find a file" className="pl-8" value={filter} onChange={e => setFilter(e.target.value)} />
    </div>
    <div className="max-h-48 overflow-auto lg:max-h-[55vh]">
      {matches.map(name => {
        const checked = selected.includes(name)
        return <label key={name} className={cn("flex min-h-8 items-center gap-2 rounded-md px-2 py-1.5 hover:bg-control-hover", checked && "bg-muted")}>
          <input type="checkbox" checked={checked} disabled={!checked && selected.length === 8}
            onChange={() => select(checked ? selected.filter(p => p !== name) : [...selected, name])} />
          <span className="font-mono text-xs [overflow-wrap:anywhere]">{name}</span>
        </label>
      })}
      {!matches.length && <p className="py-2 text-muted-foreground">{folder.files.length ? "No matching files." : "No supported source files in this folder."}</p>}
    </div>
    <p className="text-xs leading-5 text-muted-foreground">{folder.truncated && "Partial list. Open a smaller folder for more files. "}Up to 128 KiB of UTF-8 text. Hidden files and links are excluded.</p>
  </section>
}

function Diff({ change }: { change: Change }) {
  let left = 0, right = 0
  return <details open className="group min-w-0 overflow-hidden rounded-lg border border-border bg-code">
    <summary className="flex min-h-9 cursor-pointer list-none items-center gap-2 bg-muted px-3 py-1.5 text-xs focus-ring-inset">
      <ChevronDown className="size-3.5 shrink-0 text-muted-foreground group-not-open:-rotate-90" />
      <FileCode2 className="size-3.5 shrink-0 text-muted-foreground" />
      <span className="min-w-0 flex-1 font-mono [overflow-wrap:anywhere]">{change.path}</span>
      <span className="font-mono text-success">+{change.added}</span><span className="font-mono text-destructive">−{change.removed}</span>
    </summary>
    <pre tabIndex={0} aria-label={"Changes in " + change.path} className="max-h-[52vh] overflow-auto border-t border-border py-1 font-mono text-xs leading-5 focus-ring-inset">
      <code className="block w-max min-w-full">{change.diff.map((line, i) => {
        const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(line)
        if (hunk) { left = Number(hunk[1]); right = Number(hunk[2]) }
        if (hunk || line.startsWith("\\")) return <span key={i} className="block bg-muted/50 px-3 text-muted-foreground">{line + "\n"}</span>
        const plus = line.startsWith("+"), minus = line.startsWith("-")
        return <span key={i} className={cn("block pr-3", plus && "bg-success-surface", minus && "bg-destructive-soft")}>
          <span aria-hidden="true" className="inline-flex select-none gap-2 pr-3 text-right text-muted-foreground">
            <span className="w-10">{!plus && left++}</span><span className="w-10">{!minus && right++}</span>
          </span>
          <span className={cn("mr-2 font-semibold", plus && "text-success", minus && "text-destructive")}>{line[0]}</span>{line.slice(1) + "\n"}
        </span>
      })}</code>
    </pre>
  </details>
}

function Request({ preview }: { preview: Preview }) {
  const { requests, files } = JSON.parse(preview.prompt) as { requests: string[]; files: Record<string, string> }
  return <section className="grid min-w-0 gap-3">
    <SectionHeader title="Review request" description="Check the file contents for secrets before sending." />
    {requests.map((text, i) => <p key={i} className="whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</p>)}
    {Object.entries(files).map(([name, content]) => <CodeBlock key={name} title={name} label={name} code={content} lineNumbers className="[--code-height:14rem]" />)}
    <details className="grid min-w-0 gap-2">
      <summary className="cursor-pointer text-xs font-medium text-muted-foreground focus-ring">Full prompt and instructions</summary>
      <CodeBlock title="Agent request" label="Agent request" wrap code={preview.role + "\n\n" + preview.prompt} />
    </details>
  </section>
}

function Editor({ folder, plan, close }: { folder: Folder; plan: Plan; close: () => void }) {
  const [selected, select] = useState<string[]>([])
  const [instruction, setInstruction] = useState(plan?.instruction ?? "")
  const [preview, setPreview] = useState<Preview>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [undo, setUndo] = useState<string>()
  const [sending, setSending] = useState(false)
  const [note, setNote] = useState("")
  const { ask, title, names } = useAgentChoice()
  const action = useAction()
  const draft = turns.at(-1)?.reply
  const path = folder.root
  const busy = action.going
  const verify = plan?.regression ? at("regression", "case-" + plan.id) : at("cycle", "verify")
  const reset = (message: string) => {
    setInstruction("")
    setTurns([])
    setUndo(undefined)
    setNote(message)
  }
  function prepare() {
    if (!instruction.trim() || !selected.length || busy) return
    void action.run(async () => {
      setNote("")
      setPreview(await call<Preview>("code_preview", { root: path, files: selected, instruction, revision: draft?.id }))
      window.scrollTo(0, 0)
    })
  }
  return <div className="grid min-w-0 gap-5">
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <FolderOpen aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0 truncate font-medium" title={path}>{path.split("/").pop()}</span>
        <span className="hidden min-w-0 truncate text-xs text-muted-foreground sm:block" title={path}>{path}</span>
      </div>
      {!draft && !preview && <Button variant="ghost" size="sm" disabled={busy} onClick={close}>Change folder</Button>}
      <span className="w-full text-xs text-muted-foreground [overflow-wrap:anywhere] sm:hidden">{path}</span>
    </div>
    {preview ? <div className="grid min-w-0 gap-4">
      <Request preview={preview} />
      {sending ? <div className="flex items-center gap-2" role="status"><Spinner />Waiting for the agent…
        <Button size="sm" variant="outline" onClick={() => void discard(preview.id).catch(() => setNote("Could not stop the request."))}><Square />Stop</Button>
      </div> : <>
        <Approval key={preview.id} label="Code" action="Send to agent" ready busy={busy}
          description="Send these instructions and file contents to" send={agent => void action.run(async () => {
            setSending(true)
            const who = [title, names.model, names.effort].filter(Boolean).join(" · ")
            try {
              const result = await ask<Draft>("draft_code", { id: preview.id, approved: true }, agent)
              setTurns([...turns, { request: instruction, reply: { ...result, agent: who } }])
              setInstruction("")
            } finally {
              setSending(false)
              setPreview(undefined)
              if (location.hash === at("code")) window.scrollTo(0, 0)
            }
          })} />
        <Button className="justify-self-start" size="sm" variant="ghost" disabled={busy} onClick={() => void action.run(async () => {
          await discard(preview.id)
          setPreview(undefined)
        })}>Back to editing</Button>
      </>}
    </div> : <div className={cn("grid min-w-0 gap-5", !draft && "lg:grid-cols-[minmax(14rem,1fr)_minmax(0,1.75fr)] lg:gap-8")}>
      {!draft && <Files folder={folder} selected={selected} select={files => { select(files); action.clear() }} />}
      <div className="grid min-w-0 content-start gap-4">
        {draft && <>
          {turns.map(({ request, reply }) => <div key={reply.id} className="grid min-w-0 gap-3">
            <p className="max-w-[92%] justify-self-end rounded-xl bg-muted px-3 py-2.5 whitespace-pre-wrap [overflow-wrap:anywhere]">{request}</p>
            <div className="flex items-center gap-2 font-medium"><Bot className="size-4 shrink-0" /><span className="min-w-0 [overflow-wrap:anywhere]">{reply.agent}</span></div>
            <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{reply.summary}</p>
          </div>)}
          {draft.changes.length ? <section className="grid min-w-0 gap-2.5">
            <SectionHeader title={undo ? "Applied changes" : "Review changes"} actions={<span className="text-xs text-muted-foreground">{count(draft.changes.length, "file")} · {undo ? "Not verified" : "Nothing written yet"}</span>} />
            {draft.changes.map(change => <Diff key={change.path} change={change} />)}
          </section> : <p role="status" className="text-muted-foreground">No changes proposed.</p>}
          {!undo && !!draft.changes.length && <DraftChecks key={draft.id} id={draft.id} action={action} />}
          {undo ? <>
            <p role="status" className="flex items-start gap-2"><Check className="size-4 shrink-0 text-success" />Changes saved. Run the same cases again to check for regressions.</p>
            <div className="flex flex-wrap items-center gap-2">
              <Button asChild><a href={verify}>Verify change<ArrowRight /></a></Button>
              <Button variant="outline" disabled={busy} onClick={() => void action.run(async () => {
                await call("undo_code", { id: undo, approved: true })
                reset("Changes undone.")
              })}><RotateCcw />Undo changes</Button>
              <Button variant="ghost" disabled={busy} onClick={() => void action.run(async () => { await discard(undo); reset("") })}>New request</Button>
            </div>
          </> : <div className="flex flex-wrap items-center gap-2">
            {!!draft.changes.length && <Button disabled={busy} onClick={() => void action.run(async () => {
              const saved = await call<{ undo: string }>("apply_code", { id: draft.id, approved: true })
              setUndo(saved.undo)
              setInstruction("")
            })}>Apply changes</Button>}
            <Button variant="outline" disabled={busy} onClick={() => void action.run(async () => {
              await discard(draft.id)
              reset("Draft discarded. Your files are unchanged.")
              setInstruction(turns[0].request)
            })}>Discard</Button>
          </div>}
        </>}
        {!undo && <form className={cn("grid min-w-0 gap-2.5", draft && "border-t border-border pt-4")} onSubmit={e => { e.preventDefault(); prepare() }}>
          <label className="font-medium" htmlFor="code-request">{draft ? "Refine this draft" : "Describe a change"}</label>
          {!draft && !!selected.length && <div className="flex min-w-0 flex-wrap gap-1.5">
            {selected.map(name => <Button key={name} type="button" variant="secondary" size="xs" className="max-w-full" disabled={busy}
              aria-label={"Remove " + name} onClick={() => { select(selected.filter(f => f !== name)); action.clear() }}>
              <span className="truncate font-mono" title={name}>{name}</span><X aria-hidden="true" />
            </Button>)}
          </div>}
          <Textarea id="code-request" maxLength={8000} className="min-h-24" value={instruction} disabled={busy}
            onChange={e => { setInstruction(e.target.value); action.clear() }}
            placeholder={draft ? "What should the agent change before you apply this?" : "For example, return an unknown status when a refund lookup has no receipt."} />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">{selected.length ? count(selected.length, "file") + " selected" : "Select a file to get started."}</span>
            <Button type="submit" disabled={busy || !instruction.trim() || !selected.length}><GitCompareArrows />Preview request</Button>
          </div>
        </form>}
      </div>
    </div>}
    {note && <p role="status" className="text-muted-foreground">{note}</p>}
    <ProblemNote problem={action.problem} />
  </div>
}

export default function CodePage({ project, intent, onFolder }: { project: string | null; intent: CodeIntent; onFolder: (path?: string) => void }) {
  const [folder, setFolder] = useState<Folder>()
  const [initial, setInitial] = useState(intent.source)
  const { data, problem } = useCall<Folder>(initial ? "code_project" : null, { path: initial })
  const selected = folder ?? data
  const plan = intent.plan
  return <div className={cn("mx-auto grid min-w-0 gap-5 text-xm", !selected && "max-w-2xl pt-[12vh]")}>
    <PageHeader title={selected ? "Code" : "Edit code with an agent"} description={!selected ? "Choose your project, describe the fix and review the diff before applying it." : undefined}
      actions={plan && <Button variant="outline" size="sm" asChild><a href={at("cycle", "improve", plan.id)}>Plan · {plan.name}</a></Button>} />
    <ProblemNote problem={problem} />
    {selected ? <Editor folder={selected} plan={plan} close={() => { setInitial(undefined); setFolder(undefined); onFolder() }} /> :
      initial && !problem ? <p role="status">Listing files…</p> : <OpenFolder initial={initial ?? project ?? ""} open={opened => {
        setInitial(undefined)
        setFolder(opened)
        onFolder(opened.root)
      }} />}
  </div>
}
