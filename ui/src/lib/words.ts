/** Numbers and names as people read them. */

export function count(n: number, one: string, many = one + "s") {
  return `${n.toLocaleString("en")} ${n === 1 ? one : many}`
}

export function size(bytes: number) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`
}

/** 0.227, 3.83, 12.4: three digits that say something. */
export function loss(value: number | null | undefined) {
  return value === null || value === undefined ? "none" : Number(value.toPrecision(3)).toString()
}

export function ago(at: string, now = Date.now()) {
  const seconds = Math.max(0, (now - Date.parse(at)) / 1000)
  if (seconds < 60) return "just now"
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`
  if (seconds < 86400 * 14) return `${count(Math.floor(seconds / 86400), "day")} ago`
  return new Date(at).toLocaleDateString("en", { day: "numeric", month: "short", year: "numeric" })
}

/** How long until then: 40 min, 4 h 20 min, 3 days. */
export function until(at: string, now = Date.now()) {
  const minutes = Math.max(1, Math.round((Date.parse(at) - now) / 60_000))
  if (minutes < 60) return `${minutes} min`
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`
  return count(Math.round(minutes / 1440), "day")
}

/** The day and the hour here: Tue 29 Dec, 04:00. */
export function moment(at: string) {
  return new Date(at).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
}

/** What an agent counted, or that it did not. */
export function tokens(s: { questions: number; uncounted: number; inputTokens: number; outputTokens: number }) {
  if (s.questions === s.uncounted) return "tokens not counted by the agent"
  return `${s.inputTokens.toLocaleString("en")} tokens in, ${s.outputTokens.toLocaleString("en")} out${s.uncounted ? `, ${count(s.uncounted, "request")} not counted` : ""}`
}

/** What a request to an agent was for. */
export const uses = { improve: "Training plans", analysis: "Trace analyses", review: "Trace reviews", draft: "Prompt drafts", trial: "Prompt tests", research: "Research", test: "Connection tests", code: "Code edits", other: "Other" }

export const effortNames: Record<string, string> = { none: "None", minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" }

export function time(seconds: number) {
  if (seconds < 90) return `${Math.round(seconds)} s`
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`
  return `${(seconds / 3600).toFixed(1)} h`
}

export const settingNames: Record<string, string> = {
  epochs: "Times through the rows", maxSteps: "Steps", batch: "Rows per step", learningRate: "Learning rate", loraR: "LoRA rank", loraAlpha: "LoRA alpha", maxLength: "Longest row",
  evalEvery: "Steps between checks", seed: "Seed", maxNewTokens: "Longest answer", answersAtOnce: "Questions at once", timeLimitMinutes: "Time limit in minutes",
  keepAwake: "Keep the Mac awake", stallSeconds: "Seconds until it can count as stalled", stallFactor: "Usual steps until it counts as stalled", startSeconds: "Seconds to load the model",
}

export function number(value: number) {
  return value !== 0 && Math.abs(value) < 0.001 ? value.toExponential().replace("e", "e") : value.toLocaleString("en", { maximumFractionDigits: 6 })
}

/** HuggingFaceTB/SmolLM2-135M-Instruct is SmolLM2-135M-Instruct where space is short. */
export const shortModel = (name: string | null) => name ? name.split("/").at(-1)! : "none"
export const shortTool: Record<string, string> = { "mlx-lm": "MLX-LM", trl: "TRL", axolotl: "Axolotl", llamafactory: "LlamaFactory", "ms-swift": "ms-swift", unsloth: "Unsloth", grad: "Grad" }

/** What a run was made with: MLX-LM and SFT, or only the log it came from. */
export function madeWith(r: { tool: string | null; method: string | null; metricsFrom: string | null }) {
  return r.tool ? [shortTool[r.tool] ?? r.tool, r.method?.toUpperCase()].filter(Boolean).join(", ") : `from ${r.metricsFrom ?? "another tool"}`
}
