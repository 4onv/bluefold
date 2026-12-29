export type Trial = { number: number; setting: number; state: string; score?: number }
export type Study = { parameter: string; trials: Trial[] }
const numeric = (n: unknown): n is number => typeof n === "number" && Math.abs(n) < 2 ** 53
const states = new Set(["COMPLETE", "PRUNED", "FAIL", "WAITING", "RUNNING"])

// Read unflattened single-objective output from optuna trials --format json.
// Ignore user attributes and trial timestamps. Never open a storage URI.
export function studyTrials(text: string): Study {
  let rows
  try { rows = JSON.parse(text) } catch { throw new Error("Choose the JSON export from optuna trials.") }
  if (!Array.isArray(rows) || !rows.length || rows.length > 2048) throw new Error("Choose a study with 1 to 2,048 trials.")
  const ids = new Set<number>()
  let parameter = ""
  const trials = rows.map(row => {
    if (!Number.isSafeInteger(row?.number) || row.number < 0 || ids.has(row.number) || !states.has(row.state) || "values" in row) {
      throw new Error("Use one objective, unique trial numbers and standard Optuna states.")
    }
    ids.add(row.number)
    const params = row.params
    const keys = params && typeof params === "object" && !Array.isArray(params) ? Object.keys(params) : []
    if (!parameter) parameter = keys[0]
    if (!parameter || parameter.length > 128 || keys.length !== 1 || keys[0] !== parameter || !numeric(params[parameter])) {
      throw new Error("Every trial must include the same single numeric parameter.")
    }
    const result: Trial = { number: row.number, state: row.state, setting: params[parameter] }
    if (row.state === "COMPLETE") {
      if (!numeric(row.value)) throw new Error("A completed trial is missing its objective.")
      result.score = row.value
    }
    return result
  })
  return { parameter, trials }
}

export function grid(text: string, trials: Trial[]) {
  const numbers = text.split(",").map(part => {
    try { return JSON.parse(part.trim()) } catch { return null }
  })
  if (!numbers.every(numeric) || numbers.length < 2 || numbers.length > 256 || new Set(numbers).size !== numbers.length ||
      trials.some(t => !numbers.includes(t.setting))) return undefined
  return numbers as number[]
}
