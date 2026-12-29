import { memo, useMemo, useRef, type ReactNode } from "react"
import DOMPurify from "dompurify"
import temml from "temml"
import { CitationPreview, type Reference } from "@/parts/citation-preview"

type Formula = { start: number; paragraph: number; text: string }
type Citation = { start: number; end: number; paragraph: number; section: number; reference: number; last: number; arxiv?: string | null }
type Marker = Formula | { start: number; end: number; index: number }
export type Section = { heading: string; paragraphs: string[]; formulas?: Formula[]; citations?: Citation[] }

// Only render TeX that arXiv identified as math. Unrecognised expressions stay as
// literal text. No page markup, external references or TeX commands are trusted.
function formula(text: string, key: number, displayMode = false) {
  if (text.length > 2048) return text
  try {
    const source = temml.renderToString(text, { trust: false, displayMode, maxExpand: 120, maxSize: [12, 12], throwOnError: true })
    const html = DOMPurify.sanitize(source, {
      USE_PROFILES: { mathMl: true }, ALLOW_DATA_ATTR: false,
      FORBID_ATTR: ["style", "class", "id", "href", "src", "xlink:href"],
      FORBID_TAGS: ["annotation", "annotation-xml", "mglyph"],
    })
    if (html.startsWith("<math")) return <span key={key} title={text} className="reading-math" dangerouslySetInnerHTML={{ __html: html }} />
  } catch { /* Read the original expression. */ }
  return text
}

function paragraph(text: string, markers?: Marker[]) {
  if (!markers) return text
  // arXiv uses a table row for a numbered display equation. Only separate the
  // number when the entire row consists of a formula and its numeric label.
  if (markers.length === 1 && "text" in markers[0] && markers[0].start === 0 && text.startsWith(markers[0].text)) {
    const expression = markers[0].text
    const label = text.slice(expression.length).match(/^(?:\s*\|)+\s*(\(\d+(?:\.\d+)*[a-z]?\))$/i)
    if (label) return <span className="flex min-w-0 items-center justify-between gap-3">
      <span className="min-w-0 flex-1 text-center">{formula(expression, 0, true)}</span>
      <span className="text-sm text-muted-foreground">{label[1]}</span>
    </span>
  }
  const nodes: ReactNode[] = []
  let offset = 0
  for (const item of markers.sort((a, b) => a.start - b.start)) {
    if (item.start < offset) continue
    if ("index" in item) {
      const label = text.slice(item.start, item.end)
      nodes.push(text.slice(offset, item.start), <span key={item.start} role="button" tabIndex={0}
        aria-haspopup="dialog" aria-label={"Preview citation " + label} data-paper-citation={item.index}
        className="cursor-pointer rounded-xs text-(--action-ink) underline decoration-dotted underline-offset-4 focus-ring hover:bg-(--selection-tint)">{label}</span>)
      offset = item.end
      continue
    }
    if (!text.startsWith(item.text, item.start) || !item.text) continue
    nodes.push(text.slice(offset, item.start), formula(item.text, item.start))
    offset = item.start + item.text.length
  }
  nodes.push(text.slice(offset))
  return nodes
}

function markReferences(sections: Section[]) {
  const references: Reference[] = []
  const entries = new Map<string, number>()
  // Earlier reading copies can still resolve a unique, bracketed number
  // when its bibliography has an entry explicitly labelled with that number.
  const numbered = new Map<string, Reference | null>()
  const bibliography = (section: Section) => /^(?:\d+\.?\s*)?(?:references|bibliography)$/i.test(section.heading.trim())
  for (const section of sections.filter(bibliography)) {
    for (const text of section.paragraphs) {
      const number = text.match(/^\[(\d{1,4})\]\s*\S/)?.[1]
      if (number) numbered.set(number, numbered.has(number) ? null : { text: text.slice(0, 1500) })
    }
  }
  const paragraphs = sections.map(section => {
    const markers = new Map<number, Marker[]>()
    function add(index: number, marker: Marker) {
      if (!markers.has(index)) markers.set(index, [])
      markers.get(index)!.push(marker)
    }
    for (const item of section.formulas ?? []) add(item.paragraph, item)
    for (const { paragraph, start, end, section: target, reference, last, arxiv } of section.citations ?? []) {
      const key = target + "-" + reference
      let index = entries.get(key)
      if (index === undefined) {
        const text = sections[target]?.paragraphs.slice(reference, last + 1).join(" ").slice(0, 1500)
        if (!text) continue
        index = references.push({ text, arxiv }) - 1
        entries.set(key, index)
      }
      add(paragraph, { start, end, index })
    }
    if (numbered.size && !bibliography(section)) section.paragraphs.forEach((text, i) => {
      if (markers.get(i)?.some(m => "index" in m)) return
      for (const match of text.matchAll(/\[(\d{1,4})\]/g)) {
        if (references.length >= 4096) break
        const ref = numbered.get(match[1])
        if (ref) add(i, { start: match.index, end: match.index + match[0].length, index: references.push(ref) - 1 })
      }
    })
    return markers
  })
  return { references, paragraphs }
}

export default memo(function PaperText({ sections }: { sections: Section[] }) {
  const root = useRef<HTMLDivElement>(null)
  const { references, paragraphs } = useMemo(() => markReferences(sections), [sections])
  return <div ref={root} data-reading-text="" className="grid min-w-0 grid-cols-1 gap-8">
    {sections.map((section, i) => {
      const markers = paragraphs[i]
      return <section key={i} className="grid min-w-0 grid-cols-1 gap-4">
        <h2 className="reading-heading">{section.heading || "Section " + (i + 1)}</h2>
        {section.paragraphs.map((text, j) => <p className="reading-copy" key={j}>{paragraph(text, markers.get(j))}</p>)}
      </section>
    })}
    {!!references.length && <CitationPreview root={root} references={references} />}
  </div>
})
