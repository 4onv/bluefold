export type Answer = {
  simulated?: boolean; prompt?: string; expected?: string; capped?: boolean
  id: string; response: string; trial?: string; verdict?: "pass" | "fail" | "unknown"
  durationMs?: number; costUsd?: number; inputTokens?: number; outputTokens?: number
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
    if (repeated) {
      if (typeof row.trial !== "string" || !row.trial.trim()) throw new Error(`${where} needs a trial ID as text.`)
      answer.trial = row.trial
    } else {
      if (row.trial !== undefined) throw new Error("Use Check repeatability to evaluate trials.")
      for (const key of ["durationMs", "costUsd", "inputTokens", "outputTokens"] as const) {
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
