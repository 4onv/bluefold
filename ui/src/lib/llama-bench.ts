export const llamaByteLimit = 8 * 1024 * 1024
const limit = 2048
const format = "Choose a llama-bench JSON array or JSONL file with one run per line."
type Phase = "Prompt" | "Generation" | "Combined"
export type LlamaRun = {
  id: number; phase: Phase; model: number | null
  prompt: number; generation: number; depth: number | null
  speed: number; spread: number | null
  threads: number | null; batch: number | null; microbatch: number | null; gpuLayers: number | null
}

function positive(value: unknown): value is number {
  return typeof value === "number" && value > 0 && value <= Number.MAX_SAFE_INTEGER
}

function decode(text: string): unknown {
  try { return JSON.parse(text) } catch { throw new Error(format) }
}

export function parseLlamaBench(text: string): LlamaRun[] {
  if (typeof text !== "string") throw new Error(format)
  if (text.length > llamaByteLimit || new TextEncoder().encode(text).length > llamaByteLimit)
    throw new Error("Choose a llama-bench export of at most 8 MiB.")
  const runs: LlamaRun[] = []
  // Anonymous groups allow a local sweep comparison without retaining a path or device string.
  const models = new Map<string, number>()
  function add(value: unknown) {
    if (runs.length >= limit) throw new Error("Choose a sweep with up to 2,048 runs.")
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(format)
    const row = value as Record<string, unknown>
    const id = runs.length + 1
    function integer(key: string, min = 0) {
      const n = row[key]
      if (n == null) return null
      if (typeof n !== "number" || !Number.isSafeInteger(n) || n < min)
        throw new Error("Check " + key + " in run " + id + ".")
      return n
    }
    const prompt = integer("n_prompt"), generation = integer("n_gen")
    if (prompt == null || generation == null || (!prompt && !generation))
      throw new Error("Run " + id + " needs n_prompt and n_gen with at least one token.")
    if (row.embeddings === true || row.embeddings === 1)
      throw new Error("Choose a generation or prompt processing sweep without embeddings.")
    const speed = row.avg_ts, spread = row.stddev_ts ?? null
    if (!positive(speed)) throw new Error("Run " + id + " needs a positive avg_ts in tokens per second.")
    if (spread !== null && spread !== 0 && !positive(spread)) throw new Error("Check stddev_ts in run " + id + ".")
    let model: number | null = null
    const file = row.model_filename
    if (typeof file === "string" && file.trim()) {
      if (!models.has(file)) models.set(file, models.size + 1)
      model = models.get(file)!
    }
    runs.push({
      id, model, phase: prompt && generation ? "Combined" : prompt ? "Prompt" : "Generation",
      prompt, generation, depth: integer("n_depth"), speed, spread, batch: integer("n_batch", 1),
      microbatch: integer("n_ubatch", 1), threads: integer("n_threads", 1), gpuLayers: integer("n_gpu_layers", -1),
    })
  }
  const input = text.trim()
  if (!input) throw new Error(format)
  let data: unknown
  try { data = decode(input) } catch {
    for (const line of input.matchAll(/[^\r\n]+/g)) if (line[0].trim()) add(decode(line[0]))
    return runs
  }
  if (Array.isArray(data)) {
    if (!data.length) throw new Error(format)
    for (const row of data) add(row)
  } else add(data)
  return runs
}

export function llamaChange(base: LlamaRun, run: LlamaRun) {
  if (base.model == null || base.model !== run.model || base.depth == null || base.depth !== run.depth ||
      base.prompt !== run.prompt || base.generation !== run.generation) return null
  const change = (run.speed - base.speed) / base.speed
  return Number.isFinite(change) ? change : null
}

export function llamaPlan(run: LlamaRun) {
  return [
    "Inspect the attached llama.cpp inference code or benchmark driver for a controlled performance experiment.",
    run.phase + " · prompt tokens = " + run.prompt + ", generated tokens = " + run.generation,
    "Mean = " + run.speed + " tok/s" + (run.spread != null ? ", standard deviation = " + run.spread + " tok/s" : ""),
    run.depth != null && "Context depth = " + run.depth,
    run.threads != null && "Threads = " + run.threads,
    run.batch != null && "Batch = " + run.batch,
    run.microbatch != null && "Microbatch = " + run.microbatch,
    run.gpuLayers != null && "GPU layer setting = " + run.gpuLayers,
    run.phase === "Prompt" ? "Test one batch or microbatch change for prompt processing."
      : run.phase === "Generation" ? "Test one thread count or offload change for token generation."
      : "Measure prompt processing and generation separately before choosing which code path to change.",
    "Hold the model, quantization, hardware and workload fixed. Check output correctness separately and compare repeated timings and spread.",
  ].filter(Boolean).join("\n")
}
