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
  const about = a.kind === "server" ? a.installed ? a.models?.length ? count(a.models.length, "model") + ": " + a.models.slice(0, 4).join(", ") : "It has no model yet" : `Needs ${a.plans ?? "a model"}` : a.installed && a.signedIn ? a.account : a.plans
  return (
    <li className="grid gap-x-5 gap-y-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto]">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-medium">{a.name}</h3>{(a.maker !== a.name || a.version) && <span className="text-xs text-muted-foreground">{[a.maker !== a.name && a.maker, a.version].filter(Boolean).join(", ")}</span>}<span className="text-xs text-muted-foreground">· {state}</span></div>
        <p className="mt-1 max-w-[72ch] text-xm text-pretty text-muted-foreground">{a.kind === "plan" ? a.note : <>{about}{about && "."}{a.note && ` ${a.note}`} {a.tested ? a.tested === a.version ? "Tested by us." : `Tested by us with version ${a.tested}.` : "Not tested by us yet."}</>}</p>
        {a.installed && a.signedIn === false && a.signIn && <p className="mt-1.5 flex flex-wrap items-center gap-1 text-sm">Sign in in a terminal: <code className="rounded-sm bg-gray-alpha-100 px-1.5 py-0.5 font-mono text-xs">{a.signIn}</code><CopyButton value={a.signIn} label="Copy the command" size="icon-xs" /></p>}
        {program && models.length > 0 && <p className="mt-1 max-w-[72ch] text-xm text-pretty text-muted-foreground">Uses {names.model ?? `the default model${reading.data?.usual ? ` (${reading.data.usual})` : ""}`}{names.effort && ` with ${names.effort}`}. Choose from {count(models.length, "model")} in the toolbar.</p>}
        {program && <PlanUsage agent={a.name} reading={reading} model={choice.model} onAgain={() => void read(program, "all")} columns className="mt-3 max-w-[72ch]" />}
        {said && <p role="status" className="mt-1.5 text-sm text-success">It answered in {said.seconds.toFixed(1)} s{said.model && ` with ${named({ model: said.model, effort: null }, models).model}`}.</p>}
        <ProblemNote problem={act.problem} className="mt-3" />
      </div>
      <div className="flex items-start gap-2 sm:justify-end">
        {ready && a.kind !== "plan" && <Button size="sm" variant="ghost" aria-pressed={a.id === active?.agent} disabled={busy || a.id === active?.agent} onClick={() => choose(a)}>{a.id === active?.agent ? "Selected" : "Select"}</Button>}
        {program && !reading.data && !reading.problem && <Button size="sm" variant="ghost" loading={reading.asking} onClick={() => void read(program, "all")}><Gauge aria-hidden="true" />Models and usage</Button>}
        {ready && a.kind !== "plan" && <Button size="sm" variant="ghost" loading={act.going} onClick={() => { setSaid(null); void act.run(async () => setSaid(await ask<Answer>("test_agent", {}, { agent: a.id, ...choice }))).then(onAsked) }}><PlugZap aria-hidden="true" />Test it</Button>}
        {!a.installed && a.link && <Button asChild size="sm" variant="outline"><a href={a.link} target="_blank" rel="noreferrer">How to get it<ExternalLink aria-hidden="true" /></a></Button>}
      </div>
    </li>
  )
}

const example = `{
  "my-agent": { "name": "My agent", "command": ["my-agent", "--print"] },
  "my-server": { "name": "My server", "address": "https://gpu.example.org/v1", "model": "my-model", "key": "MY_SERVER_KEY" }
}`

export function AgentsPage() {
  const { agents, discover, error: problem, busy, readings } = useAgentChoice(true)
  const { data: questions, reload } = useCall<Questions>("agent_questions")
  const row = (a: Agent) => <AgentRow key={a.id} a={a} onAsked={reload} />
  const offline = agents?.filter(a => a.offline) ?? [], signed = agents?.filter(a => !a.offline && !a.managed) ?? []
  return (
    <div className="grid gap-6">
      <PageHeader title="Agents" description="Select an agent for new requests in Research, Eval and Train. Active jobs keep their original agent." actions={<Button size="sm" variant="ghost" disabled={busy} onClick={() => discover(true)}><RotateCw aria-hidden="true" />Look again</Button>} />
      <ProblemNote problem={problem} />
      {!agents && !problem && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner />Looking for agents and models on this computer</p>}
      <RemoteGPU servers={agents?.filter(a => a.managed) ?? []} onAsked={reload} />
      {agents && <>
        <section className="grid gap-2"><SectionHeader title="Local" /><ul className="divide-y divide-border border-y border-border">{offline.map(row)}</ul></section>
        <section className="grid gap-2"><SectionHeader title="Your own sign-in" description="Sign in through the provider’s app or CLI. Your provider may charge for requests." /><ul className="divide-y divide-border border-y border-border">{signed.map(row)}</ul></section>
      </>}
      {questions && questions.agents.length > 0 && <section className="grid gap-2">
        <SectionHeader title="Requests from Bluefold" description={`The last ${questions.days} days, counted on this computer. Your plan also counts everything else you do with it.`} />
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
      <section className="grid gap-3">
        <SectionHeader title="Add your own" description={<>Put it in the file <code className="font-mono text-xs">~/.bluefold/agents.json</code>. A command gets the question on its standard input and prints one JSON object. An address is any server that speaks OpenAI’s chat completions. The key is the name of an environment variable, not the key itself.</>} />
        <CodeBlock title="agents.json" label="Example" code={example} />
      </section>
    </div>
  )
}
