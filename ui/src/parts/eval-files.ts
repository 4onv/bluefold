export type Answer = {
  simulated?: boolean; prompt?: string; expected?: string; capped?: boolean
  id: string; response: string; trial?: string; verdict?: "pass" | "fail" | "unknown"
  check?: { id: string; fingerprint: string; kind?: "reply" | "state" | "other"; name?: string }
  state?: { source: "live" | "replay" | "simulation"; fingerprint: string; runId?: string }
  durationMs?: number; generationMs?: number; costUsd?: number; inputTokens?: number; outputTokens?: number
}

// Reject unexpected nested content rather than forwarding whole tool or database records.
function fields(value: unknown, keys: string[], where: string): Record<string, string> {
  if (typeof value !== "object" || !value || Array.isArray(value) ||
    Object.entries(value).some(([k, v]) => !keys.includes(k) || typeof v !== "string" || !v.trim() || v.trim() !== v)) {
    throw new Error(`${where} accepts only text fields (${keys.join(", ")}).`)
  }
  const fields = value as Record<string, string>
  for (const [key, entry] of Object.entries(fields)) {
    const max = key === "name" ? 100 : 256
    if (entry.length > max * 2 || [...entry].length > max || /[\p{C}\p{Z}]/u.test(entry.replaceAll(" ", "")))
      throw new Error(`${where}.${key} needs up to ${max} printable characters.`)
  }
  return fields
}

function readEvidence(row: Record<string, unknown>, answer: Answer, where: string) {
  if (row.check !== undefined) {
    const check = fields(row.check, ["id", "fingerprint", "kind", "name"], where + " check")
    if (!answer.verdict || !check.id || !check.fingerprint)
      throw new Error(`${where} needs verdict, check.id and check.fingerprint for an external check.`)
    if (check.kind && !["reply", "state", "other"].includes(check.kind))
      throw new Error(`${where} needs reply, state or other for check.kind.`)
    answer.check = check as Answer["check"]
  }
  if (row.state !== undefined) {
    const state = fields(row.state, ["source", "fingerprint", "runId"], where + " state")
    if (!answer.check || !state.fingerprint || !["live", "replay", "simulation"].includes(state.source))
      throw new Error(`${where} needs a check, state.fingerprint and a state.source of live, replay or simulation.`)
    answer.state = state as Answer["state"]
  }
}

/** Only forward the permitted fields to the local service. Never copy a results file to uploads. */
export async function readAnswers(file: File, repeated = false): Promise<Answer[]> {
  if (file.size > 8 * 1024 * 1024) throw new Error("Choose a file of at most 8 MiB.")
  const bytes = await file.arrayBuffer()
  let text: string
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes) } catch { throw new Error("Save the answers as UTF-8 JSONL and try again.") }
  const answers: Answer[] = []
  for (const [i, line] of text.split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    const where = `Line ${i + 1}`
    let row: Record<string, unknown> | null
    try { row = JSON.parse(line) } catch { throw new Error(`Check the JSON on line ${i + 1}.`) }
    if (typeof row?.id !== "string" || typeof row.response !== "string") throw new Error(`${where} needs an id and a response, both as text.`)
    if (answers.length >= 5000) throw new Error("Use at most 5,000 answers at once.")
    const answer: Answer = { id: row.id, response: row.response }
    if (row.simulated !== undefined) {
      if (typeof row.simulated !== "boolean") throw new Error(`${where} needs true or false for simulated.`)
      answer.simulated = row.simulated
    }
    for (const key of ["prompt", "expected"] as const) {
      if (row[key] === undefined) continue
      if (typeof row[key] !== "string" || !row[key].trim()) throw new Error(`${where} needs a nonempty ${key}.`)
      answer[key] = row[key]
    }
    for (const key of ["capped", "truncated"] as const) {
      const flag = row[key]
      if (flag === undefined) continue
      if (typeof flag !== "boolean" || (answer.capped !== undefined && answer.capped !== flag))
        throw new Error(`${where} needs consistent true or false truncation flags.`)
      answer.capped = flag
    }
    if (row.verdict !== undefined && (repeated || row.verdict !== null)) {
      if (row.verdict !== "pass" && row.verdict !== "fail" && row.verdict !== "unknown")
        throw new Error(`${where} needs a verdict of pass, fail or unknown. Omit verdict for exact match only.`)
      answer.verdict = row.verdict
    }
    readEvidence(row, answer, where)
    if (repeated) {
      if (typeof row.trial !== "string" || !row.trial.trim()) throw new Error(`${where} needs a trial ID as text.`)
      answer.trial = row.trial
    } else {
      if (row.trial !== undefined) throw new Error("Use Check repeatability to evaluate trials.")
      for (const key of ["durationMs", "generationMs", "costUsd", "inputTokens", "outputTokens"] as const) {
        const v = row[key]
        if (v == null) continue
        if (typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > Number.MAX_SAFE_INTEGER || key.endsWith("Tokens") && !Number.isInteger(v))
          throw new Error(`Check ${key} on line ${i + 1}. Use a nonnegative number and whole token counts.`)
        answer[key] = v
      }
    }
    answers.push(answer)
  }
  if (!answers.length) throw new Error("The file has no answers.")
  return answers
}
