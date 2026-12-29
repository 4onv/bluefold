import { useState } from "react"
import { call, useAction, useCall, type Computer } from "@/api"
import { Button } from "@/components/ui/button"
import { Dropzone, DropzoneHeader, DropzoneTitle, DropzoneTrigger } from "@/components/ui/dropzone"
import { SectionHeader } from "@/components/ui/page-header"
import { count, number } from "@/lib/words"
import { useNativeWindows } from "@/platform"
import { at } from "@/route"
import { ProblemNote } from "./state"
import { TrainingMetrics, type MetricSeries } from "./training-metrics"

const sources = {
  squeue: "Slurm queue", sacct: "Slurm accounting", ray: "Ray Jobs",
  "slurm-log": "Slurm output", "ray-log": "Ray log JSON",
}
type Source = keyof typeof sources
type Job = {
  id: string; status: string; canRead: boolean
  elapsed?: string; limit?: string; nodes?: number; exitCode?: string
  started?: number | null; ended?: number | null
}
type Queue = { jobs: Job[]; skipped: number }
type Log = {
  clipped: boolean; lines: number; signals: { label: string; count: number; lastLine: number }[]
  training: { kind: string; metrics: MetricSeries[] }[]
}
const hints: Record<Source, string> = {
  squeue: "Current Slurm jobs for the SSH user. Elapsed time and limit are scheduler values.",
  sacct: "Slurm allocations for the SSH user since yesterday. Exit status is shown as code and signal.",
  ray: "All jobs visible to the Ray dashboard at 127.0.0.1:8265 on the SSH host. Only submitted jobs support logs.",
  "slurm-log": "A local Slurm stdout capture, such as slurm-42.out.",
  "ray-log": "The JSON response from the Ray Jobs log endpoint.",
}
const examples: Record<Source, string> = {
  squeue: "squeue --me --array --noheader --format='%i|%T|%M|%l|%D' > queue.txt",
  sacct: 'sacct --allocations --parsable2 --noheader --user="$(id -u)" --starttime=now-1day --format=JobID,State,Elapsed,Timelimit,NNodes,ExitCode > jobs.txt',
  ray: "curl --fail http://127.0.0.1:8265/api/jobs > jobs.json",
  "ray-log": "curl --fail http://127.0.0.1:8265/api/jobs/SUBMISSION_ID/logs > job-log.json",
  "slurm-log": "Use a copy of the job’s output file.",
}

function LogSummary({ data, job }: { data: Log; job?: string }) {
  return <section aria-label="Job log summary" className="grid min-w-0 gap-2 border-t pt-3 [overflow-wrap:anywhere]">
    <h3 className="font-medium">Log summary{job && " · " + job}</h3>
    <p className="text-xs text-muted-foreground">{count(data.lines, "line")} inspected{data.clipped && " · Last 64 KiB only"}. Line numbers are relative to this excerpt.</p>
    {data.signals.map(s => <p key={s.label}>{s.label} · {count(s.count, "match", "matches")} · Last on line {s.lastLine}</p>)}
    {data.training.map(t => t.metrics.length > 0 && <div key={t.kind} className="grid min-w-0 gap-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>{t.kind} · Step {number(Math.max(...t.metrics.map(m => m.lastStep)))}</span>
        <TrainingMetrics series={t.metrics} />
      </div>
      <dl className="grid min-w-0 grid-cols-2 gap-2 md:grid-cols-3">
        {t.metrics.map(m => <div key={m.key} className="min-w-0">
          <dt className="text-xs text-muted-foreground">{m.label}{m.phase === "validate" && " (validation)"}</dt>
          <dd className="tabular-nums">{number(m.last)} {m.unit} <span className="text-xs text-muted-foreground">· step {m.lastStep}</span></dd>
        </div>)}
      </dl>
    </div>)}
    {!data.signals.length && !data.training.some(t => t.metrics.length) &&
      <p role="status">No recognized diagnostics or training measurements in this excerpt.</p>}
    <a href={at("watch")} className="w-fit text-xs underline underline-offset-2 focus-ring">Analyze a local training log in Watch</a>
  </section>
}

function summary(job: Job) {
  if (job.elapsed) return [job.elapsed + " elapsed", job.limit + " limit", count(job.nodes ?? 0, "node"), job.exitCode && "Exit " + job.exitCode]
  return [job.started && "Started " + new Date(job.started).toLocaleString("en"), job.ended && "Ended " + new Date(job.ended).toLocaleString("en")]
}

export function RemoteJobs() {
  const windows = useNativeWindows()
  const { data: computers, problem } = useCall<Computer[]>(windows ? null : "computers")
  const [target, setTarget] = useState("")
  const [source, setSource] = useState<Source>("squeue")
  const [queue, setQueue] = useState<Queue>()
  const [log, setLog] = useState<Log>()
  const [selected, setSelected] = useState("")
  const action = useAction()
  const remote = !!target
  const machine = computers?.find(c => c.name + "/" + c.host === target)
  const busy = action.going
  function reset() {
    setQueue(undefined)
    setSelected("")
    setLog(undefined)
    action.clear()
  }
  function read(file?: File, job?: string) {
    if (busy || !file && !machine) return
    if (!job) reset()
    setLog(undefined)
    setSelected(job ?? "")
    void action.run(async () => {
      if (file && file.size > 2 * 1024 * 1024) throw Error("Choose an export up to 2 MiB.")
      const input = file ? { text: new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()) } :
        { computer: machine!.name, host: machine!.host, approved: true, job }
      const kind = job ? source === "ray" ? "ray-log" : "slurm-log" : source
      const args = { ...input, source: kind }
      if (kind.endsWith("-log")) setLog(await call<Log>("remote_jobs", args))
      else setQueue(await call<Queue>("remote_jobs", args))
    })
  }
  return <section className="grid min-w-0 gap-3 text-xm" aria-label="Remote jobs">
    <SectionHeader title="Remote jobs" description="Inspect a single scheduler snapshot or job log. No polling, submissions or cancellations."
      actions={!windows && <Button asChild variant="outline" size="sm"><a href={at("computers")}>Manage computers</a></Button>} />
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <select aria-label="Job source" className="settings-select min-w-0 max-w-full truncate focus-ring" disabled={busy} value={target}
        onChange={e => { reset(); setTarget(e.target.value); if (source.endsWith("-log")) setSource(source === "ray-log" ? "ray" : "squeue") }}>
        <option value="">Local export</option>
        {computers?.map(c => <option key={c.name} value={c.name + "/" + c.host}>{c.name} · {c.host}</option>)}
      </select>
      <select aria-label="Job format" className="settings-select min-w-0 max-w-full truncate focus-ring" disabled={busy} value={source}
        onChange={e => { reset(); setSource(e.target.value as Source) }}>
        {Object.entries(sources).map(([id, title]) => (!remote || !id.endsWith("-log")) && <option key={id} value={id}>{title}</option>)}
      </select>
      {remote && <Button size="sm" loading={busy && !selected} disabled={busy || !machine} onClick={() => read()}>Read over SSH</Button>}
      {(queue || log) && <Button size="sm" variant="ghost" disabled={busy} onClick={reset}>Clear snapshot</Button>}
    </div>
    <p className="text-xs leading-5 text-muted-foreground [overflow-wrap:anywhere]">{hints[source]}
      {remote && " Each read runs a fixed, read-only Python 3 helper on " + (machine?.host ?? "the selected host") + "."}</p>
    {!remote && <>
      <Dropzone inputLabel="Job export" disabled={busy} onFiles={([file]) => read(file)}
        className="min-h-0 flex-row flex-wrap justify-between gap-2 rounded-lg border-border bg-transparent p-3 text-left">
        <DropzoneHeader className="min-w-0 items-start">
          <DropzoneTitle>Drop a {sources[source]} export</DropzoneTitle>
          <span className="text-xs text-muted-foreground">Local only · UTF-8 · 2 MiB max</span>
        </DropzoneHeader>
        <DropzoneTrigger size="sm">Choose export</DropzoneTrigger>
      </Dropzone>
      <details className="text-xs leading-5 text-muted-foreground"><summary className="cursor-pointer focus-ring">How to export</summary>
        <code className="mt-1 block [overflow-wrap:anywhere]">{examples[source]}</code>
      </details>
    </>}
    <ProblemNote problem={action.problem ?? problem} />
    {queue && <>
      <p role="status" className="font-medium">{count(queue.jobs.length, "job")}{queue.skipped > 0 && " · " + queue.skipped + " unsupported records omitted"}</p>
      {remote && queue.jobs.length > 0 && <p className="text-xs leading-5 text-muted-foreground">Read log requests up to the last 64 KiB of {source === "ray" ? "the selected Ray submission’s output" : "~/slurm-JOB_ID.out"} over SSH.
        Logs can contain private data. Only recognized diagnostics and training metrics are displayed.</p>}
      {log && <LogSummary data={log} job={selected} />}
      <ul className="max-h-[50vh] min-w-0 divide-y overflow-y-auto">
        {queue.jobs.map((j, i) => <li key={i} className="flex min-w-0 flex-wrap items-center justify-between gap-2 py-2">
          <div className="min-w-0 flex-1 basis-52 [overflow-wrap:anywhere]">
            <div className="flex flex-wrap items-baseline gap-x-3"><code>{j.id}</code><span className="font-medium">{j.status}</span></div>
            <p className="text-xs text-muted-foreground">{summary(j).filter(Boolean).join(" · ")}</p>
          </div>
          {remote && j.canRead && <Button size="sm" variant="outline" disabled={busy} loading={busy && selected === j.id}
            aria-label={"Read log for " + j.id} onClick={() => read(undefined, j.id)}>Read log</Button>}
        </li>)}
      </ul>
    </>}
    {log && !queue && <LogSummary data={log} />}
  </section>
}
