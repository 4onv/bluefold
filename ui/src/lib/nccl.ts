export const ncclByteLimit = 2 * 1024 * 1024
export type NcclReading = { time: number; algbw: number; busbw: number; wrong: number | null }
export type NcclRow = {
  bytes: number; count: number; type: string; reduction: string; root: number
  out: NcclReading; inPlace: NcclReading
}
export type NcclReport = { rows: NcclRow[]; failure: boolean }

const header = "# size count type redop root time algbw busbw #wrong time algbw busbw #wrong"
const units = "# (B) (elements) (us) (GB/s) (GB/s) (us) (GB/s) (GB/s)"
const fail = /(?:test (?:nccl )?failure|test timeout|NCCL WARN|(?:^|\s)(?:failed|error)\b|out of bounds values\s*:\s*[1-9])/i

function malformed(): never {
  throw new Error("Check the result rows. Each needs five message fields and four measurements per placement.")
}

function number(text: string) {
  const n = Number(text)
  if (!/^\d+(?:\.\d+)?(?:e[-+]?\d+)?$/i.test(text) || !Number.isFinite(n) || n > Number.MAX_SAFE_INTEGER) malformed()
  return n
}

function integer(text: string) {
  const n = number(text)
  if (!Number.isSafeInteger(n)) malformed()
  return n
}

function reading([time, algbw, busbw, wrong]: string[]): NcclReading {
  return { time: number(time), algbw: number(algbw), busbw: number(busbw), wrong: wrong === "N/A" ? null : integer(wrong) }
}

export function parseNccl(text: string): NcclReport {
  if (text.length > ncclByteLimit || new TextEncoder().encode(text).length > ncclByteLimit)
    throw new Error("Choose NCCL Tests output of at most 2 MiB.")
  if (text.includes("\0")) throw new Error("Choose a UTF-8 text log.")
  let started = false, failure = false
  const rows: NcclRow[] = []
  for (const match of text.matchAll(/[^\r\n]+/g)) {
    if (match[0].length > 16384) throw new Error("Choose a plain text report with shorter lines.")
    const line = match[0].trim().replace(/\s+/g, " ")
    if (!line) continue
    if (fail.test(line)) { failure = true; continue }
    if (line.startsWith("#")) {
      if (line.startsWith("# size count ")) {
        if (started || line !== header) throw new Error("Choose one standard NCCL Tests table without optional columns.")
        started = true
      } else if (/^# (?:in-place|out-of-place)\b/.test(line) && line !== "# out-of-place in-place") {
        throw new Error("Expected out-of-place measurements first, followed by in-place measurements.")
      } else if (started && line.startsWith("# (") && line !== units) {
        throw new Error("Use bytes, elements, microseconds and GB/s for both placements.")
      }
      continue
    }
    if (!started) continue
    const fields = line.split(" ")
    const [bytes, count, type, reduction, root] = fields
    if (fields.length !== 13 || ![type, reduction].every(value => /^[A-Za-z0-9_-]{1,32}$/.test(value))) malformed()
    if (rows.length >= 4096) throw new Error("Choose a smaller table with at most 4,096 rows.")
    rows.push({
      bytes: integer(bytes), count: integer(count), type, reduction, root: root === "-1" ? -1 : integer(root),
      out: reading(fields.slice(5, 9)), inPlace: reading(fields.slice(9)),
    })
  }
  if (!rows.length) throw new Error(failure ? "NCCL reported a failure before any results. Check the original log." :
    "No results found. Include the standard NCCL Tests column header and at least one row.")
  return { rows, failure }
}

export function relativeChange(before: number, after: number) {
  if (before === 0) return null
  const ratio = (after - before) / before
  return Number.isFinite(ratio) ? ratio : null
}
