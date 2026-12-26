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
