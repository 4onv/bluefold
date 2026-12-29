import { useEffect, useState, type RefObject } from "react"
import { Highlighter } from "lucide-react"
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
    }}><Highlighter /><span className="reader-label">Add as evidence</span></Button>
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

export const clearEvidence = () => { CSS.highlights?.delete("bluefold-evidence") }

export function revealEvidence(root: Element | null, scroll: HTMLElement, anchor: ExcerptInput) {
  const range = root && locateExcerpt(root, anchor)
  if (!range) {
    toast.warning("Could not locate this passage in the current copy. Your saved excerpt is unchanged.")
    return
  }
  const top = range.getBoundingClientRect().top - scroll.getBoundingClientRect().top
  scroll.scrollTop += top - scroll.clientHeight * .3
  if (CSS.highlights) CSS.highlights.set("bluefold-evidence", new Highlight(range))
  else {
    const selection = document.getSelection()
    selection?.removeAllRanges()
    selection?.addRange(range)
  }
}
