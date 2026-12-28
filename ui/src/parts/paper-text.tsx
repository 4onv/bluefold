import { memo, type ReactNode } from "react"
import DOMPurify from "dompurify"
import temml from "temml"

type Formula = { start: number; paragraph: number; text: string }
export type Section = { heading: string; paragraphs: string[]; formulas?: Formula[] }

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

function paragraph(text: string, markers?: Formula[]) {
  if (!markers) return text
  // arXiv uses a table row for a numbered display equation. Only separate the
  // number when the entire row consists of a formula and its numeric label.
  if (markers.length === 1 && markers[0].start === 0 && text.startsWith(markers[0].text)) {
    const expression = markers[0].text
    const label = text.slice(expression.length).match(/^(?:\s*\|)+\s*(\(\d+(?:\.\d+)*[a-z]?\))$/i)
    if (label) return <span className="flex min-w-0 items-center justify-between gap-3">
      <span className="min-w-0 flex-1 text-center">{formula(expression, 0, true)}</span>
      <span className="text-sm text-muted-foreground">{label[1]}</span>
    </span>
  }
  const nodes: ReactNode[] = []
  let offset = 0
  for (const item of markers) {
    if (item.start < offset || !text.startsWith(item.text, item.start) || !item.text) continue
    nodes.push(text.slice(offset, item.start), formula(item.text, item.start))
    offset = item.start + item.text.length
  }
  nodes.push(text.slice(offset))
  return nodes
}

export default memo(function PaperText({ sections }: { sections: Section[] }) {
  return <div data-reading-text="" className="grid min-w-0 grid-cols-1 gap-8">
    {sections.map((section, i) => {
      const markers = new Map<number, Formula[]>()
      for (const item of section.formulas ?? []) {
        if (!markers.has(item.paragraph)) markers.set(item.paragraph, [])
        markers.get(item.paragraph)!.push(item)
      }
      return <section key={i} className="grid min-w-0 grid-cols-1 gap-4">
        <h2 className="reading-heading">{section.heading || "Section " + (i + 1)}</h2>
        {section.paragraphs.map((text, j) => <p className="reading-copy" key={j}>{paragraph(text, markers.get(j))}</p>)}
      </section>
    })}
  </div>
})
