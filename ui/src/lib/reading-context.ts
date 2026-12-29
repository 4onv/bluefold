/** Search the current reader's text locally. Callers supply source text only. */
export type ReadingPassage = { text: string; page: number | null; section: string }

const limit = 1200
const common = new Set(`
  a about abstract an and are article as at author authors be blog briefly by can could did do does else explain for from
  describe discuss gist give how i in is it its key main me more of on or overview page paper please points post say so
  summarize summary takeaways tell that the
  their these they this to us was were what when where which who why with would you
  什么 为什么 怎么 如何 这个 这篇 这篇文章 论文 文章 博客 作者 主要 核心 一下 总结 概括 介绍 解释 内容 中文 英文
  还有 为何 怎么说 文中 告诉 能不能 观点 摘要 请用 说说
`.trim().split(/\s+/))
// Small vocabulary for common questions about English-language papers.
const aliases = [
  "消融 ablation", "实验 experiment experimental", "结果 result", "方法 method approach methodology",
  "限制 局限 局限性 limitation", "数据 数据集 dataset", "基线 baseline", "指标 metric", "结论 conclusion",
  "延迟 latency", "吞吐量 throughput", "训练 training", "推理 inference", "准确率 accuracy",
  "表格 table", "模型 model", "算法 algorithm", "性能 performance", "架构 architecture",
].map(group => group.split(" "))
const words = new Intl.Segmenter("zh", { granularity: "word" })

function clean(text: string) {
  return text.replace(/[\p{Cc}\p{Cs}\s]+/gu, " ").trim()
}

function clipped(text: string, length: number) {
  return text.slice(0, length).replace(/[\uD800-\uDBFF]$/, "").trim()
}

const numberedPage = /(?:\bpage\s*|\bp\.\s*)(\d{1,5})\b|第\s*(\d{1,5})\s*页/i

// Resolve relative references only for local retrieval. Keep the user's
// original wording in the message and the conversation history.
export function pageQuestion(question: string, current?: number) {
  if (!current || numberedPage.test(question)) return question
  return question.replace(/\b(?:this|current) page\b|这(?:一)?页|当前页|本页/i, " page " + current + " ")
}

export function query(question: string, previous = "") {
  const page = question.match(numberedPage)
  const terms = new Set<string>()
  const topic = page ? question.replace(page[0], " ") : question
  for (const { segment } of words.segment(topic.toLowerCase())) {
    if (segment.length < 2 || segment.length > 80 || common.has(segment) || !/^[\p{L}\p{N}]+$/u.test(segment)) continue
    terms.add(segment)
    if (terms.size === 16) break
  }
  if (!terms.size && !page && previous && /^(?:why\b|how so\b|what else\b|and\b|tell me more\b|为什么|为何|怎么说|还有呢)/i.test(question.trim())) {
    return query(previous)
  }
  return { terms: [...terms], page: page ? Number(page[1] ?? page[2]) : null }
}

// A feed description is usually a teaser. For a full post, draw from across
// the article while retaining the section of each excerpt in the preview.
const overviewWords = new Set("brief concise short whole full entire summarise tl dr 博文 全文 要点 大意 简要 简单 总结一下 写的 讲述".split(" "))

function postOverview(parts: ReadingPassage[], summary: string): ReadingPassage[] {
  const chunks: ReadingPassage[] = []
  const seen = new Set<string>()
  for (const part of parts) {
    const section = clipped(clean(part.section), 200)
    const body = clean(part.text)
    // Pack consecutive short paragraphs from the same section. A post may
    // also arrive as one unbroken block, so retain its middle and ending.
    for (let offset = 0; offset < body.length;) {
      const end = offset + limit
      const next = /[\uDC00-\uDFFF]/.test(body[end]) ? end - 1 : end
      const text = body.slice(offset, next).trim()
      offset = next
      const key = text.toLowerCase()
      if (!text || summary.includes(key) || seen.has(key)) continue
      seen.add(key)
      const last = chunks.at(-1)
      if (last && last.section === section && last.text.length + 1 + text.length <= limit) last.text += "\n" + text
      else chunks.push({ page: null, section, text })
    }
  }
  if (chunks.length <= 3) return chunks
  return [chunks[0], chunks[Math.floor(chunks.length / 2)], chunks[chunks.length - 1]]
}

export function needsPassages(question: string, summary: string, previousQuestion?: string, fullPost = false) {
  if (!question.trim()) return false
  if (fullPost) return true
  const { terms, page } = query(question, previousQuestion)
  return !clean(summary) || !!terms.length || page !== null
}

export function rankPassages(parts: ReadingPassage[], question: string, summary: string, previousQuestion?: string, fullPost = false): ReadingPassage[] {
  if (!question.trim()) return []
  const { terms, page } = query(question, previousQuestion)
  const overview = clean(summary).toLowerCase()
  if (fullPost && page === null && terms.every(word => overviewWords.has(word))) return postOverview(parts, overview)
  if (overview && !terms.length && page === null) return []
  const patterns = terms.map(term => {
    // The term filter admits only letters and numbers, never regex syntax.
    const group = aliases.find(group => group.includes(term) || group.includes(term.replace(/s$/, ""))) ?? [term]
    const regex = new RegExp(group.map(word => /[a-z]/.test(word) ? `\\b${word}s?\\b` : word).join("|"), "iu")
    const weight = group.includes("result") || group.includes("experiment") ? 1 : 3
    return { regex, weight }
  })
  const best: { hit: ReadingPassage; key: string; score: number }[] = []
  let opening: ReadingPassage | undefined
  for (const part of parts) {
    if (page !== null && page !== part.page) continue
    const body = clean(part.text)
    if (!body) continue
    const section = clipped(clean(part.section), 200)
    opening ??= { page: part.page, section, text: clipped(body, limit) }
    if (!patterns.length) break
    const heading = patterns.reduce((sum, p) => sum + (p.regex.test(section) ? p.weight : 0), 0)
    let score = -1, excerpt = ""
    // Keep one window per page/paragraph. Overlap so matches near a boundary survive.
    for (let start = 0; start < body.length; start += limit - 250) {
      if (/[\uDC00-\uDFFF]/.test(body[start])) start++
      const text = clipped(body.slice(start, start + limit), limit)
      let points = heading
      for (const pattern of patterns) if (pattern.regex.test(text)) points += pattern.weight
      if (points > score) { score = points; excerpt = text }
      if (start + limit >= body.length) break
    }
    if (!score || (best.length === 3 && best[2].score >= score)) continue
    const key = excerpt.toLowerCase()
    if (overview.includes(key) || best.some(row => row.key === key)) continue
    best.push({ hit: { page: part.page, section, text: excerpt }, key, score })
    best.sort((a, b) => b.score - a.score)
    if (best.length > 3) best.pop()
  }
  if (!best.length) return (!overview || page !== null) && opening ? [opening] : []
  return best.filter(row => row.score >= best[0].score / 2).map(row => row.hit)
}
