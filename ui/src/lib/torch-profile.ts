export const torchTraceByteLimit = 16 * 1024 * 1024
export type Activity = "CPU ops" | "GPU kernels" | "GPU memory" | "Other"
export type Operation = {
  name: string; activity: Activity; communication: boolean
  calls: number; total: number; longest: number
}
type Lane = Activity | "Communication"
export type TorchTrace = {
  events: number; skipped: number; window: number; operations: Operation[]
  coverage: { label: Lane; duration: number }[]
}

function activityFor(cat: string): Activity {
  switch (cat.toLowerCase()) {
    case "cpu_op": case "cpu": case "operator": return "CPU ops"
    case "kernel": case "gpu_kernel": return "GPU kernels"
    case "gpu_memcpy": case "gpu_memset": return "GPU memory"
    default: return "Other"
  }
}

// Name-based hints only. Keep CPU collective wrappers separate from GPU kernels.
const collective = /(?:^|[^a-z0-9])(?:nccl|rccl|c10d::|_c10d_functional::|all_?reduce|all_?gather|reduce_?scatter|all_?to_?all)/i
type Interval = { start: number; duration: number }

// Combine overlapping events on all tracks of a given kind, regardless of rank or stream.
function covered(intervals: Interval[], origin: number) {
  let end = 0, elapsed = 0
  for (const event of intervals.sort((a, b) => a.start - b.start)) {
    const start = event.start - origin
    const next = start + event.duration
    if (next > end) elapsed += next - Math.max(start, end)
    end = Math.max(end, next)
  }
  return elapsed
}

export function parseTorchTrace(text: string): TorchTrace {
  if (text.length > torchTraceByteLimit || new TextEncoder().encode(text).length > torchTraceByteLimit)
    throw new Error("Choose a trace of at most 16 MiB.")
  // Bound nesting and allocation before JSON.parse processes metadata or tensor shapes.
  let quoted = false, depth = 0, containers = 0
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (quoted && c === "\\") i++
    else if (c === '"') quoted = !quoted
    else if (!quoted && (c === "[" || c === "{")) {
      if (++depth > 128 || ++containers > 500_000) throw new Error("Export a smaller trace with less metadata.")
    } else if (!quoted && (c === "]" || c === "}")) depth--
  }
  let data
  try { data = JSON.parse(text.replace(/^\uFEFF/, "")) }
  catch { throw new Error("Choose a complete Chrome trace JSON file.") }
  const rows = Array.isArray(data) ? data : data?.traceEvents
  if (!Array.isArray(rows)) throw new Error("Expected a traceEvents array or an array of Chrome trace events.")
  if (rows.length > 100_000) throw new Error("Export a smaller trace with at most 100,000 events.")

  const operations = new Map<string, Operation>()
  const lanes = new Map<Lane, Interval[]>()
  function add(label: Lane, event: Interval) {
    if (!lanes.has(label)) lanes.set(label, [])
    lanes.get(label)!.push(event)
  }
  let origin = Infinity, events = 0
  for (const row of rows) {
    if (row?.ph !== "X") continue
    const { name, cat = "", ts, dur } = row
    if (typeof name !== "string" || !name.trim() || name.length > 16_384 || typeof cat !== "string" || cat.length > 256 ||
      !Number.isFinite(ts) || Math.abs(ts) > Number.MAX_SAFE_INTEGER || !Number.isFinite(dur) || dur < 0 || dur > Number.MAX_SAFE_INTEGER) {
      throw new Error("Check complete events for a name, a numeric timestamp and a nonnegative duration in microseconds.")
    }
    const activity = activityFor(cat)
    const communication = collective.test(name) || /^(communication|nccl|rccl)$/i.test(cat)
    const key = activity + (communication ? "+" : "-") + name
    const op = operations.get(key) ?? { name, activity, communication, calls: 0, total: 0, longest: 0 }
    op.calls++
    op.total += dur
    op.longest = Math.max(op.longest, dur)
    operations.set(key, op)
    origin = Math.min(origin, ts)
    events++
    const event = { start: ts, duration: dur }
    add(activity, event)
    if (communication) add("Communication", event)
  }
  if (!events) throw new Error("No complete events found. Export a Chrome trace with phase X and event durations.")
  let window = 0
  const coverage = Array.from(lanes, ([label, intervals]) => {
    for (const event of intervals) window = Math.max(window, event.start - origin + event.duration)
    return { label, duration: covered(intervals, origin) }
  })
  return { events, skipped: rows.length - events, window, coverage, operations: [...operations.values()] }
}

// vLLM commonly writes one gzip-compressed Chrome trace per worker. Limit the expanded
// stream as it arrives so the decompressor cannot allocate a full oversized trace.
export async function readTorchTrace(file: File): Promise<TorchTrace> {
  const limit = "Choose a trace of at most 16 MiB before and after decompression."
  if (file.size > torchTraceByteLimit) throw new Error(limit)
  const compressed = file.name.toLowerCase().endsWith(".json.gz")
  if (compressed && typeof DecompressionStream === "undefined") throw new Error("Decompress the trace and choose the JSON file.")
  const stream = compressed ? file.stream().pipeThrough(new DecompressionStream("gzip")) : file.stream()
  const reader = stream.getReader()
  const decoder = new TextDecoder("utf-8", { fatal: true })
  let text = "", size = 0
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      size += value.byteLength
      if (size > torchTraceByteLimit) break
      text += decoder.decode(value, { stream: true })
    }
    text += decoder.decode()
  } catch {
    throw new Error("Choose a readable UTF-8 Chrome trace in JSON or gzip format.")
  } finally {
    await reader.cancel().catch(() => {})
  }
  if (size > torchTraceByteLimit) throw new Error(limit)
  return parseTorchTrace(text)
}
