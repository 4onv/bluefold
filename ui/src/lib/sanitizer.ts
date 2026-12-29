export const sanitizerByteLimit = 8 * 1024 * 1024
const invalid = "Choose one complete Compute Sanitizer text log with the default prefix and an error or racecheck summary."
const tooMany = "Multiple runs found. Choose a log from one Compute Sanitizer run."

// Keep fixed categories and counts only. Stack frames, symbols and addresses stay out of the handoff.
const signals = [
  {
    title: "Invalid memory access", pattern: /^Invalid (?:(?:__\w+__|memory) )*(?:read|write|atomic|access)\b/i,
    check: "Check indices, strides, allocation bounds and alignment for partial blocks.",
  },
  {
    title: "Uninitialized memory read", pattern: /^Uninitialized (?:__\w+__ )?(?:memory )?read\b/i,
    check: "Trace initialization on every path before the first read, including masked lanes.",
  },
  {
    title: "Race hazard", pattern: /^(?:Error|Warning|Info):\s+(?:\([^)]*\)\s+)?(?:Race reported|(?:Potential )?(?:RAW|WAR|WAW) hazard detected)\b/i,
    check: "Check which threads read or write shared storage and whether their synchronization covers each producer and consumer.",
  },
  {
    title: "Barrier error", pattern: /^Barrier error detected\b/i,
    check: "Check barrier participation, divergent branches and warp masks.",
  },
  {
    title: "Memory leak", pattern: /^Leaked (?:[\d,]+ bytes?|an? \w+)\b/i,
    check: "Pair allocations with cleanup on success, failure and early return.",
  },
  {
    title: "Invalid free", pattern: /^(?:Invalid pointer to free|Double free|Invalid free)\b/i,
    check: "Trace allocation ownership and ensure each allocation is freed once.",
  },
  {
    title: "CUDA API error", pattern: /^Program hit (?:cuda\w+|CUDA_\w+)\b/i,
    check: "Inspect CUDA return values and the earliest failing call before changing the kernel.",
  },
]

export type SanitizerSummary = {
  errors: number
  race: { displayed: number; warnings: number } | null
  leaks: { bytes: number; allocations: number } | null
  findings: { title: string; check: string; count: number; firstLine: number }[]
}

function count(text: string) {
  if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(text)) throw new Error(invalid)
  const value = Number(text.replaceAll(",", ""))
  if (!Number.isSafeInteger(value)) throw new Error(invalid)
  return value
}

export function parseSanitizer(text: string): SanitizerSummary {
  if (typeof text !== "string" || text.includes("\0")) throw new Error(invalid)
  if (text.length > sanitizerByteLimit || new TextEncoder().encode(text).length > sanitizerByteLimit)
    throw new Error("Choose a Compute Sanitizer log of at most 8 MiB.")
  const findings = new Map<string, SanitizerSummary["findings"][number]>()
  let errors: number | undefined
  let race: SanitizerSummary["race"] = null, leaks: SanitizerSummary["leaks"] = null
  let line = 0, header = false
  // A displayed race report can group hundreds of byte-level hazards. Never sum the two.
  for (const match of text.matchAll(/[^\r\n]*(?:\r\n?|\n)|[^\r\n]+$/g)) {
    line++
    const record = match[0].trim().match(/^=========\s+(.+)$/)?.[1]
    if (!record) continue
    if (record === "COMPUTE-SANITIZER") {
      if (header || errors != null) throw new Error(tooMany)
      header = true
    } else if (/^(?:RACECHECK|ERROR) SUMMARY:/.test(record)) {
      if (errors != null) throw new Error(tooMany)
      const plain = /^ERROR SUMMARY:\s*([\d,]+) errors?$/.exec(record)
      const hazards = /^RACECHECK SUMMARY:\s*([\d,]+) hazards? displayed \(([\d,]+) errors?,\s*([\d,]+) warnings?\)$/.exec(record)
      if (plain) errors = count(plain[1])
      else if (hazards) {
        errors = count(hazards[2])
        race = { displayed: count(hazards[1]), warnings: count(hazards[3]) }
        if (errors + race.warnings > race.displayed) throw new Error(invalid)
      } else throw new Error(invalid)
    } else if (record.startsWith("LEAK SUMMARY:")) {
      const leak = /^LEAK SUMMARY:\s*([\d,]+) bytes? leaked in ([\d,]+) allocations?$/.exec(record)
      if (!leak || leaks || errors != null) throw new Error(invalid)
      leaks = { bytes: count(leak[1]), allocations: count(leak[2]) }
    } else {
      const signal = signals.find(s => s.pattern.test(record))
      if (!signal) continue
      if (errors != null) throw new Error(tooMany)
      const { title, check } = signal
      const previous = findings.get(title)
      if (previous) previous.count++
      else findings.set(title, { title, check, count: 1, firstLine: line })
    }
  }
  if (errors == null) throw new Error(invalid)
  return { errors, race, leaks, findings: [...findings.values()] }
}

export function sanitizerPlan(report: SanitizerSummary) {
  const { errors, race, leaks, findings } = report
  return [
    "Review the attached CUDA source against this NVIDIA Compute Sanitizer summary.",
    "Reported errors = " + errors,
    race && "Displayed race hazards = " + race.displayed + ", warnings = " + race.warnings,
    leaks && "Leaked bytes = " + leaks.bytes + ", allocations = " + leaks.allocations,
    ...findings.map(f => f.title + " (" + f.count + "). " + f.check),
    "Propose a minimal fix and a small reproducer. If the evidence is insufficient, explain what else is needed.",
    "Keep precision and output semantics fixed. Explain how to repeat the same sanitizer check and compare outputs to a reference before measuring speed.",
  ].filter(Boolean).join("\n")
}
