import "@/lib/pdfjs"
import "@/styles/pdf.css"
import { useEffect, useRef, useState, type ReactNode } from "react"
import { flushSync } from "react-dom"
import { ChevronDown, ChevronUp, List, Minus, Plus, Search, Undo2, X } from "lucide-react"
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist"
import { EventBus, LinkTarget, PDFFindController, PDFLinkService, PDFViewer } from "pdfjs-dist/web/pdf_viewer.mjs"
import workerFile from "pdfjs-dist/build/pdf.worker.min.mjs?url"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"

GlobalWorkerOptions.workerSrc = workerFile
const mac = navigator.userAgent.includes("Macintosh")
const desktop = navigator.userAgent.includes("BluefoldDesktop/")

type Item = { title: string; dest: string | unknown[] | null; items: Item[] }
type Entry = { title: string; dest: string | unknown[]; depth: number }
type Spot = { pageNumber: number; left: number; top: number }

const flat = (items: Item[], depth = 0): Entry[] => items.flatMap(({ title, dest, items }) => [...dest ? [{ title, dest, depth }] : [], ...depth < 2 ? flat(items, depth + 1) : []])

/** The pages of a PDF on this computer, with contents, search and zoom. PDF.js draws them. */
export default function Pdf({ url, title, page: start, onPage, lead, actions, children }: {
  url: string; title: string; page: number; onPage: (page: number) => void; lead: ReactNode; actions: ReactNode; children?: ReactNode
}) {
  const box = useRef<HTMLDivElement>(null)
  const sheets = useRef<HTMLDivElement>(null)
  const words = useRef<HTMLInputElement>(null)
  // Where reading goes on when this part of the window is hidden and shown again.
  const last = useRef<{ page: number; zoom: string; spot?: Spot }>({ page: start, zoom: "auto" })
  const tell = useRef(onPage)
  tell.current = onPage
  const [open, setOpen] = useState<{ viewer: PDFViewer; links: PDFLinkService; bus: EventBus; pages: number }>()
  const [failed, setFailed] = useState(false)
  const [contents, setContents] = useState<Entry[]>([])
  const [page, setPage] = useState(start)
  const [typed, setTyped] = useState<string>()
  const [percent, setPercent] = useState(100)
  const [before, setBefore] = useState<Spot>()
  const [finding, setFinding] = useState(false)
  const [query, setQuery] = useState("")
  const [found, setFound] = useState({ current: 0, total: 0 })

  function search() {
    flushSync(() => setFinding(true)) // the field is there before the next key arrives
    words.current?.focus()
    words.current?.select()
  }

  useEffect(() => {
    const container = box.current!
    const over = new AbortController()
    const bus = new EventBus()
    const links = new PDFLinkService({ eventBus: bus, externalLinkTarget: LinkTarget.BLANK, externalLinkRel: "noreferrer" })
    const viewer = new PDFViewer({
      container, viewer: sheets.current!, eventBus: bus, linkService: links, findController: new PDFFindController({ eventBus: bus, linkService: links }),
      annotationMode: 1, annotationEditorMode: -1, removePageBorders: true, abortSignal: over.signal, // the types leave the signal out
    } as ConstructorParameters<typeof PDFViewer>[0])
    links.setViewer(viewer)
    // The desktop window opens secure addresses only, and older papers still say http.
    const address = links.addLinkAttributes.bind(links)
    links.addLinkAttributes = (link, url, ...more) => address(link, desktop ? url.replace(/^http:/i, "https:") : url, ...more)
    // Called before a citation or a section is opened, which is the only history this window needs.
    links.setHistory({ pushCurrentPosition: () => setBefore(last.current.spot), push() {}, pushPage() {} })
    bus.on("updateviewarea", ({ location }: { location: Spot }) => { last.current.spot = location })
    bus.on("pagesinit", () => {
      const { page, zoom, spot } = last.current
      viewer.currentScaleValue = zoom
      if (spot) links.goToXY(spot.pageNumber, spot.left, spot.top)
      else viewer.currentPageNumber = Math.min(page, viewer.pagesCount)
      setOpen({ viewer, links, bus, pages: viewer.pagesCount })
      container.focus({ preventScroll: true })
    })
    bus.on("pagechanging", ({ pageNumber }: { pageNumber: number }) => {
      last.current.page = pageNumber
      setPage(pageNumber)
      setBefore(old => old?.pageNumber === pageNumber ? undefined : old)
      tell.current(pageNumber)
    })
    bus.on("scalechanging", ({ scale, presetValue }: { scale: number; presetValue?: string }) => {
      last.current.zoom = presetValue ?? String(scale)
      setPercent(Math.round(scale * 100))
    })
    const count = ({ matchesCount }: { matchesCount: { current: number; total: number } }) => setFound(matchesCount)
    bus.on("updatefindmatchescount", count)
    bus.on("updatefindcontrolstate", count)

    // The rules of the server allow no WebAssembly. Scripts beside the window read those images instead, see vite.config.ts.
    const job = getDocument({ url, useWasm: false, wasmUrl: "/pdfjs/wasm/", standardFontDataUrl: "/pdfjs/standard_fonts/" })
    job.promise.then(async pdf => {
      links.setDocument(pdf)
      viewer.setDocument(pdf)
      const outline = await pdf.getOutline().catch(() => null)
      if (!over.signal.aborted) setContents(flat(outline ?? []))
    }).catch(() => { if (!over.signal.aborted) setFailed(true) })

    // The page follows the width of the window until somebody picks a zoom.
    const fit = new ResizeObserver(() => {
      if (viewer.pdfDocument && container.clientWidth && Number.isNaN(Number(last.current.zoom))) viewer.currentScaleValue = last.current.zoom
      viewer.update()
    })
    fit.observe(container)
    // A pinch on a trackpad arrives as a wheel with Ctrl. Small steps add up, as PDF.js rounds the zoom to whole percent.
    let pinch = 1
    container.addEventListener("wheel", event => {
      if (!event.ctrlKey) return
      event.preventDefault()
      pinch *= Math.exp(-Math.max(-25, Math.min(25, event.deltaY)) / 100)
      if (Math.abs(pinch - 1) < .02) return
      viewer.updateScale({ scaleFactor: pinch, drawingDelay: 300, origin: [event.clientX, event.clientY] })
      pinch = 1
    }, { passive: false, signal: over.signal })
    addEventListener("keydown", event => {
      if (!(mac ? event.metaKey : event.ctrlKey) || event.shiftKey || event.altKey || event.key.toLowerCase() !== "f" || document.querySelector('[role="dialog"]')) return
      event.preventDefault()
      search()
    }, { signal: over.signal })
    return () => {
      fit.disconnect()
      viewer.setDocument(null)
      links.setDocument(null)
      over.abort()
      void job.destroy()
      setOpen(undefined)
    }
  }, [url])

  const find = (query: string, type: "" | "again", findPrevious = false) =>
    open?.bus.dispatch("find", { source: null, type, query, findPrevious, highlightAll: true, caseSensitive: false, entireWord: false, matchDiacritics: false })
  function close() {
    setFinding(false)
    open?.bus.dispatch("findbarclose", { source: null })
    box.current?.focus({ preventScroll: true })
  }
  const tool = (name: string, icon: ReactNode, press: () => void, pressed?: boolean) =>
    <Button type="button" variant="ghost" size="icon-sm" title={name} aria-label={name} aria-pressed={pressed} disabled={!open} onClick={press}>{icon}</Button>

  return <>
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-3 py-1.5">
      <div className="flex min-w-40 flex-1 items-center gap-1">{lead}</div>
      <div className="flex flex-wrap items-center gap-0.5 text-xm">
        {contents.length > 0 && <DropdownMenu>
          <DropdownMenuTrigger asChild><Button type="button" variant="ghost" size="icon-sm" title="Contents" aria-label="Contents"><List /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="max-h-[70dvh] w-80 max-w-[calc(100vw-2rem)] overflow-y-auto">
            {contents.map((entry, i) => <DropdownMenuItem key={i} className="h-auto min-h-menu-item" style={{ paddingLeft: `${.6 + entry.depth * .9}rem` }} onSelect={() => void open?.links.goToDestination(entry.dest as string)}>
              <span className="min-w-0 [overflow-wrap:anywhere]">{entry.title}</span>
            </DropdownMenuItem>)}
          </DropdownMenuContent>
        </DropdownMenu>}
        {tool("Find in this paper", <Search />, () => finding ? close() : search(), finding)}
        <form className="mx-2 flex items-center gap-1.5 text-muted-foreground tabular-nums" onSubmit={event => {
          event.preventDefault()
          const wanted = Number(typed)
          if (open && Number.isInteger(wanted) && wanted >= 1) open.viewer.currentPageNumber = Math.min(wanted, open.pages)
          setTyped(undefined)
          box.current?.focus({ preventScroll: true })
        }}>
          <Input size="sm" className="h-control-sm w-11 px-1 text-center" inputMode="numeric" autoComplete="off" aria-label="Page" disabled={!open} value={typed ?? page}
            onFocus={event => event.target.select()} onChange={event => setTyped(event.target.value)} onBlur={() => setTyped(undefined)} />
          <span>of {open?.pages ?? "…"}</span>
        </form>
        {tool("Zoom out", <Minus />, () => open?.viewer.decreaseScale())}
        <Button type="button" variant="ghost" size="sm" className="w-13 px-0 tabular-nums" title="Fit to the window" aria-label={`Zoom ${percent}%. Fit to the window`} disabled={!open}
          onClick={() => { if (open) open.viewer.currentScaleValue = "auto" }}>{percent}%</Button>
        {tool("Zoom in", <Plus />, () => open?.viewer.increaseScale())}
      </div>
      <div className="flex items-center gap-1">{actions}</div>
    </div>
    <div className="relative flex min-h-0 flex-1">
      <div className="relative min-w-0 flex-1 bg-muted">
        <div ref={box} tabIndex={0} role="region" aria-label={title} className="peer absolute inset-0 overflow-auto outline-hidden">
          <div ref={sheets} className="pdfViewer" />
        </div>
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 inset-ring-ring/50 peer-focus-visible:inset-ring" />
        {!open && <p role="status" className="absolute inset-x-0 top-8 px-5 text-center text-xm text-muted-foreground">
          {failed ? "This PDF could not be opened. Try the original on arXiv." : "Opening the paper…"}
        </p>}
        {finding && <form role="search" className="absolute top-2 right-4 left-4 z-10 ml-auto flex w-fit max-w-full items-center gap-1 rounded-lg border border-border bg-background p-1 shadow-dialog"
          onSubmit={event => { event.preventDefault(); find(query, "again") }} onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); close() } }}>
          <Input ref={words} size="sm" className="h-control-sm w-52 min-w-0" autoComplete="off" spellCheck={false} aria-label="Find in this paper" placeholder="Find in this paper" value={query}
            onChange={event => { setQuery(event.target.value); find(event.target.value, "") }} />
          <span role="status" className="min-w-16 px-1 text-center text-xs text-muted-foreground tabular-nums">{!query ? "" : found.total ? `${found.current} of ${found.total}` : "No match"}</span>
          {tool("Previous match", <ChevronUp />, () => find(query, "again", true))}
          {tool("Next match", <ChevronDown />, () => find(query, "again"))}
          {tool("Close search", <X />, close)}
        </form>}
        {before && <Button type="button" size="sm" variant="outline" className="absolute bottom-4 left-1/2 z-10 -translate-x-1/2 shadow-dialog"
          onClick={() => { open?.links.goToXY(before.pageNumber, before.left, before.top); setBefore(undefined) }}><Undo2 />Back to page {before.pageNumber}</Button>}
      </div>
      {children}
    </div>
  </>
}
