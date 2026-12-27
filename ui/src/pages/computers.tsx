import { useState } from "react"
import { Plus, RotateCw, Trash2 } from "lucide-react"
import { call, useAction, useCall, type Computer } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { PageHeader } from "@/components/ui/page-header"
import { ago, size } from "@/lib/words"
import { Panel, ProblemNote } from "@/parts/state"
import { at } from "@/route"

function Row({ c, onChange }: { c: Computer; onChange: () => void }) {
  const act = useAction()
  return (
    <li className="grid gap-x-6 gap-y-3 py-4 sm:grid-cols-[minmax(0,1fr)_auto]">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2"><h2 className="text-sm font-medium">{c.name}</h2><span className="font-mono text-xs text-muted-foreground">{c.host}</span>{c.trouble ? <Badge variant="warning">Not ready</Badge> : <Badge variant="success">Ready</Badge>}</div>
        <p className="mt-1 text-sm text-pretty">{c.cards.length ? c.cards.map(x => `${x.name}, ${size(x.memory * 1048576)}`).join("; ") : "No NVIDIA card found"}</p>
        <p className="mt-0.5 text-xs text-muted-foreground">{[c.system, c.free && `${size(c.free)} free`, `seen ${ago(c.seenAt)}`].filter(Boolean).join(", ")}</p>
        {c.trouble && <p className="mt-1.5 max-w-[72ch] text-sm text-pretty text-warning">{c.trouble}. {c.link && <a href={c.link} target="_blank" rel="noreferrer" className="underline underline-offset-2">How to do that</a>}</p>}
        <ProblemNote problem={act.problem} className="mt-3" />
      </div>
      <div className="flex items-start gap-2">
        <Button size="sm" variant="outline" loading={act.going} onClick={() => act.run(async () => { await call("look_at_computer", { name: c.name }); onChange() })}><RotateCw aria-hidden="true" />Look again</Button>
        <Button size="icon-sm" variant="ghost" aria-label={`Forget ${c.name}`} disabled={act.going} onClick={() => act.run(async () => { await call("forget_computer", { name: c.name }); onChange() })}><Trash2 aria-hidden="true" /></Button>
      </div>
    </li>
  )
}

export function ComputersPage() {
  const { data: computers, reload } = useCall<Computer[]>("computers")
  const [name, setName] = useState("")
  const [host, setHost] = useState("")
  const act = useAction()
  return (
    <div className="grid gap-8">
      <PageHeader title="Computers" description={<>Train over SSH on a GPU machine you own or rent. To use a remote model for inference, <a href={at("agents")} className="underline underline-offset-2 focus-ring">add a model server in Agents</a>.</>} />
      {(computers?.length ?? 0) > 0 && <ul className="divide-y divide-border border-y border-border">{computers!.map(c => <Row key={c.name} c={c} onChange={reload} />)}</ul>}
      <Panel title="Connect one" description="Bluefold uses the ssh on this computer, with your own keys and settings. It never asks for a password. If this works in a terminal, it works here: ssh user@computer">
        <form className="grid gap-4" onSubmit={e => { e.preventDefault(); void act.run(async () => { await call("add_computer", { name: name.trim(), host: host.trim() }); setName(""); setHost(""); reload() }) }}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field><FieldLabel htmlFor="host">Address</FieldLabel><Input id="host" autoComplete="off" spellCheck={false} autoCapitalize="none" value={host} onChange={e => setHost(e.target.value)} placeholder="user@192.168.1.20" /><FieldDescription>Or a name from your SSH settings</FieldDescription></Field>
            <Field><FieldLabel htmlFor="called">Name</FieldLabel><Input id="called" autoComplete="off" spellCheck={false} value={name} onChange={e => setName(e.target.value)} placeholder="workstation" /><FieldDescription>Letters, digits, dots and dashes</FieldDescription></Field>
          </div>
          <ProblemNote problem={act.problem} />
          <Button type="submit" className="w-fit" loading={act.going} disabled={!name.trim() || !host.trim()}><Plus aria-hidden="true" />Connect</Button>
        </form>
      </Panel>
      <div className="max-w-[72ch] text-sm text-pretty text-muted-foreground">
        <p>What goes there: the settings, the training rows and the practice questions, into the folder ~/.bluefold. Test questions go there only when you use them for the last check. The base model is downloaded there. A run goes on when you close this computer, and its results come back when you open it again.</p>
      </div>
    </div>
  )
}
