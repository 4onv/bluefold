import { useEffect, useState } from "react"
import { Download, FolderPlus, Search } from "lucide-react"
import { call, ended, useAction, useCall, type Model, type ModelInfo, type Task } from "@/api"
import { Button } from "@/components/ui/button"
import { CopyButton } from "@/components/ui/copy-button"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { PageHeader } from "@/components/ui/page-header"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { size } from "@/lib/words"
import { Panel, ProblemNote, TaskLine } from "@/parts/state"

const places: Record<string, string> = { downloaded: "Downloaded here", cache: "Hugging Face cache", folder: "Your folder" }

export function ModelsPage() {
  const { data: models, reload } = useCall<Model[]>("models")
  const { data: tasks, reload: again } = useCall<Task[]>("tasks", { kind: "download" }, all => all?.some(t => !ended(t.state)) ? 700 : undefined)
  const [name, setName] = useState("")
  const [found, setFound] = useState<ModelInfo | null>(null)
  const [folder, setFolder] = useState("")
  const look = useAction(), add = useAction()
  const done = tasks?.filter(t => ended(t.state)).length ?? 0
  useEffect(() => { if (done) reload() }, [done, reload])
  const live = tasks?.filter(t => !ended(t.state)) ?? []
  const failed = tasks?.find(t => t.state === "failed" && t.about.model === found?.name)

  return (
    <div className="grid gap-8">
      <PageHeader title="Models" description="Open models on this computer. Bluefold finds the ones other programs have already downloaded from Hugging Face, and uses them where they are." />
      {live.map(t => <TaskLine key={t.id} task={t} onCancel={again} className="rounded-(--radius-panel) border border-border p-panel" />)}
      {models && models.length > 0 && (
        <div className="min-w-0 rounded-(--radius-panel) border border-border">
          <Table>
            <TableHeader><TableRow><TableHead className="pl-5">Model</TableHead><TableHead className="text-right">Size</TableHead><TableHead className="text-right">Memory to train</TableHead><TableHead>Where</TableHead><TableHead className="pr-5"><span className="sr-only">Folder</span></TableHead></TableRow></TableHeader>
            <TableBody>{models.map(m => (
              <TableRow key={m.name + m.revision}>
                <TableCell className="max-w-80 pl-5 whitespace-normal"><span className="font-medium [overflow-wrap:anywhere]">{m.name}</span><span className="block font-mono text-xs text-muted-foreground">{m.revision.slice(0, 12)}</span></TableCell>
                <TableCell className="text-right tabular-nums">{size(m.size)}</TableCell>
                <TableCell className="text-right tabular-nums">{m.chatTemplate ? size(m.trainingMemory) : <span className="text-muted-foreground">no chat template</span>}</TableCell>
                <TableCell className="text-muted-foreground">{places[m.from] ?? m.from}</TableCell>
                <TableCell className="pr-5 text-right"><CopyButton value={m.folder} label="Copy the folder" /></TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        </div>
      )}
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Panel title="Download a model" description="From Hugging Face, by its name. Every file is checked after the download.">
          <form className="grid gap-4" onSubmit={e => { e.preventDefault(); void look.run(async () => { setFound(null); setFound(await call<ModelInfo>("model_info", { name: name.trim() })) }) }}>
            <Field><FieldLabel htmlFor="name">Name</FieldLabel><div className="flex gap-2"><Input id="name" autoComplete="off" spellCheck={false} value={name} onChange={e => { setName(e.target.value); setFound(null) }} placeholder="Qwen/Qwen3-0.6B" /><Button type="submit" variant="outline" className="h-field" loading={look.going && !found} disabled={!name.trim()}><Search aria-hidden="true" />Look it up</Button></div></Field>
            {found && (
              <div className="grid gap-3 rounded-xl border border-border p-4 text-sm">
                <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1"><dt className="text-muted-foreground">Download</dt><dd className="tabular-nums">{found.ready ? "It is here already" : size(found.left)}</dd><dt className="text-muted-foreground">Memory to train</dt><dd className="tabular-nums">about {size(found.trainingMemory)}</dd><dt className="text-muted-foreground">Licence</dt><dd>{found.license ?? "not stated"}</dd></dl>
                {found.needsPermission && <p className="text-pretty">Its owner has to let you in first. Ask on <a href={found.link} target="_blank" rel="noreferrer" className="underline underline-offset-2">its page</a>, and sign in to Hugging Face on this computer.</p>}
                {!found.ready && <Button type="button" className="w-fit" loading={look.going} onClick={() => look.run(async () => { await call("download", { name: found.name, revision: found.revision }); again() })}><Download aria-hidden="true" />Download</Button>}
              </div>
            )}
            <ProblemNote problem={look.problem ?? (failed && !live.length ? { message: failed.reason, detail: failed.detail, link: failed.link } : null)} />
          </form>
        </Panel>
        <Panel title="Use a folder" description="A model you already have, in the Hugging Face format with safetensors files. It is used where it is.">
          <form className="grid gap-4" onSubmit={e => { e.preventDefault(); void add.run(async () => { await call("add_model", { folder: folder.trim() }); setFolder(""); reload() }) }}>
            <Field><FieldLabel htmlFor="folder">Folder</FieldLabel><div className="flex gap-2"><Input id="folder" autoComplete="off" spellCheck={false} value={folder} onChange={e => setFolder(e.target.value)} placeholder="~/models/my-model" /><Button type="submit" variant="outline" className="h-field" loading={add.going} disabled={!folder.trim()}><FolderPlus aria-hidden="true" />Add</Button></div><FieldDescription>The full path, or one that starts with ~</FieldDescription></Field>
            <ProblemNote problem={add.problem} />
          </form>
        </Panel>
      </div>
    </div>
  )
}
