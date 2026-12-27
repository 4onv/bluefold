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
import { RadioCard, RadioGroup } from "@/components/ui/radio-group"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { count, settingNames, shortModel, size } from "@/lib/words"
import { FilePick } from "@/parts/file"
import { ProblemNote, TaskLine } from "@/parts/state"
import { at, go } from "@/route"
import { CopyButton } from "@/components/ui/copy-button"
import { useNativeWindows } from "@/platform"
import { WindowsTraining } from "@/pages/windows"
import type { Handoff } from "@/pages/examples"
import { firstTool } from "@/pages/start"

type Chosen = Partial<Record<Part, { path: string; name: string }>>
type Checked = { rows: Partial<Record<Part, number>>; ignored: Partial<Record<Part, string[]>> }
const parts: { id: Part; name: string; what: string }[] = [
  { id: "train", name: "Training", what: "The model learns from these" },
  { id: "practice", name: "Practice", what: "For you to look at, as often as you like" },
  { id: "test", name: "Test", what: "Kept back for one last check" },
]
const kinds = ".jsonl,.json,.csv,.tsv,.ndjson"
const main = ["epochs", "learningRate", "batch", "loraR", "maxLength", "maxNewTokens"]
const plain = (value: Setting["default"]) => value === null ? "" : String(value)

function Part_({ title, text, children }: { title: string; text?: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-4 border-t border-border py-8 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <div><h2 className="text-base font-medium">{title}</h2>{text && <p className="mt-1 text-sm text-pretty text-muted-foreground">{text}</p>}</div>
      <div className="grid min-w-0 content-start gap-4">{children}</div>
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

export function NewRunPage({ project, runs, onChange, fromEval }: { project: string; runs: Run[]; onChange: () => void; fromEval?: Handoff }) {
  const windows = useNativeWindows()
  const [one, setOne] = useState(!fromEval)
  const { prefs } = usePreferences()
  const [method, setMethod] = useState<string>(fromEval?.method ?? prefs.trainingMethod)
  const [source, setSource] = useState<{ path: string; name: string } | null>(null)
  const [split, setSplit] = useState<Split | null>(null)
  const [three, setThree] = useState<Chosen>(fromEval ? { train: fromEval } : {})
  const [checked, setChecked] = useState<Checked | null>(null)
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
  const rows = (one ? split?.rows : checked?.rows)?.train
  const { data: listed } = useCall<Setting[]>(tool ? "settings" : null, { tool: tool?.id, method })
  const { data: fitting } = useCall<Setting[]>(tool && rows ? "settings" : null, { tool: tool?.id, method, rows })
  const settings = fitting ?? listed
  const chat = models?.filter(m => m.chatTemplate) ?? []
  const usual = chat.find(m => m.name === last?.model && m.revision === last?.revision) ?? chat[0]
  const model = base === "other" ? found : chat.find(m => `${m.name}@${m.revision}` === base) ?? usual ?? null
  const files: Partial<Files> | undefined = one ? split?.files : Object.fromEntries(Object.entries(three).map(([k, v]) => [k, v.path]))
  const ready = !!(files?.train && files.practice && (one || checked) && tool && model && settings)
  const missing = !files?.train || !files.practice ? "Choose your examples first" : !model ? "Choose a base model" : !tool ? "No tool here can do this" : null

  const cut = (file: { path: string; name: string }, how = method) => reading.run(async () => { setSource(file); setSplit(null); setSplit(await call<Split>("split", { project, file: file.path, method: how })) })
  const check = (next: Chosen, how = method) => reading.run(async () => {
    setChecked(null)
    if (next.train && next.practice) setChecked(await call<Checked>("check_files", { train: next.train.path, practice: next.practice.path, test: next.test?.path ?? null, method: how }))
  })
  function change(how: string) {
    setMethod(how)
    if (one && source) void cut(source, how)
    if (!one) void check(three, how)
  }
  const start = (go: boolean) => beginning.run(async () => {
    const values: Record<string, number | boolean> = {}
    for (const s of settings!) {
      const text = set[s.name]?.trim()
      if (!text || text === plain(s.default)) continue
      if (s.type === "yes_no") values[s.name] = text === "true"
      else if (Number.isFinite(Number(text))) values[s.name] = Number(text)
      else throw new Problem(`${settingNames[s.name] ?? s.name}: ${text} is not a number`, "bad_input", null, null)
    }
    setId((await call<{ id: string }>("begin", { project, files, tool: tool!.id, method, model: model!.name, revision: model!.revision, system, settings: values, note, on: computer?.name ?? null, go })).id)
  })
  const busy = !!task && !ended(task.state)
  const here = !!model && models?.some(m => m.name === model.name && m.revision === model.revision)
  const first = [tool && !computer && !tool.installed && can(tool) && !exportsJobs(tool) ? `installs ${tool.name} (about ${size(tool.needs ?? 0)})` : null, model && !here && !computer ? `downloads ${shortModel(model.name)} (${size((model as ModelInfo).left ?? model.size)})` : null].filter(Boolean)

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
      <Part_ title="Examples" text="Questions with the right answer. Your file is copied into the project on this computer, and never changed.">
        {fromEval && !one && three.train?.path === fromEval.path && <div className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
          <b className="font-medium">From Eval · {count(fromEval.rows, "example")}</b>
          <p className="mt-1 text-muted-foreground">Your {fromEval.method.toUpperCase()} file is ready. Choose a separate practice file. A final test file is optional.</p>
        </div>}
        <Field>
          <FieldLabel id="method">What your examples hold</FieldLabel>
          <SegmentedControl aria-labelledby="method" value={method} onValueChange={v => v && change(v)} className="w-fit">
            <SegmentedControlItem value="sft">A right answer</SegmentedControlItem>
            <SegmentedControlItem value="dpo">A better and a worse answer</SegmentedControlItem>
          </SegmentedControl>
          <FieldDescription>{method === "sft" ? "Supervised fine-tuning (SFT)" : "Direct preference optimization (DPO)"}</FieldDescription>
        </Field>
        {one ? (
          <>
            <FilePick project={project} label="File with examples" accept={kinds} going={reading.going} title="Drop one file here" text="JSON Lines, JSON, CSV or TSV. Reads OpenAI messages, ShareGPT, Alpaca, exports of Label Studio, Argilla and distilabel, and simple question and answer columns."
              chosen={split && source && <><FileText aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" /><span className="truncate">{source.name}</span><Badge variant="secondary">{split.format}</Badge></>}
              onPick={file => void reading.run(async () => { await cut(await file()) })} />
            {split && (
              <div className="grid gap-5 rounded-(--radius-panel) border border-border p-panel">
                <Rows rows={split.rows} />
                {windows && <dl className="grid gap-3 border-t border-border pt-4">
                  {parts.map(p => <div key={p.id}>
                    <dt className="text-xs text-muted-foreground">{p.name} file</dt>
                    <dd className="flex items-center gap-2"><span className="font-mono text-xs [overflow-wrap:anywhere]">{split.files[p.id]}</span><CopyButton size="icon-xs" value={split.files[p.id]} label={`Copy ${p.name.toLowerCase()} path`} /></dd>
                  </div>)}
                </dl>}
                <dl className="grid gap-3 border-t border-border pt-4 text-sm sm:grid-cols-2"><div className="min-w-0"><dt className="text-xs text-muted-foreground">First question</dt><dd className="mt-0.5 line-clamp-4 whitespace-pre-wrap [overflow-wrap:anywhere]">{split.example.question}</dd></div><div className="min-w-0"><dt className="text-xs text-muted-foreground">{method === "sft" ? "Right answer" : "Better answer"}</dt><dd className="mt-0.5 line-clamp-4 whitespace-pre-wrap [overflow-wrap:anywhere]">{split.example.right}</dd></div></dl>
                {split.notes.length > 0 && <ul className="grid gap-1 border-t border-border pt-4 text-sm text-muted-foreground">{split.notes.map(n => <li key={n}>{n}.</li>)}</ul>}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-3">
              {parts.map(p => (
                <FilePick key={p.id} project={project} small label={`${p.name} file`} accept={kinds} going={false} title={<>{p.name}{p.id === "test" && <span className="font-normal text-muted-foreground"> (optional)</span>}</>} text={p.what}
                  chosen={three[p.id] && <span className="min-w-0"><span className="block text-xs text-muted-foreground">{p.name}</span><span className="block truncate" title={three[p.id]!.path}>{three[p.id]!.name}</span></span>}
                  onPick={file => void reading.run(async () => { const next = { ...three, [p.id]: await file() }; setThree(next); await check(next) })} />
              ))}
            </div>
            {checked && <div className="rounded-(--radius-panel) border border-border p-panel"><Rows rows={checked.rows} />{Object.values(checked.ignored).some(x => x?.length) && <p className="mt-4 text-sm text-muted-foreground">Columns that are not used: {[...new Set(Object.values(checked.ignored).flat())].join(", ")}.</p>}</div>}
          </>
        )}
        <ProblemNote problem={reading.problem} />
        <button type="button" className="w-fit rounded-sm text-sm text-muted-foreground underline underline-offset-2 focus-ring hover:text-foreground" onClick={() => { setOne(!one); reading.clear() }}>{one ? "I have separate files for training, practice and test" : "Let Bluefold split one file"}</button>
      </Part_>

  )

  if (windows) return (
    <div>
      <PageHeader title="Prepare data" description="Split one file into training, practice and test sets or check files you already have. Bluefold saves new files in this project." className="pb-8" />
      {examples}
      <WindowsTraining />
    </div>
  )

  return (
    <div>
      <PageHeader title="New run" className="pb-8" />
      {examples}
      <Part_ title="Base model" text="The open model you start from. It is not changed: training makes a small addition to it.">
        <Field>
          <FieldLabel htmlFor="base">Model</FieldLabel>
          <Select value={base ?? (usual ? `${usual.name}@${usual.revision}` : "other")} onValueChange={setBase}>
            <SelectTrigger id="base" className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>{chat.map(m => <SelectItem key={m.name + m.revision} value={`${m.name}@${m.revision}`}>{m.name} <span className="text-muted-foreground">{size(m.size)}</span></SelectItem>)}<SelectItem value="other">Another one from Hugging Face</SelectItem></SelectContent>
          </Select>
          {base !== "other" && model && <FieldDescription>Training it takes about {size((model as Model).trainingMemory)} of memory.</FieldDescription>}
        </Field>
        {(base === "other" || !usual && models) && (
          <form className="grid gap-3" onSubmit={e => { e.preventDefault(); void looking.run(async () => { setBase("other"); setFound(null); setFound(await call<ModelInfo>("model_info", { name: name.trim() })) }) }}>
            <Field>
              <FieldLabel htmlFor="hub">Name on Hugging Face</FieldLabel>
              <div className="flex gap-2"><Input id="hub" autoComplete="off" spellCheck={false} value={name} onChange={e => { setName(e.target.value); setFound(null) }} placeholder="Qwen/Qwen3-0.6B" /><Button type="submit" variant="outline" className="h-field" loading={looking.going} disabled={!name.trim()}><Search aria-hidden="true" />Look it up</Button></div>
              {found && <FieldDescription>{size(found.size)} to download, about {size(found.trainingMemory)} of memory to train. Licence: {found.license ?? "not stated"}.{found.needsPermission && " Its owner has to let you in first."} <a href={found.link} target="_blank" rel="noreferrer" className="underline underline-offset-2">Its page</a></FieldDescription>}
            </Field>
            <ProblemNote problem={looking.problem} />
          </form>
        )}
        <Field>
          <FieldLabel htmlFor="system">System prompt</FieldLabel>
          <Textarea id="system" rows={3} value={system} onChange={e => setSystem(e.target.value)} placeholder="Reply with one word, the team for this message." />
          <FieldDescription>Optional. It stands before every question, in training and in answers. Leave it empty if your rows have one of their own.</FieldDescription>
        </Field>
      </Part_>

      <Part_ title="Where and with what" text={<>Only tools Bluefold can prepare are listed. <a className="underline underline-offset-2" href={at("tools")}>All tools</a></>}>
        {(computers?.length ?? 0) > 0 && (
          <RadioGroup aria-label="Computer" value={on} onValueChange={setOn} className="grid gap-3 sm:grid-cols-2">
            <RadioCard value="here" label="This computer" description="Nothing leaves it" />
            {computers!.map(c => <RadioCard key={c.name} value={c.name} disabled={!!c.trouble} label={c.name} description={c.trouble ?? (c.cards.length ? c.cards.map(x => x.name).join(", ") : c.system)} />)}
          </RadioGroup>
        )}
        <RadioGroup aria-label="Tool" value={tool?.id ?? ""} onValueChange={setPicked} className="grid gap-3 sm:grid-cols-2">
          {usable.map(t => <RadioCard key={t.id} value={t.id} disabled={!can(t)} label={<span className="flex flex-wrap items-center gap-2">{t.name}<span className="font-normal text-muted-foreground tabular-nums">{t.version}</span></span>} description={why(t) ?? (t.installed || computer ? t.what : `${t.what} Needs ${size(t.needs ?? 0)}.`)} />)}
        </RadioGroup>
        {computers?.length === 0 && <p className="text-sm text-muted-foreground">Have a computer with an NVIDIA card? <a className="underline underline-offset-2" href={at("computers")}>Connect it with SSH</a></p>}
      </Part_>

      <Part_ title="Settings" text="Empty fields keep the value shown in grey. Start with these, and let the numbers tell you what to change.">
        {settings && <div className="grid gap-x-4 gap-y-5 sm:grid-cols-2">{main.map(n => settings.find(s => s.name === n)).filter(s => !!s).map(field)}</div>}
        {settings && (
          <Collapsible>
            <CollapsibleTrigger asChild><Button variant="ghost" size="sm" className="group -ml-2">More settings<ChevronDown aria-hidden="true" className="transition-transform group-data-[state=open]:rotate-180" /></Button></CollapsibleTrigger>
            <CollapsibleContent><div className="grid gap-x-4 gap-y-5 p-1 pt-4 sm:grid-cols-2">{settings.filter(s => !main.includes(s.name)).map(field)}</div></CollapsibleContent>
          </Collapsible>
        )}
        <Field>
          <FieldLabel htmlFor="note">Note to yourself</FieldLabel>
          <Input id="note" value={note} onChange={e => setNote(e.target.value)} placeholder="What you want to find out with this run" />
        </Field>
      </Part_>

      <div className="grid gap-4 border-t border-border pt-6">
        <ProblemNote problem={beginning.problem ?? (task?.state === "failed" ? { message: task.reason, detail: task.detail, link: task.link } : null)} />
        {busy ? <TaskLine task={task} onCancel={() => setId(null)} className="rounded-(--radius-panel) border border-border p-panel" /> : (
          <div className="flex flex-wrap items-center gap-3">
            <Button size="lg" loading={beginning.going} disabled={!ready} onClick={() => start(true)}>{exportsJobs(tool) && !computer ? "Make the job" : "Start training"}</Button>
            {!exportsJobs(tool) && <Button size="lg" variant="ghost" disabled={!ready || beginning.going} onClick={() => start(false)}>Make it, start later</Button>}
            <span className="text-sm text-muted-foreground">{missing ?? (first.length ? `First ${first.join(" and ")}. That needs internet.` : files?.test || split ? `${count(rows ?? 0, "row")}, ${shortModel(model?.name ?? null)}` : "Without test questions nothing can show later whether it really is better.")}</span>
          </div>
        )}
      </div>
    </div>
  )
}
