import { useState } from "react"
import { ExternalLink, PlugZap, RotateCw } from "lucide-react"
import { call, useAction, type Agent } from "@/api"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
import { CopyButton } from "@/components/ui/copy-button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Spinner } from "@/components/ui/spinner"
import { count } from "@/lib/words"
import { readyAgent, useAgentChoice } from "@/parts/agent-switcher"
import { ProblemNote } from "@/parts/state"

type Answer = { seconds: number }

function AgentRow({ a }: { a: Agent }) {
  const act = useAction()
  const [said, setSaid] = useState<Answer | null>(null)
  const { active, choose, busy } = useAgentChoice()
  const ready = a.kind === "plan" || readyAgent(a)
  const state = ready ? "Ready" : a.installed ? a.signedIn === false ? "Not signed in" : "No model" : a.kind === "server" ? "Not running" : "Not installed"
  const about = a.kind === "server" ? a.installed ? a.models?.length ? count(a.models.length, "model") + ": " + a.models.slice(0, 4).join(", ") : "It has no model yet" : `Needs ${a.plans ?? "a model"}` : a.installed && a.signedIn ? a.account : a.plans
  return (
    <li className="grid gap-x-5 gap-y-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto]">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-medium">{a.name}</h3>{(a.maker !== a.name || a.version) && <span className="text-xs text-muted-foreground">{[a.maker !== a.name && a.maker, a.version].filter(Boolean).join(", ")}</span>}<span className="text-xs text-muted-foreground">· {state}</span></div>
        <p className="mt-1 max-w-[72ch] text-xm text-pretty text-muted-foreground">{a.kind === "plan" ? a.note : <>{about}{about && "."}{a.note && ` ${a.note}`} {a.tested ? a.tested === a.version ? "Tested by us." : `Tested by us with version ${a.tested}.` : "Not tested by us yet."}</>}</p>
        {a.installed && a.signedIn === false && a.signIn && <p className="mt-1.5 flex flex-wrap items-center gap-1 text-sm">Sign in in a terminal: <code className="rounded-sm bg-gray-alpha-100 px-1.5 py-0.5 font-mono text-xs">{a.signIn}</code><CopyButton value={a.signIn} label="Copy the command" size="icon-xs" /></p>}
        {said && <p role="status" className="mt-1.5 text-sm text-success">It answered in {said.seconds.toFixed(1)} s.</p>}
        <ProblemNote problem={act.problem} className="mt-3" />
      </div>
      <div className="flex items-start gap-2 sm:justify-end">
        {ready && a.kind !== "plan" && <Button size="sm" variant="ghost" aria-pressed={a.id === active?.agent} disabled={busy || a.id === active?.agent} onClick={() => choose(a)}>{a.id === active?.agent ? "Selected" : "Select"}</Button>}
        {ready && a.kind !== "plan" && <Button size="sm" variant="ghost" loading={act.going} onClick={() => { setSaid(null); void act.run(async () => setSaid(await call<Answer>("test_agent", { agent: a.id }))) }}><PlugZap aria-hidden="true" />Test it</Button>}
        {!a.installed && a.link && <Button asChild size="sm" variant="outline"><a href={a.link} target="_blank" rel="noreferrer">How to get it<ExternalLink aria-hidden="true" /></a></Button>}
      </div>
    </li>
  )
}

const example = `{
  "my-agent": { "name": "My agent", "command": ["my-agent", "--print"] },
  "my-server": { "name": "My server", "address": "http://192.168.1.20:8000/v1", "model": "my-model", "key": "MY_SERVER_KEY" }
}`

export function AgentsPage() {
  const { agents, discover, error: problem, busy } = useAgentChoice(true)
  const offline = agents?.filter(a => a.offline) ?? [], signed = agents?.filter(a => !a.offline) ?? []
  return (
    <div className="grid gap-6">
      <PageHeader title="Agents" description="Select an agent for new requests in Research, Eval and Train. Active jobs keep their original agent." actions={<Button size="sm" variant="ghost" disabled={busy} onClick={() => discover(true)}><RotateCw aria-hidden="true" />Look again</Button>} />
      <ProblemNote problem={problem} />
      {!agents && !problem && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner />Looking for agents and models on this computer</p>}
      {agents && <>
        <section className="grid gap-2"><SectionHeader title="Local" /><ul className="divide-y divide-border border-y border-border">{offline.map(a => <AgentRow key={a.id} a={a} />)}</ul></section>
        <section className="grid gap-2"><SectionHeader title="Your own sign-in" description="Sign in through the provider’s app or CLI. Your provider may charge for requests." /><ul className="divide-y divide-border border-y border-border">{signed.map(a => <AgentRow key={a.id} a={a} />)}</ul></section>
      </>}
      <section className="grid gap-3">
        <SectionHeader title="Add your own" description={<>Put it in the file <code className="font-mono text-xs">~/.bluefold/agents.json</code>. A command gets the question on its standard input and prints one JSON object. An address is any server that speaks OpenAI’s chat completions. The key is the name of an environment variable, not the key itself.</>} />
        <CodeBlock title="agents.json" label="Example" code={example} />
      </section>
    </div>
  )
}
