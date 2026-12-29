import "@/styles/reading-assistant.css"
import { lazy, Suspense, useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type RefObject } from "react"
import { AlignLeft, ArrowUp, BookPlus, Bot, ChevronDown, Ellipsis, FlaskConical, Highlighter, Languages, LocateFixed, MessageSquareText, NotebookPen, RotateCcw, TextQuote, X } from "lucide-react"
import { Problem } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Textarea } from "@/components/ui/textarea"
import { AgentFields, profileName, useTaskAgent } from "@/parts/agent-switcher"
import { LiveTurn, TurnInput } from "@/parts/turn-input"
import { activePane } from "@/parts/reading-desk"
import { BilingualButton, BilingualPanel } from "@/parts/bilingual"
import { useReadingAnnotations } from "@/parts/reading-annotations"
import { captureExcerpt, locateExcerpt, readerMarks, sourceRoot, type EvidenceProps, type ExcerptInput } from "@/parts/excerpt"
import { usePreferences } from "@/parts/preferences"
import type { Paper, Post } from "@/parts/research"
import { ReadingProblem } from "@/parts/reading-problem"
import { useWorkspaceField } from "@/parts/workspace-memory"
import { useNativeWindows } from "@/platform"

type Source = Pick<EvidenceProps, "onClip"> & {
  source: Paper | Post
  mode: ExcerptInput["mode"]
  container: RefObject<HTMLElement | null>
  project: string | null
  onNote?: (text: string) => boolean
}
type Turn = { question: string; answer: string; by: string; recipient: string }
type Tab = "notes" | "agent" | "bilingual" | null
type Passage = ExcerptInput & { endPage?: number }
type Conversation = { excerpt?: Passage; turns: Turn[] }
type Thread = Conversation & { other?: Conversation; draft: string; asking?: string; live?: LiveTurn; problem?: Problem }
const empty: Thread = { draft: "", turns: [] }
const ReadingExperiment = lazy(() => import("@/parts/reading-experiment"))
let visiblePanels = 0

// The reader owns each view's conversation, including answers that arrive
// while looking at a different format of the same paper.
export function useReadingAssistant(options: Source, initialNotes = false) {
  const windows = useNativeWindows()
  const [tab, select] = useState<Tab>(initialNotes ? "notes" : null)
  const { project, mode } = options
  const task = useTaskAgent(project ?? undefined)
  const [sessions, setSessions] = useState<{ project: string | null; threads: Partial<Record<Source["mode"], Thread>> }>({ project, threads: {} })
  if (sessions.project !== project) setSessions({ project, threads: {} })
  const thread = sessions.threads[mode] ?? empty
  function update(changes: Partial<Thread>) {
    setSessions(current => {
      const previous = current.threads[mode] ?? empty
      // A late answer must still belong to this exact selection.
      if (current.project !== project || previous.excerpt !== thread.excerpt) return current
      return { project, threads: { ...current.threads, [mode]: { ...previous, ...changes } } }
    })
  }
  const [method, setMethod] = useState<{ project: string | null; excerpt: ExcerptInput }>()
  if (method && method.project !== project) setMethod(undefined)
  const plan = (excerpt: ExcerptInput) => setMethod({ project, excerpt: { ...excerpt, context: "" } })
  const annotations = useReadingAnnotations(options, plan)
  const visible = tab === "agent"
  const [selected, setSelected] = useState(false)
  const input = useRef<HTMLTextAreaElement>(null)
  const askTrigger = <Button size="sm" variant={selected && !visible ? "outline" : "ghost"}
    aria-label="Ask agent" title={selected ? "Ask about selection" : "Chat with an agent"}
    aria-pressed={visible} onMouseDown={e => e.preventDefault()} onClick={() => {
      select(visible ? null : "agent")
      // A deliberate click can focus the composer. Auto-open must leave Copy working.
      if (!visible) requestAnimationFrame(() => input.current?.focus({ preventScroll: true }))
    }}>
    <MessageSquareText /><span className="reader-label">{selected && !visible ? "Ask about selection" : "Ask agent"}</span>
  </Button>
  // Place save notifications away from the composer or translation action.
  // Either side of a split reader can keep its panel open independently.
  const panelOpen = !windows && (visible || tab === "bilingual")
  useLayoutEffect(() => {
    if (!panelOpen) return
    visiblePanels++
    document.body.setAttribute("data-reading-assistant", "")
    return () => {
      if (--visiblePanels === 0) document.body.removeAttribute("data-reading-assistant")
    }
  }, [panelOpen])
  return {
    details: tab === "notes",
    setDetails: (value: boolean) => select(value ? "notes" : null),
    trigger: <>{annotations.trigger}
      {method && method.project === project && <Suspense><ReadingExperiment project={project} excerpt={method.excerpt} close={() => setMethod(undefined)} /></Suspense>}
      {!windows && <>
        <BilingualButton open={tab === "bilingual"} toggle={() => select(tab === "bilingual" ? null : "bilingual")} />
        {askTrigger}
      </>}
    </>,
    assistant: !windows && <>
      <BilingualPanel key={JSON.stringify([project, mode, "translation"])} {...options} task={task}
        open={tab === "bilingual"} close={() => select(null)} excerpt={thread.excerpt?.mode === mode ? thread.excerpt : undefined} />
      <Assistant key={JSON.stringify([project, mode])} {...options} onHighlight={annotations.onHighlight} plan={plan}
        tab={tab} select={select} thread={thread} update={update} task={task} input={input} onSelection={setSelected} />
    </>,
  }
}

const limit = 4000
const same = (a: Passage, b: Passage) => a.quote === b.quote && a.mode === b.mode && a.page === b.page && a.endPage === b.endPage && a.offset === b.offset

// Saved evidence needs one stable page anchor. A chat can also quote text
// spanning consecutive PDF pages, without including links or viewer controls.
function selectedPassage({ container, source, mode }: Source): Passage | undefined {
  const picked = captureExcerpt(container.current, source, mode)
  if (picked || mode !== "pdf" || !("ref" in source)) return picked
  const selection = document.getSelection()
  const viewer = container.current?.querySelector(".pdfViewer")
  if (!viewer || !selection || selection.isCollapsed || selection.rangeCount !== 1) return
  const range = selection.getRangeAt(0)
  if (!viewer.contains(range.commonAncestorContainer)) return
  const layers = Array.from(viewer.querySelectorAll(".textLayer")).filter(el => range.intersectsNode(el))
  if (!layers.length) return
  const pages = layers.map(el => Number(el.closest("[data-page-number]")?.getAttribute("data-page-number")))
  if (pages.some((page, i) => !page || page !== pages[0] + i)) return
  const quote = layers.map(layer => {
    const part = document.createRange()
    part.selectNodeContents(layer)
    if (layer.contains(range.startContainer)) part.setStart(range.startContainer, range.startOffset)
    if (layer.contains(range.endContainer)) part.setEnd(range.endContainer, range.endOffset)
    // PDF.js uses br elements to mark line endings. Range.toString() drops them.
    const text = part.cloneContents()
    for (const br of text.querySelectorAll("br")) br.replaceWith("\n")
    return text.textContent?.trim()
  }).filter(Boolean).join("\n\n")
  if (!quote) return
  return { kind: "paper", sourceId: source.id, title: source.title, url: "https://arxiv.org/abs/" + source.id,
    mode, quote, context: "", section: "", page: pages[0], endPage: pages.length > 1 ? pages.at(-1) : undefined }
}

// Wait until a drag finishes. Changing the available width mid-drag would move
// the words beneath the pointer. Keyboard and touch selections settle on a timer.
function useSelection(source: Source, open: boolean, accept: (input?: Passage) => void) {
  const capture = useEffectEvent(() => {
    if (document.querySelector('[role="dialog"]:not([hidden]),[role="alertdialog"],[role="menu"]')) return
    accept(selectedPassage(source))
  })
  // A toolbar click can happen before the delayed selection, or while Notes is open.
  useLayoutEffect(() => { if (open) capture() }, [open])
  useEffect(() => {
    let down = false, changed = false
    let timer: ReturnType<typeof setTimeout>
    function start() {
      clearTimeout(timer)
      down = true
      changed = false
    }
    function schedule() {
      clearTimeout(timer)
      if (down) changed = true
      else timer = setTimeout(capture, 160)
    }
    function finish() {
      down = false
      if (changed) {
        changed = false
        clearTimeout(timer)
        capture()
      }
    }
    const events = new AbortController()
    const signal = events.signal
    document.addEventListener("selectionchange", schedule, { signal })
    document.addEventListener("pointerdown", start, { capture: true, signal })
    window.addEventListener("pointerup", finish, { capture: true, signal })
    window.addEventListener("pointercancel", finish, { signal })
    window.addEventListener("blur", finish, { signal })
    return () => { clearTimeout(timer); events.abort() }
  }, [])
}

function mark(view: HTMLElement | null, excerpt: ExcerptInput, action: "open" | "restore" | "jump" | "redraw") {
  if (!view) return
  const root = sourceRoot(view, excerpt)
  const range = root && locateExcerpt(root, excerpt)
  if (!root || !range) {
    // PDF.js keeps placeholders for distant pages. Scrolling to one rebuilds its text layer.
    if (action === "jump" && excerpt.page) {
      view.querySelector(`.pdfViewer [data-page-number="${excerpt.page}"]`)?.scrollIntoView({ block: "start" })
    }
    return
  }
  readerMarks("reader-passage", view, [range])
  if (action === "redraw") return
  const scroll = root.closest<HTMLElement>(".reading-scroll, [data-reader-overview], [role=region]")
  if (!scroll) return
  const visible = () => {
    const rect = range.getBoundingClientRect()
    const top = rect.top - scroll.getBoundingClientRect().top
    return top >= 0 && top + Math.min(rect.height, 80) <= scroll.clientHeight
  }
  const reveal = () => {
    const top = range.getBoundingClientRect().top - scroll.getBoundingClientRect().top
    scroll.scrollTop += top - scroll.clientHeight * .26
  }
  if (action !== "restore" && ((action === "jump" && !excerpt.page) || !visible())) reveal()
  if (action === "jump" || excerpt.page) return
  // Follow the selected lines through reflow only while the reader is still there.
  let follow = visible()
  const moved = () => { follow = visible() }
  const resized = new ResizeObserver(() => {
    if (follow && !visible()) reveal()
  })
  resized.observe(scroll)
  scroll.addEventListener("scroll", moved, { passive: true })
  return () => {
    resized.disconnect()
    scroll.removeEventListener("scroll", moved)
  }
}

function Assistant(props: Source & {
  plan: (excerpt: ExcerptInput) => void
  tab: Tab; select: (tab: Tab) => void; task: ReturnType<typeof useTaskAgent>
  thread: Thread; update: (changes: Partial<Thread>) => void
  input: RefObject<HTMLTextAreaElement | null>; onSelection: (selected: boolean) => void
  onHighlight: (excerpt: ExcerptInput, turn?: Turn) => void
}) {
  const { tab, select, container, onClip, onNote, task, thread, update, input } = props
  const { prefs: { openReadingAssistant }, update: setPreferences } = usePreferences()
  const { excerpt, draft, turns, asking, live, problem, other } = thread
  const [pending, setPending] = useState<Passage>()
  const [engaged, setEngaged] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [clipped, setClipped] = useState(false)
  const [width, setWidth] = useWorkspaceField("reading.assistantWidth", 32)
  const quote = useRef<HTMLQuoteElement>(null)
  const fresh = useRef<ExcerptInput>(undefined)
  const picker = useRef<HTMLButtonElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const open = tab === "agent"
  const busy = !!asking
  function replace(next?: Passage) {
    if (next !== excerpt) fresh.current = next
    // Keep direct chat separate from the selected passage, even with the same agent.
    const switching = !!excerpt !== !!next
    const resume = switching && other && (next ? other.excerpt && same(other.excerpt, next) : !other.excerpt)
    update({ excerpt: next, turns: resume ? other.turns : [], problem: undefined,
      other: switching ? { excerpt, turns } : other })
    setPending(undefined)
    setExpanded(false)
  }
  useSelection(props, open, next => {
    props.onSelection(!!next)
    if (!next || tab === "bilingual" || (!open && !openReadingAssistant)) return
    if (!open) setEngaged(false)
    select("agent")
    if (excerpt && same(excerpt, next)) setPending(undefined)
    else if (busy || draft.trim() || turns.length) setPending(next)
    else replace(next)
  })

  useLayoutEffect(() => {
    const block = quote.current
    if (!block || expanded) return
    const check = () => setClipped(block.scrollHeight > block.clientHeight + 1)
    check()
    const resize = new ResizeObserver(check)
    resize.observe(block)
    return () => resize.disconnect()
  }, [open, excerpt, expanded])
  useLayoutEffect(() => {
    const view = container.current
    if (!open || !excerpt || excerpt.mode !== props.mode || excerpt.endPage || pending || !view) return
    // ReadingPane first restores the paragraph after reflow. Only adjust if
    // the selected lines would otherwise disappear below the fold.
    let stop: (() => void) | undefined
    let frame = requestAnimationFrame(() => {
      // Reopening a thread or keeping an earlier quote must not pull the
      // reader away from the paragraph they have since reached.
      stop = mark(container.current, excerpt, fresh.current === excerpt ? "open" : "restore")
      fresh.current = undefined
    })
    const page = excerpt.page && container.current?.querySelector(`.pdfViewer [data-page-number="${excerpt.page}"]`)
    const redraw = new MutationObserver(() => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => mark(container.current, excerpt, "redraw"))
    })
    if (page) redraw.observe(page, { childList: true, subtree: true })
    return () => {
      stop?.()
      cancelAnimationFrame(frame)
      redraw.disconnect()
      readerMarks("reader-passage", view)
    }
  }, [open, excerpt, pending, container, props.mode])
  useLayoutEffect(() => {
    const box = log.current
    if (!box) return
    const latest = box.querySelector<HTMLElement>("[data-exchange]:last-child")
    box.scrollTop = problem ? box.scrollHeight : latest ? latest.offsetTop - 12 : 0
  }, [turns, busy, open, problem, excerpt])
  useEffect(() => {
    if (!open) return
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape" || !activePane(container.current) || event.defaultPrevented || event.isComposing ||
        document.querySelector('[role="dialog"],[role="alertdialog"],[role="menu"],[role="listbox"]') ||
        event.target instanceof HTMLInputElement) return
      event.preventDefault()
      select(null)
    }
    window.addEventListener("keydown", escape)
    return () => window.removeEventListener("keydown", escape)
  }, [open, select, container])
  if (!open) return null

  const tooLong = !!excerpt && excerpt.quote.length > limit
  const location = excerpt?.endPage ? `Pages ${excerpt.page}–${excerpt.endPage}` : excerpt?.page ? "Page " + excerpt.page : excerpt?.section
  const anchored = excerpt && excerpt.mode === props.mode && !excerpt.endPage
  const { source } = props
  const paper = "ref" in source
  const overview = (paper ? source.abstract : source.summary).trim()
  function attachOverview() {
    replace({ kind: paper ? "paper" : "post", sourceId: source.id, title: source.title,
      url: paper ? "https://arxiv.org/abs/" + source.id : source.url, mode: paper ? "abstract" : "summary",
      quote: overview, section: paper ? "Abstract" : "Summary", context: "", page: null, offset: 0 })
    input.current?.focus({ preventScroll: true })
  }
  function detach() {
    document.getSelection()?.removeAllRanges()
    replace()
    input.current?.focus({ preventScroll: true })
  }
  function addNote(turn?: Turn) {
    if (!excerpt || !onNote) return
    const passage = (location ? location + "\n" : "") + "“" + excerpt.quote + "”"
    const exchange = turn ? `\n\n${turn.question}\n\nAgent response · ${turn.by}\n${turn.answer}` : ""
    if (onNote(passage + exchange)) select(props.mode === "abstract" ? null : "notes")
  }
  const recipient = task.active && JSON.stringify([task.active.agent, task.active.model, task.selected?.profile?.id])
  // A new provider must not silently receive another provider's conversation.
  const history: Pick<Turn, "question" | "answer">[] = []
  for (const turn of turns.slice(-3).reverse()) {
    if (turn.recipient !== recipient) break
    history.unshift({ question: turn.question, answer: turn.answer })
  }
  const question = draft.trim()
  const valid = !tooLong && !busy && !pending && !!question && question.length <= 1500
  const canSend = valid && !!recipient
  async function send() {
    if (!valid) return
    if (!recipient) {
      picker.current?.click()
      return
    }
    const by = [task.title, profileName(task.selected), task.names.model].filter(Boolean).join(" · ")
    const turn = new LiveTurn(!!task.selected?.profile)
    update({ asking: by, live: turn, problem: undefined })
    try {
      const result = await task.ask<{ answer: string; steers?: string[] }>("ask_reading_passage", { quote: excerpt?.quote ?? null, question, history, request_id: turn.id })
      const asked = [question, ...result.steers ?? []].join("\n\n")
      update({ asking: undefined, live: undefined, turns: [...turns, { question: asked, answer: result.answer, by, recipient }], draft: turn.remaining(result.steers) })
    } catch (error) {
      update({ asking: undefined, live: undefined, draft: [draft, ...turn.snapshot().delivered, turn.remaining()].filter(Boolean).join("\n\n"),
        problem: error instanceof Problem ? error : new Problem(String(error), "tool_failed", null, null) })
    }
  }
  function suggest(text: string) {
    update({ draft: text, problem: undefined })
    setEngaged(true)
    input.current?.focus({ preventScroll: true })
  }
  const language = navigator.language.split("-")[0]
  const chinese = language === "zh"
  const target = language === "en" ? "Simplified Chinese" : new Intl.DisplayNames(["en"], { type: "language" }).of(language)
  const prompts = [
    { label: "Explain", icon: TextQuote, text: chinese ? "用通俗的语言解释这段话，并举一个具体例子。" : "Explain this passage in plain language with a concrete example." },
    { label: "Translate", icon: Languages, text: chinese ? "将这段话翻译成中文，保留关键术语的英文原文。" : `Translate this passage into ${target}. Keep technical terms in the original alongside the translation.` },
    { label: "Summarize", icon: AlignLeft, text: chinese ? "概括这段话的核心观点和支持它的证据。" : "Summarize the main claim and the evidence for it." },
  ]
  const resize = (n: number) => setWidth(Math.max(25, Math.min(48, Math.round(n))))
  return <aside aria-label="Reading assistant" className="reading-assistant" style={{ width: width + "%" }}>
    <div className="assistant-divider focus-ring-inset" role="separator" aria-label="Assistant width"
      aria-orientation="vertical" aria-valuemin={25} aria-valuemax={48} aria-valuenow={width} tabIndex={0}
      title="Resize assistant · Double-click to reset" onDoubleClick={() => resize(32)}
      onPointerDown={e => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId) }}
      onPointerMove={e => {
        if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
        const box = e.currentTarget.parentElement!.parentElement!.getBoundingClientRect()
        resize(100 * (box.right - e.clientX) / box.width)
      }}
      onKeyDown={e => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return
        e.preventDefault()
        resize(width + (e.key === "ArrowLeft" ? 2 : -2))
      }} />
    <header className="flex shrink-0 items-center gap-2 border-b px-3 py-2">
      <MessageSquareText aria-hidden className="size-4 text-muted-foreground" />
      <h2 className="mr-auto text-sm font-semibold">Reading assistant</h2>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label="Assistant options" title="Assistant options"><Ellipsis /></Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuCheckboxItem checked={openReadingAssistant} onCheckedChange={open => setPreferences({ openReadingAssistant: open })}>
            Open assistant on selection
          </DropdownMenuCheckboxItem>
          {!!turns.length && <DropdownMenuItem disabled={busy} onSelect={() => replace(excerpt)}><RotateCcw />Clear conversation</DropdownMenuItem>}
        </DropdownMenuContent>
      </DropdownMenu>
      <Button variant="ghost" size="icon-sm" aria-label="Close assistant" title="Close assistant (Esc)" onClick={() => select(null)}><X /></Button>
    </header>
    {pending && <div role="status" className="flex flex-wrap items-center gap-1 border-b bg-muted/60 px-3 py-1 text-xs">
      <span className="mr-auto min-w-0 basis-32 truncate">“{pending.quote}”</span>
      <Button variant="outline" size="xs" disabled={busy} onClick={() => replace(pending)}>Use new selection</Button>
      <Button variant="ghost" size="xs" onClick={() => {
        // Do not offer the dismissed selection again when the panel is reopened.
        document.getSelection()?.removeAllRanges()
        setPending(undefined)
      }}>Keep current</Button>
    </div>}
    <div className="assistant-log" ref={log} aria-live="polite">
      {!excerpt && !busy && !pending && <div className="grid justify-items-start gap-3">
        {!turns.length && <p className="text-sm text-muted-foreground">Ask a question here, or select text to include it in your message.</p>}
        {other?.excerpt && other.excerpt.quote.length <= limit ?
          <Button size="sm" variant="outline" onClick={() => replace(other.excerpt)}><TextQuote />Return to passage</Button>
          : !!overview && overview.length <= limit && <Button size="sm" variant="outline" onClick={attachOverview}>
            <TextQuote />{paper ? "Include abstract" : "Include summary"}
          </Button>}
      </div>}
      {excerpt && <>
        <div className="mb-2 flex items-center gap-1 text-xs text-muted-foreground">
          <span className="min-w-0 flex-1 truncate">{location || "Selected passage"}</span>
          {anchored && <Button variant="ghost" size="icon-xs" aria-label="Show in source" title="Show in source"
            onClick={() => mark(container.current, excerpt, "jump")}><LocateFixed /></Button>}
          {anchored && !tooLong && <Button variant="ghost" size="icon-xs" aria-label="Highlight passage" title="Highlight passage"
            onClick={() => props.onHighlight(excerpt)}><Highlighter /></Button>}
          {onClip && !excerpt.endPage && !tooLong && <Button variant="ghost" size="icon-xs" aria-label="Save passage as evidence" title="Save passage as evidence"
            onClick={() => onClip(excerpt)}><BookPlus /></Button>}
          {onNote && <Button variant="ghost" size="icon-xs" aria-label="Add passage to notes" title="Add passage to notes"
            onClick={() => addNote()}><NotebookPen /></Button>}
          {(clipped || expanded) && <Button variant="ghost" size="icon-xs" aria-label={expanded ? "Collapse quote" : "Expand quote"} aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}><ChevronDown className={expanded ? "rotate-180" : ""} /></Button>}
          <Button variant="ghost" size="icon-xs" aria-label="Remove passage" title="Chat without this passage"
            disabled={busy || !!pending} onClick={detach}><X /></Button>
        </div>
        <blockquote ref={quote} className="assistant-quote" dir="auto" data-expanded={expanded}>{excerpt.quote}</blockquote>
        {tooLong ? <div className="mt-3">
          <p role="alert" className="text-xm text-warning">This selection is too long. Select up to 4,000 characters.</p>
          <Button size="sm" variant="outline" className="mt-2" disabled={!!pending} onClick={detach}>Ask without passage</Button>
        </div> :
          <div className="mt-3 flex flex-wrap gap-1">
            {!turns.length && !busy && (!question || prompts.some(p => p.text === draft)) && prompts.map(({ label, icon: Icon, text }) => <Button type="button" key={label} variant="outline" size="sm" className="gap-1 px-1.5"
              disabled={!!pending} onClick={() => suggest(text)}><Icon />{label}</Button>)}
            {!excerpt.endPage && <Button type="button" variant="outline" size="sm" className="gap-1 px-1.5"
              disabled={!!pending} onClick={() => props.plan(excerpt)}><FlaskConical />Plan experiment</Button>}
          </div>}
      </>}
      {turns.map(({ question, answer, by }, i) => <section key={i} data-exchange className="mt-5 grid gap-2">
        <p dir="auto" className="max-w-[92%] justify-self-end rounded-xl rounded-br-sm bg-(--selection-tint) px-3 py-2 whitespace-pre-wrap">{question}</p>
        <div className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
          <Bot className="size-4 shrink-0" /><span className="mr-auto truncate">{by}</span>
          {anchored && <Button variant="ghost" size="icon-xs" aria-label="Save exchange with highlight" title="Save this exchange with a highlight"
            onClick={() => props.onHighlight(excerpt, turns[i])}><Highlighter /></Button>}
          {onNote && excerpt && <Button variant="ghost" size="icon-xs" aria-label="Add exchange to notes" title="Add passage, question and answer to notes"
            onClick={() => addNote(turns[i])}><NotebookPen /></Button>}
          <CopyButton label="Copy answer" size="icon-xs" value={answer} />
        </div>
        <p className="whitespace-pre-wrap" dir="auto">{answer}</p>
      </section>)}
      {busy && <div data-exchange className="mt-5 grid gap-2">
        <p dir="auto" className="max-w-[92%] justify-self-end rounded-xl rounded-br-sm bg-(--selection-tint) px-3 py-2 whitespace-pre-wrap">{question}</p>
        <p role="status" className="text-xm text-muted-foreground">Asking {asking}…</p>
      </div>}
      {problem && <ReadingProblem problem={problem} task={task} picker={picker} retry={canSend ? send : undefined}
        clear={() => update({ problem: undefined })} />}
    </div>
    {live ? <div className="assistant-footer max-h-[65%] overflow-y-auto">
      <TurnInput turn={live} limit={1500} steerLimit={1500 - question.length} />
    </div> : <div className="assistant-footer">
      {question.length > 1500 && <p role="alert" className="mb-1 text-xs text-destructive">Shorten your question to 1,500 characters.</p>}
      <div className="assistant-compose">
        <Textarea ref={input} aria-label={excerpt ? "Ask about this passage" : "Ask a question"} dir="auto"
          placeholder={turns.length ? "Ask a follow-up…" : excerpt ? "Ask about this passage…" : "Ask a question…"}
          maxLength={1500} value={draft} readOnly={busy} onChange={e => update({ draft: e.target.value, problem: undefined })}
          onFocus={() => setEngaged(true)} onKeyDown={e => {
            if (e.key === "Enter" && !e.shiftKey && !e.altKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
              e.preventDefault()
              if (!e.repeat) void send()
            }
          }} />
        <div className="flex min-w-0 items-center justify-between gap-2 px-1.5 pb-1.5">
          <AgentFields triggerRef={picker} task={task} label="Reading" disabled={busy} defer={!engaged} />
          <Button aria-label="Send question" title={recipient ? "Send (Enter) · New line (Shift + Enter)" : "Choose an agent to send"}
            size="icon-sm" className="rounded-full" disabled={!valid} loading={busy} onClick={send}><ArrowUp /></Button>
        </div>
      </div>
      <p className="mt-2 text-xs leading-4 text-muted-foreground">
        {engaged && !recipient && !problem && <span role="status" className="block text-foreground">
          {task.busy ? "Checking agents…" : task.stale ? "Choose an available agent to send." : "Choose an agent to send."}
        </span>}
        {pending ? "Choose a passage above before sending." : tooLong ? "Shorten or remove the passage to send." : <>
          {excerpt ? "Sends this passage and your question" : "Sends your question"}
          {history.length ? ` with ${history.length} prior ${history.length === 1 ? "exchange" : "exchanges"}.` : "."}
          {task.active?.local ? " Local model." : " Usage charges may apply."}
        </>}
      </p>
    </div>}
  </aside>
}
