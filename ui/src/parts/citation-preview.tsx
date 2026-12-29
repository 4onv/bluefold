import { useEffect, useMemo, useRef, useState, type RefObject } from "react"
import type { PDFViewer } from "pdfjs-dist/web/pdf_viewer.mjs"
import { BookOpen, ExternalLink, X } from "lucide-react"
import { Popover } from "radix-ui"
import { call, useAction, useCall } from "@/api"
import { Button } from "@/components/ui/button"
import { menuPanel } from "@/components/ui/menu-styles"
import { ProblemNote } from "@/parts/state"
import type { Paper } from "@/parts/research"

export type Reference = { text: string; arxiv?: string | null; page?: number }
type Hit = { element: HTMLElement; reference: Reference }
const plain = (value: string) => value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim()
const base = (id: string) => id.replace(/v\d+$/, "")
const identifier = /^\d{4}\.\d{4,5}(?:v[1-9]\d{0,3})?$/

function findPaper(reference: Reference, library: Paper[]) {
  const ids = new Set(Array.from(reference.text.matchAll(/(?:arxiv\s*:\s*|arxiv\.org\/(?:abs|pdf)\/)(\d{4}\.\d{4,5}(?:v[1-9]\d{0,3})?)\b/gi), m => m[1]))
  if (reference.arxiv === null || ids.size > 1) return { id: undefined, paper: undefined }
  const id = reference.arxiv ?? [...ids][0]
  if (id && identifier.test(id)) {
    return { id, paper: library.find(p => p.id === id) ?? library.find(p => base(p.id) === id) }
  }
  // No fuzzy title guess. Two plausible matches are grounds to show only the reference.
  const text = " " + plain(reference.text) + " "
  const matches = library.filter(p => {
    const title = plain(p.title)
    return title.length >= 18 && text.includes(" " + title + " ")
  })
  return { id: undefined, paper: matches.length === 1 ? matches[0] : undefined }
}

function related(text: string, library: Paper[], id?: string) {
  const words = (s: string) => new Set(plain(s).split(" ").filter(w => w.length >= 4 && !/^(?:\d+|with|from|this|that|paper|arxiv|https|proceedings|international|conference)$/.test(w)))
  const terms = words(text)
  return library.filter(p => !id || base(p.id) !== base(id))
    .map(p => ({ paper: p, overlap: [...words(p.title)].filter(w => terms.has(w)).length }))
    .filter(row => row.overlap >= 2).sort((a, b) => b.overlap - a.overlap).slice(0, 2)
}

function Details({ reference, library }: { reference: Reference; library: Paper[] }) {
  const { id, paper } = useMemo(() => findPaper(reference, library), [reference, library])
  const [found, setFound] = useState<Paper>()
  const lookup = useAction()
  const match = paper ?? found
  const others = useMemo(() => related(match?.title ?? reference.text, library, match?.id ?? id), [library, reference, match, id])
  return <>
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <BookOpen className="size-4" /><span className="mr-auto font-medium">{reference.page ? "Reference · Page " + reference.page : "Reference"}</span>
      <Popover.Close asChild><Button size="icon-xs" variant="ghost" aria-label="Close citation"><X /></Button></Popover.Close>
    </div>
    <p dir="auto" className="text-sm leading-relaxed">{reference.text}</p>
    {match && <div className="grid gap-1.5 border-t pt-3">
      <span className="text-xs text-muted-foreground">{paper ? "In your library" : "arXiv"} · {match.id}</span>
      <a className="font-medium hover:underline" href={"https://arxiv.org/abs/" + encodeURIComponent(match.id)}
        target="_blank" rel="noreferrer">{match.title} <ExternalLink className="inline size-3" /></a>
      <p dir="auto" className="leading-relaxed text-muted-foreground">{match.abstract}</p>
    </div>}
    {!match && id && <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="outline" loading={lookup.going} disabled={lookup.going}
        onClick={() => void lookup.run(async () => setFound(await call<Paper>("lookup_paper", { identifier: id })))}>
        Look up abstract
      </Button>
      <span className="text-xs text-muted-foreground">Search arXiv for {id}</span>
      <ProblemNote problem={lookup.problem} />
    </div>}
    {!!others.length && <div className="grid gap-2 border-t pt-3">
      <span className="text-xs text-muted-foreground">Related titles in your library</span>
      {others.map(({ paper }) => <details key={paper.id}>
        <summary className="cursor-pointer">{paper.title}</summary>
        <p className="mt-2 leading-relaxed text-muted-foreground">{paper.abstract}</p>
      </details>)}
    </div>}
  </>
}

// Delegate events so long papers do not mount hundreds of popovers. PDF.js also
// replaces link annotations when pages leave its render buffer.
export function CitationPreview({ root, references, viewer }: {
  root: RefObject<HTMLDivElement | null>; references?: Reference[]; viewer?: PDFViewer
}) {
  const [hit, setHit] = useState<Hit>()
  const [started, setStarted] = useState(false)
  const { data: library } = useCall<Paper[]>(started ? "paper_library" : null)
  const popover = useRef<HTMLDivElement>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const generation = useRef(0)
  function cancel() {
    clearTimeout(timer.current)
    generation.current++
  }
  function close() {
    cancel()
    setHit(undefined)
  }
  function leave() {
    cancel()
    timer.current = setTimeout(() => {
      if (!popover.current?.contains(document.activeElement)) setHit(undefined)
    }, 220)
  }
  useEffect(() => {
    const scope = root.current
    if (!scope) return
    const events = new AbortController()
    const options = { signal: events.signal }
    const target = (event: Event) => event.target instanceof Element
      ? event.target.closest<HTMLElement>(viewer ? '.annotationLayer a[href^="#"]' : "[data-paper-citation]") : null
    function reveal(element: HTMLElement, delay: number) {
      cancel()
      const token = generation.current
      timer.current = setTimeout(async () => {
        const reference = viewer ? await pdfReference(viewer, element).catch(() => undefined)
          : references?.[Number(element.dataset.paperCitation)]
        if (token !== generation.current || !element.isConnected || !reference || !document.getSelection()?.isCollapsed) return
        setStarted(true)
        setHit({ element, reference })
      }, delay)
    }
    scope.addEventListener("pointerover", e => {
      const el = target(e)
      if (el && !e.buttons && e.pointerType !== "touch") reveal(el, 300)
    }, options)
    scope.addEventListener("pointerout", e => { if (target(e)) leave() }, options)
    scope.addEventListener("focusin", e => {
      const el = target(e)
      if (el && el.matches(":focus-visible")) reveal(el, 0)
    }, options)
    scope.addEventListener("focusout", e => { if (target(e)) leave() }, options)
    scope.addEventListener("pointerdown", cancel, options)
    scope.addEventListener("click", e => {
      const el = target(e)
      if (viewer) close() // Keep PDF.js link navigation intact.
      else if (el) reveal(el, 0)
    }, options)
    scope.addEventListener("keydown", e => {
      const el = target(e)
      if (!el || viewer) return
      if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") {
        e.preventDefault()
        if (popover.current) popover.current.querySelector("button")?.focus({ preventScroll: true })
        else reveal(el, 0)
      }
    }, options)
    scope.parentElement?.closest(".reading-scroll, [role=region]")?.addEventListener("scroll", close, options)
    return () => { events.abort(); close() }
  }, [root, references, viewer])
  if (!hit) return null
  return <Popover.Root open onOpenChange={open => {
    if (open) return
    if (popover.current?.contains(document.activeElement)) hit.element.focus({ preventScroll: true })
    close()
  }}>
    <Popover.Anchor virtualRef={{ current: hit.element }} />
    <Popover.Portal>
      <Popover.Content ref={popover} aria-label="Citation preview" side="top" sideOffset={6} collisionPadding={12}
        onPointerEnter={cancel} onPointerLeave={leave} onFocus={cancel}
        onOpenAutoFocus={e => e.preventDefault()} onCloseAutoFocus={e => e.preventDefault()}
        className={menuPanel + " grid w-96 max-w-[calc(100vw-2rem)] max-h-[min(60dvh,var(--radix-popover-content-available-height))] gap-3 overscroll-contain bg-popover p-4 text-xm [overflow-wrap:anywhere]"}>
        <Details key={hit.element.dataset.paperCitation ?? hit.element.getAttribute("href")} reference={hit.reference} library={library ?? []} />
      </Popover.Content>
    </Popover.Portal>
  </Popover.Root>
}

// PDF.js encodes internal destinations in the fragment. Resolve just that page
// from the open document, never an external URL. Only preview bibliography-like entries.
async function pdfReference(viewer: PDFViewer, element: HTMLElement): Promise<Reference | undefined> {
  const pdf = viewer.pdfDocument
  const fragment = element.getAttribute("href")?.slice(1)
  if (!pdf || !fragment || fragment.length > 2048) return
  const name = unescape(fragment)
  const destination = name.startsWith("[") ? JSON.parse(name) : await pdf.getDestination(name)
  if (!Array.isArray(destination)) return
  const [ref, kind, x, y] = destination
  const page = typeof ref === "number" ? ref + 1 : await pdf.getPageIndex(ref) + 1
  const content = await (await pdf.getPage(page)).getTextContent()
  const items = content.items.filter(item => "str" in item).filter(item => item.str.trim())
  const top = kind?.name === "XYZ" ? y : kind?.name === "FitH" ? x : null
  // In two-column papers the first item at this height may be a different
  // reference. Use the destination's horizontal position when it is supplied.
  const start = items.findIndex(item => (top == null || item.transform[5] <= top + 3) &&
    (kind?.name !== "XYZ" || x == null || item.transform[4] >= x - 30))
  if (start < 0) return
  const words: string[] = []
  let previous = items[start]
  for (const item of items.slice(start, start + 100)) {
    if (previous.height && Math.abs(previous.transform[5] - item.transform[5]) > previous.height * 1.9) break
    if (words.length && /^\s*\[[^\]]{1,30}\]/.test(item.str)) break
    words.push(item.str)
    previous = item
    if (words.length >= 10 && item.hasEOL && /[.?!]\s*$/.test(item.str)) break
  }
  const text = words.join(" ").replace(/\s+/g, " ").trim().slice(0, 1200)
  if (text && (/^(cite|bib)[.:_-]/i.test(name) || /^\[\s*[\w-]{1,24}\s*\]/.test(text))) return { text, page }
}

export function PdfCitationPreview({ sheets, viewer }: { sheets: RefObject<HTMLDivElement | null>; viewer: PDFViewer }) {
  return <CitationPreview root={sheets} viewer={viewer} />
}
