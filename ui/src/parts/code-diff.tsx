import { Fragment, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react"
import { ChevronDown, Columns2, FileCode2, MessageSquarePlus, Rows2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Textarea } from "@/components/ui/textarea"
import { count } from "@/lib/words"
import "@/styles/code-diff.css"

export type Change = { path: string; diff: string[]; added: number; removed: number }
type Side = "old" | "new"
type Props = {
  changes: Change[]
  comment?: (path: string, line: number, side: Side, text: string) => void
  active: string
  onActive: (path: string) => void
}
type Line = { number: number; text: string; eof?: boolean; emphasis?: [string, string, string] }
type Row = { hunk?: string; old?: Line; new?: Line; changed?: boolean }
type Target = { side: Side; number: number }
const batch = 500

// Mark only the changed middle of similar lines. Keep the underlying source
// intact for copy/paste, including indentation and supplementary characters.
function emphasize(before: Line, after: Line) {
  if (Math.max(before.text.length, after.text.length) > 2000) return
  const a = Array.from(before.text), b = Array.from(after.text)
  const size = Math.min(a.length, b.length)
  let start = 0, end = 0
  while (start < size && a[start] === b[start]) start++
  while (start + end < size && a[a.length - end - 1] === b[b.length - end - 1]) end++
  if (start + end < 3 || start + end < size / 3) return
  function mark(line: Line, chars: string[]) {
    const stop = chars.length - end
    if (stop > start) line.emphasis = [chars.slice(0, start).join(""), chars.slice(start, stop).join(""), chars.slice(stop).join("")]
  }
  mark(before, a)
  mark(after, b)
}

// Parse the two independent line counters from each unified hunk. Pair only
// adjacent deletions and insertions. Context and hunk boundaries stop a pair.
function parse(diff: string[], split: boolean) {
  const rows: Row[] = []
  let left = 0, right = 0
  const removed: Line[] = [], added: Line[] = []
  let previous: Line[] = []
  function flush() {
    for (let i = 0; i < Math.min(removed.length, added.length); i++) emphasize(removed[i], added[i])
    if (split) {
      for (let i = 0; i < Math.max(removed.length, added.length); i++) rows.push({ old: removed[i], new: added[i], changed: true })
    } else {
      for (const line of removed) rows.push({ old: line, changed: true })
      for (const line of added) rows.push({ new: line, changed: true })
    }
    removed.length = added.length = 0
  }
  for (const raw of diff) {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(raw)
    if (hunk) {
      flush()
      left = Number(hunk[1])
      right = Number(hunk[2])
      previous = []
      rows.push({ hunk: raw })
    } else if (raw.startsWith("\\")) {
      for (const line of previous) line.eof = true
    } else {
      const text = raw.slice(1)
      if (raw[0] === "-") {
        if (added.length) flush()
        const line = { text, number: left++ }
        removed.push(line)
        previous = [line]
      } else if (raw[0] === "+") {
        const line = { text, number: right++ }
        added.push(line)
        previous = [line]
      } else {
        flush()
        const old = { text, number: left++ }, next = { text, number: right++ }
        rows.push({ old, new: next })
        previous = [old, next]
      }
    }
  }
  flush()
  const digits = Math.max(2, String(Math.max(left, right) - 1).length)
  return { rows, digits }
}

const lineLabel = ({ side, number }: Target) => (side === "old" ? "original" : "new") + " line " + number

function Comment({ target, text, edit, submit, cancel }: {
  target: Target; text: string; edit: (text: string) => void; submit: (text: string) => void; cancel: () => void
}) {
  const [value, setValue] = useState(text)
  const send = () => { if (value.trim()) submit(value.trim()) }
  return <span className="diff-comment grid min-w-0 gap-2 border-y border-border bg-background p-3 font-sans text-xs whitespace-normal">
    <span className="font-medium">Comment on {lineLabel(target)}</span>
    <Textarea autoFocus aria-label="Line comment" placeholder="What should the agent change here?" maxLength={2000}
      className="max-h-36 min-h-16 text-xm md:text-xm" value={value}
      onChange={e => { setValue(e.target.value); edit(e.target.value) }}
      onKeyDown={e => {
        if (e.nativeEvent.isComposing) return
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel() }
        if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); send() }
      }} />
    <span className="flex flex-wrap justify-end gap-2">
      <Button type="button" variant="ghost" size="sm" onClick={cancel}>Cancel</Button>
      <Button type="button" size="sm" disabled={!value.trim()} onClick={send}>Add to request</Button>
    </span>
  </span>
}

export function CodeDiff({ changes, comment, active, onActive }: Props) {
  const current = changes.find(file => file.path === active) ?? changes[0]
  const root = useRef<HTMLDivElement>(null)
  const tabs = useRef<HTMLDivElement>(null)
  const [wide, setWide] = useState(true)
  const [layout, setLayout] = useState("unified")
  const split = wide && layout === "split"
  const { rows, digits } = useMemo(() => parse(current?.diff ?? [], split), [current, split])
  const [limit, setLimit] = useState(batch)
  const [target, setTarget] = useState<(Target & { path: string })>()
  const drafts = useRef(new Map<string, string>())
  const trigger = useRef<HTMLButtonElement>(null)
  useLayoutEffect(() => {
    if (!root.current) return
    const size = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width) setWide(entry.contentRect.width >= 420)
    })
    size.observe(root.current)
    return () => size.disconnect()
  }, [!!current])
  useLayoutEffect(() => {
    setLimit(batch)
    const rail = tabs.current, tab = rail?.querySelector<HTMLElement>('[aria-pressed="true"]')
    if (!rail || !tab) return
    const bounds = rail.getBoundingClientRect(), selected = tab.getBoundingClientRect()
    if (selected.left < bounds.left) rail.scrollLeft += selected.left - bounds.left
    if (selected.right > bounds.right) rail.scrollLeft += selected.right - bounds.right
  }, [current?.path])
  if (!current) return null

  const note = target?.path === current.path && comment ? target : undefined
  const noteKey = note && JSON.stringify([note.path, note.side, note.number])
  const close = () => {
    if (noteKey) drafts.current.delete(noteKey)
    setTarget(undefined)
    trigger.current?.focus({ preventScroll: true })
  }
  function cell(row: Row, side: Side, first: boolean) {
    const line = row[side]
    if (!line) return <span className="diff-blank" aria-hidden="true" />
    const label = "Comment on " + lineLabel({ side, number: line.number })
    const marked = line.emphasis
    return <span className="diff-cell" data-kind={row.changed ? side : "context"}>
      <span className="diff-numbers" aria-hidden="true">
        {split ? <span>{line.number}</span> : <><span>{row.old?.number}</span><span>{row.new?.number}</span></>}
      </span>
      <span className="diff-sign">
        <span aria-hidden="true">{row.changed ? side === "old" ? "−" : "+" : ""}</span>
        {comment && <button type="button" aria-label={label} title={label} tabIndex={first ? 0 : -1}
          className="focus-ring" data-comment-line="" onClick={event => {
            trigger.current = event.currentTarget
            setTarget({ path: current.path, side, number: line.number })
          }}><MessageSquarePlus aria-hidden="true" className="size-3.5" /></button>}
      </span>
      <span className="diff-text">{marked ? <>{marked[0]}<mark>{marked[1]}</mark>{marked[2]}</> : line.text}
        {line.eof && <span className="block text-xs text-muted-foreground">\ No newline at end of file</span>}
      </span>
    </span>
  }
  const first = rows.findIndex(row => !row.hunk)
  return <div ref={root} className="code-diff flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
    <div className="flex min-w-0 shrink-0 items-center gap-1 border-b border-border pr-2">
      <div ref={tabs} role="group" aria-label="Changed files" className="flex min-w-0 flex-1 overflow-x-auto">
        {changes.map(file => <button key={file.path} type="button" className="diff-tab focus-ring-inset"
          aria-label={"View changes in " + file.path} title={file.path} aria-pressed={file === current}
          onClick={() => onActive(file.path)}>
          <FileCode2 aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 truncate font-medium" dir="rtl"><bdi dir="ltr">{file.path}</bdi></span>
          <span className="font-mono text-success">+{file.added}</span>
          <span className="font-mono text-destructive">−{file.removed}</span>
        </button>)}
      </div>
      {changes.length > 1 && <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="ghost" size="icon-xs" title="All changed files" aria-label="All changed files"><ChevronDown /></Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="max-w-[min(24rem,90vw)]">
          <DropdownMenuRadioGroup value={current.path} onValueChange={onActive}>
            {changes.map(file => <DropdownMenuRadioItem key={file.path} value={file.path} className="h-auto min-h-8 text-xs">
              <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{file.path}</span>
              <span className="font-mono text-success">+{file.added}</span><span className="font-mono text-destructive">−{file.removed}</span>
            </DropdownMenuRadioItem>)}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>}
      {wide && <SegmentedControl aria-label="Diff layout" value={layout} onValueChange={setLayout} className="h-7 shrink-0">
        <SegmentedControlItem value="unified" title="Unified diff" aria-label="Unified diff" className="px-1.5"><Rows2 /></SegmentedControlItem>
        <SegmentedControlItem value="split" title="Side by side diff" aria-label="Side by side diff" className="px-1.5"><Columns2 /></SegmentedControlItem>
      </SegmentedControl>}
    </div>
    {split && <div className="grid shrink-0 grid-cols-2 border-b border-border bg-muted text-xs leading-6 text-muted-foreground">
      <span className="pl-3">Original</span><span className="border-l border-border pl-3">{comment ? "Draft" : "Updated"}</span>
    </div>}
    <pre key={current.path} tabIndex={0} aria-label={"Changes in " + current.path} data-split={split}
      className="m-0 min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain bg-code font-mono text-xs text-code-foreground focus-ring-inset"
      style={{ "--line-digits": digits + "ch" } as CSSProperties}
      onKeyDown={event => {
        if (!(event.target instanceof HTMLButtonElement) || !event.target.hasAttribute("data-comment-line")) return
        if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return
        event.preventDefault()
        const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>("[data-comment-line]"))
        buttons[buttons.indexOf(event.target) + (event.key === "ArrowDown" ? 1 : -1)]?.focus()
      }}>
      <code className="block">{rows.slice(0, limit).map((row, i) => {
        if (row.hunk) return <span key={i} className="diff-hunk">{row.hunk}</span>
        return <Fragment key={i}>
          <span className="diff-row">
            {split ? <>{cell(row, "old", first === i)}{cell(row, "new", first === i && !row.old)}</>
              : cell(row, row.new ? "new" : "old", first === i)}
          </span>
          {note && noteKey && row[note.side]?.number === note.number &&
            <Comment key={noteKey} target={note} text={drafts.current.get(noteKey) ?? ""}
              edit={text => drafts.current.set(noteKey, text)} cancel={close}
              submit={text => { close(); comment?.(note.path, note.number, note.side, text) }} />}
        </Fragment>
      })}</code>
      {rows.length > limit && <Button type="button" size="sm" variant="outline" className="m-2 font-sans" onClick={() => setLimit(limit + batch)}>
        Show {count(Math.min(batch, rows.length - limit), "more line")}
      </Button>}
    </pre>
  </div>
}
