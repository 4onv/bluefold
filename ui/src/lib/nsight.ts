// Nsight Compute raw CSV contains one units row, then a row per profiled launch.
// Nsight Systems cuda_gpu_kern_sum uses units in the header and aggregates launches.
export const profileByteLimit = 16 * 1024 * 1024

type Kernel = {
  name: string
  durationNs: number | null
  occupancy: number | null
  sm: number | null
  dram: number | null
  instances: number | null
}

export type KernelProfile = { source: "compute" | "systems", kernels: Kernel[] }

function invalid(): never {
  throw new Error("Choose a complete Nsight Compute raw CSV or Nsight Systems cuda_gpu_kern_sum CSV.")
}

// Consume one record at a time so a wide raw export never becomes a matrix in memory.
function* records(text: string) {
  if (text.length > profileByteLimit || text.includes("\0")) invalid()
  let i = text.startsWith("\uFEFF") ? 1 : 0
  while (i < text.length) {
    const row: string[] = []
    for (;;) {
      if (row.length === 16384) invalid()
      const quoted = text[i] === '"'
      const start = quoted ? ++i : i
      while (i < text.length) {
        if (text[i] === '"') {
          if (!quoted || text[i + 1] !== '"') break
          i += 2
        } else if (!quoted && /[\r\n,]/.test(text[i])) break
        else i++
      }
      let cell = text.slice(start, i)
      if (quoted) {
        if (text[i++] !== '"') invalid()
        cell = cell.replaceAll('""', '"')
      }
      row.push(cell.trim())
      if (text[i] !== ",") break
      i++
    }
    if (i < text.length && !/[\r\n]/.test(text[i])) invalid()
    if (text[i] === "\r") i++
    if (text[i] === "\n") i++
    if (row.length > 1 || row[0]) yield row
  }
}

function measurement(raw: string | undefined) {
  if (!raw || /^(?:n\/a|na|-|--|not available)$/i.test(raw)) return null
  if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(raw)) invalid()
  const value = Number(raw.replaceAll(",", ""))
  if (!Number.isFinite(value)) invalid()
  return value
}

function nanoseconds(unit: string) {
  switch (unit) {
    case "ns": case "nsecond": return 1
    case "us": case "µs": case "μs": case "usecond": return 1e3
    case "ms": case "msecond": return 1e6
    case "s": case "second": return 1e9
    default: throw new Error("Export the report with base units so kernel durations can be read.")
  }
}

export function parseNsight(text: string): KernelProfile {
  const csv = records(text)
  const header = csv.next().value
  if (!header || new Set(header).size !== header.length) invalid()
  const col = (name: string) => header.indexOf(name)
  const compute = col("Kernel Name") >= 0
  const name = col(compute ? "Kernel Name" : "Name")
  const instances = col("Instances")
  const duration = compute ? col("gpu__time_duration.sum") : col("Total Time (ns)")
  const occupancy = col("sm__warps_active.avg.pct_of_peak_sustained_active")
  const sm = col("sm__throughput.avg.pct_of_peak_sustained_elapsed")
  const dram = col("dram__throughput.avg.pct_of_peak_sustained_elapsed")

  let scale = 1
  if (compute) {
    const units = csv.next().value
    if (!units || units.length !== header.length || units[name]) invalid()
    if (duration >= 0) scale = nanoseconds(units[duration])
    for (const index of [occupancy, sm, dram]) {
      if (index >= 0 && units[index] !== "%") invalid()
    }
  } else if (name < 0 || duration < 0 || instances < 0 || col("Time (%)") < 0 || col("Category") >= 0) invalid()

  const kernels: Kernel[] = []
  for (const row of csv) {
    if (kernels.length >= 100000) throw new Error("Export a smaller capture with up to 100,000 rows.")
    if (row.length !== header.length || !row[name] || row[name].length > 16384) invalid()
    const time = measurement(row[duration])
    const item: Kernel = {
      name: row[name], durationNs: time === null ? null : time * scale,
      occupancy: compute ? measurement(row[occupancy]) : null,
      sm: compute ? measurement(row[sm]) : null,
      dram: compute ? measurement(row[dram]) : null,
      instances: compute ? null : measurement(row[instances]),
    }
    if (item.durationNs !== null && !Number.isFinite(item.durationNs)) invalid()
    if (!compute && (time === null || !item.instances || !Number.isSafeInteger(item.instances))) invalid()
    if (item.occupancy !== null && item.occupancy > 100) invalid()
    kernels.push(item)
  }
  if (!kernels.some(k => k.durationNs !== null || k.occupancy !== null || k.sm !== null || k.dram !== null)) {
    throw new Error("No kernel measurements found. Include duration, achieved occupancy, SM or DRAM throughput.")
  }
  return { source: compute ? "compute" : "systems", kernels }
}
