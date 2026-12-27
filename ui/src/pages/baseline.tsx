import { useState } from "react"
import { call, useAction } from "@/api"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneDescription, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { Input } from "@/components/ui/input"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { count } from "@/lib/words"
import { readAnswers, type Answer } from "@/parts/eval-files"
import { ProblemNote } from "@/parts/state"
import { at } from "@/route"

type Props = { project: string | null; ensureProject: () => Promise<string>; onSaved: (focus: string) => void }

export default function BaselinePage({ project, ensureProject, onSaved }: Props) {
  const [version, setVersion] = useState("")
  const [rows, setRows] = useState<Answer[]>([])
  const action = useAction()
  const open = (file: File) => {
    setRows([])
    void action.run(async () => {
      const answers = await readAnswers(file)
      const seen = new Set<string>()
      for (const [i, r] of answers.entries()) {
        if (Boolean(r.simulated) !== Boolean(answers[0].simulated)) throw Error("Keep simulated and real results in separate files.")
        if (!r.prompt || !r.expected) throw Error(`Result ${i + 1} needs a prompt and expected answer. Use Score a new version for candidate answers.`)
        if (!r.id.trim() || r.id !== r.id.trim() || seen.has(r.id))
          throw Error(`Result ${i + 1} needs a unique case ID without surrounding spaces.`)
        seen.add(r.id)
      }
      setRows(answers)
    })
  }
  return <div className="mx-auto grid w-full min-w-0 max-w-3xl gap-5 text-xm">
    <PageHeader title="Import agent results" description="Start with a run from your own agent. Each result becomes a regression case you can test again."
      actions={<Button asChild variant="ghost"><a href={at("regression")}>Compare versions</a></Button>} />
    <Dropzone inputLabel="Agent results JSONL" disabled={action.going} onFiles={([file]) => open(file)}
      className="min-h-0 items-start gap-3 rounded-lg border border-border bg-transparent p-4 text-left sm:flex-row sm:items-center sm:justify-between">
      <DropzoneHeader className="items-start">
        <DropzoneTitle>{rows.length ? count(rows.length, "result") + " ready to review" : "Drop a JSONL file here"}</DropzoneTitle>
        <DropzoneDescription className="text-xm">One result per task · UTF-8 · Up to 5,000 rows or 8 MiB</DropzoneDescription>
      </DropzoneHeader>
      <DropzoneTrigger>{rows.length ? "Change file" : "Choose file"}</DropzoneTrigger>
    </Dropzone>
    <ProblemNote problem={action.problem} />
    {!!rows.length && <form className="grid min-w-0 gap-4" onSubmit={e => {
      e.preventDefault()
      if (action.going || !version.trim()) return
      void action.run(async () => {
        const result = await call<{ focus: string }>("import_agent_run", { project: await ensureProject(), version, answers: rows })
        onSaved(result.focus)
      })
    }}>
      <p>{rows[0].simulated && "Simulated · "}{count(rows.filter(r => r.verdict != null).length, "external check")} · {rows.filter(r => !r.response.trim()).length} missing answers · {rows.filter(r => r.capped).length} truncated</p>
      <div className="min-w-0 overflow-auto">
        <table className="w-full table-fixed text-left [overflow-wrap:anywhere]">
          <caption className="mb-2 text-left text-xs text-muted-foreground">Local preview · First {Math.min(rows.length, 5)} of {rows.length}</caption>
          <thead><tr>{["ID", "Input", "Expected", "Response"].map(h => <th className="py-2 font-medium" key={h}>{h}</th>)}</tr></thead>
          <tbody>{rows.slice(0, 5).map(r => <tr className="border-t border-border" key={r.id}>
            {[r.id, r.prompt, r.expected, r.response].map((s, i) => <td key={i} className="py-2 pr-2 align-top"><span className="line-clamp-3 whitespace-pre-wrap">{s || "—"}</span></td>)}
          </tr>)}</tbody>
        </table>
      </div>
      <p className="text-muted-foreground">Inputs, answers, IDs and measurements stay in {project ? "this project" : "a new local project"}. Remove private text before saving. No tools will run.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid min-w-0 flex-1 basis-48 gap-1.5 font-medium">Baseline version
          <Input maxLength={40} required placeholder="e.g. support-v1" value={version} onChange={e => setVersion(e.target.value)} disabled={action.going} />
        </label>
        <Button className="h-field" type="submit" loading={action.going} disabled={!version.trim()}>Evaluate baseline</Button>
      </div>
    </form>}
    <section className="grid min-w-0 gap-2 border-t border-border pt-4">
      <SectionHeader title="File format" description="Use stable case IDs. Bluefold checks exact answers after trimming surrounding whitespace." />
      <pre className="overflow-auto rounded-md bg-muted p-3 text-xs">{'{"id":"R1","prompt":"Refund with no receipt?","expected":"unknown","response":"settled"}\n{"id":"R2","prompt":"Receipt confirms settlement.","expected":"settled","response":"settled"}'}</pre>
      <p className="text-muted-foreground">Optional fields include <code>verdict</code> (pass, fail or unknown), <code>capped</code> (true for truncation), <code>durationMs</code>, <code>costUsd</code>, <code>inputTokens</code> and <code>outputTokens</code>. A failed check overrides a matching answer. Set <code>simulated</code> to true on every row for examples.</p>
      <p className="text-muted-foreground">For step-by-step evidence, <a className="underline underline-offset-2" href={at("import")}>import a trace</a> instead.</p>
    </section>
  </div>
}
