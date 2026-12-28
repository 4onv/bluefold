import { useEffect, useState } from "react"
import { ExternalLink, Gauge, PlugZap, RotateCw } from "lucide-react"
import { useAction, useCall, type Agent, type Questions } from "@/api"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
import { CopyButton } from "@/components/ui/copy-button"
import { PageHeader, SectionHeader } from "@/components/ui/page-header"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ago, count, uses } from "@/lib/words"
import { named, PlanUsage, unread, usual } from "@/parts/agent-choice"
import { readyAgent, useAgentChoice } from "@/parts/agent-switcher"
import { RemoteGPU } from "@/parts/remote-gpu"
import { ProblemNote } from "@/parts/state"

type Answer = { seconds: number; model: string | null }

function AgentRow({ a, onAsked }: { a: Agent; onAsked: () => void }) {
  const act = useAction()
  const [said, setSaid] = useState<Answer | null>(null)
  const { active, choose, busy, ask, preference, readings, peek, read } = useAgentChoice()
  const ready = a.kind === "plan" || readyAgent(a)
  const program = ready && a.kind === "program" ? a.id : null
  const reading = readings[a.id] ?? unread, models = reading.data?.models ?? []
  const choice = preference?.earlier[a.id] ?? usual, names = named(choice, models)
  useEffect(() => { if (program) void peek(program) }, [program, peek]) // what is known already. The page itself asks nobody
  const state = ready ? "Ready" : a.installed ? a.signedIn === false ? "Not signed in" : "No model" : a.kind === "server" ? "Not running" : "Not installed"
  const about = a.kind === "server" ? a.models?.length && `${count(a.models.length, "model")} · ${a.models.slice(0, 4).join(", ")}`
    : a.kind === "program" && (a.installed && a.signedIn ? a.account : a.plans)
  const info = [about, a.note].filter(Boolean).join(" · ")
  return (
    <li className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-2 py-2.5">
      <div className="min-w-0 [overflow-wrap:anywhere]">
        <div className="flex min-h-6 flex-wrap items-center gap-x-2"><h3 className="text-sm font-medium">{a.name}</h3><span className="text-xs text-muted-foreground">{[a.version, state].filter(Boolean).join(" · ")}</span></div>
        {info && <p className="max-w-[72ch] text-xs leading-5 text-pretty text-muted-foreground">{info}</p>}
        {a.installed && a.signedIn === false && a.signIn && <p className="mt-1.5 flex flex-wrap items-center gap-1 text-sm">Run in Terminal <code className="rounded-sm bg-gray-alpha-100 px-1.5 py-0.5 font-mono text-xs">{a.signIn}</code><CopyButton value={a.signIn} label="Copy the command" size="icon-xs" /></p>}
        {program && models.length > 0 && <p className="mt-1 max-w-[72ch] text-xm text-pretty text-muted-foreground">Uses {names.model ?? `the default model${reading.data?.usual ? ` (${reading.data.usual})` : ""}`}{names.effort && ` with ${names.effort}`}. Choose from {count(models.length, "model")} in the toolbar.</p>}
        {program && <PlanUsage agent={a.name} reading={reading} model={choice.model} onAgain={() => void read(program, "all")} columns className="mt-3 max-w-[72ch]" />}
        {said && <p role="status" className="mt-1.5 text-sm text-success">It answered in {said.seconds.toFixed(1)} s{said.model && ` with ${named({ model: said.model, effort: null }, models).model}`}.</p>}
        <ProblemNote problem={act.problem} className="mt-3" />
      </div>
      <div className={`flex flex-wrap items-start gap-2 empty:hidden sm:justify-end ${ready ? "max-sm:col-span-full" : ""}`}>
        {ready && a.kind !== "plan" && <Button size="sm" variant="ghost" aria-pressed={a.id === active?.agent} disabled={busy || a.id === active?.agent} onClick={() => choose(a)}>{a.id === active?.agent ? "Selected" : "Select"}</Button>}
        {program && !reading.data && !reading.problem && <Button size="sm" variant="ghost" loading={reading.asking} onClick={() => void read(program, "all")}><Gauge aria-hidden="true" />Models and usage</Button>}
        {ready && a.kind !== "plan" && <Button size="sm" variant="ghost" loading={act.going} onClick={() => { setSaid(null); void act.run(async () => setSaid(await ask<Answer>("test_agent", {}, { agent: a.id, ...choice }))).then(onAsked) }}><PlugZap aria-hidden="true" />Test it</Button>}
        {!a.installed && a.link && <Button asChild size="sm" variant="ghost"><a href={a.link} target="_blank" rel="noreferrer" aria-label={`Set up ${a.name}`}>Set up<ExternalLink aria-hidden="true" /></a></Button>}
      </div>
    </li>
  )
}

const example = `{
  "my-agent": { "name": "My agent", "command": ["my-agent", "--print"] },
  "my-server": { "name": "My server", "address": "https://gpu.example.org/v1", "model": "my-model", "key": "MY_SERVER_KEY" }
}`

export default function AgentsPage() {
  const { agents, discover, error: problem, busy, readings } = useAgentChoice(true)
  const { data: questions, reload } = useCall<Questions>("agent_questions")
  const row = (a: Agent) => <AgentRow key={a.id} a={a} onAsked={reload} />
  const providers = agents?.filter(a => !a.managed) ?? []
  const offline = providers.filter(a => a.offline), signed = providers.filter(a => !a.offline)
  return (
    <div className="mx-auto grid min-w-0 max-w-workspace gap-6">
      <PageHeader title="Agents" description="Choose an agent for new requests. Running jobs keep their current agent." actions={<Button size="sm" variant="ghost" disabled={busy} onClick={() => discover(true)}><RotateCw aria-hidden="true" />Refresh agents</Button>} />
      <ProblemNote problem={problem} />
      {!agents && !problem && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner />Looking for agents and models on this computer</p>}
      {signed.length > 0 && <section className="grid gap-2"><SectionHeader title="Your accounts" description="Sign in through the provider’s app or CLI. Usage charges may apply." /><ul className="divide-y divide-border border-t border-border">{signed.map(row)}</ul></section>}
      {offline.length > 0 && <section className="grid gap-2"><SectionHeader title="Local" description="Start a local server with a downloaded model, then refresh agents." /><ul className="divide-y divide-border border-t border-border">{offline.map(row)}</ul></section>}
      <RemoteGPU servers={agents?.filter(a => a.managed) ?? []} onAsked={reload} />
      {questions && questions.agents.length > 0 && <section className="grid gap-2">
        <SectionHeader title="Requests from Bluefold" description={`Last ${questions.days} days on this computer. Your provider may count other usage.`} />
        <Table>
          <TableHeader><TableRow><TableHead>Agent</TableHead><TableHead>Model</TableHead><TableHead className="text-right">Requests</TableHead><TableHead className="text-right">Tokens in</TableHead><TableHead className="text-right">Tokens out</TableHead></TableRow></TableHeader>
          <TableBody>
            {questions.agents.flatMap(a => a.models.map((m, i) => <TableRow key={a.agent + m.model}>
              <TableCell className="align-top font-medium">{i === 0 && <>{a.name}<span className="block text-xs font-normal text-muted-foreground">{a.uses.map(u => `${uses[u.use ?? "other"]} ${u.questions.toLocaleString("en")}`).join(", ")}, last {ago(a.lastAt)}</span></>}</TableCell>
              <TableCell className="align-top">{m.model === null ? "Default model" : named({ model: m.model, effort: null }, readings[a.agent]?.data?.models).model}</TableCell>
              <TableCell className="text-right align-top tabular-nums">{m.questions.toLocaleString("en")}</TableCell>
              {m.questions === m.uncounted ? <TableCell colSpan={2} className="text-right align-top text-muted-foreground">Not counted by the agent</TableCell>
                : <><TableCell className="text-right align-top tabular-nums">{m.inputTokens.toLocaleString("en")}</TableCell><TableCell className="text-right align-top tabular-nums">{m.outputTokens.toLocaleString("en")}</TableCell></>}
            </TableRow>))}
          </TableBody>
        </Table>
      </section>}
      <div className="min-w-0 divide-y divide-border border-t border-border">
        {providers.some(a => a.kind !== "plan") && <details>
          <summary className="cursor-pointer py-3 text-xm font-medium focus-ring">Tested versions</summary>
          <dl className="grid gap-2 pb-4 text-xs">
            {providers.filter(a => a.kind !== "plan").map(a => <div key={a.id} className="flex flex-wrap justify-between gap-2 [overflow-wrap:anywhere]">
              <dt>{a.name}{a.maker !== a.name && ` · ${a.maker}`}</dt><dd className="text-muted-foreground">{a.tested ?? "Untested"}</dd>
            </div>)}
          </dl>
        </details>}
        <details>
          <summary className="cursor-pointer py-3 text-xm font-medium focus-ring">Add a custom command or server</summary>
          <p className="mb-3 max-w-[72ch] text-xm text-muted-foreground">Edit <code>~/.bluefold/agents.json</code>. Commands read from standard input and print one JSON object. Servers must support OpenAI chat completions. For <code>key</code>, enter the environment variable name. Never paste the secret.</p>
          <CodeBlock title="agents.json" label="Example" code={example} />
        </details>
      </div>
    </div>
  )
}
