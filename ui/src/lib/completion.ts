import type { KeyboardEvent } from "react"

type Values = readonly (string | null | undefined)[]
export type Suggestions = Values | (() => Values)

/** Prefer a prefix, then an interior word, then a substring. Preserve result order within each tier. */
export function suggestion(query: string, source: Suggestions, maxLength = 180) {
  const needle = query.trim().toLowerCase()
  const limit = Math.min(180, maxLength)
  if (!needle || needle.length > limit) return
  const terms = needle.split(/\s+/)
  let best: string | undefined, score = 0
  for (const raw of typeof source === "function" ? source() : source) {
    if (!raw || raw.length > limit || /[\r\n]/.test(raw)) continue
    const value = raw.trim(), lower = value.toLowerCase()
    if (lower === needle) return // Tab should leave an already complete field.
    const at = lower.indexOf(needle)
    const rank = at === 0 ? 4 : at > 0 ? /[\s/._-]/.test(lower[at - 1]) ? 3 : 2
      : terms.length > 1 && terms.every(term => lower.includes(term)) ? 1 : 0
    if (rank > score) { score = rank; best = value }
  }
  return best
}

/** Complete the last word from a real occurrence of the entire phrase. Never insert a line of source text. */
export function wordSuggestions(text: string, query: string): string[] {
  if (!query || !/[\p{L}\p{N}_]$/u.test(query)) return []
  const literal = query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
  const match = new RegExp(literal + "[\\p{L}\\p{M}\\p{N}_-]+", "iu").exec(text)
  return match ? [match[0]] : []
}

export function plainTab(event: KeyboardEvent) {
  return event.key === "Tab" && !event.defaultPrevented && !event.nativeEvent.isComposing &&
    !event.shiftKey && !event.altKey && !event.metaKey && !event.ctrlKey
}

/** Only accept an offered value. The normal input event keeps filters, counters and search state in sync. */
export function completeOnTab(event: KeyboardEvent<HTMLInputElement>, value?: string) {
  const field = event.currentTarget
  if (!plainTab(event) || !value || !field.value.trim() || field.value === value || field.readOnly) return
  event.preventDefault()
  event.stopPropagation()
  field.setRangeText(value, 0, field.value.length, "end")
  field.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertReplacementText", data: value }))
}
