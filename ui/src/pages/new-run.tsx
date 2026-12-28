import { usePreferences } from "@/parts/preferences"
import { useEffect, useState, type ReactNode } from "react"
import { ChevronDown, FileText, Search } from "lucide-react"
import { call, ended, exportsJobs, Problem, useAction, useCall, useTask, type Computer, type Files, type Model, type ModelInfo, type Part, type Run, type Setting, type Split, type Tool } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { PageHeader } from "@/components/ui/page-header"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { count, settingNames, shortModel, size } from "@/lib/words"
import { TrainingAudit, type DataAudit } from "@/parts/training-audit"
import { FilePick } from "@/parts/file"
import { ProblemNote, TaskLine } from "@/parts/state"
import { at, go } from "@/route"
import { CopyButton } from "@/components/ui/copy-button"
import { useNativeWindows } from "@/platform"
import { WindowsTraining } from "@/pages/windows"
import type { Handoff } from "@/pages/examples"
import { firstTool } from "@/pages/start"

type Chosen = Partial<Record<Part, { path: string; name: string }>>
const parts: { id: Part; name: string; what: string }[] = [
  { id: "train", name: "Training", what: "Fit the model" },
  { id: "practice", name: "Practice", what: "Compare runs" },
  { id: "test", name: "Test", what: "Check the final result" },
]
const kinds = ".jsonl,.json,.csv,.tsv,.ndjson"
const main = ["epochs", "learningRate", "batch", "loraR", "maxLength", "maxNewTokens"]
const plain = (value: Setting["default"]) => value === null ? "" : String(value)

function Part_({ title, text, children }: { title: string; text?: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-x-8 gap-y-3 border-t border-border py-4 lg:grid-cols-[13rem_minmax(0,1fr)]">
      <div><h2 className="text-sm font-semibold">{title}</h2>{text && <p className="mt-1 text-xm text-pretty text-muted-foreground">{text}</p>}</div>
      <div className="grid min-w-0 content-start gap-3">{children}</div>
    </section>
  )
}

/** How many rows go where, as one bar and three numbers. */
function Rows({ rows }: { rows: Partial<Record<Part, number>> }) {
  const all = parts.reduce((sum, p) => sum + (rows[p.id] ?? 0), 0)
  const look: Record<Part, string> = { train: "bg-foreground", practice: "bg-gray-alpha-450", test: "border border-gray-alpha-450" }
  return (
    <div>
      <div aria-hidden="true" className="flex h-2.5 gap-0.5 overflow-hidden rounded-full">{parts.filter(p => rows[p.id]).map(p => <i key={p.id} className={"h-full first:rounded-l-full last:rounded-r-full " + look[p.id]} style={{ width: `${rows[p.id]! / all * 100}%` }} />)}</div>
      <dl className="mt-3 grid gap-3 sm:grid-cols-3">{parts.map(p => <div key={p.id}><dt className="flex items-center gap-1.5 text-sm"><i aria-hidden="true" className={"size-2.5 rounded-[3px] " + look[p.id]} />{p.name}<b className="font-medium tabular-nums">{(rows[p.id] ?? 0).toLocaleString("en")}</b></dt><dd className="text-xs text-pretty text-muted-foreground">{p.what}</dd></div>)}</dl>
    </div>
  )
}

export default function NewRunPage({ project, runs, onChange, fromEval }: { project: string; runs: Run[]; onChange: () => void; fromEval?: Handoff }) {
  const windows = useNativeWindows()
  const [one, setOne] = useState(!fromEval)
  const { prefs } = usePreferences()
  const [method, setMethod] = useState<string>(fromEval?.method ?? prefs.trainingMethod)
  const [source, setSource] = useState<{ path: string; name: string } | null>(null)
  const [split, setSplit] = useState<Split | null>(null)
  const [three, setThree] = useState<Chosen>(fromEval ? { train: fromEval } : {})
  const reading = useAction()

  const { data: tools } = useCall<Tool[]>(windows ? null : "tools")
  const { data: models } = useCall<Model[]>(windows ? null : "models")
  const { data: computers } = useCall<Computer[]>(windows ? null : "computers")
  const [on, setOn] = useState("here")
  const [picked, setPicked] = useState<string | null>(null)
  const [base, setBase] = useState<string | null>(null)
  const [name, setName] = useState("")
  const [found, setFound] = useState<ModelInfo | null>(null)
  const looking = useAction()

  const last = [...runs].reverse().find(r => r.origin === "made here")
  const [system, setSystem] = useState("")
  const [note, setNote] = useState(fromEval ? "From Eval · " + fromEval.name : "")
  const [set, setSet] = useState<Record<string, string>>({})
  const beginning = useAction()
  const [id, setId] = useState<string | null>(null)
  const { data: task } = useTask<{ run: string }>(id)
  const made = task?.state === "done" ? task.result?.run : undefined
  useEffect(() => { if (made) { onChange(); go("runs", made) } }, [made, onChange])

  const computer = computers?.find(c => c.name === on)
  const usable = tools?.filter(t => t.kind === "train" && (t.installable || exportsJobs(t)) && t.methods.includes(method)).sort((a, b) => Number(b.installed) - Number(a.installed) || Number(!!b.tested) - Number(!!a.tested)) ?? []
  const why = (t: Tool) => computer
    ? t.id === "mlx-lm" ? "MLX-LM runs on this computer only" : exportsJobs(t) && !computer.cards.length ? `${computer.name} has no NVIDIA card` : null
    : exportsJobs(t) ? "Makes the job files. To train with them, connect a computer with an NVIDIA card" : t.runs[method]?.why ?? null
  const can = (t: Tool) => computer ? !why(t) : exportsJobs(t) || !!t.runs[method]?.canRun
  const tool = usable.find(t => t.id === picked && can(t)) ?? (computer ? usable.find(can) : method === "sft" ? firstTool(tools) : usable.find(t => t.runs[method]?.canRun))
  const files: Partial<Files> | undefined = one ? split?.files : Object.fromEntries(Object.entries(three).map(([k, v]) => [k, v.path]))
  const canCheck = files?.train && files.practice && !reading.going
  const audit = useCall<DataAudit>(canCheck ? "training_data_audit" : null, { ...files, method })
  const rows = audit.data?.rows.train
  const { data: listed } = useCall<Setting[]>(tool ? "settings" : null, { tool: tool?.id, method })
  const { data: fitting } = useCall<Setting[]>(tool && rows ? "settings" : null, { tool: tool?.id, method, rows })
  const settings = fitting ?? listed
  const changed = settings?.filter(s => set[s.name]?.trim() && set[s.name].trim() !== plain(s.default)) ?? []
  const chat = models?.filter(m => m.chatTemplate) ?? []
  const usual = chat.find(m => m.name === last?.model && m.revision === last?.revision) ?? chat[0]
  const model = base === "other" ? found : chat.find(m => `${m.name}@${m.revision}` === base) ?? usual ?? null
  const ready = !looking.going && !!(canCheck && audit.data?.ready && tool && model && settings)
  const missing = !files?.train ? "Choose a training file" : !files.practice ? "Choose a practice file" : !audit.data?.ready ? "Check your files" : !model ? "Choose a base model" : !tool ? "Select a compatible tool" : null

  const cut = (file: { path: string; name: string }, how = method) => reading.run(async () => { setSource(file); setSplit(null); setSplit(await call<Split>("split", { project, file: file.path, method: how })) })
  function change(how: string) {
    setMethod(how)
    if (one && source) void cut(source, how)
    if (!one) setSplit(null)
  }
  const start = (go: boolean) => beginning.run(async () => {
    if (!ready || !audit.data?.stamp) return
    const values: Record<string, number | boolean> = {}
    for (const s of settings!) {
      const text = set[s.name]?.trim()
      if (!text || text === plain(s.default)) continue
      if (s.type === "yes_no") values[s.name] = text === "true"
      else if (Number.isFinite(Number(text))) values[s.name] = Number(text)
      else throw new Problem(`${settingNames[s.name] ?? s.name}: ${text} is not a number`, "bad_input", null, null)
    }
    setId((await call<{ id: string }>("begin", { project, files, audit_stamp: audit.data.stamp, tool: tool!.id, method, model: model!.name, revision: model!.revision, system, settings: values, note, on: computer?.name ?? null, go })).id)
  })
  const busy = !!task && !ended(task.state)
  const here = !!model && models?.some(m => m.name === model.name && m.revision === model.revision)
  const first = [tool && !computer && !tool.installed && can(tool) && !exportsJobs(tool) ? `installs ${tool.name} (about ${size(tool.needs ?? 0)})` : null, model && !here && !computer ? `downloads ${shortModel(model.name)} (${size((model as ModelInfo).left ?? model.size)})` : null].filter(Boolean)

  const review = [
    [method.toUpperCase(), rows ? count(rows, "training row") : "Choose data"],
    ["Model", model ? shortModel(model.name) : "Choose model"],
    ["Tool", tool?.name || "Choose tool"],
    ["Destination", computer?.name ?? (exportsJobs(tool) ? "Job files" : "This computer")],
  ]

  const field = (s: Setting) => (
    <Field key={s.name}>
      <FieldLabel htmlFor={s.name}>{settingNames[s.name] ?? s.name}</FieldLabel>
      {s.type === "yes_no"
        ? <Select value={set[s.name] ?? plain(s.default)} onValueChange={v => setSet({ ...set, [s.name]: v })}><SelectTrigger id={s.name} className="w-full"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="true">Yes</SelectItem><SelectItem value="false">No</SelectItem></SelectContent></Select>
        : <Input id={s.name} inputMode="decimal" autoComplete="off" value={set[s.name] ?? ""} placeholder={plain(s.usual ?? s.default) || (s.name === "timeLimitMinutes" ? "no limit" : "worked out")} onChange={e => setSet({ ...set, [s.name]: e.target.value })} />}
      <FieldDescription className="text-pretty">{s.text}</FieldDescription>
    </Field>
  )

  const examples = (
      <Part_ title="Examples" text="Bluefold saves a local copy. Your originals stay unchanged.">
        {fromEval && !one && three.train?.path === fromEval.path && <div className="text-sm">
          <b className="font-medium">From Eval · {count(fromEval.rows, "example")}</b>
          <p className="mt-1 text-muted-foreground">Your {fromEval.method.toUpperCase()} file is ready. Choose a separate practice file. A final test file is optional.</p>
        </div>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <SegmentedControl aria-label="Answer format" disabled={reading.going} value={method} onValueChange={v => v && change(v)} className="h-auto min-h-control-md">
            <SegmentedControlItem className="whitespace-normal" value="sft">A right answer</SegmentedControlItem>
            <SegmentedControlItem className="whitespace-normal" value="dpo">A better and a worse answer</SegmentedControlItem>
          </SegmentedControl>
          <FieldDescription>{method === "sft" ? "Supervised fine-tuning (SFT)" : "Direct preference optimization (DPO)"}</FieldDescription>
        </div>
        {one ? (
          <>
            <div className="min-w-0 [&_[data-slot=dropzone]]:min-h-0 [&_[data-slot=dropzone]]:gap-2">
              <FilePick project={project} label="File with examples" accept={kinds} going={reading.going} title="Drop a file to split it into training, practice and test sets" text="JSONL, JSON, CSV or TSV"
                chosen={split && source && <><FileText aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" /><span className="truncate">{source.name}</span><Badge variant="secondary">{split.format}</Badge></>}
                onPick={file => void reading.run(async () => { await cut(await file()) })} />
            </div>
            {split && (
              <div className="grid gap-3">
                <Rows rows={split.rows} />
                {windows && <dl className="grid gap-3 border-t border-border pt-4">
                  {parts.map(p => <div key={p.id}>
                    <dt className="text-xs text-muted-foreground">{p.name} file</dt>
                    <dd className="flex items-center gap-2"><span className="font-mono text-xs [overflow-wrap:anywhere]">{split.files[p.id]}</span><CopyButton size="icon-xs" value={split.files[p.id]} label={`Copy ${p.name.toLowerCase()} path`} /></dd>
                  </div>)}
                </dl>}
                <dl className="grid gap-3 text-sm sm:grid-cols-2"><div className="min-w-0"><dt className="text-xs text-muted-foreground">First question</dt><dd className="mt-0.5 line-clamp-4 whitespace-pre-wrap [overflow-wrap:anywhere]">{split.example.question}</dd></div><div className="min-w-0"><dt className="text-xs text-muted-foreground">{method === "sft" ? "Right answer" : "Better answer"}</dt><dd className="mt-0.5 line-clamp-4 whitespace-pre-wrap [overflow-wrap:anywhere]">{split.example.right}</dd></div></dl>
                {split.notes.length > 0 && <ul className="grid gap-1 border-t border-border pt-4 text-sm text-muted-foreground">{split.notes.map(n => <li key={n}>{n}.</li>)}</ul>}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-3">
              {parts.map(p => (
                <FilePick key={p.id} project={project} small label={`${p.name} file`} accept=".jsonl,.ndjson,.csv" going={reading.going} title={<>{p.name}{p.id === "test" && <span className="font-normal text-muted-foreground"> (optional)</span>}</>} text={p.what}
                  chosen={three[p.id] && <span className="min-w-0"><span className="block text-xs text-muted-foreground">{p.name}</span><span className="block truncate" title={three[p.id]!.path}>{three[p.id]!.name}</span></span>}
                  onPick={file => void reading.run(async () => { const picked = await file(); setThree(old => ({ ...old, [p.id]: picked })) })} />
              ))}
            </div>
            {audit.data && <Rows rows={audit.data.rows} />}
          </>
        )}
        {canCheck && !audit.data && !audit.problem && <p role="status" className="text-xm text-muted-foreground">Checking data…</p>}
        {audit.data && <TrainingAudit data={audit.data} refresh={audit.reload} />}
        {audit.problem && <><ProblemNote problem={audit.problem} /><Button size="sm" variant="outline" onClick={audit.reload}>Check again</Button></>}
        <ProblemNote problem={reading.problem} />
        <div className="flex flex-wrap items-start justify-between gap-2 text-xm text-muted-foreground">
          <button type="button" className="rounded-sm underline underline-offset-2 focus-ring hover:text-foreground" disabled={reading.going} onClick={() => { setOne(!one); reading.clear() }}>{one ? "Use separate files" : "Split one file"}</button>
          {!one && three.test && <Button size="xs" variant="ghost" disabled={reading.going} onClick={() => setThree({ train: three.train, practice: three.practice })}>Remove test file</Button>}
          {one && !split && <details className="max-w-sm">
            <summary className="cursor-pointer">Supported formats</summary>
            <p className="mt-1">OpenAI messages, ShareGPT, Alpaca, Label Studio, Argilla, distilabel and question–answer columns.</p>
          </details>}
        </div>
      </Part_>

  )

  if (windows) return (
    <div>
      <PageHeader title="Prepare data" description="Split one dataset or check separate training, practice and test files." className="pb-4" />
      {examples}
      <WindowsTraining />
    </div>
  )

  return (
    <div className="mx-auto max-w-workspace">
      <PageHeader title="New run" className="pb-4" actions={<Button variant="ghost" size="sm" asChild><a href={at("runs")}>Back to runs</a></Button>} />
      {examples}
      <Part_ title="Base model" text="Training creates a separate adapter and keeps the original model intact.">
        {chat.length > 0 && <Field>
          <FieldLabel htmlFor="base">Model</FieldLabel>
          <Select value={base ?? (usual ? `${usual.name}@${usual.revision}` : "other")} onValueChange={setBase}>
            <SelectTrigger id="base" className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>{chat.map(m => <SelectItem key={m.name + m.revision} value={`${m.name}@${m.revision}`}>{m.name} <span className="text-muted-foreground">{size(m.size)}</span></SelectItem>)}<SelectItem value="other">Another model from Hugging Face</SelectItem></SelectContent>
          </Select>
          {base !== "other" && model && <FieldDescription>Training needs about {size((model as Model).trainingMemory)} of memory.</FieldDescription>}
        </Field>}
        {(base === "other" || !usual && models) && (
          <form className="grid gap-3" onSubmit={e => { e.preventDefault(); void looking.run(async () => { setBase("other"); setFound(null); setFound(await call<ModelInfo>("model_info", { name: name.trim() })) }) }}>
            <Field>
              <FieldLabel htmlFor="hub">Name on Hugging Face</FieldLabel>
              <div className="flex gap-2"><Input id="hub" disabled={looking.going} autoComplete="off" spellCheck={false} value={name} onChange={e => { setName(e.target.value); setFound(null) }} placeholder="Qwen/Qwen3-0.6B" /><Button type="submit" variant="outline" className="h-field" loading={looking.going} disabled={!name.trim()}><Search aria-hidden="true" />Look it up</Button></div>
              {found && <FieldDescription>{size(found.size)} to download, about {size(found.trainingMemory)} of memory to train. License · {found.license ?? "not stated"}.{found.needsPermission && " Request access before training."} <a href={found.link} target="_blank" rel="noreferrer" className="underline underline-offset-2">Model page</a></FieldDescription>}
            </Field>
            <ProblemNote problem={looking.problem} />
          </form>
        )}
        <details>
          <summary className="w-fit cursor-pointer text-xm">System prompt <span className="text-muted-foreground">· {system.trim() ? "Custom" : "Optional"}</span></summary>
          <Field className="mt-2">
            <Textarea aria-label="System prompt" rows={2} value={system} onChange={e => setSystem(e.target.value)} placeholder="Reply with one word, the team for this message." />
            <FieldDescription>Applies to every question during training and evaluation. Leave blank if your examples include a system prompt.</FieldDescription>
          </Field>
        </details>
      </Part_>

      <Part_ title="Training" text={<a className="underline underline-offset-2" href={at("tools")}>All tools</a>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field>
            <FieldLabel htmlFor={computers?.length ? "computer" : undefined}>Computer</FieldLabel>
            {computers?.length ? <Select value={on} onValueChange={setOn}>
              <SelectTrigger id="computer"><SelectValue>{computer?.name ?? "This computer"}</SelectValue></SelectTrigger>
              <SelectContent position="popper" align="start">
                <SelectItem value="here">This computer</SelectItem>
                {computers.map(c => <SelectItem key={c.name} value={c.name} disabled={!!c.trouble} className="h-auto max-w-[85vw]">
                  <span className="grid [overflow-wrap:anywhere]">{c.name}<span className="text-xs text-muted-foreground">{c.trouble ?? (c.cards.length ? c.cards.map(x => x.name).join(", ") : c.system)}</span></span>
                </SelectItem>)}
              </SelectContent>
            </Select> : <div className="flex min-h-field flex-wrap items-center gap-x-3 text-sm">This computer <a className="text-xs text-muted-foreground underline underline-offset-2" href={at("computers")}>Connect via SSH</a></div>}
          </Field>
          <Field>
            <FieldLabel htmlFor="tool">Training tool</FieldLabel>
            <Select value={tool?.id ?? ""} onValueChange={setPicked}>
              <SelectTrigger id="tool"><SelectValue placeholder="Choose a tool">{tool && <>{tool.name}<span className="font-normal text-muted-foreground">{tool.version}</span></>}</SelectValue></SelectTrigger>
              <SelectContent position="popper" align="end">
                {usable.map(t => <SelectItem key={t.id} value={t.id} disabled={!can(t)} textValue={t.name} className="h-auto max-w-[min(25rem,85vw)]">
                  <span className="grid">
                    <span>{t.name} <span className="text-muted-foreground">{t.version}</span></span>
                    <span className="text-xs text-muted-foreground">{why(t) ?? (t.installed || computer ? t.what : `${t.what} Needs ${size(t.needs ?? 0)}.`)}</span>
                  </span>
                </SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
        </div>
        {computer && <p className="text-xm text-muted-foreground [overflow-wrap:anywhere]">Starting training sends the job, training data and practice questions to {computer.name} over SSH. Test questions stay here until you release them.</p>}
        {tool && why(tool) && <p className="text-xm text-muted-foreground">{why(tool)}</p>}
        {settings && <details>
          <summary className="w-fit cursor-pointer text-xm">Training settings <span className="text-muted-foreground">· {changed.length ? `${changed.length} changed` : "Defaults"}</span></summary>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">Leave a field blank to use the value shown.</p>
            {Object.keys(set).length > 0 && <Button type="button" size="xs" variant="outline" onClick={() => setSet({})}>Reset settings</Button>}
          </div>
          <div className="my-3 grid gap-4 sm:grid-cols-2">{main.map(n => settings.find(s => s.name === n)).filter(s => !!s).map(field)}</div>
          <Collapsible>
            <CollapsibleTrigger asChild><Button variant="ghost" size="sm" className="group -ml-2">More settings<ChevronDown aria-hidden="true" className="transition-transform group-data-[state=open]:rotate-180" /></Button></CollapsibleTrigger>
            <CollapsibleContent><div className="grid gap-4 p-1 pt-4 sm:grid-cols-2">{settings.filter(s => !main.includes(s.name)).map(field)}</div></CollapsibleContent>
          </Collapsible>
        </details>}
        <Field orientation="horizontal">
          <FieldLabel htmlFor="note">Note</FieldLabel>
          <Input id="note" value={note} onChange={e => setNote(e.target.value)} placeholder="What are you testing? (optional)" />
        </Field>
      </Part_>

      <div className="grid gap-3 border-t border-border pt-4">
        <dl aria-label="Run configuration" className="grid min-w-0 grid-cols-2 gap-3 text-xm sm:grid-cols-4">
          {review.map(([label, value]) => <div key={label} className="min-w-0">
            <dt className="text-xs text-muted-foreground">{label}</dt><dd className="truncate font-medium" title={value}>{value}</dd>
          </div>)}
        </dl>
        {changed.length > 0 && <div aria-label="Changed settings" className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {changed.map(s => <span key={s.name} className="[overflow-wrap:anywhere]"><span className="text-muted-foreground">{settingNames[s.name] ?? s.name}</span> {plain(s.default) || "Auto"} → {set[s.name]}</span>)}
        </div>}
        <ProblemNote problem={beginning.problem ?? (task?.state === "failed" ? { message: task.reason, detail: task.detail, link: task.link } : null)} />
        {busy ? <TaskLine task={task} onCancel={() => setId(null)} className="rounded-(--radius-panel) border border-border p-panel" /> : (
          <div className="flex flex-wrap items-center gap-3">
            <Button loading={beginning.going} disabled={!ready} onClick={() => start(true)}>{exportsJobs(tool) && !computer ? "Make the job" : "Start training"}</Button>
            {!exportsJobs(tool) && <Button variant="ghost" disabled={!ready || beginning.going} onClick={() => start(false)}>Prepare for later</Button>}
            <span className="min-w-0 flex-1 basis-64 text-xm text-muted-foreground [overflow-wrap:anywhere]">{missing ?? (first.length ? `Requires internet. Bluefold ${first.join(" and ")}.` : `${count(rows ?? 0, "row")} · ${shortModel(model?.name ?? null)}`)}{!one && audit.data?.ready && !files?.test && " No test file for final verification."}</span>
          </div>
        )}
      </div>
    </div>
  )
}
