import { useState } from "react"
import { ListChecks, Square } from "lucide-react"
import { call, useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { count } from "@/lib/words"
import { ProblemNote } from "@/parts/state"

type Syntax = { ok: boolean; line: number | null } | null
type Checks = {
  files: { path: string; changed: boolean; before: Syntax; after: Syntax }[]
  tests: string[]
  testIssue: string | null
  image: string
}
type Outcome = "passed" | "failed" | "skipped"
type Pair = {
  before: number; after: number; fixed: number; regressed: number
  cases: { name: string; before: Outcome; after: Outcome }[]
}

function Status({ check }: { check: Syntax }) {
  if (!check) return <span className="text-muted-foreground">Unsupported</span>
  if (check.ok) return <span className="text-success">Syntax OK</span>
  return <span className="text-destructive">{check.line ? "Error on line " + check.line : "Check failed"}</span>
}

function Results({ pair }: { pair: Pair }) {
  const n = pair.cases.length
  return <div className="grid min-w-0 gap-1">
    <p role="status" className="font-medium tabular-nums">{pair.before}/{n} → {pair.after}/{n} passed · {pair.fixed} fixed ·{" "}
      <span className={pair.regressed ? "text-destructive" : ""}>{count(pair.regressed, "regression")}</span>
    </p>
    <details open={!!pair.regressed}>
      <summary className="cursor-pointer focus-ring">Test results</summary>
      <ul className="mt-1 max-h-60 divide-y divide-border overflow-auto">
        {pair.cases.map(item => <li key={item.name} className="flex flex-wrap items-baseline justify-between gap-x-2 py-1">
          <code className="min-w-0 [overflow-wrap:anywhere]">{item.name}</code>
          <span className={item.before === "passed" && item.after !== "passed" ? "text-destructive" : ""}>{item.before} → {item.after}</span>
        </li>)}
      </ul>
    </details>
    <p className="text-muted-foreground">Only selected unit tests ran. Check the original workload separately.</p>
  </div>
}

export function DraftChecks({ id, action, cuda }: { id: string; action: ReturnType<typeof useAction>; cuda: boolean }) {
  const [checks, setChecks] = useState<Checks>()
  const [approved, approve] = useState(false)
  const [running, setRunning] = useState(false)
  const [pair, setPair] = useState<Pair>()
  const stop = useAction()
  const busy = action.going
  const files = checks?.files.filter(f => f.after) ?? []
  return <section className="grid min-w-0 gap-2 text-xs leading-5" aria-label="Draft checks">
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <Button size="sm" variant="outline" disabled={busy} onClick={() => void action.run(async () => {
        setChecks(undefined)
        setPair(undefined)
        approve(false)
        setChecks(await call<Checks>("check_code", { id }))
      })}><ListChecks />Check draft</Button>
      <span className="text-muted-foreground" role="status">{checks
        ? count(files.length, "file") + " checked"
        : "Compare Python and JSON syntax locally without running your code."}</span>
    </div>
    {cuda && <p className="text-muted-foreground">CUDA needs a separate build and a correctness check on the target GPU.</p>}
    {checks && <>
      <table className="w-full table-fixed text-left [overflow-wrap:anywhere]">
        <thead className="text-muted-foreground">
          <tr><th className="w-[46%] font-medium">File</th><th className="font-medium">Original</th><th className="font-medium">Draft</th></tr>
        </thead>
        <tbody>{checks.files.map(file => <tr key={file.path} className="border-t border-border">
          <td className="py-1 pr-1 font-mono">{file.path}</td>
          <td><Status check={file.before} /></td><td><Status check={file.after} /></td>
        </tr>)}</tbody>
      </table>
      {checks.testIssue ? <p className="text-muted-foreground">{checks.testIssue}</p> : <>
        <p className="font-medium">Compare with {checks.tests.join(", ")}</p>
        <p className="text-muted-foreground">Two local Docker runs, one per version. Each gets 8 seconds, 1 CPU and 192 MiB with no network or host folders. Python 3.11.14 standard library only.</p>
        {running ? <div className="flex items-center gap-2" role="status"><Spinner />Running paired tests…
          <Button size="sm" variant="outline" disabled={stop.going} onClick={() => void stop.run(async () => {
            await call("stop_code_tests", { id })
          })}><Square />Stop tests</Button>
          <ProblemNote problem={stop.problem} />
        </div> : <>
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={approved} disabled={busy} onChange={e => approve(e.target.checked)} />
            Run the selected Python files and unchanged tests in Docker.
          </label>
          <Button size="sm" className="justify-self-start" variant="outline" disabled={!approved || busy}
            onClick={() => void action.run(async () => {
              if (!approved) return
              approve(false)
              setPair(undefined)
              stop.clear()
              setRunning(true)
              try {
                setPair(await call<Pair>("run_code_tests", { id, approved: true }))
              } finally {
                setRunning(false)
              }
            })}>Run paired tests</Button>
        </>}
        {pair && <Results pair={pair} />}
      </>}
    </>}
  </section>
}
