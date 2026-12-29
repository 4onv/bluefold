// Summaries only. Never keep the input object, paths, error messages or per-request content.
export const servingByteLimit = 16 * 1024 * 1024
const runLimit = 128
const invalid = "Choose an AIPerf, vLLM or SGLang generation benchmark summary with a positive duration and completed requests."
const format = "Choose one JSON object or a JSONL file with one complete benchmark per line."
const timeMetrics = [["ttft", "TTFT"], ["tpot", "TPOT"], ["itl", "ITL"], ["e2el", "End to end"]]
const stats = [["mean", "Mean"], ["median", "Median"], ["p90", "P90"], ["p95", "P95"], ["p99", "P99"]]

export const servingMetrics = [
  ["request_throughput", "Requests/s"], ["output_throughput", "Output tokens/s"],
  ["input_throughput", "Input tokens/s"], ["total_token_throughput", "Total tokens/s"],
  ...timeMetrics.flatMap(([key, label]) => stats.map(([stat, name]) => [stat + "_" + key + "_ms", name + " " + label + " (ms)"])),
  ["duration", "Duration (s)"], ["completed", "Completed requests"], ["failed", "Failed requests"],
  ["total_input_tokens", "Input tokens"], ["total_output_tokens", "Output tokens"],
]

type Input = Record<string, unknown>
export type ServingRun = {
  format: string
  metrics: Record<string, number | null>
  rate: number | "Unlimited" | "Trace" | null
  concurrency: number | "Unlimited" | null
  model: string | null
  dataset: string | null
  issues: string[]
}

function number(value: unknown, integer = false) {
  if (value == null) return null
  if (typeof value !== "number" || !(value >= 0 && value <= Number.MAX_SAFE_INTEGER) || (integer && !Number.isInteger(value)))
    throw new Error("Check the numeric fields. Counts must be whole and measurements must be finite and nonnegative.")
  return value
}

// Equality checks only. Where local Web Crypto is unavailable, leave identity unknown.
async function identity(value: unknown) {
  if (typeof value !== "string" || !value.trim() || value.length > 2048 || !globalThis.crypto?.subtle) return null
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value))
  return Array.from(new Uint8Array(bytes)).join(".")
}

// Single-phase profile_export_aiperf.json. Scalar aggregates use avg, distributions
// use sum/count. Never reconstruct token totals from a rounded mean.
async function aiperf(row: Input): Promise<ServingRun> {
  function field(key: string, part: string, units: string[], integer = false) {
    const block = row[key]
    if (block == null) return null
    if (typeof block !== "object" || Array.isArray(block) || !units.includes(String((block as Input).unit)))
      throw new Error("Check the AIPerf unit for " + key + ".")
    return number((block as Input)[part], integer)
  }
  const requests = field("request_throughput", "avg", ["requests/sec", "requests/s", "req/s"])
  const completed = field("request_count", "avg", ["requests"], true)
  if (!requests || !completed) throw new Error("Choose a single AIPerf profile with successful requests.")
  const failed = field("error_request_count", "avg", ["requests", "errors"], true)
  const duration = field("benchmark_duration", "avg", ["ms", "s", "sec", "seconds"])
  const issues: string[] = []
  if (row.was_cancelled) issues.push("cancelled benchmark")
  if (failed || Array.isArray(row.error_summary) && row.error_summary.length) issues.push("failed requests")
  const throughputUnits = ["tokens/sec", "tokens/s", "tok/s"]
  const metrics: ServingRun["metrics"] = {
    request_throughput: requests, completed, failed,
    duration: duration == null ? null : duration / ((row.benchmark_duration as Input).unit === "ms" ? 1000 : 1),
    total_input_tokens: field("total_isl", "avg", ["tokens"], true) ?? field("input_sequence_length", "sum", ["tokens"], true),
    total_output_tokens: field("total_output_tokens", "avg", ["tokens"], true) ?? field("total_osl", "avg", ["tokens"], true) ?? field("output_sequence_length", "sum", ["tokens"], true),
    output_throughput: field("output_token_throughput", "avg", throughputUnits),
    total_token_throughput: field("total_token_throughput", "avg", throughputUnits),
  }
  for (const [name, key] of [["request_latency", "e2el"], ["time_to_first_token", "ttft"], ["inter_token_latency", "itl"], ["time_per_output_token", "tpot"]]) {
    for (const [stat] of stats) {
      const value = field(name, stat === "mean" ? "avg" : stat === "median" ? "p50" : stat, ["ms", "s", "us", "µs", "ns"])
      const unit = (row[name] as Input | undefined)?.unit
      metrics[stat + "_" + key + "_ms"] = value == null ? null :
        value * (unit === "s" ? 1000 : unit === "ms" ? 1 : unit === "ns" ? 1e-6 : 0.001)
    }
  }
  const config = (row.input_config as Input | undefined)?.loadgen as Input | undefined
  const concurrency = number(config?.concurrency, true), rate = number(config?.request_rate)
  if (!metrics.total_output_tokens || metrics.total_input_tokens == null) issues.push("missing token totals")
  if (concurrency == null && rate == null) issues.push("unknown load")
  const endpoint = (row.input_config as Input | undefined)?.endpoint as Input | undefined
  const model = endpoint?.model_names ?? endpoint?.model_name
  return { format: "AIPerf", metrics, rate, concurrency, issues, model: typeof model === "string" || Array.isArray(model) ? await identity(JSON.stringify(model)) : null, dataset: null }
}

async function summary(input: unknown): Promise<ServingRun> {
  if (!input || typeof input !== "object" || Array.isArray(input)) throw new Error(format)
  const row = input as Input
  if (typeof row.request_throughput === "object" && row.request_throughput != null) return aiperf(row)
  const duration = number(row.duration), completed = number(row.completed, true)
  const requests = number(row.request_throughput), output = number(row.output_throughput)
  const inputs = number(row.total_input_tokens, true), outputs = number(row.total_output_tokens, true)
  if (!duration || !completed || !requests || output == null || inputs == null || outputs == null) throw new Error(invalid)
  let failed = number(row.failed, true)
  const issues: string[] = []
  if (row.errors != null) {
    if (!Array.isArray(row.errors) || row.errors.some(error => typeof error !== "string"))
      throw new Error("Expected an error string per request in the detailed export.")
    const errors = row.errors.filter(Boolean).length
    if (row.errors.length !== completed + errors || (failed != null && failed !== errors))
      throw new Error("The error list disagrees with the request counts.")
    failed = errors
  }
  if (failed) issues.push("failed requests")
  const target = number(row.num_prompts, true)
  if (target != null && (failed == null ? target !== completed : target !== completed + failed)) issues.push("request target differs from results")
  if (!outputs || !output) issues.push("no generated tokens or output rate")
  if (row.ramp_up_strategy != null) issues.push("varying request rate")
  const metrics: ServingRun["metrics"] = {
    duration, completed, failed, total_input_tokens: inputs, total_output_tokens: outputs,
    request_throughput: requests, output_throughput: output, input_throughput: number(row.input_throughput),
    total_token_throughput: number(row.total_token_throughput ?? row.total_throughput),
  }
  // Never use raw ttfts or itls here. They contain seconds, not aggregate milliseconds.
  for (const [key] of timeMetrics) {
    for (const [stat] of stats) {
      const name = stat + "_" + key + "_ms"
      const alias = name.replace("_e2el_", "_e2e_latency_")
      const p50 = stat === "median" ? row[name.replace("median", "p50")] ?? row[alias.replace("median", "p50")] : null
      metrics[name] = number(row[name] ?? row[alias] ?? p50) || null
    }
  }
  const rate = row.request_rate === "inf" || row.request_rate === "Infinity" ? "Unlimited"
    : row.request_rate === "trace" ? "Trace" : number(row.request_rate)
  const concurrency = row.max_concurrency === null ? "Unlimited" : number(row.max_concurrency, true)
  if (rate === 0 || concurrency === 0) throw new Error("Check the offered request rate and concurrency limit.")
  const dialect = "total_output_tokens_retokenized" in row || "mean_e2e_latency_ms" in row || "total_throughput" in row
    ? "SGLang" : "total_token_throughput" in row || "model_id" in row ? "vLLM" : "Serving"
  return {
    format: dialect, metrics, rate, concurrency, issues,
    model: await identity(row.model_id ?? row.model), dataset: await identity(row.dataset_name),
  }
}

function decode(text: string): unknown {
  try { return JSON.parse(text) } catch {
    // Python's JSON writer can emit an unquoted Infinity for SGLang's default rate.
    // A quoted value inside a JSON string would have escaped quotes around the key.
    if (text.includes("Infinity")) {
      const normalized = text.replace(/([,{]\s*"request_rate"\s*:\s*)Infinity(?=\s*[,}])/g, '$1"inf"')
      try { return JSON.parse(normalized) } catch { /* Do not expose JSON parser excerpts. */ }
    }
    throw new Error(format)
  }
}

export async function parseServingResults(text: string): Promise<ServingRun[]> {
  if (typeof text !== "string" || !text.trim()) throw new Error(format)
  if (text.length > servingByteLimit || new TextEncoder().encode(text).length > servingByteLimit)
    throw new Error("Choose a file of at most 16 MiB.")
  text = text.trim()
  let single: unknown
  try { single = decode(text) } catch {
    const runs: ServingRun[] = []
    for (const match of text.matchAll(/[^\r\n]+/g)) {
      if (!match[0].trim()) continue
      if (runs.length >= runLimit) throw new Error("Choose a file with at most 128 runs.")
      runs.push(await summary(decode(match[0])))
    }
    return runs
  }
  return [await summary(single)]
}

export function servingIssues(a: ServingRun, b: ServingRun) {
  const issues = [...a.issues, ...b.issues]
  if (a.format !== b.format && [a.format, b.format].includes("AIPerf")) issues.push("different benchmark timing definitions")
  if (a.format === "AIPerf" && b.format === "AIPerf" && (a.concurrency !== b.concurrency || a.rate !== b.rate)) issues.push("different load")
  for (const [key, label] of [["model", "model"], ["dataset", "dataset"], ["rate", "request rate"], ["concurrency", "concurrency limit"]] as const) {
    if (a[key] != null && b[key] != null && a[key] !== b[key]) issues.push("different " + label)
  }
  for (const [key, label] of [["completed", "request counts"], ["total_input_tokens", "input token counts"], ["total_output_tokens", "output token counts"]]) {
    if (a.metrics[key] !== b.metrics[key]) issues.push("different " + label)
  }
  return [...new Set(issues)]
}

export function servingChange(before: number | null, after: number | null) {
  if (!before || after == null) return null
  const change = (after - before) / before
  return Number.isFinite(change) ? change : null
}
