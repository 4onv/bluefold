// Local-only importers. Do not retain stack frames, test output or arbitrary diagnostic strings.
export type TestState = "passed" | "failed" | "error" | "skipped"
export type TestResult = { id: string; label: string; state: TestState }
export type TestReport = TestResult[]

export function junit(text: string): TestReport {
  const invalid = "Choose a complete JUnit XML file without a DTD or custom entities."
  if (text.length > 8 * 1024 * 1024 || /<!DOCTYPE|<!ENTITY/i.test(text)) throw new Error(invalid)
  const xml = new DOMParser().parseFromString(text, "application/xml")
  if (!["testsuite", "testsuites"].includes(xml.documentElement.localName) || xml.getElementsByTagName("parsererror").length) throw new Error(invalid)
  const cases = xml.getElementsByTagNameNS("*", "testcase")
  if (!cases.length || cases.length > 20000) throw new Error("Choose a report containing 1 to 20,000 test cases.")
  return Array.from(cases, entry => {
    const suite = entry.parentElement, name = entry.getAttribute("name"), cls = entry.getAttribute("classname") ?? ""
    if (suite?.localName !== "testsuite" || !name?.trim()) throw new Error("Each test case needs a suite and a name.")
    const path = [suite.getAttribute("name") ?? "", cls, name]
    if (path.some(value => value.length > 2048)) throw new Error("Choose shorter test identifiers.")
    const states = Array.from(entry.children).map(c => c.localName).filter(s => ["error", "skipped", "failure"].includes(s))
    if (states.length > 1) throw new Error("Multiple outcomes for one test case. Export each attempt separately.")
    const state = states[0]
    return { id: JSON.stringify(path), label: path.filter(Boolean).join(" › "),
      state: state === "error" || state === "skipped" ? state : state === "failure" ? "failed" : "passed" }
  })
}

export function compareTests(before: TestReport, after: TestReport) {
  function unique(rows: TestReport) {
    const map = new Map<string, TestResult | null>()
    for (const row of rows) map.set(row.id, map.has(row.id) ? null : row)
    return map
  }
  const a = unique(before), b = unique(after)
  return [...new Set([...a.keys(), ...b.keys()])].map(id => {
    const x = a.get(id), y = b.get(id)
    const result = x === null || y === null ? "Duplicate" : !x ? "Added" : !y ? "Missing" :
      x.state === "skipped" || y.state === "skipped" ? "Skipped" :
      x.state === "error" || y.state === "error" ? "Error" : x.state === y.state ?
        x.state === "failed" ? "Still failing" : "Still passing" : y.state === "passed" ? "Fixed" : "Regressed"
    return { id, label: (JSON.parse(id) as string[]).filter(Boolean).join(" › "), result,
      before: x === null ? "duplicate" : x?.state ?? "—", after: y === null ? "duplicate" : y?.state ?? "—" }
  })
}

export type Collective = { group: number; sequence: number; op: string; state: string }
export type Recorder = { rows: Collective[]; skipped: number }
export function flight(text: string): Recorder {
  let data
  try { data = JSON.parse(text) } catch { throw new Error("Choose a Flight Recorder JSON export. Pickle files cannot be opened.") }
  if (!Array.isArray(data?.entries) || data.entries.length > 50000) throw new Error("Expected a Flight Recorder entries array with at most 50,000 records.")
  const rows: Collective[] = []
  let skipped = 0
  for (const item of data.entries) {
    if (item?.is_p2p === true) { skipped++; continue }
    const group = item?.pg_id, sequence = item?.collective_seq_id
    const op = item?.profiling_name, state = item?.state
    if (!Number.isSafeInteger(group) || group < 0 || !Number.isSafeInteger(sequence) || sequence < 0 ||
        typeof op !== "string" || !/^[\w:.-]{1,96}$/.test(op) || !["scheduled", "started", "completed", "enqueued"].includes(state)) {
      skipped++
      continue
    }
    rows.push({ group, sequence, op, state })
  }
  if (!rows.length) throw new Error("No usable collectives. Include numeric pg_id and collective_seq_id, profiling_name and state.")
  return { rows, skipped }
}

// Match only the user-selected pair of ranks. An absent event in a circular buffer is not proof of a hang.
export function compareCollectives(a: Recorder, b?: Recorder) {
  const groups = new Map<string, [Collective[], Collective[]]>()
  for (const [side, capture] of [a, b].entries()) for (const row of capture?.rows ?? []) {
    const id = row.group + "/" + row.sequence
    if (!groups.has(id)) groups.set(id, [[], []])
    groups.get(id)![side].push(row)
  }
  return [...groups].map(([id, [x, y]]) => {
    const issue = x.length > 1 || y.length > 1 ? "Ambiguous" : b && (!x.length || !y.length) ? "One rank only" :
      b && x[0].op !== y[0].op ? "Different operations" : [x[0], y[0]].some(r => r && r.state !== "completed") ? "Unfinished" : "Completed"
    const label = (rows: Collective[]) => rows.length > 1 ? rows.length + " events" : rows.length ? rows[0].op + " · " + rows[0].state : "—"
    return { id, issue, first: label(x), second: label(y) }
  }).sort((a, b) => Number(a.issue === "Completed") - Number(b.issue === "Completed"))
}
