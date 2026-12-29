import { memo, useMemo, useRef, useState, type ReactNode } from "react"
import { Download, RotateCw } from "lucide-react"
import DOMPurify from "dompurify"
import temml from "temml"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { CitationPreview, type Reference } from "@/parts/citation-preview"
import { Picture } from "@/parts/picture-viewer"

type Formula = { start: number; paragraph: number; text: string }
type Citation = { start: number; end: number; paragraph: number; section: number; reference: number; last: number; arxiv?: string | null }
type Marker = Formula | { start: number; end: number; index: number }
type Figure = { paragraph: number; path: string; alt: string; width?: number; height?: number; caption?: boolean }
export type Section = { heading: string; paragraphs: string[]; formulas?: Formula[]; citations?: Citation[]; figures?: Figure[] }

function PaperFigure({ figure, src, caption, download }: { figure: Figure; src: string; caption?: string; download: boolean }) {
  const [status, setStatus] = useState<"loading" | "ready" | "failed">("loading")
  const [retry, setRetry] = useState(false)
  const [picture, setPicture] = useState<HTMLImageElement>()
  const remote = download || retry
  const label = figure.alt || caption?.slice(0, 160) || "figure"

  // Keep controls out of the paper's text nodes so highlights, search and excerpts
  // retain the same offsets even when a figure is unavailable offline.
  if (status === "failed") return <figure className="flex flex-wrap items-center justify-center gap-2 rounded-md bg-muted p-2 text-sm">
    {remote && <span role="status" aria-label="Figure unavailable. Check the PDF." className="text-muted-foreground after:content-[attr(aria-label)]" />}
    <Button type="button" size="sm" variant="outline" aria-label={remote ? "Retry" : "Load figure from arXiv"}
      className="after:content-[attr(aria-label)]" onClick={() => { setRetry(true); setStatus("loading") }}>
      {remote ? <RotateCw /> : <Download />}
    </Button>
  </figure>

  return <figure className="min-w-0">
    <button type="button" aria-label={(status === "ready" ? "Enlarge " : "Loading ") + label} aria-haspopup="dialog" disabled={status !== "ready"}
      style={{ maxWidth: figure.width && figure.width < 100 ? figure.width : undefined }}
      className="focus-ring relative mx-auto block w-full cursor-zoom-in rounded-sm disabled:cursor-wait disabled:bg-muted disabled:[&>img]:opacity-0"
      onClick={event => {
        if (!document.getSelection()?.isCollapsed) return
        event.currentTarget.focus({ preventScroll: true })
        setPicture(event.currentTarget.querySelector("img")!)
      }}>
      {status === "loading" && <Spinner className="absolute inset-0 m-auto" aria-hidden="true" />}
      <img loading="lazy" decoding="async" src={src + (retry ? "?download=1&retry=1" : download ? "?download=1" : "")} alt={label}
        width={figure.width} height={figure.height} style={{ aspectRatio: figure.width && figure.height ? undefined : "auto 16 / 9" }}
        className="h-auto max-h-[75dvh] w-full rounded-sm bg-white object-contain"
        onLoad={event => setStatus(event.currentTarget.naturalWidth && event.currentTarget.naturalHeight ? "ready" : "failed")}
        onError={() => setStatus("failed")} />
    </button>
    {picture && <Picture image={picture} vector={/\.svg$/i.test(figure.path)} close={() => setPicture(undefined)} />}
  </figure>
}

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

export default memo(function PaperText({ id, sections, downloadFigures }: { id: string; sections: Section[]; downloadFigures: boolean }) {
  const root = useRef<HTMLDivElement>(null)
  const { references, paragraphs } = useMemo(() => markReferences(sections), [sections])
  return <div ref={root} data-reading-text="" className="grid min-w-0 grid-cols-1 gap-8">
    {sections.map((section, i) => {
      const markers = paragraphs[i]
      const figures = section.figures ?? []
      const blocks: ReactNode[] = []
      // Keep captions as the original keyed paragraphs. A previous copy can gain
      // figures without replacing the text the reader has anchored or selected.
      for (let j = 0, f = 0; j <= section.paragraphs.length; j++) {
        const text = section.paragraphs[j]
        let caption = false
        while (figures[f]?.paragraph === j) {
          const figure = figures[f]
          const src = `/paper-figures/${encodeURIComponent(id)}/${i}/${f}`
          caption ||= !!figure.caption
          blocks.push(<PaperFigure key={src} src={src} figure={figure} caption={figure.caption ? text : undefined} download={downloadFigures} />)
          f++
        }
        if (j < section.paragraphs.length) blocks.push(<p className="reading-copy" data-caption={caption || undefined} key={j}>{paragraph(text, markers.get(j))}</p>)
      }
      return <section key={i} className="grid min-w-0 grid-cols-1 gap-4">
        <h2 className="reading-heading">{section.heading || "Section " + (i + 1)}</h2>
        {blocks}
      </section>
    })}
    {!!references.length && <CitationPreview root={root} references={references} />}
  </div>
})
