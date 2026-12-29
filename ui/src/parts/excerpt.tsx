import { useEffect, useState, type RefObject } from "react"
import { BookPlus } from "lucide-react"
import { Button } from "@/components/ui/button"
import { toast } from "@/components/ui/toast"
import type { Paper, Post } from "@/parts/research"

export type ExcerptInput = {
  kind: "paper" | "post"
  sourceId: string
  title: string
  url: string
  mode: "abstract" | "summary" | "text" | "pdf" | "post"
  quote: string
  context: string
  section: string
  page: number | null
  offset?: number
}

export type EvidenceProps = { onClip?: (input: ExcerptInput) => void; anchor?: ExcerptInput }
type Container = RefObject<HTMLElement | null>

const elementAt = (node: Node) => node instanceof Element ? node : node.parentElement
const clean = (text: string) => text.trim().replace(/\s+/g, " ")

/** Restrict evidence to the original source. Notes, agent guides and reader controls stay out. */
export function captureExcerpt(container: HTMLElement | null, source: Paper | Post, mode: ExcerptInput["mode"]) {
  const selection = document.getSelection()
  if (!container || !selection || selection.isCollapsed || selection.rangeCount !== 1) return
  const range = selection.getRangeAt(0)
  const start = elementAt(range.startContainer)
  const root = mode === "text" ? start?.closest("[data-reading-text]")
    : mode === "post" ? start?.closest(".post")
    : mode === "pdf" ? start?.closest(".pdfViewer .textLayer") : container
  if (!root || !container.contains(root) || !root.contains(range.commonAncestorContainer)) return
  const quote = selection.toString().trim()
  if (!quote) return
  const page = mode === "pdf" ? Number(root.closest("[data-page-number]")?.getAttribute("data-page-number")) : null
  if (page !== null && (!Number.isInteger(page) || page < 1)) return
  const prefix = document.createRange()
  prefix.selectNodeContents(root)
  prefix.setEnd(range.startContainer, range.startOffset)
  const offset = prefix.toString().length
  let section = mode === "abstract" ? "Abstract" : mode === "summary" ? "Summary" : ""
  for (const heading of root.querySelectorAll("h1,h2,h3,h4,h5,h6")) {
    if (range.comparePoint(heading, 0) > 0) break
    section = clean(heading.textContent ?? "").slice(0, 300)
  }
  const paragraph = start?.closest("p,li,pre,figcaption,blockquote") ?? root
  const context = clean(paragraph.textContent ?? "")
  const around = root.textContent ?? ""
  const end = offset + range.toString().length
  const nearby = () => clean(around.slice(Math.max(0, offset - 220), offset) + " […] " + around.slice(end, end + 220))
  const paper = "ref" in source
  return {
    kind: paper ? "paper" as const : "post" as const, sourceId: source.id, title: source.title,
    url: paper ? "https://arxiv.org/abs/" + source.id : source.url, mode, quote, section, page, offset,
    context: context === clean(quote) ? "" : context.length <= 1000 && paragraph.contains(range.endContainer) ? context : nearby(),
  }
}

export function useExcerpt(container: Container, source: Paper | Post, mode: ExcerptInput["mode"]): ExcerptInput | undefined {
  const [excerpt, setExcerpt] = useState<ExcerptInput>()
  useEffect(() => {
    const update = () => setExcerpt(captureExcerpt(container.current, source, mode))
    document.addEventListener("selectionchange", update)
    return () => document.removeEventListener("selectionchange", update)
  }, [container, source, mode])
  return excerpt?.sourceId === source.id && excerpt.mode === mode ? excerpt : undefined
}

export function EvidenceButton({ container, source, mode, onClip }: {
  container: Container; source: Paper | Post; mode: ExcerptInput["mode"]; onClip?: EvidenceProps["onClip"]
}) {
  const excerpt = useExcerpt(container, source, mode)
  if (!onClip || !excerpt) return null
  return <Button size="sm" variant="secondary" type="button" aria-label="Add as evidence" title="Add as evidence"
    onMouseDown={e => e.preventDefault()} onClick={() => {
      if (excerpt.quote.length > 4000) return toast.error("Select a shorter passage of up to 4,000 characters.")
      onClip(excerpt)
      document.getSelection()?.removeAllRanges()
    }}><BookPlus /><span className="reader-label">Add as evidence</span></Button>
}

/** Resolve a passage inside this reader only, including a recycled PDF.js page. */
export function sourceRoot(view: HTMLElement, excerpt: ExcerptInput) {
  if (excerpt.mode === "pdf") return view.querySelector(`.pdfViewer [data-page-number="${excerpt.page}"] .textLayer`)
  if (excerpt.mode === "text") return view.querySelector("[data-reading-text]")
  if (excerpt.mode === "post") return view.querySelector(".post")
  return view
}

// PDF.js gives every page role="region". Only the outer viewer can scroll.
export function readerScroller(element: Element) {
  return element.closest<HTMLElement>(".reading-scroll, [data-reader-overview], [data-pdf-scroll]")
}

export function revealPassage(scroll: HTMLElement, range: Range) {
  const box = scroll.getBoundingClientRect()
  const rect = range.getBoundingClientRect()
  const page = range.startContainer.parentElement?.closest(".pdfViewer .page")?.getBoundingClientRect()
  // Keep the target page in view. Letting the next page take most of the
  // viewport changes PDF.js's current page and can trigger a different zoom.
  const top = rect.top - scroll.clientHeight * .26
  scroll.scrollTop += (page ? Math.max(page.top, Math.min(top, page.bottom - scroll.clientHeight)) : top) - box.top
  if (page && (rect.left < box.left || rect.right > box.left + scroll.clientWidth)) {
    const line = range.getClientRects()[0] ?? rect
    scroll.scrollLeft += line.left - box.left - Math.max(0, (scroll.clientWidth - line.width) / 2)
  }
}

/** Selection.toString() inserts whitespace between blocks and PDF spans. Locate the same words
 * across text nodes without rewriting the source HTML. Never guess among duplicate matches. */
export function locateExcerpt(root: Element, anchor: ExcerptInput) {
  const text = root.textContent ?? ""
  const compact = (s: string) => s.replace(/\s/g, "")
  const needle = compact(anchor.quote)
  const content = compact(text)
  if (!needle) return
  let index = anchor.offset == null ? -1 : compact(text.slice(0, anchor.offset)).length
  if (index < 0 || !content.startsWith(needle, index)) {
    index = content.indexOf(needle)
    if (index < 0 || content.indexOf(needle, index + 1) >= 0) return
  }
  const range = document.createRange()
  const nodes = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  let count = 0
  for (let node = nodes.nextNode(); node; node = nodes.nextNode()) {
    const chars = node.nodeValue ?? ""
    for (let i = 0; i < chars.length; i++) {
      if (/\s/.test(chars[i])) continue
      if (count === index) range.setStart(node, i)
      if (++count === index + needle.length) {
        range.setEnd(node, i + 1)
        return range
      }
    }
  }
}

// Highlight names are global to the window. Replace only this pane's ranges.
const marks = new Map<string, Map<object, Range[]>>()
export function readerMarks(name: string, pane: object, ranges: Range[] = []) {
  if (!CSS.highlights) return
  const groups = marks.get(name) ?? new Map<object, Range[]>()
  if (ranges.length) groups.set(pane, ranges)
  else groups.delete(pane)
  if (!groups.size) {
    marks.delete(name)
    CSS.highlights.delete(name)
  } else {
    marks.set(name, groups)
    CSS.highlights.set(name, new Highlight(...Array.from(groups.values()).flat()))
  }
}

export const clearEvidence = (scroll: HTMLElement) => readerMarks("bluefold-evidence", scroll)

export function revealEvidence(root: Element | null, scroll: HTMLElement, anchor: ExcerptInput, jump = true) {
  const range = root && locateExcerpt(root, anchor)
  if (!range) {
    if (jump) toast.warning("Could not locate this passage in the current copy. Your saved excerpt is unchanged.")
    return
  }
  if (jump) {
    const top = range.getBoundingClientRect().top - scroll.getBoundingClientRect().top
    scroll.scrollTop += top - scroll.clientHeight * .3
  }
  if (CSS.highlights) readerMarks("bluefold-evidence", scroll, [range])
  else if (jump) {
    const selection = document.getSelection()
    selection?.removeAllRanges()
    selection?.addRange(range)
  }
}
