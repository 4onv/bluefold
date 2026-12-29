import { useMemo, useRef, useState } from "react"
import { Dropzone, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { SectionHeader } from "@/components/ui/page-header"
import { compareCollectives, compareTests, flight, junit, type Recorder, type TestReport } from "@/lib/diagnostic-reports"
import { EditExperiment } from "./code-launch"

export function Load<T>({ title, parse, change, accept }: { title: string; parse: (s: string) => T; change: (v?: T) => void; accept: string }) {
  const [error, setError] = useState("")
  const serial = useRef(0)
  function reject(error = "Choose one supported file.") { serial.current++; change(); setError(error) }
  async function read(file: File) {
    reject("")
    const current = serial.current
    if (file.size > 8 * 1024 * 1024) return reject("Choose a report of at most 8 MiB.")
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())
      if (current !== serial.current) return
      try { change(parse(text)) } catch (e) { reject(e instanceof Error ? e.message : "Invalid report.") }
    } catch { if (current === serial.current) reject("Choose a readable UTF-8 file.") }
  }
  return <div className="min-w-0">
    <Dropzone inputLabel={title} accept={accept} onFiles={([file]) => void read(file)} onReject={() => reject()}
      className="min-h-0 flex-row flex-wrap justify-between gap-2 rounded-lg border-border bg-transparent p-3">
      <DropzoneHeader><DropzoneTitle>{title}</DropzoneTitle></DropzoneHeader>
      <DropzoneTrigger size="sm">Choose file</DropzoneTrigger>
    </Dropzone>
    {error && <p role="alert" className="mt-1 text-xs text-destructive">{error}</p>}
  </div>
}

type Row = { id: string; label: string; before: string; after: string; result: string }
function Diagnostics({ title, columns, rows }: { title: string; columns: string[]; rows: Row[] }) {
  const [query, search] = useState("")
  const [category, select] = useState("")
  const [requestedPage, setPage] = useState(0)
  const visible = rows.filter(r => (!category || r.result === category) && r.label.toLowerCase().includes(query.toLowerCase()))
  const page = Math.min(requestedPage, Math.max(0, Math.ceil(visible.length / 25) - 1))
  const counts = new Map<string, number>()
  for (const row of rows) counts.set(row.result, (counts.get(row.result) ?? 0) + 1)
  return <div className="grid min-w-0 gap-2 text-xs">
    <div className="flex flex-wrap gap-1">
      {[["All", rows.length] as const, ...counts].map(([key, n]) => <Button key={key} size="xs" variant="outline" aria-pressed={(category || "All") === key}
        onClick={() => { select(key === "All" ? "" : key); setPage(0) }}>{key} · {n}</Button>)}
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <Input size="sm" type="search" aria-label={"Search " + title} placeholder={"Search " + columns[0].toLowerCase()} className="mr-auto max-w-xs"
        value={query} onChange={e => { search(e.target.value); setPage(0) }} />
      {visible.length > 25 && <><Button size="xs" variant="ghost" disabled={!page} onClick={() => setPage(page - 1)}>Previous</Button>
        {page + 1} / {Math.ceil(visible.length / 25)}<Button size="xs" variant="ghost" disabled={page * 25 + 25 >= visible.length} onClick={() => setPage(page + 1)}>Next</Button></>}
    </div>
    <div className="overflow-auto">
      <table aria-label={title} className="w-full text-left text-xs [&_td]:py-2 [&_td]:pr-3">
        <thead><tr>{columns.map(column => <th key={column} className="font-medium text-muted-foreground">{column}</th>)}</tr></thead>
        <tbody>{visible.slice(page * 25, page * 25 + 25).map(row =>
          <tr key={row.id} className="border-t"><td className="max-w-80 font-mono [overflow-wrap:anywhere]">{row.label}</td>
            <td>{row.before}</td><td>{row.after}</td><td className="font-medium">{row.result}</td></tr>)}</tbody>
      </table>
    </div>
    {!visible.length && <p role="status">No matches.</p>}
  </div>
}

export function TestReports({ initial }: { initial?: TestReport }) {
  const [before, setBefore] = useState(initial)
  const [after, setAfter] = useState<TestReport>()
  const rows = useMemo(() => before && after && compareTests(before, after), [before, after])
  return <section aria-label="JUnit verification" className="grid min-w-0 gap-3">
    <SectionHeader title="Compare JUnit reports" description="Compare pytest or CI results locally. Suite, class and test names must match. Output and failure text are discarded."
      actions={(before || after) && <Button size="sm" variant="ghost" onClick={() => { setBefore(undefined); setAfter(undefined) }}>Clear tests</Button>} />
    <div className="grid min-w-0 gap-3 sm:grid-cols-2">
      <Load title="Baseline JUnit XML" parse={junit} change={setBefore} accept=".xml" />
      <Load title="Candidate JUnit XML" parse={junit} change={setAfter} accept=".xml" />
    </div>
    <p className="text-xs text-muted-foreground">Baseline · {before?.length ?? "—"} cases &nbsp; Candidate · {after?.length ?? "—"} cases. Export each with <code>pytest --junitxml=results.xml</code>. Up to 8 MiB each.</p>
    {rows && <><Diagnostics key={JSON.stringify([before?.length, after?.length])} title="Test outcomes" columns={["Test name", "Baseline", "Candidate", "Outcome"]} rows={rows} />
      <p className="text-xs text-muted-foreground">Review missing, skipped, duplicate and errored tests separately. This comparison does not change the project verdict.</p></>}
  </section>
}

export function FlightRecorder({ initial, workspace }: { initial?: Recorder; workspace: "inference" | "training" }) {
  const [first, setFirst] = useState(initial)
  const [second, setSecond] = useState<Recorder>()
  const rows = useMemo(() => first && compareCollectives(first, second).map(r =>
    ({ id: r.id, label: r.id, before: r.first, after: r.second, result: r.issue })), [first, second])
  const count = (key: string) => rows?.filter(r => r.result === key).length ?? 0
  return <section aria-label="Flight Recorder" className="grid min-w-0 gap-3">
    <SectionHeader title="PyTorch Flight Recorder" description="Compare collective sequences for two ranks in the same process group and capture window. Use JSON exports from the trusted training host. Pickle files are unsupported."
      actions={(first || second) && <Button size="sm" variant="ghost" onClick={() => { setFirst(undefined); setSecond(undefined) }}>Clear ranks</Button>} />
    <div className="grid min-w-0 gap-3 sm:grid-cols-2">
      <Load title="First rank JSON" parse={flight} change={setFirst} accept=".json" />
      <Load title="Second rank JSON" parse={flight} change={setSecond} accept=".json" />
    </div>
    <p className="text-xs text-muted-foreground">First rank · {first?.rows.length ?? "—"} events &nbsp; Second rank · {second?.rows.length ?? "—"} events. {(first?.skipped ?? 0) + (second?.skipped ?? 0)} unsupported or point-to-point records skipped.</p>
    {rows && <>
      <Diagnostics title="Collective states" columns={["Group / sequence", "First rank", "Second rank", "Observation"]} rows={rows} />
      <p className="text-xs text-muted-foreground">A missing record may have aged out of a circular buffer. Check group membership and capture time before diagnosing a hang.</p>
      <div><EditExperiment label="Review distributed code" experiment={{ workspace, name: "Collective ordering",
        instruction: ["Review collective order and rank-dependent control flow in the selected source.",
          "Flight Recorder · " + rows.length + " group/sequence pairs, " + count("Unfinished") + " unfinished.",
          second && (count("Different operations") + " operation mismatches, " + count("One rank only") + " one-sided observations."),
          "Verify process group membership and ring buffer coverage first. Add one bounded test for ordering and correctness. Recheck on the same ranks."].filter(Boolean).join("\n") }} /></div>
    </>}
  </section>
}
