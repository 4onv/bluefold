/** The desktop reader already ships PDF.js. Search only the app's cached files,
 * never document links, embedded actions, images or a remote text provider. */
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist"
import workerFile from "pdfjs-dist/build/pdf.worker.min.mjs?url"
import type { Saved } from "@/parts/research"
import type { ExcerptInput } from "@/parts/excerpt"

GlobalWorkerOptions.workerSrc = workerFile

const common = new Set("a an and are as at by can did do does for from how in is it of on or that the this to was what when where which why with".split(" "))
const maxPages = 600, maxFiles = 40, maxSeconds = 15
const maxHits = 30, maxChars = 720

// PDF.js inserts <br> at line endings, not a character in the text layer.
// Track those separators separately to preserve UTF-16 offsets for repeated quotes.
function matchPage(items: Array<{ str: string; hasEOL: boolean } | { type: string }>, words: string[], phrase: string) {
  let text = ""
  const breaks: number[] = []
  for (const item of items) {
    if (!("str" in item)) continue
    text += item.str
    if (item.hasEOL) {
      breaks.push(text.length)
      text += " "
    }
    if (text.length > 200_000) break
  }
  let best
  for (let start = 0; start < text.length; start += maxChars - 100) {
    let end = start + maxChars
    if (start && /[\uDC00-\uDFFF]/.test(text[start])) start++
    if (end < text.length && /[\uDC00-\uDFFF]/.test(text[end])) end--
    const raw = text.slice(start, end), quote = raw.trim().replace(/\s+/g, " ")
    const body = quote.toLowerCase()
    const count = words.filter(word => body.includes(word)).length
    const score = count + (body.includes(phrase) ? words.length + 1 : 0)
    if (score && (!best || score > best.score)) {
      const index = start + raw.length - raw.trimStart().length
      best = { score, quote, offset: index - breaks.filter(at => at < index).length }
    }
    if (end >= text.length) break
  }
  return best
}

export async function searchPdfs(query: string, papers: Saved[], signal?: AbortSignal) {
  const files = papers.filter(p => p.hasPdf).sort((a, b) => Number(a.hasText) - Number(b.hasText))
  const phrase = query.trim().toLowerCase().replace(/\s+/g, " ")
  const tokens = [...new Set(phrase.match(/[\p{L}\p{N}]+/gu) ?? [])]
  const words = tokens.filter(word => !common.has(word))
  const matches: { score: number; excerpt: ExcerptInput }[] = []
  const deadline = Date.now() + maxSeconds * 1000
  let pages = 0, searched = 0
  const finished = () => !!signal?.aborted || Date.now() >= deadline || pages >= maxPages
  for (const paper of files.slice(0, maxFiles)) {
    if (finished() || !tokens.length) break
    if (!/^\d{4}\.\d{4,5}(v\d+)?$/.test(paper.id)) continue
    const task = getDocument({
      url: "/papers/" + encodeURIComponent(paper.id) + ".pdf",
      useWasm: false, wasmUrl: "/pdfjs/wasm/", standardFontDataUrl: "/pdfjs/standard_fonts/",
    })
    let closing: Promise<void> | undefined
    const close = () => { closing ??= task.destroy().catch(() => {}) }
    const stop = setTimeout(close, deadline - Date.now())
    signal?.addEventListener("abort", close, { once: true })
    try {
      const pdf = await task.promise
      let complete = true
      for (let page = 1; page <= pdf.numPages; page++) {
        if (finished()) { complete = false; break }
        pages++
        const sheet = await pdf.getPage(page)
        const text = await sheet.getTextContent()
        sheet.cleanup()
        const best = matchPage(text.items, words.length ? words : tokens, phrase)
        if (best) matches.push({
          score: best.score,
          excerpt: {
            kind: "paper", sourceId: paper.id, title: paper.title, mode: "pdf", page,
            url: "https://arxiv.org/abs/" + paper.id, section: "", context: "", quote: best.quote, offset: best.offset,
          },
        })
      }
      if (complete) searched++
    } catch {
      // Encrypted, missing, cancelled or broken PDF. Keep successful matches.
    } finally {
      clearTimeout(stop)
      signal?.removeEventListener("abort", close)
      close()
      await closing
    }
  }
  // A local PDF match is never a server-verified passage. Require an explicit
  // save as reader evidence before it can be selected for question answering.
  const seen = new Set<string>()
  const first: ExcerptInput[] = [], more: ExcerptInput[] = []
  for (const { excerpt } of matches.sort((a, b) => b.score - a.score)) {
    const rows = seen.has(excerpt.sourceId) ? more : first
    rows.push(excerpt)
    seen.add(excerpt.sourceId)
  }
  const hits = [...first, ...more].slice(0, maxHits).map(excerpt => ({
    ref: null, excerpt, questionId: null, question: null, excerptId: null,
  }))
  return { hits, total: matches.length, searched, skipped: files.length - searched }
}
