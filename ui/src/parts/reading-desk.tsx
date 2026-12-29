import "@/styles/reading-desk.css"
import { Activity, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { Columns2, FileText, Maximize, Minimize, Newspaper, Plus, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { ExcerptInput } from "@/parts/excerpt"
import type { Paper, Post } from "@/parts/research"

type Source = Paper | Post
type Entry = { id: string; source: Source; anchor?: ExcerptInput }
type State = { tabs: Entry[]; active?: string; previous?: string; pair?: [string, string]; beside?: string }
const key = (source: Source) => ("ref" in source ? "paper:" : "post:") + source.id

export function useReadingTabs() {
  const [state, set] = useState<State>({ tabs: [] })
  const opened = state.tabs.find(t => t.id === state.active)?.source
  function open(source: Source, anchor?: ExcerptInput) {
    const id = key(source)
    set(({ tabs, beside, previous }) => {
      const existing = tabs.some(t => t.id === id)
      const next = existing ? tabs.map(t => t.id === id && anchor ? { ...t, anchor: { ...anchor } } : t) : [...tabs, { id, source, anchor }]
      return { tabs: next, active: id, previous: beside ?? previous, pair: beside && beside !== id ? [beside, id] : undefined }
    })
  }
  function activate(id: string) {
    set(s => s.active === id ? s : { tabs: s.tabs, active: id, previous: s.active ?? s.previous, pair: s.pair?.includes(id) ? s.pair : undefined })
  }
  function close(id: string) {
    set(({ tabs, pair }) => {
      const remaining = tabs.filter(t => t.id !== id)
      const next = pair?.find(t => t !== id) ?? remaining[Math.min(tabs.findIndex(t => t.id === id), remaining.length - 1)]?.id
      return { tabs: remaining, active: next }
    })
  }
  function split() {
    set(({ tabs, active, pair, previous }) => {
      if (!active || pair) return { tabs, active, previous }
      const other = tabs.find(t => t.id === previous && t.id !== active) ?? tabs.slice().reverse().find(t => t.id !== active)
      return other ? { tabs, active, previous: other.id, pair: [active, other.id] } : { tabs, beside: active }
    })
  }
  return { ...state, open, opened, activate, close, split, browse: () => set(s => ({ tabs: s.tabs, previous: s.active })) }
}

export type TabClose = { requested: boolean; done: () => void }

// The tab close button follows exactly the same unsaved-notes check as Back.
export function useTabClose(request: TabClose | undefined, leave: () => void, busy: boolean) {
  useEffect(() => {
    if (!request?.requested) return
    request.done()
    if (!busy) leave()
  }, [request, leave, busy])
}

export function activePane(element: Element | null) {
  return !!element && !element.closest('[data-reader-active="false"]')
}

type Desk = ReturnType<typeof useReadingTabs>
export function ReadingDesk({ desk, render }: {
  desk: Desk
  render: (entry: Entry, close: TabClose) => ReactNode
}) {
  const { tabs, active, pair, beside, activate } = desk
  const [closing, setClosing] = useState<string>()
  const [focus, setFocus] = useState(false)
  const [wide, setWide] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const immersive = !!active && focus
  const split = wide && pair
  useLayoutEffect(() => {
    if (!immersive) return
    document.body.setAttribute("data-reading-focus", "")
    return () => document.body.removeAttribute("data-reading-focus")
  }, [immersive])
  useLayoutEffect(() => {
    const el = root.current!
    const observer = new ResizeObserver(([size]) => setWide(size.contentRect.width >= 840))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  useLayoutEffect(() => {
    root.current?.querySelector('[role="tab"][aria-selected="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" })
  }, [active])
  useEffect(() => {
    if (!active) return
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing ||
          document.querySelector('[role="dialog"],[role="menu"],[role="listbox"]') ||
          root.current?.querySelector('[data-reader-active="true"] :is(.reading-assistant,[role="search"])')) return
      setFocus(false)
    }
    window.addEventListener("keydown", escape)
    return () => window.removeEventListener("keydown", escape)
  }, [active])
  return <div ref={root} className="reading-desk" data-pane="full">
    <div className="reader-tabs">
      <div className="reader-tablist" role="tablist" aria-label="Open readers">
        {tabs.map(({ id, source }, i) => <div key={id} role="presentation" className="reader-tab" data-current={id === active} data-paired={!!split && split.includes(id)}>
          <button type="button" role="tab" aria-selected={active === id} title={source.title} tabIndex={active ? active === id ? 0 : -1 : i === 0 ? 0 : -1}
            className="focus-ring-inset" onClick={() => activate(id)} onKeyDown={event => {
              const step = event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0
              if (!step && event.key !== "Home" && event.key !== "End") return
              event.preventDefault()
              const index = step ? (i + step + tabs.length) % tabs.length : event.key === "Home" ? 0 : tabs.length - 1
              activate(tabs[index].id)
              root.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[index]?.focus()
            }}>
            {"ref" in source ? <FileText /> : <Newspaper />}<span className="truncate">{source.title}</span>
          </button>
          <Button variant="ghost" size="icon-xs" aria-label={"Close " + source.title} title="Close tab"
            onClick={() => { activate(id); setClosing(id) }}><X /></Button>
        </div>)}
      </div>
      {active ? <>
        <Button variant="ghost" size="icon-sm" title="Open another source" aria-label="Open another source" onClick={desk.browse}><Plus /></Button>
        <div className="flex-1" />
        {(wide || pair) && <Button variant="ghost" size="icon-sm" aria-label="Split view" aria-pressed={!!pair}
          title={pair ? "Return to one document" : "Read two sources side by side"} onClick={desk.split}><Columns2 /></Button>}
        <Button variant="ghost" size="icon-sm" aria-label={focus ? "Exit focus mode" : "Focus mode"} aria-pressed={focus}
          title={focus ? "Exit focus mode (Esc)" : "Focus mode"} onClick={() => setFocus(!focus)}>
          {focus ? <Minimize /> : <Maximize />}
        </Button>
      </> : <span className="px-2 text-xs text-muted-foreground">{beside ? "Open another source to compare" : "Browse sources"}</span>}
    </div>
    <div className="reader-panes" data-split={!!split} hidden={!active}>
      {tabs.map(entry => <Activity key={entry.id} mode={(split ? split.includes(entry.id) : active === entry.id) ? "visible" : "hidden"}>
        <div className="reader-document" role="group" aria-label={entry.source.title} data-column={split ? split.indexOf(entry.id) : 0} data-reader-active={active === entry.id}
          style={{ order: split ? split.indexOf(entry.id) : 0 }}
          onPointerDownCapture={() => activate(entry.id)} onFocusCapture={() => activate(entry.id)}>
          {render(entry, { requested: closing === entry.id, done: () => setClosing(undefined) })}
        </div>
      </Activity>)}
    </div>
  </div>
}
